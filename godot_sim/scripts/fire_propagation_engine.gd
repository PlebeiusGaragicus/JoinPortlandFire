class_name FirePropagationEngine
extends Node3D
## V10 STRUCTURE FIRE: cellular spread, concealed attic extension, smoke layering, flashover & hoseline knockdown.
##   - 5 x 4 room cells + 5 x 4 attic cells fitted to the real building footprint, stepped at 10 Hz.
##   - Burning cells heat their 6-connected neighbours; a cell lights at 310 C. Closed drywall slows the climb
##     into the attic and shields attic cells from water until the ceiling below them has been pulled.
##   - All flames are one MultiMesh, the plume / vent smoke / steam one each, the ceiling smoke one ray-marched box.
##     Everything uses render layer value 8: every main camera draws it, Engine 9's mirrors (cull_mask 1 | 2) skip it.
##   - main.gd calls apply_water_stream() every frame the nozzle is open; the stream shuts itself off otherwise.
##   - V12: the stream is a true ballistic arc whose throw follows pump PSI. Where it lands it cools the cell and the
##     charred surface, bursts into steam when that spot is hot, and leaves a wet patch. Wiring in burning rooms arcs.
##   - V15S: FireZoneDynamics owns the gas (heat, oxygen, smoke, pressure, glass, flashover, backdraft) and
##     VolumetricSmokeRig draws it. The cells are the fuel: they feed the zone and burn only as hard as its air allows.
##     Openings are the building's real doors and windows. Nothing opens them but heat, blast, tools and vehicles.
##   - V16: smoke leaves only through openings, at the height of the roof that is drawn (see _drawn_roof()). Cells off-gas
##     and char before they light, and the smoke layer itself burns. People and vehicles take the heat they stand in.
##   - V17: VolumetricSmokePlume draws what a backdraft throws out and the steam tower over a knockdown. To stage one:
##     ignite_structure_at(), preset_reading_smoke_scenario("pre_backdraft"), trigger_showcase_backdraft_vent_open().

signal structure_ignited(address: String, pos: Vector3)
signal attic_extension(pos: Vector3)
signal flashover_started(pos: Vector3)
signal fire_extinguished(address: String)
signal hydrant_supply_lost()
signal thermal_window_failed(pos: Vector3)
signal backdraft_inrush_started(pos: Vector3, duration_s: float)
signal backdraft_detonated(pos: Vector3, peak_pa: float)

# Preloaded by path so the game still parses before Godot has rescanned global class names
const SmokeRig := preload("res://scripts/volumetric_smoke_rig.gd")
const SmokePlume := preload("res://scripts/volumetric_smoke_plume.gd")

const INSTANCES_PATH := "res://data/sim_v4_instances.json"
const FLOORPLANS_PATH := "res://data/interior_floorplans.json"
const SHADER_PATH := "res://shaders/volumetric_fire_smoke.gdshader"

const NX: int = 5
const NZ: int = 4
const ROOM: int = 0
const ATTIC: int = 1
const LAYER_CELLS: int = NX * NZ
const MAX_COMPARTMENT := Vector2(15.0, 11.5)   # a school burns in one compartment, not across 80 m

const AMBIENT_C: float = 22.0
const IGNITION_C: float = 310.0
const PYROLYSIS_C: float = FireZoneDynamics.PYROLYSIS_ONSET_C
const PYROLYSIS_FULL_C: float = FireZoneDynamics.PYROLYSIS_FULL_C
const OFFGAS_TO_LIGHT: float = 0.35             # vapour a surface must have given off before it can carry a flame
const SIM_STEP: float = 0.1
const MAX_STEPS_PER_FRAME: int = 5

const VFX_LAYER: int = 8
const SOLID_MASK: int = 1 | 2 | 4 | 16          # terrain, buildings, vehicles, props; never the player
const ROOM_SMOKE_RANGE: float = 70.0
const FLAME_RANGE: float = 900.0
const FIRE_AUDIO_RANGE: float = 110.0

const TANK_REACH_M: float = 16.0
const HYDRANT_REACH_M: float = 26.0
const TANK_NOZZLE_MPS: float = 19.0
const HYDRANT_NOZZLE_MPS: float = 27.0
const WATER_HOLD_SEC: float = 0.15
const GRAVITY: float = 9.8
const ARC_STEPS: int = 8                        # chords tested against the world per call
const ARC_RECASTS: int = 2                      # extra rays per call for passing through broken windows
const ARC_MARGIN: float = 1.04                  # lets an arc of exactly the rated throw reach the ground
const NOZZLE_HEIGHT_M: float = 1.35             # the throw is rated for this height and elevation
const NOZZLE_RISE: float = 0.14                 # tangent of 8 degrees
const STEAM_MIN_C: float = 180.0

# Coupling between the cells and the gas zone
const CELL_KW: float = 180.0                    # heat release that one fully burning room cell stands for
const ATTIC_CELL_KW: float = 60.0               # thin, fuel-rich flame along the rafters
const SMOULDER: float = 0.08                    # a dry cell starved of air glows on and flares up when air returns
const SOAKED: float = 0.5                       # zone wetness above which starved cells go out instead
const CEILING_TILE_M2: float = 1.44
const ROOF_BURN_SEC: float = 90.0               # well-fed attic fire to take the roof off, in the solver's compressed time
const ROOF_HOLE_AT: float = 0.65                # share of that before the first hole shows
const SOFFIT_SLOT_M: float = 0.019              # net free height of a continuous soffit vent
const OPENING_SIZE: Dictionary = {"door": Vector2(0.91, 2.08), "window": Vector2(1.10, 1.30), "breach": Vector2(1.20, 1.90)}
const OPENING_MATCH_M: Dictionary = {"door": 1.6, "window": 1.2, "breach": 1.2}
const ROOF_CUT_M2: float = 1.5                  # 4 x 4 ft
const BURN_HOLE_M: float = 1.5                  # side of a fully burned-through hole

# The roof as build_v4_pbr_world.py draws it
const EAVE_DROP_M: float = 0.14                 # shingle edge below the recorded eave
const EAVE_OVERHANG_M: float = 0.42
const DECK_RISE_M: float = 0.04                 # flat roof deck above the recorded eave
const BOX_TOP_M: float = 0.60                   # building_obbs store the top of a collider, this far above a flat roof's eave
const SOFFIT_DROP_M: float = 0.25               # middle of the soffit slot below the shingle edge, just under the fascia
const PITCHED_RISE_M: float = 0.6

# Radiant exposure (SFPE: point source for free flames, view factor times emissive power for openings and the hot layer)
const SIGMA_KW: float = 5.67e-11
const RADIANT_SHARE: float = 0.35
const FLAME_KW_M2: float = 75.0                 # emissive power of a sooty flame about 1 m thick
const MAX_FLUX_KW_M2: float = 170.0
const PLAYER_FLUX_MIN: float = 3.5              # kW/m2, pain in about 20 s on bare skin
const VEHICLE_FLUX_MIN: float = 10.0            # paint blisters, plastics start to go
const VEHICLE_RANGE_M: float = 18.0
const PLAYER_RANGE_M: float = 45.0
const ENGINE_HALF := Vector2(1.25, 4.60)
const COOL_RADIUS_M: float = 2.2

# Linear radiance. The shader's black-body ramp runs 1.4 (tongue) .. 2.2 (orange) .. 2.9 - 3.65 (core)
const FLAME_GAIN_DAY: float = 3.5               # cores 10 - 12.8, outer tongues 4.8 - 7.5
const FLAME_GAIN_NIGHT: float = 3.3
const FLAME_GAIN_MAX: float = 4.38              # cores 16 at the peak of a flashover or backdraft
const EMBER_RADIANCE: float = 14.0
const LIGHT_MIN: float = 4.5
const LIGHT_MAX: float = 9.0
const LIGHT_FLASHOVER: float = 14.0
const LIGHT_BACKDRAFT: float = 22.0

const HYDRANT_RANGE_M: float = 4.5
const MAX_LDH_M: float = 180.0                  # 600 ft of 5" in the hose bed
const LDH_RADIUS: float = 0.072
const WALL_SIZE := Vector3(2.42, 0.565, 0.40)   # retaining_wall_stone.glb
const ENGINE_MOVE_LIMIT_M: float = 2.5

const EAVE_CARDS: int = 3
const FLAME_CAP: int = LAYER_CELLS * 3 + LAYER_CELLS * 2 + 16 * 3 + 6 + 8 * EAVE_CARDS
const FLOATING: float = 2.0                     # added to a card's strength: no fuel below it, so fade its base
const COLUMN_SLOTS: int = 92
const COLUMN_LIFE: float = 50.0
const HISTORY: int = 32
const VENT_SLOTS: int = 15
const VENT_SOURCES: int = 10
const STEAM_CAP: int = 96
const PUDDLE_CAP: int = 16
const PUDDLE_LIFE: float = 18.0
const SPARK_CAP: int = 72
const SPARK_TRIGGER_C: float = 320.0
const SPARK_RANGE: float = 70.0
const FIXTURES: int = 6
const OFFGAS_CAP: int = 48
const OFFGAS_RANGE: float = 60.0
const AUDIO_RATE: float = 22050.0
const ROAR_KW: float = 3000.0                   # unburned gas burning outside the openings that counts as a full roar
const BLOWOUT_GAP_S: float = 0.035              # at least this between two panes, to spread the cost of their shards
const ROLL_RATE: float = 8.0                    # puffs of burning smoke per second at a full roar
const STEAM_TOWER_RATE: float = 6.0
const STEAM_FULL_M3S: float = 3.5               # steam made by a good line on a fully involved room
const FLAME_KW_PER_M2: float = 500.0            # heat release per area of burning floor, for the size of the fire's base

var spread_rate: float = 1.0                    # scales heating and growth; flashover also needs an opening that feeds it
var hydrant_connected: bool = false
var cells: Array[Dictionary] = []

var world_data: WorldData
var weather_ctrl: WeatherLightingController
var destructible: Node = null
var zone_dynamics: FireZoneDynamics = null
var smoke_rig: SmokeRig = null
var blast_plume: SmokePlume = null

# Incident state
var _buildings: Array[Dictionary] = []
var _walls: Array = []
var _address: String = ""
var _active: bool = false
var _extinguished: bool = false
var _flashed: bool = false
var _flash_surge: float = 0.0
var _bank_down: float = 0.0                     # smoke depth beyond 1.2 m. Read-out only, like _smoke_fill: the zone sets both
var _attic_reported: bool = false
var _roof_open: float = 0.0
var _roof_char: float = 0.0                     # how far the attic fire has eaten into the sheathing
var _smoke_fill: float = 0.0
var _peak_intensity: float = 0.0
var _sim_accum: float = 0.0
var _heat_accum: float = 0.0
var _ceiling_tick: float = 0.0
var _clock: float = 0.0

# Geometry of the burning compartment (local = building frame, y up, origin at the compartment centre on the floor)
var _frame: Transform3D = Transform3D.IDENTITY
var _half: Vector2 = Vector2.ONE
var _outer: Rect2 = Rect2()                     # facade rectangle in the same frame
var _floor_y: float = 0.0
var _ceiling_y: float = 2.65
var _eave_y: float = 3.0
var _peak_y: float = 5.0
var _roof: Dictionary = {}                      # the drawn roof over the fire, from _drawn_roof()
var _breach: Vector3 = Vector3.ZERO             # where fire breaks through: the highest roof over the compartment
var _column_set: bool = false                   # the tall column stands over the first hole in the roof
var _vents: Array[Dictionary] = []              # {"id", "kind", "pos", "out", "w", "h", "sill", "cell", "open", "frac", "broken"}
var _eaves: Array[Dictionary] = []              # {"id", "kind": "eave" | "gable", "pos", "out", "w", "h", "cell"}
var _roof_cuts: Array[Dictionary] = []          # {"id", "pos", "area"}

# Gas zone link
var _vvdc: Dictionary = {}
var _seat: int = 0                              # room cell where the fire started
var _last_opened: String = ""
var _opened_parts: Dictionary = {}              # instance ids of destructible parts and keys of wall breaches already counted
var _self_blowout: bool = false                 # we are breaking the glass ourselves, so ignore its signal
var _bd_surge: float = 0.0
var _roar: float = 0.0                          # 0..1, unburned gas burning outside the openings
var _flick: float = 0.78                        # 0.46 - 1.10, brightness of the fire as its flames shed their puffs
var _flick_phase: float = 0.0
var _draught_phase: float = 0.0                 # carries tongues of flame along at the speed of the gas
var _blowouts: Array[Dictionary] = []           # windows the blast has reached but whose glass has yet to fly
var _blowout_wait: float = 0.0
var _roll_debt: float = 0.0
var _tower_debt: float = 0.0
var _puff_vent: int = 0
var _embers_outside: bool = false               # embers come from an opening instead of the hole in the roof
var _burn_through_sent: float = 0.0
var _stream_inside: bool = false
var _sun_dir: Vector3 = Vector3(0.35, 0.8, 0.45)
var _legacy_vents: bool = false                 # billboard vent smoke, gl_compatibility only
var _legacy_room: bool = false                  # old room volume, wherever the rig cannot ray-march
var _plume_rgba: PackedVector4Array = PackedVector4Array()
var _plume_params: PackedVector4Array = PackedVector4Array()

# Rendering
var _shader: Shader
var _noise: ImageTexture3D
var _flame_mat: ShaderMaterial
var _column_mat: ShaderMaterial
var _vent_mat: ShaderMaterial
var _room_mat: ShaderMaterial
var _steam_mat: ShaderMaterial
var _flames: MultiMeshInstance3D
var _column: MultiMeshInstance3D
var _vent_smoke: MultiMeshInstance3D
var _room_smoke: MeshInstance3D
var _steam: MultiMeshInstance3D
var _embers: GPUParticles3D
var _lights: Array[OmniLight3D] = []
var _flame_buf: PackedFloat32Array = PackedFloat32Array()
var _steam_buf: PackedFloat32Array = PackedFloat32Array()
var _history: PackedFloat32Array = PackedFloat32Array()
var _history_accum: float = 0.0
var _visual_tick: float = 0.0
var _env_tick: float = 1.0
var _wind: Vector3 = Vector3.ZERO
var _night: float = 0.0
var _steam_puffs: Array[Dictionary] = []
var _steam_next: int = 0

# Water
var _water_hold: float = 0.0
var _water_mat: ShaderMaterial
var _water_mesh: MeshInstance3D
var _splash: GPUParticles3D
var _splash_pm: ParticleProcessMaterial
var _impact: Vector3 = Vector3.ZERO
var _steam_rate: float = 0.0
var _mist_debt: float = 0.0
var _steam_debt: float = 0.0
var _last_nozzle_psi: float = 0.0
var _last_stream_reach: float = TANK_REACH_M
var _hose_pitch: float = 1.0
var _burst_debt: float = 0.0
var _cool_dose: float = 0.0
var _surface_hot: float = 0.0                   # ember level of the struck surface at the last report
var _puddles: Array[Dictionary] = []
var _puddle_next: int = 0
var _puddle_mesh: MultiMeshInstance3D
var _puddle_mat: ShaderMaterial
var _puddle_buf: PackedFloat32Array = PackedFloat32Array()

# Arcing wiring
var _fixtures: Array[Dictionary] = []           # {"pos", "out", "cell", "left", "wait"}
var _sparks: Array[Dictionary] = []
var _spark_next: int = 0
var _spark_mesh: MultiMeshInstance3D
var _spark_buf: PackedFloat32Array = PackedFloat32Array()
var _arc_flash: float = 0.0

# Pyrolyzate wisps over surfaces that have not caught fire yet
var _offgas_mesh: MultiMeshInstance3D
var _offgas_mat: ShaderMaterial
var _offgas_buf: PackedFloat32Array = PackedFloat32Array()
var _offgas_puffs: Array[Dictionary] = []
var _offgas_next: int = 0
var _offgas_debt: float = 0.0

# Filled once and kept, so the frame loop allocates no lists of its own
var _clocked: Array[ShaderMaterial] = []
var _glowing: Array[ShaderMaterial] = []
var _outdoor: Array[ShaderMaterial] = []
var _layered: Array[ShaderMaterial] = []
var _gain: PackedFloat32Array = PackedFloat32Array()

# Heat on people and vehicles
var thermal_driver: Node = null                 # RadiantHeatExposureEngine, which also knows every other fire. Alone, we deliver
var _targets: Dictionary = {}                   # "player", "engine9", "crash" -> Node
var _target_wait: float = 0.0
var _streamer: Node = null
var _thermal: Dictionary = {}

# Supply hose
var _ldh: Node3D = null
var _engine_node: Node3D = null
var _engine_anchor: Vector3 = Vector3.ZERO

# Audio
var _hose_player: AudioStreamPlayer3D
var _fire_player: AudioStreamPlayer3D
var _hose_gain: float = 0.0
var _hiss_gain: float = 0.0
var _roar_gain: float = 0.0
var _lp_a: float = 0.0
var _lp_b: float = 0.0
var _lp_c: float = 0.0
var _hp_prev: float = 0.0
var _crackle: float = 0.0
var _audio_t: float = 0.0
var _rng := RandomNumberGenerator.new()


# =============================================================================
# SETUP
# =============================================================================

func setup(wd: WorldData, wx: WeatherLightingController, destructible_ref: Node = null, instances: Dictionary = {}) -> void:
	## Pass main.gd's already parsed v5_inst as `instances` to skip re-reading the 2.9 MB world file.
	name = "FirePropagationEngine"
	world_data = wd
	weather_ctrl = wx
	destructible = destructible_ref
	_rng.seed = 9009
	_index_buildings(instances if not instances.is_empty() else _load_json(INSTANCES_PATH))
	_build_materials()
	_build_visuals()
	_build_zone()
	_build_audio()
	_update_environment()
	print("  FirePropagationEngine: %d structures indexed, %d flame cards, %d plume puffs" % [
		_buildings.size(), FLAME_CAP, COLUMN_SLOTS + VENT_SLOTS * VENT_SOURCES])


func _build_zone() -> void:
	if zone_dynamics == null:
		zone_dynamics = FireZoneDynamics.new()
	if smoke_rig == null:
		smoke_rig = SmokeRig.new()
		smoke_rig.name = "VolumetricSmokeRig"
		add_child(smoke_rig)
	smoke_rig.setup(weather_ctrl)
	if blast_plume == null:
		blast_plume = SmokePlume.new()
		blast_plume.name = "VolumetricSmokePlume"
		add_child(blast_plume)
		blast_plume.setup(_noise)
		_clocked.append(_water_mat)
		_clocked.append(blast_plume.puff_mat)
	var method := RenderingServer.get_current_rendering_method()
	_legacy_vents = method == "gl_compatibility"
	_legacy_room = _legacy_vents or method == "mobile"
	smoke_rig.visible = not _legacy_vents                     # one or the other, or the smoke would draw twice
	if destructible == null:
		return
	for link: Array in [["door_forced", _on_door_forced], ["window_shattered", _on_window_shattered],
			["wall_breached", _on_wall_breached], ["ceiling_pulled", _on_ceiling_pulled]]:
		if destructible.has_signal(link[0]) and not destructible.is_connected(link[0], link[1]):
			destructible.connect(link[0], link[1])


func _load_json(path: String) -> Dictionary:
	if not FileAccess.file_exists(path):
		push_warning("FirePropagationEngine: missing " + path)
		return {}
	var parsed: Variant = JSON.parse_string(FileAccess.get_file_as_string(path))
	return parsed if typeof(parsed) == TYPE_DICTIONARY else {}


func _index_buildings(data: Dictionary) -> void:
	var plans := _load_json(FLOORPLANS_PATH)
	var plan_hash: Dictionary = {}
	for r in plans.get("buildings", []):
		plan_hash[Vector2i(roundi(float(r["gx"])), roundi(float(r["gz"])))] = r
	for w in data.get("walkin_colliders", []):
		var rec: Dictionary = plan_hash.get(Vector2i(roundi(float(w[0])), roundi(float(w[1]))), {})
		var floors: Array = rec.get("floor_y", [])
		var b := _building(w, float(w[7]), true)
		b["address"] = str(rec.get("address", ""))
		if not floors.is_empty():
			b["floor_y"] = float(floors[0])
		b["room_top"] = float(floors[1]) - 0.15 if floors.size() > 1 else float(w[6]) - 0.12
		b["doors"] = rec.get("doors", [])
		var wr: Array = rec.get("walk_rect", [])
		if wr.size() == 4:
			b["rect"] = Rect2(float(wr[0]), float(wr[1]), float(wr[2]) - float(wr[0]), float(wr[3]) - float(wr[1]))
		_buildings.append(b)
	for s in plans.get("shells", []):
		var fy := float((s["floor_y"] as Array)[0])
		var top := float(s.get("ceiling_y", fy + 2.8))
		var eave := top + maxf(float(s.get("stories", 1)) - 1.0, 0.0) * 3.0 + 0.3
		var b := _building([s["gx"], s["gz"], s["lu"], s["lv"], s["yaw"], fy - 0.08, eave], eave + 1.6, true)
		b["estimated"] = true
		b["address"] = str(s.get("address", ""))
		b["doors"] = s.get("doors", [])
		b["room_top"] = top
		_buildings.append(b)
	_walls = data.get("retaining_walls", [])
	for o in data.get("building_obbs", []):
		_buildings.append(_building(o, float(o[6]), false))


func _building(a: Array, peak: float, walkin: bool) -> Dictionary:
	var lu := float(a[2])
	var lv := float(a[3])
	return {
		"x": float(a[0]), "z": float(a[1]), "lu": lu, "lv": lv, "yaw": float(a[4]),
		"floor_y": float(a[5]) + 0.08, "room_top": float(a[5]) + 2.73, "eave": float(a[6]), "peak": peak,
		"rect": Rect2(-lu * 0.5, -lv * 0.5, lu, lv), "address": "", "walkin": walkin, "doors": [],
		"estimated": false,                                   # true: eave and peak are guesses, not survey data
	}


func _box_distance(b: Dictionary, p: Vector3) -> float:
	var dx := p.x - float(b["x"])
	var dz := p.z - float(b["z"])
	var reach := (float(b["lu"]) + float(b["lv"])) * 0.5
	if absf(dx) > reach + 130.0 or absf(dz) > reach + 130.0:
		return 1e9
	var c := cos(float(b["yaw"]))
	var s := sin(float(b["yaw"]))
	var u := absf(dx * c - dz * s) - float(b["lu"]) * 0.5
	var v := absf(dx * s + dz * c) - float(b["lv"]) * 0.5
	return Vector2(maxf(u, 0.0), maxf(v, 0.0)).length() + minf(maxf(u, v), 0.0)


func _find_building(p: Vector3) -> Dictionary:
	## Nearest footprint. Sheds only win when nothing house-sized is about as close.
	var best: Dictionary = {}
	var best_d := 1e9
	for b in _buildings:
		var d := _box_distance(b, p)
		if d >= best_d:
			continue
		if float(b["lu"]) * float(b["lv"]) < 34.0:
			d += 7.0
		if d < best_d:
			best_d = d
			best = b
	return best


# =============================================================================
# THE ROOF THAT IS DRAWN
# =============================================================================

func _collision_streamer() -> Node:
	if _streamer != null and is_instance_valid(_streamer):
		return _streamer
	_streamer = null
	if destructible != null and is_instance_valid(destructible) and "streamer" in destructible:
		_streamer = destructible.get("streamer") as Node
	if _streamer == null and get_parent() != null:
		for c in get_parent().get_children():
			if c.has_method("find_roof"):
				_streamer = c
				break
	return _streamer


func _drawn_roof(b: Dictionary) -> Dictionary:
	## {eave, peak, pitched, gabled, overhang, xf, hx, hz, ridge, tris} of the roof over a building. hx and ridge run along xf.x.
	## The records alone cannot say: walkin_colliders hold the real eave and ridge, but building_obbs hold the top of a
	## collision box 0.6 - 1.6 m above the eave, and neither tells a hip from a gable. So measure the roof mesh itself.
	var streamer := _collision_streamer()
	var mesh: Dictionary = {}
	if streamer != null and streamer.has_method("find_roof"):
		mesh = streamer.call("find_roof", float(b["x"]), float(b["z"]))
		if mesh.is_empty() and bool(b["estimated"]):
			for o in _buildings:                                  # the same house under its surveyed record
				if not bool(o["estimated"]) and absf(float(o["x"]) - float(b["x"])) + absf(float(o["z"]) - float(b["z"])) < 3.0:
					b = o
					mesh = streamer.call("find_roof", float(o["x"]), float(o["z"]))
					break
	if not mesh.is_empty():
		var m: Dictionary = mesh["meta"]
		var fan := m.has("fan")
		return {"eave": float(mesh["eave_y"]), "peak": float(mesh["peak_y"]), "pitched": true, "xf": mesh["xf"], "tris": mesh["tris"],
			"hx": float(m.get("hx", 0.0)), "hz": float(m.get("hz", 0.0)), "ridge": float(m.get("ridge", 0.0)),
			"gabled": not fan and float(m["hx"]) - float(m["ridge"]) < 0.6, "overhang": EAVE_OVERHANG_M}
	var eave := float(b["eave"])
	var rise := float(b["peak"]) - eave
	var half := Vector2(float(b["lu"]), float(b["lv"])) * 0.5
	var turn := 0.0 if half.x >= half.y else PI * 0.5
	var xf := Transform3D(Basis(Vector3.UP, float(b["yaw"]) + turn), Vector3(float(b["x"]), 0.0, float(b["z"])))
	if bool(b["walkin"]) and rise > PITCHED_RISE_M:
		# No mesh to measure: assume the hip, the lower of the two shapes
		var h := Vector2(maxf(half.x, half.y), minf(half.x, half.y)) + Vector2.ONE * EAVE_OVERHANG_M
		return {"eave": eave - EAVE_DROP_M, "peak": eave + rise, "pitched": true, "gabled": false, "overhang": EAVE_OVERHANG_M, "xf": xf,
			"hx": h.x, "hz": h.y, "ridge": maxf(0.25, h.x - minf(h.x * 0.45, h.y * 0.72)), "tris": PackedVector3Array()}
	var deck := eave - (0.0 if bool(b["walkin"]) else BOX_TOP_M) + DECK_RISE_M
	return {"eave": deck, "peak": deck, "pitched": false, "gabled": false, "overhang": 0.0, "xf": xf,
		"hx": maxf(half.x, half.y), "hz": minf(half.x, half.y), "ridge": 0.0, "tris": PackedVector3Array()}


func _roof_y_at(p: Vector3) -> float:
	## Height of the drawn roof over a spot, or of its edge for a spot beside it.
	if _roof.is_empty():
		return _eave_y
	var eave := float(_roof["eave"])
	if not bool(_roof["pitched"]):
		return eave
	var l := (_roof["xf"] as Transform3D).affine_inverse() * p
	var tris: PackedVector3Array = _roof["tris"]
	if tris.is_empty():
		var hx := float(_roof["hx"])
		var ridge := float(_roof["ridge"])
		var t := maxf(absf(l.z) / maxf(float(_roof["hz"]), 0.1), (absf(l.x) - ridge) / maxf(hx - ridge, 0.05))
		return lerpf(float(_roof["peak"]), eave, clampf(t, 0.0, 1.0))
	var base := (_roof["xf"] as Transform3D).origin.y
	var y := eave
	for i in range(0, tris.size() - 2, 3):
		var a := tris[i]
		var b := tris[i + 1]
		var c := tris[i + 2]
		var det := (b.z - c.z) * (a.x - c.x) + (c.x - b.x) * (a.z - c.z)
		if absf(det) < 1e-5:
			continue
		var u := ((b.z - c.z) * (l.x - c.x) + (c.x - b.x) * (l.z - c.z)) / det
		var v := ((c.z - a.z) * (l.x - c.x) + (a.x - c.x) * (l.z - c.z)) / det
		if u >= -0.001 and v >= -0.001 and u + v <= 1.001:
			y = maxf(y, base + u * a.y + v * b.y + (1.0 - u - v) * c.y)
	return y


func _find_breach() -> Vector3:
	## Heat collects at the highest point of the attic over the room, so that is where the roof goes. Nearest the middle on ties.
	var best := _frame.origin
	var top := -INF
	for iz in range(-4, 5):
		for ix in range(-4, 5):
			var q := Vector2(float(ix), float(iz)) * 0.2
			var p := _frame * Vector3(q.x * _half.x, 0.0, q.y * _half.y)
			var y := _roof_y_at(p)
			if y - q.length() * 0.05 > top:
				top = y - q.length() * 0.05
				best = Vector3(p.x, y, p.z)
	return best


func _roof_hole_m2() -> float:
	var area := BURN_HOLE_M * BURN_HOLE_M * _roof_open
	for c in _roof_cuts:
		area += float(c["area"])
	return area


## Eave height of the roof that is drawn over the building recorded at (gx, gz), or `fallback` when it has no pitched roof.
func get_drawn_eave_y(gx: float, gz: float, fallback: float) -> float:
	var streamer := _collision_streamer()
	var roof: Dictionary = streamer.call("find_roof", gx, gz) if streamer != null and streamer.has_method("find_roof") else {}
	return float(roof.get("eave_y", fallback))


# =============================================================================
# IGNITION & GRID
# =============================================================================

func ignite_structure_at(world_pos: Vector3, label: String = "", seed_attic: bool = true) -> void:
	if world_data == null:
		push_warning("FirePropagationEngine: call setup() before ignite_structure_at()")
		return
	reset_fire()
	var b := _find_building(world_pos)
	if b.is_empty():
		var gy := world_data.sample_height(world_pos.x, world_pos.z)
		b = _building([world_pos.x, world_pos.z, 11.0, 8.5, 0.0, gy, gy + 3.6], gy + 5.8, true)
		b["estimated"] = true
	b = _adopt_destructible_bounds(b, world_pos, label)

	_address = label
	if _address.is_empty():
		_address = str(b["address"])
	if _address.is_empty():
		_address = world_data.find_nearest_street(float(b["x"]), float(b["z"]))

	var exterior := _fit_compartment(b, world_pos)
	_build_cells()
	_build_vents(exterior, b)
	_build_fixtures()
	_refresh_ceiling()

	var local := _frame.affine_inverse() * world_pos
	var ix := clampi(int((local.x + _half.x) / (_half.x * 2.0) * NX), 0, NX - 1)
	var iz := clampi(int((local.z + _half.y) / (_half.y * 2.0) * NZ), 0, NZ - 1)
	_seat = _index(ix, ROOM, iz)
	_light_cell(_seat, 0.34)
	if seed_attic:
		_light_cell(_index(ix, ATTIC, iz), 0.20)
	_active = true
	_place_room_volume()
	_update_environment()
	_start_zone(seed_attic)
	var door := _showcase_vent("")
	var near: Vector3 = door["pos"] if not door.is_empty() else get_fire_center()
	blast_plume.bind(near, _ground(near.x, near.z))
	structure_ignited.emit(_address, _frame.origin)


func reset_fire() -> void:
	## Clears the incident but leaves the hydrant supply connected.
	_active = false
	_extinguished = false
	_flashed = false
	_flash_surge = 0.0
	_bank_down = 0.0
	_bd_surge = 0.0
	_calm_blast()
	_attic_reported = false
	_roof_open = 0.0
	_roof_char = 0.0
	_smoke_fill = 0.0
	_peak_intensity = 0.0
	_sim_accum = 0.0
	_heat_accum = 0.0
	_address = ""
	cells.clear()
	_vents.clear()
	_eaves.clear()
	_roof_cuts.clear()
	_column_set = false
	_thermal = {}
	_opened_parts.clear()
	_last_opened = ""
	_burn_through_sent = 0.0
	_vvdc = {}
	_stream_inside = false
	_history_accum = 0.0
	_history.fill(0.0)
	_plume_rgba.fill(Vector4.ZERO)
	_plume_params.fill(Vector4.ZERO)
	if zone_dynamics != null:
		_clear_zone(30.0, 2.65, 1.5)
	if smoke_rig != null:
		smoke_rig.clear_fire()
	for p in _steam_puffs:
		p["life"] = 0.0
	_fixtures.clear()
	for p in _sparks:
		p["life"] = 0.0
	_arc_flash = 0.0
	_offgas_debt = 0.0
	for p in _offgas_puffs:
		p["life"] = 0.0
	_steam_rate = 0.0
	if _flames != null:
		_update_fire_visuals()
		_update_lights()
		for gi: GeometryInstance3D in [_steam, _spark_mesh, _offgas_mesh]:
			gi.visible = false


func _calm_blast() -> void:
	_roar = 0.0
	_blowouts.clear()
	_blowout_wait = 0.0
	_roll_debt = 0.0
	_tower_debt = 0.0
	if blast_plume != null:
		blast_plume.clear()


func _clear_zone(area: float, room_h: float, attic_h: float) -> void:
	zone_dynamics.clear_vents()
	zone_dynamics.roof_vent_area_m2 = 0.0
	zone_dynamics.ceiling_open_m2 = 0.0
	zone_dynamics.set_ppv_airflow(0.0)
	zone_dynamics.set_grid_coupling(-1.0)
	zone_dynamics.setup(area, room_h, attic_h)


func _adopt_destructible_bounds(b: Dictionary, world_pos: Vector3, label: String) -> Dictionary:
	## Burn exactly the building whose ceiling can be pulled, at that ceiling's height.
	if not _has_destructible("get_active_building_bounds"):
		return b
	var bounds: Dictionary = destructible.call("get_active_building_bounds")
	if not _bounds_match(bounds, b) and destructible.has_method("activate_building_near"):
		destructible.call("activate_building_near", world_pos, label)
		bounds = destructible.call("get_active_building_bounds")
	if not bool(bounds.get("active", false)):
		return b
	var c: Vector3 = bounds.get("center", Vector3.ZERO)
	var out := b
	if not _bounds_match(bounds, b):
		if Vector2(c.x - world_pos.x, c.z - world_pos.z).length() > 45.0:
			return b
		# It chose a neighbouring footprint: use our own record of that building when there is one
		out = {}
		for other in _buildings:
			if absf(float(other["x"]) - c.x) + absf(float(other["z"]) - c.z) < 2.0:
				out = other
				break
		if out.is_empty():
			var e: Vector3 = bounds.get("extents", Vector3(5.5, 2.0, 4.2))
			out = _building([c.x, c.z, e.x * 2.0, e.z * 2.0, float(bounds.get("yaw", 0.0)), c.y - 1.5, c.y + 2.5], c.y + 4.5, true)
			out["estimated"] = true
	out = out.duplicate()
	var ext: Vector3 = bounds.get("extents", Vector3.ZERO)
	if ext.x > 1.5 and ext.z > 1.5:
		# Cells fill the pullable room; vents still go on our facade
		var inv := Transform3D(Basis(Vector3.UP, float(out["yaw"])), Vector3(float(out["x"]), 0.0, float(out["z"]))).affine_inverse()
		var mid := inv * Vector3(c.x, 0.0, c.z)
		var turned := absf(sin(float(bounds.get("yaw", out["yaw"])) - float(out["yaw"]))) > 0.7
		var e2 := Vector2(ext.z, ext.x) if turned else Vector2(ext.x, ext.z)
		# Its box can include an open porch, so stay inside the enclosed walls
		var room := Rect2(Vector2(mid.x, mid.z) - e2, e2 * 2.0).intersection(out["rect"])
		if room.size.x > 3.0 and room.size.y > 3.0:
			out["outer"] = out["rect"]
			out["rect"] = room
	out["floor_y"] = float(bounds.get("floor_y", out["floor_y"]))
	var top := float(bounds.get("ceiling_y", out["room_top"]))
	if top > float(out["floor_y"]) + 1.8:
		out["room_top"] = top
	return out


func _bounds_match(bounds: Dictionary, b: Dictionary) -> bool:
	if not bool(bounds.get("active", false)):
		return false
	var c: Vector3 = bounds.get("center", Vector3.ZERO)
	return absf(c.x - float(b["x"])) + absf(c.z - float(b["z"])) < 4.0


func _fit_compartment(b: Dictionary, world_pos: Vector3) -> Array[bool]:
	## Returns which compartment sides (-u, +u, -v, +v) are real outside walls.
	var rect: Rect2 = b["rect"]
	var full := Transform3D(Basis(Vector3.UP, float(b["yaw"])), Vector3(float(b["x"]), 0.0, float(b["z"])))
	var size := rect.size.min(MAX_COMPARTMENT)
	var p := full.affine_inverse() * Vector3(world_pos.x, 0.0, world_pos.z)
	var lo := rect.position
	var hi := rect.end - size
	var corner := Vector2(clampf(p.x - size.x * 0.5, lo.x, hi.x), clampf(p.z - size.y * 0.5, lo.y, hi.y))
	# In a big building slide the compartment to the nearest facade so that it can vent outdoors
	if rect.size.y > size.y:
		corner.y = lo.y if corner.y - lo.y < hi.y - corner.y else hi.y
	elif rect.size.x > size.x:
		corner.x = lo.x if corner.x - lo.x < hi.x - corner.x else hi.x
	var centre := corner + size * 0.5
	_half = size * 0.5
	var outer: Rect2 = b.get("outer", rect)
	_outer = Rect2(outer.position - centre, outer.size)
	_floor_y = float(b["floor_y"])
	_ceiling_y = clampf(float(b["room_top"]), _floor_y + 2.2, _floor_y + 4.6)
	_frame = Transform3D(full.basis, full * Vector3(centre.x, _floor_y, centre.y))
	_roof = _drawn_roof(b)
	_eave_y = float(_roof["eave"])
	_peak_y = maxf(float(_roof["peak"]), _eave_y)
	_breach = _find_breach()
	return [corner.x - lo.x < 0.2, hi.x - corner.x < 0.2, corner.y - lo.y < 0.2, hi.y - corner.y < 0.2]


func _index(ix: int, layer: int, iz: int) -> int:
	return layer * LAYER_CELLS + iz * NX + ix


func _cell_local(ix: int, iz: int) -> Vector3:
	return Vector3((float(ix) + 0.5) / NX * 2.0 - 1.0, 0.0, (float(iz) + 0.5) / NZ * 2.0 - 1.0) * Vector3(_half.x, 1.0, _half.y)


func _build_cells() -> void:
	cells.clear()
	for layer in [ROOM, ATTIC]:
		for iz in range(NZ):
			for ix in range(NX):
				var pos := _frame * _cell_local(ix, iz)
				pos.y = _floor_y + 0.9 if layer == ROOM else _ceiling_y + 0.45
				cells.append({
					"pos": pos, "layer": layer, "fuel": 1.0, "temp_c": AMBIENT_C, "intensity": 0.0,
					"wetness": 0.0, "burning": false, "open": false,
					# The exposed face runs ahead of the bulk. From 280 C it off-gasses and chars; only then can it light
					"surface_temp_c": AMBIENT_C, "pyrolysis": 0.0, "offgas": 0.0, "char": 0.0,
					# How readily this spot lights: a sofa against a bare hallway
					"ease": _rng.randf_range(0.68, 1.30),
				})


func _build_vents(exterior: Array[bool], b: Dictionary) -> void:
	_vents_from_building(b)
	var kinds := _vents.map(func(v: Dictionary) -> String: return v["kind"])
	# Side: outward, along
	var sides: Array = []
	for s: Array in [[3, Vector3(0, 0, 1)], [2, Vector3(0, 0, -1)], [1, Vector3(1, 0, 0)], [0, Vector3(-1, 0, 0)]]:
		if exterior[s[0]]:
			sides.append(s[1])
	if not "door" in kinds:
		# A building nobody has opened up yet: the plan's doors, or else one in the first outside wall
		var full := Transform3D(Basis(Vector3.UP, float(b["yaw"])), Vector3(float(b["x"]), _floor_y, float(b["z"])))
		for d: Array in b.get("doors", []):
			var at := full * Vector3(float(d[0]), 1.04, float(d[1]))
			if _beside_room(at):
				_append_vent("door", at, _wall_normal(at), OPENING_SIZE["door"], 0.0)
				kinds.append("door")
	if not "door" in kinds and not sides.is_empty():
		_append_vent("door", _on_facade(sides[0], 0.0, 1.04), _frame.basis * (sides[0] as Vector3), OPENING_SIZE["door"], 0.0)
	if not "window" in kinds:
		# Long walls get two windows each, short walls one
		for out_l: Vector3 in sides:
			for along: float in ([-0.55, 0.55] if out_l.z != 0.0 else [0.25 * out_l.x]):
				_append_vent("window", _on_facade(out_l, along, 1.6), _frame.basis * out_l, OPENING_SIZE["window"], 0.0)
	_build_attic_vents()


func _vents_from_building(_b: Dictionary) -> void:
	## The doors, windows and wall holes the destructible building really has along this room.
	var asm := _assembly()
	if asm == null:
		return
	for list: Array in [["doors", "door"], ["windows", "window"]]:
		for p: Object in asm.get(list[0]):
			var at: Vector3 = p.call("world_pos")
			var size: Vector3 = p.get("size")
			if not _beside_room(at):
				continue
			var is_open := bool(p.get("opened"))
			if is_open:
				_opened_parts[p.get_instance_id()] = true
			_append_vent(list[1], at, p.call("world_normal"), Vector2(size.x, size.y), 1.0 if is_open else 0.0)
	for h: Dictionary in _wall_holes(asm):
		_opened_parts[h["key"]] = true
		_append_vent("breach", h["pos"], h["out"], h["size"], 1.0)


func _assembly() -> Node3D:
	## The destructible building around the fire, if one is active.
	if destructible == null or not is_instance_valid(destructible) or not "assemblies" in destructible:
		return null
	for a: Node3D in destructible.get("assemblies"):
		var l := a.global_transform.affine_inverse() * _frame.origin
		var half: Vector2 = a.get("half")
		if absf(l.x) <= half.x + 1.0 and absf(l.z) <= half.y + 1.0:
			return a
	return null


func _wall_holes(asm: Node3D) -> Array[Dictionary]:
	## Ways through the outside walls. Opened drywall alone lets no air in.
	var out: Array[Dictionary] = []
	for h: Dictionary in asm.get("breaches"):
		var xf := asm.global_transform * (h["frame"] as Transform3D)
		var size := Vector2(float(h["w"]), float(h["y1"]) - float(h["y0"]))
		var at := xf * Vector3(0.0, size.y * 0.5, 0.0)
		if _beside_room(at):
			out.append({"key": "%d_%.1f" % [int(h["edge"]), float(h["s"])], "pos": at, "out": _wall_normal(at), "size": size})
	return out


func _beside_room(p: Vector3) -> bool:
	## On this storey and at an outside wall of the burning room.
	if p.y < _floor_y - 0.4 or p.y > _ceiling_y + 0.4:
		return false
	var l := _frame.affine_inverse() * p
	var d := Vector2(absf(l.x) - _half.x, absf(l.z) - _half.y)
	return maxf(d.x, d.y) < 1.6 and maxf(d.x, d.y) > -1.2


func _wall_normal(p: Vector3) -> Vector3:
	var l := _frame.affine_inverse() * p
	if absf(l.x) - _half.x > absf(l.z) - _half.y:
		return _frame.basis.x * (1.0 if l.x >= 0.0 else -1.0)
	return _frame.basis.z * (1.0 if l.z >= 0.0 else -1.0)


func _on_facade(out_l: Vector3, along: float, height: float) -> Vector3:
	if out_l.x != 0.0:
		return _frame * Vector3(_outer.end.x if out_l.x > 0.0 else _outer.position.x, height, along * _half.y)
	return _frame * Vector3(along * _half.x, height, _outer.end.y if out_l.z > 0.0 else _outer.position.y)


func _append_vent(kind: String, pos: Vector3, out: Vector3, size: Vector2, frac: float) -> Dictionary:
	var l := _frame.affine_inverse() * pos
	var v := {
		"id": "%s_%d" % [kind, _vents.size()], "kind": kind, "pos": pos, "out": out, "w": size.x, "h": size.y,
		"sill": maxf(pos.y - size.y * 0.5 - _floor_y, 0.0), "open": frac >= 0.3, "frac": frac, "broken": frac > 0.0 and kind != "door",
		"cell": _index(clampi(int((l.x / _half.x + 1.0) * 0.5 * NX), 0, NX - 1), ROOM, clampi(int((l.z / _half.y + 1.0) * 0.5 * NZ), 0, NZ - 1)),
	}
	_vents.append(v)
	return v


func _build_attic_vents() -> void:
	## Attic smoke finds the soffits long before the roof opens. Gabled roofs: soffits under the long sides, louvres in the
	## gable walls. A hip roof slopes down to soffits on all four sides and has no gable to put a louvre in.
	var pitched := bool(_roof["pitched"])
	var gabled := bool(_roof["gabled"])
	var roof_xf: Transform3D = _roof["xf"]
	var rise := float(_roof["peak"]) - float(_roof["eave"])
	var nearest := INF
	var spots: Array = []                                    # outward, gap to the room, is a gable
	for out_l: Vector3 in [Vector3(0, 0, 1), Vector3(0, 0, -1), Vector3(1, 0, 0), Vector3(-1, 0, 0)]:
		var edge := (_outer.end.x if out_l.x > 0.0 else -_outer.position.x) if out_l.x != 0.0 else (_outer.end.y if out_l.z > 0.0 else -_outer.position.y)
		var gap := edge - (_half.x if out_l.x != 0.0 else _half.y)
		nearest = minf(nearest, gap)
		spots.append([out_l, gap, gabled and absf((_frame.basis * out_l).dot(roof_xf.basis.x)) > 0.9])
	for s: Array in spots:
		var out_l: Vector3 = s[0]
		# In a long building the far side belongs to other rooms
		if float(s[1]) > maxf(2.6, nearest + 0.1):
			continue
		var out := _frame.basis * out_l
		var wall := _half.y * 2.0 if out_l.x != 0.0 else _half.x * 2.0
		if bool(s[2]):
			# On the sloping face of the gable itself, halfway up
			var hx := float(_roof["hx"])
			var side := signf(out.dot(roof_xf.basis.x))
			var g := roof_xf * Vector3(side * lerpf(hx, float(_roof["ridge"]), 0.5), 0.0, 0.0)
			g.y = float(_roof["eave"]) + rise * 0.5
			_eaves.append({"kind": "gable", "pos": g, "out": out, "w": minf(0.7, float(_roof["hz"]) * 0.5), "h": minf(0.5, rise * 0.3)})
			continue
		for along: float in ([-0.5, 0.5] if gabled else [0.0]):
			var p := _on_facade(out_l, along, 0.0)
			# The slot runs along the outer edge of the soffit, so rising smoke clears the overhang instead of soaking through it
			p += out * maxf(_overhang_at(p, out) - 0.06, 0.0)
			p.y = minf(_eave_y, _roof_y_at(p)) - SOFFIT_DROP_M
			_eaves.append({"kind": "eave", "pos": p, "out": out, "w": wall * (0.45 if gabled else 0.8), "h": 0.14})
	for i in range(_eaves.size()):
		var e := _eaves[i]
		var l := _frame.affine_inverse() * (e["pos"] as Vector3)
		e["id"] = "%s_%d" % [e["kind"], i]
		e["cell"] = _index(clampi(int((l.x / _half.x + 1.0) * 0.5 * NX), 0, NX - 1), ATTIC, clampi(int((l.z / _half.y + 1.0) * 0.5 * NZ), 0, NZ - 1))


func _overhang_at(p: Vector3, out: Vector3) -> float:
	## How far the roof reaches past a facade.
	if not bool(_roof["pitched"]):
		return 0.0
	if float(_roof["hx"]) <= 0.0:
		return float(_roof["overhang"]) * 0.5                  # irregular outline: the builder adds about 4 % all round
	var xf: Transform3D = _roof["xf"]
	var l := xf.affine_inverse() * p
	var along_x := absf(out.dot(xf.basis.x)) > absf(out.dot(xf.basis.z))
	var reach := float(_roof["hx"]) - absf(l.x) if along_x else float(_roof["hz"]) - absf(l.z)
	return clampf(reach, 0.0, 1.2)


func _light_cell(i: int, intensity: float) -> void:
	var c := cells[i]
	c["surface_temp_c"] = maxf(float(c["surface_temp_c"]), IGNITION_C + 20.0)
	c["offgas"] = 1.0
	c["burning"] = true
	c["intensity"] = maxf(float(c["intensity"]), intensity)
	c["temp_c"] = maxf(float(c["temp_c"]), IGNITION_C + 20.0)
	if int(c["layer"]) == ATTIC and not _attic_reported:
		_attic_reported = true
		attic_extension.emit(c["pos"])


func _has_destructible(method: String) -> bool:
	return destructible != null and is_instance_valid(destructible) and destructible.has_method(method)


func _start_zone(seed_attic: bool) -> void:
	_clear_zone(_half.x * _half.y * 4.0, _ceiling_y - _floor_y, _peak_y - _ceiling_y)
	for v in _vents:
		_send_vent_to_zone(v)
	var inv := _frame.affine_inverse()
	var gables := 0
	for e in _eaves:
		# Louvres are about a third open
		var h := SOFFIT_SLOT_M if e["kind"] == "eave" else float(e["h"]) * 0.35
		gables += int(e["kind"] == "gable")
		zone_dynamics.add_vent(e["id"], e["kind"], inv * (e["pos"] as Vector3), inv.basis * (e["out"] as Vector3), e["w"], h, 0.0, 1.0)
	if gables == 0:
		zone_dynamics.add_vent("no_gable", "gable", Vector3.ZERO, Vector3.BACK, 0.01, 0.01, 0.0, 0.0)
	zone_dynamics.add_vent("burn_through", "roof_vent", _frame.affine_inverse() * _breach, Vector3.UP, BURN_HOLE_M, BURN_HOLE_M, 0.0, 0.0)
	zone_dynamics.seat_local = inv * (cells[_seat]["pos"] as Vector3)
	zone_dynamics.ignite(seed_attic)
	_couple_cells()
	_bind_rig()
	_refresh_vvdc()


func _send_vent_to_zone(v: Dictionary) -> void:
	var inv := _frame.affine_inverse()
	zone_dynamics.add_vent(v["id"], v["kind"], inv * (v["pos"] as Vector3), inv.basis * (v["out"] as Vector3), v["w"], v["h"], v["sill"], v["frac"])


func _rig_opening(v: Dictionary) -> Dictionary:
	return {"id": v["id"], "kind": v["kind"], "pos": v["pos"], "out": v["out"], "width_m": v["w"], "height_m": v["h"],
		"sill_y": v["sill"], "open": v["frac"]}


func _bind_rig() -> void:
	var openings: Array[Dictionary] = []
	for v in _vents:
		openings.append(_rig_opening(v))
	for e in _eaves:
		openings.append({"id": e["id"], "kind": e["kind"], "pos": e["pos"], "out": e["out"], "width_m": e["w"], "height_m": e["h"], "open": 1.0})
	smoke_rig.bind_building(_frame, Vector3(_half.x, (_ceiling_y - _floor_y) * 0.5, _half.y), _eave_y, _peak_y, openings, _outer, _roof_y_at)
	for c in _roof_cuts:
		_send_roof_cut(c)


func _send_roof_cut(c: Dictionary) -> void:
	var side := sqrt(float(c["area"]))
	smoke_rig.add_or_update_opening({"id": c["id"], "kind": "roof_vent", "pos": c["pos"], "out": _frame.basis.z, "width_m": side, "height_m": side, "open": 1.0})


func _refresh_ceiling() -> void:
	var can_ask := _has_destructible("is_ceiling_open_at")
	var du := _frame.basis.x * (_half.x / NX * 0.55)
	var dv := _frame.basis.z * (_half.y / NZ * 0.55)
	for i in range(LAYER_CELLS, cells.size()):
		var open := destructible == null
		if can_ask:
			# A cell spans several 1.2 m drywall tiles: pulling any one of them exposes it
			var p: Vector3 = cells[i]["pos"]
			for q: Vector3 in [p, p + du + dv, p + du - dv, p - du + dv, p - du - dv]:
				if bool(destructible.call("is_ceiling_open_at", q)):
					open = true
					break
		cells[i]["open"] = open
	if can_ask and zone_dynamics != null:
		var tile := minf(_half.x * _half.y * 4.0 / LAYER_CELLS, CEILING_TILE_M2)
		var n := 0
		for i in range(LAYER_CELLS, cells.size()):
			n += int(bool(cells[i]["open"]))
		zone_dynamics.ceiling_open_m2 = tile * n


# =============================================================================
# OPENINGS: DOORS, GLASS, WALL HOLES, ROOF CUTS
# =============================================================================

## A door, window or outside wall of the fire building changed. kind: "door", "window" or "breach". open_frac: 0 shut .. 1 open.
## Updates the fire physics and the smoke. Returns false when the spot is not on the burning room, or broken glass is told to shut.
func on_opening_changed(kind: String, pos: Vector3, open_frac: float = 1.0) -> bool:
	if cells.is_empty() or zone_dynamics == null:
		return false
	kind = kind.to_lower()
	if kind in ["wall", "wall_breach", "wall_breached"]:
		kind = "breach"
	if not OPENING_SIZE.has(kind):
		push_warning("FirePropagationEngine: unknown opening kind '%s'" % kind)
		return false
	if not _beside_room(pos):
		return false
	var best: Dictionary = {}
	var best_d := float(OPENING_MATCH_M[kind])
	for v in _vents:
		var d := (v["pos"] as Vector3).distance_to(pos)
		if v["kind"] == kind and d < best_d:
			best_d = d
			best = v
	if best.is_empty():
		if open_frac <= 0.0:
			return false
		best = _append_vent(kind, pos, _wall_normal(pos), OPENING_SIZE[kind], 0.0)
		_send_vent_to_zone(best)
	return _set_vent(best, open_frac)


func _set_vent(v: Dictionary, frac: float) -> bool:
	frac = clampf(frac, 0.0, 1.0)
	var was := float(v["frac"])
	if frac < was and bool(v["broken"]):
		return false
	if is_equal_approx(frac, was):
		return true
	v["frac"] = frac
	v["open"] = frac >= 0.3
	if frac > was:
		v["broken"] = v["kind"] != "door"
		_last_opened = v["id"]
	if frac > 0.0:
		zone_dynamics.open_vent(v["id"], frac)
	else:
		zone_dynamics.close_vent(v["id"])
	smoke_rig.add_or_update_opening(_rig_opening(v))
	return true


## A hole cut in the roof over the fire. Cutting the same spot again changes nothing.
func register_roof_ventilation(pos: Vector3, area_m2: float = ROOF_CUT_M2) -> void:
	if cells.is_empty() or zone_dynamics == null or area_m2 <= 0.0:
		return
	for c in _roof_cuts:
		if (c["pos"] as Vector3).distance_to(pos) < 0.6:
			return
	var cut := {"id": "roof_cut_%d" % _roof_cuts.size(), "pos": pos, "area": area_m2}
	_roof_cuts.append(cut)
	zone_dynamics.register_roof_ventilation(area_m2)
	_send_roof_cut(cut)
	_stand_column(pos)


## Positive-pressure fan at the doorway. Zero turns it off.
func set_ppv_airflow(flow_m3s: float, fan_pressure_pa: float = 32.0) -> void:
	if zone_dynamics != null:
		zone_dynamics.set_ppv_airflow(flow_m3s if not cells.is_empty() else 0.0, fan_pressure_pa)


func _on_door_forced(pos: Vector3, _building_id: String) -> void:
	_sync_parts()
	on_opening_changed("door", pos, 1.0)


func _on_window_shattered(pos: Vector3, _building_id: String) -> void:
	if not _self_blowout:
		_sync_parts()
		on_opening_changed("window", pos, 1.0)


func _on_wall_breached(_pos: Vector3, _building_id: String) -> void:
	# Also sent for drywall inside. Only a hole right through an outside wall lets air in
	_sync_parts()


func _on_ceiling_pulled(_pos: Vector3, _building_id: String) -> void:
	_ceiling_tick = 1.0


func _sync_parts() -> void:
	## Picks up every part that has opened since the last look. Some holes come without a signal.
	if cells.is_empty():
		return
	var asm := _assembly()
	if asm == null:
		return
	for list: Array in [["doors", "door"], ["windows", "window"]]:
		for p: Object in asm.get(list[0]):
			if bool(p.get("opened")) and not _opened_parts.has(p.get_instance_id()):
				_opened_parts[p.get_instance_id()] = true
				on_opening_changed(list[1], p.call("world_pos"), 1.0)
	for h in _wall_holes(asm):
		if not _opened_parts.has(h["key"]):
			_opened_parts[h["key"]] = true
			var v := _append_vent("breach", h["pos"], h["out"], h["size"], 0.0)
			_send_vent_to_zone(v)
			_set_vent(v, 1.0)


func _blow_out(v: Dictionary) -> void:
	## Breaks the matching pane in the world. Made-up windows have none, and the nearest real one may be somebody else's.
	if v["kind"] != "window" or not _has_destructible("trigger_window_blowout"):
		return
	_self_blowout = true
	destructible.call("trigger_window_blowout", v["pos"])
	_self_blowout = false


# =============================================================================
# GAS ZONE
# =============================================================================

func _couple_cells() -> void:
	## Tells the zone whether anything burns, how much is left to burn and how wet it is. The zone has its own growth curve,
	## and the cells follow its heat release, so their intensity is not sent: it would count the same fire twice.
	var room := 0.0
	var attic := 0.0
	var fuel := 0.0
	var wet := 0.0
	for c in cells:
		if int(c["layer"]) == ATTIC:
			attic += float(c["intensity"])
			continue
		room += float(c["intensity"])
		fuel += float(c["fuel"])
		wet += float(c["wetness"])
	zone_dynamics.set_grid_coupling(0.0, fuel / LAYER_CELLS, wet / LAYER_CELLS)
	zone_dynamics.burning = room > 0.0
	zone_dynamics.attic_burning = attic > 0.0


func _step_zone(dt: float) -> void:
	if cells.is_empty() or zone_dynamics == null:
		return
	_step_blowouts(dt)
	zone_dynamics.spread_rate = spread_rate
	var attic_was := zone_dynamics.attic_burning
	var ev: Dictionary = zone_dynamics.step(dt)
	_flashed = zone_dynamics.flashover_active
	if zone_dynamics.attic_burning and not attic_was:
		_light_attic_from_below()
	if bool(ev["backdraft_started"]):
		_start_inrush()
	if bool(ev["backdraft_detonated"]):
		_detonate(float(ev["backdraft_peak_pa"]))
	_follow_fire(dt)
	var blast := zone_dynamics.backdraft_stage == "DEFLAGRATION"
	var set_off_by := _last_opened
	for id: String in ev["auto_broken_vents"]:
		for v in _vents:
			if v["id"] != id or bool(v["broken"]):
				continue
			_set_vent(v, 1.0)
			if blast:
				_blowouts.append(v)
			else:
				_blow_out(v)
				thermal_window_failed.emit(v["pos"])
	if blast:
		_last_opened = set_off_by                             # the windows went because of it, not the other way round
	if bool(ev["flashover_started"]):
		_trigger_flashover()
	if cells.is_empty():
		return                                                # a listener cleared the incident
	_refresh_vvdc()
	smoke_rig.update_from_vvdc(_vvdc, get_fire_center(), _sun_dir, _wind, dt)


func _follow_fire(dt: float) -> void:
	## Turns the state of the gas into what drives lights, flames and embers.
	_bd_surge = zone_dynamics.blast_intensity
	# The jump in heat release as a room flashes over. It lingers for about as long as the eye takes to get used to it
	var jump := smoothstep(100.0, 1000.0, zone_dynamics.hrr_rate_kws) if _flashed and _bd_surge < 0.05 else 0.0
	_flash_surge = maxf(jump, _flash_surge * exp(-dt / 1.2))
	var outside := clampf(zone_dynamics.external_flame_kw / ROAR_KW, 0.0, 1.0)
	_roar += (outside - _roar) * (1.0 - exp(-dt / (0.15 if outside > _roar else 0.8)))


func _advance_flicker(delta: float) -> void:
	## A pool of flame sheds a puff about 1.5 / sqrt(D) times a second (Cetegen and Ahmed): a chair fire flutters, a room
	## heaves. A starved fire also dims and flares with the room's breathing.
	if cells.is_empty():
		return
	var hrr := zone_dynamics.hrr_kw
	var base_m := clampf(sqrt(4.0 * maxf(hrr, 10.0) / (PI * FLAME_KW_PER_M2)), 0.25, 5.0)
	_flick_phase = fposmod(_flick_phase + delta * TAU * 1.5 / sqrt(base_m), TAU * 1000.0)
	_draught_phase = fposmod(_draught_phase + delta * clampf(zone_dynamics.exhaust_velocity_mps / 4.0, 0.5, 2.5), TAU * 1000.0)
	var p := _flick_phase
	var rough := float(_vvdc.get("turbulence", 0.5))
	var breath := float(_vvdc.get("pulse_wave", 0.0))
	_flick = clampf(0.78 + 0.13 * sin(p) + 0.09 * sin(2.3 * p + 1.7) + (0.04 + 0.08 * rough) * sin(4.7 * p + 2.0 * sin(0.7 * p)) + 0.10 * breath, 0.46, 1.10)


func _light_attic_from_below() -> void:
	## The gas up there has passed its ignition point.
	var i := _seat + LAYER_CELLS
	if float(cells[i]["fuel"]) > 0.06 and float(cells[i]["wetness"]) < 0.30 and not _extinguished:
		_light_cell(i, 0.12)
	else:
		zone_dynamics.attic_burning = false


func _vent(id: String) -> Dictionary:
	for v in _vents:
		if v["id"] == id:
			return v
	return {}


func _blast_opening() -> Dictionary:
	## The opening the backdraft comes out of: the one the zone names, else the last one opened.
	var v := _vent(zone_dynamics.backdraft_opening_id)
	return v if not v.is_empty() else _vent(_last_opened)


func _start_inrush() -> void:
	var v := _blast_opening()
	if v.is_empty():
		backdraft_inrush_started.emit(get_fire_center(), zone_dynamics.backdraft_inrush_sec)
		return
	if float(v["frac"]) < 0.3:
		_set_vent(v, 1.0)                                     # opened on the zone itself: show it open here as well
	_last_opened = v["id"]
	blast_plume.begin_inrush(v["pos"], v["out"], v["w"], v["h"], zone_dynamics.backdraft_inrush_sec)
	backdraft_inrush_started.emit(v["pos"], zone_dynamics.backdraft_inrush_sec)


func _detonate(peak_pa: float) -> void:
	## Panes are not broken here: each goes when the zone's pressure wave gets to it, nearest first, in the next few steps.
	_ignite_room(0.55)
	var from := _blast_opening()
	var at := get_fire_center()
	if not from.is_empty():
		at = from["pos"]
		var reach := lerpf(FireZoneDynamics.BD_REACH_MIN_M, FireZoneDynamics.BD_REACH_MAX_M, zone_dynamics.get_backdraft_strength())
		blast_plume.detonate(at, from["out"], from["w"], from["h"], reach, zone_dynamics.get_backdraft_strength())
	for v in _vents:
		if bool(v["open"]) and v["id"] != from.get("id", ""):
			blast_plume.side_burst(v["pos"], v["out"], v["w"], v["h"])
	if not from.is_empty():
		_last_opened = from["id"]
	backdraft_detonated.emit(at, peak_pa)


func _step_blowouts(dt: float) -> void:
	## Shows the panes the blast has taken, in the order in which the zone broke them.
	_blowout_wait -= dt
	if _blowouts.is_empty() or _blowout_wait > 0.0:
		return
	_blowout_wait = BLOWOUT_GAP_S
	var v: Dictionary = _blowouts.pop_front()
	_blow_out(v)
	blast_plume.side_burst(v["pos"], v["out"], v["w"], v["h"])


## Sets off a backdraft on cue. vent_id names one of the openings; left empty it takes the front door, or else the largest
## opening. A room that is not primed is first put into the "pre_backdraft" scenario, so this always works on a burning
## structure. From there on it is the ordinary physics: backdraft_inrush_started at once, backdraft_detonated inrush_s later.
## Returns {ok, vent_id, kind, pos, out, inrush_s, staged}; ok is false only when nothing is burning.
func trigger_showcase_backdraft_vent_open(vent_id: String = "") -> Dictionary:
	if cells.is_empty() or zone_dynamics == null:
		push_warning("FirePropagationEngine: ignite a structure before staging a backdraft")
		return {"ok": false, "reason": "no structure is burning"}
	var stage := zone_dynamics.backdraft_stage
	if stage == "INRUSH" or stage == "DEFLAGRATION":
		return _showcase_result(_blast_opening(), false)      # already on its way
	var v := _showcase_vent(vent_id)
	if v.is_empty():
		# Nothing on this room opens to the outside. Give the smoke a way out through the nearest wall
		var out_l := Vector3.BACK
		v = _append_vent("breach", _on_facade(out_l, 0.0, 1.0), _frame.basis * out_l, OPENING_SIZE["breach"], 0.0)
		_send_vent_to_zone(v)
	var staged := false
	if bool(v["open"]) or stage != "NONE" or not zone_dynamics.is_backdraft_primed():
		preset_reading_smoke_scenario("pre_backdraft", true)
		staged = true
	if not zone_dynamics.open_vent_for_backdraft(v["id"]):
		return {"ok": false, "reason": "the room would not prime", "staged": staged}
	_set_vent(v, 1.0)
	_swing_open(v)
	return _showcase_result(v, staged)


## The opening trigger_showcase_backdraft_vent_open() would use, to place a camera before anything happens. Same keys.
func get_showcase_vent_info(vent_id: String = "") -> Dictionary:
	return _showcase_result(_showcase_vent(vent_id), false)


func _showcase_result(v: Dictionary, staged: bool) -> Dictionary:
	if v.is_empty():
		return {"ok": true, "vent_id": "", "kind": "", "pos": get_fire_center(), "out": _frame.basis.z,
			"inrush_s": zone_dynamics.backdraft_inrush_sec, "staged": staged}
	return {"ok": true, "vent_id": v["id"], "kind": v["kind"], "pos": v["pos"], "out": v["out"],
		"inrush_s": zone_dynamics.backdraft_inrush_sec, "staged": staged}


func _showcase_vent(id: String) -> Dictionary:
	var best: Dictionary = {}
	var best_rank := -1.0
	for v in _vents:
		if id != "" and v["id"] == id:
			return v
		var rank := float(v["w"]) * float(v["h"]) + (10.0 if v["kind"] == "door" else 0.0)
		if rank > best_rank:
			best_rank = rank
			best = v
	return best


func _swing_open(v: Dictionary) -> void:
	## Opens the real door or window behind an opening, if the building has one there.
	if v["kind"] == "window":
		_blow_out(v)
		return
	var asm := _assembly()
	if v["kind"] != "door" or asm == null or not _has_destructible("_force_door"):
		return
	for p: Object in asm.get("doors"):
		if not bool(p.get("opened")) and (p.call("world_pos") as Vector3).distance_to(v["pos"]) < 1.0:
			_opened_parts[p.get_instance_id()] = true
			destructible.call("_force_door", p, -(v["out"] as Vector3))
			return


func _next_open_vent() -> Dictionary:
	## Takes the open doors and windows in turn.
	for _i in range(_vents.size()):
		_puff_vent = (_puff_vent + 1) % _vents.size()
		if bool(_vents[_puff_vent]["open"]):
			return _vents[_puff_vent]
	return {}


func _feed_plume(delta: float) -> void:
	## Burning smoke rolling out for as long as the room drives unburned gas out of its openings; a tower of steam, as strong
	## as the water is boiling off, once a line gets to work.
	var white := 0.0
	if not cells.is_empty():
		white = smoothstep(0.15, 0.55, zone_dynamics.steam_fraction)
		if zone_dynamics.backdraft_stage == "POST_FLASHOVER" and zone_dynamics.flashover_active:
			_roll_debt = minf(_roll_debt + delta * lerpf(2.5, ROLL_RATE, _roar) * zone_dynamics.rollover * (1.0 - white), 3.0)
			while _roll_debt >= 1.0:
				_roll_debt -= 1.0
				var v := _next_open_vent()
				if not v.is_empty():
					blast_plume.roll(v["pos"], v["out"], v["w"], v["h"])
		var tower := white * clampf(0.10 + zone_dynamics.steam_m3s / STEAM_FULL_M3S, 0.0, 1.0)
		if tower > 0.05:
			_tower_debt = minf(_tower_debt + delta * STEAM_TOWER_RATE * tower, 3.0)
			while _tower_debt >= 1.0:
				_tower_debt -= 1.0
				var v := _next_open_vent()
				if not v.is_empty():
					blast_plume.steam(v["pos"], v["out"], v["w"], v["h"], tower)
	blast_plume.update(delta, zone_dynamics.inrush_surge, white, float(_vvdc.get("fire_glow_intensity", 0.0)) * (1.0 - white),
		_wind, _camera_position())


func _eave_flame() -> float:
	## Fire at the soffits: burning room gas that a backdraft has driven up through the ceiling, or a flashed-over attic.
	## Water on the fire below takes the first away at once.
	var driven := zone_dynamics.rollover * lerpf(0.55, 1.0, _roar) if zone_dynamics.backdraft_stage == "POST_FLASHOVER" else 0.0
	if zone_dynamics.backdraft_stage == "DEFLAGRATION":
		# The blast forces burning gas up through the ceiling; what is alight up there stays alight as the pressure drops
		driven = maxf(smoothstep(300.0, 1800.0, zone_dynamics.overpressure_pa), zone_dynamics.rollover)
	driven *= 1.0 - smoothstep(0.10, 0.40, maxf(zone_dynamics.wetness, zone_dynamics.steam_fraction))
	return maxf(driven, smoothstep(540.0, 720.0, zone_dynamics.attic_temp_c) * clampf(3.0 * _average_intensity(ATTIC), 0.0, 1.0))


func _refresh_vvdc() -> void:
	var v := zone_dynamics.fill_vvdc_state(_vvdc)
	# The solver keeps its layer at least 5 % of the room height off the floor for stability. That last strip is smoke too:
	# run it down to zero. The plane below which the room is clear goes with it as far as 0.35 m, where air drawn in along
	# the floor keeps a strip. neutral_plane_m is left alone: it is where flow turns round in the openings.
	var h := _ceiling_y - _floor_y
	var zi := float(v["layer_interface_y"])
	var clear := smoothstep(0.05 * h, 0.12 * h, zi)
	v["layer_interface_y"] = zi * clear
	var np := float(v["neutral_plane_y"])
	v["neutral_plane_y"] = lerpf(minf(np, 0.35), np, clear)
	v["backdraft_opening_id"] = zone_dynamics.backdraft_opening_id if zone_dynamics.backdraft_opening_id != "" else _last_opened
	v["backdraft_inrush_sec"] = zone_dynamics.backdraft_inrush_sec
	var depth := clampf((h - float(v["layer_interface_y"])) / maxf(h - 0.45, 0.5), 0.0, 1.0)
	_smoke_fill = depth * smoothstep(0.0, 0.12, float(v["density"])) * smoothstep(0.0, 0.10, float(v["volume"]))
	_bank_down = maxf(h - minf(1.2, h * 0.5) - _smoke_bottom(), 0.0)


## Everything FireZoneDynamics.get_vvdc_state() returns, plus "active", "extinguished", "address" and "smoke_fill".
func get_vvdc_state() -> Dictionary:
	var out := _vvdc.duplicate()
	if out.is_empty() and zone_dynamics != null:
		out = zone_dynamics.get_vvdc_state()
	out.merge({"active": _active, "extinguished": _extinguished, "address": _address, "smoke_fill": _smoke_fill}, true)
	return out


## Puts the burning building into a named training situation: "incipient", "attic_eave_push", "vent_limited_pumping",
## "door_open_flashover", "pre_backdraft" or "water_steam_shift". Needs a structure lit with ignite_structure_at().
## auto_drive lets the scenario open its own door or flow its own water. Returns the smoke state plus "ok" and "scenario".
func preset_reading_smoke_scenario(scenario_name: String, auto_drive: bool = true) -> Dictionary:
	if cells.is_empty() or zone_dynamics == null:
		push_warning("FirePropagationEngine: ignite a structure before loading a smoke scenario")
		return {"ok": false, "scenario": scenario_name, "reason": "no structure is burning"}
	if not zone_dynamics.preset_scenario(scenario_name, auto_drive):
		return {"ok": false, "scenario": scenario_name, "reason": "unknown scenario"}
	_active = true
	_extinguished = false
	_flashed = zone_dynamics.flashover_active
	_flash_surge = 0.0
	_bd_surge = 0.0
	_calm_blast()
	_roof_open = 0.0
	_roof_char = 0.0
	_burn_through_sent = 0.0
	_roof_cuts.clear()
	_column_set = false
	_last_opened = ""
	for v: Dictionary in zone_dynamics.vents:
		for mine in _vents:
			if mine["id"] == v["id"]:
				mine["frac"] = float(v["open_fraction"])
				mine["open"] = float(mine["frac"]) >= 0.3
				mine["broken"] = float(mine["frac"]) > 0.0 and mine["kind"] != "door"
				if float(mine["frac"]) > 0.0:
					_last_opened = mine["id"]
	_cells_from_zone()
	_couple_cells()
	_refresh_ceiling()
	_refresh_vvdc()
	_bind_rig()
	# Start with the smoke already hanging there instead of leaving the building a second from now
	_fill_plume()
	for _i in range(12):
		smoke_rig.update_from_vvdc(_vvdc, get_fire_center(), _sun_dir, _wind, 0.1)
	_update_fire_visuals()
	_update_lights()
	var out := get_vvdc_state()
	out.merge({"ok": true, "scenario": scenario_name}, true)
	return out


func _cells_from_zone() -> void:
	## Lights as many cells, outward from the seat, as the zone's heat release stands for.
	var order := range(LAYER_CELLS)
	var seat: Vector3 = cells[_seat]["pos"]
	order.sort_custom(func(a: int, b: int) -> bool:
		return seat.distance_squared_to(cells[a]["pos"]) < seat.distance_squared_to(cells[b]["pos"]))
	var attic_kw := maxf(zone_dynamics.attic_hrr_kw, 300.0) if zone_dynamics.attic_burning else 0.0
	_peak_intensity = 0.0
	for layer: int in [ROOM, ATTIC]:
		var left := clampf(zone_dynamics.hrr_kw / CELL_KW, 0.2, float(LAYER_CELLS)) if layer == ROOM else attic_kw / ATTIC_CELL_KW
		var gas := zone_dynamics.temp_upper_c if layer == ROOM else zone_dynamics.attic_temp_c
		for i: int in order:
			var c := cells[layer * LAYER_CELLS + i]
			var e := minf(left, 0.85)
			left -= e
			c["burning"] = e > 0.04
			c["intensity"] = e if e > 0.04 else 0.0
			c["fuel"] = 1.0
			c["wetness"] = 0.0
			c["temp_c"] = AMBIENT_C + 300.0 + 590.0 * e if e > 0.04 else minf(gas * 0.5, IGNITION_C - 40.0)
			c["surface_temp_c"] = maxf(float(c["temp_c"]), minf(gas * 0.8, zone_dynamics.surface_temp_c if layer == ROOM else gas))
			c["pyrolysis"] = smoothstep(PYROLYSIS_C, PYROLYSIS_FULL_C, float(c["surface_temp_c"]))
			c["offgas"] = 1.0 if e > 0.04 else 0.0
			c["char"] = float(c["pyrolysis"])
			_peak_intensity += float(c["intensity"])




# =============================================================================
# FIRE SPREAD
# =============================================================================

func step_simulation(seconds: float) -> void:
	## Advances fire growth without waiting for frames (training scenarios, tests, fast-forward on dispatch).
	for _i in range(roundi(seconds / SIM_STEP)):
		_clock += SIM_STEP
		_step_fire(SIM_STEP)
		_step_zone(SIM_STEP)
		_step_history(SIM_STEP)
		_feed_plume(SIM_STEP)


func _step_fire(dt: float) -> void:
	if cells.is_empty():
		return
	_ceiling_tick += dt
	if _ceiling_tick >= 0.5:
		_ceiling_tick = 0.0
		_refresh_ceiling()
		_sync_parts()

	var k := dt * spread_rate
	var gas := maxf(_average_temp(ROOM), zone_dynamics.temp_upper_c)
	# The flames the cells want against the heat the air in the room allows
	var room_before := _average_intensity(ROOM) * LAYER_CELLS
	var attic_before := _average_intensity(ATTIC) * LAYER_CELLS
	var before := room_before + attic_before
	var soaked := zone_dynamics.wetness
	var wanted_kw := 55.0 + CELL_KW * room_before
	# The solver wets both zones together, but water in the room does nothing for the fire above the drywall
	var attic_kw := zone_dynamics.attic_hrr_kw / maxf(1.0 - 0.85 * soaked, 0.15)
	var room_air := clampf((zone_dynamics.hrr_kw + 60.0) / wanted_kw, 0.0, 1.0)
	var attic_air := clampf((attic_kw + 60.0) / (55.0 + ATTIC_CELL_KW * attic_before), 0.0, 1.0)
	var surplus := clampf((zone_dynamics.hrr_kw - wanted_kw - 200.0) / 2000.0, 0.0, 1.0)
	var starved := 0.0
	_gain.resize(cells.size())
	_gain.fill(0.0)
	for i in range(cells.size()):
		if not bool(cells[i]["burning"]):
			continue
		var hot := float(cells[i]["temp_c"])
		var layer := int(cells[i]["layer"])
		var flat := i - layer * LAYER_CELLS
		var ix := flat % NX
		var iz := flat / NX
		var side := 0.062 if layer == ATTIC else 0.046        # nothing stops fire running an open attic
		if ix > 0: _radiate(i - 1, hot, side)
		if ix < NX - 1: _radiate(i + 1, hot, side)
		if iz > 0: _radiate(i - NX, hot, side)
		if iz < NZ - 1: _radiate(i + NX, hot, side)
		if layer == ROOM:
			_radiate(i + LAYER_CELLS, hot, 0.085 if bool(cells[i + LAYER_CELLS]["open"]) else 0.024)
		else:
			_radiate(i - LAYER_CELLS, hot, 0.012 if bool(cells[i]["open"]) else 0.003)

	var total := 0.0
	var room_total := 0.0
	var hottest := AMBIENT_C
	for i in range(cells.size()):
		var c := cells[i]
		var t := float(c["temp_c"])
		var inten := float(c["intensity"])
		var wet := float(c["wetness"])
		var fuel := float(c["fuel"])
		var layer := int(c["layer"])
		var air := attic_air if layer == ATTIC else room_air
		t += _gain[i] * k * float(c["ease"]) * (1.0 - wet * 0.92)
		_pyrolyze(c, t, _gain[i], gas if layer == ROOM else zone_dynamics.attic_temp_c, k)
		if layer == ROOM and gas > t:
			t += (gas - t) * 0.014 * k * (1.0 - wet)          # the hot gas layer radiates back down
		if bool(c["burning"]):
			var was := inten
			inten += inten * (1.0 - inten) * (0.27 if layer == ROOM else 0.22) * k * smoothstep(0.0, 0.25, fuel) * (1.0 - wet) * air \
				* (1.0 - soaked if layer == ROOM else 1.0)
			if layer == ROOM and wet < 0.3:
				inten = minf(inten + (0.20 * air if _flashed else 0.12 * surplus) * k, 1.0)
			var grown := inten - was
			inten = minf(inten, smoothstep(0.0, 0.20, fuel))
			inten = maxf(inten - wet * 0.22 * dt, 0.0)
			if layer == ROOM:
				inten = maxf(inten - 0.10 * smoothstep(SOAKED, 0.9, soaked) * dt, 0.0)     # steam finishes what the stream missed
			var fade := inten * (1.0 - air) * 0.8 * dt
			inten -= fade
			# A wet room burns less because of the water, and that does count as knockdown
			starved += maxf(fade - grown, 0.0) * (1.0 - smoothstep(0.05, 0.30, soaked) if layer == ROOM else 1.0)
			if wet < 0.15 and fuel > 0.06 and (layer == ATTIC or soaked < SOAKED):
				inten = maxf(inten, SMOULDER)
			fuel = maxf(fuel - inten * dt / 620.0, 0.0)
			var flame_t := AMBIENT_C + 300.0 + (680.0 if _flashed and layer == ROOM else 590.0) * inten
			t += (flame_t - t) * 0.55 * dt * (1.0 - wet * 0.8)
			if inten < 0.035:
				c["burning"] = false
				inten = 0.0
				t = minf(t, IGNITION_C - 25.0)
		else:
			t += (AMBIENT_C - t) * 0.016 * dt
			# Solids do not burn. It lights once its own vapour stands over it, which the hot face has been giving off for a while
			if t >= IGNITION_C and float(c["offgas"]) >= OFFGAS_TO_LIGHT and fuel > 0.06 and wet < 0.30 and (layer == ATTIC or (air > 0.6 and soaked < SOAKED)):
				_light_cell(i, 0.10)
				inten = float(c["intensity"])
		c["temp_c"] = t
		c["intensity"] = inten
		c["fuel"] = fuel
		c["wetness"] = maxf(wet - (0.022 if t > 100.0 else 0.006) * dt, 0.0)
		total += inten
		if layer == ROOM:
			room_total += inten
		hottest = maxf(hottest, t)

	# Flames that die down for want of air are not knocked down: take them off the peak as well
	if before > 0.0:
		_peak_intensity *= 1.0 - minf(starved / before, 1.0)
	_peak_intensity = maxf(_peak_intensity, total)

	if attic_kw > 60.0 and _average_intensity(ATTIC) > 0.0:
		_roof_char = minf(_roof_char + dt * spread_rate / ROOF_BURN_SEC * clampf(attic_kw / 400.0, 0.0, 1.0), 1.0)
		_roof_open = maxf(_roof_open, (_roof_char - ROOF_HOLE_AT) / (1.0 - ROOF_HOLE_AT))

	# A burned-through roof vents the fire like a cut one
	if _roof_open - _burn_through_sent > 0.1 or (_roof_open >= 1.0 and _burn_through_sent < 1.0):
		_burn_through_sent = _roof_open
		zone_dynamics.open_vent("burn_through", _roof_open)
		smoke_rig.add_or_update_opening({"id": "burn_through", "kind": "roof_vent", "pos": _breach,
			"out": _frame.basis.z, "width_m": BURN_HOLE_M, "height_m": BURN_HOLE_M, "open": _roof_open})
		_stand_column(_breach)

	# Heat the drywall from above so it chars, sags and finally fails
	_heat_accum += dt
	if _heat_accum >= 0.25:
		if _has_destructible("apply_fire_heat"):
			for i in range(LAYER_CELLS, cells.size()):
				if float(cells[i]["intensity"]) > 0.05:
					destructible.call("apply_fire_heat", cells[i]["pos"], cells[i]["intensity"], _heat_accum)
				elif float(cells[i]["pyrolysis"]) > 0.05:
					destructible.call("apply_fire_heat", cells[i]["pos"], 0.25 * float(cells[i]["pyrolysis"]), _heat_accum)   # chars before it flames
		_heat_accum = 0.0

	if _active and total <= 0.0 and hottest < IGNITION_C:
		_active = false
		_extinguished = true
		_couple_cells()
		fire_extinguished.emit(_address)
		return
	elif total > 0.0:
		_active = true
		_extinguished = false
	_couple_cells()


func _pyrolyze(c: Dictionary, bulk_c: float, flame_gain: float, gas_c: float, k: float) -> void:
	## Stage 1. Radiation and convection heat the exposed face faster than the bulk behind it. Past 280 C it gives off vapour.
	var face := float(c["surface_temp_c"])
	var wet := float(c["wetness"])
	var gk := maxf(gas_c, bulk_c) + 273.15
	var fk := face + 273.15
	var q := 0.7 * SIGMA_KW * (gk * gk * gk * gk - fk * fk * fk * fk) + 0.012 * (gk - fk)
	face += (q / FireZoneDynamics.SURFACE_KJ_M2K + flame_gain * 1.6 * float(c["ease"])) * k * (1.0 - wet * 0.92)
	face += (bulk_c - face) * minf(0.35 * k, 1.0)
	if wet > 0.3:
		face = minf(face, maxf(bulk_c, 100.0))
	face = clampf(face, AMBIENT_C, 1050.0)
	var rate := smoothstep(PYROLYSIS_C, PYROLYSIS_FULL_C, face) * (1.0 - wet) * smoothstep(0.02, 0.10, float(c["fuel"]))
	c["surface_temp_c"] = face
	c["pyrolysis"] = rate
	c["offgas"] = clampf(float(c["offgas"]) + (0.5 * rate - 0.06 * (1.0 - rate)) * k, 0.0, 1.0)
	c["char"] = minf(float(c["char"]) + rate * k / 12.0, 1.0)


func _radiate(to: int, hot: float, k: float) -> void:
	_gain[to] += maxf(hot - float(cells[to]["temp_c"]), 0.0) * k


func _average_temp(layer: int) -> float:
	var s := 0.0
	for i in range(layer * LAYER_CELLS, (layer + 1) * LAYER_CELLS):
		s += float(cells[i]["temp_c"])
	return s / LAYER_CELLS


func _average_intensity(layer: int) -> float:
	var s := 0.0
	for i in range(layer * LAYER_CELLS, (layer + 1) * LAYER_CELLS):
		s += float(cells[i]["intensity"])
	return s / LAYER_CELLS


func _ignite_room(intensity: float) -> void:
	for i in range(LAYER_CELLS):
		if float(cells[i]["wetness"]) < 0.3 and float(cells[i]["fuel"]) > 0.06:
			_light_cell(i, intensity)


func _trigger_flashover() -> void:
	## Raised by the zone: hot, flaming and fed by an opening. It breaks no glass itself; the heat does that pane by pane.
	_ignite_room(0.55)
	flashover_started.emit(_frame.origin + Vector3.UP * 1.4)


# =============================================================================
# WATER
# =============================================================================

func apply_water_stream(origin: Vector3, dir: Vector3, delta: float, nozzle_psi: float = 125.0, crew: bool = false) -> Dictionary:
	## Call every frame the nozzle is open. Stops by itself WATER_HOLD_SEC after the last call.
	## crew: an AI firefighter's line that draws its own stream. It cools the fire the same way but leaves the player's
	## stream mesh, splash, nozzle audio and "water_on" status alone. It also counts as working through the facade it hits.
	## PSI sets launch speed and throw (see stream_ballistics), ribbon thickness, splash, knockdown and nozzle audio.
	if nozzle_psi < 8.0 or dir.length_squared() < 1e-6:
		if not crew:
			_water_hold = 0.0
			_last_nozzle_psi = 0.0
			if _water_mesh != null:
				_water_mesh.visible = false
			if _splash != null:
				_splash.emitting = false
		return {
			"flowing": false,
			"psi": nozzle_psi,
			"hit": false,
			"reach_m": 0.0,
			"speed_mps": 0.0,
			"flow": 0.0,
			"knockdown_scale": 0.0,
		}

	var clamped_psi := clampf(nozzle_psi, 8.0, 250.0)
	var psi_sqrt := sqrt(clamped_psi / 100.0)
	var ballistics := stream_ballistics(clamped_psi)
	var launch_speed := ballistics.x
	var reach := ballistics.y
	var flow := clampf(clamped_psi / 115.0, 0.25, 1.85)

	if not crew:
		_water_hold = WATER_HOLD_SEC
		_last_nozzle_psi = clamped_psi
		_last_stream_reach = reach

	var vel := dir.normalized() * launch_speed
	var trace := _trace_stream(origin, vel, reach)
	var struck: Vector3 = trace["end"]
	if not crew or _water_hold <= 0.0:
		_impact = struck
	var hit_flag := bool(trace["hit"])
	var struck_c := _surface_temp(struck) if hit_flag else AMBIENT_C       # before this frame's water cools it
	var water_path: PackedVector3Array = trace["path"]
	if crew and hit_flag:
		water_path = _through_facade(water_path, struck, reach)
	if hit_flag:
		_cool_targets(struck, trace.get("collider"), delta, crew)
	_steam_rate = move_toward(_steam_rate, _soak_cells(water_path, origin, hit_flag, delta, psi_sqrt), delta * 6.0)
	if _stream_inside and zone_dynamics != null:
		zone_dynamics.apply_water(150.0 * sqrt(clamped_psi / 125.0), clamped_psi, delta, _overhead_share(struck, hit_flag))
	var steaming := 0.0
	if hit_flag:
		steaming = _strike(trace, struck_c, delta, psi_sqrt)
		_steam_rate = maxf(_steam_rate, steaming * 0.8)
	if crew:
		return {
			"flowing": true, "psi": clamped_psi, "hit": hit_flag, "impact": struck, "reach_m": reach, "speed_mps": launch_speed,
			"flow": flow, "knockdown_scale": psi_sqrt, "surface_temp_c": struck_c, "steam": steaming,
		}

	if _water_mat != null:
		_water_mat.set_shader_parameter("origin", origin)
		_water_mat.set_shader_parameter("velocity", vel)
		_water_mat.set_shader_parameter("t_end", trace["time"])
		_water_mat.set_shader_parameter("flow", flow)
	if _water_mesh != null:
		_water_mesh.visible = true
	if _splash != null and _splash_pm != null:
		_splash.global_position = _impact
		var n: Vector3 = trace["normal"]
		_splash_pm.direction = (n + Vector3.UP * 0.35).normalized()
		var p_norm := clampf((psi_sqrt - 0.28) / 1.30, 0.0, 1.0)
		_splash_pm.initial_velocity_min = lerpf(1.0, 3.2, p_norm)
		_splash_pm.initial_velocity_max = lerpf(3.2, 9.2, p_norm)
		_splash.emitting = hit_flag
		_splash.amount_ratio = clampf(0.22 + 0.62 * psi_sqrt, 0.20, 1.0)
	if _hose_player != null:
		_hose_player.global_position = origin

	if hit_flag and not _steam_puffs.is_empty():
		var n2: Vector3 = trace["normal"]
		_mist_debt += delta * clampf(11.5 * psi_sqrt, 4.0, 22.0)
		while _mist_debt >= 1.0:
			_mist_debt -= 1.0
			_spawn_steam(
				_impact + n2 * 0.15,
				n2 * lerpf(0.9, 2.2, clampf(psi_sqrt / 1.5, 0.0, 1.0)) + Vector3.UP * 0.3,
				_rng.randf_range(0.35, 0.7),
				lerpf(0.16, 0.26, clampf(psi_sqrt / 1.5, 0.0, 1.0)),
				lerpf(0.42, 0.72, clampf(psi_sqrt / 1.5, 0.0, 1.0))
			)

	return {
		"flowing": true,
		"psi": clamped_psi,
		"hit": hit_flag,
		"impact": _impact,
		"reach_m": reach,
		"speed_mps": launch_speed,
		"flow": flow,
		"knockdown_scale": psi_sqrt,
		"surface_temp_c": struck_c,
		"steam": steaming,
	}


func _overhead_share(struck: Vector3, hit: bool) -> float:
	## How much of the stream works on the gas under the ceiling rather than on the seat of the fire. One broken up on the
	## ceiling or high on a wall rains through the hot layer; one driven in low soaks what burns and cools little on the way.
	if not hit:
		return 0.5
	var up := (struck.y - _floor_y) / maxf(_ceiling_y - _floor_y, 1.0)
	return lerpf(0.30, 0.95, smoothstep(0.30, 0.85, up))


static func stream_ballistics(psi: float) -> Vector2:
	## Launch speed (m/s) and throw (m) at a nozzle pressure: about 4 m at 30 PSI, 18 m at 125, 22 m at 150.
	## The speed is the one that lands exactly at the throw from hip height with the nozzle raised 8 degrees.
	## Aimed level it falls shorter; aimed high it breaks into spray at the throw distance.
	var throw_m := clampf(4.0 + (psi - 30.0) * 0.15, 1.2, 30.0)
	var drop := NOZZLE_HEIGHT_M + throw_m * NOZZLE_RISE
	return Vector2(sqrt(GRAVITY * throw_m * throw_m * (1.0 + NOZZLE_RISE * NOZZLE_RISE) / (2.0 * drop)), throw_m)


func _trace_stream(origin: Vector3, vel: Vector3, reach: float) -> Dictionary:
	## Walks y(t) = y0 + vy t - g t^2 / 2 in ARC_STEPS chords and stops at the first thing one of them meets.
	var flat_speed := maxf(Vector2(vel.x, vel.z).length(), 0.01)
	# Stop where the stream has broken into spray, or when it is falling well below the nozzle
	var t_max := minf(reach * ARC_MARGIN / flat_speed, (vel.y + sqrt(vel.y * vel.y + 2.0 * GRAVITY * 14.0)) / GRAVITY)
	var space: PhysicsDirectSpaceState3D = get_world_3d().direct_space_state if (is_inside_tree() and get_world_3d() != null) else null
	var ray := PhysicsRayQueryParameters3D.create(origin, origin, SOLID_MASK)
	var recasts := ARC_RECASTS
	var path := PackedVector3Array([origin])
	var prev := origin
	for i in range(1, ARC_STEPS + 1):
		var t := t_max * float(i) / ARC_STEPS
		var p := origin + vel * t + Vector3.DOWN * (0.5 * GRAVITY * t * t)
		var seg := p - prev
		var hit := {}
		if space != null:
			ray.from = prev
			ray.to = p
			hit = space.intersect_ray(ray)
			# The collision walls have no window holes: pass where glass has failed
			while not hit.is_empty() and recasts > 0 and _through_open_window(hit["position"]):
				recasts -= 1
				ray.from = (hit["position"] as Vector3) + seg.normalized() * 0.5
				hit = {}
				if (ray.from - prev).dot(seg) >= seg.length_squared():
					break
				hit = space.intersect_ray(ray)
		var near := (hit["position"] as Vector3).distance_to(prev) if not hit.is_empty() else INF
		var plane := _structure_plane_hit(prev, p)
		if not plane.is_empty() and (plane["position"] as Vector3).distance_to(prev) < near - 0.06:
			hit = plane
		if hit.is_empty() and world_data != null:
			var ground := world_data.sample_height(p.x, p.z)
			if p.y < ground and prev.y >= world_data.sample_height(prev.x, prev.z):
				var g0 := prev.y - world_data.sample_height(prev.x, prev.z)
				var f := clampf(g0 / maxf(g0 + ground - p.y, 1e-4), 0.0, 1.0)
				hit = {"position": prev + seg * f, "normal": world_data.sample_normal(p.x, p.z)}
		if not hit.is_empty():
			var at: Vector3 = hit["position"]
			path.append(at)
			var frac := clampf((at - prev).length() / maxf(seg.length(), 1e-4), 0.0, 1.0)
			return {"path": path, "end": at, "normal": hit["normal"], "hit": true, "collider": hit.get("collider"),
				"time": maxf(t_max * (float(i - 1) + frac) / ARC_STEPS, 0.004)}
		path.append(p)
		prev = p
	return {"path": path, "end": prev, "normal": Vector3.UP, "hit": false, "collider": null, "time": t_max}


func _structure_plane_hit(a: Vector3, b: Vector3) -> Dictionary:
	## Floor and closed ceiling of the burning compartment, for buildings whose interior has no colliders.
	if cells.is_empty() or is_equal_approx(a.y, b.y):
		return {}
	var best: Dictionary = {}
	var best_f := INF
	for y: float in [_floor_y, _ceiling_y]:
		var f := (y - a.y) / (b.y - a.y)
		if f < 0.0 or f > 1.0 or f >= best_f:
			continue
		var p := a.lerp(b, f)
		var i := _cell_at(p, 0.0)
		if i < 0 or (y == _ceiling_y and bool(cells[i % LAYER_CELLS + LAYER_CELLS]["open"])):
			continue
		best_f = f
		best = {"position": p, "normal": Vector3.UP if a.y > b.y else Vector3.DOWN}
	return best


func _cell_at(p: Vector3, margin: float) -> int:
	## Index of the cell holding a world point, -1 outside the compartment.
	if cells.is_empty() or p.y < _floor_y - 0.6 or p.y > _peak_y + 0.3:
		return -1
	var l := _frame.affine_inverse() * p
	if absf(l.x) > _half.x + margin or absf(l.z) > _half.y + margin:
		return -1
	return _index(clampi(int((l.x / _half.x + 1.0) * 0.5 * NX), 0, NX - 1), ATTIC if p.y > _ceiling_y + 0.06 else ROOM,
		clampi(int((l.z / _half.y + 1.0) * 0.5 * NZ), 0, NZ - 1))


func _surface_temp(p: Vector3) -> float:
	var i := _cell_at(p, 0.5)
	return float(cells[i]["temp_c"]) if i >= 0 else AMBIENT_C


func _knockdown() -> float:
	if _extinguished:
		return 1.0
	if _peak_intensity <= 0.0:
		return 0.0
	return clampf(1.0 - (_average_intensity(ROOM) + _average_intensity(ATTIC)) * LAYER_CELLS / _peak_intensity, 0.0, 1.0)


func _strike(trace: Dictionary, temp_c: float, dt: float, psi_sqrt: float) -> float:
	## Everything that happens where the stream lands. Returns how hard the spot is steaming (0..1).
	var at: Vector3 = trace["end"]
	var n: Vector3 = trace["normal"]
	# The solid stream hits this one cell harder than the spray around it
	var i := _cell_at(at, 0.5)
	if i >= 0:
		var c := cells[i]
		c["temp_c"] = maxf(float(c["temp_c"]) - 160.0 * psi_sqrt * dt, minf(float(c["temp_c"]), AMBIENT_C + 14.0))
		c["intensity"] = maxf(float(c["intensity"]) - 0.35 * psi_sqrt * dt, 0.0)
		c["wetness"] = minf(float(c["wetness"]) + 0.30 * psi_sqrt * dt, 1.0)
	# Charred surfaces are wetted in doses, ten times a second
	_cool_dose += psi_sqrt * dt
	if _cool_dose >= 0.1 * psi_sqrt:
		_surface_hot = float(destructible.call("cool_surface_at", at, _cool_dose)) if _has_destructible("cool_surface_at") else 0.0
		_cool_dose = 0.0
	_wet_patch(at, n, trace.get("collider"), psi_sqrt, dt)

	var heat := maxf(clampf((temp_c - STEAM_MIN_C) / 450.0 + 0.25, 0.0, 1.0) if temp_c > STEAM_MIN_C else 0.0, _surface_hot)
	if heat > 0.05 and not _steam_puffs.is_empty():
		# More of the water flashes to steam as the flames go down, so the cloud builds with the knockdown
		var build := 0.55 + 0.9 * _knockdown()
		_burst_debt = minf(_burst_debt + dt * (5.0 + 13.0 * heat) * build * clampf(psi_sqrt, 0.4, 1.4), 4.0)
		while _burst_debt >= 1.0:
			_burst_debt -= 1.0
			var spray := Vector3(_rng.randf_range(-1, 1), _rng.randf_range(-0.3, 1), _rng.randf_range(-1, 1))
			_spawn_steam(at + n * 0.2 + spray * 0.15, (n * _rng.randf_range(1.5, 3.4) + spray * 1.7) * lerpf(0.7, 1.2, heat) + Vector3.UP * 0.5,
				_rng.randf_range(1.3, 2.5), 0.22, lerpf(1.2, 2.3, heat) * clampf(build, 0.75, 1.25), 1.0 + 0.6 * heat * build)
	return heat


func _wet_patch(at: Vector3, n: Vector3, collider: Variant, psi_sqrt: float, dt: float) -> void:
	## Feeds the wet patch under the stream or starts a new one in the oldest slot.
	if collider is Object and not (collider is StaticBody3D):
		return                                                # a patch would stay behind when a vehicle drives off
	var wall := absf(n.y) < 0.6
	for p in _puddles:
		if float(p["life"]) > 0.0 and bool(p["wall"]) == wall and (p["normal"] as Vector3).dot(n) > 0.9 \
				and at.distance_to(p["pos"]) < maxf(float(p["r"]) * 0.7, 0.55):
			p["age"] = maxf(float(p["age"]) - dt * 12.0, 0.0)
			p["r"] = minf(float(p["r"]) + dt * 0.30 * psi_sqrt, 1.25 if wall else 1.7)
			p["fed"] = 1.0
			return
	_puddles[_puddle_next] = {"pos": at, "normal": n, "wall": wall, "r": 0.40 + 0.15 * psi_sqrt, "age": 0.0, "life": PUDDLE_LIFE,
		"fed": 1.0, "seed": _rng.randf() * 20.0, "turn": _rng.randf() * TAU, "on": weakref(collider) if collider is Object else null}
	_puddle_next = (_puddle_next + 1) % PUDDLE_CAP


func _through_facade(path: PackedVector3Array, struck: Vector3, reach: float) -> PackedVector3Array:
	## Crewmates hold a fixed spot outside that often faces a blank wall, so their water carries on from the wall of the
	## burning building towards the fire center for as far as the stream still reaches.
	var l := _frame.affine_inverse() * struck
	if cells.is_empty() or absf(l.x) > _half.x + 4.0 or absf(l.z) > _half.y + 4.0 or struck.y > _peak_y:
		return path
	var left := reach - Vector2(struck.x - path[0].x, struck.z - path[0].z).length()
	if left > 0.0:
		path.append(struck.move_toward(get_fire_center(), left))
	return path


func _through_open_window(p: Vector3) -> bool:
	for v in _vents:
		if bool(v["open"]):
			var d: Vector3 = p - (v["pos"] as Vector3)
			if absf(d.y) < maxf(float(v["h"]) * 0.5, 0.95) and Vector2(d.x, d.z).length() < maxf(float(v["w"]) * 0.5, 1.15):
				return true
	return false


func _soak_cells(path: PackedVector3Array, origin: Vector3, struck: bool, dt: float, psi_sqrt: float = 1.0) -> float:
	## Cools cells next to the water inside the building. Returns how hard it is making steam (0..1).
	_stream_inside = false
	if cells.is_empty():
		return 0.0
	var inv := _frame.affine_inverse()
	var inside := PackedVector3Array()
	# Densify: a 1 m step is finer than the cells
	for i in range(1, path.size()):
		var n := maxi(ceili(path[i - 1].distance_to(path[i])), 1)
		for j in range(1, n + 1):
			var p := path[i - 1].lerp(path[i], float(j) / n)
			var l := inv * p
			if absf(l.x) <= _half.x + 0.3 and absf(l.z) <= _half.y + 0.3 and l.y > -0.6 and p.y < _peak_y + 0.3:
				inside.append(p)
				# The gas is only cooled by water that gets past the wall and is not stopped by drywall
				if absf(l.x) < _half.x - 0.05 and absf(l.z) < _half.y - 0.05 and (p.y < _ceiling_y + 0.1 or zone_dynamics.ceiling_open_m2 > 0.0):
					_stream_inside = true
	if inside.is_empty():
		return 0.0
	var flow := clampf(0.82 * psi_sqrt, 0.22, 1.55)
	var radius := clampf(1.8 + 0.95 * psi_sqrt, 1.8, 3.4)
	var impact := path[path.size() - 1]
	var from_below := origin.y < _ceiling_y
	var made_steam := 0.0
	for c in cells:
		var attic := int(c["layer"]) == ATTIC
		if attic and from_below and not bool(c["open"]):
			continue                                          # water on drywall does nothing for the fire above it
		var cp: Vector3 = c["pos"]
		var w := 0.0
		for p in inside:
			# Water below the ceiling only reaches an opened attic bay when it is thrown up into it
			if attic and p.y < _ceiling_y - 0.45:
				continue
			if not attic and p.y > _ceiling_y + 0.25:
				continue
			var d := Vector2(p.x - cp.x, p.z - cp.z).length()
			# Passing water wets a little, the strike point breaks up and soaks everything round it
			var near_hit := struck and p.distance_squared_to(impact) < 1.0
			w = maxf(w, (1.0 if near_hit else 0.5) * (1.0 - smoothstep(radius * 0.35, radius, d)))
		if w <= 0.0:
			continue
		var t := float(c["temp_c"])
		var q := w * flow * dt
		if t > 100.0:
			made_steam += w * clampf((t - 100.0) / 500.0, 0.0, 1.0)
		c["temp_c"] = maxf(t - 420.0 * q, minf(t, AMBIENT_C + 14.0))
		c["intensity"] = maxf(float(c["intensity"]) - 0.85 * q, 0.0)
		c["wetness"] = minf(float(c["wetness"]) + 0.85 * q, 1.0)
	if made_steam > 0.05:
		# Steam expansion cools the rest of the compartment a little, as an indirect attack does
		for i in range(LAYER_CELLS):
			var t := float(cells[i]["temp_c"])
			if t > 140.0:
				cells[i]["temp_c"] = t - 16.0 * flow * dt
		if not _steam_puffs.is_empty():
			_steam_debt += dt * clampf(made_steam, 0.4, 2.5) * 6.0 * clampf(psi_sqrt, 0.5, 1.5)
			while _steam_debt >= 1.0:
				_steam_debt -= 1.0
				var at := impact + Vector3(_rng.randf_range(-1, 1), _rng.randf_range(0.0, 0.5), _rng.randf_range(-1, 1)) * 0.9
				_spawn_steam(at, Vector3(_rng.randf_range(-0.9, 0.9), _rng.randf_range(0.9, 2.0), _rng.randf_range(-0.9, 0.9)),
					_rng.randf_range(2.4, 4.4), 0.40, 2.5)
				if _rng.randf() < 0.35:
					_vent_steam()
	return clampf(made_steam, 0.0, 1.0)


func _vent_steam() -> void:
	## Steam pushes out of whatever opening is nearest the nozzle team.
	var best: Dictionary = {}
	var best_d := 1e9
	for v in _vents:
		var d := (v["pos"] as Vector3).distance_squared_to(_impact)
		if bool(v["open"]) and d < best_d:
			best_d = d
			best = v
	if not best.is_empty():
		var out: Vector3 = best["out"]
		var across := out.cross(Vector3.UP) * _rng.randf_range(-1.0, 1.0)
		_spawn_steam((best["pos"] as Vector3) + across * 0.45 + Vector3.UP * _rng.randf_range(0.0, 0.7),
			out * _rng.randf_range(1.6, 3.4) + across * 0.9 + Vector3.UP * _rng.randf_range(0.6, 2.0), _rng.randf_range(3.2, 5.2), 0.5, 3.3)


func _spawn_steam(pos: Vector3, vel: Vector3, life: float, r0: float, r1: float, density: float = 1.0) -> void:
	_steam_puffs[_steam_next] = {"pos": pos, "vel": vel, "age": 0.0, "life": life, "r0": r0, "r1": r1, "density": density, "seed": _rng.randf() * 40.0}
	_steam_next = (_steam_next + 1) % STEAM_CAP


# =============================================================================
# HYDRANT SUPPLY
# =============================================================================

func connect_nearest_hydrant(actor_pos: Vector3, engine9_pos: Vector3, engine9_node: Node3D = null) -> Dictionary:
	## engine9_node is optional; it is looked up so the hose can end on the real pump panel side.
	if world_data == null or world_data.hydrants.is_empty():
		return {"ok": false, "msg": "No hydrant data loaded"}
	var h := world_data.find_nearest_hydrant(actor_pos.x, actor_pos.z)
	var dist := float(h["dist_m"])
	if dist > HYDRANT_RANGE_M:
		return {"ok": false, "msg": "Nearest hydrant is %.0f m away (get within %.1f m)" % [dist, HYDRANT_RANGE_M]}
	if hydrant_connected:
		return {"ok": true, "msg": "5\" LDH supply already charged"}
	var hp: Vector3 = h["pos"]
	var lay := Vector2(hp.x - engine9_pos.x, hp.z - engine9_pos.z).length()
	if lay > MAX_LDH_M:
		return {"ok": false, "msg": "Engine 9 is %.0f m away (600 ft of LDH reaches %.0f m)" % [lay, MAX_LDH_M]}
	_engine_node = engine9_node if engine9_node != null else _find_engine9()
	_engine_anchor = _engine_node.global_position if _engine_node != null else engine9_pos
	_lay_ldh(hp, engine9_pos)
	hydrant_connected = true
	return {"ok": true, "msg": "Connected 5\" LDH Supply to Hydrant (1,500 GPM)", "length_m": lay}


func disconnect_hydrant() -> void:
	hydrant_connected = false
	_engine_node = null
	if _ldh != null:
		_ldh.queue_free()
		_ldh = null


func _find_engine9() -> Node3D:
	if get_parent() == null:
		return null
	for c in get_parent().get_children():
		var s := c.get_script() as Script
		if s != null and s.get_global_name() == &"Engine9Controller":
			return c as Node3D
	return null


func _ground(x: float, z: float) -> float:
	## Rendered pavement can sit above the DEM, so trust a collider when one is streamed in.
	var y := world_data.sample_height(x, z)
	if is_inside_tree():
		var q := PhysicsRayQueryParameters3D.create(Vector3(x, y + 1.2, z), Vector3(x, y - 0.6, z), 1)
		var hit := get_world_3d().direct_space_state.intersect_ray(q)
		if not hit.is_empty():
			y = maxf(y, (hit["position"] as Vector3).y)
	# Low stone garden walls have no collider: drape over the coping
	for w in _walls:
		var dx := x - float(w[0])
		var dz := z - float(w[2])
		if absf(dx) + absf(dz) > 4.0:
			continue
		var c := cos(float(w[3]))
		var s := sin(float(w[3]))
		var sc := float(w[4]) if (w as Array).size() > 4 else 1.0
		if absf(dx * c - dz * s) < WALL_SIZE.x * 0.5 * sc + 0.05 and absf(dx * s + dz * c) < WALL_SIZE.z * 0.5 * sc + 0.12:
			y = maxf(y, float(w[1]) + WALL_SIZE.y * sc)
	return y


func _lay_ldh(hydrant: Vector3, engine_pos: Vector3) -> void:
	if _ldh != null:
		_ldh.queue_free()
	_ldh = Node3D.new()
	_ldh.name = "LDH_Supply_5in"
	add_child(_ldh)

	var eb := _engine_node.global_basis if _engine_node != null else Basis.looking_at((hydrant - engine_pos).slide(Vector3.UP).normalized().rotated(Vector3.UP, PI * 0.5))
	var side := eb.x if eb.x.dot(hydrant - engine_pos) >= 0.0 else -eb.x
	side = side.slide(Vector3.UP).normalized()
	var intake := engine_pos + side * 1.31 - eb.z.normalized() * 0.75 + Vector3.UP * 0.82   # side pump panel, aft of the cab
	var to_engine := (intake - hydrant).slide(Vector3.UP).normalized()
	var outlet := Vector3(hydrant.x, _ground(hydrant.x, hydrant.z) + 0.50, hydrant.z) + to_engine * 0.20

	# Plan view: cubic from the steamer port to the pump panel, with a lazy bow where it fell off the hose bed
	var a := Vector2(outlet.x, outlet.z)
	var d := Vector2(intake.x, intake.z)
	var span := a.distance_to(d)
	var bow := Vector2(-to_engine.z, to_engine.x) * minf(span * 0.06, 1.8)
	var b := a + Vector2(to_engine.x, to_engine.z) * span * 0.35 + bow
	var c := d + Vector2(side.x, side.z) * clampf(span * 0.30, 1.6, 6.0) + bow * 0.4
	var count := clampi(ceili(span / 0.18), 32, 1000)
	var pts := PackedVector3Array()
	for i in range(count + 1):
		var t := float(i) / count
		var p2 := a.bezier_interpolate(b, c, d, t)
		pts.append(Vector3(p2.x, _ground(p2.x, p2.y) + LDH_RADIUS, p2.y))
	var base_y := PackedFloat32Array()
	for p in pts:
		base_y.append(p.y)
	# Both ends hang from their couplings in an S before they touch the ground
	var walked := 0.0
	for i in range(count + 1):
		if i > 0:
			walked += Vector2(pts[i].x - pts[i - 1].x, pts[i].z - pts[i - 1].z).length()
		pts[i].y = lerpf(outlet.y, pts[i].y, smoothstep(0.05, 0.95, walked))
	walked = 0.0
	for i in range(count, -1, -1):
		if i < count:
			walked += Vector2(pts[i].x - pts[i + 1].x, pts[i].z - pts[i + 1].z).length()
		pts[i].y = lerpf(intake.y, pts[i].y, smoothstep(0.10, 1.35, walked))

	# A charged hose bends in long curves: relax the height profile but never below the ground
	for _pass in range(14):
		var prev := pts[0].y
		for i in range(1, count):
			var y := (prev + pts[i].y * 2.0 + pts[i + 1].y) * 0.25
			prev = pts[i].y
			pts[i].y = maxf(y, base_y[i])

	var hose := MeshInstance3D.new()
	hose.name = "LDH_Hose"
	hose.mesh = _tube_mesh(pts, LDH_RADIUS, 10)
	hose.material_override = _plain_material(Color(0.93, 0.68, 0.05), 0.62, 0.0)
	_ldh.add_child(hose)

	# Storz couplings at both ends and every 30 m section
	var metal := _plain_material(Color(0.66, 0.68, 0.70), 0.34, 0.85)
	var marks: Array[int] = [0, count]
	var run := 0.0
	for i in range(1, count):
		run += pts[i].distance_to(pts[i - 1])
		if run >= 30.0:
			run = 0.0
			marks.append(i)
	for i in marks:
		var cyl := CylinderMesh.new()
		cyl.top_radius = LDH_RADIUS * 1.38
		cyl.bottom_radius = LDH_RADIUS * 1.38
		cyl.height = 0.17
		cyl.radial_segments = 14
		var mi := MeshInstance3D.new()
		mi.mesh = cyl
		mi.material_override = metal
		_ldh.add_child(mi)
		var tan := (pts[mini(i + 1, count)] - pts[maxi(i - 1, 0)]).normalized()
		mi.global_transform = Transform3D(Basis(Quaternion(Vector3.UP, tan)), pts[i])


func _plain_material(col: Color, rough: float, metal: float) -> StandardMaterial3D:
	var m := StandardMaterial3D.new()
	m.albedo_color = col
	m.roughness = rough
	m.metallic = metal
	return m


func _tube_mesh(pts: PackedVector3Array, radius: float, sides: int) -> ArrayMesh:
	var verts := PackedVector3Array()
	var norms := PackedVector3Array()
	var idx := PackedInt32Array()
	var n := pts.size()
	var ring := sides + 1
	for i in range(n):
		var tan := (pts[mini(i + 1, n - 1)] - pts[maxi(i - 1, 0)]).normalized()
		var right := tan.cross(Vector3.UP)
		right = right.normalized() if right.length_squared() > 1e-4 else Vector3.RIGHT
		var up := right.cross(tan)
		# Woven jacket: a faint ripple along the length
		var r := radius * (1.0 + 0.018 * sin(float(i) * 2.1))
		for s in range(ring):
			var ang := TAU * float(s) / sides
			var nv := right * cos(ang) + up * sin(ang)
			verts.append(pts[i] + nv * r)
			norms.append(nv)
	for i in range(n - 1):
		for s in range(sides):
			var q := i * ring + s
			idx.append_array(PackedInt32Array([q, q + 1, q + ring, q + 1, q + ring + 1, q + ring]))
	var arr := []
	arr.resize(Mesh.ARRAY_MAX)
	arr[Mesh.ARRAY_VERTEX] = verts
	arr[Mesh.ARRAY_NORMAL] = norms
	arr[Mesh.ARRAY_INDEX] = idx
	var mesh := ArrayMesh.new()
	mesh.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arr)
	return mesh


# =============================================================================
# TELEMETRY
# =============================================================================

func get_fire_status() -> Dictionary:
	var burning := 0
	var attic := 0
	var attic_hidden := 0
	var hottest := AMBIENT_C
	var total := 0.0
	var smoking := 0
	var hottest_face := AMBIENT_C
	for c in cells:
		hottest = maxf(hottest, float(c["temp_c"]))
		hottest_face = maxf(hottest_face, float(c["surface_temp_c"]))
		smoking += int(float(c["pyrolysis"]) > 0.05 and not bool(c["burning"]))
		total += float(c["intensity"])
		if bool(c["burning"]):
			burning += 1
			if int(c["layer"]) == ATTIC:
				attic += 1
				if not bool(c["open"]):
					attic_hidden += 1
	var knock := 100.0 if _extinguished else (100.0 * (1.0 - total / _peak_intensity) if _peak_intensity > 0.0 else 0.0)
	return {
		"active": _active, "address": _address, "active_cells": burning, "attic_cells": attic,
		"max_temp_c": hottest, "knockdown_pct": clampf(knock, 0.0, 100.0),
		"hydrant_connected": hydrant_connected, "extinguished": _extinguished,
		"flashover": _flashed, "attic_concealed_cells": attic_hidden,
		"room_avg_temp_c": _average_temp(ROOM) if not cells.is_empty() else AMBIENT_C,
		"smoke_layer_m": _smoke_bottom() if not cells.is_empty() else 0.0,
		"water_on": _water_hold > 0.0,
		"nozzle_psi": _last_nozzle_psi if _water_hold > 0.0 else 0.0,
		"stream_reach_m": _last_stream_reach if _water_hold > 0.0 else (HYDRANT_REACH_M if hydrant_connected else TANK_REACH_M),
		"stage": str(_vvdc.get("stage", "INCIPIENT")), "hrr_kw": float(_vvdc.get("hrr_kw", 0.0)),
		"o2_pct": float(_vvdc.get("o2_pct", 20.9)), "co_ppm": float(_vvdc.get("co_ppm", 0.0)),
		"offgassing_cells": smoking, "max_surface_temp_c": hottest_face, "ignition_stage": str(_vvdc.get("ignition_stage", "NONE")),
		"neutral_plane_m": float(_vvdc.get("neutral_plane_m", _ceiling_y - _floor_y)),
		"floor_flux_kw_m2": float(_vvdc.get("floor_flux_kw_m2", 0.0)), "vent_velocity_mps": float(_vvdc.get("vent_velocity_mps", 0.0)),
		"overpressure_pa": float(_vvdc.get("overpressure_pa", 0.0)), "vent_limited": bool(_vvdc.get("vent_limited", false)),
		"temp_upper_c": float(_vvdc.get("temp_upper_c", AMBIENT_C)), "backdraft_primed": bool(_vvdc.get("backdraft_primed", false)),
	}


func get_fire_center() -> Vector3:
	return _frame.origin + Vector3.UP * 1.2


## The burning compartment, for placing people and props inside it. `frame` has its origin on the floor at the middle of the
## compartment; the walls are at +-half.x and +-half.y (local Z). `outer` is the whole facade rectangle in the same frame.
func get_active_compartment_info() -> Dictionary:
	return {
		"active": _active, "extinguished": _extinguished, "frame": _frame, "half": _half, "outer": _outer,
		"floor_y": _floor_y, "ceiling_y": _ceiling_y, "address": _address, "flashover": _flashed,
		"room_avg_temp_c": _average_temp(ROOM) if not cells.is_empty() else AMBIENT_C,
	}


## Footprint records whose centre lies within `radius` of p (horizontally). One pass over the city: not for every frame.
func get_buildings_near(p: Vector3, radius: float) -> Array[Dictionary]:
	var out: Array[Dictionary] = []
	for b in _buildings:
		if absf(float(b["x"]) - p.x) < radius and absf(float(b["z"]) - p.z) < radius:
			out.append(b)
	return out


func get_smoke_neutral_plane_y() -> float:
	if not _active or _extinguished or cells.is_empty():
		return _floor_y + 10.0
	return _floor_y + _smoke_bottom()


func is_pos_in_smoke(world_pos: Vector3) -> bool:
	## True when world_pos lies inside (or just outside a venting doorway of) the active smoke compartment.
	## Vertical neutral-plane clearance is evaluated by PlayerController.update_smoke_exposure() so low-crawling works!
	if not _active or _extinguished or _smoke_fill < 0.08 or cells.is_empty():
		return false
	var local := _frame.affine_inverse() * world_pos
	var pad := 1.4
	if absf(local.x) > _half.x + pad or absf(local.z) > _half.y + pad:
		return false
	var h := maxf(3.2, (_eave_y - _floor_y) + 1.8)
	return local.y >= -0.6 and local.y <= h


func _smoke_bottom() -> float:
	## Height above the floor where the smoke turns thick, down to 0: the higher of the two planes, as the smoke shader draws it.
	if _vvdc.is_empty():
		return _ceiling_y - _floor_y
	return maxf(float(_vvdc["neutral_plane_y"]), float(_vvdc["layer_interface_y"]))


# =============================================================================
# VISUALS
# =============================================================================

func _material(mode: int, shape: int, priority: int) -> ShaderMaterial:
	var m := ShaderMaterial.new()
	m.shader = _shader
	m.render_priority = priority
	m.set_shader_parameter("mode", mode)
	m.set_shader_parameter("shape", shape)
	m.set_shader_parameter("noise_vol", _noise)
	return m


func _build_materials() -> void:
	_shader = load(SHADER_PATH) as Shader
	var fn := FastNoiseLite.new()
	fn.seed = 39
	fn.noise_type = FastNoiseLite.TYPE_SIMPLEX_SMOOTH
	fn.frequency = 0.11
	fn.fractal_type = FastNoiseLite.FRACTAL_FBM
	fn.fractal_octaves = 3
	fn.fractal_gain = 0.48
	var slices := fn.get_seamless_image_3d(40, 40, 40)
	_noise = ImageTexture3D.new()
	_noise.create(slices[0].get_format(), 40, 40, 40, false, slices)

	_room_mat = _material(1, 3, 0)
	_column_mat = _material(1, 2, 1)
	_vent_mat = _material(1, 2, 2)
	_flame_mat = _material(0, 0, 3)
	_steam_mat = _material(2, 1, 4)
	_offgas_mat = _material(1, 1, 1)
	_offgas_mat.set_shader_parameter("turbulence", 0.6)
	_offgas_mat.set_shader_parameter("soft_m", 0.35)
	_flame_mat.set_shader_parameter("energy", FLAME_GAIN_DAY)
	_flame_mat.set_shader_parameter("soft_m", 0.35)
	_column_mat.set_shader_parameter("slots", COLUMN_SLOTS)
	_column_mat.set_shader_parameter("life", COLUMN_LIFE)
	_column_mat.set_shader_parameter("rise", Vector3(3.0, 38.0, 8.0))
	_column_mat.set_shader_parameter("puff_size", Vector3(2.5, 27.0, 0.74))
	_column_mat.set_shader_parameter("opacity", 0.94)
	_column_mat.set_shader_parameter("soft_m", 1.2)
	_column_mat.set_shader_parameter("use_history", true)
	_column_mat.set_shader_parameter("use_vvdc_history", true)
	_vent_mat.set_shader_parameter("smoke_rgb", Vector3(0.044, 0.042, 0.042))
	_room_mat.set_shader_parameter("smoke_rgb", Vector3(0.050, 0.046, 0.044))
	_vent_mat.set_shader_parameter("slots", VENT_SLOTS)
	_vent_mat.set_shader_parameter("life", 5.2)
	_vent_mat.set_shader_parameter("rise", Vector3(1.3, 3.2, 2.2))
	_vent_mat.set_shader_parameter("puff_size", Vector3(0.45, 2.7, 0.7))
	_vent_mat.set_shader_parameter("eject_m", 1.15)
	_vent_mat.set_shader_parameter("opacity", 0.95)
	_vent_mat.set_shader_parameter("soft_m", 0.5)
	_clocked = [_flame_mat, _column_mat, _vent_mat, _room_mat, _steam_mat, _offgas_mat]
	_glowing = [_column_mat, _vent_mat, _room_mat, _steam_mat, _offgas_mat]
	_outdoor = [_column_mat, _vent_mat]
	_layered = [_room_mat, _flame_mat]
	_history.resize(HISTORY)
	_plume_rgba.resize(HISTORY)
	_plume_params.resize(HISTORY)


func _multimesh(nm: String, count: int, mat: Material, mesh: Mesh) -> MultiMeshInstance3D:
	var mm := MultiMesh.new()
	mm.transform_format = MultiMesh.TRANSFORM_3D
	mm.use_custom_data = true
	mm.mesh = mesh
	mm.instance_count = count
	var mmi := MultiMeshInstance3D.new()
	mmi.name = nm
	mmi.multimesh = mm
	mmi.material_override = mat
	_vfx_flags(mmi)
	return mmi


func _vfx_flags(gi: GeometryInstance3D) -> void:
	gi.layers = VFX_LAYER
	gi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	gi.gi_mode = GeometryInstance3D.GI_MODE_DISABLED
	gi.ignore_occlusion_culling = true
	gi.visible = false
	add_child(gi)


func _build_visuals() -> void:
	var card := QuadMesh.new()
	card.size = Vector2.ONE
	card.center_offset = Vector3(0.0, 0.5, 0.0)
	card.subdivide_depth = 6
	var puff := QuadMesh.new()
	puff.size = Vector2.ONE

	_flames = _multimesh("Fire_Flames", FLAME_CAP, _flame_mat, card)
	_column = _multimesh("Fire_SmokeColumn", COLUMN_SLOTS, _column_mat, puff)
	_vent_smoke = _multimesh("Fire_VentSmoke", VENT_SLOTS * VENT_SOURCES, _vent_mat, puff)
	_steam = _multimesh("Fire_Steam", STEAM_CAP, _steam_mat, puff)
	_offgas_mesh = _multimesh("Fire_Pyrolyzate", OFFGAS_CAP, _offgas_mat, puff)
	_offgas_buf.resize(OFFGAS_CAP * 16)
	for i in range(OFFGAS_CAP):
		_offgas_puffs.append({"life": 0.0})
	_flame_buf.resize(FLAME_CAP * 16)
	_steam_buf.resize(STEAM_CAP * 16)
	for i in range(STEAM_CAP):
		_steam_puffs.append({"life": 0.0, "age": 0.0})

	_room_smoke = MeshInstance3D.new()
	_room_smoke.name = "Fire_RoomSmoke"
	_room_smoke.mesh = BoxMesh.new()
	_room_smoke.material_override = _room_mat
	# The full-screen face must survive frustum culling whichever way the camera looks
	_room_smoke.custom_aabb = AABB(Vector3(-1.5, -2.5, -1.5), Vector3(3.0, 5.0, 3.0))
	_vfx_flags(_room_smoke)

	for i in range(3):
		var l := OmniLight3D.new()
		l.name = "Fire_Light_%d" % i
		l.light_color = Color(1.0, 0.34, 0.05) if i == 2 else Color(1.0, 0.38, 0.08)
		l.light_energy = 0.0
		l.light_specular = 0.55
		l.light_volumetric_fog_energy = 1.4                  # the lights themselves are about three times as strong since V15S
		l.omni_attenuation = 1.15
		l.shadow_enabled = false
		l.visible = false
		add_child(l)
		_lights.append(l)

	_build_embers()
	_build_water()
	_build_puddles_and_sparks()


func _dot_material(energy: float, additive: bool) -> StandardMaterial3D:
	var g := Gradient.new()
	g.offsets = PackedFloat32Array([0.0, 0.45, 1.0])
	g.colors = PackedColorArray([Color(1, 1, 1, 1), Color(1, 1, 1, 0.55), Color(1, 1, 1, 0)])
	var tex := GradientTexture2D.new()
	tex.gradient = g
	tex.fill = GradientTexture2D.FILL_RADIAL
	tex.fill_from = Vector2(0.5, 0.5)
	tex.fill_to = Vector2(0.5, 0.0)
	tex.width = 32
	tex.height = 32
	var m := StandardMaterial3D.new()
	m.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	m.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	m.blend_mode = BaseMaterial3D.BLEND_MODE_ADD if additive else BaseMaterial3D.BLEND_MODE_MIX
	m.vertex_color_use_as_albedo = true
	m.albedo_texture = tex
	m.albedo_color = Color(energy, energy, energy)
	m.disable_receive_shadows = true
	return m


func _ramp(offsets: PackedFloat32Array, colors: PackedColorArray) -> GradientTexture1D:
	var g := Gradient.new()
	g.offsets = offsets
	g.colors = colors
	var t := GradientTexture1D.new()
	t.gradient = g
	return t


func _build_embers() -> void:
	var pm := ParticleProcessMaterial.new()
	pm.emission_shape = ParticleProcessMaterial.EMISSION_SHAPE_BOX
	pm.emission_box_extents = Vector3(3.0, 0.4, 2.0)
	pm.direction = Vector3.UP
	pm.spread = 24.0
	pm.initial_velocity_min = 2.2
	pm.initial_velocity_max = 6.0
	pm.gravity = Vector3(0.0, 0.8, 0.0)
	pm.damping_min = 0.3
	pm.damping_max = 0.9
	pm.scale_min = 0.6
	pm.scale_max = 1.6
	pm.turbulence_enabled = true
	pm.turbulence_noise_strength = 2.4
	pm.turbulence_noise_scale = 3.0
	pm.turbulence_influence_min = 0.03
	pm.turbulence_influence_max = 0.10
	pm.color_ramp = _ramp([0.0, 0.4, 0.8, 1.0], [Color(1.0, 0.75, 0.32), Color(1.0, 0.40, 0.07), Color(0.75, 0.12, 0.02, 0.8), Color(0.2, 0.02, 0.0, 0.0)])
	var q := QuadMesh.new()
	q.size = Vector2(0.055, 0.055)
	var m := _dot_material(1.0, true)
	m.albedo_color = Color(EMBER_RADIANCE, EMBER_RADIANCE, EMBER_RADIANCE).linear_to_srgb()     # the material converts it back
	m.billboard_mode = BaseMaterial3D.BILLBOARD_PARTICLES
	q.material = m
	_embers = GPUParticles3D.new()
	_embers.name = "Fire_Embers"
	_embers.amount = 110
	_embers.lifetime = 3.4
	_embers.process_material = pm
	_embers.draw_pass_1 = q
	_embers.visibility_aabb = AABB(Vector3(-16, -3, -16), Vector3(32, 30, 32))
	_embers.emitting = false
	_vfx_flags(_embers)
	_embers.visible = true


# ---------------------------------------------------------------------------- water visuals

const WATER_SHADER := """
shader_type spatial;
render_mode blend_mix, unshaded, cull_disabled, depth_draw_never, shadows_disabled, fog_disabled;
// Nozzle stream: the vertex shader lays three camera-facing ribbons along the ballistic path
uniform sampler3D noise_vol : filter_linear, repeat_enable, hint_default_white;
uniform float clock = 0.0;
uniform vec3 origin;
uniform vec3 velocity = vec3(0.0, 0.0, -20.0);
uniform float t_end = 0.5;
uniform float flow = 1.0;
uniform vec3 sun_dir = vec3(0.3, 0.8, 0.5);
uniform vec3 sun_rgb = vec3(1.0);
uniform vec3 ambient_rgb = vec3(0.4);
uniform vec4 glow_a = vec4(0.0);
varying float metres;
varying flat float ribbon;
varying vec3 world;
void vertex() {
	float t = UV.x * t_end;
	ribbon = UV2.x;
	vec3 p = origin + velocity * t + vec3(0.0, -4.9 * t * t, 0.0);
	vec3 v = velocity + vec3(0.0, -9.8 * t, 0.0);
	metres = length(velocity) * t;
	vec3 side = cross(normalize(v), CAMERA_POSITION_WORLD - p);
	side = side / max(length(side), 0.001);
	float spread = ribbon < 0.5 ? 0.010 : (ribbon < 1.5 ? 0.024 : 0.044);
	float w = (0.038 + metres * spread) * mix(0.85, 1.25, flow);
	world = p + side * UV.y * w;
	POSITION = PROJECTION_MATRIX * VIEW_MATRIX * vec4(world, 1.0);
}
void fragment() {
	float speed = length(velocity);
	float along = metres - clock * speed;
	float n = textureLod(noise_vol, vec3(along * 0.16, UV.y * 0.22 + ribbon * 0.37, clock * 0.5), 0.0).r;
	float f = textureLod(noise_vol, vec3(along * 0.60, UV.y * 0.75, ribbon * 0.21 + clock * 0.9), 0.0).r;
	float edge = 1.0 - smoothstep(0.35, 1.0, abs(UV.y));
	// Solid pressurized rope at nozzle, tearing into bright mist down range
	float broken = smoothstep(1.5, 15.0, metres);
	float body = smoothstep(mix(0.06, 0.38, broken), mix(0.40, 0.68, broken), n * 0.55 + f * 0.55 + (ribbon < 0.5 ? 0.18 : 0.04));
	float density = clamp(0.55 + flow * 0.45, 0.55, 1.30);
	float a = edge * body * density * (ribbon < 0.5 ? 0.96 : (ribbon < 1.5 ? 0.58 : 0.32));
	vec3 view = normalize(CAMERA_POSITION_WORLD - world);
	float back = pow(clamp(dot(-view, sun_dir) * 0.5 + 0.5, 0.0, 1.0), 3.2);
	float glint = pow(clamp(f * 1.5 - 0.22, 0.0, 1.0), 5.5);
	vec3 col = vec3(0.92, 0.96, 1.0) * (ambient_rgb * 1.25 + sun_rgb * (0.65 + 1.10 * back)) + sun_rgb * glint * 2.4;
	vec3 d = world - glow_a.xyz;
	col += vec3(1.0, 0.42, 0.10) * glow_a.w * (0.25 + glint) / (1.0 + dot(d, d) * 0.15);
	ALBEDO = col;
	ALPHA = clamp(a * smoothstep(0.0, 0.25, metres) * smoothstep(1.0, 0.94, UV.x + 0.02), 0.0, 1.0);
}
"""


func _build_water() -> void:
	var sh := Shader.new()
	sh.code = WATER_SHADER
	_water_mat = ShaderMaterial.new()
	_water_mat.shader = sh
	_water_mat.render_priority = 5
	_water_mat.set_shader_parameter("noise_vol", _noise)

	const SEGS := 36
	var verts := PackedVector3Array()
	var uv := PackedVector2Array()
	var uv2 := PackedVector2Array()
	var idx := PackedInt32Array()
	for r in range(3):
		var base := verts.size()
		for i in range(SEGS + 1):
			for s in [-1.0, 1.0]:
				verts.append(Vector3(float(i) / SEGS, s, r))
				uv.append(Vector2(float(i) / SEGS, s))
				uv2.append(Vector2(r, 0.0))
		for i in range(SEGS):
			var q := base + i * 2
			idx.append_array(PackedInt32Array([q, q + 1, q + 2, q + 1, q + 3, q + 2]))
	var arr := []
	arr.resize(Mesh.ARRAY_MAX)
	arr[Mesh.ARRAY_VERTEX] = verts
	arr[Mesh.ARRAY_TEX_UV] = uv
	arr[Mesh.ARRAY_TEX_UV2] = uv2
	arr[Mesh.ARRAY_INDEX] = idx
	var mesh := ArrayMesh.new()
	mesh.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arr)
	_water_mesh = MeshInstance3D.new()
	_water_mesh.name = "Hose_WaterStream"
	_water_mesh.mesh = mesh
	_water_mesh.material_override = _water_mat
	# Placed in the vertex shader, so never cull it by its rest pose
	_water_mesh.custom_aabb = AABB(Vector3(-20000, -2000, -20000), Vector3(40000, 4000, 40000))
	_vfx_flags(_water_mesh)

	_splash_pm = ParticleProcessMaterial.new()
	_splash_pm.emission_shape = ParticleProcessMaterial.EMISSION_SHAPE_SPHERE
	_splash_pm.emission_sphere_radius = 0.16
	_splash_pm.spread = 62.0
	_splash_pm.initial_velocity_min = 1.8
	_splash_pm.initial_velocity_max = 6.5
	_splash_pm.gravity = Vector3(0.0, -9.8, 0.0)
	_splash_pm.scale_min = 0.5
	_splash_pm.scale_max = 1.5
	_splash_pm.color_ramp = _ramp([0.0, 0.7, 1.0], [Color(1, 1, 1, 0.75), Color(1, 1, 1, 0.5), Color(1, 1, 1, 0)])
	var q := QuadMesh.new()
	q.size = Vector2(0.022, 0.11)
	var m := _dot_material(0.8, false)
	m.billboard_mode = BaseMaterial3D.BILLBOARD_DISABLED
	m.cull_mode = BaseMaterial3D.CULL_DISABLED
	q.material = m
	_splash = GPUParticles3D.new()
	_splash.name = "Hose_Splash"
	_splash.amount = 130
	_splash.lifetime = 0.55
	_splash.process_material = _splash_pm
	_splash.draw_pass_1 = q
	_splash.transform_align = GPUParticles3D.TRANSFORM_ALIGN_Z_BILLBOARD_Y_TO_VELOCITY
	_splash.visibility_aabb = AABB(Vector3(-4, -4, -4), Vector3(8, 8, 8))
	_splash.emitting = false
	_vfx_flags(_splash)
	_splash.visible = true


# ---------------------------------------------------------------------------- wet patches and arcing wires

const PUDDLE_SHADER := """
shader_type spatial;
render_mode blend_mix, cull_disabled, depth_draw_never;
// Wet patch: dark, near-mirror film that ripples under the stream. On walls it sends runs downward
// INSTANCE_CUSTOM = seed, age 0..1, 1 on walls, 1 while the stream is landing on it
uniform sampler3D noise_vol : filter_linear, repeat_enable, hint_default_white;
varying flat vec4 v_data;
void vertex() {
	v_data = INSTANCE_CUSTOM;
}
void fragment() {
	vec2 q = UV * 2.0 - 1.0;
	float seed = v_data.x;
	float n = texture(noise_vol, vec3(q * 0.34 + seed, seed * 0.37)).r;
	float r = length(q);
	float film = 1.0 - smoothstep(0.55, 0.85, r + (n - 0.5) * 1.1);
	if (v_data.z > 0.5) {
		// Splat in the upper half, runs below it that lengthen with age
		float core = length((q + vec2(0.0, 0.35)) * vec2(1.25, 1.6));
		float splat = 1.0 - smoothstep(0.55, 0.85, core + (n - 0.5) * 1.1);
		float lane = texture(noise_vol, vec3(q.x * 1.5 + seed, seed, q.y * 0.06)).r;
		float drop = mix(0.15, 0.95, clamp(v_data.y * 5.0 + 0.25, 0.0, 1.0)) * (0.55 + 0.9 * (lane - 0.4));
		float run = smoothstep(0.50, 0.60, lane) * smoothstep(-0.45, -0.25, q.y) * (1.0 - smoothstep(drop - 0.12, drop, q.y));
		film = max(splat, run * (1.0 - smoothstep(0.55, 0.85, abs(q.x))));
	}
	film *= smoothstep(1.0, 0.86, max(abs(q.x), abs(q.y))) * (1.0 - smoothstep(0.35, 1.0, v_data.y));
	if (film < 0.004) {
		discard;
	}
	float calm = 1.0 - v_data.w;
	vec2 slope = vec2(texture(noise_vol, vec3(q * 0.9, TIME * 0.25)).r, texture(noise_vol, vec3(q.yx * 0.9 + 0.5, TIME * 0.25)).r) - 0.5;
	slope = slope * mix(0.55, 0.06, calm) + normalize(q + 1e-4) * sin(r * 26.0 - TIME * 17.0) * 0.10 * v_data.w * (1.0 - r);
	NORMAL = normalize(NORMAL + TANGENT * slope.x + BINORMAL * slope.y);
	ALBEDO = vec3(0.016, 0.020, 0.024);
	ROUGHNESS = 0.05;
	SPECULAR = 0.65;
	ALPHA = clamp(film * 0.58, 0.0, 1.0);
}
"""

const SPARK_SHADER := """
shader_type spatial;
render_mode blend_add, unshaded, cull_disabled, depth_draw_never, shadows_disabled, fog_disabled;
// One card per spark, stretched along its path on screen. INSTANCE_CUSTOM.xyz = velocity
// Instance scale: x = width in metres, y = 1 + brightness, z = 1 + tint (0 amber, 1 cyan-white)
varying flat vec2 v_look;
void vertex() {
	float width = length(MODEL_MATRIX[0].xyz);
	v_look = vec2(length(MODEL_MATRIX[1].xyz), length(MODEL_MATRIX[2].xyz)) - 1.0;
	vec3 c = (VIEW_MATRIX * vec4(MODEL_MATRIX[3].xyz, 1.0)).xyz;
	vec3 v = mat3(VIEW_MATRIX) * INSTANCE_CUSTOM.xyz;
	vec2 along = normalize(v.xy + vec2(0.0, 1e-4));
	c += v * 0.022 * VERTEX.y;
	c.xy += along * VERTEX.y * width + vec2(along.y, -along.x) * VERTEX.x * width;
	POSITION = PROJECTION_MATRIX * vec4(c, 1.0);
}
void fragment() {
	float f = max(1.0 - length(UV * 2.0 - 1.0), 0.0);
	ALBEDO = mix(vec3(1.0, 0.50, 0.12), vec3(0.62, 0.90, 1.0), clamp(v_look.y, 0.0, 1.0)) * v_look.x;
	ALPHA = f * f;
}
"""


func _code_material(code: String, priority: int) -> ShaderMaterial:
	var sh := Shader.new()
	sh.code = code
	var m := ShaderMaterial.new()
	m.shader = sh
	m.render_priority = priority
	return m


func _build_puddles_and_sparks() -> void:
	var card := QuadMesh.new()
	card.size = Vector2.ONE
	_puddle_mat = _code_material(PUDDLE_SHADER, -1)
	_puddle_mat.set_shader_parameter("noise_vol", _noise)
	_puddle_mesh = _multimesh("Hose_WetPatches", PUDDLE_CAP, _puddle_mat, card)
	_puddle_buf.resize(PUDDLE_CAP * 16)
	for i in range(PUDDLE_CAP):
		_puddles.append({"life": 0.0})
	_spark_mesh = _multimesh("Fire_ArcSparks", SPARK_CAP, _code_material(SPARK_SHADER, 6), card)
	_spark_buf.resize(SPARK_CAP * 16)
	for i in range(SPARK_CAP):
		_sparks.append({"life": 0.0})


func _update_puddles(delta: float) -> void:
	var n := 0
	var box := AABB()
	for p in _puddles:
		if float(p["life"]) <= 0.0:
			continue
		p["age"] = float(p["age"]) + delta
		p["fed"] = move_toward(float(p["fed"]), 0.0, delta * 3.0)
		if float(p["age"]) >= float(p["life"]) or _surface_gone(p["on"]):
			p["life"] = 0.0
			continue
		var z: Vector3 = p["normal"]
		var wall := bool(p["wall"])
		var y := Vector3.UP.slide(z).normalized() if wall and absf(z.y) < 0.98 else z.cross(Vector3.RIGHT.rotated(Vector3.UP, float(p["turn"]))).normalized()
		var x := y.cross(z)
		var size := float(p["r"]) * 2.0
		# Wall cards hang lower, so the splat in their upper half sits on the strike point
		var pos: Vector3 = (p["pos"] as Vector3) + z * (0.014 + 0.0006 * float(n)) - (y * size * 0.175 if wall else Vector3.ZERO)
		_write_instance(_puddle_buf, n, Basis(x * size, y * size, z), pos, Color(p["seed"], float(p["age"]) / float(p["life"]), 1.0 if wall else 0.0, p["fed"]))
		var around := AABB(pos - Vector3.ONE * size, Vector3.ONE * size * 2.0)
		box = around if n == 0 else box.merge(around)
		n += 1
	_puddle_mesh.visible = n > 0
	if n > 0:
		_puddle_mesh.multimesh.visible_instance_count = n
		_puddle_mesh.multimesh.buffer = _puddle_buf
		_puddle_mesh.custom_aabb = box


func _surface_gone(on: Variant) -> bool:
	## True once the board or building part a patch sits on has been broken or removed.
	if not on is WeakRef:
		return false
	var body := (on as WeakRef).get_ref() as StaticBody3D
	if body == null:
		return true
	if not body.has_meta("destructible_id") or body.get_child_count() == 0:
		return false
	var shape := body.get_child(0) as CollisionShape3D
	return shape != null and shape.disabled


func _write_instance(buf: PackedFloat32Array, n: int, b: Basis, p: Vector3, custom: Color) -> void:
	var o := n * 16
	for row in range(3):
		buf[o + row * 4] = b.x[row]
		buf[o + row * 4 + 1] = b.y[row]
		buf[o + row * 4 + 2] = b.z[row]
		buf[o + row * 4 + 3] = p[row]
	for k in range(4):
		buf[o + 12 + k] = custom[k]


func _build_fixtures() -> void:
	## Ceiling lights and wall outlets that will short out once the room is hot enough.
	_fixtures.clear()
	for k in range(FIXTURES):
		var local: Vector3
		var out: Vector3
		if k < 3:
			local = Vector3(_rng.randf_range(-0.75, 0.75) * _half.x, _ceiling_y - _floor_y - 0.10, _rng.randf_range(-0.75, 0.75) * _half.y)
			out = Vector3.DOWN
		else:
			var side := 1.0 if _rng.randf() > 0.5 else -1.0
			var high := 0.40 if _rng.randf() > 0.5 else 1.20          # outlet or switch
			if k % 2 == 0:
				local = Vector3(side * (_half.x - 0.30), high, _rng.randf_range(-0.8, 0.8) * _half.y)
				out = Vector3(-side, 0.0, 0.0)
			else:
				local = Vector3(_rng.randf_range(-0.8, 0.8) * _half.x, high, side * (_half.y - 0.30))
				out = Vector3(0.0, 0.0, -side)
		var pos := _frame * local
		_fixtures.append({"pos": pos, "out": _frame.basis * out, "cell": _cell_at(pos, 0.5), "left": _rng.randi_range(3, 6), "wait": 0.0})


func _spark_burst(f: Dictionary) -> void:
	var out: Vector3 = f["out"]
	var at: Vector3 = f["pos"]
	_arc_flash = 1.0
	# The flash itself is a card too, so no light is added
	_add_spark(at + out * 0.05, Vector3.ZERO, 0.11, 0.42, 1.0)
	for _i in range(_rng.randi_range(12, 20)):
		var v := out * _rng.randf_range(0.8, 3.2) + Vector3(_rng.randf_range(-1.8, 1.8), _rng.randf_range(-0.6, 1.9), _rng.randf_range(-1.8, 1.8))
		_add_spark(at + out * 0.04, v, _rng.randf_range(0.35, 0.95), _rng.randf_range(0.008, 0.016), 1.0 if _rng.randf() < 0.6 else 0.0)


func _add_spark(pos: Vector3, vel: Vector3, life: float, width: float, tint: float) -> void:
	_sparks[_spark_next] = {"pos": pos, "vel": vel, "age": 0.0, "life": life, "width": width, "tint": tint}
	_spark_next = (_spark_next + 1) % SPARK_CAP


func _update_sparks(delta: float) -> void:
	_arc_flash = move_toward(_arc_flash, 0.0, delta * 5.0)
	if not _fixtures.is_empty() and _camera_position().distance_to(_frame.origin) < SPARK_RANGE:
		for f in _fixtures:
			f["wait"] = float(f["wait"]) - delta
			if int(f["left"]) <= 0 or float(f["wait"]) > 0.0 or int(f["cell"]) < 0:
				continue
			var c := cells[f["cell"]]
			if float(c["temp_c"]) < SPARK_TRIGGER_C or float(c["wetness"]) > 0.5:
				continue
			f["left"] = int(f["left"]) - 1                    # then the breaker trips or the wire burns through
			f["wait"] = _rng.randf_range(0.12, 0.35) if _rng.randf() < 0.4 else _rng.randf_range(1.5, 6.0)
			_spark_burst(f)
	var n := 0
	for p in _sparks:
		if float(p["life"]) <= 0.0:
			continue
		p["age"] = float(p["age"]) + delta
		var a := float(p["age"]) / float(p["life"])
		if a >= 1.0:
			p["life"] = 0.0
			continue
		var vel: Vector3 = p["vel"]
		var pos: Vector3 = p["pos"]
		if vel != Vector3.ZERO:
			vel = vel * exp(-delta * 0.6) + Vector3.DOWN * GRAVITY * delta
			pos += vel * delta
			if pos.y < _floor_y + 0.015 and vel.y < 0.0:
				pos.y = _floor_y + 0.015
				vel = Vector3(vel.x * 0.6, -vel.y * 0.35, vel.z * 0.6)
			p["vel"] = vel
			p["pos"] = pos
		# Cyan-white when thrown, amber as it cools
		var flash := vel == Vector3.ZERO
		var tint := float(p["tint"]) * (1.0 if flash else 1.0 - smoothstep(0.2, 0.75, a))
		var bright := (2.2 if flash else 6.0) * (1.0 - a * a)
		_write_instance(_spark_buf, n, Basis.from_scale(Vector3(p["width"], 1.0 + bright, 1.0 + tint)), pos, Color(vel.x, vel.y, vel.z, 1.0))
		n += 1
	_spark_mesh.visible = n > 0
	if n > 0:
		_spark_mesh.multimesh.visible_instance_count = n
		_spark_mesh.multimesh.buffer = _spark_buf
		_spark_mesh.custom_aabb = AABB(_frame.origin - Vector3(12.0, 2.0, 12.0), Vector3(24.0, 9.0, 24.0))


# ---------------------------------------------------------------------------- per-frame

func _process(delta: float) -> void:
	if _shader == null:
		return
	_clock += delta
	_env_tick += delta
	if _env_tick >= 0.5:
		_env_tick = 0.0
		_update_environment()

	if not cells.is_empty():
		_sim_accum = minf(_sim_accum + delta, SIM_STEP * MAX_STEPS_PER_FRAME)
		while _sim_accum >= SIM_STEP:
			_sim_accum -= SIM_STEP
			_step_fire(SIM_STEP)
		_step_zone(minf(delta, 0.25))
	_step_history(delta)

	if _water_hold > 0.0:
		_water_hold -= delta
		if _water_hold <= 0.0:
			_last_nozzle_psi = 0.0
			_water_mesh.visible = false
			_splash.emitting = false
	if _water_hold <= 0.0:
		_steam_rate = move_toward(_steam_rate, 0.0, delta * 1.6)

	if hydrant_connected and _engine_node != null and is_instance_valid(_engine_node) \
			and _engine_node.global_position.distance_to(_engine_anchor) > ENGINE_MOVE_LIMIT_M:
		disconnect_hydrant()                                  # driving off pulls the supply line apart
		hydrant_supply_lost.emit()

	_visual_tick += delta
	if _visual_tick >= 0.05:
		_update_puddles(_visual_tick)
		_visual_tick = 0.0
		_update_fire_visuals()
	_update_steam(delta)
	_feed_plume(delta)
	_update_offgas(delta)
	_update_sparks(delta)
	_advance_flicker(delta)
	_update_lights()
	_push_clock()
	_update_audio(delta)


func _push_clock() -> void:
	for m in _clocked:
		m.set_shader_parameter("clock", _clock)


func _step_history(dt: float) -> void:
	## The tall column over a hole in the roof remembers how hard, and in what colour, it was smoking when each puff left.
	## It grows from the hole up, turns white from the hole up once water is on, and drifts away after knockdown.
	if cells.is_empty() or _vvdc.is_empty():
		return
	_sample_plume()
	_history_accum += dt
	var gap := COLUMN_LIFE / float(HISTORY - 1)
	while _history_accum >= gap:
		_history_accum -= gap
		for i in range(HISTORY - 1, 0, -1):
			_history[i] = _history[i - 1]
			_plume_rgba[i] = _plume_rgba[i - 1]
			_plume_params[i] = _plume_params[i - 1]


func _sample_plume() -> void:
	## Only what leaves through a hole in the roof. Its puffs fade in over 1.7 s, by when they are 6 - 12 m up: over an intact
	## roof that was a cloud hanging in clear air. Soffits, windows and doors are the smoke rig's.
	var attic := float(_vvdc["attic_smoke_density"]) * smoothstep(0.2, 2.5, float(_vvdc["eave_velocity_mps"]))
	var room := float(_vvdc["density"]) * float(_vvdc["volume"]) * smoothstep(0.1, 3.5, float(_vvdc["velocity_mps"]))
	var stage_s := str(_vvdc.get("stage", ""))
	var now := clampf(0.75 * attic + 0.85 * room, 0.0, 1.0)
	if stage_s in ["VENT_LIMITED_PUMPING", "FLASHOVER", "BACKDRAFT_BLAST", "RAPID_GROWTH"]:
		now = maxf(now, 0.85)
	_history[0] = pow(now, 0.55) * smoothstep(0.05, 0.8, _roof_hole_m2()) if now > 0.004 else 0.0
	var a: Color = _vvdc["attic_color_rgb"]
	var r: Color = _vvdc["color_rgb"]
	var c := a.lerp(r, room / maxf(room + attic, 0.001))
	if stage_s in ["VENT_LIMITED_PUMPING", "FLASHOVER", "BACKDRAFT_BLAST"]:
		c = c.lerp(Color(0.032, 0.030, 0.030), 0.85)
	elif stage_s == "ATTIC_PUSH":
		c = c.lerp(Color(0.28, 0.17, 0.09), 0.72)
	elif stage_s == "WATER_STEAM_SHIFT":
		c = c.lerp(Color(0.94, 0.96, 0.98), 0.82)
	_plume_rgba[0] = Vector4(c.r, c.g, c.b, 1.0)
	_plume_params[0] = Vector4(smoothstep(0.10, 0.60, float(_vvdc["steam_fraction"])), float(_vvdc["turbulence"]), 0.0, 0.0)


func _fill_plume() -> void:
	_history_accum = 0.0
	_sample_plume()
	_history.fill(_history[0])
	_plume_rgba.fill(_plume_rgba[0])
	_plume_params.fill(_plume_params[0])


func _camera_position() -> Vector3:
	var cam := get_viewport().get_camera_3d() if is_inside_tree() else null
	return cam.global_position if cam != null else _frame.origin


func _place_room_volume() -> void:
	var h := _ceiling_y - _floor_y
	var centre := _frame.translated_local(Vector3(0.0, h * 0.5, 0.0))
	var half := Vector3(_half.x - 0.05, h * 0.5, _half.y - 0.05)
	_room_smoke.global_transform = Transform3D(centre.basis.scaled_local(half * 2.0), centre.origin)
	var inv := Projection(centre.affine_inverse())
	for m: ShaderMaterial in [_room_mat, _flame_mat]:
		m.set_shader_parameter("room_from_world", inv)
		m.set_shader_parameter("room_half", half)
	_column.global_transform = Transform3D(Basis.IDENTITY, _breach)
	_column.custom_aabb = AABB(Vector3(-650, -30, -650), Vector3(1300, 300, 1300))
	for i in range(COLUMN_SLOTS):
		_column.multimesh.set_instance_transform(i, Transform3D.IDENTITY)
		_column.multimesh.set_instance_custom_data(i, Color(i, 0.0, 1.0, 1.0))
	_flames.global_transform = Transform3D(Basis.IDENTITY, _frame.origin)
	_flames.custom_aabb = AABB(Vector3(-20, -3, -20), Vector3(40, 24, 40))
	_vent_smoke.global_transform = Transform3D(Basis.IDENTITY, _frame.origin)
	_vent_smoke.custom_aabb = AABB(Vector3(-60, -5, -60), Vector3(120, 50, 120))
	_embers.global_position = _breach + Vector3.DOWN * 0.3


func _stand_column(at: Vector3) -> void:
	## Puts the column into the first hole and leaves it there: moving the anchor would move the smoke already in the air.
	if _column_set or _column == null:
		return
	_column_set = true
	_column.global_position = Vector3(at.x, minf(at.y, _roof_y_at(at)) - 0.05, at.z)
	_embers.global_position = _column.global_position + Vector3.DOWN * 0.25


func _update_environment() -> void:
	if _shader == null:
		return
	var night := 0.0
	var sun_dir := Vector3(0.35, 0.8, 0.45)
	var sun := Vector3(0.9, 0.86, 0.8)
	var ambient := Vector3(0.42, 0.48, 0.56)
	var haze := Vector3(0.62, 0.74, 0.88)
	var haze_d := 0.00004
	if weather_ctrl != null:
		night = weather_ctrl.night_factor
		# wind_dir_deg is where the wind comes FROM; +X is east and -Z is north
		var a := deg_to_rad(weather_ctrl.wind_dir_deg + 180.0)
		_wind = Vector3(sin(a), 0.0, -cos(a)) * clampf(weather_ctrl.wind_speed_mph, 1.0, 32.0) * 0.44704
		if weather_ctrl.sun_light != null:
			var s := weather_ctrl.sun_light
			sun_dir = s.global_basis.z if s.is_inside_tree() else s.basis.z
			var c := s.light_color.srgb_to_linear()
			sun = Vector3(c.r, c.g, c.b) * s.light_energy * 0.34
		if weather_ctrl.moon_light != null and night > 0.5:
			sun_dir = weather_ctrl.moon_light.basis.z
			sun = Vector3(0.28, 0.42, 0.90) * weather_ctrl.moon_light.light_energy * 0.10
		var grey := clampf((weather_ctrl.cloud_cover - 0.3) / 0.7, 0.0, 1.0)
		ambient = Vector3(0.42, 0.50, 0.62).lerp(Vector3(0.44, 0.47, 0.50), grey).lerp(Vector3(0.016, 0.022, 0.036), night)
		if weather_ctrl.env != null:
			var f := weather_ctrl.env.fog_light_color.srgb_to_linear()
			haze = Vector3(f.r, f.g, f.b)
			haze_d = weather_ctrl.env.fog_density
	if blast_plume != null and blast_plume.ember_mat != null:
		blast_plume.ember_mat.set_shader_parameter("wind", _wind)
	for m in _clocked:
		m.set_shader_parameter("wind", _wind)
		m.set_shader_parameter("sun_dir", sun_dir)
		m.set_shader_parameter("sun_rgb", sun)
		m.set_shader_parameter("ambient_rgb", ambient)
		m.set_shader_parameter("haze_rgb", haze)
		m.set_shader_parameter("haze_density", haze_d)
	_night = night
	_sun_dir = sun_dir
	_column_mat.set_shader_parameter("smoke_rgb", Vector3(0.044, 0.042, 0.042))
	(_embers.process_material as ParticleProcessMaterial).gravity = _wind * 0.35 + Vector3(0.0, 0.8, 0.0)
	var drop := ambient * 0.9 + sun * 0.55
	((_splash.draw_pass_1 as QuadMesh).material as StandardMaterial3D).albedo_color = Color(drop.x, drop.y, drop.z).linear_to_srgb()


func _flame(n: int, pos: Vector3, w: float, h: float, seed: float, strength: float, lean: Vector3) -> int:
	if n >= FLAME_CAP or strength < 0.02:
		return n
	var o := n * 16
	var p := pos - _flames.position
	_flame_buf[o] = w; _flame_buf[o + 1] = 0.0; _flame_buf[o + 2] = 0.0; _flame_buf[o + 3] = p.x
	_flame_buf[o + 4] = 0.0; _flame_buf[o + 5] = h; _flame_buf[o + 6] = 0.0; _flame_buf[o + 7] = p.y
	_flame_buf[o + 8] = 0.0; _flame_buf[o + 9] = 0.0; _flame_buf[o + 10] = w; _flame_buf[o + 11] = p.z
	_flame_buf[o + 12] = seed; _flame_buf[o + 13] = strength; _flame_buf[o + 14] = lean.x; _flame_buf[o + 15] = lean.z
	return n + 1


func _indoors(p: Vector3, w: float) -> Vector3:
	## Shifts a card's centre so that it cannot poke through the walls whichever way it faces.
	var l := _frame.affine_inverse() * p
	var mx := maxf(_half.x - w * 0.5 - 0.1, 0.0)
	var mz := maxf(_half.y - w * 0.5 - 0.1, 0.0)
	return _frame * Vector3(clampf(l.x, -mx, mx), l.y, clampf(l.z, -mz, mz))


func _update_fire_visuals() -> void:
	if cells.is_empty():
		_flames.visible = false
		_column.visible = false
		_vent_smoke.visible = false
		_room_smoke.visible = false
		_embers.emitting = false
		return
	var dist := _camera_position().distance_to(_frame.origin)
	var cw := _half.x * 2.0 / NX
	var cd := _half.y * 2.0 / NZ
	var room_h := _ceiling_y - _floor_y
	var n := 0
	# Stage 2: hot, rich smoke with air in it burns along the ceiling by itself, over cells that are not alight as well
	var rollover := zone_dynamics.rollover
	var seat := _cell_local(_seat % NX, _seat / NX)

	for i in range(cells.size()):
		var c := cells[i]
		var inten := float(c["intensity"])
		if rollover > 0.05 and int(c["layer"]) == ROOM and inten <= 0.15:
			# Tongues roll outwards from the seat of the fire through the smoke
			var run := _cell_local(i % NX, i / NX).distance_to(seat)
			var tongue := rollover * smoothstep(-0.35, 0.75, sin(run * 1.5 - _draught_phase * 3.4 + float(i) * 0.9) + 1.1 * (rollover - 0.5))
			var up: Vector3 = c["pos"]
			up.y = _ceiling_y - 0.75
			n = _flame(n, _indoors(up, cw * 1.4), cw * 1.4, 0.95, float(i) * 2.9 + 3.0, FLOATING + tongue if tongue > 0.05 else 0.0, Vector3.ZERO)
		if inten < 0.02:
			continue
		var base: Vector3 = c["pos"]
		if int(c["layer"]) == ROOM:
			base.y = _floor_y
			for j in range(2):
				var s := float(i) * 1.37 + float(j) * 7.9
				var off := _frame.basis * Vector3(sin(s * 3.1) * cw * 0.32, 0.0, cos(s * 2.3) * cd * 0.32)
				var h := minf((0.75 + 2.0 * inten) * (0.85 + 0.3 * sin(s)), room_h + 0.15)
				var w := lerpf(0.8, cw * 1.05, inten)
				n = _flame(n, _indoors(base + off, w), w, h, s, inten, Vector3.ZERO)
			if inten > 0.45 or (rollover > 0.05 and inten > 0.15):
				# Rollover: fire running along under the ceiling
				base.y = _ceiling_y - 0.75
				n = _flame(n, _indoors(base, cw * 1.4), cw * 1.4, 0.95, float(i) * 2.9 + 3.0,
					FLOATING + clampf(maxf((inten - 0.3) * 1.2, rollover), 0.05, 1.0), Vector3.ZERO)
		else:
			base.y = _ceiling_y + 0.02
			for j in range(2):
				var s := float(i) * 2.17 + float(j) * 5.3
				var off := _frame.basis * Vector3(sin(s * 3.7) * cw * 0.3, 0.0, cos(s * 1.9) * cd * 0.3)
				# Flames stay under the shingles until the roof is open
				var at := _indoors(base + off, cw)
				var room_up := _roof_y_at(at) - base.y - 0.10 if _roof_hole_m2() < 0.05 else 1.45
				if room_up > 0.25:
					n = _flame(n, at, lerpf(0.75, cw * 1.15, inten), minf(0.65 + 1.05 * inten, minf(room_up, 1.45)), s, inten, Vector3.ZERO)
			# When ceiling drywall is pulled below a burning attic bay, lick blazing flames right through the exposed joists!
			if bool(c["open"]) and inten > 0.12:
				var lick_p := base
				lick_p.y = _ceiling_y - 0.42
				n = _flame(n, _indoors(lick_p, cw * 1.25), cw * 1.25, 1.05, float(i) * 4.7 + 1.1, FLOATING + minf(inten * 1.15, 1.0), Vector3.ZERO)

	var roar := _roar * rollover * (1.0 - smoothstep(0.10, 0.40, zone_dynamics.steam_fraction))
	for vi in range(_vents.size()):
		var v := _vents[vi]
		var e := _vent_flame(v)
		if e < 0.05:
			continue
		e = minf(e + maxf(_flash_surge * 0.35, _bd_surge * 0.6), 1.25)
		var out: Vector3 = v["out"]
		# Flames leave through the upper part of a doorway; air comes in below
		var root := (v["pos"] as Vector3) + out * 0.22 + Vector3.UP * (float(v["h"]) * 0.5 - 1.0)
		for j in range(3):
			var s := float(vi) * 4.1 + float(j) * 2.7
			var across := out.cross(Vector3.UP) * (float(j) - 1.0) * 0.34
			n = _flame(n, root + across, 1.15 + 0.35 * e,
				(1.7 + 1.5 * e) * (1.0 - 0.13 * absf(j - 1.0)) * (1.0 + 0.40 * roar), s, minf(e, 1.0), out * (0.65 + 0.55 * e + 0.5 * roar))

	var eave_fire := _eave_flame()
	if eave_fire > 0.05:
		for ei in range(mini(_eaves.size(), 8)):
			var ev := _eaves[ei]
			var out: Vector3 = ev["out"]
			var across := out.cross(Vector3.UP)
			var wide := minf(float(ev["w"]), 6.5)
			for j in range(EAVE_CARDS):
				var s := float(ei) * 5.3 + float(j) * 3.1
				# Tongues run along the soffit and never stand still
				var lick := eave_fire * (0.62 + 0.38 * sin(_draught_phase * 2.3 + s * 1.7) * sin(_draught_phase * 1.1 + s))
				var p := (ev["pos"] as Vector3) + out * 0.16 + across * ((float(j) + 0.5) / EAVE_CARDS - 0.5 + 0.06 * sin(_draught_phase * 0.9 + s)) * wide
				n = _flame(n, p, clampf(wide / EAVE_CARDS * 1.1, 0.7, 2.2), 0.8 + 1.3 * lick, s, FLOATING + lick, out * (0.35 + 0.3 * lick))

	if _roof_open > 0.02:
		var along := _frame.basis.x if _half.x >= _half.y else _frame.basis.z
		var attic := _average_intensity(ATTIC)
		for j in range(6):
			var f := (float(j) - 2.5) / 2.5
			var p := _breach + along * f * (0.35 + 0.9 * _roof_open)
			p.y = _roof_y_at(p) - 0.35
			n = _flame(n, p, 1.5, 2.9 * (1.0 - 0.35 * absf(f)), float(j) * 3.3, _roof_open * attic, Vector3.ZERO)

	_flames.multimesh.visible_instance_count = n
	_flames.visible = n > 0 and dist < FLAME_RANGE
	if n > 0:
		_flames.multimesh.buffer = _flame_buf

	# Interior smoke. The ray-marched layer belongs to the rig; this dims flames behind it and feeds the old volume
	var bottom := _smoke_bottom() - room_h * 0.5
	var density := minf(float(_vvdc.get("extinction_m", 0.0)) * 0.37, 2.8) * smoothstep(0.0, 0.15, float(_vvdc.get("volume", 0.0)))
	for m in _layered:
		m.set_shader_parameter("layer_bottom", bottom)
		m.set_shader_parameter("layer_density", density)
	_room_mat.set_shader_parameter("haze_below", 0.11 * _smoke_fill)
	_room_smoke.visible = _legacy_room and _smoke_fill > 0.01 and dist < ROOM_SMOKE_RANGE
	if _legacy_room and not _vvdc.is_empty():
		var tint: Color = _vvdc["color_rgb"]
		for m: ShaderMaterial in [_room_mat, _vent_mat]:
			m.set_shader_parameter("smoke_rgb", Vector3(tint.r, tint.g, tint.b))
			m.set_shader_parameter("steam_fraction", smoothstep(0.10, 0.60, float(_vvdc["steam_fraction"])))
			m.set_shader_parameter("turbulence", _vvdc["turbulence"])
			m.set_shader_parameter("pulse_amp", _vvdc["pulse_amp"])
			m.set_shader_parameter("pulse_phase", _vvdc["pulse_phase"])
			m.set_shader_parameter("pulse_rate", TAU * float(_vvdc["pulse_hz"]))

	# Column
	var any := 0.0
	for h in _history:
		any = maxf(any, h)
	_column.visible = any > 0.003 and _column_set
	_column_mat.set_shader_parameter("history", _history)
	_column_mat.set_shader_parameter("history_rgba", _plume_rgba)
	_column_mat.set_shader_parameter("history_params", _plume_params)
	_update_vent_smoke(dist)

	# Brands are made by the fire and carried by the draught: both have to be there
	var gusts := smoothstep(1.5, 7.0, zone_dynamics.exhaust_velocity_mps)
	var alight := clampf(zone_dynamics.rollover + zone_dynamics.lintel_flame, 0.0, 1.0)
	var carried := alight * clampf(zone_dynamics.hrr_kw / 4500.0, 0.0, 1.0) * (0.35 + 0.65 * gusts)
	carried *= 1.0 - smoothstep(0.10, 0.45, zone_dynamics.steam_fraction)
	var ember_level := maxf(maxf(carried, _bd_surge), _roof_open * _average_intensity(ATTIC))
	_aim_embers()
	_embers.emitting = ember_level > 0.08 and dist < 220.0
	_embers.amount_ratio = clampf(ember_level, 0.1, 1.0)


func _aim_embers() -> void:
	## Out of the hole in the roof if there is one. Under a sound roof they can only leave with the fire, through an opening.
	var outside := _roof_hole_m2() < 0.1 and _last_opened != ""
	if not outside and not _embers_outside:
		return
	var pm := _embers.process_material as ParticleProcessMaterial
	if not outside:
		_embers_outside = false
		pm.emission_box_extents = Vector3(3.0, 0.4, 2.0)
		_embers.global_position = (_column.global_position if _column_set else _breach) + Vector3.DOWN * 0.3
		return
	if not _embers_outside:
		_embers_outside = true
		pm.emission_box_extents = Vector3(0.45, 0.4, 0.45)
	var v := _vent(_last_opened)
	if not v.is_empty():
		_embers.global_position = (v["pos"] as Vector3) + (v["out"] as Vector3) * 0.7 + Vector3.UP * float(v["h"]) * 0.3


func _update_vent_smoke(dist: float) -> void:
	## Billboards at the openings, for WebGL2 only.
	if not _legacy_vents or _vvdc.is_empty():
		_vent_smoke.visible = false
		return
	var src: Array = []
	if _column_set:
		# The tall column only shows some metres up, so these tie it to the hole
		src.append([_column.global_position, Vector3.UP, _history[0], 1.2])
	for v in _vents:
		var e := float(cells[v["cell"]]["intensity"])
		var s := 0.0
		if bool(v["open"]):
			s = clampf(float(_vvdc["density"]) * (0.35 + 0.25 * float(_vvdc["velocity_mps"])) + 0.35 * e, 0.0, 1.0)
		elif float(_vvdc["pulse_amp"]) > 0.05:
			s = 0.35 * float(_vvdc["density"])                   # puffing through the cracks
		src.append([(v["pos"] as Vector3) + Vector3.UP * minf(0.55, float(v["h"]) * 0.5 - 0.15), v["out"], s, 1.0 if bool(v["open"]) else 0.5])
	for ev in _eaves:
		var s := clampf(float(_vvdc["attic_smoke_density"]) * (0.3 + 0.3 * float(_vvdc["eave_velocity_mps"])), 0.0, 0.95)
		src.append([ev["pos"], ev["out"], s, 0.95])
	var mm := _vent_smoke.multimesh
	var shown := 0
	for si in range(mini(src.size(), VENT_SOURCES)):
		if float(src[si][2]) < 0.02:
			continue
		var out: Vector3 = src[si][1]
		var side := Vector3.UP if absf(out.y) < 0.9 else Vector3.BACK
		var xf := Transform3D(Basis(out, side, out.cross(side)), (src[si][0] as Vector3) - _vent_smoke.position)
		for k in range(VENT_SLOTS):
			mm.set_instance_transform(shown, xf)
			mm.set_instance_custom_data(shown, Color(k, float(si) * 0.137, src[si][2], src[si][3]))
			shown += 1
	mm.visible_instance_count = shown
	_vent_smoke.visible = shown > 0 and dist < FLAME_RANGE


func _update_steam(delta: float) -> void:
	var n := 0
	# Newest slot last, so older and larger puffs are drawn behind
	for k in range(STEAM_CAP):
		var p := _steam_puffs[(_steam_next + k) % STEAM_CAP]
		if float(p["life"]) <= 0.0:
			continue
		var age := float(p["age"]) + delta
		p["age"] = age
		var a := age / float(p["life"])
		if a >= 1.0:
			p["life"] = 0.0
			continue
		var vel: Vector3 = p["vel"]
		vel *= exp(-delta * 1.1)
		vel.y += 0.55 * delta
		p["vel"] = vel
		var pos: Vector3 = p["pos"]
		pos += (vel + _wind * 0.35 * a) * delta
		# Indoors the cloud banks under the ceiling unless that bay is open
		var l := _frame.affine_inverse() * pos if not cells.is_empty() else Vector3(1e6, 0, 0)
		if absf(l.x) < _half.x and absf(l.z) < _half.y and pos.y < _ceiling_y and pos.y > _ceiling_y - 0.55:
			pos.y = minf(pos.y, _ceiling_y - 0.35)
			p["vel"] = Vector3(vel.x * 1.02, minf(vel.y, 0.0), vel.z * 1.02)
		p["pos"] = pos
		var r := lerpf(float(p["r0"]), float(p["r1"]), sqrt(a))
		var alpha := smoothstep(0.0, 0.08, a) * (1.0 - smoothstep(0.30, 1.0, a)) * 0.50 * float(p["density"])
		var o := n * 16
		_steam_buf[o] = r; _steam_buf[o + 1] = 0.0; _steam_buf[o + 2] = 0.0; _steam_buf[o + 3] = pos.x
		_steam_buf[o + 4] = 0.0; _steam_buf[o + 5] = r; _steam_buf[o + 6] = 0.0; _steam_buf[o + 7] = pos.y
		_steam_buf[o + 8] = 0.0; _steam_buf[o + 9] = 0.0; _steam_buf[o + 10] = r; _steam_buf[o + 11] = pos.z
		_steam_buf[o + 12] = p["seed"]; _steam_buf[o + 13] = a; _steam_buf[o + 14] = alpha; _steam_buf[o + 15] = 1.0
		n += 1
	_steam.visible = n > 0
	if n > 0:
		_steam.multimesh.visible_instance_count = n
		_steam.multimesh.buffer = _steam_buf
		_steam.custom_aabb = AABB(_impact - Vector3.ONE * 30.0, Vector3.ONE * 60.0)


func _update_offgas(delta: float) -> void:
	## Stage 1 as you see it: tan smoke curling off surfaces with no flame on them, browner as the room grows rich in it.
	if not cells.is_empty() and _camera_position().distance_to(_frame.origin) < OFFGAS_RANGE:
		var sum := 0.0
		for c in cells:
			sum += float(c["pyrolysis"]) * (1.0 - smoothstep(0.05, 0.25, float(c["intensity"])))
		_offgas_debt = minf(_offgas_debt + delta * minf(sum * 1.1, 16.0), 4.0)
		while _offgas_debt >= 1.0:
			_offgas_debt -= 1.0
			var pick := _rng.randf() * sum
			for c in cells:
				pick -= float(c["pyrolysis"]) * (1.0 - smoothstep(0.05, 0.25, float(c["intensity"])))
				if pick <= 0.0 and float(c["pyrolysis"]) > 0.02:
					var at := c["pos"] as Vector3
					at += _frame.basis * Vector3(_rng.randf_range(-0.4, 0.4) * _half.x * 2.0 / NX, 0.0, _rng.randf_range(-0.4, 0.4) * _half.y * 2.0 / NZ)
					at.y = _floor_y + _rng.randf_range(0.25, 1.1) if int(c["layer"]) == ROOM else _ceiling_y + 0.12
					_offgas_puffs[_offgas_next] = {"pos": at, "age": 0.0, "life": _rng.randf_range(2.0, 3.4), "seed": _rng.randf() * 40.0,
						"top": _ceiling_y - 0.25 if int(c["layer"]) == ROOM else _roof_y_at(at) - 0.30,
						"density": 0.20 + 0.45 * float(c["pyrolysis"])}
					_offgas_next = (_offgas_next + 1) % OFFGAS_CAP
					break
		var rich := smoothstep(0.02, 0.12, zone_dynamics.fuel_mass_fraction)
		_offgas_mat.set_shader_parameter("smoke_rgb", Vector3(0.62, 0.53, 0.41).lerp(Vector3(0.075, 0.052, 0.036), rich))
	var n := 0
	for i in range(OFFGAS_CAP):
		var p := _offgas_puffs[(_offgas_next + i) % OFFGAS_CAP]
		if float(p["life"]) <= 0.0:
			continue
		p["age"] = float(p["age"]) + delta
		var a := float(p["age"]) / float(p["life"])
		if a >= 1.0:
			p["life"] = 0.0
			continue
		var pos: Vector3 = p["pos"]
		pos.y = maxf(minf(pos.y + (0.35 + 0.5 * a) * delta, float(p["top"])), minf(pos.y, float(p["top"])))
		p["pos"] = pos
		var size := lerpf(0.10, 0.55, sqrt(a))
		_write_instance(_offgas_buf, n, Basis.from_scale(Vector3.ONE * size), pos,
			Color(float(p["seed"]), a, smoothstep(0.0, 0.15, a) * (1.0 - smoothstep(0.4, 1.0, a)) * float(p["density"]), 1.0))
		n += 1
	_offgas_mesh.visible = n > 0
	if n > 0:
		_offgas_mesh.multimesh.visible_instance_count = n
		_offgas_mesh.multimesh.buffer = _offgas_buf
		_offgas_mesh.custom_aabb = AABB(_frame.origin - Vector3(12.0, 2.0, 12.0), Vector3(24.0, 12.0, 24.0))


func _fire_light(hrr_kw: float, flick: float, presence: float) -> float:
	## 4.5 for a room-and-contents start, 9 for a fully involved room; a flashover or backdraft briefly overdrives it.
	var e := lerpf(LIGHT_MIN, LIGHT_MAX, clampf(sqrt(maxf(hrr_kw, 0.0) / 4500.0), 0.0, 1.0)) * lerpf(0.72, 1.18, clampf(flick - 0.46, 0.0, 0.64) / 0.64)
	e = lerpf(clampf(e, LIGHT_MIN, LIGHT_MAX), LIGHT_FLASHOVER, _flash_surge * _flash_surge)
	return lerpf(e * presence, LIGHT_BACKDRAFT, _bd_surge)


func _update_lights() -> void:
	# A flashover or backdraft takes the cores to 16 for a moment
	var gain := minf(lerpf(FLAME_GAIN_DAY, FLAME_GAIN_NIGHT, _night) * (1.0 + 0.33 * maxf(_flash_surge, _bd_surge)), FLAME_GAIN_MAX)
	_flame_mat.set_shader_parameter("energy", gain)
	blast_plume.puff_mat.set_shader_parameter("energy", gain)
	var ga := Vector4.ZERO
	var gb := Vector4.ZERO
	var room := 0.0
	var attic := 0.0
	if not cells.is_empty():
		room = _average_intensity(ROOM)
		attic = _average_intensity(ATTIC)
	if room + attic < 0.003:
		for l in _lights:
			l.visible = false
	else:
		var flick := _flick
		var hrr := zone_dynamics.hrr_kw
		var arc := _arc_flash * (0.5 + 0.5 * sin(_clock * 83.0))      # a short circuit stutters the room's fire light
		# Light 0 follows the heart of the fire indoors
		var centre := Vector3.ZERO
		var w := 0.0
		for c in cells:
			var e := float(c["intensity"]) * (1.0 if int(c["layer"]) == ROOM else 0.35)
			centre += (c["pos"] as Vector3) * e
			w += e
		centre /= maxf(w, 0.001)
		centre.y = minf(centre.y + 0.5, _ceiling_y - 0.5) if room > 0.004 else _ceiling_y + 0.6
		var heart := clampf(sqrt(room) + attic * 0.35, 0.0, 1.25)
		_lights[0].visible = true
		_lights[0].global_position = centre
		_lights[0].omni_range = 10.0 + 7.0 * heart + 7.0 * _bd_surge
		_lights[0].light_energy = _fire_light(hrr, flick, smoothstep(0.0, 0.03, room + attic))
		if arc > 0.0:
			_lights[0].light_energy = maxf(_lights[0].light_energy, minf(_lights[0].light_energy * (1.0 + 0.30 * arc), LIGHT_MAX))
		_lights[0].light_color = Color(1.0, 0.38, 0.08).lerp(Color(0.62, 0.80, 1.0), 0.35 * arc)
		ga = Vector4(centre.x, centre.y, centre.z, heart * 2.4 * flick)

		# Light 2 sits inside the burning concealed attic void so pulling ceiling floods charred joists & pike pole with molten firelight!
		if _lights.size() >= 3:
			var a_ctr := Vector3.ZERO
			var aw := 0.0
			for c in cells:
				if int(c["layer"]) == ATTIC:
					var ae := float(c["intensity"])
					a_ctr += (c["pos"] as Vector3) * ae
					aw += ae
			if aw > 0.02:
				a_ctr /= aw
				a_ctr.y = _ceiling_y + 0.48
				_lights[2].visible = true
				_lights[2].global_position = a_ctr
				_lights[2].omni_range = 13.0
				_lights[2].light_energy = clampf(lerpf(LIGHT_MIN, LIGHT_MAX, sqrt(attic)) * flick, LIGHT_MIN, LIGHT_MAX) * smoothstep(0.0, 0.03, attic)
			else:
				_lights[2].visible = false

		# Light 1 stands outside the window facing the viewer, or on the burning roof
		var cam := _camera_position()
		var pos := Vector3.ZERO
		var strength := 0.0
		var best := 1e12
		for v in _vents:
			var e := float(cells[v["cell"]]["intensity"])
			var d := cam.distance_squared_to(v["pos"])
			if bool(v["open"]) and e > 0.08 and d < best:
				best = d
				strength = e
				pos = (v["pos"] as Vector3) + (v["out"] as Vector3) * 1.5 + Vector3.UP * 1.1
		if strength <= 0.0 and _roof_open * attic > 0.05:
			strength = _roof_open * attic
			pos = _breach + Vector3.UP * 1.4
		_lights[1].visible = strength > 0.0
		if strength > 0.0:
			if _lights[1].global_position.distance_to(pos) > 40.0:
				_lights[1].global_position = pos
			else:
				_lights[1].global_position = _lights[1].global_position.lerp(pos, 0.12)
			_lights[1].omni_range = 26.0
			_lights[1].light_energy = _fire_light(hrr, 1.56 - flick, smoothstep(0.05, 0.45, strength))
			gb = Vector4(pos.x, pos.y, pos.z, 0.0)
		gb = Vector4(_breach.x, lerpf(_ceiling_y, _breach.y, _roof_open), _breach.z,
			(strength * 1.6 + _roof_open * attic * 2.6) * flick)
	for m in _glowing:
		m.set_shader_parameter("glow_a", ga)
		m.set_shader_parameter("glow_b", gb)
	_water_mat.set_shader_parameter("glow_a", ga)
	# Firelight on the outside smoke is drowned by daylight
	for m in _outdoor:
		m.set_shader_parameter("glow_gain", lerpf(0.28, 0.65, _night))


# =============================================================================
# HEAT ON PEOPLE AND VEHICLES
# =============================================================================

func _physics_process(delta: float) -> void:
	if thermal_driver == null or not is_instance_valid(thermal_driver):
		deliver_thermal_exposure(delta)


## Optional: names the targets outright. Otherwise the siblings of this node are searched for them.
func set_thermal_targets(player: Node, engine9: Node = null, crash: Node = null) -> void:
	_targets = {"player": player, "engine9": engine9, "crash": crash}


func _find_targets(delta: float) -> void:
	_target_wait -= delta
	if _target_wait > 0.0 or get_parent() == null:
		return
	_target_wait = 1.0
	for link: Array in [["player", &"PlayerController"], ["engine9", &"Engine9Controller"], ["crash", &"VehicleCrashPhysics"]]:
		if _target(link[0]) != null:
			continue
		for c in get_parent().get_children():
			var sc := c.get_script() as Script
			if sc != null and sc.get_global_name() == link[1]:
				_targets[link[0]] = c
				break


func _target(key: String) -> Node:
	var n: Variant = _targets.get(key)
	return n as Node if n != null and is_instance_valid(n) else null


## Heat the structure fire puts on a spot: {flux_kwm2, flame_contact, source, source_d}. Walls shade it: indoors you get the
## flames and the hot layer, outdoors only what the openings, the flames in them and holes in the roof let out.
func get_thermal_exposure_at(p: Vector3) -> Dictionary:
	var out := {"flux_kwm2": 0.0, "flame_contact": false, "source": _frame.origin, "source_d": INF}
	if cells.is_empty() or _vvdc.is_empty():
		return out
	var l := _frame.affine_inverse() * p
	var h := _ceiling_y - _floor_y
	var layer_kw := _layer_flux()
	var best := 0.0
	if absf(l.x) < _half.x + 0.05 and absf(l.z) < _half.y + 0.05 and l.y > -0.5 and p.y < _ceiling_y + 0.05:
		# The layer overhead is a hot disc; inside it you are surrounded, and the gas heats you directly too
		var below := maxf(float(_vvdc["layer_interface_y"]) - l.y, 0.0)
		var r2 := _half.x * _half.y * 4.0 / PI
		var q := maxf(layer_kw, 0.0) * r2 / (r2 + below * below)
		if below <= 0.0:
			q += 0.02 * maxf(zone_dynamics.temp_upper_c - 45.0, 0.0)
			out["flame_contact"] = zone_dynamics.rollover > 0.35 and p.y > _ceiling_y - 1.0
		var burning := maxf(_average_intensity(ROOM) * LAYER_CELLS, 0.01)
		for i in range(LAYER_CELLS):
			var e := float(cells[i]["intensity"])
			if e < 0.03:
				continue
			var c: Vector3 = cells[i]["pos"]
			var tall := minf(0.75 + 2.0 * e, h)
			var flat := Vector2(c.x - p.x, c.z - p.z).length()
			var d := maxf(Vector2(flat, l.y - clampf(l.y, 0.0, tall)).length(), 0.5)
			var qc := minf(RADIANT_SHARE * zone_dynamics.hrr_kw * e / burning / (4.0 * PI * d * d), FLAME_KW_M2)
			q += qc
			if qc > best:
				best = qc
				out["source"] = c
			if e > 0.15 and l.y < tall and flat < 0.20 + 0.40 * lerpf(0.8, _half.x * 2.0 / NX, e):
				out["flame_contact"] = true
		out["flux_kwm2"] = q
	else:
		var q := 0.0
		for v in _vents:
			if float(v["frac"]) < 0.05:
				continue
			var at: Vector3 = v["pos"]
			var heat := _vent_heat(v, p, layer_kw)
			var part: float = heat[0]
			out["flame_contact"] = bool(out["flame_contact"]) or bool(heat[1])
			q += part
			if part > best:
				best = part
				out["source"] = at
		# Attic fire through holes in the roof
		var attic_lit := smoothstep(450.0, 650.0, zone_dynamics.attic_temp_c)
		if _roof_hole_m2() > 0.05 and p.y > _eave_y - 1.0 and attic_lit > 0.0:
			var holes: Array = _roof_cuts.map(func(c: Dictionary) -> Vector3: return c["pos"])
			if _roof_open > 0.02:
				holes.append(_breach)
			for hole: Vector3 in holes:
				var d := maxf(hole.distance_to(p), 0.6)
				var part := minf(RADIANT_SHARE * zone_dynamics.attic_hrr_kw / holes.size() / (4.0 * PI * d * d), FLAME_KW_M2) * attic_lit
				q += part
				if part > best:
					best = part
					out["source"] = hole
				if Vector2(hole.x - p.x, hole.z - p.z).length() < 0.8 and p.y < hole.y + 2.2:
					out["flame_contact"] = true
		out["flux_kwm2"] = q
	out["flux_kwm2"] = minf(float(out["flux_kwm2"]), MAX_FLUX_KW_M2)
	out["source_d"] = (out["source"] as Vector3).distance_to(p)
	return out


func _vent_flame(v: Dictionary) -> float:
	## Flame standing in an opening, 0..1, as _update_fire_visuals() draws it.
	if not bool(v["open"]):
		return 0.0
	return clampf(maxf(float(cells[v["cell"]]["intensity"]), zone_dynamics.lintel_flame * float(v["frac"])), 0.0, 1.0)


func _vent_heat(v: Dictionary, p: Vector3, layer_kw: float) -> Array:
	## What one opening sends to a spot outside: [flux kW/m2, flame contact].
	var at: Vector3 = v["pos"]
	var n: Vector3 = v["out"]
	var w := float(v["w"])
	var away := p - at
	var dn := away.dot(n)
	if dn < -0.3:
		return [0.0, false]                                       # round the corner or behind the wall
	var contact := false
	var dist := maxf(away.length(), 0.2)
	var area := w * float(v["h"]) * float(v["frac"])
	var part := maxf(layer_kw, 0.0) * area * maxf(dn / dist, 0.0) / (PI * dist * dist + area)
	var flame := _vent_flame(v)
	if flame > 0.05:
		var reach := 0.65 + 0.55 * flame
		var root := at.y + float(v["h"]) * 0.5 - 1.0
		var tall := 1.7 + 1.5 * flame
		var fd := maxf((p - Vector3(at.x, clampf(p.y, root, root + tall), at.z) - n * reach * 0.5).length(), 0.3)
		var sheet := w * tall * flame
		part += FLAME_KW_M2 * sheet / (PI * fd * fd + sheet)
		contact = flame > 0.15 and dn < reach + 0.35 and absf(away.dot(n.cross(Vector3.UP))) < w * 0.5 + 0.30 and p.y > root - 0.1 and p.y < root + tall
	if zone_dynamics.backdraft_stage == "DEFLAGRATION" and v["id"] == _last_opened:
		var ball := float(_vvdc["fireball_radius_m"])
		if dn > 0.0 and dist < ball:
			return [MAX_FLUX_KW_M2, true]
		part += 180.0 * ball * ball / (ball * ball + dist * dist) * 0.5
	return [part, contact]


func _layer_flux() -> float:
	## What the hot layer gives off, kW/m2, less what skin at 293 K sends back.
	var tk := zone_dynamics.temp_upper_c + 273.15
	var depth := maxf(_ceiling_y - _floor_y - float(_vvdc["layer_interface_y"]), 0.05)
	return (1.0 - exp(-float(_vvdc["extinction_m"]) * depth - 0.15)) * SIGMA_KW * (tk * tk * tk * tk - 7.4e9)


func _exposure_with(p: Vector3, others: Array) -> Dictionary:
	## The structure fire plus every other fire: others = [{pos, hrr_kw, radius_m}], as free-burning point sources.
	var ex := get_thermal_exposure_at(p)
	var q := float(ex["flux_kwm2"])
	var best := q
	for o: Dictionary in others:
		var at: Vector3 = o["pos"]
		var rad := float(o.get("radius_m", 0.9))
		var gap := p.distance_to(at)
		var d := maxf(gap, maxf(rad, 0.6))
		var part := minf(RADIANT_SHARE * float(o["hrr_kw"]) / (4.0 * PI * d * d), FLAME_KW_M2)
		q += part
		if part > best:
			best = part
			ex["source"] = at
			ex["source_d"] = gap
		if Vector2(p.x - at.x, p.z - at.z).length() < rad * 0.75 and p.y > at.y - 1.0 and p.y < at.y + rad * 1.4:
			ex["flame_contact"] = true
	ex["flux_kwm2"] = minf(q, MAX_FLUX_KW_M2)
	return ex


func _worst_exposure(points: PackedVector3Array, others: Array) -> Dictionary:
	var worst: Dictionary = {}
	var contact := false
	for p in points:
		var ex := _exposure_with(p, others)
		contact = contact or bool(ex["flame_contact"])
		if worst.is_empty() or float(ex["flux_kwm2"]) > float(worst["flux_kwm2"]):
			worst = ex
	worst["flame_contact"] = contact                                       # receivers add what touching flame brings
	return worst


func _hull_points(xf: Transform3D, half: Vector2) -> PackedVector3Array:
	## Spots round a vehicle's sides at door and roof height.
	var out := PackedVector3Array()
	for y: float in [0.9, 2.2]:
		for z: float in [-1.0, 0.0, 1.0]:
			for x: float in [-1.0, 1.0]:
				out.append(xf * Vector3(x * half.x, y, z * half.y))
	return out


func _near_fire(p: Vector3, reach: float, others: Array) -> bool:
	if not cells.is_empty() and Vector2(p.x - _frame.origin.x, p.z - _frame.origin.z).length() < reach + _outer.size.length() * 0.5:
		return true
	for o: Dictionary in others:
		if (o["pos"] as Vector3).distance_to(p) < reach:
			return true
	return false


## Works out the heat on the player, Engine 9 and the cars and hands it to them. Runs every physics tick, from
## RadiantHeatExposureEngine when there is one. others: fires besides this structure, [{pos, hrr_kw, radius_m, player_only}];
## player_only marks burning vehicles, which VehicleCrashPhysics already lets heat each other and Engine 9.
func deliver_thermal_exposure(delta: float, others: Array = []) -> void:
	_thermal = {}
	if delta <= 0.0 or ((cells.is_empty() or not _active) and others.is_empty()):
		return
	_find_targets(delta)
	var player := _target("player") as Node3D
	# At the wheel the controller is switched off, and the cab takes the heat
	if player != null and bool(player.get("is_active") if "is_active" in player else true) and _near_fire(player.global_position, PLAYER_RANGE_M, others):
		var feet := player.global_position
		var low := "is_crouching" in player and bool(player.get("is_crouching"))
		var body := PackedVector3Array()
		for y: float in ([0.3, 0.7, 1.0] if low else [0.4, 1.1, 1.65]):
			body.append(feet + Vector3.UP * y)
		var ex := _worst_exposure(body, others)
		_thermal["player"] = ex
		if (float(ex["flux_kwm2"]) >= PLAYER_FLUX_MIN or bool(ex["flame_contact"])) and player.has_method("apply_thermal_exposure"):
			player.call("apply_thermal_exposure", float(ex["flux_kwm2"]), bool(ex["flame_contact"]), delta)
	var rig := _target("engine9") as Node3D
	var open_fires := others.filter(func(o: Dictionary) -> bool: return not bool(o.get("player_only", false)))
	if rig != null and _near_fire(rig.global_position, VEHICLE_RANGE_M, open_fires):
		var ex := _worst_exposure(_hull_points(rig.global_transform.orthonormalized(), ENGINE_HALF), open_fires)
		_thermal["engine9"] = ex
		if (float(ex["flux_kwm2"]) >= VEHICLE_FLUX_MIN or bool(ex["flame_contact"])) and rig.has_method("apply_fire_damage"):
			var args: Array = [float(ex["flux_kwm2"]), bool(ex["flame_contact"]), delta]
			if rig.get_method_argument_count(&"apply_fire_damage") > 3:
				args.append(ex["source"])                                      # which tires go first
			rig.callv("apply_fire_damage", args)
	_heat_cars(delta, open_fires)


func _heat_cars(delta: float, open_fires: Array) -> void:
	## VehicleCrashPhysics finds the cars itself, parked ones too, and ignores less than 10 kW/m2. It works from a position and a
	## heat release, so each burning opening goes out as the free-burning fire that gives the same flux 3 m in front of it.
	var crash := _target("crash")
	if crash == null or not crash.has_method("apply_fire_damage_near"):
		return
	var sent := 0
	if not cells.is_empty() and not _vvdc.is_empty():
		var layer_kw := _layer_flux()
		for v in _vents:
			if float(v["frac"]) < 0.05:
				continue
			var at: Vector3 = v["pos"]
			var q: float = _vent_heat(v, at + (v["out"] as Vector3) * 3.0, layer_kw)[0]
			if _vent_flame(v) > 0.15 or q >= VEHICLE_FLUX_MIN:               # it scorches anything near the spot, so flames only
				crash.call("apply_fire_damage_near", at, q * 4.0 * PI * 9.0 / RADIANT_SHARE, delta)
				sent += 1
	for o: Dictionary in open_fires:
		crash.call("apply_fire_damage_near", o["pos"], float(o["hrr_kw"]), delta)
		sent += 1
	_thermal["car_fires"] = sent


## Heat worked out in the last physics tick: "player" and "engine9" -> {flux_kwm2, flame_contact, source}, absent when far off.
func get_thermal_telemetry() -> Dictionary:
	return _thermal


func _cool_targets(at: Vector3, collider: Variant, delta: float, crew: bool) -> void:
	## Water that lands on or beside the player or a vehicle takes heat out of it.
	_find_targets(delta)
	var player := _target("player") as Node3D
	if player != null and player.has_method("apply_water_cooling"):
		var feet := player.global_position
		if at.distance_to(Vector3(feet.x, clampf(at.y, feet.y, feet.y + 1.8), feet.z)) < COOL_RADIUS_M:
			player.call("apply_water_cooling", delta)
	# The player's own stream reaches vehicles through VehicleCrashPhysics.cool_vehicle_fires(), which main.gd calls next to us
	var crash := _target("crash")
	if crash != null and crash.has_method("cool_vehicle_fires") and not crew:
		return
	var rig := _target("engine9") as Node3D
	if rig != null and rig.has_method("apply_water_cooling") and _on_vehicle(rig, ENGINE_HALF, at, collider):
		rig.call("apply_water_cooling", delta)
	if crash != null and crash.has_method("apply_water_cooling_near"):
		crash.call("apply_water_cooling_near", at, COOL_RADIUS_M * 0.5, delta)


func _on_vehicle(body: Node3D, half: Vector2, at: Vector3, collider: Variant) -> bool:
	if collider is Node and (collider == body or body.is_ancestor_of(collider as Node)):
		return true
	var l := body.global_transform.affine_inverse() * at
	return absf(l.x) < half.x + 0.5 and absf(l.z) < half.y + 0.5 and l.y > -0.5 and l.y < 4.0


# =============================================================================
# AUDIO
# =============================================================================

func _generator_player(nm: String, db: float, unit: float, max_d: float) -> AudioStreamPlayer3D:
	var g := AudioStreamGenerator.new()
	g.mix_rate = AUDIO_RATE
	g.buffer_length = 0.12
	var p := AudioStreamPlayer3D.new()
	p.name = nm
	p.stream = g
	p.volume_db = db
	p.unit_size = unit
	p.max_distance = max_d
	add_child(p)
	return p


func _build_audio() -> void:
	_hose_player = _generator_player("Hose_Audio", -7.0, 5.0, 60.0)
	_fire_player = _generator_player("Fire_Audio", -3.0, 9.0, FIRE_AUDIO_RANGE)


func _update_audio(delta: float) -> void:
	var on := _water_hold > 0.0 and _last_nozzle_psi >= 8.0
	var psi_sqrt := sqrt(maxf(_last_nozzle_psi, 0.0) / 100.0)
	var target_hose := clampf(0.32 + 0.60 * psi_sqrt, 0.25, 1.30) if on else 0.0
	_hose_gain = move_toward(_hose_gain, target_hose, delta * 7.0)
	var target_pitch := lerpf(0.76, 1.38, clampf((_last_nozzle_psi - 20.0) / 200.0, 0.0, 1.0)) if on else 1.0
	_hose_pitch = move_toward(_hose_pitch, target_pitch, delta * 3.0)
	if _hose_player != null:
		_hose_player.pitch_scale = _hose_pitch
		_hose_player.volume_db = lerpf(-12.0, -3.5, clampf(_last_nozzle_psi / 220.0, 0.0, 1.0))
	_hiss_gain = move_toward(_hiss_gain, _steam_rate, delta * 3.0)
	var roar := 0.0
	if not cells.is_empty():
		roar = clampf(_average_intensity(ROOM) + 0.5 * _average_intensity(ATTIC) + _flash_surge * 0.5, 0.0, 1.4)
		_fire_player.global_position = _impact if _hiss_gain > 0.3 else get_fire_center()
	_roar_gain = move_toward(_roar_gain, roar, delta * 1.2)
	_pump(_hose_player, _hose_gain > 0.002, true)
	var near := not cells.is_empty() and _camera_position().distance_to(_frame.origin) < FIRE_AUDIO_RANGE
	_pump(_fire_player, near and _roar_gain + _hiss_gain > 0.002, false)


func _pump(player: AudioStreamPlayer3D, wanted: bool, hose: bool) -> void:
	if not wanted:
		if player.playing:
			player.stop()
		return
	if not player.playing:
		player.play()
	var pb := player.get_stream_playback() as AudioStreamGeneratorPlayback
	if pb == null:
		return
	var frames := mini(pb.get_frames_available(), 1400)
	if frames <= 0:
		return
	var buf := PackedVector2Array()
	buf.resize(frames)
	if hose:
		# Nozzle roar: PSI-scaled pressurized jet noise over a centrifugal pump shudder
		var lp_cut := lerpf(0.24, 0.52, clampf(_last_nozzle_psi / 220.0, 0.0, 1.0))
		var shudder_w := 56.0 + _last_nozzle_psi * 0.24
		for i in range(frames):
			_audio_t += 1.0 / AUDIO_RATE
			var w := randf() * 2.0 - 1.0
			_lp_a += (w - _lp_a) * lp_cut
			_lp_b += (_lp_a - _lp_b) * 0.055
			var s := clampf(((_lp_a - _lp_b) * 0.68 + _lp_b * 1.25) * _hose_gain * (0.92 + 0.08 * sin(_audio_t * shudder_w)), -0.92, 0.92)
			buf[i] = Vector2(s, s)
	else:
		# Fire: deep draught rumble and wood crackle. Water on it: bright hiss
		for i in range(frames):
			var w := randf() * 2.0 - 1.0
			_lp_c += (w - _lp_c) * 0.022
			if randf() < 0.00045 * _roar_gain:
				_crackle = randf_range(0.25, 0.75)
			_crackle *= 0.986
			var high := w - _hp_prev
			_hp_prev = w
			var s := _lp_c * 3.4 * _roar_gain + _crackle * w * 0.55 + high * 0.17 * _hiss_gain
			s = clampf(s, -0.9, 0.9)
			buf[i] = Vector2(s, s)
	pb.push_buffer(buf)
