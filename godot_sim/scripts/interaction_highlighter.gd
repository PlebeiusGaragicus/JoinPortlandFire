class_name InteractionHighlighter
extends Node3D
## V17 CROSSHAIR INTERACTION HIGHLIGHTER & DIEGETIC TACTICAL PROMPT SYSTEM
##   - Raycasts from the active camera center (5.5 m reach, layers 1|2|4|16|32, excluding player)
##     only while on foot and not in God-mode (zero-overhead lazy mesh collection & node caching).
##   - Recognizes Engine 9 (A171) compartments (L1-L3, R1-R3, REAR), 500-Gal Waterous A171 Pump Panel,
##     driver/officer side straight-out preconnects & upper booster reel, officer-side hydraulic Zico
##     drop-down ladder rack, 4-bay rear hose bed, Chief C4 command tray, mounted/loose tools & props,
##     Portland fire hydrants, victims (`VictimSearchAndRescue`), 4-point step-chocks & jammed MVC doors /
##     Stryker EMS (`ExtricationAndEMSController`), forcible-entry walk-in doors, Bay 1 turnout lockers,
##     Floor 2 dorm bunks, brass fire pole & NPCs, plus any target registered via `register_interactive_root()`.
##   - Priority-aware: NEVER fights with active `victim_search_and_rescue` or `extrication_and_ems` `[E]`
##     prompts — yields competing `[E]` pills cleanly when those high-priority rescue flows own `[E]`.
##   - Applies a non-destructive Fresnel rim `next_pass` ShaderMaterial via per-mesh override /
##     temporary duplicate (NEVER mutates shared materials!) and restores cleanly when aim leaves.
##   - Draws an HDR-2D-safe, high-contrast diegetic center reticle + sculpted keycap badge + up to 3
##     closest world-space projected diamond pins (auto-formatted for Xbox / DualSense / Touch).

const DEFAULT_RAY_RANGE: float = 5.5
const RAY_MASK: int = 1 | 2 | 4 | 16 | 32
const MAX_HIGHLIGHT_MESHES: int = 24
const MAX_VISIBLE_WORLD_MARKERS: int = 3
const DEFAULT_WORLD_MARKER_DIST: float = 14.0
const SIBLING_POLL_INTERVAL: float = 0.65

# Color-coded HDR-safe highlight palettes
const COLOR_AMBER := Color(0.98, 0.76, 0.22, 1.0)    # Compartments, tools, preconnects, lockers, step-chocks, Chief C4
const COLOR_CYAN := Color(0.24, 0.86, 0.98, 1.0)     # A171 pump panel, hydrants, ladder rack, doors, fire pole, valves
const COLOR_EMERALD := Color(0.26, 0.94, 0.54, 1.0)  # EMS/Stryker, crew, NPCs, Floor 2 dorm bunks
const COLOR_URGENT := Color(0.98, 0.40, 0.22, 1.0)   # Victims needing rescue, forcible-entry locked doors, trapped wrecks

# Station 9 geometry bounds (relative to world_data.st9_z0)
const DORM_X_MIN := -9.2
const DORM_X_MAX := 0.8
const DORM_Y_MIN := 3.6
const DORM_Y_MAX := 6.0
const DORM_Z_MIN := -0.8
const DORM_Z_MAX := 8.5

const LOCKER_X_MIN := -15.8
const LOCKER_X_MAX := -3.4
const LOCKER_Z_MIN := -2.35
const LOCKER_Z_MAX := -0.90

const FIRE_POLE_XZ := Vector2(1.5, -2.03)

const FRESNEL_SHADER_CODE := """
shader_type spatial;
render_mode blend_add, depth_draw_never, cull_back, unshaded;

uniform vec4 rim_color : source_color = vec4(1.0, 0.78, 0.24, 1.0);
uniform float rim_power : hint_range(1.0, 6.0) = 2.6;
uniform float rim_intensity : hint_range(0.0, 2.0) = 0.88;
uniform float fill_alpha : hint_range(0.0, 0.3) = 0.07;

void fragment() {
	float ndotv = clamp(dot(normalize(NORMAL), normalize(VIEW)), 0.0, 1.0);
	float fresnel = pow(1.0 - ndotv, rim_power);
	float pulse = 0.86 + 0.14 * sin(TIME * 3.8);
	float strength = (fresnel * rim_intensity + fill_alpha) * pulse;
	ALBEDO = rim_color.rgb * strength;
	ALPHA = clamp(strength, 0.0, 0.85);
}
"""

# Public hover telemetry
var hovered_label: String = ""
var hovered_node: Node3D = null
var hovered_kind: String = ""
var hovered_dist_m: float = 0.0
var ray_range: float = DEFAULT_RAY_RANGE
var reticle_enabled: bool = true
var world_markers_enabled: bool = true

var player: PlayerController = null
var world_data: WorldData = null

# Internal state
var _is_setup: bool = false
var _registered_roots: Array[Dictionary] = []      # [{"root": Node, "kind": String, "label": String}]
var _world_markers: Dictionary = {}                # id -> {"id", "pos", "label", "caption", "key", "color", "max_dist"}
var _visible_world_markers: Array[Dictionary] = [] # Up to 3 closest projected in-frustum markers
var _photo_mode_active: bool = false
var _rim_shader: Shader = null
var _rim_amber: ShaderMaterial = null
var _rim_cyan: ShaderMaterial = null
var _rim_emerald: ShaderMaterial = null
var _rim_urgent: ShaderMaterial = null

var _active_target_key: String = ""
var _highlighted_entries: Array[Dictionary] = []   # Restore records for every modified MeshInstance3D
var _proxy_halo: MeshInstance3D = null             # Subtle glow proxy for MultiMesh hydrants / pole / rack

var _reticle_layer: CanvasLayer = null
var _reticle_draw: _ReticleOverlay = null
var _pulse_t: float = 0.0

# Cached sibling references (zero per-frame tree scanning)
var _sibling_poll_t: float = 0.0
var _victim_rescue: Node = null
var _ems_ctrl: Node = null
var _pump_panel: Node = null
var _yard_physics: Node = null
var _radial_pad: Node = null

# Cached Engine 9 sub-node references (keyed by Engine9 instance id)
var _cached_e9_id: int = 0
var _e9_node: Engine9Controller = null
var _e9_comp: Engine9Compartments = null
var _e9_real: Node = null
var _e9_pump_node: Node3D = null
var _e9_drv_pre: Node3D = null
var _e9_off_pre: Node3D = null
var _e9_booster: Node3D = null
var _e9_rack_node: Node3D = null
var _e9_rear_beds: Node3D = null


class _ReticleOverlay extends Control:
	var locked: bool = false
	var lock_color: Color = Color(0.98, 0.76, 0.22, 1.0)
	var label_text: String = ""
	var key_badge: String = ""
	var caption_text: String = ""
	var pulse: float = 0.0
	var world_markers: Array[Dictionary] = []
	var suppress_world_near_center: bool = false
	var _font_body: Font = null
	var _font_key: Font = null
	var _hdr_2d: bool = false

	func _ready() -> void:
		mouse_filter = Control.MOUSE_FILTER_IGNORE
		set_anchors_preset(Control.PRESET_FULL_RECT)
		_init_fonts()
		var vp := get_viewport()
		_hdr_2d = vp != null and vp.use_hdr_2d

	func _init_fonts() -> void:
		var use_sys := not OS.has_feature("web") and not OS.has_feature("ios")
		if use_sys:
			var sf_body := SystemFont.new()
			sf_body.font_names = PackedStringArray(["Avenir Next", "SF Pro Text", "Helvetica Neue", "Arial"])
			sf_body.font_weight = 600
			_font_body = sf_body
			var sf_key := SystemFont.new()
			sf_key.font_names = PackedStringArray(["SF Mono", "Menlo", "Consolas", "Monaco", "Avenir Next"])
			sf_key.font_weight = 700
			_font_key = sf_key
		else:
			_font_body = ThemeDB.fallback_font
			var fv := FontVariation.new()
			fv.base_font = _font_body
			fv.variation_embolden = 0.55
			_font_key = fv

	func _glass(a: float) -> float:
		return clampf(pow(a, 0.48), 0.80, 0.94) if _hdr_2d else a

	func _draw() -> void:
		var ctr := size * 0.5
		if ctr.x <= 1.0 or ctr.y <= 1.0:
			return
		_draw_world_markers(ctr)
		if not locked:
			# Crisp subtle white center dot with soft dark outline
			draw_circle(ctr, 3.2, Color(0.0, 0.0, 0.0, 0.50))
			draw_circle(ctr, 2.0, Color(0.96, 0.98, 1.0, 0.84))
			return

		# Locked-on glowing tactical reticle ring + precision ticks + inner dot
		var r_outer := 9.2 + 1.0 * sin(pulse * 4.2)
		var glow_col := Color(lock_color.r, lock_color.g, lock_color.b, 0.24)
		var ring_col := Color(lock_color.r, lock_color.g, lock_color.b, 0.95)
		draw_arc(ctr, r_outer + 1.6, 0.0, TAU, 32, glow_col, 3.0, true)
		draw_arc(ctr, r_outer, 0.0, TAU, 32, ring_col, 1.7, true)
		draw_circle(ctr, 3.2, Color(0.0, 0.0, 0.0, 0.55))
		draw_circle(ctr, 2.1, ring_col)

		# Sculpted dark-glass diegetic prompt bar below reticle with high-contrast keycap pill
		var has_label := not caption_text.is_empty() or not key_badge.is_empty() or not label_text.is_empty()
		if not has_label or _font_body == null:
			return

		var fsize_body := 12
		var fsize_key := 11
		var pad_x := 9.0
		var pad_y := 4.5
		var gap_x := 7.0
		var body_txt := caption_text if not caption_text.is_empty() else label_text
		var body_sz := _font_body.get_string_size(body_txt, HORIZONTAL_ALIGNMENT_LEFT, -1, fsize_body) if not body_txt.is_empty() else Vector2.ZERO
		var key_w := 0.0
		var key_box_w := 0.0
		var key_box_h := 0.0
		if not key_badge.is_empty() and _font_key != null:
			var ksz := _font_key.get_string_size(key_badge, HORIZONTAL_ALIGNMENT_LEFT, -1, fsize_key)
			key_w = ksz.x
			key_box_w = key_w + 10.0
			key_box_h = maxf(ksz.y + 3.0, 17.0)

		var content_w := body_sz.x + (key_box_w + (gap_x if body_sz.x > 0.0 else 0.0) if key_box_w > 0.0 else 0.0)
		var box_w := content_w + pad_x * 2.0
		var box_h := maxf(body_sz.y, key_box_h) + pad_y * 2.0
		var rect := Rect2(ctr.x - box_w * 0.5, ctr.y + 18.0, box_w, box_h)

		# Soft drop shadow + HDR-safe dark obsidian glass + left accent bar + crisp hairline border
		draw_rect(Rect2(rect.position + Vector2(0.0, 2.0), rect.size), Color(0.0, 0.0, 0.0, 0.42), true)
		draw_rect(rect, Color(0.036, 0.048, 0.068, _glass(0.84)), true)
		draw_rect(Rect2(rect.position, Vector2(2.5, rect.size.y)), ring_col, true)
		draw_rect(rect, Color(lock_color.r, lock_color.g, lock_color.b, 0.62), false, 1.0)

		var cursor_x := rect.position.x + pad_x
		var mid_y := rect.position.y + rect.size.y * 0.5
		if key_box_w > 0.0 and _font_key != null:
			var krect := Rect2(cursor_x, mid_y - key_box_h * 0.5, key_box_w, key_box_h)
			draw_rect(krect, Color(lock_color.r * 0.24, lock_color.g * 0.24, lock_color.b * 0.24, _glass(0.92)), true)
			draw_rect(krect, Color(lock_color.r, lock_color.g, lock_color.b, 0.85), false, 1.0)
			var k_base_y := mid_y + (_font_key.get_ascent(fsize_key) - _font_key.get_descent(fsize_key)) * 0.5
			draw_string(_font_key, Vector2(krect.position.x + 5.0, k_base_y), key_badge, HORIZONTAL_ALIGNMENT_LEFT, -1, fsize_key, Color(0.98, 0.99, 1.0, 0.99))
			cursor_x += key_box_w + gap_x

		if not body_txt.is_empty():
			var t_base_y := mid_y + (_font_body.get_ascent(fsize_body) - _font_body.get_descent(fsize_body)) * 0.5
			draw_string(_font_body, Vector2(cursor_x, t_base_y), body_txt, HORIZONTAL_ALIGNMENT_LEFT, -1, fsize_body, Color(0.95, 0.97, 0.99, 0.98))

	func _draw_world_markers(ctr: Vector2) -> void:
		if world_markers.is_empty():
			return
		var fnt := _font_body if _font_body != null else ThemeDB.fallback_font
		var kfnt := _font_key if _font_key != null else fnt
		for m in world_markers:
			var sp: Vector2 = m["screen_pos"]
			var col: Color = m["color"]
			var sc: float = float(m["scale"])
			var alpha: float = float(m["alpha"])
			if alpha <= 0.02:
				continue
			# Softly yield to locked center reticle or active priority rescue prompt so captions never stack
			var d_ctr := sp.distance_to(ctr)
			if locked and d_ctr < 56.0:
				alpha *= 0.22
			elif suppress_world_near_center and d_ctr < 96.0:
				alpha *= 0.35
			var bob := sin(pulse * 2.8 + float(m.get("phase", 0.0))) * 2.0 * sc
			var p := Vector2(sp.x, sp.y + bob)

			# Translucent outer diamond halo
			var r_halo := 11.0 * sc
			var halo_poly := PackedVector2Array([
				p + Vector2(0.0, -r_halo),
				p + Vector2(r_halo, 0.0),
				p + Vector2(0.0, r_halo),
				p + Vector2(-r_halo, 0.0),
			])
			draw_colored_polygon(halo_poly, Color(col.r, col.g, col.b, 0.18 * alpha))

			# Sleek translucent dark diamond pin + glowing border + center core
			var r_pin := 7.4 * sc
			var pin_poly := PackedVector2Array([
				p + Vector2(0.0, -r_pin),
				p + Vector2(r_pin, 0.0),
				p + Vector2(0.0, r_pin),
				p + Vector2(-r_pin, 0.0),
			])
			draw_colored_polygon(pin_poly, Color(0.036, 0.052, 0.076, _glass(0.84) * alpha))
			var pin_ring := PackedVector2Array([pin_poly[0], pin_poly[1], pin_poly[2], pin_poly[3], pin_poly[0]])
			draw_polyline(pin_ring, Color(col.r, col.g, col.b, 0.94 * alpha), maxf(1.2, 1.7 * sc), true)
			draw_circle(p, maxf(1.5, 2.1 * sc), Color(col.r, col.g, col.b, 0.96 * alpha))

			# Crisp key glyph ([E]) + optional close-range concise caption
			if fnt != null:
				var key_glyph: String = str(m.get("key", "[E]"))
				var caption: String = str(m.get("caption", ""))
				var dist_m: float = float(m.get("dist_m", 0.0))
				var show_caption := (not caption.is_empty()) and dist_m <= 10.5
				var fsize := clampi(roundi(11.0 * sc), 9, 13)
				var key_w := kfnt.get_string_size(key_glyph, HORIZONTAL_ALIGNMENT_LEFT, -1, fsize).x
				var cap_str := (" " + caption) if show_caption else ""
				var cap_w := fnt.get_string_size(cap_str, HORIZONTAL_ALIGNMENT_LEFT, -1, fsize).x if show_caption else 0.0
				var pad_x := 6.5 * sc
				var pad_y := 2.8 * sc
				var bw := key_w + cap_w + pad_x * 2.0
				var bh := fnt.get_height(fsize) + pad_y * 2.0
				var rect := Rect2(p.x - bw * 0.5, p.y + r_pin + 4.5 * sc, bw, bh)
				draw_rect(rect, Color(0.036, 0.052, 0.076, _glass(0.80) * alpha), true)
				draw_rect(rect, Color(col.r, col.g, col.b, 0.58 * alpha), false, 1.0)
				var base_y := rect.position.y + pad_y + fnt.get_ascent(fsize)
				var text_x := rect.position.x + pad_x
				draw_string(kfnt, Vector2(text_x, base_y), key_glyph, HORIZONTAL_ALIGNMENT_LEFT, -1, fsize, Color(col.r, col.g, col.b, 0.98 * alpha))
				if show_caption:
					draw_string(fnt, Vector2(text_x + key_w, base_y), cap_str, HORIZONTAL_ALIGNMENT_LEFT, -1, fsize, Color(0.95, 0.97, 1.0, 0.95 * alpha))


# =============================================================================
# LIFECYCLE & PUBLIC API
# =============================================================================

func setup(player_ref: PlayerController, wd: WorldData) -> void:
	name = "InteractionHighlighter"
	player = player_ref
	world_data = wd
	if _is_setup:
		return
	_is_setup = true
	_build_rim_materials()
	_build_proxy_halo()
	_build_reticle_ui()
	_refresh_siblings()


func register_interactive_root(root: Node, kind: String, label: String) -> void:
	if root == null:
		return
	var norm_kind := kind.strip_edges().to_lower()
	for entry in _registered_roots:
		if entry["root"] == root:
			entry["kind"] = norm_kind
			entry["label"] = label
			return
	_registered_roots.append({
		"root": root,
		"kind": norm_kind,
		"label": label,
	})


func unregister_interactive_root(root: Node) -> void:
	for i in range(_registered_roots.size() - 1, -1, -1):
		if _registered_roots[i]["root"] == root or not is_instance_valid(_registered_roots[i]["root"]):
			_registered_roots.remove_at(i)


# =============================================================================
# V13-B5 / V17 DIEGETIC 3D WORLD-SPACE INTERACTION ICONS (PURE 2D CANVAS DRAW)
# =============================================================================

## Registers or updates a floating 2D screen-projected diegetic world-space target pin.
## Renders at most the 3 closest in-frustum markers within max_dist (default 14 m).
func register_world_marker(id: String, pos: Vector3, label: String, color: Color = COLOR_AMBER, max_dist: float = DEFAULT_WORLD_MARKER_DIST) -> void:
	var key_id := id.strip_edges()
	if key_id.is_empty():
		return
	var formatted := _format_for_input_device(label.strip_edges())
	var parsed := _parse_marker_label(formatted)
	_world_markers[key_id] = {
		"id": key_id,
		"pos": pos,
		"label": formatted,
		"raw_label": label.strip_edges(),
		"key": parsed["key"],
		"caption": parsed["caption"],
		"color": color,
		"max_dist": maxf(0.5, max_dist if is_finite(max_dist) else DEFAULT_WORLD_MARKER_DIST),
		"phase": float(absi(key_id.hash()) % 628) * 0.01,
	}


func remove_world_marker(id: String) -> void:
	var key_id := id.strip_edges()
	if _world_markers.erase(key_id):
		if _world_markers.is_empty():
			_clear_visible_world_markers()


func clear_world_markers() -> void:
	_world_markers.clear()
	_clear_visible_world_markers()


func set_photo_mode(active: bool) -> void:
	_photo_mode_active = active
	if active:
		_clear_visible_world_markers()


func set_world_markers_visible(vis: bool) -> void:
	world_markers_enabled = vis
	if not vis:
		_clear_visible_world_markers()


func get_world_marker_count() -> int:
	return _world_markers.size()


func get_visible_world_markers() -> Array[Dictionary]:
	return _visible_world_markers.duplicate()


static func _parse_marker_label(raw_label: String) -> Dictionary:
	var txt := raw_label.strip_edges()
	var key_glyph := "[E]"
	var caption := txt
	var open_i := txt.find("[")
	if open_i >= 0:
		var close_i := txt.find("]", open_i)
		if close_i > open_i + 1 and (close_i - open_i) <= 12:
			key_glyph = txt.substr(open_i, close_i - open_i + 1).to_upper()
			var before := txt.substr(0, open_i).strip_edges()
			var after := txt.substr(close_i + 1).strip_edges()
			caption = (before + " " + after).strip_edges()
	if caption.length() > 24:
		caption = caption.substr(0, 23).strip_edges() + "…"
	return {"key": key_glyph, "caption": caption}


static func _split_reticle_label(raw_label: String) -> Dictionary:
	## Extracts the primary keycap token (e.g. "[E]", "[Shift+L]", "[E / P]", "[LMB]") from start OR end
	## of any prompt label so the diegetic reticle pill renders a uniform sculpted keycap + clean caption.
	var txt := raw_label.strip_edges()
	if txt.is_empty():
		return {"key": "", "caption": ""}
	var open_i := txt.find("[")
	if open_i < 0:
		return {"key": "", "caption": txt}
	var close_i := txt.find("]", open_i)
	if close_i <= open_i + 1 or (close_i - open_i) > 16:
		return {"key": "", "caption": txt}
	var key_inner := txt.substr(open_i + 1, close_i - open_i - 1).strip_edges()
	var before := txt.substr(0, open_i).strip_edges()
	var after := txt.substr(close_i + 1).strip_edges()
	# Trim dangling separators left around extracted key tag
	if before.ends_with("—") or before.ends_with("-") or before.ends_with("·"):
		before = before.substr(0, before.length() - 1).strip_edges()
	if after.begins_with("—") or after.begins_with("-") or after.begins_with("·"):
		after = after.substr(1).strip_edges()
	var cap := (before + (" · " if (not before.is_empty() and not after.is_empty()) else "") + after).strip_edges()
	return {"key": key_inner, "caption": cap}


static func _strip_e_action_hint(raw_label: String) -> String:
	## Removes competing [E] hints while preserving clean object identity when victim_rescue / ems_ctrl owns [E].
	var txt := raw_label.strip_edges()
	for tok: String in ["[E / B]", "[B / E]", "[E / P]", "[E]"]:
		if tok in txt:
			txt = txt.replace(tok, "").strip_edges()
	while txt.ends_with("—") or txt.ends_with("-") or txt.ends_with("·"):
		txt = txt.substr(0, txt.length() - 1).strip_edges()
	while txt.begins_with("—") or txt.begins_with("-") or txt.begins_with("·"):
		txt = txt.substr(1).strip_edges()
	return txt


func _should_show_world_markers() -> bool:
	if not world_markers_enabled or not reticle_enabled or _photo_mode_active:
		return false
	if player != null:
		if not is_instance_valid(player):
			return false
		if not player.is_active or player.is_god_mode or player.input_blocked or player.external_camera:
			return false
	return true


func _clear_visible_world_markers() -> void:
	var had := not _visible_world_markers.is_empty()
	_visible_world_markers.clear()
	if _reticle_draw != null and is_instance_valid(_reticle_draw):
		if had or not _reticle_draw.world_markers.is_empty():
			_reticle_draw.world_markers = []
			_reticle_draw.queue_redraw()


## Projects registered world markers through the active camera (or cam_override in tests),
## capping strictly at the 3 closest in-frustum markers within range.
func update_world_markers_now(cam_override: Camera3D = null) -> Array[Dictionary]:
	if _world_markers.is_empty() or not _should_show_world_markers():
		_clear_visible_world_markers()
		return get_visible_world_markers()

	var cam: Camera3D = cam_override
	if cam == null and player != null and is_instance_valid(player):
		cam = player.get_active_camera()
	if cam == null and is_inside_tree():
		var vp0 := get_viewport()
		if vp0 != null:
			cam = vp0.get_camera_3d()
	if cam == null or not is_instance_valid(cam) or not cam.is_inside_tree():
		_clear_visible_world_markers()
		return get_visible_world_markers()

	var vp := cam.get_viewport()
	if vp == null:
		_clear_visible_world_markers()
		return get_visible_world_markers()
	var vp_size := vp.get_visible_rect().size
	if vp_size.x < 10.0 or vp_size.y < 10.0:
		_clear_visible_world_markers()
		return get_visible_world_markers()

	var cam_pos := cam.global_position
	var screen_bounds := Rect2(Vector2(18.0, 18.0), vp_size - Vector2(36.0, 36.0))
	var candidates: Array[Dictionary] = []
	var carrying_victim := _is_carrying_victim()

	for key_id in _world_markers:
		var m: Dictionary = _world_markers[key_id]
		var wpos: Vector3 = m["pos"]
		var max_d: float = float(m["max_dist"])
		var dist_m := cam_pos.distance_to(wpos)
		if dist_m < 0.35 or dist_m > max_d:
			continue
		if cam.is_position_behind(wpos):
			continue
		var sp := cam.unproject_position(wpos)
		if not screen_bounds.has_point(sp):
			continue
		var u := clampf(dist_m / max_d, 0.0, 1.0)
		var sc := lerpf(1.08, 0.74, u)
		var far_fade := 1.0 - smoothstep(0.72, 1.0, u)
		var near_fade := smoothstep(0.35, 0.95, dist_m)
		var alpha := clampf(near_fade * far_fade * 0.96, 0.0, 0.96)
		# While carrying a victim out to AMR triage, soften non-victim markers so egress sightline stays clear
		if carrying_victim and not String(key_id).begins_with("vic_"):
			alpha *= 0.30
		if alpha <= 0.02:
			continue
		candidates.append({
			"id": m["id"],
			"pos": wpos,
			"screen_pos": sp,
			"dist_m": dist_m,
			"scale": sc,
			"alpha": alpha,
			"color": m["color"],
			"key": m["key"],
			"caption": m["caption"],
			"label": m["label"],
			"phase": m["phase"],
		})

	candidates.sort_custom(func(a: Dictionary, b: Dictionary) -> bool:
		return float(a["dist_m"]) < float(b["dist_m"])
	)
	if candidates.size() > MAX_VISIBLE_WORLD_MARKERS:
		candidates.resize(MAX_VISIBLE_WORLD_MARKERS)

	_visible_world_markers = candidates
	if _reticle_draw != null and is_instance_valid(_reticle_draw):
		_reticle_draw.world_markers = _visible_world_markers
		_reticle_draw.pulse = _pulse_t
		if not _visible_world_markers.is_empty():
			_reticle_draw.queue_redraw()
	return get_visible_world_markers()


func get_hovered_info() -> Dictionary:
	var found := (hovered_node != null and is_instance_valid(hovered_node)) or not hovered_label.is_empty()
	return {
		"found": found,
		"node": hovered_node if is_instance_valid(hovered_node) else null,
		"kind": hovered_kind,
		"label": hovered_label,
		"dist_m": hovered_dist_m,
	}


func get_highlighted_mesh_count() -> int:
	return _highlighted_entries.size()


func clear_highlight() -> void:
	_restore_highlighted_meshes()
	if _proxy_halo != null and is_instance_valid(_proxy_halo):
		_proxy_halo.visible = false
	_active_target_key = ""
	hovered_node = null
	hovered_label = ""
	hovered_kind = ""
	hovered_dist_m = 0.0
	_sync_reticle(false, COLOR_AMBER, "")


func _exit_tree() -> void:
	clear_highlight()
	_clear_visible_world_markers()


func _process(delta: float) -> void:
	if not _is_setup:
		return
	_pulse_t += delta
	_sibling_poll_t += delta
	if _sibling_poll_t >= SIBLING_POLL_INTERVAL:
		_sibling_poll_t = 0.0
		_refresh_siblings()

	if player == null or not is_instance_valid(player) or not player.is_active or player.is_god_mode:
		if not _active_target_key.is_empty() or hovered_node != null or not hovered_label.is_empty():
			clear_highlight()
		_clear_visible_world_markers()
		if _reticle_layer != null:
			_reticle_layer.visible = false
		return

	var allow_reticle := reticle_enabled and (not _photo_mode_active) and (not player.input_blocked) and (not player.external_camera) and (not player.require_mouse_capture or Input.mouse_mode == Input.MOUSE_MODE_CAPTURED)
	if _reticle_layer != null:
		_reticle_layer.visible = allow_reticle

	update_hover_now()
	if allow_reticle:
		update_world_markers_now()
	else:
		_clear_visible_world_markers()


## Runs a single crosshair raycast and updates highlight state immediately (also callable in headless tests).
func update_hover_now() -> Dictionary:
	if player == null or not is_instance_valid(player) or not is_inside_tree():
		clear_highlight()
		return get_hovered_info()
	var w3d := get_world_3d()
	if w3d == null or w3d.direct_space_state == null:
		clear_highlight()
		return get_hovered_info()

	var ray := player.get_crosshair_ray()
	var origin: Vector3 = ray.get("origin", player.global_position + Vector3.UP * 1.55)
	var dir: Vector3 = (ray.get("dir", -player.global_transform.basis.z) as Vector3).normalized()
	if dir.length_squared() < 0.001:
		clear_highlight()
		return get_hovered_info()

	var exclude: Array[RID] = [player.get_rid()]
	if is_instance_valid(player.carried_object):
		exclude.append(player.carried_object.get_rid())

	var q := PhysicsRayQueryParameters3D.create(origin, origin + dir * ray_range, RAY_MASK, exclude)
	var hit := w3d.direct_space_state.intersect_ray(q)
	var hit_dist := ray_range
	if not hit.is_empty():
		hit_dist = origin.distance_to(hit.get("position", origin) as Vector3)

	# High-priority visual-only targets that sit cleanly in front of any wall/floor hit:
	# 1) Unrescued VictimSearchAndRescue victim directly under crosshair (never through walls)
	var vic_target := _check_victim_ray(origin, dir, hit_dist)
	if not vic_target.is_empty():
		_apply_resolved_target(vic_target)
		return get_hovered_info()

	# 2) Lowered Engine 9 Officer-Side Hydraulic Zico Ladder Rack (visual-only GLB swing arm)
	var rack_target := _check_lowered_ladder_rack_ray(origin, dir, hit_dist)
	if not rack_target.is_empty():
		_apply_resolved_target(rack_target)
		return get_hovered_info()

	if hit.is_empty():
		var pole_target := _check_fire_pole_ray(origin, dir)
		if not pole_target.is_empty():
			_apply_resolved_target(pole_target)
			return get_hovered_info()
		if not _active_target_key.is_empty() or hovered_node != null or not hovered_label.is_empty():
			clear_highlight()
		return get_hovered_info()

	var collider := hit.get("collider") as Node
	var hit_pos: Vector3 = hit.get("position", origin)
	var resolved := _resolve_interactive_target(collider, hit_pos, origin, dir, hit_dist)
	if resolved.is_empty():
		# Even when hitting a floor/wall behind the pole, check if pole lies closer along the ray
		var pole_t := _check_fire_pole_ray(origin, dir, hit_dist)
		if not pole_t.is_empty():
			_apply_resolved_target(pole_t)
			return get_hovered_info()
		if not _active_target_key.is_empty() or hovered_node != null or not hovered_label.is_empty():
			clear_highlight()
		return get_hovered_info()

	_apply_resolved_target(resolved)
	return get_hovered_info()


# =============================================================================
# SIBLING DISCOVERY & PRIORITY ARBITRATION (NEVER FIGHTS VICTIM / EMS [E])
# =============================================================================

func _refresh_siblings() -> void:
	if not is_inside_tree():
		return
	var parent_n := get_parent()
	if parent_n == null:
		return
	var need_any := (
		not is_instance_valid(_victim_rescue)
		or not is_instance_valid(_ems_ctrl)
		or not is_instance_valid(_pump_panel)
		or not is_instance_valid(_yard_physics)
		or not is_instance_valid(_radial_pad)
		or not is_instance_valid(_e9_node)
		or not is_instance_valid(_e9_real)
	)
	if not need_any:
		return
	for ch in parent_n.get_children():
		if ch == self:
			continue
		if not is_instance_valid(_e9_node) and ch is Engine9Controller:
			_e9_node = ch as Engine9Controller
		elif not is_instance_valid(_victim_rescue) and ch.has_method("get_victim_heat_signatures") and ch.has_method("get_prompt_for_player"):
			_victim_rescue = ch
		elif not is_instance_valid(_ems_ctrl) and ch.has_method("interact_ems") and ch.has_method("get_vehicle_safety_state"):
			_ems_ctrl = ch
		elif not is_instance_valid(_pump_panel) and ch.has_method("get_pump_panel_world_pos") and ch.has_method("get_all_discharge_pressures"):
			_pump_panel = ch
		elif not is_instance_valid(_yard_physics) and ch.has_method("get_door_prompt_near") and ch.has_method("breach_door_near"):
			_yard_physics = ch
		elif not is_instance_valid(_radial_pad) and ch.has_method("format_prompt") and ch.has_method("is_wheel_open"):
			_radial_pad = ch
	if is_instance_valid(_e9_node) and not is_instance_valid(_e9_real):
		var piv: Node3D = _e9_node.visual_pivot if _e9_node.visual_pivot != null else _e9_node
		_ensure_engine9_cache(_e9_node, piv)


func _is_carrying_victim() -> bool:
	return is_instance_valid(_victim_rescue) and _victim_rescue.has_method("is_carrying") and bool(_victim_rescue.call("is_carrying"))


func _get_priority_e_owner() -> String:
	## Returns "victim_carry", "victim", "ems", or "" so InteractionHighlighter never fights
	## with active `victim_search_and_rescue` or `extrication_and_ems` [E] prompts.
	if player == null or not is_instance_valid(player):
		return ""
	var ppos := player.global_position
	if is_instance_valid(_victim_rescue):
		if _victim_rescue.has_method("is_carrying") and bool(_victim_rescue.call("is_carrying")):
			return "victim_carry"
		if _victim_rescue.has_method("get_prompt_for_player"):
			var vp: Dictionary = _victim_rescue.call("get_prompt_for_player", ppos)
			if bool(vp.get("found", false)):
				return "victim"
	if is_instance_valid(_ems_ctrl) and _ems_ctrl.has_method("get_prompt_for_player"):
		var ep: Dictionary = _ems_ctrl.call("get_prompt_for_player", ppos, player.equipped_tool_id)
		if bool(ep.get("found", false)):
			return "ems"
	return ""


func _format_for_input_device(raw_prompt: String) -> String:
	if raw_prompt.is_empty():
		return raw_prompt
	if is_instance_valid(_radial_pad) and _radial_pad.has_method("format_prompt"):
		return str(_radial_pad.call("format_prompt", raw_prompt))
	return raw_prompt


# =============================================================================
# MATERIAL & RETICLE BUILDERS
# =============================================================================

func _build_rim_materials() -> void:
	_rim_shader = Shader.new()
	_rim_shader.code = FRESNEL_SHADER_CODE
	_rim_amber = _make_rim_mat(COLOR_AMBER)
	_rim_cyan = _make_rim_mat(COLOR_CYAN)
	_rim_emerald = _make_rim_mat(COLOR_EMERALD)
	_rim_urgent = _make_rim_mat(COLOR_URGENT)


func _make_rim_mat(col: Color) -> ShaderMaterial:
	var sm := ShaderMaterial.new()
	sm.shader = _rim_shader
	sm.set_shader_parameter("rim_color", col)
	sm.set_shader_parameter("rim_power", 2.55)
	sm.set_shader_parameter("rim_intensity", 0.90)
	sm.set_shader_parameter("fill_alpha", 0.065)
	return sm


func _build_proxy_halo() -> void:
	var cm := CylinderMesh.new()
	cm.top_radius = 0.24
	cm.bottom_radius = 0.27
	cm.height = 0.88
	cm.radial_segments = 18
	_proxy_halo = MeshInstance3D.new()
	_proxy_halo.name = "Highlight_ProxyHalo"
	_proxy_halo.mesh = cm
	_proxy_halo.material_override = _rim_cyan
	_proxy_halo.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	_proxy_halo.visible = false
	add_child(_proxy_halo)


func _build_reticle_ui() -> void:
	_reticle_layer = CanvasLayer.new()
	_reticle_layer.name = "InteractionReticleLayer"
	_reticle_layer.layer = 18
	add_child(_reticle_layer)

	_reticle_draw = _ReticleOverlay.new()
	_reticle_draw.name = "CrosshairReticle"
	_reticle_layer.add_child(_reticle_draw)


func _rim_for_kind(kind: String) -> ShaderMaterial:
	match kind:
		"hydrant", "pump", "door", "pole", "valve", "ladder_rack":
			return _rim_cyan
		"npc", "bunk", "crew", "ems":
			return _rim_emerald
		"victim", "forcible_door", "extrication":
			return _rim_urgent
		_:
			return _rim_amber


func _color_for_kind(kind: String) -> Color:
	match kind:
		"hydrant", "pump", "door", "pole", "valve", "ladder_rack":
			return COLOR_CYAN
		"npc", "bunk", "crew", "ems":
			return COLOR_EMERALD
		"victim", "forcible_door", "extrication":
			return COLOR_URGENT
		_:
			return COLOR_AMBER


# =============================================================================
# TARGET RESOLUTION (PRIORITY-ORDERED: REGISTERED, EMS/CHOCKS, ENGINE 9 A171, STATION 9, WORLD)
# =============================================================================

func _resolve_interactive_target(collider: Node, hit_pos: Vector3, ray_o: Vector3, ray_d: Vector3, dist_m: float) -> Dictionary:
	if collider == null or not is_instance_valid(collider):
		return {}

	# 1. Explicit registered interactive roots (Bay 1 turnout lockers, Chief C4, Station 9 props)
	var reg := _match_registered_root(collider, hit_pos, dist_m)
	if not reg.is_empty():
		return reg

	# 2. Custom metadata / "interactive" group on collider or ancestor
	var meta_hit := _match_meta_or_group(collider, dist_m)
	if not meta_hit.is_empty():
		return meta_hit

	# 3. Extrication & EMS (Jammed MVC wreck doors, 4-point Step-Chocks, Stryker Power-PRO XT, ScenePatient)
	var ems_hit := _match_extrication_or_ems(collider, hit_pos, dist_m)
	if not ems_hit.is_empty():
		return ems_hit

	# 4. Engine 9 (Unit A171) smart sub-part detection (Waterous Pump Panel, Side Preconnects,
	#    Officer Hydraulic Zico Ladder Rack, Booster Reel, 4-Bay Rear Hose Bed, Roll-Up Bays L1-R3/REAR, Tools, Cab)
	var e9 := _find_ancestor_engine9(collider)
	if e9 != null:
		return _resolve_engine9_part(e9, hit_pos, ray_o, ray_d, dist_m)

	# 5. Chief C4 / Battalion 4 slide-out command tray or command rig
	var chief_hit := _match_chief_c4(collider, dist_m)
	if not chief_hit.is_empty():
		return chief_hit

	# 6. Loose liftable RigidBody3D tools & props
	if collider is RigidBody3D:
		var rb := collider as RigidBody3D
		if not rb.has_meta("no_pickup") and rb.mass <= PlayerController.MAX_LIFT_KG:
			var kind := _classify_prop_kind(rb)
			var lbl := _pretty_label(rb)
			return _make_target("rb_%d" % rb.get_instance_id(), rb, kind, lbl + " [E]", dist_m, [], rb)

	# 7. Station 9 Floor 2 Dormitory Bunks (StaticBody3D collider + sibling bunk GLBs)
	var z0 := world_data.st9_z0 if world_data else 48.60
	var c_name := String(collider.name)
	var c_low := c_name.to_lower()
	if ("livingf2" in c_low or "bunk" in c_low or "dorm" in c_low) and _in_dorm_bounds(hit_pos, z0):
		var bunk_node := _find_nearest_named_node(collider.get_parent(), ["bunk_bed", "bunk", "bed"], hit_pos, 2.3)
		var target_n: Node3D = bunk_node if bunk_node else (collider as Node3D)
		return _make_target("bunk_%d" % (target_n.get_instance_id() if target_n else 0), target_n, "bunk",
			"Station 9 Dorm Bunk — Sleep / Nap [E]", dist_m, [], bunk_node)

	# 8. Station 9 Bay 1 Turnout Lockers (locker bank collider + turnout GLBs)
	if ("locker" in c_low or "turnout" in c_low or ("hero_solidprops" in c_low and _in_locker_bounds(hit_pos, z0))):
		var locker_n: Node3D = null
		var mesh_src: Node = null
		if "locker" in c_low or "turnout" in c_low:
			locker_n = collider as Node3D
			mesh_src = collider
		else:
			locker_n = _find_nearest_named_in_world(["firefighter_turnout", "firefighter_helmet", "locker"], hit_pos, 1.8)
			mesh_src = locker_n
		var l_lbl := _pretty_label(locker_n) if locker_n != null else "Station 9 Bay 1 Turnout Locker"
		if not ("locker" in l_lbl.to_lower()):
			l_lbl = "Bay 1 Turnout Locker"
		return _make_target("locker_%d" % (locker_n.get_instance_id() if locker_n else 1),
			locker_n if locker_n else (collider as Node3D), "locker", l_lbl + " [E / B]", dist_m, [], mesh_src)

	# 9. Portland Fire Hydrants (dedicated hero hydrant OR any of the 641 MultiMesh hydrants via WorldData!)
	var hyd_hit := _match_hydrant(collider, hit_pos, dist_m)
	if not hyd_hit.is_empty():
		return hyd_hit

	# 10. Doors (Bay 1 overhead door, V16 walk-in forcible-entry doors, interior doors)
	var door_hit := _match_door(collider, hit_pos, dist_m)
	if not door_hit.is_empty():
		return door_hit

	# 11. Hose couplings / nozzles / gear racks
	var gear_hit := _match_hose_or_gear(collider, hit_pos, dist_m)
	if not gear_hit.is_empty():
		return gear_hit

	# 12. Living NPCs, Cyclists & Station 9 Crew
	var npc_hit := _match_npc(collider, hit_pos, dist_m)
	if not npc_hit.is_empty():
		return npc_hit

	return {}


func _match_registered_root(collider: Node, hit_pos: Vector3, dist_m: float) -> Dictionary:
	for i in range(_registered_roots.size() - 1, -1, -1):
		var entry := _registered_roots[i]
		var root := entry["root"] as Node
		if not is_instance_valid(root):
			_registered_roots.remove_at(i)
			continue
		if collider == root or root.is_ancestor_of(collider):
			var target_node: Node3D = (collider as Node3D) if (collider is Node3D) else (root as Node3D)
			var kind: String = entry["kind"]
			var label: String = entry["label"]
			if label.is_empty() and target_node != null:
				label = _pretty_label(target_node)
			var key := "reg_%d_%d" % [root.get_instance_id(), target_node.get_instance_id() if target_node else 0]
			var mesh_root: Node = target_node if target_node != null else root
			return _make_target(key, target_node, kind, label, dist_m, [], mesh_root, root)
		# Support visual-only registered root positioned right at the ray hit point
		if root is Node3D and not (root is PhysicsBody3D):
			var r3 := root as Node3D
			if r3.is_inside_tree() and r3.global_position.distance_to(hit_pos) <= 1.15:
				return _make_target("regpos_%d" % r3.get_instance_id(), r3, entry["kind"], entry["label"], dist_m, [], r3)
	return {}


func _match_meta_or_group(collider: Node, dist_m: float) -> Dictionary:
	var n: Node = collider
	var hops := 0
	while n != null and hops < 5:
		if n.has_meta("interactive_kind") or n.is_in_group("interactive"):
			var kind := str(n.get_meta("interactive_kind", "prop")).to_lower()
			var lbl := str(n.get_meta("interactive_label", ""))
			if lbl.is_empty():
				lbl = _pretty_label(n)
			var n3 := n as Node3D
			return _make_target("meta_%d" % n.get_instance_id(), n3, kind, lbl, dist_m, [], n)
		n = n.get_parent()
		hops += 1
	return {}


func _match_extrication_or_ems(collider: Node, hit_pos: Vector3, dist_m: float) -> Dictionary:
	var cur: Node = collider
	var hops := 0
	while cur != null and hops < 5:
		var nm := String(cur.name).to_lower()
		if "stepchock" in nm or "step_chock" in nm:
			return _make_target("ems_chocks_%d" % cur.get_instance_id(), cur as Node3D, "step_chocks",
				"4-Point Step-Chocks — Wreck Stabilized", dist_m, [], cur)
		if "stryker" in nm or "stretcher" in nm or "emspatient" in nm or "scenepatient" in nm:
			var ems_lbl := "Stryker EMS Patient [E]"
			if is_instance_valid(_ems_ctrl) and _ems_ctrl.has_method("get_stretcher_state"):
				var st: Dictionary = _ems_ctrl.call("get_stretcher_state")
				var stg := int(st.get("stage", 0))
				match stg:
					3: ems_lbl = "EMS Patient — Rapid Trauma Triage [E]"
					4: ems_lbl = "Stabilizing Patient…"
					5: ems_lbl = "Stryker Power-PRO XT — Load to AMR 309 [E]"
					6, 7: ems_lbl = "Stryker Power-PRO XT — Packaged for AMR 309"
			return _make_target("ems_cot_%d" % cur.get_instance_id(), cur as Node3D, "ems", ems_lbl, dist_m, [], cur)
		cur = cur.get_parent()
		hops += 1

	# Check jammed MVC vehicle door proximity via ExtricationAndEMSController -> CrashPhysics
	if is_instance_valid(_ems_ctrl):
		var cp: Node = _ems_ctrl.get("crash_physics") as Node
		if is_instance_valid(cp) and cp.has_method("get_nearest_trapped_door"):
			var door: Dictionary = cp.call("get_nearest_trapped_door", hit_pos, 2.2)
			if bool(door.get("found", false)) and not bool(door.get("opened", false)):
				var safety: Dictionary = _ems_ctrl.call("get_vehicle_safety_state") if _ems_ctrl.has_method("get_vehicle_safety_state") else {}
				var stab := bool(door.get("stabilized", safety.get("stabilized", false)))
				var batt := bool(door.get("battery_disconnected", safety.get("battery_disconnected", false)))
				var is_ev := bool(door.get("is_ev", safety.get("is_ev", false)))
				var lbl := ""
				if not stab:
					lbl = "Jammed MVC Wreck — Wedge 4-Pt Step-Chocks [E]"
				elif not batt:
					lbl = "Wreck Stabilized — Isolate %s SRS Hazard [E]" % ("12V / EV HV" if is_ev else "12V Battery")
				elif player != null and player.equipped_tool_id == "holmatro":
					lbl = "Holmatro Pentheon Extrication Cut [LMB]"
				else:
					lbl = "Wreck Secured — Holmatro Jaws of Life [Shift+H]"
				var vid := int(door.get("vehicle_id", 0))
				return _make_target("ems_wreck_%d_%d_%d" % [vid, int(stab), int(batt)], collider as Node3D, "extrication", lbl, dist_m, [], collider)
	return {}


func _check_victim_ray(origin: Vector3, dir: Vector3, max_d: float) -> Dictionary:
	if not is_instance_valid(_victim_rescue) or not _victim_rescue.has_method("get_victim_heat_signatures"):
		return {}
	if _is_carrying_victim():
		return {}
	var sigs: Array = _victim_rescue.call("get_victim_heat_signatures")
	if sigs.is_empty():
		return {}
	var best_v: Dictionary = {}
	var best_ray_d := 0.58
	var best_dist := minf(ray_range, max_d + 0.35)
	for raw_v in sigs:
		if not (raw_v is Dictionary):
			continue
		var v: Dictionary = raw_v as Dictionary
		if bool(v.get("rescued", false)) or bool(v.get("carried", false)):
			continue
		var vpos: Vector3 = v.get("pos", Vector3.ZERO)
		var to := vpos - origin
		var along := to.dot(dir)
		if along < 0.25 or along > best_dist:
			continue
		var perp := vpos.distance_to(origin + dir * along)
		if perp < best_ray_d:
			best_ray_d = perp
			best_dist = along
			best_v = v
	if best_v.is_empty():
		return {}
	var vname := str(best_v.get("name", "Civilian"))
	var room := str(best_v.get("room_hint", ""))
	var lbl := ("Victim — %s (%s) [E]" % [vname, room]) if not room.is_empty() else ("Victim — %s [E]" % vname)
	var vpos_out: Vector3 = best_v.get("pos", Vector3.ZERO)
	# Resolve the victim's actual MeshInstance3D child so Fresnel wraps their body instead of a proxy cylinder
	var v_node: Node3D = null
	var best_nd := 1.4
	for ch in _victim_rescue.get_children():
		if ch is MeshInstance3D and (ch as MeshInstance3D).visible and ch.get_meta("thermal_kind", "") == "victim":
			var d_n := (ch as Node3D).global_position.distance_to(vpos_out)
			if d_n < best_nd:
				best_nd = d_n
				v_node = ch as Node3D
	var res := _make_target("victim_%s" % vname, v_node, "victim", lbl, best_dist, [], v_node)
	res["proxy_pos"] = vpos_out + Vector3.UP * 0.22
	return res


func _check_lowered_ladder_rack_ray(origin: Vector3, dir: Vector3, max_d: float) -> Dictionary:
	if not is_instance_valid(_e9_real) or not _e9_real.has_method("is_ladder_rack_lowered"):
		return {}
	var lowered := bool(_e9_real.call("is_ladder_rack_lowered"))
	var moving := _e9_real.has_method("is_ladder_rack_moving") and bool(_e9_real.call("is_ladder_rack_moving"))
	if not lowered and not moving:
		return {}
	if not _e9_real.has_method("get_lowered_rack_position"):
		return {}
	var rpos: Vector3 = _e9_real.call("get_lowered_rack_position")
	var to := rpos - origin
	var along := to.dot(dir)
	if along < 0.35 or along > minf(ray_range, max_d + 0.45):
		return {}
	if rpos.distance_to(origin + dir * along) > 0.95:
		return {}
	var lbl := "Zico Hydraulic Rack — Cycling… [Shift+L]" if moving \
		else "Officer Zico Rack Lowered [E] · Raise [Shift+L]"
	var res := _make_target("e9_rack_lowered_%d" % int(moving), _e9_rack_node, "ladder_rack", lbl, along, [], _e9_rack_node)
	res["proxy_pos"] = rpos
	return res


func _find_ancestor_engine9(node: Node) -> Engine9Controller:
	var cur: Node = node
	var hops := 0
	while cur != null and hops < 6:
		if cur is Engine9Controller:
			return cur as Engine9Controller
		cur = cur.get_parent()
		hops += 1
	return null


func _ensure_engine9_cache(e9: Engine9Controller, piv: Node3D) -> void:
	var eid := e9.get_instance_id()
	if _cached_e9_id == eid and is_instance_valid(_e9_comp):
		return
	_cached_e9_id = eid
	_e9_comp = piv.find_child("Engine9_Compartments", false, false) as Engine9Compartments
	_e9_real = piv.find_child("Engine9_RealEquipment", false, false)
	_e9_pump_node = piv.find_child("PumpPanel_A171_Real", true, false) as Node3D
	if _e9_pump_node == null:
		_e9_pump_node = piv.find_child("Engine9_V10_PumpPanel_L2", true, false) as Node3D
	if _e9_pump_node == null:
		_e9_pump_node = piv.find_child("Engine9_PumpPanel_Root", true, false) as Node3D
	if _e9_pump_node == null:
		_e9_pump_node = _find_child_substr(piv, ["pump_panel", "pump"])
	_e9_drv_pre = piv.find_child("Preconnect_Driver_Panel", true, false) as Node3D
	_e9_off_pre = piv.find_child("Preconnect_Officer_Panel", true, false) as Node3D
	_e9_booster = piv.find_child("Booster_Reel_Officer", true, false) as Node3D
	_e9_rack_node = piv.find_child("LadderRack_ArmPivot", true, false) as Node3D
	if _e9_rack_node == null:
		_e9_rack_node = piv.find_child("LadderRack_Frame", true, false) as Node3D
	_e9_rear_beds = piv.find_child("Rear_HoseBeds", true, false) as Node3D
	if _e9_rear_beds == null:
		_e9_rear_beds = _find_child_substr(piv, ["rear_hosebed", "rear_bed", "supply"])


func _resolve_engine9_part(e9: Engine9Controller, hit_pos: Vector3, ray_o: Vector3, ray_d: Vector3, dist_m: float) -> Dictionary:
	var piv: Node3D = e9.visual_pivot if e9.visual_pivot != null else e9
	_ensure_engine9_cache(e9, piv)
	var lp := piv.to_local(hit_pos)

	# 1A. Driver-Side Straight-Out 1¾" Preconnect #1 (Teal/Green 200 ft) above the A171 Pump Panel
	if lp.x <= -0.75 and lp.z >= -1.62 and lp.z <= -0.88 and lp.y >= 1.70 and lp.y <= 2.38:
		var deployed1 := is_instance_valid(_e9_real) and _e9_real.has_method("is_preconnect_deployed") and bool(_e9_real.call("is_preconnect_deployed", "preconnect_1"))
		var lbl1 := "Driver 1¾\" Preconnect #1 (Teal · Repack) [E]" if deployed1 else "Driver 1¾\" Preconnect #1 (Teal 200 ft) [E]"
		return _make_target("e9_pre1_%d" % int(deployed1), _e9_drv_pre if is_instance_valid(_e9_drv_pre) else e9,
			"hose", lbl1, dist_m, [], _e9_drv_pre)

	# 1B. Waterous A171 500-Gal Stainless Exterior Pump Panel (Driver side behind cab: Y ~ 0.65..1.70, Z ~ -1.85..-0.55)
	if lp.x <= -0.75 and lp.z >= -1.85 and lp.z <= -0.55 and lp.y >= 0.65 and lp.y < 1.70:
		var pump_lbl := "Waterous A171 500-Gal Pump Panel [E / P]"
		if is_instance_valid(_pump_panel):
			var psi_val: Variant = _pump_panel.get("master_discharge_psi")
			var gal_val: Variant = _pump_panel.get("tank_gal")
			if psi_val != null and gal_val != null:
				pump_lbl = "Waterous A171 Pump (%d PSI · %d Gal) [E / P]" % [roundi(float(psi_val)), roundi(float(gal_val))]
		return _make_target("e9_pump", _e9_pump_node if is_instance_valid(_e9_pump_node) else e9,
			"pump", pump_lbl, dist_m, [], _e9_pump_node)

	# 2A. Officer Upper 1" Red Rubber Booster Reel (X >= 0.68, Y >= 2.02, Z in [-1.35..-0.50])
	if lp.x >= 0.68 and lp.y >= 2.02 and lp.y <= 3.10 and lp.z >= -1.35 and lp.z <= -0.50:
		var dep_b := is_instance_valid(_e9_real) and _e9_real.has_method("is_preconnect_deployed") and bool(_e9_real.call("is_preconnect_deployed", "booster_reel"))
		var lbl_b := "Officer 1\" Booster Reel (Rewind) [E]" if dep_b else "Officer 1\" Red Booster Reel (150 ft) [E]"
		return _make_target("e9_booster_%d" % int(dep_b), _e9_booster if is_instance_valid(_e9_booster) else e9,
			"hose", lbl_b, dist_m, [], _e9_booster)

	# 2B. Officer-Side Straight-Out Preconnects #2 (Yellow) & #3 (Red/Pink)
	if lp.x >= 0.75 and lp.y >= 1.32 and lp.y < 2.02 and lp.z >= -1.62 and lp.z <= -0.82:
		var is_p3 := lp.z < -1.210
		var pid := "preconnect_3" if is_p3 else "preconnect_2"
		var dep_p := is_instance_valid(_e9_real) and _e9_real.has_method("is_preconnect_deployed") and bool(_e9_real.call("is_preconnect_deployed", pid))
		var lbl_p := ("Officer 1¾\" Preconnect #3 (Red/Pink%s) [E]" % (" · Repack" if dep_p else " 200 ft")) if is_p3 \
			else ("Officer 1¾\" Preconnect #2 (Yellow%s) [E]" % (" · Repack" if dep_p else " 200 ft"))
		return _make_target("e9_%s_%d" % [pid, int(dep_p)], _e9_off_pre if is_instance_valid(_e9_off_pre) else e9,
			"hose", lbl_p, dist_m, [], _e9_off_pre)

	# 3. Officer-Side Hydraulic Zico Drop-Down Ladder Rack (stowed upper right body, Z in [-0.15..4.65])
	if lp.x >= 0.76 and lp.y >= 1.72 and lp.z >= -0.15 and lp.z <= 4.65:
		var rack_down := is_instance_valid(_e9_real) and _e9_real.has_method("is_ladder_rack_lowered") and bool(_e9_real.call("is_ladder_rack_lowered"))
		var rack_mov := is_instance_valid(_e9_real) and _e9_real.has_method("is_ladder_rack_moving") and bool(_e9_real.call("is_ladder_rack_moving"))
		var r_lbl := "Zico Hydraulic Rack — Cycling… [Shift+L]" if rack_mov \
			else ("Officer Zico Rack Lowered [E] · Raise [Shift+L]" if rack_down \
			else "Officer Zico Ladder Rack [Shift+L] · Grab 24' [E]")
		return _make_target("e9_rack_%d_%d" % [int(rack_down), int(rack_mov)],
			_e9_rack_node if is_instance_valid(_e9_rack_node) else e9, "ladder_rack", r_lbl, dist_m, [], _e9_rack_node)

	# 4. Rear 4-Bay Hose Bed (1¾" Attack / 2½" Heavy / Dual 3" Hydrant Supply w/ Gates: Y >= 2.05, Z >= 3.05)
	if lp.y >= 2.05 and lp.z >= 3.05:
		return _make_target("e9_rear_bed", _e9_rear_beds if is_instance_valid(_e9_rear_beds) else e9,
			"hose", "Engine 9 4-Bay Rear Hose Bed (1¾\" / 2½\" / 3\" Supply) [E]", dist_m, [], _e9_rear_beds)

	# 5. Roll-Up Tool Compartments (L1-L3, R1-R3, REAR) & Open-Bay Mounted Tools
	if is_instance_valid(_e9_comp) and not _e9_comp.bays.is_empty():
		var best_bay: Engine9Compartments.Bay = null
		var best_d := 1.45
		for b in _e9_comp.bays:
			if b == null or b.root == null:
				continue
			var b_local := b.root.to_local(hit_pos)
			var hw := b.size.x * 0.5 + 0.16
			if absf(b_local.x) <= hw and b_local.y >= -0.15 and b_local.y <= b.size.y + 0.18 and absf(b_local.z) <= 0.72:
				var d := Vector2(b_local.x, b_local.y - b.size.y * 0.5).length()
				if d < best_d:
					best_d = d
					best_bay = b
		if best_bay != null:
			# If bay is open, check if crosshair aims directly at a mounted tool inside
			if best_bay.is_open and not best_bay.slots.is_empty():
				var best_tool_node: Node3D = null
				var best_tool_id: String = ""
				var best_td := 0.52
				for sl in best_bay.slots:
					if sl.count <= 0:
						continue
					for rn in sl.rack:
						if not is_instance_valid(rn) or not rn.visible:
							continue
						var td := _point_to_ray_dist(rn.global_position, ray_o, ray_d)
						if td < best_td:
							best_td = td
							best_tool_node = rn
							best_tool_id = sl.tool_id
				if best_tool_node != null:
					var tinfo: Dictionary = Engine9Compartments.TOOLS.get(best_tool_id, {})
					var tname := str(tinfo.get("name", best_tool_id.capitalize()))
					return _make_target("e9_tool_%s_%s" % [best_bay.id, best_tool_id], best_tool_node, "tool",
						"%s (Bay %s) [E]" % [tname, best_bay.id], dist_m, [], best_tool_node)
			var state_verb := "Close" if best_bay.is_open else "Open"
			return _make_target("e9_bay_%s_%d" % [best_bay.id, int(best_bay.is_open)], best_bay.root, "compartment",
				"Bay %s — %s (%s) [E]" % [best_bay.id, best_bay.label, state_verb], dist_m, [], best_bay.root)

	# 6. Front Pierce Enforcer Cab / Door fallback
	if lp.z < -1.80:
		return _make_target("e9_cab", e9, "rig", "Engine 9 Pierce Enforcer Cab [F]", dist_m, [], e9.exterior_pierce)

	return _make_target("e9_rig", e9, "rig", "Portland Fire Engine 9 (A171) [F]", dist_m, [], e9.exterior_pierce)


func _match_chief_c4(collider: Node, dist_m: float) -> Dictionary:
	var cur: Node = collider
	var hops := 0
	while cur != null and hops < 5:
		var nm := String(cur.name).to_lower()
		if "chief_c4" in nm or "chiefc4" in nm or "command_tray" in nm or "slide_tray" in nm or "battalion" in nm or cur.is_in_group("chief_c4"):
			var is_tray := ("tray" in nm or "board" in nm or "command" in nm)
			var lbl := "Chief C4 Slide-Out Command Tray [E]" if is_tray else "Battalion Chief 4 Rig [E]"
			var n3 := cur as Node3D
			return _make_target("chief_%d" % cur.get_instance_id(), n3, "chief_tray", lbl, dist_m, [], cur)
		cur = cur.get_parent()
		hops += 1
	return {}


func _match_hydrant(collider: Node, hit_pos: Vector3, dist_m: float) -> Dictionary:
	var cur: Node = collider
	var hops := 0
	while cur != null and hops < 4:
		var nm := String(cur.name).to_lower()
		if "hydrant" in nm or cur.is_in_group("hydrant"):
			return _make_target("hyd_%d" % cur.get_instance_id(), cur as Node3D, "hydrant",
				"Portland Fire Hydrant — Connect Supply [E]", dist_m, [], cur)
		cur = cur.get_parent()
		hops += 1

	# Check WorldData official 641 Portland curb hydrants (covers MultiMesh + streamed Layer-5 colliders!)
	if world_data != null and collider is CollisionObject3D:
		var co := collider as CollisionObject3D
		if (co.collision_layer & 16) != 0:
			var hyd := world_data.find_nearest_hydrant(hit_pos.x, hit_pos.z)
			if float(hyd.get("dist_m", 999.0)) <= 1.15:
				var hpos: Vector3 = hyd["pos"]
				if absf(hit_pos.y - hpos.y) <= 1.55:
					var hero_hyd := _find_nearest_named_in_world(["fire_hydrant", "hydrant"], hpos, 1.35)
					var res := _make_target("hyd_wd_%d_%d" % [int(round(hpos.x * 2.0)), int(round(hpos.z * 2.0))],
						hero_hyd if hero_hyd != null else (collider as Node3D), "hydrant",
						"Portland Fire Hydrant — Connect 3\"/5\" Supply [E]", dist_m, [], hero_hyd)
					if hero_hyd == null:
						res["proxy_pos"] = hpos + Vector3(0.0, 0.44, 0.0)
					return res
	return {}


func _match_door(collider: Node, hit_pos: Vector3, dist_m: float) -> Dictionary:
	var cur: Node = collider
	var hops := 0
	while cur != null and hops < 4:
		var nm := String(cur.name).to_lower()
		if "bay1_overheaddoor" in nm or "bay1_door" in nm:
			return _make_target("door_%d" % cur.get_instance_id(), cur as Node3D, "door",
				"Station 9 Bay 1 Overhead Door [G]", dist_m, [], cur)
		if "walkindoor" in nm or "doorleaf" in nm:
			var d_prompt := ""
			if is_instance_valid(_yard_physics) and _yard_physics.has_method("get_door_prompt_near"):
				d_prompt = str(_yard_physics.call("get_door_prompt_near", hit_pos))
			if "force" in d_prompt.to_lower() or "lmb" in d_prompt.to_lower():
				return _make_target("fdoor_%d" % cur.get_instance_id(), cur as Node3D, "forcible_door",
					"Locked Entry Door — Force w/ Halligan / Axe [LMB]", dist_m, [], cur)
			var verb := "Close Entry Door [E]" if "close" in d_prompt.to_lower() else "Open Entry Door [E]"
			return _make_target("wdoor_%d_%s" % [cur.get_instance_id(), verb], cur as Node3D, "door",
				verb, dist_m, [], cur)
		if "door" in nm or "gate" in nm or "hatch" in nm or cur.is_in_group("door"):
			if not ("outdoor" in nm or "indoor" in nm):
				return _make_target("door_%d" % cur.get_instance_id(), cur as Node3D, "door",
					_pretty_label(cur) + " [E]", dist_m, [], cur)
		cur = cur.get_parent()
		hops += 1
	return {}


func _match_hose_or_gear(collider: Node, hit_pos: Vector3, dist_m: float) -> Dictionary:
	var cur: Node = collider
	var hops := 0
	while cur != null and hops < 4:
		var nm := String(cur.name).to_lower()
		if "hose" in nm or "coupling" in nm or "storz" in nm or "nozzle" in nm or "wye" in nm or cur.is_in_group("hose"):
			return _make_target("hose_%d" % cur.get_instance_id(), cur as Node3D, "hose",
				_pretty_label(cur) + " [E]", dist_m, [], cur)
		if "pfr_gear_solid" in nm:
			var gear_n := _find_nearest_named_node(cur.get_parent(), ["scba", "hose", "axe", "pike", "halligan", "hook"], hit_pos, 1.8)
			if gear_n != null:
				return _make_target("pfrgear_%d" % gear_n.get_instance_id(), gear_n, "gear",
					_pretty_label(gear_n) + " [E]", dist_m, [], gear_n)
		if "fire_axe" in nm or "halligan" in nm or "pike_pole" in nm or "ny_hook" in nm or "scba" in nm or "extinguisher" in nm:
			return _make_target("tool_%d" % cur.get_instance_id(), cur as Node3D, "tool",
				_pretty_label(cur) + " [E]", dist_m, [], cur)
		cur = cur.get_parent()
		hops += 1
	return {}


func _match_npc(collider: Node, hit_pos: Vector3, dist_m: float) -> Dictionary:
	var cur: Node = collider
	var hops := 0
	while cur != null and hops < 4:
		var nm := String(cur.name).to_lower()
		if nm.begins_with("npc_") or nm.begins_with("cyclist_") or "firefighter_" in nm or cur.is_in_group("npc") or cur.is_in_group("crew"):
			var lbl := "PF&R Crew Member [E]" if "firefighter" in nm or cur.is_in_group("crew") else "Portland Resident [E]"
			return _make_target("npc_%d" % cur.get_instance_id(), cur as Node3D, "npc", lbl, dist_m, [], cur)
		cur = cur.get_parent()
		hops += 1

	# Station 9 static apron/bay firefighters & sidewalk NPCs inside Hero_SolidPropsAndNPCs_Layer5
	if "hero_solidprops" in String(collider.name).to_lower():
		var npc_vis := _find_nearest_named_in_world(["firefighter_male", "firefighter_female", "npc_"], hit_pos, 1.35)
		if npc_vis != null:
			var nlow := String(npc_vis.name).to_lower()
			var lbl := "PF&R Station 9 Crew" if "firefighter" in nlow else "Portland Pedestrian"
			return _make_target("heronpc_%d" % npc_vis.get_instance_id(), npc_vis, "npc", lbl, dist_m, [], npc_vis)
	return {}


func _check_fire_pole_ray(origin: Vector3, dir: Vector3, max_d: float = -1.0) -> Dictionary:
	if world_data == null:
		return {}
	var lim := ray_range if max_d < 0.0 else minf(ray_range, max_d)
	var z0 := world_data.st9_z0
	var pole_a := Vector3(FIRE_POLE_XZ.x, z0 + 0.3, FIRE_POLE_XZ.y)
	var pole_b := Vector3(FIRE_POLE_XZ.x, z0 + 6.5, FIRE_POLE_XZ.y)
	var ray_b := origin + dir * lim
	var closest := Geometry3D.get_closest_points_between_segments(origin, ray_b, pole_a, pole_b)
	if closest.size() < 2:
		return {}
	var p_ray: Vector3 = closest[0]
	var p_pole: Vector3 = closest[1]
	if p_ray.distance_to(p_pole) <= 0.42:
		var d := origin.distance_to(p_ray)
		if d <= lim:
			var res := _make_target("st9_fire_pole", null, "pole", "Station 9 Brass Fire Pole [E]", d, [], null)
			res["proxy_pos"] = p_pole
			return res
	return {}


# =============================================================================
# HIGHLIGHT APPLICATION & NON-DESTRUCTIVE RESTORATION (LAZY MESH COLLECTION)
# =============================================================================

func _make_target(key: String, node: Node3D, kind: String, label: String, dist_m: float, meshes: Array = [], mesh_root: Node = null, fallback_mesh_root: Node = null) -> Dictionary:
	return {
		"key": key,
		"node": node,
		"kind": kind,
		"label": label,
		"dist_m": dist_m,
		"meshes": meshes,
		"mesh_root": mesh_root,
		"fallback_mesh_root": fallback_mesh_root,
	}


func _apply_resolved_target(target: Dictionary) -> void:
	var key: String = target["key"]
	var node: Node3D = target.get("node") as Node3D
	var kind: String = target["kind"]
	var raw_label: String = target["label"]
	var dist_m: float = float(target["dist_m"])

	# Priority arbitration: never display a conflicting [E] prompt while victim_search_and_rescue
	# or extrication_and_ems owns the player's live [E] interaction!
	var owner := _get_priority_e_owner()
	var display_label := raw_label
	var suppress_world := not owner.is_empty()
	if owner == "victim_carry":
		# Carrying a victim: never claim [E] will grab tools/lockers or [LMB] will swing into a locked door
		if kind == "forcible_door":
			display_label = "Locked Entry Door — Find Clear Egress"
		elif kind != "victim" and kind != "ems":
			display_label = _strip_e_action_hint(raw_label)
	elif owner == "victim" and kind != "victim":
		display_label = _strip_e_action_hint(raw_label)
	elif owner == "ems" and not (kind in ["ems", "extrication", "step_chocks"]):
		display_label = _strip_e_action_hint(raw_label)

	display_label = _format_for_input_device(display_label)

	hovered_node = node
	hovered_kind = kind
	hovered_label = display_label
	hovered_dist_m = dist_m

	var col := _color_for_kind(kind)
	if _reticle_draw != null and is_instance_valid(_reticle_draw):
		_reticle_draw.suppress_world_near_center = suppress_world
	_sync_reticle(true, col, display_label)

	if key == _active_target_key:
		if target.has("proxy_pos") and _proxy_halo != null and is_instance_valid(_proxy_halo):
			_proxy_halo.global_position = target["proxy_pos"]
		return

	_restore_highlighted_meshes()
	_active_target_key = key

	# Lazy mesh collection ONLY on target change (eliminates per-frame subtree traversal!)
	var meshes: Array = target.get("meshes", [])
	if meshes.is_empty():
		var mroot := target.get("mesh_root") as Node
		if is_instance_valid(mroot):
			meshes = _collect_meshes(mroot)
		if meshes.is_empty():
			var fb := target.get("fallback_mesh_root") as Node
			if is_instance_valid(fb) and fb != mroot:
				meshes = _collect_meshes(fb)

	var rim_mat := _rim_for_kind(kind)
	var applied := 0
	for m in meshes:
		if applied >= MAX_HIGHLIGHT_MESHES:
			break
		var mi := m as MeshInstance3D
		if mi == null or not is_instance_valid(mi) or not mi.visible:
			continue
		if _apply_rim_to_mesh(mi, rim_mat):
			applied += 1

	if _proxy_halo != null and is_instance_valid(_proxy_halo):
		if applied == 0 and target.has("proxy_pos"):
			_proxy_halo.material_override = rim_mat
			_proxy_halo.global_position = target["proxy_pos"]
			_proxy_halo.visible = true
		else:
			_proxy_halo.visible = false


func _apply_rim_to_mesh(mi: MeshInstance3D, rim_mat: ShaderMaterial) -> bool:
	# Case 1: Mesh uses material_override -> duplicate override non-destructively!
	if mi.material_override != null:
		var orig_ov := mi.material_override
		var dup := orig_ov.duplicate() as Material
		if dup == null:
			return false
		dup.next_pass = rim_mat
		mi.material_override = dup
		_highlighted_entries.append({
			"mesh": mi,
			"mode": "override",
			"orig_override": orig_ov,
			"temp_mats": [dup],
		})
		return true

	# Case 2: Mesh uses per-surface materials -> set per-surface override with temporary duplicate!
	if mi.mesh == null:
		return false
	var surf_count := mi.mesh.get_surface_count()
	if surf_count <= 0:
		return false
	var orig_surfs: Array = []
	var temp_mats: Array = []
	for s in range(surf_count):
		var prev_ov := mi.get_surface_override_material(s)
		orig_surfs.append(prev_ov)
		var base_mat := mi.get_active_material(s)
		var dup: Material = null
		if base_mat != null:
			dup = base_mat.duplicate() as Material
		if dup == null:
			dup = StandardMaterial3D.new()
		dup.next_pass = rim_mat
		mi.set_surface_override_material(s, dup)
		temp_mats.append(dup)
	_highlighted_entries.append({
		"mesh": mi,
		"mode": "surfaces",
		"orig_surfaces": orig_surfs,
		"temp_mats": temp_mats,
	})
	return true


func _restore_highlighted_meshes() -> void:
	for entry in _highlighted_entries:
		var mi := entry.get("mesh") as MeshInstance3D
		var temp_mats: Array = entry.get("temp_mats", [])
		for tm in temp_mats:
			if tm is Material:
				(tm as Material).next_pass = null
		if mi == null or not is_instance_valid(mi):
			continue
		if entry["mode"] == "override":
			mi.material_override = entry["orig_override"] as Material
		else:
			var orig_surfs: Array = entry["orig_surfaces"]
			for s in range(orig_surfs.size()):
				if mi.mesh != null and s < mi.mesh.get_surface_count():
					mi.set_surface_override_material(s, orig_surfs[s] as Material)
	_highlighted_entries.clear()


func _sync_reticle(locked: bool, col: Color, label: String) -> void:
	if _reticle_draw == null or not is_instance_valid(_reticle_draw):
		return
	var changed := (_reticle_draw.locked != locked) or (_reticle_draw.lock_color != col) or (_reticle_draw.label_text != label)
	if changed:
		var parts := _split_reticle_label(label) if locked else {"key": "", "caption": ""}
		_reticle_draw.key_badge = parts["key"]
		_reticle_draw.caption_text = parts["caption"]
	_reticle_draw.locked = locked
	_reticle_draw.lock_color = col
	_reticle_draw.label_text = label
	_reticle_draw.pulse = _pulse_t
	if changed or locked:
		_reticle_draw.queue_redraw()


# =============================================================================
# GEOMETRY & SCENE HELPERS
# =============================================================================

func _collect_meshes(root: Node) -> Array[MeshInstance3D]:
	var out: Array[MeshInstance3D] = []
	if root == null or not is_instance_valid(root):
		return out
	var stack: Array[Node] = [root]
	while not stack.is_empty() and out.size() < MAX_HIGHLIGHT_MESHES:
		var n: Node = stack.pop_back()
		if n is MeshInstance3D:
			var mi := n as MeshInstance3D
			if mi.mesh != null and mi.visible:
				out.append(mi)
		for c in n.get_children():
			stack.append(c)
	return out


func _find_child_substr(root: Node, patterns: Array[String]) -> Node3D:
	if root == null:
		return null
	var stack: Array[Node] = [root]
	while not stack.is_empty():
		var n: Node = stack.pop_back()
		if n is Node3D:
			var low := String(n.name).to_lower()
			for p in patterns:
				if p in low:
					return n as Node3D
		for c in n.get_children():
			stack.append(c)
	return null


func _find_nearest_named_node(parent: Node, patterns: Array[String], ref_pos: Vector3, max_dist: float) -> Node3D:
	if parent == null or not is_instance_valid(parent):
		return null
	var best: Node3D = null
	var best_d := max_dist
	for c in parent.get_children():
		if c is Node3D and not (c is StaticBody3D):
			var low := String(c.name).to_lower()
			var matched := false
			for p in patterns:
				if p in low:
					matched = true
					break
			if matched:
				var d := (c as Node3D).global_position.distance_to(ref_pos)
				if d < best_d:
					best_d = d
					best = c as Node3D
	return best


func _find_nearest_named_in_world(patterns: Array[String], ref_pos: Vector3, max_dist: float) -> Node3D:
	if not is_inside_tree():
		return null
	var root := get_tree().current_scene
	if root == null:
		root = get_parent()
	if root == null:
		return null
	var world_n := root.find_child("Portland_FMA9_V5_World", false, false)
	var search_root := world_n if world_n != null else root
	return _find_nearest_named_node(search_root, patterns, ref_pos, max_dist)


func _in_dorm_bounds(p: Vector3, z0: float) -> bool:
	return p.x >= DORM_X_MIN and p.x <= DORM_X_MAX \
		and p.y >= z0 + DORM_Y_MIN and p.y <= z0 + DORM_Y_MAX \
		and p.z >= DORM_Z_MIN and p.z <= DORM_Z_MAX


func _in_locker_bounds(p: Vector3, z0: float) -> bool:
	return p.x >= LOCKER_X_MIN and p.x <= LOCKER_X_MAX \
		and p.y >= z0 - 0.1 and p.y <= z0 + 2.55 \
		and p.z >= LOCKER_Z_MIN and p.z <= LOCKER_Z_MAX


static func _point_to_ray_dist(pt: Vector3, ray_o: Vector3, ray_d: Vector3) -> float:
	var to := pt - ray_o
	var proj := maxf(0.0, to.dot(ray_d))
	return pt.distance_to(ray_o + ray_d * proj)


static func _classify_prop_kind(rb: RigidBody3D) -> String:
	var low := String(rb.name).to_lower()
	if "axe" in low or "halligan" in low or "pike" in low or "hook" in low or "wrench" in low or "tool" in low:
		return "tool"
	if "hose" in low or "nozzle" in low or "coupling" in low:
		return "hose"
	return "prop"


static func _pretty_label(n: Node) -> String:
	if n == null:
		return "Interactive Object"
	if n.has_meta("display_name"):
		return str(n.get_meta("display_name"))
	var raw := String(n.name).lstrip("@").split("@")[0]
	raw = raw.replace("_", " ").strip_edges()
	return raw.capitalize() if not raw.is_empty() else "Interactive Object"
