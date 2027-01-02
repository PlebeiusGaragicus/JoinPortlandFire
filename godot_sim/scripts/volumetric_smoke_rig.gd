class_name VolumetricSmokeRig
extends Node3D
## V15S volumetric "reading smoke": up to 12 ray-marched exterior jets in one draw call, plus one interior smoke layer.
##
##   rig.setup(weather_ctrl)
##   rig.bind_building(_frame, Vector3(_half.x, room_h * 0.5, _half.y), _eave_y, _peak_y, openings, _outer)
##   rig.update_from_vvdc(zone.get_vvdc_state(), fire_center, sun_dir, wind, delta)      # every frame
##   rig.add_or_update_opening({"id": "front_door", "open": 1.0})                         # door forced, glass gone, roof cut
##   rig.clear_fire()
##
## Conventions
##   frame          origin at the CENTRE OF THE ROOM FLOOR, +Y up (the engine's _frame). eave_y and ridge_y are world heights.
##   half_extents   half size of the burning room; y is half the room height.
##   sun_dir        points TOWARDS the sun. wind_vec blows TOWARDS its direction, m/s.
##   opening        id, kind (door | window | breach | eave | gable | ridge | roof_vent), open (bool or 0..1) or open_fraction,
##                  pos + out (world) or pos_local + normal_local (frame), width_m + height_m or half (Vector2), sill_y.
##                  pos is the centre of the opening. Everything but the position has a default; updates may be partial.
##   roof           every jet starts at a real opening and never above the roof over it. Pass bind_building() the height of
##                  the drawn roof as roof_surface; without it a hip between eave_y and ridge_y is assumed. Nothing leaves
##                  an uncut roof, and there are no gable jets unless the caller lists a gable: a hip roof has none.
##
## The uniform contract lives in the headers of volumetric_smoke_jet.gdshader and volumetric_smoke_interior.gdshader.

const JET_SHADER := "res://shaders/volumetric_smoke_jet.gdshader"
const INTERIOR_SHADER := "res://shaders/volumetric_smoke_interior.gdshader"
const VFX_LAYER: int = 8                     # seen by the cameras, skipped by the mirrors

const MAX_JETS: int = 12
const EAVE_SLOT: int = 0                     # 0..3 eaves, 4..5 gables, 6 roof cut, 7..11 doors, windows, breaches
const GABLE_SLOT: int = 4
const ROOF_SLOT: int = 6
const WALL_SLOT: int = 7

const NOISE_N: int = 32
const HISTORY: int = 32
const HISTORY_DT: float = 0.18
const GEOMETRY_DT: float = 0.05              # boxes and draw order; every frame during a backdraft

const WALL_MARGIN: float = 0.14
const EAVE_OVERHANG: float = 0.30            # used when the caller gives no outer footprint
const EAVE_TUCK: float = 0.14                # soffit jets start at least this far under the roof edge
const LINTEL_TUCK: float = 0.15              # doors and windows: this far under the head of the opening
const ROOF_SINK: float = 0.05                # a roof cut smokes from just inside the hole
const MIN_ROOF_CUT_M2: float = 0.05
# V15S Hollywood-Tune pass #1: boost optical extinction ~2.9x so eave & window jets read boldly from 25–45 m out
const SIGMA_ROOM: float = 22.0               # 1/m at density 1 (was 7.5); FSRI live-burn opacity through the plume core
const SIGMA_ATTIC: float = 9.6               # was 3.4
const WIND_RESPONSE: float = 0.28            # must equal the jet shader's wind_response
const PULSE_IN: float = 2.0                  # above 1 / amplitude the smoke is drawn back in on each breath
const PULSE_OUT: float = 0.9
const INRUSH_MPS: float = 3.0
const BLAST_MPS: float = 16.0
const BLAST_AGE: float = 0.95
const NO_FRONT: float = 99.0

const BLAST_STEPS: int = 6
const INTERIOR_STEPS: int = 9                # all of them inside the layer, which is what keeps its underside crisp
const NOISE_WALL: float = 0.20               # tiles per metre that 8..10 ray steps can resolve; also the roof cut
const NOISE_ATTIC: float = 0.28              # eaves and gables
const LIVE_EXTINCTION: float = 0.04          # 1/m; thinner jets are not drawn
const LIVE_FLAME: float = 0.05
const LIVE_INTAKE: float = 0.05
const EDGE_DEPTH: float = 0.02               # optical depth where a box may cut its plume off
const BOX_SAMPLES: int = 12
# Gain on the shaders' Planck ramp, which peaks at 1.85 and is held between 3.0 and 6.5 at the core. Flame no longer has to
# shine through its own soot, so these are far lower than before V18 (22 for a blast) for a hotter-looking fire
const FLASHOVER_ENERGY: float = 3.4
const FLASHOVER_GAIN: float = 0.6
const ROLLOVER_ENERGY: float = 3.1
const BLAST_ENERGY: float = 4.6
const BLAST_TAIL_ENERGY: float = 3.6
const GHOST_ROLLOVER: float = 0.45           # fingers of flame in a layer above 450 C that still has air, ahead of the physics
const DRAG_WALL: float = 0.75                # share of a jet's exit speed lost to the air it entrains by the end of its life
const INTAKE_REACH: float = 1.8              # m, how far out the air drawn in under the neutral plane shows
const INRUSH_REACH: float = 3.2
const HIDE_M: float = 250.0
const PUFFS_PER_JET: int = 8                 # fallback billboards

# Live Metal V15S visual diagnosis: pitch-black vent-limited / tobacco-brown wood-smoke attic / pure-white steam shift
const VENT_PULSE_ON: float = 0.25            # pulse_amp above this reads as fuel-rich pumping black
const VENT_PULSE_SPAN: float = 0.35
const VENT_O2_ON: float = 14.0               # O2 percent below this reads as vent-limited
const VENT_O2_SPAN: float = 3.0
const VENT_BLACK := Vector3(0.025, 0.024, 0.028)    # true "black fire" pitch-black turbulent smoke
const STEAM_ON: float = 0.35                 # Chief's water-application steam shift threshold
const STEAM_SPAN: float = 0.35
const STEAM_WHITE := Vector3(0.94, 0.965, 0.985)
const WOOD_ON: float = 0.55                  # attic eave push threshold
const WOOD_SPAN: float = 0.30
const WOOD_TOBACCO := Vector3(0.36, 0.23, 0.13)

enum Kind { NONE, EAVE, GABLE, ROOF, WALL }
enum Bd { NONE, INRUSH, BLAST, AFTER }


class Jet:
	var kind: int = Kind.NONE
	var id: String = ""
	var pos: Vector3                         # centre of the opening, world
	var out: Vector3 = Vector3.BACK
	var half: Vector2 = Vector2(0.5, 0.05)   # whole opening
	var bottom: float = 0.0                  # height of the sill above the room floor
	var open: float = 1.0
	var scale: float = NOISE_WALL                  # noise tiles per metre
	var stretch: float = 0.7
	var seed01: float = 0.0
	# live state, smoothed
	var level: float = 0.0                   # 0 = no smoke here, 1 = flowing
	var u: float = 0.0
	var u_now: float = 0.0                   # signed, with the breath and the backdraft inrush
	var max_age: float = 3.0
	var buoy: float = 1.0
	var r0: float = 0.18
	var spread: float = 0.22
	var intake_share: float = 0.0
	var intake: float = 0.0
	var amp: float = 0.0
	# integrated phases
	var flow: float = 0.0                    # tiles, unwrapped: rises with outflow, falls while smoke is drawn in
	var boil: float = 0.0
	var intake_phase: float = 0.0
	# backdraft event
	var flame: float = 0.0
	var swallow: float = 0.0                 # tan smoke streaming back in before a backdraft, 0..1
	var front: float = NO_FRONT
	var bulge: float = 0.0
	var lo: Vector3
	var hi: Vector3


static var _noise_tex: ImageTexture3D = null
static var _noise_ms: float = 0.0
static var _noise_refs: int = 0              # live rigs using the shared 3D noise texture

var force_fallback: bool = false             # set before setup() to test the billboard plume on desktop
var _has_noise_ref: bool = false             # this instance acquired a noise refcount

var _weather: Node = null
var _ready_done: bool = false
var _fallback: bool = false
var _bound: bool = false
var _active: bool = false

var _jets: Array[Jet] = []
var _openings: Dictionary = {}               # id -> normalised opening
var _last_opened: String = ""
var _frame: Transform3D = Transform3D.IDENTITY
var _half: Vector3 = Vector3(3.0, 1.3, 3.0)
var _outer: Rect2 = Rect2()
var _eave_y: float = 3.0
var _ridge_y: float = 4.5
var _roof_surface: Callable = Callable()     # func(world: Vector3) -> float, height of the drawn roof over a spot
var _house_box: AABB = AABB()
var _room_half: Vector3 = Vector3.ONE
var _room_centre: Transform3D = Transform3D.IDENTITY

var _mm: MultiMeshInstance3D = null
var _interior: MeshInstance3D = null
var _jet_mat: ShaderMaterial = null
var _room_mat: ShaderMaterial = null
var _flash: OmniLight3D = null
var _plume: MultiMeshInstance3D = null
var _buf: PackedFloat32Array = PackedFloat32Array()
var _plume_buf: PackedFloat32Array = PackedFloat32Array()
var _order: Array[int] = []

# Slot 0 is now, slot k is _history_lag + (k - 1) * HISTORY_DT seconds ago
var _history_rgba: PackedVector4Array = PackedVector4Array()         # linear albedo, density 0..1
var _history_turb: PackedVector4Array = PackedVector4Array()         # steam, turbulence, wood, fire heat
var _history_rgba_attic: PackedVector4Array = PackedVector4Array()
var _history_turb_attic: PackedVector4Array = PackedVector4Array()
var _history_lag: float = 0.0
var _history_age: float = 0.0

var _bd: int = Bd.NONE
var _bd_slot: int = -1
var _bd_progress: float = 0.0
var _surge: float = 0.0                      # 0..1, the gulps in which a starved room draws its air
var _fireball_m: float = 0.0
var _rollover: float = 0.0                   # flame inside the ceiling smoke, 0..1
var _lintel_flame: float = 0.0               # smoke lighting as it leaves a door or window
var _attic_flame: float = 0.0                # the same at a hole in the roof
var _pulse_phase: float = 0.0
var _pulse_rate: float = 0.0
var _geo_accum: float = 0.0
var _light_accum: float = 99.0
var _wind: Vector3 = Vector3.ZERO
var _plane_y: float = 2.4
var _interface_y: float = 2.4
var _layer_density: float = 0.0
var _drift: Vector3 = Vector3.ZERO
var _roll: float = 0.0
var _clock: float = 0.0
var _flame_energy: float = 1.3
var _base_energy: float = 1.3                # day or night level without flashover
var _ambient: Vector3 = Vector3(0.42, 0.48, 0.56)

# uniform arrays
var _u_origin: PackedVector4Array = PackedVector4Array()
var _u_lo: PackedVector4Array = PackedVector4Array()
var _u_hi: PackedVector4Array = PackedVector4Array()
var _u_shape: PackedVector4Array = PackedVector4Array()
var _u_vel: PackedVector4Array = PackedVector4Array()
var _u_acc: PackedVector4Array = PackedVector4Array()
var _u_color: PackedVector4Array = PackedVector4Array()
var _u_phase: PackedVector4Array = PackedVector4Array()
var _u_pulse: PackedVector4Array = PackedVector4Array()
var _u_event: PackedVector4Array = PackedVector4Array()
var _u_intake: PackedVector4Array = PackedVector4Array()
var _u_mix: PackedVector4Array = PackedVector4Array()


# =============================================================================
# SETUP
# =============================================================================

func setup(weather_ctrl_ref: Node = null) -> void:
	_weather = weather_ctrl_ref
	if _ready_done:
		return
	_ready_done = true
	_fallback = force_fallback or RenderingServer.get_current_rendering_method() in ["gl_compatibility", "mobile"]
	for i in range(MAX_JETS):
		_jets.append(Jet.new())
	for a: PackedVector4Array in [_u_origin, _u_lo, _u_hi, _u_shape, _u_vel, _u_acc, _u_color, _u_phase, _u_pulse, _u_event, _u_intake, _u_mix]:
		a.resize(MAX_JETS)
	_reset_history()

	_flash = OmniLight3D.new()
	_flash.name = "Backdraft_Flash"
	_flash.top_level = true
	_flash.light_color = Color(1.0, 0.46, 0.12)
	_flash.omni_range = 24.0
	_flash.shadow_enabled = false
	_flash.light_volumetric_fog_energy = 0.0
	_flash.visible = false
	add_child(_flash)

	if _fallback:
		_build_plume()
	else:
		_build_raymarch()


func _build_raymarch() -> void:
	var noise := _acquire_noise()
	_jet_mat = ShaderMaterial.new()
	_jet_mat.shader = load(JET_SHADER) as Shader
	_jet_mat.render_priority = 2
	_jet_mat.set_shader_parameter("noise_tex", noise)
	_jet_mat.set_shader_parameter("history_dt", HISTORY_DT)
	_jet_mat.set_shader_parameter("wind_response", WIND_RESPONSE)
	_room_mat = ShaderMaterial.new()
	_room_mat.shader = load(INTERIOR_SHADER) as Shader
	_room_mat.render_priority = 0
	_room_mat.set_shader_parameter("noise_tex", noise)
	_room_mat.set_shader_parameter("steps", INTERIOR_STEPS)

	var mm := MultiMesh.new()
	mm.transform_format = MultiMesh.TRANSFORM_3D
	mm.use_custom_data = true
	mm.mesh = BoxMesh.new()
	mm.instance_count = MAX_JETS
	mm.visible_instance_count = 0
	_buf.resize(MAX_JETS * 16)
	_mm = MultiMeshInstance3D.new()
	_mm.name = "MM_SmokeJets"
	_mm.multimesh = mm
	_mm.material_override = _jet_mat
	_add_vfx(_mm)

	_interior = MeshInstance3D.new()
	_interior.name = "Interior_SmokeBox"
	_interior.mesh = BoxMesh.new()
	_interior.material_override = _room_mat
	_add_vfx(_interior)


func _build_plume() -> void:
	## WebGL2 and mobile: soft billboards that follow the same centrelines and the same history.
	var ramp := Gradient.new()
	ramp.colors = PackedColorArray([Color(1, 1, 1, 0.85), Color(1, 1, 1, 0.45), Color(1, 1, 1, 0.0)])
	ramp.offsets = PackedFloat32Array([0.0, 0.5, 1.0])
	var tex := GradientTexture2D.new()
	tex.gradient = ramp
	tex.width = 64
	tex.height = 64
	tex.fill = GradientTexture2D.FILL_RADIAL
	tex.fill_from = Vector2(0.5, 0.5)
	tex.fill_to = Vector2(1.0, 0.5)
	var mat := StandardMaterial3D.new()
	mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	mat.billboard_mode = BaseMaterial3D.BILLBOARD_ENABLED
	mat.billboard_keep_scale = true
	mat.vertex_color_use_as_albedo = true
	mat.albedo_texture = tex
	mat.render_priority = 2
	var mm := MultiMesh.new()
	mm.transform_format = MultiMesh.TRANSFORM_3D
	mm.use_colors = true
	mm.mesh = QuadMesh.new()
	mm.instance_count = MAX_JETS * PUFFS_PER_JET
	mm.visible_instance_count = 0
	_plume_buf.resize(MAX_JETS * PUFFS_PER_JET * 16)
	_plume = MultiMeshInstance3D.new()
	_plume.name = "MM_SmokePlume_Fallback"
	_plume.multimesh = mm
	_plume.material_override = mat
	_add_vfx(_plume)


func _add_vfx(gi: GeometryInstance3D) -> void:
	gi.top_level = true                      # instances are written in world space
	gi.layers = VFX_LAYER
	gi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	gi.gi_mode = GeometryInstance3D.GI_MODE_DISABLED
	gi.ignore_occlusion_culling = true
	gi.visible = false
	add_child(gi)


static func shared_noise() -> ImageTexture3D:
	## 32^3 RGBA8, 128 KB, tiles on every axis. R = density, FBM carved into round lobes by inverted Worley cells;
	## GBA = curl of three potentials (v * 0.5 + 0.5).
	if _noise_tex == null:
		var t0 := Time.get_ticks_usec()
		_noise_tex = ImageTexture3D.new()
		_noise_tex.create(Image.FORMAT_RGBA8, NOISE_N, NOISE_N, NOISE_N, false, _bake_noise())
		_noise_ms = float(Time.get_ticks_usec() - t0) / 1000.0
	return _noise_tex


func _acquire_noise() -> ImageTexture3D:
	var tex := shared_noise()
	if not _has_noise_ref:
		_has_noise_ref = true
		_noise_refs += 1
	return tex


static func _release_noise() -> void:
	_noise_refs = maxi(_noise_refs - 1, 0)
	if _noise_refs <= 0:
		_noise_tex = null                       # drops the RID when the last rig exits


static func _noise_bytes(noise_seed: int, freq: float, octaves: int, cells: bool = false) -> PackedByteArray:
	var fn := FastNoiseLite.new()
	fn.seed = noise_seed
	fn.noise_type = FastNoiseLite.TYPE_CELLULAR if cells else FastNoiseLite.TYPE_SIMPLEX_SMOOTH
	if cells:
		fn.cellular_distance_function = FastNoiseLite.DISTANCE_EUCLIDEAN
		fn.cellular_return_type = FastNoiseLite.RETURN_DISTANCE
	fn.frequency = freq
	fn.fractal_type = FastNoiseLite.FRACTAL_FBM if octaves > 1 else FastNoiseLite.FRACTAL_NONE
	fn.fractal_octaves = octaves
	fn.fractal_gain = 0.48
	var bytes := PackedByteArray()
	for img: Image in fn.get_seamless_image_3d(NOISE_N, NOISE_N, NOISE_N, cells):
		img.convert(Image.FORMAT_L8)
		bytes.append_array(img.get_data())
	return bytes


static func _bake_noise() -> Array[Image]:
	var n := NOISE_N
	var nn := n * n
	var density := _noise_bytes(39, 4.4 / float(n), 3)
	var lobes := _noise_bytes(41, 4.0 / float(n), 1, true)          # inverted distance: bright in the middle of each cell
	var buds := _noise_bytes(43, 8.0 / float(n), 1, true)
	var a := _noise_bytes(901, 3.0 / float(n), 1)
	var b := _noise_bytes(978, 3.0 / float(n), 1)
	var c := _noise_bytes(1055, 3.0 / float(n), 1)
	var curl := PackedInt32Array()
	curl.resize(nn * n * 3)
	var w := 0
	for z in range(n):
		var zc := z * nn
		var zp := ((z + 1) % n) * nn
		var zm := ((z + n - 1) % n) * nn
		for y in range(n):
			var yc := y * n
			var row := zc + yc
			var yp := zc + ((y + 1) % n) * n
			var ym := zc + ((y + n - 1) % n) * n
			var rzp := zp + yc
			var rzm := zm + yc
			for x in range(n):
				var xp := row + (x + 1) % n
				var xm := row + (x + n - 1) % n
				curl[w] = c[yp + x] - c[ym + x] - b[rzp + x] + b[rzm + x]
				curl[w + 1] = a[rzp + x] - a[rzm + x] - c[xp] + c[xm]
				curl[w + 2] = b[xp] - b[xm] - a[yp + x] + a[ym + x]
				w += 3
	var sorted := curl.duplicate()
	sorted.sort()
	var peak := maxi(maxi(-sorted[0], sorted[sorted.size() - 1]), 1)
	var gain := 127.0 / float(peak)
	var rgba := PackedByteArray()
	rgba.resize(nn * n * 4)
	w = 0
	var o := 0
	for i in range(nn * n):
		rgba[o] = int(density[i] * 0.55 + lobes[i] * 0.31 + buds[i] * 0.14)
		rgba[o + 1] = int(curl[w] * gain + 127.5)
		rgba[o + 2] = int(curl[w + 1] * gain + 127.5)
		rgba[o + 3] = int(curl[w + 2] * gain + 127.5)
		o += 4
		w += 3
	var slices: Array[Image] = []
	for z in range(n):
		slices.append(Image.create_from_data(n, n, false, Image.FORMAT_RGBA8, rgba.slice(z * nn * 4, (z + 1) * nn * 4)))
	return slices


# =============================================================================
# BUILDING AND OPENINGS
# =============================================================================

## outer is the roof's footprint in frame coordinates (x, z), for a room that fills only part of the building.
## Eaves are placed from it unless the openings list brings its own.
## roof_surface: func(world: Vector3) -> float, the height of the drawn roof above a spot. See the header.
func bind_building(frame: Transform3D, half_extents: Vector3, eave_y: float, ridge_y: float, openings: Array[Dictionary],
		outer: Rect2 = Rect2(), roof_surface: Callable = Callable()) -> void:
	setup(_weather)
	clear_fire()
	_frame = Transform3D(frame.basis.orthonormalized(), frame.origin)
	_half = half_extents
	_eave_y = eave_y
	_ridge_y = maxf(ridge_y, eave_y)
	_roof_surface = roof_surface
	_outer = outer
	if not _outer.has_area():
		_outer = Rect2(-_half.x, -_half.z, _half.x * 2.0, _half.z * 2.0).grow(EAVE_OVERHANG)

	# The box keeps its floor on the real floor: both smoke planes are measured from there
	_room_half = Vector3(_half.x - WALL_MARGIN, _half.y - WALL_MARGIN * 0.5, _half.z - WALL_MARGIN).max(Vector3.ONE * 0.2)
	_room_centre = _frame.translated_local(Vector3(0.0, _room_half.y, 0.0))
	_plane_y = _room_half.y * 2.0
	_interface_y = _plane_y
	_bound = true
	if _interior != null:
		_interior.global_transform = Transform3D(_room_centre.basis.scaled_local(_room_half * 2.0), _room_centre.origin)
		var inv := Projection(_room_centre.affine_inverse())
		for m: ShaderMaterial in [_room_mat, _jet_mat]:
			m.set_shader_parameter("room_from_world", inv)
			m.set_shader_parameter("room_half", _room_half)
		_jet_mat.set_shader_parameter("ground_y", _frame.origin.y)

	_house_box = AABB(_frame.origin, Vector3.ZERO)
	for x: float in [_outer.position.x, _outer.end.x]:
		for z: float in [_outer.position.y, _outer.end.y]:
			var p := _frame * Vector3(x, 0.0, z)
			_house_box = _house_box.expand(p).expand(Vector3(p.x, _ridge_y, p.z))

	for o in openings:
		_store_opening(o)
	_last_opened = ""
	_assign_slots()


func add_or_update_opening(opening: Dictionary) -> void:
	if not _bound:
		push_warning("VolumetricSmokeRig: add_or_update_opening() before bind_building()")
		return
	_store_opening(opening)
	_assign_slots()
	_geo_accum = GEOMETRY_DT


func _store_opening(src: Dictionary) -> void:
	var has_pos := src.has("pos") or src.has("pos_local")
	var pos := Vector3.ZERO
	if src.has("pos"):
		pos = src["pos"]
	elif has_pos:
		pos = _frame * (src["pos_local"] as Vector3)
	var id := str(src.get("id", ""))
	if id == "" and has_pos:
		for k: String in _openings:
			if (_openings[k]["pos"] as Vector3).distance_to(pos) < 0.75:
				id = k
				break
		if id == "":
			id = "at_%.1f_%.1f_%.1f" % [pos.x, pos.y, pos.z]
	var known := _openings.has(id)
	if not known and not has_pos:
		push_warning("VolumetricSmokeRig: new opening '%s' has no position" % id)
		return
	var o: Dictionary = _openings.get(id, {})
	if src.has("kind") or not known:
		o["kind"] = str(src.get("kind", "window")).to_lower()
	var kind: String = o["kind"]
	if has_pos:
		o["pos"] = pos

	if src.has("out"):
		o["out"] = src["out"]
	elif src.has("normal_local"):
		o["out"] = _frame.basis * (src["normal_local"] as Vector3)
	elif not known:
		o["out"] = _nearest_wall_normal(pos)
	var flat: Vector3 = o["out"]
	flat.y = 0.0
	o["out"] = flat.normalized() if flat.length() > 0.05 else _nearest_wall_normal(o["pos"])

	if src.has("half"):
		o["half"] = src["half"]
	elif not known or src.has("width_m") or src.has("height_m"):
		var d := _default_half(kind, o["out"])
		var was: Vector2 = o.get("half", d)
		o["half"] = Vector2(float(src.get("width_m", was.x * 2.0)) * 0.5, float(src.get("height_m", was.y * 2.0)) * 0.5)
	if src.has("sill_y"):
		o["bottom"] = float(src["sill_y"])
	elif not known or has_pos:
		o["bottom"] = maxf((o["pos"] as Vector3).y - _frame.origin.y - (o["half"] as Vector2).y, 0.0)

	var was_open: float = o.get("open", 0.0)
	var always := kind in ["eave", "gable", "ridge", "roof_vent", "roof_cut", "breach", "wall_breach"]
	var now_open := was_open if known else (1.0 if always else 0.0)
	if src.has("open"):
		now_open = float(src["open"])
	elif src.has("open_fraction"):
		now_open = float(src["open_fraction"])
	o["open"] = clampf(now_open, 0.0, 1.0)
	_openings[id] = o
	if was_open < 0.3 and now_open >= 0.3 and _is_wall(kind):
		_last_opened = id


static func _is_wall(kind: String) -> bool:
	return not kind in ["eave", "gable", "ridge", "roof_vent", "roof_cut"]


func _default_half(kind: String, out: Vector3) -> Vector2:
	match kind:
		"door":
			return Vector2(0.455, 1.04)
		"breach", "wall_breach":
			return Vector2(0.6, 0.9)
		"roof_vent", "roof_cut":
			return Vector2(0.61, 0.61)                          # 4 x 4 ft
		"eave":
			var local := _frame.basis.inverse() * out
			return Vector2((_outer.size.y if absf(local.x) > 0.7 else _outer.size.x) * 0.35, 0.07)
		"gable", "ridge":
			return Vector2(0.35, 0.25)
	return Vector2(0.55, 0.65)


func _nearest_wall_normal(pos: Vector3) -> Vector3:
	var p := _frame.affine_inverse() * pos
	var q := Vector2(p.x / maxf(_half.x, 0.1), p.z / maxf(_half.z, 0.1))
	if absf(q.x) > absf(q.y):
		return _frame.basis.x * (1.0 if q.x >= 0.0 else -1.0)
	return _frame.basis.z * (1.0 if q.y >= 0.0 else -1.0)


func _assign_slots() -> void:
	var eaves: Array[String] = []
	var gables: Array[String] = []
	var roofs: Array[String] = []
	var walls: Array[String] = []
	for id: String in _openings:
		match str(_openings[id]["kind"]):
			"eave": eaves.append(id)
			"gable", "ridge": gables.append(id)
			"roof_vent", "roof_cut": roofs.append(id)
			_: walls.append(id)
	if eaves.is_empty():
		_auto_eaves()
	else:
		for i in range(mini(eaves.size(), 4)):
			_fill(EAVE_SLOT + i, Kind.EAVE, eaves[i], _openings[eaves[i]])
	for i in range(mini(gables.size(), 2)):
		_fill(GABLE_SLOT + i, Kind.GABLE, gables[i], _openings[gables[i]])

	# Several roof cuts act as one column above the largest, sized by the total area
	var best := ""
	var area := 0.0
	for id in roofs:
		var h: Vector2 = _openings[id]["half"]
		var cut := h.x * h.y * 4.0 * float(_openings[id]["open"])
		area += cut
		if best == "" or h.x * h.y > (_openings[best]["half"] as Vector2).x * (_openings[best]["half"] as Vector2).y:
			best = id
	if area > MIN_ROOF_CUT_M2:
		_fill(ROOF_SLOT, Kind.ROOF, best, _openings[best])
		_jets[ROOF_SLOT].half = Vector2.ONE * sqrt(area) * 0.5
	else:
		_jets[ROOF_SLOT] = Jet.new()

	# The widest openings win; one that already has a slot keeps it, so its smoke never jumps
	walls.sort_custom(func(p: String, q: String) -> bool: return _wall_rank(p) > _wall_rank(q))
	walls = walls.slice(0, MAX_JETS - WALL_SLOT)
	for s in range(WALL_SLOT, MAX_JETS):
		if _jets[s].kind != Kind.NONE and not _jets[s].id in walls:
			_jets[s] = Jet.new()
			if s == _bd_slot:
				_bd_slot = -1
	for id in walls:
		var slot := -1
		for s in range(WALL_SLOT, MAX_JETS):
			if _jets[s].id == id:
				slot = s
				break
			if slot < 0 and _jets[s].kind == Kind.NONE:
				slot = s
		_fill(slot, Kind.WALL, id, _openings[id])


func _wall_rank(id: String) -> float:
	var h: Vector2 = _openings[id]["half"]
	var pinned := 100.0 if _bd_slot >= 0 and _jets[_bd_slot].id == id else 0.0
	return pinned + h.x * h.y * (0.1 + 4.0 * float(_openings[id]["open"])) + (0.5 if id == _last_opened else 0.0)


func _fill(slot: int, kind: int, id: String, o: Dictionary) -> void:
	var j := _jets[slot]
	if j.id != id or j.kind != kind:
		j = Jet.new()
		_jets[slot] = j
		j.kind = kind
		j.id = id
		j.seed01 = fposmod(float(slot) * 0.381966 + 0.11, 1.0)
	j.out = o["out"]
	j.half = o["half"]
	j.pos = _under_roof(kind, o["pos"], j.out, j.half)
	j.bottom = float(o.get("bottom", 0.0))
	j.open = float(o["open"])
	j.scale = NOISE_ATTIC if kind == Kind.EAVE or kind == Kind.GABLE else NOISE_WALL
	j.stretch = 0.8 if kind == Kind.WALL and j.open < 0.05 else 0.7


func _roof_is_pitched() -> bool:
	return _ridge_y - _eave_y > 0.6


func _auto_eaves() -> void:
	## Pitched roof: two slits under each long eave. Flat roof: one slit per side.
	var c := _outer.get_center()
	var h := _outer.size * 0.5
	var along_x := h.x >= h.y                                       # the ridge follows the long side
	var spots: Array[Array] = []                                    # local x, local z, out, half length
	if _roof_is_pitched():
		for side: float in [1.0, -1.0]:
			for part: float in [-0.5, 0.5]:
				if along_x:
					spots.append([c.x + h.x * part, c.y + h.y * side, Vector3(0, 0, side), h.x * 0.40])
				else:
					spots.append([c.x + h.x * side, c.y + h.y * part, Vector3(side, 0, 0), h.y * 0.40])
	else:
		for side: float in [1.0, -1.0]:
			spots.append([c.x, c.y + h.y * side, Vector3(0, 0, side), h.x * 0.75])
			spots.append([c.x + h.x * side, c.y, Vector3(side, 0, 0), h.y * 0.75])
	for i in range(4):
		var s := spots[i]
		var p := _frame * Vector3(float(s[0]), 0.0, float(s[1]))
		p.y = _eave_y - EAVE_TUCK
		_fill(EAVE_SLOT + i, Kind.EAVE, "auto_eave_%d" % i, {
			"pos": p, "out": _frame.basis * (s[2] as Vector3), "half": Vector2(float(s[3]), 0.07), "open": 1.0})


func _roof_y(p: Vector3) -> float:
	## Height of the roof over a spot; its edge for a spot beside it.
	if _roof_surface.is_valid():
		return float(_roof_surface.call(p))
	if not _roof_is_pitched():
		return _eave_y
	var l := _frame.affine_inverse() * p
	var h := _outer.size * 0.5
	var d := (Vector2(l.x, l.z) - _outer.get_center()).abs()
	var near := minf(h.x - d.x, h.y - d.y)                          # a hip climbs equally from all four sides
	return lerpf(_eave_y, _ridge_y, clampf(near / maxf(minf(h.x, h.y), 0.1), 0.0, 1.0))


func _under_roof(kind: int, pos: Vector3, out: Vector3, half: Vector2) -> Vector3:
	## Moves an opening down to where the building really has it. Never up: a low opening is a low opening.
	match kind:
		Kind.EAVE:
			pos.y = minf(pos.y, minf(_eave_y, _roof_y(pos)) - EAVE_TUCK)
		Kind.GABLE:
			pos.y = minf(pos.y, _roof_y(pos - out * 0.30) - half.y - ROOF_SINK)    # the roof just behind the louvre
		Kind.ROOF:
			pos.y = minf(pos.y, _roof_y(pos)) - ROOF_SINK
		Kind.WALL:
			pos.y = minf(pos.y, _eave_y - half.y)
	return pos


# =============================================================================
# FRAME UPDATE
# =============================================================================

func update_from_vvdc(vvdc: Dictionary, fire_center: Vector3, sun_dir: Vector3, wind_vec: Vector3, delta: float) -> void:
	if not _bound or delta <= 0.0:
		return
	delta = minf(delta, 0.25)
	_active = true
	_clock += delta
	_wind = wind_vec

	_read_backdraft(vvdc)
	_read_gas_flame(vvdc)
	_push_history(vvdc, delta)
	_read_pulse(vvdc, delta)

	_geo_accum += delta
	var geo := _geo_accum >= GEOMETRY_DT or _bd == Bd.INRUSH or _bd == Bd.BLAST
	var geo_dt := _geo_accum
	if geo:
		_geo_accum = 0.0
	var any := false
	for i in range(MAX_JETS):
		var j := _jets[i]
		if j.kind == Kind.NONE:
			continue
		if geo:
			_ease_jet(j, i == _bd_slot, vvdc, geo_dt)
		_step_jet(j, i, delta)
		any = any or _is_live(j)
	_update_flash(delta)

	if _fallback:
		if geo:
			_write_plume(any)
		return
	if geo:
		_write_boxes()
	_upload(vvdc, fire_center, sun_dir, delta)


func _read_backdraft(v: Dictionary) -> void:
	var s := str(v.get("backdraft_stage", "NONE")).to_upper()
	if s == "NONE" or s == "":
		s = str(v.get("stage", ""))
	var now: int = Bd.NONE
	if s.contains("INRUSH"):
		now = Bd.INRUSH
	elif s.contains("DEFLAG") or s.contains("BLAST"):
		now = Bd.BLAST
	elif s.contains("POST"):
		now = Bd.AFTER
	_bd_progress = clampf(float(v.get("backdraft_progress", 0.0)), 0.0, 1.0)
	_surge = clampf(float(v.get("inrush_surge", 0.5)), 0.0, 1.0)
	_fireball_m = float(v.get("fireball_radius_m", 0.0))
	if now == Bd.BLAST and _fireball_m <= 0.0 and not v.has("fireball_radius_m"):
		_fireball_m = 9.5 * (1.0 - pow(1.0 - minf(_bd_progress / 0.6, 1.0), 2.0))
	if now != _bd and (now == Bd.INRUSH or (now == Bd.BLAST and _bd_slot < 0)):
		_bd_slot = _pick_backdraft_slot(str(v.get("backdraft_opening_id", "")))
	elif now == Bd.NONE:
		_bd_slot = -1
	_bd = now


func _read_gas_flame(v: Dictionary) -> void:
	## Smoke that is hot, rich and has air burns by itself. Sources that do not report it fall back to temperature alone.
	var temp := float(v.get("temp_upper_c", 20.0))
	_rollover = clampf(float(v.get("rollover_intensity", smoothstep(520.0, 620.0, temp))), 0.0, 1.0)
	# The first ghosting flames run along the ceiling well before the layer burns as a whole. None without air, none in steam
	var air := smoothstep(9.0, 14.0, float(v.get("o2_pct", v.get("o2_percent", 21.0))))
	if _bd == Bd.AFTER or bool(v.get("flashover_active", false)):
		air = 1.0
	if _bd != Bd.INRUSH:
		_rollover = maxf(_rollover, GHOST_ROLLOVER * smoothstep(450.0, 560.0, temp) * air * (1.0 - smoothstep(0.05, 0.35, float(v.get("steam_fraction", 0.0)))))
	_lintel_flame = clampf(float(v.get("lintel_flame", 0.0)), 0.0, 1.0)
	_attic_flame = smoothstep(520.0, 680.0, float(v.get("attic_temp_c", 20.0)))


func _pick_backdraft_slot(id: String) -> int:
	## The opening named by the simulation, else the last one opened, else the widest.
	var best := -1
	var best_rank := -1.0
	for s in range(WALL_SLOT, MAX_JETS):
		var j := _jets[s]
		if j.kind != Kind.WALL:
			continue
		var rank := j.half.x * j.half.y * (0.01 + j.open)
		if id != "" and j.id == id:
			rank += 1000.0
		elif j.id == _last_opened and j.open >= 0.3:
			rank += 100.0
		if rank > best_rank:
			best_rank = rank
			best = s
	return best


static func _vec3(v: Variant, fallback: Vector3) -> Vector3:
	if v is Color:
		return Vector3(v.r, v.g, v.b)
	if v is Vector3:
		return v
	return fallback


func _reset_history() -> void:
	for a: PackedVector4Array in [_history_rgba, _history_turb, _history_rgba_attic, _history_turb_attic]:
		a.resize(HISTORY)
		a.fill(Vector4.ZERO)
	_history_lag = 0.0
	_history_age = 0.0


func _push_history(v: Dictionary, delta: float) -> void:
	_history_lag += delta
	_history_age += delta
	while _history_lag >= HISTORY_DT:
		_history_lag -= HISTORY_DT
		for a: PackedVector4Array in [_history_rgba, _history_turb, _history_rgba_attic, _history_turb_attic]:
			a.insert(1, a[0])
			a.resize(HISTORY)
	# Room smoke: the plume turns white well before steam fills the room: the same curve the physics uses for its colour
	var steam_raw := float(v.get("steam_fraction", 0.0))
	var steam := smoothstep(0.10, 0.60, steam_raw)
	var c := _vec3(v.get("color_rgb"), Vector3(0.05, 0.047, 0.045))
	var heat := clampf(float(v.get("fire_glow_intensity", 0.0)), 0.0, 1.5) * smoothstep(420.0, 620.0, float(v.get("temp_upper_c", 20.0)))
	# V15S Hollywood-Tune pass #1: vent-limited pumping (o2 < 14% or pulse_amp > 0.25) becomes OPPRESSIVE, OPAQUE, PITCH-BLACK.
	# Accept either o2_pct (FireZoneDynamics) or o2_percent.
	var pulse_amp := clampf(float(v.get("pulse_amp", 0.0)), 0.0, 1.0)
	var o2_pct := float(v.get("o2_pct", v.get("o2_percent", 21.0)))
	var vent_limited := clampf(maxf(
			(pulse_amp - VENT_PULSE_ON) / VENT_PULSE_SPAN,
			(VENT_O2_ON - o2_pct) / VENT_O2_SPAN), 0.0, 1.0)
	c = c.lerp(VENT_BLACK, vent_limited)
	# Chief's water-application steam shift: above 0.35 steam_fraction the room goes unmistakably PURE-WHITE.
	var steam_shift := clampf((steam_raw - STEAM_ON) / STEAM_SPAN, 0.0, 1.0)
	c = c.lerp(STEAM_WHITE, steam_shift)
	_history_rgba[0] = Vector4(c.x, c.y, c.z, _room_density(v))
	# color_rgb already holds the room's share of wood smoke; sending the ratio as well would turn black smoke brown
	_history_turb[0] = Vector4(steam, clampf(float(v.get("turbulence", 0.5)), 0.0, 1.0), 0.0, heat)
	# Attic smoke: water on the room fire does not touch it, so brown eaves over white windows mean fire is still overhead.
	# Only steam made in the attic itself (optional attic_steam_fraction) may whiten it
	var wood := clampf(float(v.get("attic_wood_ratio", v.get("wood_ratio", 0.85))), 0.0, 1.0)
	var attic_density := clampf(float(v.get("attic_smoke_density", 0.0)), 0.0, 1.0)
	var attic_steam := smoothstep(0.10, 0.60, float(v.get("attic_steam_fraction", 0.0)))
	var brown := Vector3(0.43, 0.31, 0.21).lerp(Vector3(0.30, 0.20, 0.12), attic_density)
	brown = Vector3(0.06, 0.055, 0.05).lerp(brown, smoothstep(0.15, 0.75, wood))
	# Above WOOD_ON push hard toward warm tobacco-brown / tan so the eave & gable jets read unmistakably as wood smoke
	var wood_warm := clampf((wood - WOOD_ON) / WOOD_SPAN, 0.0, 1.0)
	brown = brown.lerp(WOOD_TOBACCO, wood_warm)
	# FireZoneDynamics mixes room steam into attic_color_rgb; go back to its own unsteamed colour by the same measure
	var ac := _vec3(v.get("attic_color_rgb"), brown).lerp(brown, steam)
	# Even at full water steam the attic must stay brown: snap it back to brown by the wood-warm weight
	ac = ac.lerp(brown, wood_warm * steam_shift)
	_history_rgba_attic[0] = Vector4(ac.x, ac.y, ac.z, attic_density)
	_history_turb_attic[0] = Vector4(attic_steam, clampf(0.28 + 0.14 * float(v.get("eave_velocity_mps", 0.0)), 0.0, 1.0), wood, 0.0)


static func _room_density(v: Dictionary) -> float:
	if v.has("extinction_m"):
		return clampf(float(v["extinction_m"]) / SIGMA_ROOM, 0.0, 1.0)
	return clampf(float(v.get("density", 0.0)), 0.0, 1.0)


func _read_pulse(v: Dictionary, delta: float) -> void:
	var phase := float(v.get("pulse_phase", 0.0))
	if v.has("pulse_hz"):
		_pulse_rate = TAU * float(v["pulse_hz"])
	else:
		_pulse_rate = clampf(fposmod(phase - _pulse_phase, TAU) / delta, 0.0, TAU)
	_pulse_phase = fposmod(phase, TAU)


func _ease_jet(j: Jet, is_bd: bool, v: Dictionary, dt: float) -> void:
	## Moves one jet's shape towards what the fire now asks for, over about 0.6 s.
	var attic := j.kind != Kind.WALL
	var density := _history_rgba_attic[0].w if attic else _history_rgba[0].w
	var volume := clampf(float(v.get("volume", 0.5)), 0.0, 1.0)
	var steam := _history_turb[0].x
	var turb := _history_turb_attic[0].y if attic else _history_turb[0].y
	var push := float(v.get("eave_velocity_mps", 0.0)) if attic else float(v.get("velocity_mps", 0.0))
	var amp := clampf(float(v.get("pulse_amp", 0.0)), 0.0, 1.0)
	var k := 1.0 - exp(-dt / 0.22)

	var flowing := density > 0.012 and (push > 0.04 or amp > 0.05) and (attic or volume > 0.01)
	# An open door or window relieves the pressure behind the seams of the closed ones, unless the building is pulsing
	if not attic and j.open < 0.05 and amp <= 0.05 and _lead_opening() >= 0:
		flowing = false
	j.level = move_toward(j.level, 1.0 if flowing or (is_bd and (_bd == Bd.INRUSH or _bd == Bd.BLAST)) else 0.0, dt / 0.7)
	if is_bd and _bd == Bd.BLAST:
		# The front hides the whole jet at this instant, so the switch cannot be seen
		j.u = BLAST_MPS
		j.max_age = BLAST_AGE
		j.r0 = 0.35
		j.spread = 0.24
		j.buoy = lerpf(1.5, 5.0, smoothstep(0.45, 1.0, _bd_progress))
		j.intake_share = 0.0
		j.intake = 0.0
		j.amp = 0.0
		return

	var u := maxf(push, 0.3)
	var hot := smoothstep(0.8, 5.0, u)
	var age := lerpf(3.2, 1.45, hot)
	var buoy := lerpf(1.4, 4.4, hot) * (1.0 - 0.5 * steam)
	var r0 := lerpf(0.18, 0.22, hot) * lerpf(0.7, 1.25, volume)
	var spread := lerpf(0.14, 0.24, turb)
	var share := 0.0
	var suck := 0.0
	match j.kind:
		Kind.EAVE:
			r0 = 0.15
			buoy = 1.0
			age = lerpf(1.8, 2.6, smoothstep(0.3, 3.0, u))      # a lazy push thins out close to the soffit
		Kind.GABLE:
			r0 = 0.20
			buoy = 1.3
			age = lerpf(1.8, 2.6, smoothstep(0.3, 3.0, u))
		Kind.ROOF:
			u = clampf(push * 2.0, 4.0, 7.5)
			buoy = 1.5
			age = 3.0
			r0 = 0.30
			spread = 0.24
		Kind.WALL:
			if j.open < 0.05:
				r0 = 0.10 + 0.05 * volume
			else:
				amp *= 0.35
				# Smoke leaves above the neutral plane, air enters below it
				var plane := float(v.get("neutral_plane_y", 1.2))
				share = clampf((plane - j.bottom) / maxf(j.half.y * 2.0, 0.1), 0.22, 0.48)
				suck = clampf(float(v.get("intake_velocity_mps", u * 0.3)) / 1.5, 0.0, 1.0)
			if is_bd and _bd == Bd.INRUSH:
				share = 0.88
				suck = 1.0
				amp = 0.0
	if attic:
		amp *= 0.7
	# While the building breathes, velocity_mps swings with every breath. Average it out, or the plume would pump in length
	var ku := 1.0 - exp(-dt / 1.6) if _pulse_rate > 0.1 else k
	j.u = lerpf(j.u, u, ku) if j.u > 0.0 else u
	j.max_age = lerpf(j.max_age, age, k)
	j.buoy = lerpf(j.buoy, buoy, k)
	j.r0 = lerpf(j.r0, r0, k)
	j.spread = lerpf(j.spread, spread, k)
	j.intake_share = lerpf(j.intake_share, share, k)
	j.intake = lerpf(j.intake, suck, k)
	j.amp = lerpf(j.amp, amp, k)


func _step_jet(j: Jet, slot: int, delta: float) -> void:
	## Integrates phases every frame. Only the phase sees the breath: the plume itself must not stretch with it.
	var breath := sin(_pulse_phase)
	j.u_now = j.u * (1.0 + (PULSE_OUT if breath > 0.0 else PULSE_IN) * j.amp * breath)
	if _bd == Bd.INRUSH:
		j.u_now = -INRUSH_MPS if slot == _bd_slot else -0.35 * j.u
	if slot == _bd_slot and _bd == Bd.INRUSH:
		j.front = lerpf(j.max_age, 0.12, smoothstep(0.0, 0.9, _bd_progress))
		j.flame = 0.0
		j.bulge = 0.0
		j.swallow = smoothstep(0.0, 0.15, _bd_progress) * (0.45 + 0.55 * _surge)
	elif slot == _bd_slot and _bd == Bd.BLAST:
		j.front = maxf(_fireball_m / BLAST_MPS, 0.01)
		j.flame = lerpf(1.0, 0.45, smoothstep(0.5, 1.0, _bd_progress))
		j.bulge = lerpf(1.4, 0.7, _bd_progress)
	else:
		var burn := _gas_flame(j)
		j.flame = move_toward(j.flame, burn, delta / (0.5 if burn > j.flame else 2.5))
		j.bulge = move_toward(j.bulge, 0.0, delta / 1.2)
		if j.front < NO_FRONT:
			j.front += delta
			if j.front > j.max_age + 0.1:
				j.front = NO_FRONT
	var turb := _history_turb[0].y if j.kind == Kind.WALL else _history_turb_attic[0].y
	if _bd != Bd.INRUSH:
		j.swallow = move_toward(j.swallow, 0.0, delta / 0.15)
	j.flow += j.u_now * j.scale * j.stretch * delta
	j.boil = fposmod(j.boil + (0.03 + 0.14 * turb) * delta, 1.0)
	var draw := INRUSH_MPS * (0.4 + 1.1 * _surge + 0.9 * _bd_progress) if slot == _bd_slot and _bd == Bd.INRUSH else 1.6
	j.intake_phase = fposmod(j.intake_phase + draw * 0.35 * delta, 1.0)


func _gas_flame(j: Jet) -> float:
	## Share of a jet's smoke that burns as it leaves. Kept well under a fireball, so flame shows as tongues in the smoke.
	if _bd == Bd.INRUSH or (_bd == Bd.BLAST and j.kind != Kind.EAVE):
		return 0.0
	var lick := 0.80 + 0.20 * sin(_clock * 6.1 + j.seed01 * 40.0) * sin(_clock * 3.7 + j.seed01 * 17.0)
	match j.kind:
		Kind.WALL:
			return 0.58 * _lintel_flame * j.open * lick if j.open >= 0.05 else 0.0
		Kind.ROOF:
			return 0.50 * _attic_flame * lick
		Kind.EAVE:
			# A backdraft drives burning gas up through the ceiling: it rolls out from under the soffit until water stops it
			var driven := smoothstep(0.15, 0.6, _bd_progress) if _bd == Bd.BLAST else (_rollover if _bd == Bd.AFTER else 0.0)
			driven *= 1.0 - smoothstep(0.05, 0.45, _history_turb[0].x)
			return 0.62 * maxf(driven, 0.8 * _attic_flame) * lick
	return 0.0


func _jet_half(j: Jet) -> Vector2:
	## Half size of the part that exhausts.
	if j.kind != Kind.WALL:
		return j.half
	if j.open < 0.05:
		return Vector2(j.half.x, 0.045)
	return Vector2(j.half.x * lerpf(0.35, 1.0, j.open), j.half.y * (1.0 - j.intake_share))


func _jet_origin(j: Jet) -> Vector3:
	if j.kind == Kind.ROOF:
		return j.pos
	var p := j.pos + j.out * 0.02
	if j.kind == Kind.WALL:
		p.y += j.half.y - maxf(_jet_half(j).y, LINTEL_TUCK)         # both the head seam and the exhaust sit at the top
	return p


func _jet_velocity(j: Jet) -> Vector3:
	match j.kind:
		Kind.ROOF:
			return Vector3(0.0, j.u, 0.05)
		Kind.EAVE:
			return Vector3(0.0, -0.06 * j.u, j.u)                   # rolls out from under the soffit before it lifts
	return Vector3(0.0, 0.0, j.u)


func _jet_drag(j: Jet) -> float:
	## m/s2 along the way out. The air a jet drags along slows it, so it stands up into a rising column instead of flying on.
	if j.kind == Kind.ROOF or j.max_age < 1.0:
		return 0.0
	return -DRAG_WALL * j.u / j.max_age


func _wind_share(j: Jet, slot: int) -> float:
	if slot == _bd_slot and _bd == Bd.BLAST:
		return 0.15
	match j.kind:
		Kind.ROOF: return 1.0
		Kind.GABLE: return 0.9
		Kind.EAVE: return 0.6
	return 0.75 if j.open >= 0.05 else 0.5


func _jet_sigma(j: Jet) -> float:
	## Extinction at the opening for density 1, 1/m.
	if j.kind == Kind.WALL:
		return SIGMA_ROOM * j.level
	return SIGMA_ATTIC * (1.5 if j.kind == Kind.ROOF else 1.0) * j.level


func _jet_density(j: Jet) -> float:
	## Densest smoke still in the air, 0..1: what left a moment ago must drift away before the jet may be dropped.
	var strip := _history_rgba if j.kind == Kind.WALL else _history_rgba_attic
	var most := 0.0
	for k in range(mini(int(j.max_age / HISTORY_DT) + 2, HISTORY)):
		most = maxf(most, strip[k].w)
	return most


func _is_live(j: Jet) -> bool:
	if j.kind == Kind.NONE or j.level <= 0.01:
		return false
	return _jet_sigma(j) * _jet_density(j) > LIVE_EXTINCTION or j.flame > LIVE_FLAME or j.intake > LIVE_INTAKE


static func _step_budget(jets: int) -> int:
	## Ray steps per jet. The shader lowers them further with distance. Measured on an M2, see get_rig_stats().
	return 9 if jets <= 4 else (7 if jets <= 8 else 6)


func _write_boxes() -> void:
	## Fits each box to its jet, then lists the boxes far to near.
	var cam := _camera_position()
	var dist: Array[Vector2] = []
	var bounds := _house_box
	for i in range(MAX_JETS):
		var j := _jets[i]
		if not _is_live(j):
			continue
		var yaw := atan2(j.out.x, j.out.z)
		var ax := Vector3(cos(yaw), 0.0, -sin(yaw))
		var az := Vector3(sin(yaw), 0.0, cos(yaw))
		var half := _jet_half(j)
		var vel := _jet_velocity(j)
		var open_air := j.kind == Kind.ROOF
		var share := _wind_share(j, i)
		# Same formula as bend_accel() in the jet shader
		var acc := Vector3(0.0, j.buoy, _jet_drag(j)) + Vector3(_wind.dot(ax), _wind.y, _wind.dot(az)) * WIND_RESPONSE * share
		if not open_air:
			acc.z = maxf(acc.z, -1.6 * maxf(vel.z, 0.0) / maxf(j.max_age, 0.1))
		var speed := vel.length()
		var pull := Vector3(acc.x, acc.y, maxf(acc.z, 0.0)).length()    # arc_accel() in the shader
		var lo := Vector3(-half.x, -half.y, 0.0)
		var hi := Vector3(half.x, half.y, 0.1)
		var last := minf(j.max_age, j.front + 0.02 + (GEOMETRY_DT if j.front < NO_FRONT else 0.0))
		var sigma := _jet_sigma(j) * maxf(_jet_density(j), j.flame)
		var turb := maxf(_u_color[i].w, _history_turb[0].y if j.kind == Kind.WALL else _history_turb_attic[0].y)
		# Noise erodes the edge: jet_texture() leaves nothing beyond this many radii, and the march stops at 1.55
		var edge := minf(1.55, 1.25 + 0.6 * turb)
		for s in range(BOX_SAMPLES + 1):
			var t := last * float(s) / BOX_SAMPLES
			var c := vel * t + acc * (0.5 * t * t)
			var tangent := (vel + acc * t + Vector3(0.0, 0.0, 1e-4)).normalized()
			var side := (Vector3.RIGHT - tangent * tangent.x + Vector3(0.0, 1e-4, 0.0)).normalized()
			var up := tangent.cross(side)
			var r := (j.r0 + j.spread * (speed * t + 0.5 * pull * t * t)) * (1.0 + 0.25 * j.amp)
			var head := (t - j.front) / maxf(0.22 * j.max_age, 0.01)
			r *= 1.0 + j.bulge * exp(-head * head)
			var e := side.abs() * (half.x * 0.8 + edge * r) + up.abs() * (half.y * 0.8 + edge * r)
			lo = lo.min(c - e)
			hi = hi.max(c + e)
			# Stop where dilution and the fade with age leave nothing to see, as in jet_locate()
			var thin := (half.x + j.r0) * (half.y + j.r0) / maxf((half.x + r) * (half.y + r), 1e-4)
			var left := sigma * pow(clampf(thin, 0.0, 1.0), 0.6) * (1.0 - smoothstep(0.65, 1.0, t / maxf(j.max_age, 0.1)))
			if left * 2.0 * (r + minf(half.x, half.y)) < EDGE_DEPTH:
				break
		if j.intake > 0.01:
			var reach := lerpf(INTAKE_REACH, INRUSH_REACH, j.swallow)
			lo.y = minf(lo.y, -half.y - j.half.y * 2.0 * j.intake_share)
			lo.x = minf(lo.x, -half.x - 0.35 * reach)
			hi.x = maxf(hi.x, half.x + 0.35 * reach)
			hi.z = maxf(hi.z, reach)
		if not open_air:
			lo.z = -0.15
		j.lo = lo - Vector3(0.12, 0.12, 0.0)
		j.hi = hi + Vector3.ONE * 0.12

		var origin := _jet_origin(j)
		var size := j.hi - j.lo
		var mid := (j.lo + j.hi) * 0.5
		var centre := origin + ax * mid.x + Vector3.UP * mid.y + az * mid.z
		var reach_w := Vector3(absf(ax.x) * size.x + absf(az.x) * size.z, size.y, absf(ax.z) * size.x + absf(az.z) * size.z)
		bounds = bounds.merge(AABB(centre - reach_w * 0.5, reach_w))
		dist.append(Vector2(cam.distance_squared_to(centre), float(i)))

		var b := i * 16
		_buf[b] = ax.x * size.x
		_buf[b + 1] = 0.0
		_buf[b + 2] = az.x * size.z
		_buf[b + 3] = centre.x
		_buf[b + 4] = 0.0
		_buf[b + 5] = size.y
		_buf[b + 6] = 0.0
		_buf[b + 7] = centre.y
		_buf[b + 8] = ax.z * size.x
		_buf[b + 9] = 0.0
		_buf[b + 10] = az.z * size.z
		_buf[b + 11] = centre.z
		_buf[b + 12] = float(i)

		var attic := j.kind != Kind.WALL
		_u_origin[i] = Vector4(origin.x, origin.y, origin.z, yaw)
		_u_lo[i] = Vector4(j.lo.x, j.lo.y, j.lo.z, j.scale)
		_u_hi[i] = Vector4(j.hi.x, j.hi.y, j.hi.z, j.stretch)
		_u_shape[i] = Vector4(half.x, half.y, j.r0, j.spread)
		_u_vel[i] = Vector4(vel.x, vel.y, vel.z, j.max_age)
		_u_acc[i] = Vector4(0.0, j.buoy, _jet_drag(j), _jet_sigma(j))
		_u_mix[i] = Vector4(1.0 if attic else 0.0, 1.0, 1.0 if open_air else 0.0, j.swallow)
		var now := _history_rgba_attic[0] if attic else _history_rgba[0]
		_u_color[i] = Vector4(now.x, now.y, now.z, _history_turb_attic[0].y if attic else _history_turb[0].y)

	dist.sort_custom(func(p: Vector2, q: Vector2) -> bool: return p.x > q.x)
	_order.clear()
	var sorted := PackedFloat32Array()
	for d in dist:
		var i := int(d.y)
		_order.append(i)
		sorted.append_array(_buf.slice(i * 16, i * 16 + 16))
	sorted.resize(MAX_JETS * 16)
	_mm.multimesh.visible_instance_count = _order.size()
	_mm.multimesh.buffer = sorted
	_mm.custom_aabb = bounds.grow(0.5)

	# Indoors, in thick smoke with nothing open, no outside jet can be seen
	var blind := false
	if _layer_density > 2.0:
		var local := (_room_centre.affine_inverse() * cam).abs()
		blind = local.x < _room_half.x and local.y < _room_half.y and local.z < _room_half.z
		for s in range(WALL_SLOT, MAX_JETS):
			blind = blind and not (_jets[s].kind == Kind.WALL and _jets[s].open >= 0.05)
	var away := cam.distance_to(_frame.origin)
	_mm.visible = not _order.is_empty() and not blind and away < HIDE_M
	# In the middle of a blast the fireball covers most of what the jets draw
	_jet_mat.set_shader_parameter("steps", BLAST_STEPS if _bd == Bd.BLAST else _step_budget(_order.size()))
	for p: Array in [["jet_origin", _u_origin], ["jet_lo", _u_lo], ["jet_hi", _u_hi], ["jet_shape", _u_shape],
			["jet_vel", _u_vel], ["jet_acc", _u_acc], ["jet_color", _u_color], ["jet_mix", _u_mix]]:
		_jet_mat.set_shader_parameter(p[0], p[1])


func _update_flame_energy(v: Dictionary, delta: float) -> void:
	## HDR brightness of everything that burns. Jumps up with flashover or the blast, dies down over about a second.
	var fire := clampf(float(v.get("fire_glow_intensity", 0.0)), 0.0, 1.0)
	var want := _base_energy
	if _bd == Bd.BLAST:
		want = lerpf(BLAST_ENERGY, BLAST_TAIL_ENERGY, smoothstep(0.4, 1.0, _bd_progress))
	elif bool(v.get("flashover_active", false)) or _bd == Bd.AFTER:
		want = lerpf(FLASHOVER_ENERGY + FLASHOVER_GAIN * fire, _base_energy, _history_turb[0].x)
	else:
		# Burning smoke ahead of flashover has to read as fire, not as embers
		want = lerpf(_base_energy, ROLLOVER_ENERGY, maxf(_rollover, _lintel_flame) * (1.0 - _history_turb[0].x))
	_flame_energy = lerpf(_flame_energy, want, 1.0 - exp(-delta / (0.06 if want > _flame_energy else 0.5)))
	_jet_mat.set_shader_parameter("flame_energy", _flame_energy)
	_room_mat.set_shader_parameter("flame_energy", _flame_energy)


func _opening_firelight(j: Jet, v: Dictionary) -> float:
	## HDR firelight the smoke picks up as it leaves. Steam in front of the fire puts it out.
	var light := j.flame * _flame_energy * 0.9
	if j.kind == Kind.WALL:
		var fire := clampf(float(v.get("fire_glow_intensity", 0.0)), 0.0, 1.5) * (0.6 if _bd == Bd.INRUSH else 1.0)
		light = maxf(light, fire * _flame_energy * 0.75 * lerpf(0.15, 1.0, j.open) * (1.0 - _history_turb[0].x))
	else:
		var fire := smoothstep(450.0, 700.0, float(v.get("attic_temp_c", 20.0)))
		light = maxf(light, fire * _flame_energy * 0.55 * (1.0 - _history_turb_attic[0].x))
	return light


func _upload(v: Dictionary, fire_center: Vector3, sun_dir: Vector3, delta: float) -> void:
	_update_flame_energy(v, delta)
	for i in _order:
		var j := _jets[i]
		_u_phase[i] = Vector4(fposmod(j.flow, 1.0), j.boil, _pulse_phase, j.intake_phase)
		_u_pulse[i] = Vector4(j.amp, _pulse_rate, 0.0, _wind_share(j, i))
		_u_event[i] = Vector4(j.flame, j.front, j.bulge, _opening_firelight(j, v))
		_u_intake[i] = Vector4(j.intake, j.half.y * 2.0 * j.intake_share, lerpf(INTAKE_REACH, INRUSH_REACH, j.swallow), j.seed01)
	var m := _jet_mat
	m.set_shader_parameter("jet_phase", _u_phase)
	m.set_shader_parameter("jet_pulse", _u_pulse)
	m.set_shader_parameter("jet_event", _u_event)
	m.set_shader_parameter("jet_intake", _u_intake)
	m.set_shader_parameter("history_rgba", _history_rgba)
	m.set_shader_parameter("history_params", _history_turb)
	m.set_shader_parameter("history_rgba_attic", _history_rgba_attic)
	m.set_shader_parameter("history_params_attic", _history_turb_attic)
	m.set_shader_parameter("history_lag", _history_lag)
	m.set_shader_parameter("wind_vec", _wind)
	m.set_shader_parameter("sun_dir", sun_dir.normalized() if sun_dir.length() > 0.01 else Vector3.UP)

	# --- interior layer ---
	var k := 1.0 - exp(-delta / 0.25)
	var top := _room_half.y * 2.0
	_plane_y = lerpf(_plane_y, clampf(float(v.get("neutral_plane_y", 1.65)), 0.05, top), k)
	_interface_y = lerpf(_interface_y, clampf(float(v.get("layer_interface_y", 1.65)), 0.05, top), k)
	var volume := clampf(float(v.get("volume", 0.5)), 0.0, 1.0)
	_layer_density = _history_rgba[0].w * SIGMA_ROOM * smoothstep(0.0, 0.15, volume)
	var steam := _history_turb[0].x
	var turb := _history_turb[0].y
	var breath := sin(_pulse_phase) * clampf(float(v.get("pulse_amp", 0.0)), 0.0, 1.0)
	var inlet := Vector4.ZERO
	var roof := Vector4.ZERO
	var drift := _frame.basis.inverse() * _wind * 0.03 + Vector3(0.05, 0.10 * turb, 0.03)
	var lead := _lead_opening()
	if lead >= 0:
		var p := _room_centre.affine_inverse() * _jets[lead].pos
		inlet = Vector4(p.x, p.z, 1.3, 0.35 * _jets[lead].open * _jets[lead].intake)
		# Ceiling smoke runs out of the opening, and is sucked back as air rushes in
		var way := (_frame.basis.inverse() * _jets[lead].out) * clampf(_jets[lead].u_now, -3.0, 3.0) * 0.16
		drift -= way
	if _jets[ROOF_SLOT].kind == Kind.ROOF:
		var q := _room_centre.affine_inverse() * _jets[ROOF_SLOT].pos
		roof = Vector4(q.x, q.z, 1.6, 0.45)
	drift += Vector3(0.0, 0.08 * breath, 0.0)
	_drift = (_drift + drift * 0.31 * delta).posmod(1.0)
	_roll = fposmod(_roll + 1.4 * 0.28 * delta, 1.0)
	var r := _room_mat
	r.set_shader_parameter("neutral_plane_y", _plane_y)
	r.set_shader_parameter("layer_interface_y", _interface_y)
	r.set_shader_parameter("layer_density", _layer_density)
	r.set_shader_parameter("haze_below", minf(0.06, 0.05 * volume * _history_rgba[0].w))
	var c := _history_rgba[0]
	r.set_shader_parameter("smoke_rgb", Vector3(c.x, c.y, c.z))
	r.set_shader_parameter("steam_fraction", steam)
	r.set_shader_parameter("turbulence", turb)
	r.set_shader_parameter("temp_upper_c", float(v.get("temp_upper_c", 20.0)))
	# The shader lights tongues by temperature. Hot smoke without fuel or air only glows faintly
	r.set_shader_parameter("rollover_gain", lerpf(0.12, 1.25, _rollover))
	r.set_shader_parameter("flow_phase", _drift)
	r.set_shader_parameter("roll_phase", _roll)
	r.set_shader_parameter("inlet", inlet)
	r.set_shader_parameter("roof_vent", roof)
	_interior.visible = _layer_density > 0.01 and _camera_position().distance_to(_frame.origin) < HIDE_M
	m.set_shader_parameter("layer_interface_y", _interface_y)
	m.set_shader_parameter("layer_density", _layer_density)

	# --- firelight ---
	var flick := 0.80 + 0.12 * sin(_clock * 11.3) + 0.08 * sin(_clock * 17.9 + 1.7)
	var glow := float(v.get("fire_glow_intensity", 0.0)) * flick * (0.6 if _bd == Bd.INRUSH else 1.0)
	var ga := Vector4(fire_center.x, fire_center.y, fire_center.z, glow * 2.4)
	var gb := Vector4.ZERO
	if lead >= 0 and _jets[lead].open >= 0.05:
		var g := _jets[lead].pos
		gb = Vector4(g.x, g.y, g.z, glow * 1.4)
	for mat: ShaderMaterial in [_jet_mat, _room_mat]:
		mat.set_shader_parameter("glow_a", ga)
		mat.set_shader_parameter("glow_b", gb)
	_light_accum += delta
	if _light_accum >= 0.5:
		_light_accum = 0.0
		_update_light_environment()


func _lead_opening() -> int:
	if _bd_slot >= 0:
		return _bd_slot
	var best := -1
	var rank := 0.0
	for s in range(WALL_SLOT, MAX_JETS):
		var j := _jets[s]
		var r := j.half.x * j.half.y * j.open
		if j.kind == Kind.WALL and j.open >= 0.05 and r > rank:
			rank = r
			best = s
	return best


func _update_light_environment() -> void:
	## Same values FirePropagationEngine sends to its own smoke, so both sit in the same light.
	var night := 0.0
	var sun := Vector3(0.9, 0.86, 0.8)
	_ambient = Vector3(0.42, 0.48, 0.56)
	var haze := Vector3(0.62, 0.74, 0.88)
	var haze_d := 0.00004
	if _weather != null and is_instance_valid(_weather):
		night = _num(_weather.get("night_factor"), 0.0)
		var s := _weather.get("sun_light") as Light3D
		if s != null:
			var c := s.light_color.srgb_to_linear()
			sun = Vector3(c.r, c.g, c.b) * s.light_energy * 0.34
		var moon := _weather.get("moon_light") as Light3D
		if moon != null and night > 0.5:
			sun = Vector3(0.28, 0.42, 0.90) * moon.light_energy * 0.10
		var grey := clampf((_num(_weather.get("cloud_cover"), 0.3) - 0.3) / 0.7, 0.0, 1.0)
		_ambient = Vector3(0.42, 0.50, 0.62).lerp(Vector3(0.44, 0.47, 0.50), grey).lerp(Vector3(0.016, 0.022, 0.036), night)
		var env := _weather.get("env") as Environment
		if env != null:
			var f := env.fog_light_color.srgb_to_linear()
			haze = Vector3(f.r, f.g, f.b)
			haze_d = env.fog_density
	_base_energy = lerpf(1.45, 1.05, night)
	_jet_mat.set_shader_parameter("sun_rgb", sun)
	_jet_mat.set_shader_parameter("haze_rgb", haze)
	_jet_mat.set_shader_parameter("haze_density", haze_d)
	_jet_mat.set_shader_parameter("glow_gain", lerpf(0.28, 0.65, night))     # daylight drowns firelight on outside smoke
	for m: ShaderMaterial in [_jet_mat, _room_mat]:
		m.set_shader_parameter("ambient_rgb", _ambient)


static func _num(v: Variant, fallback: float) -> float:
	return float(v) if v is float or v is int else fallback


func _update_flash(delta: float) -> void:
	if _bd == Bd.BLAST and _bd_slot >= 0:
		var j := _jets[_bd_slot]
		_flash.visible = true
		_flash.global_position = j.pos + j.out * maxf(_fireball_m * 0.55, 0.6) + Vector3.UP * 0.6
		_flash.light_energy = 18.0 * pow(1.0 - _bd_progress, 1.5) + 1.5
	elif _flash.visible:
		_flash.light_energy = move_toward(_flash.light_energy, 0.0, delta * 4.0)
		_flash.visible = _flash.light_energy > 0.01


func _camera_position() -> Vector3:
	var cam := get_viewport().get_camera_3d() if is_inside_tree() else null
	return cam.global_position if cam != null else _frame.origin + _frame.basis.z * 30.0


func _write_plume(any: bool) -> void:
	_plume.visible = any
	if not any:
		_plume.multimesh.visible_instance_count = 0
		return
	var night := _num(_weather.get("night_factor"), 0.0) if _weather != null and is_instance_valid(_weather) else 0.0
	var light := lerpf(1.1, 0.10, night)
	var n := 0
	var bounds := _house_box
	for i in range(MAX_JETS):
		var j := _jets[i]
		if not _is_live(j):
			continue
		var attic := j.kind != Kind.WALL
		var vel := _jet_velocity(j)
		var v_world := j.out * vel.z + Vector3.UP * vel.y
		var acc := Vector3.UP * j.buoy + _wind * WIND_RESPONSE * _wind_share(j, i)
		var half := _jet_half(j)
		var along := Vector3.UP.cross(j.out)
		var origin := _jet_origin(j)
		for p in range(PUFFS_PER_JET):
			# flow carries the puffs, so they too run backwards while the building breathes in
			var age01 := fposmod(j.flow * 0.5 + float(p) / PUFFS_PER_JET, 1.0)
			var t := age01 * j.max_age
			if t > j.front:
				continue
			var slot := clampi(int(t / HISTORY_DT + 0.5), 0, HISTORY - 1)
			var c := _history_rgba_attic[slot] if attic else _history_rgba[slot]
			var h := _history_turb_attic[slot] if attic else _history_turb[slot]
			var rgb := Vector3(c.x, c.y, c.z).lerp(Vector3(0.86, 0.89, 0.92), h.x) * light
			rgb = rgb.lerp(Vector3(2.4, 0.9, 0.15), j.flame * (1.0 - age01 * 0.5))
			var spread := (float((p * 5) % PUFFS_PER_JET) + 0.5) / PUFFS_PER_JET * 2.0 - 1.0
			var centre := origin + v_world * t + acc * (0.5 * t * t) + along * spread * half.x
			var size := 2.4 * (j.r0 + half.y * 0.5 + j.spread * (j.u * t + 0.5 * j.buoy * t * t)) * (1.0 + j.bulge * 0.5)
			var b := n * 16
			for e in range(12):
				_plume_buf[b + e] = 0.0
			_plume_buf[b] = size
			_plume_buf[b + 5] = size
			_plume_buf[b + 10] = size
			_plume_buf[b + 3] = centre.x
			_plume_buf[b + 7] = centre.y
			_plume_buf[b + 11] = centre.z
			_plume_buf[b + 12] = rgb.x
			_plume_buf[b + 13] = rgb.y
			_plume_buf[b + 14] = rgb.z
			_plume_buf[b + 15] = j.level * clampf(c.w * 1.6, 0.0, 0.95) * smoothstep(1.0, 0.55, age01) * smoothstep(0.0, 0.06, age01)
			bounds = bounds.merge(AABB(centre - Vector3.ONE * size * 0.5, Vector3.ONE * size))
			n += 1
	_plume.multimesh.visible_instance_count = n
	_plume.multimesh.buffer = _plume_buf
	_plume.custom_aabb = bounds.grow(0.5)


# =============================================================================
# TEARDOWN AND STATS
# =============================================================================

func _exit_tree() -> void:
	## Release every RID this rig owns so the 3D noise texture, meshes and shader materials leave zero leaks at exit.
	for arr: PackedVector4Array in [_u_origin, _u_lo, _u_hi, _u_shape, _u_vel, _u_acc, _u_color,
			_u_phase, _u_pulse, _u_event, _u_intake, _u_mix,
			_history_rgba, _history_turb, _history_rgba_attic, _history_turb_attic]:
		arr.clear()
	_buf.clear()
	_plume_buf.clear()
	_jets.clear()
	_openings.clear()
	_order.clear()
	for mmi: MultiMeshInstance3D in [_mm, _plume]:
		if mmi != null:
			mmi.multimesh = null
			mmi.material_override = null
	if _interior != null:
		_interior.mesh = null
		_interior.material_override = null
	if _jet_mat != null:
		_jet_mat.shader = null
		_jet_mat = null
	if _room_mat != null:
		_room_mat.shader = null
		_room_mat = null
	_mm = null
	_plume = null
	_interior = null
	_flash = null
	if _has_noise_ref:
		_has_noise_ref = false
		_release_noise()


func clear_fire() -> void:
	## Back to an unbound rig. The nodes stay hidden for the next fire, which avoids a pipeline hitch.
	_bound = false
	_active = false
	_openings.clear()
	_last_opened = ""
	_order.clear()
	for i in range(_jets.size()):
		_jets[i] = Jet.new()
	_reset_history()
	_bd = Bd.NONE
	_bd_slot = -1
	_bd_progress = 0.0
	_fireball_m = 0.0
	_surge = 0.0
	_rollover = 0.0
	_lintel_flame = 0.0
	_attic_flame = 0.0
	_pulse_phase = 0.0
	_pulse_rate = 0.0
	_geo_accum = GEOMETRY_DT
	_light_accum = 99.0
	_layer_density = 0.0
	_flame_energy = _base_energy
	_drift = Vector3.ZERO
	_roll = 0.0
	for mmi: MultiMeshInstance3D in [_mm, _plume]:
		if mmi != null:
			mmi.multimesh.visible_instance_count = 0
			mmi.visible = false
	if _interior != null:
		_interior.visible = false
		_room_mat.set_shader_parameter("layer_density", 0.0)
		_jet_mat.set_shader_parameter("layer_density", 0.0)
	if _flash != null:
		_flash.visible = false
		_flash.light_energy = 0.0


## Where every placed jet starts and the roof height over it, for tests and debugging.
func get_jet_origins() -> Array[Dictionary]:
	var out: Array[Dictionary] = []
	for j in _jets:
		if j.kind != Kind.NONE:
			var p := _jet_origin(j)
			out.append({"id": j.id, "kind": Kind.keys()[j.kind], "pos": p, "roof_y": _roof_y(p), "eave_y": _eave_y,
				"open": j.open, "level": j.level, "flame": j.flame})
	return out


func get_rig_stats() -> Dictionary:
	var placed := 0
	var live := 0
	for j in _jets:
		placed += int(j.kind != Kind.NONE)
		live += int(_is_live(j))
	var draws := 0
	for gi: GeometryInstance3D in [_mm, _interior, _plume]:
		draws += int(gi != null and gi.visible)
	var lead := _lead_opening() if not _jets.is_empty() else -1
	if lead < 0:
		for i in range(_jets.size()):
			if _jets[i].level > 0.01:
				lead = i
				break
	var j: Jet = _jets[lead] if lead >= 0 else null
	var vram := 0
	if not _fallback:
		vram = (NOISE_N * NOISE_N * NOISE_N * 4 if _noise_tex != null else 0) + _buf.size() * 4 + (MAX_JETS * 12 + HISTORY * 4) * 16
	else:
		vram = _plume_buf.size() * 4 + 64 * 64 * 4
	return {
		"active": _active,
		"fallback": _fallback,
		"placed_jets": placed,
		"active_jets": live,
		"draw_calls": draws,
		"jet_steps": _step_budget(live),
		"interior_steps": INTERIOR_STEPS,
		"flame_energy": _flame_energy,
		"vram_bytes": vram,
		"noise_bake_ms": _noise_ms,
		"history_slots": HISTORY,
		"history_span_s": float(HISTORY - 2) * HISTORY_DT + _history_lag,
		"history_filled_s": minf(_history_age, float(HISTORY - 1) * HISTORY_DT),
		"flow_phase": fposmod(j.flow, 1.0) if j != null else 0.0,
		"flow_phase_total": j.flow if j != null else 0.0,
		"flow_speed_mps": j.u_now if j != null else 0.0,
		"rollover": _rollover,
		"jet_flame": j.flame if j != null else 0.0,
		"jet_reach_m": minf(j.max_age, j.front) * j.u if j != null else 0.0,
		"backdraft_opening": _jets[_bd_slot].id if _bd_slot >= 0 else "",
		"flash_energy": _flash.light_energy if _flash != null and _flash.visible else 0.0,
	}
