extends CanvasLayer
## Title screen and loader. Opens at once, loads main.tscn and its heaviest models on background threads, stays on top
## while main.gd builds the city, then cross-fades to the playable station.
##
## main.gd reports its progress by emitting `boot_progress(pct, stage_text)` (0..100), or by calling
## update_boot_progress() itself. Loading ends when its `_boot_done` turns true. A main.gd that does neither still
## works: it simply builds everything in one go behind a still picture.
##
## Each stage is printed with its duration and the number of GPU pipelines compiled so far, so a slow start can be
## read straight from the log. This script must not name any game class: that would compile the whole game first.
##
## --capture-test    goes straight to main.tscn
## --capture-splash  saves renders/godot_v15_truelife/V15_00_BootSplash.png and quits

const MAIN_SCENE := "res://scenes/main.tscn"
## Held until the fade ends, so every load() in main.gd finds them ready.
const PREWARM: Array[String] = [
	"res://assets_v4/station9_v4_pbr.glb",
	"res://assets_v4/terrain_roads_v4.glb",
	"res://assets_v4/roads_v7_seamless.glb",
	"res://assets_v4/pbot_sidewalks_v4.glb",
	"res://assets_v4/buildings_inner_v4.glb",
	"res://assets_v4/buildings_inner_roofs_v4.glb",
	"res://assets_v4/buildings_outer_chunks_v4.glb",
	"res://assets_v4/buildings_outer_roofs_v4.glb",
	"res://assets_v4/engine9_exterior_pierce.glb",
	"res://assets_v4/engine9_cockpit_aaa.glb",
	"res://assets_v4/hero_firefighter_pfr.glb",
]
const LOAD_SHARE := 40.0           ## Part of the bar for the background loads; main.gd's own stages fill the rest
const FADE_S := 0.45
const TIP_S := 5.0
const SETTLE_MAX_S := 8.0          ## Longest wait for a steady frame rate once main.gd is done

const LOAD_STAGES: Array[String] = [
	"Loading 4 km LiDAR Terrain & Street Network...",
	"Streaming 780+ Portland Building Facades...",
	"Preparing Pierce Enforcer Engine 9 & Chief C4...",
	"Initializing Jolt Physics & BOEC 911 CAD...",
]
const TIPS: Array[String] = [
	"[F]  Climb into Engine 9 and drive.  [L] strobes,  [H] siren,  [V] first or third person.",
	"[N]  Open the BOEC 911 CAD and pick your next call.",
	"[T]  Raise the thermal imaging camera. Victims and hidden fire show up through the smoke.",
	"[C]  Crouch in smoke. The air near the floor is cooler and clearer.",
	"[P]  Open the pump panel. No pressure, no water: charge the line before you go in.",
	"[O]  Hold to go on air with your SCBA before you enter a smoky building.",
	"[I]  Gear, crew role and seat position are all in one menu.",
	"[SPACE] twice  Take off and survey all of FMA 09 from above.",
	"Two in, two out: a second pair stands ready outside before an interior attack.",
	"Size up first. Walk a full 360 of the building before you commit your crew.",
	"Close the door behind you. A shut door starves a fire of air and buys time.",
]

const CRIMSON := Color(0.84, 0.10, 0.10)
const GOLD := Color(0.96, 0.77, 0.34)
const CREAM := Color(1.0, 0.95, 0.82)
const SLATE := Color(0.030, 0.042, 0.066)

## The Station 9 apron, without the HUD along the top and bottom of the capture. Not in git, so it may be missing.
const HERO_PHOTO := "../renders/godot_v13_gameplay/V13_01_HeroFleet_500Plus_Facades.png"
const HERO_CROP := Rect2(0.0, 0.094, 1.0, 0.594)
const DOCK_ICON := "../Station 9 Simulator.app/Contents/Resources/AppIcon.png"
const CREST_TEX := "res://textures/pfr_station9_crest.png"

var _root: Control
var _photo: TextureRect
var _crest: Control
var _bar: Control
var _stage_lbl: Label
var _pct_lbl: Label
var _time_lbl: Label
var _tip_lbl: Label

var _main: Node
var _warm: Array[Resource] = []
var _target := 0.0
var _shown := 0.0
var _anim_t := 0.0
var _tip_t := 0.0
var _tip_i := 0
var _photo_task := -1
var _photo_img: Image
var _stage_ms := 0
var _stage_name := "engine start"


func _ready() -> void:
	var args := OS.get_cmdline_args() + OS.get_cmdline_user_args()
	if "--capture-test" in args:
		visible = false
		set_process(false)
		get_tree().change_scene_to_file.call_deferred(MAIN_SCENE)
		return
	_build_ui()
	if "--capture-splash" in args:
		_capture_splash()
	else:
		_boot()


func _exit_tree() -> void:
	if _photo_task != -1:
		WorkerThreadPool.wait_for_task_completion(_photo_task)
		_photo_task = -1


## pct is main.gd's own progress, 0 to 100.
func update_boot_progress(pct: float, stage_text: String) -> void:
	_set_target(LOAD_SHARE + clampf(pct, 0.0, 100.0) * (100.0 - LOAD_SHARE) / 100.0)
	_set_stage(stage_text)


# =============================================================================
# LOADING
# =============================================================================

func _boot() -> void:
	# Two frames put the title on screen before any work starts
	await get_tree().process_frame
	await get_tree().process_frame
	_set_dock_icon()
	_photo_task = WorkerThreadPool.add_task(_decode_photo)

	_set_stage(LOAD_STAGES[0])
	var paths: Array[String] = [MAIN_SCENE]
	for p in PREWARM:
		if ResourceLoader.exists(p):
			paths.append(p)
	for p in paths:
		ResourceLoader.load_threaded_request(p)
	while true:
		var sum := 0.0
		var busy := 0
		for p in paths:
			var part: Array = []
			if ResourceLoader.load_threaded_get_status(p, part) == ResourceLoader.THREAD_LOAD_IN_PROGRESS:
				busy += 1
				sum += float(part[0])
			else:
				sum += 1.0
		_set_target(LOAD_SHARE * sum / paths.size())
		_set_stage(LOAD_STAGES[mini(int(sum / paths.size() * LOAD_STAGES.size()), LOAD_STAGES.size() - 1)])
		if busy == 0:
			break
		await get_tree().process_frame
	for p in paths:
		_warm.append(ResourceLoader.load_threaded_get(p))      # null when a file is broken; main.gd then reports it

	var packed := _warm[0] as PackedScene
	_main = packed.instantiate() if packed != null else null
	if _main == null or _main.get_script() == null:
		_fail("The game scene could not be loaded. The log has the details.")
		return
	if _main.has_signal(&"boot_progress"):
		_main.connect(&"boot_progress", update_boot_progress)
	_set_stage("Building Station 9 & SE Cesar E. Chavez Blvd...")
	await get_tree().process_frame
	get_tree().root.add_child(_main)
	get_tree().current_scene = _main           # game scripts look the world up through this
	while is_instance_valid(_main) and _main.get(&"_boot_done") == false:
		var p_node: Variant = _main.get(&"player")
		if p_node is Node:
			(p_node as Node).set(&"input_blocked", true)
		await get_tree().process_frame

	_set_target(100.0)
	_set_stage("Compiling Metal Shaders...")
	await _wait_until_smooth()
	_log_stage("fade to game")
	var playable_s := Time.get_ticks_msec() / 1000.0
	var tw := create_tween()
	tw.tween_property(_root, "modulate:a", 0.0, FADE_S).set_trans(Tween.TRANS_SINE)
	await tw.finished
	if is_instance_valid(_main):
		var p_done: Variant = _main.get(&"player")
		if p_done is Node:
			(p_done as Node).set(&"input_blocked", false)
	if "--boot-bench" in (OS.get_cmdline_args() + OS.get_cmdline_user_args()):
		var worst_ms := 0.0
		var prev_us := Time.get_ticks_usec()
		while is_instance_valid(_main) and _main.get(&"_outer_done") == false:
			await get_tree().process_frame
			var now_us := Time.get_ticks_usec()
			worst_ms = maxf(worst_ms, float(now_us - prev_us) / 1000.0)
			prev_us = now_us
		var full_s := Time.get_ticks_msec() / 1000.0
		print("[BOOT_BENCH] Playable: %.2f s | Full Stream: %.2f s | Worst stream frame: %.1f ms" % [playable_s, full_s, worst_ms])
		get_tree().quit(0)
		return
	queue_free()


## The first frames of the finished world compile whatever the stages did not. They stay hidden behind the title.
func _wait_until_smooth() -> void:
	var t0 := Time.get_ticks_msec()
	var last := Time.get_ticks_usec()
	var good := 0
	while good < 12 or _shown < 99.5:
		await get_tree().process_frame
		var now := Time.get_ticks_usec()
		good = good + 1 if now - last < 60000 else 0
		last = now
		if Time.get_ticks_msec() - t0 > SETTLE_MAX_S * 1000.0:
			break


func _fail(msg: String) -> void:
	push_error("[BOOT] " + msg)
	_stage_lbl.text = msg
	_stage_lbl.add_theme_color_override("font_color", Color(1.0, 0.45, 0.38))


func _set_target(pct: float) -> void:
	_target = maxf(_target, pct)


func _set_stage(text: String) -> void:
	if text == _stage_name:
		return
	_log_stage(text)
	_stage_lbl.text = text


func _log_stage(next: String) -> void:
	var now := Time.get_ticks_msec()
	var pipelines := 0
	for info in [RenderingServer.RENDERING_INFO_PIPELINE_COMPILATIONS_CANVAS, RenderingServer.RENDERING_INFO_PIPELINE_COMPILATIONS_MESH,
			RenderingServer.RENDERING_INFO_PIPELINE_COMPILATIONS_SURFACE, RenderingServer.RENDERING_INFO_PIPELINE_COMPILATIONS_DRAW,
			RenderingServer.RENDERING_INFO_PIPELINE_COMPILATIONS_SPECIALIZATION]:
		pipelines += RenderingServer.get_rendering_info(info)
	print("[BOOT] %6.2f s  (+%.2f s, %d pipelines)  done: %s" % [now / 1000.0, (now - _stage_ms) / 1000.0, pipelines, _stage_name])
	_stage_ms = now
	_stage_name = next


# =============================================================================
# PICTURES FROM OUTSIDE THE PROJECT
# =============================================================================

func _outside_path(relative: String) -> String:
	return ProjectSettings.globalize_path("res://").path_join(relative).simplify_path()


func _decode_photo() -> void:
	var path := _outside_path(HERO_PHOTO)
	if not FileAccess.file_exists(path):
		return
	var img := Image.load_from_file(path)
	if img != null and not img.is_empty():
		var size := Vector2(img.get_size())
		_photo_img = img.get_region(Rect2i(HERO_CROP.position * size, HERO_CROP.size * size))


func _show_photo_when_ready() -> void:
	if _photo_task == -1 or not WorkerThreadPool.is_task_completed(_photo_task):
		return
	WorkerThreadPool.wait_for_task_completion(_photo_task)
	_photo_task = -1
	if _photo_img != null:
		_photo.texture = ImageTexture.create_from_image(_photo_img)
		_photo_img = null
		create_tween().tween_property(_photo, "modulate:a", 1.0, 0.7)


## Without this the Dock shows Godot's icon while the game runs.
func _set_dock_icon() -> void:
	if not DisplayServer.has_feature(DisplayServer.FEATURE_ICON):
		return
	for path: String in [OS.get_environment("STATION9_ICON"), _outside_path(DOCK_ICON)]:
		if path != "" and FileAccess.file_exists(path):
			var img := Image.load_from_file(path)
			if img != null and not img.is_empty():
				DisplayServer.set_icon(img)
				return


func _capture_splash() -> void:
	_photo_task = WorkerThreadPool.add_task(_decode_photo)
	_stage_lbl.text = LOAD_STAGES[2]
	_target = 62.0
	_shown = 62.0
	for _i in range(90):
		await get_tree().process_frame
	if DisplayServer.get_name() != "headless":
		await RenderingServer.frame_post_draw
		var path := _outside_path("../renders/godot_v15_truelife/V15_00_BootSplash.png")
		DirAccess.make_dir_recursive_absolute(path.get_base_dir())
		var err := get_viewport().get_texture().get_image().save_png(path)
		print("[BOOT] Splash capture: %s (%s)" % [path, error_string(err)])
	get_tree().quit()


# =============================================================================
# SCREEN
# =============================================================================

func _process(delta: float) -> void:
	if _root == null:
		return
	var dt := minf(delta, 0.1)              # a long stage must not make the bar jump
	_anim_t += dt
	_shown = minf(_target, _shown + maxf((_target - _shown) * 5.0, 6.0) * dt)
	_pct_lbl.text = "%d%%" % roundi(_shown)
	_time_lbl.text = "%.1f s" % (Time.get_ticks_msec() / 1000.0)
	_tip_t += dt
	if _tip_t >= TIP_S:
		_tip_t = 0.0
		_tip_i = (_tip_i + 1) % TIPS.size()
		_tip_lbl.text = TIPS[_tip_i]
	_tip_lbl.modulate.a = clampf(minf(_tip_t, TIP_S - _tip_t) * 3.0, 0.0, 1.0)
	_bar.queue_redraw()
	_show_photo_when_ready()


func _font(names: Array[String], weight: int, spacing: int) -> Font:
	var sf := SystemFont.new()
	sf.font_names = PackedStringArray(names)
	sf.font_weight = weight
	var fv := FontVariation.new()
	fv.base_font = sf
	fv.spacing_glyph = spacing
	return fv


func _label(text: String, font: Font, size: int, color: Color, align: HorizontalAlignment) -> Label:
	var l := Label.new()
	l.text = text
	l.horizontal_alignment = align
	l.vertical_alignment = VERTICAL_ALIGNMENT_CENTER
	l.add_theme_font_override("font", font)
	l.add_theme_font_size_override("font_size", size)
	l.add_theme_color_override("font_color", color)
	return l


## Anchors a control to a point of its parent (0..1) with a rect in pixels around that point.
func _place(c: Control, parent: Control, anchor: Vector2, rect: Rect2) -> void:
	parent.add_child(c)
	c.mouse_filter = Control.MOUSE_FILTER_IGNORE
	c.anchor_left = anchor.x
	c.anchor_right = anchor.x
	c.anchor_top = anchor.y
	c.anchor_bottom = anchor.y
	c.offset_left = rect.position.x
	c.offset_top = rect.position.y
	c.offset_right = rect.end.x
	c.offset_bottom = rect.end.y


func _gradient_rect(colors: PackedColorArray, offsets: PackedFloat32Array, from: Vector2, to: Vector2, radial := false) -> TextureRect:
	var g := Gradient.new()
	g.colors = colors
	g.offsets = offsets
	var t := GradientTexture2D.new()
	t.gradient = g
	t.fill_from = from
	t.fill_to = to
	t.fill = GradientTexture2D.FILL_RADIAL if radial else GradientTexture2D.FILL_LINEAR
	var r := TextureRect.new()
	r.texture = t
	r.expand_mode = TextureRect.EXPAND_IGNORE_SIZE
	r.mouse_filter = Control.MOUSE_FILTER_IGNORE
	return r


func _build_ui() -> void:
	var condensed: Array[String] = ["Avenir Next Condensed", "DIN Condensed", "Arial Narrow", "Helvetica Neue"]
	var plain: Array[String] = ["Avenir Next", "Helvetica Neue", "Arial"]
	var title_font := _font(condensed, 800, 3)
	var sub_font := _font(condensed, 600, 4)
	var body_font := _font(plain, 500, 0)
	var number_font := _font(condensed, 700, 1)

	_root = Control.new()
	_root.set_anchors_preset(Control.PRESET_FULL_RECT)
	_root.mouse_filter = Control.MOUSE_FILTER_STOP         # clicks must not reach the half-built game
	add_child(_root)

	var back := ColorRect.new()
	back.color = SLATE
	_root.add_child(back)
	back.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)

	_photo = TextureRect.new()
	_photo.expand_mode = TextureRect.EXPAND_IGNORE_SIZE
	_photo.stretch_mode = TextureRect.STRETCH_KEEP_ASPECT_COVERED
	_photo.modulate.a = 0.0
	_root.add_child(_photo)
	_photo.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)

	# Darkens the photo top to bottom, then a crimson glow behind the crest
	var shade := _gradient_rect(PackedColorArray([Color(SLATE, 0.66), Color(SLATE, 0.74), Color(SLATE, 0.97)]),
		PackedFloat32Array([0.0, 0.5, 1.0]), Vector2(0.5, 0.0), Vector2(0.5, 1.0))
	_root.add_child(shade)
	shade.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	var glow := _gradient_rect(PackedColorArray([Color(CRIMSON, 0.42), Color(CRIMSON, 0.12), Color(CRIMSON, 0.0)]),
		PackedFloat32Array([0.0, 0.45, 1.0]), Vector2(0.5, 0.5), Vector2(1.0, 0.5), true)
	_place(glow, _root, Vector2(0.5, 0.5), Rect2(-620, -690, 1240, 900))

	if ResourceLoader.exists(CREST_TEX):
		var cr := TextureRect.new()
		cr.texture = load(CREST_TEX) as Texture2D
		cr.expand_mode = TextureRect.EXPAND_IGNORE_SIZE
		cr.stretch_mode = TextureRect.STRETCH_KEEP_ASPECT_CENTERED
		_crest = cr
		_place(_crest, _root, Vector2(0.5, 0.5), Rect2(-172, -410, 344, 344))
	else:
		_crest = Control.new()
		_place(_crest, _root, Vector2(0.5, 0.5), Rect2(-160, -400, 320, 320))
		_crest.draw.connect(_draw_crest)

	_place(_label("PORTLAND FIRE & RESCUE • STATION 9", title_font, 62, CREAM, HORIZONTAL_ALIGNMENT_CENTER),
		_root, Vector2(0.5, 0.5), Rect2(-780, -52, 1560, 84))
	_place(_label("FMA 09 — SOUTHEAST PORTLAND DIGITAL TWIN & TACTICAL SIMULATOR", sub_font, 23, GOLD, HORIZONTAL_ALIGNMENT_CENTER),
		_root, Vector2(0.5, 0.5), Rect2(-780, 34, 1560, 36))

	var panel := Panel.new()
	var glass := StyleBoxFlat.new()
	glass.bg_color = Color(0.05, 0.07, 0.11, 0.80)
	glass.border_color = Color(1.0, 1.0, 1.0, 0.11)
	glass.set_border_width_all(1)
	glass.set_corner_radius_all(14)
	glass.shadow_color = Color(0.0, 0.0, 0.0, 0.45)
	glass.shadow_size = 22
	panel.add_theme_stylebox_override("panel", glass)
	_place(panel, _root, Vector2(0.5, 1.0), Rect2(-540, -286, 1080, 128))

	_stage_lbl = _label("Starting...", body_font, 20, Color(0.90, 0.93, 0.98), HORIZONTAL_ALIGNMENT_LEFT)
	_place(_stage_lbl, panel, Vector2.ZERO, Rect2(32, 20, 760, 34))
	_pct_lbl = _label("0%", number_font, 30, GOLD, HORIZONTAL_ALIGNMENT_RIGHT)
	_place(_pct_lbl, panel, Vector2(1.0, 0.0), Rect2(-132, 18, 100, 38))
	_time_lbl = _label("0.0 s", body_font, 16, Color(0.62, 0.68, 0.77), HORIZONTAL_ALIGNMENT_RIGHT)
	_place(_time_lbl, panel, Vector2(1.0, 0.0), Rect2(-232, 20, 96, 36))
	_bar = Control.new()
	_place(_bar, panel, Vector2.ZERO, Rect2(32, 76, 1016, 18))
	_bar.draw.connect(_draw_bar)

	_tip_lbl = _label(TIPS[0], body_font, 18, Color(0.76, 0.81, 0.88), HORIZONTAL_ALIGNMENT_CENTER)
	_place(_tip_lbl, _root, Vector2(0.5, 1.0), Rect2(-780, -122, 1560, 32))


func _draw_bar() -> void:
	var size := _bar.size
	var r := size.y * 0.5
	_capsule(Rect2(Vector2.ZERO, size), Color(0.0, 0.0, 0.0, 0.55), Color(0.0, 0.0, 0.0, 0.55))
	var w := size.x * _shown / 100.0
	if w < size.y:
		return
	var tip := CRIMSON.lerp(GOLD, clampf(_shown / 100.0 * 1.15, 0.25, 1.0))
	_capsule(Rect2(0.0, 0.0, w, size.y), CRIMSON.darkened(0.25), tip)
	_bar.draw_line(Vector2(r, 4.5), Vector2(w - r, 4.5), Color(1.0, 1.0, 1.0, 0.24), 2.0, true)
	# A light sweeps along the filled part, so the screen never looks frozen
	var at := fmod(_anim_t * 0.55, 1.0) * (w + 160.0) - 80.0
	var lo := clampf(at - 70.0, r, w - r)
	var mid := clampf(at, r, w - r)
	var hi := clampf(at + 70.0, r, w - r)
	var clear := Color(1.0, 0.95, 0.8, 0.0)
	var bright := Color(1.0, 0.95, 0.8, 0.45)
	for part: Array in [[lo, mid, clear, bright], [mid, hi, bright, clear]]:
		if part[1] - part[0] > 1.0:
			_bar.draw_polygon(PackedVector2Array([Vector2(part[0], 1.0), Vector2(part[1], 1.0), Vector2(part[1], size.y - 1.0), Vector2(part[0], size.y - 1.0)]),
				PackedColorArray([part[2], part[3], part[3], part[2]]))
	_bar.draw_circle(Vector2(w - r, r), r * (1.5 + 0.25 * sin(_anim_t * 5.0)), Color(tip, 0.28), true, -1.0, true)


func _capsule(rect: Rect2, left: Color, right: Color) -> void:
	var r := rect.size.y * 0.5
	var pts := PackedVector2Array()
	var cols := PackedColorArray()
	for side in range(2):
		var c := rect.position + Vector2(r if side == 1 else rect.size.x - r, r)
		for i in range(13):
			var p := c + Vector2.from_angle(-PI * 0.5 + PI * i / 12.0 + PI * side) * r
			pts.append(p)
			cols.append(left.lerp(right, clampf((p.x - rect.position.x) / rect.size.x, 0.0, 1.0)))
	_bar.draw_polygon(pts, cols)


# =============================================================================
# CREST (the same drawing as scripts/build_macos_dock_app.py)
# =============================================================================

static func _cross_points(r: float, inset: float) -> PackedVector2Array:
	var rim := 0.98 * r - inset
	var half := deg_to_rad(28.0) - inset / r * 0.95
	var end := Vector2.from_angle(half) * rim
	var c1 := Vector2(0.28 * r - inset * 0.9, 0.22 * r - inset * 1.1)
	var quarter := PackedVector2Array()
	for i in range(21):
		quarter.append(Vector2.from_angle(lerpf(-half, half, i / 20.0)) * rim)
	for i in range(1, 24):
		quarter.append(end.bezier_interpolate(c1, Vector2(c1.y, c1.x), Vector2(end.y, end.x), i / 24.0))
	var out := PackedVector2Array()
	for q in range(4):
		for p in quarter:
			out.append(p.rotated(q * PI * 0.5))
	return out


static func _circle_points(r: float) -> PackedVector2Array:
	var out := PackedVector2Array()
	for i in range(72):
		out.append(Vector2.from_angle(TAU * i / 72.0) * r)
	return out


## Fills an outline with a top-to-bottom gradient and a smooth edge.
func _enamel(pts: PackedVector2Array, r: float, top: Color, bottom: Color) -> void:
	var moved := PackedVector2Array()
	var cols := PackedColorArray()
	for p in pts:
		moved.append(p + _crest.size * 0.5)
		cols.append(top.lerp(bottom, clampf(p.y / r * 0.5 + 0.5, 0.0, 1.0)))
	_crest.draw_polygon(moved, cols)
	moved.append(moved[0])
	cols.append(cols[0])
	_crest.draw_polyline_colors(moved, cols, 1.2, true)


func _crest_text(text: String, at: Vector2, font: Font, size: int, color: Color) -> void:
	var w := font.get_string_size(text, HORIZONTAL_ALIGNMENT_LEFT, -1, size).x
	var base := _crest.size * 0.5 + at + Vector2(-w * 0.5, (font.get_ascent(size) - font.get_descent(size)) * 0.5)
	_crest.draw_string(font, base + Vector2(0.0, 2.0), text, HORIZONTAL_ALIGNMENT_LEFT, -1, size, Color(0.0, 0.0, 0.0, 0.6))
	_crest.draw_string(font, base, text, HORIZONTAL_ALIGNMENT_LEFT, -1, size, color)


func _draw_crest() -> void:
	var r := _crest.size.x * 0.5
	var gold_hi := Color(1.0, 0.91, 0.62)
	var gold_lo := Color(0.68, 0.45, 0.13)
	_enamel(_cross_points(r, 0.0), r, gold_hi, gold_lo)
	_enamel(_cross_points(r, r * 0.036), r, Color(0.18, 0.02, 0.02), Color(0.10, 0.01, 0.01))
	_enamel(_cross_points(r, r * 0.047), r, Color(0.93, 0.22, 0.20), Color(0.40, 0.01, 0.03))
	var pin := _cross_points(r, r * 0.083)
	for i in range(pin.size()):
		pin[i] += _crest.size * 0.5
	pin.append(pin[0])
	_crest.draw_polyline(pin, Color(1.0, 0.80, 0.42, 0.7), 1.4, true)
	var label_font := _font(["DIN Condensed", "Avenir Next Condensed", "Arial Narrow"], 700, 0)
	_crest_text("PORTLAND", Vector2(0.0, -r * 0.67), label_font, 25, CREAM)
	_crest_text("STN 9", Vector2(0.0, r * 0.69), label_font, 33, CREAM)
	_crest_text("FIRE", Vector2(-r * 0.68, 0.0), label_font, 31, CREAM)
	_crest_text("RESCUE", Vector2(r * 0.68, 0.0), label_font, 25, CREAM)
	_enamel(_circle_points(r * 0.46), r * 0.46, gold_hi, gold_lo)
	_enamel(_circle_points(r * 0.41), r * 0.41, Color(0.15, 0.17, 0.22), Color(0.03, 0.035, 0.055))
	_crest_text("9", Vector2.ZERO, _font(["Arial Black", "Helvetica Neue", "Arial"], 900, 0), 112, Color(1.0, 0.86, 0.44))
