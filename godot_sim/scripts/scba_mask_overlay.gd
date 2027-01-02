class_name SCBAMaskOverlay
extends CanvasLayer
## V15F — Authentic First-Person SCBA Mask Visor Overlay.
## Renders a 3M Scott AV-3000 HT / MSA G1 full-facepiece SCBA mask across the
## firefighter's field of view once they go On Air:
##   - Shader composites real zero-visibility smoke veil (driven directly by
##     FireZoneDynamics / FirePropagationEngine physics), external polycarbonate
##     steam condensation, refracting beaded water droplets + gravity-running
##     streaks, transient breath-exhale mist, corner soot grime, and a gloved
##     wipe arc.
##   - Internal MSA G1 / Scott Sight lower-visor LED bar is drawn procedurally
##     (4 cylinder pressure LEDs + dedicated PASS status LED + optional dim red
##     low-air visor perimeter pulse), crisp at 1600x960 and every aspect ratio.
##
## `layer = 12` — sits cleanly BELOW the FLIR K65 TIC overlay (so TIC can cut
## through the zero-vis smoke/steam) and BELOW the Mayday UI.

const SHADER_PATH: String = "res://shaders/scba_mask_visor.gdshader"

# ---- Steam/soot/droplet persistence timing -----------------------------------
const STEAM_RISE_PER_S: float = 1.15              # Steam builds rapidly in hot wet air
const STEAM_DECAY_PER_S: float = 1.0 / 13.5       # ~13.5 s full evaporation out of steam
const DROPLET_RISE_PER_S: float = 0.85
const DROPLET_DECAY_PER_S: float = 1.0 / 14.5
const SOOT_RISE_PER_S: float = 0.014
const SOOT_DECAY_PER_S: float = 0.0022
const EXHALE_DECAY_PER_S: float = 3.6

const STEAM_TRIGGER_FRACTION: float = 0.15
const HOT_STEAM_TEMP_C: float = 90.0
const HOT_STEAM_WETNESS: float = 0.20

const WIPE_DURATION_S: float = 0.45
const WIPE_CLEAR_FRACTION: float = 0.85           # A single wipe clears 85% of current steam + droplets

const HUD_STEAM_HINT_THRESHOLD: float = 0.35

# ---- LED HUD look -----------------------------------------------------------
const LED_STROBE_HZ: float = 3.5                  # Rapid low-air Vibralert / EoSTI flash
const PASS_ARMED_HZ: float = 1.0                  # Gentle ARMED heartbeat
const PASS_PRE_HZ: float = 2.0
const PASS_FULL_HZ: float = 4.0

const AIR_FRAC_GREEN_HI: float = 0.75
const AIR_FRAC_GREEN_MID: float = 0.50
const AIR_FRAC_AMBER_MID: float = 0.33
const AIR_FRAC_CRIMSON_STROBE: float = 0.10

# ---- Shader material & scene nodes ------------------------------------------
var _shader: Shader = null
var _mat: ShaderMaterial = null
var _visor_rect: ColorRect = null
var _hud: Control = null
var _hint_label: Label = null

# ---- Live public state ------------------------------------------------------
var _active: bool = false
var _hud_visible: bool = true

var _air_frac: float = 1.0
var _air_psi: float = 4500.0
var _pass_state: String = "OFF"
var _smoke_density: float = 0.0
var _smoke_color: Color = Color(0.075, 0.072, 0.067)
var _steam_fraction_input: float = 0.0
var _temp_c: float = 22.0
var _wetness: float = 0.0
var _exhale_pulse_input: float = 0.0
var _fire_glow: float = 0.0
var _tic_fullscreen: bool = false

# ---- Persistent physical state (updated each frame) ------------------------
var _steam_fog: float = 0.0
var _droplets: float = 0.0
var _soot: float = 0.0
var _exhale: float = 0.0
var _wipe_progress: float = 0.0
var _wipe_timer: float = 0.0
var _clock: float = 0.0

var _is_setup: bool = false


# =============================================================================
# LIFECYCLE
# =============================================================================
func _init() -> void:
	layer = 12
	name = "SCBAMaskOverlay"


func _ready() -> void:
	if not _is_setup:
		_build_ui()
	_sync_visibility()
	set_process(true)


func _build_ui() -> void:
	_shader = load(SHADER_PATH) as Shader
	if _shader == null:
		push_warning("SCBAMaskOverlay: failed to load shader " + SHADER_PATH)

	_mat = ShaderMaterial.new()
	_mat.shader = _shader
	_mat.resource_local_to_scene = false

	# Fullscreen ColorRect running the visor shader
	_visor_rect = ColorRect.new()
	_visor_rect.name = "VisorShaderRect"
	_visor_rect.set_anchors_preset(Control.PRESET_FULL_RECT)
	_visor_rect.color = Color.WHITE
	_visor_rect.material = _mat
	_visor_rect.mouse_filter = Control.MOUSE_FILTER_IGNORE
	add_child(_visor_rect)

	# Procedural LED HUD overlay
	_hud = Control.new()
	_hud.name = "SCBAHud"
	_hud.set_anchors_preset(Control.PRESET_FULL_RECT)
	_hud.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_hud.draw.connect(_on_hud_draw)
	add_child(_hud)

	# [V] WIPE VISOR STEAM hint at the very bottom edge (only above steam threshold)
	_hint_label = Label.new()
	_hint_label.name = "WipeHint"
	_hint_label.text = "[V] WIPE VISOR STEAM"
	_hint_label.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_hint_label.set_anchors_preset(Control.PRESET_CENTER_BOTTOM)
	_hint_label.offset_left = -140
	_hint_label.offset_right = 140
	_hint_label.offset_top = -44
	_hint_label.offset_bottom = -18
	_hint_label.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	_hint_label.vertical_alignment = VERTICAL_ALIGNMENT_CENTER
	_hint_label.add_theme_color_override("font_color", Color(0.86, 0.91, 1.0, 0.72))
	_hint_label.add_theme_color_override("font_outline_color", Color(0.0, 0.0, 0.0, 0.85))
	_hint_label.add_theme_constant_override("outline_size", 4)
	_hint_label.add_theme_font_size_override("font_size", 16)
	_hint_label.visible = false
	_hud.add_child(_hint_label)

	_push_uniforms()
	_is_setup = true


func _process(dt: float) -> void:
	_clock += dt
	if not _active:
		if _hint_label != null:
			_hint_label.visible = false
		return

	# Steam build/decay driven by real compartment physics
	var hot_steam: bool = _steam_fraction_input > STEAM_TRIGGER_FRACTION \
		or (_temp_c > HOT_STEAM_TEMP_C and _wetness > HOT_STEAM_WETNESS)
	if hot_steam:
		var rise: float = STEAM_RISE_PER_S * dt * (0.45 + _steam_fraction_input)
		_steam_fog = minf(1.0, _steam_fog + rise)
	else:
		_steam_fog = maxf(0.0, _steam_fog - STEAM_DECAY_PER_S * dt)

	# Droplets follow wetness input
	if _wetness > 0.25:
		_droplets = minf(1.0, _droplets + DROPLET_RISE_PER_S * dt * _wetness)
	else:
		_droplets = maxf(0.0, _droplets - DROPLET_DECAY_PER_S * dt)

	# Soot darkens slowly under heavy smoke exposure
	if _smoke_density > 0.40:
		_soot = minf(1.0, _soot + SOOT_RISE_PER_S * dt * _smoke_density)
	else:
		_soot = maxf(0.0, _soot - SOOT_DECAY_PER_S * dt)

	# Breath exhale mist pulses up and decays
	_exhale = maxf(0.0, _exhale - EXHALE_DECAY_PER_S * dt)
	if _exhale_pulse_input > _exhale:
		_exhale = _exhale_pulse_input

	# Gloved wipe animation
	if _wipe_timer > 0.0:
		_wipe_timer = maxf(0.0, _wipe_timer - dt)
		_wipe_progress = clampf(1.0 - (_wipe_timer / WIPE_DURATION_S), 0.0, 1.0)
		if _wipe_timer <= 0.0:
			_wipe_progress = 0.0
	else:
		_wipe_progress = 0.0

	_push_uniforms()
	if _hud != null:
		_hud.queue_redraw()
	if _hint_label != null:
		_hint_label.visible = _hud_visible and _steam_fog > HUD_STEAM_HINT_THRESHOLD


# =============================================================================
# PUBLIC API
# =============================================================================
func set_mask_active(active: bool) -> void:
	if _active == active:
		return
	_active = active
	_sync_visibility()
	if not active:
		# Reset transient wipe & hint; leave persistent state so next don retains wetness/soot
		_wipe_timer = 0.0
		_wipe_progress = 0.0
		if _hint_label != null:
			_hint_label.visible = false
	elif _hud != null:
		_hud.queue_redraw()


func is_mask_active() -> bool:
	return _active


## Accepted keys (all optional):
##   air_frac (float 0..1), air_psi (float), pass_state (String: OFF|ARMED|PRE_ALARM|FULL_ALARM),
##   smoke_density (float 0..1), smoke_color (Color), steam_fraction (float 0..1), temp_c (float),
##   wetness (float 0..1), exhale_pulse (float 0..1), fire_glow (float 0..1), tic_fullscreen (bool)
func update_mask_state(params: Dictionary) -> void:
	if params.has("air_frac"):
		_air_frac = clampf(float(params["air_frac"]), 0.0, 1.0)
	if params.has("air_psi"):
		_air_psi = maxf(0.0, float(params["air_psi"]))
	if params.has("pass_state"):
		var ps: String = String(params["pass_state"]).to_upper()
		if ps == "OFF" or ps == "ARMED" or ps == "PRE_ALARM" or ps == "FULL_ALARM":
			_pass_state = ps
	if params.has("smoke_density"):
		_smoke_density = clampf(float(params["smoke_density"]), 0.0, 1.0)
	if params.has("smoke_color"):
		var col_val: Variant = params["smoke_color"]
		if col_val is Color:
			_smoke_color = col_val
	if params.has("steam_fraction"):
		_steam_fraction_input = clampf(float(params["steam_fraction"]), 0.0, 1.0)
	if params.has("temp_c"):
		_temp_c = float(params["temp_c"])
	if params.has("wetness"):
		_wetness = clampf(float(params["wetness"]), 0.0, 1.0)
	if params.has("exhale_pulse"):
		_exhale_pulse_input = clampf(float(params["exhale_pulse"]), 0.0, 1.0)
	if params.has("fire_glow"):
		_fire_glow = clampf(float(params["fire_glow"]), 0.0, 1.0)
	if params.has("tic_fullscreen"):
		_tic_fullscreen = bool(params["tic_fullscreen"])

	# Push light uniforms (non-persistent, driven directly by inputs)
	_push_uniforms()
	if _hud != null and _active:
		_hud.queue_redraw()


func trigger_visor_wipe() -> void:
	if not _active:
		return
	_wipe_timer = WIPE_DURATION_S
	_wipe_progress = 0.0
	_steam_fog = _steam_fog * (1.0 - WIPE_CLEAR_FRACTION)
	_droplets = _droplets * (1.0 - WIPE_CLEAR_FRACTION)
	_push_uniforms()


func set_hud_visible(vis: bool) -> void:
	_hud_visible = vis
	if _hud != null:
		_hud.visible = vis
	if _hint_label != null and not vis:
		_hint_label.visible = false


func get_mask_debug_state() -> Dictionary:
	return {
		"active": _active,
		"hud_visible": _hud_visible,
		"air_frac": _air_frac,
		"air_psi": _air_psi,
		"pass_state": _pass_state,
		"smoke_density": _smoke_density,
		"smoke_color": _smoke_color,
		"steam_fraction_input": _steam_fraction_input,
		"temp_c": _temp_c,
		"wetness": _wetness,
		"fire_glow": _fire_glow,
		"tic_fullscreen": _tic_fullscreen,
		"steam_fog": _steam_fog,
		"droplets": _droplets,
		"soot": _soot,
		"exhale": _exhale,
		"wipe_progress": _wipe_progress,
		"wipe_timer": _wipe_timer,
		"led_pressure_green": _led_pressure_green_count(),
		"led_pressure_amber": _led_pressure_amber_count(),
		"led_pressure_crimson": _is_crimson_alarm(),
		"perimeter_pulse": _is_perimeter_pulse(),
	}


# =============================================================================
# INTERNAL HELPERS
# =============================================================================
func _sync_visibility() -> void:
	visible = _active
	if _visor_rect != null:
		_visor_rect.visible = _active
	if _hud != null:
		_hud.visible = _active and _hud_visible


func _push_uniforms() -> void:
	if _mat == null:
		return
	_mat.set_shader_parameter("smoke_density", _smoke_density)
	_mat.set_shader_parameter("smoke_color", Vector3(_smoke_color.r, _smoke_color.g, _smoke_color.b))
	_mat.set_shader_parameter("steam_fog", _steam_fog)
	_mat.set_shader_parameter("droplet_wetness", _droplets)
	_mat.set_shader_parameter("exhale_fog", _exhale)
	_mat.set_shader_parameter("soot_amount", _soot)
	_mat.set_shader_parameter("wipe_progress", _wipe_progress)
	_mat.set_shader_parameter("fire_glow", _fire_glow)
	_mat.set_shader_parameter("tic_dim", 1.0 if _tic_fullscreen else 0.0)
	_mat.set_shader_parameter("aspect_ratio", _current_aspect())
	_mat.set_shader_parameter("hdr_linear_io", _hdr_linear_io())


func _current_aspect() -> float:
	var vp: Viewport = get_viewport()
	if vp == null:
		return 1.6667
	var sz: Vector2 = vp.get_visible_rect().size
	if sz.y < 0.5:
		return 1.6667
	return clampf(sz.x / sz.y, 0.5, 3.0)


func _hdr_linear_io() -> float:
	var vp: Viewport = get_viewport()
	if vp == null:
		return 1.0
	# HDR 2D is on when the viewport reports it — in Compatibility (WebGL2) or iOS compact, it is off.
	if vp.has_method("is_using_hdr_2d"):
		return 1.0 if vp.call("is_using_hdr_2d") else 0.0
	return 1.0


# ---- LED state computation --------------------------------------------------
func _led_pressure_green_count() -> int:
	if _air_frac > AIR_FRAC_GREEN_HI:
		return 4
	elif _air_frac > AIR_FRAC_GREEN_MID:
		return 3
	return 0


func _led_pressure_amber_count() -> int:
	if _air_frac > AIR_FRAC_GREEN_MID:
		return 0
	elif _air_frac > AIR_FRAC_AMBER_MID:
		return 2
	return 0


func _is_crimson_alarm() -> bool:
	return _air_frac <= AIR_FRAC_AMBER_MID


func _is_perimeter_pulse() -> bool:
	return _air_frac <= AIR_FRAC_CRIMSON_STROBE


# ---- Procedural MSA G1 / Scott Sight LED draw ------------------------------
func _on_hud_draw() -> void:
	if not _active or _hud == null or not _hud_visible:
		return

	var vp_size: Vector2 = _hud.size
	if vp_size.x < 1.0 or vp_size.y < 1.0:
		vp_size = _hud.get_viewport_rect().size
	if vp_size.x < 1.0 or vp_size.y < 1.0:
		return

	var short_side: float = minf(vp_size.x, vp_size.y)
	var led_r: float = clampf(short_side * 0.0110, 5.0, 14.0)
	var spacing: float = led_r * 2.7
	var row_y: float = vp_size.y * 0.792

	var green_ct: int = _led_pressure_green_count()
	var amber_ct: int = _led_pressure_amber_count()
	var crimson: bool = _is_crimson_alarm()
	var perimeter_pulse: bool = _is_perimeter_pulse()

	# Palette
	var col_green := Color(0.16, 0.95, 0.42, 0.97)
	var col_green_glow := Color(0.10, 0.80, 0.30, 0.42)
	var col_amber := Color(1.00, 0.76, 0.12, 0.97)
	var col_amber_glow := Color(1.00, 0.54, 0.05, 0.42)
	var col_crimson := Color(1.00, 0.13, 0.09, 0.98)
	var col_crimson_glow := Color(1.00, 0.05, 0.05, 0.55)
	var col_off := Color(0.09, 0.11, 0.13, 0.80)
	var col_off_ring := Color(0.20, 0.23, 0.26, 0.55)
	var col_hot := Color(1.00, 1.00, 1.00, 0.60)

	# Pressure LED cluster — LEFT of the nose cup
	var left_cx: float = vp_size.x * 0.34
	var flash_phase: float = 0.5 + 0.5 * sin(_clock * TAU * LED_STROBE_HZ)
	for i in range(4):
		var cx: float = left_cx + (float(i) - 1.5) * spacing
		var center := Vector2(cx, row_y)

		var body_color: Color = col_off
		var glow_color: Color = Color(0.0, 0.0, 0.0, 0.0)
		if i < green_ct:
			body_color = col_green
			glow_color = col_green_glow
		elif i < amber_ct:
			body_color = col_amber
			glow_color = col_amber_glow
		elif i == 0 and crimson:
			var lit: bool = flash_phase > 0.5
			body_color = col_crimson if lit else col_off
			glow_color = Color(col_crimson_glow.r, col_crimson_glow.g, col_crimson_glow.b, col_crimson_glow.a * flash_phase)

		# Soft halo
		if glow_color.a > 0.0:
			_hud.draw_circle(center, led_r * 2.30, glow_color)
		# LED body + subtle ring + specular hot spot
		_hud.draw_circle(center, led_r * 1.10, col_off_ring)
		_hud.draw_circle(center, led_r, body_color)
		_hud.draw_circle(center + Vector2(-led_r * 0.28, -led_r * 0.28), led_r * 0.38, col_hot)

	# PASS LED — RIGHT of the nose cup
	var right_cx: float = vp_size.x * 0.66
	var pass_center := Vector2(right_cx, row_y)
	var pass_body: Color = col_off
	var pass_glow: Color = Color(0.0, 0.0, 0.0, 0.0)
	match _pass_state:
		"ARMED":
			var armed_phase: float = 0.45 + 0.55 * (0.5 + 0.5 * sin(_clock * TAU * PASS_ARMED_HZ))
			pass_body = Color(0.12, 0.92, 0.42, 0.95 * armed_phase)
			pass_glow = Color(0.10, 0.82, 0.36, 0.42 * armed_phase)
		"PRE_ALARM":
			var pre_toggle: bool = fmod(_clock * PASS_PRE_HZ, 1.0) < 0.5
			pass_body = col_amber if pre_toggle else col_crimson
			pass_glow = col_amber_glow if pre_toggle else col_crimson_glow
		"FULL_ALARM":
			var full_toggle: bool = fmod(_clock * PASS_FULL_HZ, 1.0) < 0.5
			pass_body = col_crimson if full_toggle else col_amber
			pass_glow = col_crimson_glow if full_toggle else col_amber_glow
		_:
			pass_body = col_off
			pass_glow = Color(0.0, 0.0, 0.0, 0.0)

	if pass_glow.a > 0.0:
		_hud.draw_circle(pass_center, led_r * 2.30, pass_glow)
	_hud.draw_circle(pass_center, led_r * 1.10, col_off_ring)
	_hud.draw_circle(pass_center, led_r, pass_body)
	_hud.draw_circle(pass_center + Vector2(-led_r * 0.28, -led_r * 0.28), led_r * 0.38, col_hot)

	# Low-air dim red visor perimeter pulse
	if perimeter_pulse:
		var pulse_a: float = 0.14 + 0.22 * flash_phase
		var rim_color := Color(1.0, 0.06, 0.04, pulse_a)
		var cx: float = vp_size.x * 0.5
		var cy: float = vp_size.y * 0.5
		var rx: float = vp_size.x * 0.40 * minf(1.0, vp_size.y / vp_size.x * (_current_aspect() / 1.6667))
		# Simpler oval: use viewport aspect directly
		rx = vp_size.x * 0.40
		var ry: float = vp_size.y * 0.38
		var points := PackedVector2Array()
		var segs: int = 72
		for j in range(segs + 1):
			var t: float = float(j) / float(segs) * TAU
			points.append(Vector2(cx + cos(t) * rx, cy + sin(t) * ry))
		_hud.draw_polyline(points, rim_color, clampf(short_side * 0.008, 2.0, 6.0), true)
