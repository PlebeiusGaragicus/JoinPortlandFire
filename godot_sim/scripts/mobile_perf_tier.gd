class_name MobilePerfTier
extends Node
## V14-A3: Runtime device tier + thermal / frame-time / memory guard for iPhone, iPad and every web browser.
##
##   DESKTOP_METAL  (alias DESKTOP_NATIVE) does nothing at all: no setting is touched and _process stays off
##   IOS_PRO        A17 Pro or newer iPhone, M-series iPad: 60 FPS cap, MetalFX spatial upscaling, 60 m shadows
##   IOS_STANDARD   older iPhone / iPad, Android, native VegaOS: 30 FPS cap (60 in the lite scene), MSAA 2x, one 36 m cascade
##   WEB_MOBILE     (alias WEB_PHONE) phone browsers and Fire TV: MSAA 2x, one 32 m cascade, no glow, tight draw distances
##   WEB_TABLET     iPad and Android tablet browsers: MSAA 2x, one 45 m cascade, glow
##   WEB_DESKTOP    Safari / Chrome / Edge / Firefox on a computer: native resolution, MSAA 4x, 2048 px shadows, glow
##
## MSAA is only ever dropped on phones, as the last resort: at the lowest scale and still slow, or at critical memory.
##
## Usage: add_child(perf), then perf.setup(refs) once the world is built. Every key of refs is optional:
##   weather_ctrl        object with `env` and `sun_light` (WeatherLightingController)
##   env, sun            Environment / WorldEnvironment and DirectionalLight3D, when there is no weather_ctrl
##   collision_streamer  gets set_mobile_budget_mode(bool) if it has that method
##   multimesh_world     grass, street furniture, hydrants and the far tree ring are trimmed
##   cull                Array of nodes whose draw distances are trimmed (traffic, NPCs, props...)
##   shed_warning        Array of Node3D hidden while memory pressure is "warning" or "critical"
##   shed_critical       Array of Node3D hidden only while memory pressure is "critical"
##   lite_mode           bool: this is the 150k-triangle lite scene, which an A15 can draw at 60 FPS. Left out, it is
##                       recognised by the mobile_lite_main.gd script on the parent or the current scene
##
## Hiding a node saves GPU work and render memory, but its meshes and textures stay loaded. An owner that can really free
## something should do so from memory_pressure_changed.

## level is "normal", "warning" or "critical".
signal memory_pressure_changed(level: String, used_mb: float)

enum Tier {
	DESKTOP_METAL, IOS_PRO, IOS_STANDARD, WEB_MOBILE, WEB_DESKTOP, WEB_TABLET,
	DESKTOP_NATIVE = 0, WEB_PHONE = 3,        # Aliases
}

const TIER_NAMES: Array[String] = ["DESKTOP METAL", "iOS PRO", "iOS STANDARD", "WEB MOBILE", "WEB DESKTOP", "WEB TABLET"]
const LEVEL_NAMES: Array[String] = ["normal", "warning", "critical"]

# Indexed by Tier. The DESKTOP_METAL column is never applied.
const INITIAL_SCALE: Array[float] = [1.0, 0.80, 0.88, 0.88, 1.0, 0.95]
const MIN_SCALE: Array[float] = [1.0, SCALE_FLOOR, 0.75, 0.75, 0.85, 0.90]
const MAX_SCALE: Array[float] = [1.0, SCALE_CEILING, 1.0, 1.0, 1.0, 1.0]
const MSAA: Array[int] = [
	Viewport.MSAA_DISABLED, Viewport.MSAA_2X, Viewport.MSAA_2X, Viewport.MSAA_2X, Viewport.MSAA_4X, Viewport.MSAA_2X]
const MAX_FPS: Array[int] = [0, 60, 30, 0, 0, 0]                # 0 on the web: the browser paces frames
const SHADOW_DIST_M: Array[float] = [0.0, 60.0, 36.0, 32.0, 95.0, 45.0]    # 0 = no dynamic shadow
const SHADOW_ATLAS_PX: Array[int] = [0, 0, 1024, 1024, 2048, 1024]         # 0 = leave the project's size
const SHADOW_FILTER: Array[int] = [                             # -1 = leave the project's filter
	-1, -1, -1, RenderingServer.SHADOW_QUALITY_SOFT_LOW,
	RenderingServer.SHADOW_QUALITY_SOFT_MEDIUM, RenderingServer.SHADOW_QUALITY_SOFT_LOW]
const GLOW: Array[bool] = [true, true, false, false, true, true]
const CULL_SCALE: Array[float] = [1.0, 0.80, 0.60, 0.50, 1.0, 0.75]
## Furthest draw distance of anything whose range is managed here, and how near tightening may bring it
const HORIZON_M: Array[float] = [INF, INF, 300.0, 180.0, 450.0, 220.0]
const MIN_HORIZON_M: Array[float] = [INF, INF, 160.0, 110.0, 320.0, 150.0]
const LOW_FPS: Array[float] = [0.0, 42.0, 26.0, 26.0, 26.0, 26.0]
const HIGH_FPS: Array[float] = [INF, 56.0, 28.5, 36.0, 36.0, 36.0]    # IOS_STANDARD is capped at 30, so near-cap is its headroom
## IOS_STANDARD in the lite scene: a 60 FPS cap, so the scaler has to defend 60 rather than 30
const LITE_MAX_FPS: int = 60
const LITE_LOW_FPS: float = 42.0
const LITE_HIGH_FPS: float = 56.0

const WINDOW_USEC: int = 1_500_000
const STALL_USEC: int = 6_000_000             # A longer window means the app was suspended or loading: discard it
const WARMUP_WINDOWS: int = 2                 # Shader compilation right after boot says nothing about heat
const LOW_WINDOWS: int = 2
const HIGH_WINDOWS: int = 4
const MAX_HIGH_WINDOWS: int = 32
const SCALE_STEP_DOWN: float = 0.05
const SCALE_STEP_UP: float = 0.03
const SCALE_FLOOR: float = 0.58
const SCALE_CEILING: float = 0.88
const TIGHTEN: float = 0.85                   # Shadow and draw distance per downscale step
const MAX_TIGHTEN_STEPS: int = 4
const MIN_SHADOW_M: float = 18.0

const MEM_WARNING_MB: float = 760.0
const MEM_CRITICAL_MB: float = 860.0
const MEM_HYSTERESIS_MB: float = 30.0
const MEM_BUDGET_MB: float = 900.0
## Indexed by Tier. Phone Safari and Fire TV reload the page well before a native app would be killed; computers have room.
const WARNING_MB: Array[float] = [INF, MEM_WARNING_MB, MEM_WARNING_MB, 640.0, 1700.0, 820.0]
const CRITICAL_MB: Array[float] = [INF, MEM_CRITICAL_MB, MEM_CRITICAL_MB, 740.0, 2100.0, 940.0]
const BUDGET_MB: Array[float] = [MEM_BUDGET_MB, MEM_BUDGET_MB, MEM_BUDGET_MB, 780.0, 2300.0, 1000.0]
const MB: float = 1048576.0

## OS.get_static_memory_usage() is only tracked in debug builds and reads 0 in a release export. This estimate stands in
## for it there, so the guard does not count video memory alone. Calibrate it from a debug build on a real device.
var release_static_estimate_mb: float = 260.0

var tier: int = Tier.DESKTOP_METAL
var memory_level: int = 0
var avg_fps: float = 0.0
var used_mb: float = 0.0
var static_mb: float = 0.0
var video_mb: float = 0.0
var static_is_estimated: bool = false

var _refs: Dictionary = {}
var _lite_mode: bool = false
var _env: Environment
var _sun: DirectionalLight3D
var _saved: Dictionary = {}                   # Desktop values, restored by force_tier(DESKTOP_METAL)
var _scale: float = 1.0
var _shadow_dist: float = 0.0
var _tighten_steps: int = 0
var _aa_dropped: bool = false                 # Phones only, see _drop_aa()
var _low_count: int = 0
var _high_count: int = 0
var _high_needed: int = HIGH_WINDOWS
var _last_step_was_up: bool = false
var _warmup: int = WARMUP_WINDOWS
var _win_start_usec: int = 0
var _win_frames: int = 0
var _ranges: Dictionary = {}                  # GeometryInstance3D -> Vector2(original begin, original end)
var _far_trees: Dictionary = {}               # Same, for the far tree ring, whose begin must never move
var _cull_pending: bool = false
var _shed: Dictionary = {}                    # Node3D -> visibility to restore


func _ready() -> void:
	name = "MobilePerfTier"
	process_mode = Node.PROCESS_MODE_ALWAYS
	process_priority = 110                    # After weather (0) and AerialLODOptimizer (100), which rewrite Environment
	if tier == Tier.DESKTOP_METAL:            # Unless force_tier() already ran
		tier = detect_tier()
	_lite_mode = _in_lite_scene()
	_activate()


## Hands over the world once it exists. Safe to call again after the world is rebuilt.
func setup(refs: Dictionary) -> void:
	_set_lite_mode(bool(refs.get("lite_mode", _in_lite_scene())))
	apply_world_budgets(refs)


func _in_lite_scene() -> bool:
	if not is_inside_tree():
		return false
	for n: Node in [get_parent(), get_tree().current_scene]:
		var s := n.get_script() as Script if n != null else null
		if s != null and s.resource_path.get_file().begins_with("mobile_lite_main."):
			return true
	return false


func _set_lite_mode(on: bool) -> void:
	if on == _lite_mode:
		return
	_lite_mode = on
	_low_count = 0
	_high_count = 0
	if is_managed() and not _saved.is_empty():
		Engine.max_fps = _fps_cap() if _fps_cap() > 0 else int(_saved["max_fps"])


func _lite_60() -> bool:
	return _lite_mode and tier == Tier.IOS_STANDARD


func _fps_cap() -> int:
	return LITE_MAX_FPS if _lite_60() else MAX_FPS[tier]


func _low_fps() -> float:
	return LITE_LOW_FPS if _lite_60() else LOW_FPS[tier]


func _high_fps() -> float:
	return LITE_HIGH_FPS if _lite_60() else HIGH_FPS[tier]


# =============================================================================
# DETECTION
# =============================================================================

static func detect_tier() -> int:
	var is_web := OS.has_feature("web") or OS.get_name() == "Web"
	if not is_web and (OS.has_feature("vegaos") or OS.has_feature("firetv")):
		return Tier.IOS_STANDARD              # Native Fire TV build
	var b := _query_browser() if is_web else {}
	return classify(
		OS.get_name(), OS.has_feature("ios"), is_web,
		OS.get_model_name(), RenderingServer.get_video_adapter_name(),
		b.get("ua", ""), b.get("touch", 0), b.get("short_side", 0))


## User agent, number of touch points, and the shorter side of the screen in CSS pixels.
static func _query_browser() -> Dictionary:
	var raw: Variant = JavaScriptBridge.eval(
		"JSON.stringify([navigator.userAgent||'',navigator.maxTouchPoints||0,Math.min(screen.width,screen.height)||0])", true)
	var v: Variant = JSON.parse_string(raw) if raw is String else null
	if v is Array and (v as Array).size() == 3 and str(v[0]) != "":
		return {"ua": str(v[0]), "touch": int(v[1]), "short_side": int(v[2])}
	# No JavaScript access in this export: the engine's own host detection is the next best thing
	var host := ""
	if OS.has_feature("web_ios"): host = "iphone"
	elif OS.has_feature("web_android"): host = "android mobile"
	elif OS.has_feature("web_macos"): host = "macintosh"
	elif OS.has_feature("web_windows"): host = "windows nt"
	elif OS.has_feature("web_linuxbsd"): host = "x11; linux"
	return {"ua": host, "touch": 5 if DisplayServer.is_touchscreen_available() else 0, "short_side": 0}


## The user agent decides, not touch alone: a Windows laptop with a touchscreen is still a computer.
static func _classify_browser(user_agent: String, touch_points: int, short_side: int) -> int:
	var ua := user_agent.to_lower()
	if ua.is_empty():
		return Tier.WEB_PHONE                 # Nothing known: the budget that cannot crash a phone
	if RegEx.create_from_string("\\baft[a-z0-9]+|vegaos|kepler|fire ?tv|silk/").search(ua) != null:
		return Tier.WEB_PHONE                 # Fire TV and Fire tablets
	if "iphone" in ua or "ipod" in ua:
		return Tier.WEB_PHONE
	if "ipad" in ua:
		return Tier.WEB_TABLET
	if "android" in ua:
		return Tier.WEB_PHONE if "mobile" in ua else Tier.WEB_TABLET
	# "Request Desktop Website", which iPads use by default, reports a Mac or a Linux PC. No Mac has a touchscreen.
	if touch_points >= 2 and not "windows" in ua:
		return Tier.WEB_PHONE if short_side > 0 and short_side <= 500 else Tier.WEB_TABLET
	if "mobile" in ua:
		return Tier.WEB_PHONE
	return Tier.WEB_DESKTOP


## Pure classification, so every device can be tested from a desktop. The last three only matter in a browser.
static func classify(os_name: String, is_ios: bool, is_web: bool, model: String, adapter: String,
		user_agent: String = "", touch_points: int = 0, short_side: int = 0) -> int:
	if is_web or os_name == "Web":
		return _classify_browser(user_agent, touch_points, short_side)
	if os_name == "Android":
		return Tier.IOS_STANDARD              # No Android preset ships; the conservative budget is the safe answer
	if not is_ios and os_name != "iOS":
		return Tier.DESKTOP_METAL

	# "Apple A17 Pro GPU", "Apple M2 GPU"
	var chip := RegEx.create_from_string("\\b([AM])(\\d+)\\b").search(adapter)
	if chip != null:
		if chip.get_string(1) == "M":
			return Tier.IOS_PRO
		return Tier.IOS_PRO if int(chip.get_string(2)) >= 17 else Tier.IOS_STANDARD

	# No usable adapter name: fall back to the hardware identifier, "iPhone16,1" = iPhone 15 Pro
	var id := RegEx.create_from_string("^(iPhone|iPad)(\\d+),(\\d+)").search(model)
	if id == null:
		return Tier.IOS_STANDARD
	var major := int(id.get_string(2))
	var minor := int(id.get_string(3))
	if id.get_string(1) == "iPhone":
		return Tier.IOS_PRO if major >= 16 else Tier.IOS_STANDARD
	match major:
		13: return Tier.IOS_PRO if (minor >= 4 and minor <= 11) or minor == 16 or minor == 17 else Tier.IOS_STANDARD
		14: return Tier.IOS_PRO if minor >= 3 and minor <= 11 else Tier.IOS_STANDARD
		15: return Tier.IOS_PRO if minor >= 3 and minor <= 6 else Tier.IOS_STANDARD
	return Tier.IOS_PRO if major >= 16 else Tier.IOS_STANDARD


## Preview another tier on the desktop. force_tier(Tier.DESKTOP_METAL) puts every changed setting back.
func force_tier(tier_id: int) -> void:
	_deactivate()
	tier = clampi(tier_id, 0, TIER_NAMES.size() - 1)
	if is_inside_tree():
		_activate()


## True on phones and tablets, in an app or a browser.
func is_mobile() -> bool:
	return is_managed() and tier != Tier.WEB_DESKTOP


## True wherever this node changes settings: everywhere except the native desktop build.
func is_managed() -> bool:
	return tier != Tier.DESKTOP_METAL


func _is_phone() -> bool:
	return tier == Tier.WEB_PHONE or tier == Tier.IOS_STANDARD


# =============================================================================
# APPLY / RESTORE
# =============================================================================

func _activate() -> void:
	set_process(is_managed())
	if not is_managed():
		return
	var vp := get_viewport()
	_saved = {
		"msaa": vp.msaa_3d, "mode": vp.scaling_3d_mode, "scale": vp.scaling_3d_scale,
		"ssaa": vp.screen_space_aa, "max_fps": Engine.max_fps,
	}
	_scale = INITIAL_SCALE[tier]
	_shadow_dist = SHADOW_DIST_M[tier]
	_tighten_steps = 0
	_aa_dropped = false
	_low_count = 0
	_high_count = 0
	_high_needed = HIGH_WINDOWS
	_last_step_was_up = false
	_warmup = WARMUP_WINDOWS
	memory_level = 0
	_restart_window()

	vp.msaa_3d = _msaa()
	vp.screen_space_aa = Viewport.SCREEN_SPACE_AA_DISABLED
	vp.scaling_3d_mode = Viewport.SCALING_3D_MODE_BILINEAR
	if tier == Tier.IOS_PRO and RenderingServer.get_current_rendering_method() != "gl_compatibility":
		vp.scaling_3d_mode = Viewport.SCALING_3D_MODE_METALFX_SPATIAL    # Godot falls back to FSR without MetalFX
	vp.scaling_3d_scale = _scale
	_set_shadow_quality(SHADOW_ATLAS_PX[tier], SHADOW_FILTER[tier])
	if _fps_cap() > 0:
		Engine.max_fps = _fps_cap()
	if OS.has_feature("ios"):
		# project.godot locks a single landscape side; let the player hold the phone either way round
		DisplayServer.screen_set_orientation(DisplayServer.SCREEN_SENSOR_LANDSCAPE)
	if not _refs.is_empty():
		_apply_refs()
	print("[PERF] %s | %s | scale %.2f | MSAA %s | cap %d FPS" % [
		TIER_NAMES[tier], RenderingServer.get_video_adapter_name(), _scale, ["off", "2x", "4x", "8x"][vp.msaa_3d], Engine.max_fps])


func _msaa() -> Viewport.MSAA:
	return Viewport.MSAA_DISABLED if _aa_dropped else MSAA[tier] as Viewport.MSAA


## RenderingServer has no getters for these, so _deactivate() goes back to the project settings.
func _set_shadow_quality(atlas_px: int, filter: int) -> void:
	if atlas_px > 0:
		RenderingServer.directional_shadow_atlas_set_size(atlas_px, bool(ProjectSettings.get_setting_with_override(
			&"rendering/lights_and_shadows/directional_shadow/16_bits")))
	# A tier previewed on the native desktop leaves the filter alone: CinematicPostFX picks it there
	if filter >= 0 and RenderingServer.get_current_rendering_method() != "forward_plus":
		RenderingServer.directional_soft_shadow_filter_set_quality(filter as RenderingServer.ShadowQuality)


func _deactivate() -> void:
	if _saved.is_empty():
		return
	_set_shed(0)
	_restore_ranges()
	var vp := get_viewport()
	if vp != null:
		vp.msaa_3d = _saved["msaa"]
		vp.scaling_3d_mode = _saved["mode"]
		vp.scaling_3d_scale = _saved["scale"]
		vp.screen_space_aa = _saved["ssaa"]
	_set_shadow_quality(
		int(ProjectSettings.get_setting_with_override(&"rendering/lights_and_shadows/directional_shadow/size"))
			if SHADOW_ATLAS_PX[tier] > 0 else 0,
		int(ProjectSettings.get_setting_with_override(
			&"rendering/lights_and_shadows/directional_shadow/soft_shadow_filter_quality")) if SHADOW_FILTER[tier] >= 0 else -1)
	Engine.max_fps = _saved["max_fps"]
	if _env != null and _saved.has("env"):
		for key: StringName in _saved["env"]:
			_env.set(key, _saved["env"][key])
		for i in range((_saved["glow_levels"] as Array).size()):
			_env.set_glow_level(i, _saved["glow_levels"][i])
	if is_instance_valid(_sun) and _saved.has("sun"):
		for key: StringName in _saved["sun"]:
			_sun.set(key, _saved["sun"][key])
	_set_collision_budget(false)
	_saved.clear()


func apply_world_budgets(refs: Dictionary) -> void:
	_refs = refs
	if is_managed() and not _saved.is_empty():
		_restore_ranges()
		_apply_refs()


func _apply_refs() -> void:
	var wx: Object = _refs.get("weather_ctrl")
	var env_ref: Variant = wx.get("env") if is_instance_valid(wx) else _refs.get("env")
	if env_ref is WorldEnvironment:
		env_ref = (env_ref as WorldEnvironment).environment
	_env = env_ref as Environment
	_sun = (wx.get("sun_light") if is_instance_valid(wx) else _refs.get("sun")) as DirectionalLight3D

	if _env != null:
		if not _saved.has("env"):
			_saved["env"] = {}
			for key: StringName in [&"ssao_enabled", &"ssil_enabled", &"ssr_enabled", &"sdfgi_enabled",
					&"volumetric_fog_enabled", &"glow_enabled", &"glow_bloom",
					&"glow_intensity", &"glow_hdr_threshold", &"glow_blend_mode", &"tonemap_mode"]:
				_saved["env"][key] = _env.get(key)
			_saved["glow_levels"] = []
			for i in range(7):
				_saved["glow_levels"].append(_env.get_glow_level(i))
		if GLOW[tier] and tier != Tier.IOS_PRO and not is_instance_valid(wx):
			# The lite scene ships without glow. Where there is a weather_ctrl, it and CinematicPostFX grade the glow
			_env.tonemap_mode = Environment.TONE_MAPPER_ACES
			_env.glow_enabled = true
			_env.glow_blend_mode = Environment.GLOW_BLEND_MODE_SOFTLIGHT
			_env.glow_intensity = 0.35 if tier == Tier.WEB_DESKTOP else 0.25
			_env.glow_bloom = 0.05 if tier == Tier.WEB_DESKTOP else 0.0
			_env.glow_hdr_threshold = 1.6
		if tier == Tier.IOS_PRO:
			_env.glow_bloom = 0.0             # Only bright sources bleed, over the two cheapest useful blur levels
			for i in range(7):
				_env.set_glow_level(i, [0.0, 0.8, 0.5, 0.0, 0.0, 0.0, 0.0][i])
	if _sun != null and not _saved.has("sun"):
		_saved["sun"] = {}
		for key: StringName in [&"shadow_enabled", &"directional_shadow_mode", &"directional_shadow_max_distance"]:
			_saved["sun"][key] = _sun.get(key)
	if _sun != null and _shadow_dist > 0.0 and not is_instance_valid(wx):
		_sun.shadow_enabled = true            # The lite scene turns it off in browsers. Weather switches its own sun at night
	_enforce_render_budget()
	_set_collision_budget(true)
	_collect_ranges()
	_apply_cull_scale()
	_set_shed(memory_level)


func _set_collision_budget(on: bool) -> void:
	var cs: Object = _refs.get("collision_streamer")
	if is_instance_valid(cs) and cs.has_method("set_mobile_budget_mode"):
		cs.call("set_mobile_budget_mode", on)


## Weather rewrites these whenever the clock or the sky changes, and CinematicPostFX sets its own MSAA after setup(), so
## they are checked every frame. Reads only, normally.
func _enforce_render_budget() -> void:
	var vp := get_viewport()
	if vp != null and vp.msaa_3d != _msaa():
		vp.msaa_3d = _msaa()
	if _env != null:
		if _env.ssao_enabled: _env.ssao_enabled = false
		if _env.ssil_enabled: _env.ssil_enabled = false
		if _env.ssr_enabled: _env.ssr_enabled = false
		if _env.sdfgi_enabled: _env.sdfgi_enabled = false
		if _env.volumetric_fog_enabled: _env.volumetric_fog_enabled = false
		if _env.glow_enabled and not GLOW[tier]: _env.glow_enabled = false
	if is_instance_valid(_sun):
		if _shadow_dist <= 0.0:
			if _sun.shadow_enabled: _sun.shadow_enabled = false
			return
		if _sun.directional_shadow_max_distance != _shadow_dist:
			_sun.directional_shadow_max_distance = _shadow_dist
		if tier == Tier.IOS_PRO:
			return
		var mode := DirectionalLight3D.SHADOW_PARALLEL_2_SPLITS if tier == Tier.WEB_DESKTOP \
			else DirectionalLight3D.SHADOW_ORTHOGONAL
		if _sun.directional_shadow_mode != mode:
			_sun.directional_shadow_mode = mode


# =============================================================================
# DRAW DISTANCES
# =============================================================================

func _collect_ranges() -> void:
	for n: Variant in _refs.get("cull", []):
		if is_instance_valid(n):
			_collect_ranges_in(n as Node)
	var mm: Object = _refs.get("multimesh_world")
	if not is_instance_valid(mm):
		return
	for prop: StringName in [&"grass_nodes", &"furniture_nodes", &"hydrants_nodes"]:
		var nodes: Variant = mm.get(prop)
		if nodes is Array:
			for n: Node in nodes:
				_collect_ranges_in(n)
	# Near and mid trees hand over to the next ring at fixed distances, so only the outermost edge can move
	var far: Variant = mm.get(&"tree_lod_nodes")
	if far is Array:
		for n: Node in far:
			var g := n as GeometryInstance3D
			if g != null and g.visibility_range_end > 0.0:
				_far_trees[g] = Vector2(g.visibility_range_begin, g.visibility_range_end)


func _collect_ranges_in(n: Node) -> void:
	var g := n as GeometryInstance3D
	if g != null and (g.visibility_range_end > 0.0 or g.visibility_range_begin > 0.0):
		_ranges[g] = Vector2(g.visibility_range_begin, g.visibility_range_end)
	for c in n.get_children():
		_collect_ranges_in(c)


func _cull_scale() -> float:
	return CULL_SCALE[tier] * pow(TIGHTEN, _tighten_steps)


func _horizon_m() -> float:
	return maxf(HORIZON_M[tier] * pow(TIGHTEN, _tighten_steps), MIN_HORIZON_M[tier])


## AerialLODOptimizer edits the same ranges while flying and puts them back on landing, so wait for it.
func _aerial_active() -> bool:
	var mm: Object = _refs.get("multimesh_world")
	return is_instance_valid(mm) and int(mm.get("aerial_lod_tier") if mm.get("aerial_lod_tier") != null else 0) > 0


func _apply_cull_scale() -> void:
	_cull_pending = _aerial_active()
	if not _cull_pending:
		_write_ranges(_cull_scale(), _horizon_m())


func _write_ranges(s: float, horizon: float = INF) -> void:
	for g: Variant in _ranges:
		if is_instance_valid(g):
			# Begin and end move together, so LOD pairs in the same place never open a gap
			g.visibility_range_begin = _ranges[g].x * s
			g.visibility_range_end = minf(_ranges[g].y * s, horizon)
	for g: Variant in _far_trees:
		if is_instance_valid(g):
			g.visibility_range_end = maxf(minf(_far_trees[g].y * s, horizon), _far_trees[g].x + 60.0)


func _restore_ranges() -> void:
	_write_ranges(1.0)
	_ranges.clear()
	_far_trees.clear()
	_cull_pending = false


# =============================================================================
# MONITOR
# =============================================================================

func _process(_delta: float) -> void:
	_enforce_render_budget()
	_win_frames += 1
	var now := Time.get_ticks_usec()          # Wall clock: delta is clamped and follows Engine.time_scale
	var elapsed := now - _win_start_usec
	if elapsed < WINDOW_USEC:
		return
	var fps := _win_frames * 1_000_000.0 / elapsed
	_restart_window()
	_sample_memory()
	_update_memory_level(used_mb)
	if elapsed > STALL_USEC:
		return
	if _warmup > 0:
		_warmup -= 1
		avg_fps = fps
		return
	evaluate_fps_window(fps)


func _restart_window() -> void:
	_win_start_usec = Time.get_ticks_usec()
	_win_frames = 0


func _sample_memory() -> void:
	var raw := OS.get_static_memory_usage()
	static_is_estimated = raw <= 0
	static_mb = release_static_estimate_mb if static_is_estimated else raw / MB
	video_mb = Performance.get_monitor(Performance.RENDER_VIDEO_MEM_USED) / MB
	used_mb = static_mb + video_mb


## One 1.5 s frame-rate sample. _process feeds this; tests can call it directly.
func evaluate_fps_window(fps: float) -> void:
	avg_fps = fps
	if not is_managed():
		return
	if _cull_pending:
		_apply_cull_scale()
	if fps < _low_fps():
		_high_count = 0
		_low_count += 1
		if _low_count >= LOW_WINDOWS:
			_low_count = 0
			_step_down()
	elif fps > _high_fps():
		_low_count = 0
		_high_count += 1
		if _high_count >= _high_needed and memory_level == 0:
			_high_count = 0
			_step_up()
	else:
		_low_count = 0
		_high_count = 0


func _step_down() -> void:
	if _last_step_was_up:                     # The last raise did not hold: wait longer before trying again
		_high_needed = mini(_high_needed * 2, MAX_HIGH_WINDOWS)
	_last_step_was_up = false
	if _scale <= MIN_SCALE[tier] and _tighten_steps == MAX_TIGHTEN_STEPS:
		_drop_aa()                            # Everything else has been tried
	_set_scale(_scale - SCALE_STEP_DOWN)
	_set_tighten(_tighten_steps + 1)


func _step_up() -> void:
	_last_step_was_up = true
	if _aa_dropped:                           # Smooth edges come back before extra resolution does
		_aa_dropped = false
		_enforce_render_budget()
		return
	_set_scale(_scale + SCALE_STEP_UP)
	_set_tighten(_tighten_steps - 1)


func _drop_aa() -> void:
	if _is_phone() and not _aa_dropped:
		_aa_dropped = true
		_enforce_render_budget()


func _set_scale(s: float) -> void:
	_scale = clampf(s, MIN_SCALE[tier], MAX_SCALE[tier])
	var vp := get_viewport()
	if vp != null and not is_equal_approx(vp.scaling_3d_scale, _scale):
		vp.scaling_3d_scale = _scale


func _set_tighten(steps: int) -> void:
	steps = clampi(steps, 0, MAX_TIGHTEN_STEPS)
	if steps == _tighten_steps:
		return
	_tighten_steps = steps
	if SHADOW_DIST_M[tier] > 0.0:
		_shadow_dist = maxf(SHADOW_DIST_M[tier] * pow(TIGHTEN, steps), MIN_SHADOW_M)
	_enforce_render_budget()
	_apply_cull_scale()


## One memory sample. _process feeds this; tests can call it directly.
func evaluate_memory(total_mb: float) -> void:
	used_mb = total_mb
	_update_memory_level(total_mb)


func _update_memory_level(total_mb: float) -> void:
	if not is_managed():
		return
	var level := 0
	if total_mb >= CRITICAL_MB[tier] - (MEM_HYSTERESIS_MB if memory_level == 2 else 0.0):
		level = 2
	elif total_mb >= WARNING_MB[tier] - (MEM_HYSTERESIS_MB if memory_level >= 1 else 0.0):
		level = 1
	var changed := level != memory_level
	var rising := level > memory_level
	memory_level = level
	_set_shed(level)                          # Also re-hides anything a layer toggle switched back on
	if not changed:
		return
	if rising:
		_high_count = 0
		if tier != Tier.WEB_DESKTOP:          # There only a low frame rate may cost resolution
			_set_scale(MIN_SCALE[tier] if level == 2 else _scale - SCALE_STEP_DOWN)    # Smaller render targets, freed at once
		if level == 2:
			_drop_aa()
		_set_tighten(MAX_TIGHTEN_STEPS if level == 2 else _tighten_steps + 1)
	memory_pressure_changed.emit(LEVEL_NAMES[level], total_mb)


func _set_shed(level: int) -> void:
	_shed_group(&"shed_warning", level >= 1)
	_shed_group(&"shed_critical", level >= 2)


func _shed_group(key: StringName, hide_it: bool) -> void:
	if not _refs.has(key):
		return
	for ref: Variant in _refs[key]:
		if not is_instance_valid(ref):
			continue
		var n := ref as Node3D
		if n == null:
			continue
		if hide_it:
			if not _shed.has(n):
				_shed[n] = n.visible
			elif n.visible:                   # Something else switched it on meanwhile: remember that
				_shed[n] = true
			if n.visible:
				n.visible = false
		elif _shed.has(n):
			n.visible = _shed[n]
			_shed.erase(n)


# =============================================================================
# TELEMETRY
# =============================================================================

## "iOS PRO | 58 FPS | 0.80x | 612 MB". A "~" marks a memory figure that includes release_static_estimate_mb.
func get_perf_badge() -> String:
	var fps := avg_fps if avg_fps > 0.0 else Engine.get_frames_per_second()
	if not is_managed():
		return "%s | %d FPS" % [TIER_NAMES[tier], roundi(Engine.get_frames_per_second())]
	return "%s | %d FPS | %.2fx | %s%d MB" % [
		TIER_NAMES[tier], roundi(fps), _scale, "~" if static_is_estimated else "", roundi(used_mb)]


func get_tier_summary() -> Dictionary:
	return {
		"tier": tier, "tier_name": TIER_NAMES[tier], "is_mobile": is_mobile(),
		"is_managed": is_managed(), "msaa": _msaa() if is_managed() else get_viewport().msaa_3d if is_inside_tree() else 0,
		"horizon_m": _horizon_m(),
		"avg_fps": avg_fps, "max_fps": Engine.max_fps, "lite_mode": _lite_mode,
		"render_scale": _scale, "shadow_distance_m": _shadow_dist,
		"cull_scale": _cull_scale(), "tighten_steps": _tighten_steps,
		"static_mb": static_mb, "video_mb": video_mb, "used_mb": used_mb,
		"static_is_estimated": static_is_estimated, "budget_mb": BUDGET_MB[tier],
		"memory_level": LEVEL_NAMES[memory_level],
		"model": OS.get_model_name(), "adapter": RenderingServer.get_video_adapter_name(),
	}
