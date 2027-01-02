class_name RadiantHeatExposureEngine
extends Node3D
## V15G: SFPE / NIST Radiant Heat Flux & Fire-Spread Exposure Engine
##
## Models real-world radiative heat transfer from active structure fires (and vehicle fires) onto:
##   1. Neighboring "EXPOSURE" buildings (Bravo / Delta / Charlie / Alpha) within 26 m:
##      - >= 120 C (q" >= 6 kW/m2)  : Vinyl/wood siding blistering & melting (+0.04 m flush decal + thin white off-gassing vapor)
##      - >= 250 C (q" >= 14 kW/m2) : Heavy smoking siding & eaves -> emits `exposure_threatened`
##      - >= 340 C (q" >= 19 kW/m2) : Exposure ignition -> HDR animated flames + dark smoke plume + pooled orange OmniLight3D -> emits `exposure_ignited`
##   2. Nearby trees (conifers / broadleaves), shrubs / hedges & dry grass / bark-dust strips within 22 m (up to 12 targets):
##      - Grass / bark-dust / shrubs: q" >= 10.0 kW/m2, 240-290 C -> scorches brown, steams, ignites low HDR brush flames (0.6-1.4 m)
##      - Trees                     : q" >= 12.5 kW/m2, 280-320 C -> torches into flickering HDR canopy/trunk flames (3-7 m)
##      - Burning vegetation radiates 350-900 kW locally, bridging fire across hedges/trees to neighboring structures.
##   3. Optional linked bins_ctrl (`apply_radiant_heat`, `cool_bins_at`) & utility_ctrl (`apply_radiant_heat_to_lines`) via safe duck-typing.
##   4. Firefighter exposure protection (`apply_water_cooling`): cools hot siding/flames, bursts steam (> 110 C),
##      extinguishes exposure/vegetation fires (< 150 C), and emits `exposure_saved`.
##   5. Heat on the player, Engine 9 and cars, every physics tick: this engine knows every fire there is (vehicles,
##      vegetation, ignited exposures), FirePropagationEngine.deliver_thermal_exposure() adds the structure fire and calls
##      `apply_thermal_exposure`, `apply_fire_damage` and `apply_fire_damage_near` on whichever targets have them.
##
## Performance Guard: <= 5 draw calls (cap 8), ZERO shadow casters, max 3 pooled OmniLight3Ds, <= 0.15 ms/frame CPU.

signal exposure_threatened(exposure_label: String, addr: String, wall_pos: Vector3, temp_c: float)
signal exposure_ignited(exposure_label: String, addr: String, wall_pos: Vector3)
signal exposure_saved(label: String, pos: Vector3)
signal siding_blistered(exposure_label: String, addr: String, wall_pos: Vector3, temp_c: float)
signal vegetation_ignited(label: String, kind: String, pos: Vector3, cause: String)
signal firefighter_thermal_warning(zone: String, stored_pct: float, skin_temp_c: float, steam_scald: bool)
signal firefighter_toxic_warning(cohb_pct: float, co_ppm: float, hcn_ppm: float)
signal firefighter_rehab_state_changed(in_rehab: bool, core_temp_c: float, heart_rate_bpm: float)

const INSTANCES_PATH: String = "res://data/sim_v4_instances.json"
const FLOORPLANS_PATH: String = "res://data/interior_floorplans.json"
const VOLUMETRIC_SHADER_PATH: String = "res://shaders/volumetric_fire_smoke.gdshader"

# --- SFPE / NIST Physical Constants ---
const RADIANT_FRACTION: float = 0.35          # chi_r for hydrocarbon / cellulosic compartment fires
const FOUR_PI: float = 4.0 * PI
const MIN_RADIANT_DIST_M: float = 1.5
const SIGMA_KW: float = 5.67e-11              # Stefan-Boltzmann constant in kW / (m^2 K^4)
const KELVIN_OFFSET: float = 273.15
const AMBIENT_C: float = 20.0
const FLASHOVER_BOOST_MAX: float = 1.45

# Surface optical & convective-conductive parameters (calibrated to SFPE critical flux thresholds):
#   Siding (h_eff=0.032): q=4.5 -> 119 C, q=6.0 -> 149 C, q=14.0 -> 278 C, q=19.0 -> 340 C
#   Grass/Shrub (h_eff=0.018): q=8.0 -> 242 C, q=10.0 -> 279 C (ignites at 260 C)
#   Tree bark/foliage (h_eff=0.019): q=10.0 -> 274 C, q=12.5 -> 315 C (ignites at 295 C)
const SURF_ABSORPTIVITY: float = 0.88
const SURF_EMISSIVITY: float = 0.85
const H_EFF_SIDING: float = 0.032             # kW / (m^2 K)
const H_EFF_GRASS_SHRUB: float = 0.018        # kW / (m^2 K)
const H_EFF_TREE: float = 0.019               # kW / (m^2 K)

const C_SURF_SIDING: float = 1.60             # kJ / (m^2 K) thermal inertia (game-time scaled with FireZoneDynamics)
const C_SURF_GRASS_SHRUB: float = 0.75        # kJ / (m^2 K)
const C_SURF_TREE: float = 1.15               # kJ / (m^2 K)

# Critical temperature & flux thresholds
const TEMP_BLISTER_C: float = 120.0
const TEMP_THREATENED_C: float = 250.0
const TEMP_EXPOSURE_IGNITE_C: float = 340.0
const TEMP_EXTINGUISH_C: float = 150.0
const TEMP_STEAM_MIN_C: float = 110.0

const FLUX_BLISTER_KW_M2: float = 6.0
const FLUX_THREATENED_KW_M2: float = 14.0
const FLUX_EXPOSURE_IGNITE_KW_M2: float = 19.0
const FLUX_GRASS_IGNITE_KW_M2: float = 10.0
const FLUX_TREE_IGNITE_KW_M2: float = 12.5

const TEMP_GRASS_IGNITE_C: float = 250.0
const TEMP_SHRUB_IGNITE_C: float = 265.0
const TEMP_TREE_IGNITE_C: float = 295.0

# Water cooling physics: 1 GPM = 0.06309 kg/s; H_vap = 2613 kJ/kg (~164.8 kW/GPM latent cooling)
const GPM_TO_KGS: float = 0.06309
const WATER_HVAP_KJ_KG: float = 2613.0
const RAIN_LATENT_KJ_M2: float = 240.0        # extra drying energy at 100% rain wetness

# --- NIST / NFPA 1971 Turnout Thermal Protection, Smoke Toxicity & Scott SCBA Physiology ---
const FF_FLUX_SAFE_KW_M2: float = 2.5         # < 2.5 kW/m2 (< 120 C): safe indefinitely in full turnouts
const FF_FLUX_OSHA_LIMIT_KW_M2: float = 4.5   # > 4.5 kW/m2: OSHA / NFPA 1971 protective limit -> visor heat-flux vignette + shimmer
const FF_FLUX_ROUTINE_MAX_KW_M2: float = 12.0 # 2.5..12 kW/m2 (120..260 C): routine structural interior; > 12 kW/m2 flashover pre-warning
const FF_FLUX_FLASHOVER_WARN_KW_M2: float = 12.0
const FF_FLUX_FLASHOVER_KW_M2: float = 20.0   # > 20 kW/m2 (> 500 C): flashover / backdraft rapid breakthrough
const FF_TEMP_SAFE_C: float = 120.0
const FF_TEMP_ROUTINE_MAX_C: float = 260.0
const FF_TEMP_FLASHOVER_C: float = 500.0
const FF_CROUCH_HEAT_MULT: float = 0.18       # Crouching [C] below NIST z_np cuts radiant/convective flux >5x vs standing in upper layer
const FF_TURNOUT_CAPACITY_KJ_M2: float = 900.0 # Layered PBI shell + moisture barrier + aramid liner thermal capacity
const FF_TURNOUT_SHED_RATE: float = 0.014     # 1/s passive heat rejection while wearing gear
const FF_REHAB_SHED_RATE: float = 0.085       # 1/s rapid cooling when doffed in clean Portland air
const FF_FLAME_CONTACT_FLUX: float = 42.0     # kW/m2 minimum direct flame impingement flux
const FF_SKIN_REST_C: float = 34.0
const FF_SKIN_PAIN_C: float = 44.0
const FF_SKIN_BURN_1_C: float = 48.0
const FF_SKIN_BURN_2_C: float = 55.0
const FF_SKIN_BURN_3_C: float = 72.0
const FF_SKIN_MAX_C: float = 95.0
const FF_SKIN_HEAT_CAP: float = 1.45          # kJ / (m^2 K)
const FF_SKIN_PERFUSION: float = 0.12         # 1/s dermal blood perfusion cooling under heat load
const FF_SKIN_RECOVERY: float = 0.35          # 1/s dermal recovery out of heat
const FF_CORE_REST_C: float = 37.0
const FF_CORE_MAX_C: float = 40.5
const FF_COHB_BASELINE_PCT: float = 0.8       # Clean ambient Portland air baseline COHb %
const FF_COHB_SYMPTOM_PCT: float = 8.0        # Coughing & mild vision blur onset
const FF_COHB_DIZZY_PCT: float = 18.0         # Progressive dizziness & hypoxic tunnel vision
const FF_COHB_INCAP_PCT: float = 50.0         # Toxic CO incapacitation threshold
const FF_HCN_FED_INCAP: float = 1.0           # SFPE Purser HCN fractional effective dose incapacitation
const FF_HR_REST_BPM: float = 68.0
const FF_HR_MAX_BPM: float = 188.0
const FF_SCBA_MAX_PSI: float = 4500.0
const FF_SCBA_VIBRALERT_FRAC: float = 0.33    # NFPA 1981 33% EoSTI / 3M Scott Vibralert threshold (1485..1500 PSI)
const FF_SCBA_CAPACITY_L: float = 1800.0      # 3M Scott 45-min cylinder (45 min @ 40 L/min)
const FF_SCBA_PSI_PER_L: float = 2.5          # 4500 PSI / 1800 L
const FF_SCBA_RMV_IDLE_LPM: float = 40.0      # Idle / resting RMV (45.0 min)
const FF_SCBA_RMV_WORK_LPM: float = 75.0      # Interior search / hose advance RMV (~24 min)
const FF_SCBA_RMV_PEAK_LPM: float = 115.0     # Heavy sprint / victim drag / high thermal stress RMV (~15.7 min)

# --- Scan Ranges & Caps ---
const CELL_SIZE: float = 32.0
const EXPOSURE_SCAN_RADIUS_M: float = 26.0
const VEG_SCAN_RADIUS_M: float = 22.0
const MAX_EXPOSURE_BUILDINGS: int = 8
const MAX_VEG_TARGETS: int = 12
const MAX_ARC_VEG_EXTRA: int = 4
const SIM_CADENCE_S: float = 0.20
const MAX_SIM_SUBSTEPS: int = 10
const WALL_DECAL_OFFSET_M: float = 0.04       # flush on facing siding with 0 Z-fighting

# --- Rendering & Pooling Caps (strictly <= 8 draw calls, 0 shadow casters, max 3 OmniLights) ---
const VFX_LAYER: int = 8                      # flames/smoke/steam: main cameras draw, Engine 9 mirrors skip
const DECAL_LAYER: int = 1                    # scorch/blister scars visible everywhere
const MAX_EXPOSURE_LIGHTS: int = 3
const WALL_SCORCH_CAP: int = 12
const GROUND_SCORCH_CAP: int = 20
const FLAME_CAP: int = 96
const SMOKE_PUFF_CAP: int = 96
const STEAM_PUFF_CAP: int = 72
const FLAME_HDR_ENERGY: float = 3.45          # black-body shader core 3.65 * 3.45 = ~12.6x HDR (tongues 8-10x)

# Inline spatial shader: warped/blistered vinyl & charred wood siding patch (+0.04 m off facing wall)
const WALL_SCORCH_SHADER: String = """
shader_type spatial;
render_mode blend_mix, cull_disabled, depth_draw_never, shadows_disabled;
// INSTANCE_CUSTOM: x = seed, y = blister_01 (120..340C), z = heat_glow_01, w = char_01
uniform sampler3D noise_vol : filter_linear, repeat_enable, hint_default_white;
uniform float clock = 0.0;
varying flat vec4 v_data;
void vertex() {
	v_data = INSTANCE_CUSTOM;
}
void fragment() {
	vec2 q = UV * 2.0 - 1.0;
	float seed = v_data.x;
	float blister = clamp(v_data.y, 0.0, 1.0);
	float glow = clamp(v_data.z, 0.0, 1.0);
	float char_amt = clamp(v_data.w, 0.0, 1.0);

	// Vertical heat plume elongation + organic noise silhouette
	vec2 warp_q = vec2(q.x * 1.05, q.y * 0.92 + 0.08);
	float n1 = textureLod(noise_vol, vec3(warp_q * 0.45 + seed * 0.31, seed * 0.17), 0.0).r;
	float n2 = textureLod(noise_vol, vec3(warp_q * 1.65 + seed * 0.73, seed * 0.41), 0.0).r;
	float r = length(warp_q * vec2(1.0, 0.95));
	float reach = mix(0.45, 0.96, max(blister, char_amt));
	float mask = 1.0 - smoothstep(reach * 0.42, reach, r + (n1 - 0.5) * 0.55);
	mask *= smoothstep(1.0, 0.84, max(abs(q.x), abs(q.y)));
	if (mask < 0.015 || max(blister, char_amt) < 0.01) {
		discard;
	}

	// Horizontal siding lap lines warped downward by thermal slump
	float slump = (1.0 - clamp(r, 0.0, 1.0)) * blister * 0.22;
	float lap = sin((UV.y + slump + (n1 - 0.5) * 0.08) * 38.0);
	float bubble = smoothstep(0.42, 0.78, n2) * blister;
	float drip = smoothstep(0.58, 0.82, textureLod(noise_vol, vec3(q.x * 2.4 + seed, q.y * 0.25 + seed, seed), 0.0).r) * blister;

	// Normal perturbation for bubbled vinyl sheen and alligator charring
	vec2 grad = vec2(n2 - 0.5, lap * 0.35 + (n1 - 0.5) * 0.6) * (0.45 * blister + 0.25 * char_amt);
	NORMAL = normalize(NORMAL + TANGENT * grad.x + BINORMAL * grad.y);

	vec3 melted_vinyl = vec3(0.24, 0.17, 0.12);
	vec3 dark_scorch = vec3(0.075, 0.055, 0.045);
	vec3 deep_char = vec3(0.022, 0.019, 0.018);
	vec3 col = mix(melted_vinyl, dark_scorch, smoothstep(0.15, 0.75, blister + drip * 0.35));
	col = mix(col, deep_char, smoothstep(0.15, 0.85, char_amt));
	col *= 0.82 + 0.36 * n2;

	// Hot pyrolysis ember seams when approaching / at ignition
	float flicker = 0.82 + 0.18 * sin(clock * 9.5 + seed * 17.0 + n2 * 6.0);
	float seam = smoothstep(0.46, 0.86, n2) * smoothstep(0.82, 0.18, r) * glow * flicker;
	vec3 ember_rgb = mix(vec3(1.6, 0.22, 0.02), vec3(4.2, 1.35, 0.18), clamp(seam * 1.35, 0.0, 1.0));

	ALBEDO = col;
	EMISSION = ember_rgb * seam * 1.65;
	ROUGHNESS = mix(mix(0.32, 0.24, bubble), 0.90, char_amt);
	SPECULAR = mix(0.55, 0.12, char_amt);
	ALPHA = clamp(mask * mix(0.58, 0.94, max(blister * 0.85, char_amt)), 0.0, 0.95);
}
"""

# Inline spatial shader: scorched dry grass / bark-dust ground patch
const GROUND_SCORCH_SHADER: String = """
shader_type spatial;
render_mode blend_mix, cull_disabled, depth_draw_never, shadows_disabled;
// INSTANCE_CUSTOM: x = seed, y = scorch_01, z = ember_01, w = wet_01
uniform sampler3D noise_vol : filter_linear, repeat_enable, hint_default_white;
uniform float clock = 0.0;
varying flat vec4 v_data;
void vertex() {
	v_data = INSTANCE_CUSTOM;
}
void fragment() {
	vec2 q = UV * 2.0 - 1.0;
	float seed = v_data.x;
	float scorch = clamp(v_data.y, 0.0, 1.0);
	float ember = clamp(v_data.z, 0.0, 1.0);
	float wet = clamp(v_data.w, 0.0, 1.0);

	float n1 = textureLod(noise_vol, vec3(q * 0.55 + seed * 0.29, seed * 0.13), 0.0).r;
	float n2 = textureLod(noise_vol, vec3(q * 2.20 + seed * 0.61, seed * 0.37), 0.0).r;
	float r = length(q);
	float reach = mix(0.45, 0.95, scorch);
	float mask = 1.0 - smoothstep(reach * 0.35, reach, r + (n1 - 0.5) * 0.52);
	if (mask < 0.015 || scorch < 0.01) {
		discard;
	}

	vec3 dry_brown = vec3(0.24, 0.16, 0.075);
	vec3 charred_ash = vec3(0.032, 0.028, 0.025);
	vec3 col = mix(dry_brown, charred_ash, smoothstep(0.25, 0.85, scorch * (0.75 + 0.5 * n2)));
	col *= mix(1.0, 0.55, wet);

	float ring = smoothstep(0.15, 0.72, r) * smoothstep(0.95, 0.55, r);
	float flicker = 0.78 + 0.22 * sin(clock * 11.2 + seed * 13.0 + n2 * 5.0);
	float glow = (ring * 0.85 + smoothstep(0.55, 0.85, n2) * 0.5) * ember * flicker * (1.0 - wet * 0.85);
	ALBEDO = col;
	EMISSION = vec3(3.4, 0.85, 0.08) * glow;
	ROUGHNESS = mix(0.92, 0.22, wet);
	ALPHA = clamp(mask * mix(0.50, 0.92, scorch), 0.0, 0.94);
}
"""

# Fallback inline flame/smoke shader (only used if volumetric_fire_smoke.gdshader is unavailable)
const FALLBACK_VFX_SHADER: String = """
shader_type spatial;
render_mode blend_mix, unshaded, cull_disabled, depth_draw_never, shadows_disabled;
uniform int mode = 0;
uniform float energy = 3.45;
varying flat vec4 v_data;
void vertex() {
	v_data = INSTANCE_CUSTOM;
	vec3 origin = MODEL_MATRIX[3].xyz;
	float w = length(MODEL_MATRIX[0].xyz);
	float h = length(MODEL_MATRIX[1].xyz);
	vec3 right = normalize(cross(vec3(0.0, 1.0, 0.0), CAMERA_POSITION_WORLD - origin + vec3(1e-4, 0.0, 0.0)));
	vec3 wp = origin + right * VERTEX.x * w + vec3(0.0, VERTEX.y * h, 0.0);
	POSITION = PROJECTION_MATRIX * VIEW_MATRIX * vec4(wp, 1.0);
}
void fragment() {
	float r = length(UV * 2.0 - 1.0);
	float a = clamp(1.0 - smoothstep(0.2, 0.95, r), 0.0, 1.0) * clamp(v_data.y, 0.0, 1.0);
	if (a < 0.01) discard;
	if (mode == 0) {
		ALBEDO = vec3(2.8, 0.95, 0.14) * energy;
	} else if (mode == 1) {
		ALBEDO = vec3(0.06, 0.055, 0.05);
	} else {
		ALBEDO = vec3(0.86, 0.89, 0.92);
	}
	ALPHA = a * 0.85;
}
"""

# --- Linked References ---
var world_data: WorldData = null
var fire_engine: Node = null
var bins_ctrl: Node = null
var utility_ctrl: Node = null
var world_fx: Node = null
var crash_physics: Node = null
var player_ctrl: Node = null
var turnout_ctrl: Node = null
var scba_overlay: Node = null

# --- NIST / NFPA 1971 Firefighter Thermal Protection, Smoke Toxicity & SCBA Physiology ---
var _ff: Dictionary = {}
var _ff_node_scan_cd: float = 0.0
var _ff_thermal_warn_cd: float = 0.0
var _ff_toxic_warn_cd: float = 0.0
var _ff_prev_rehab: bool = false

# --- Indexed World Geometry (compact spatial hashes: Vector2i -> Array) ---
var _bldg_grid: Dictionary = {}               # Vector2i -> Array of raw building arrays [gx, gz, lu, lv, yaw, y0, eave, ...]
var _tree_grid: Dictionary = {}               # Vector2i -> Array of [is_conifer, gx, y, gz, height_m]
var _shrub_grid: Dictionary = {}              # Vector2i -> Array of [subkind, gx, y, gz, scale]
var _grass_grid: Dictionary = {}              # Vector2i -> Array of [subkind, gx, y, gz, scale]
var _address_hash: Dictionary = {}            # Vector2i(round(gx), round(gz)) -> String address
var _indexed_bldg_count: int = 0
var _indexed_veg_count: int = 0

# --- Active Fire & Exposure State ---
var _exposures: Array[Dictionary] = []        # Neighboring exposure buildings within 26 m
var _veg_targets: Array[Dictionary] = []      # Tracked trees, shrubs, hedges & dry grass patches (up to 12 + arc spots)
var _fire_building_obb: Dictionary = {}       # Resolved OBB of the primary burning building
var _last_scan_pos: Vector3 = Vector3(1e9, 0.0, 1e9)
var _scan_valid: bool = false
var _manual_fire: Dictionary = {}             # Optional manual/scripted fire source override
var _vehicle_fires: Dictionary = {}           # id -> {"pos", "hrr_kw", "radius_m", "flashover"}

# --- Simulation Clocks & Caching ---
var _clock: float = 0.0
var _sim_accum: float = 0.0
var _visual_accum: float = 0.0
var _peak_flux_kw_m2: float = 0.0
var _other_fires: Array[Dictionary] = []      # every fire but the structure fire: {pos, hrr_kw, radius_m}
var _method_schema_cache: Dictionary = {}     # "instance_id:method_name" -> Array[String]
var _rng: RandomNumberGenerator = RandomNumberGenerator.new()

# --- Pooled Visual Nodes (5 Draw Calls MAX, 0 Shadows, 3 Pooled OmniLights) ---
var _noise: ImageTexture3D = null
var _wall_scorch_mat: ShaderMaterial = null
var _ground_scorch_mat: ShaderMaterial = null
var _flame_mat: ShaderMaterial = null
var _smoke_mat: ShaderMaterial = null
var _steam_mat: ShaderMaterial = null

var _wall_scorch_mm: MultiMeshInstance3D = null
var _ground_scorch_mm: MultiMeshInstance3D = null
var _flame_mm: MultiMeshInstance3D = null
var _smoke_mm: MultiMeshInstance3D = null
var _steam_mm: MultiMeshInstance3D = null

var _wall_scorch_buf: PackedFloat32Array = PackedFloat32Array()
var _ground_scorch_buf: PackedFloat32Array = PackedFloat32Array()
var _flame_buf: PackedFloat32Array = PackedFloat32Array()
var _smoke_buf: PackedFloat32Array = PackedFloat32Array()
var _steam_buf: PackedFloat32Array = PackedFloat32Array()

var _smoke_puffs: Array[Dictionary] = []
var _smoke_next: int = 0
var _smoke_active_hint: bool = false
var _steam_puffs: Array[Dictionary] = []
var _steam_next: int = 0
var _steam_active_hint: bool = false

var _lights: Array[OmniLight3D] = []
var _cached_light_spots: Array[Dictionary] = []
var _active_lights_count: int = 0
var _active_flames_count: int = 0
var _visuals_ready: bool = false


func _ready() -> void:
	set_process(false)
	set_physics_process(world_data != null)
	if _ff.is_empty():
		_init_firefighter_physiology()


func _physics_process(delta: float) -> void:
	if fire_engine != null and is_instance_valid(fire_engine) and fire_engine.has_method("deliver_thermal_exposure"):
		fire_engine.call("deliver_thermal_exposure", delta, _other_fires)


func _exit_tree() -> void:
	if fire_engine != null and is_instance_valid(fire_engine) and fire_engine.get("thermal_driver") == self:
		fire_engine.set("thermal_driver", null)   # the fire engine goes back to delivering its own heat


func _refresh_other_fires(sources: Array[Dictionary]) -> void:
	## Every fire needs exactly one sender. WorldDestructionAndFire sends its own; VehicleCrashPhysics heats vehicles from its
	## wrecks, but not people.
	_other_fires.clear()
	var outdoor: Array[Vector3] = []
	var world_sends := world_fx != null and is_instance_valid(world_fx) and world_fx.has_method("_step_thermal_hazards")
	for src: Dictionary in sources:
		var from: String = str(src.get("from", ""))
		if from == "world":
			outdoor.append(src["pos"])
		if from == "engine" or (from == "world" and world_sends):
			continue
		_other_fires.append({
			"pos": src["pos"], "hrr_kw": float(src["hrr_kw"]) * float(src["flashover_boost"]),
			"radius_m": maxf(float(src["radius_m"]), 0.9), "player_only": from == "wreck",
		})
	for v: Dictionary in _veg_targets:
		if not bool(v["ignited"]) or float(v["intensity"]) <= 0.05:
			continue
		var vp: Vector3 = v["pos"]
		if outdoor.any(func(o: Vector3) -> bool: return Vector2(o.x - vp.x, o.z - vp.z).length() < 1.5):
			continue                                  # the same tree, already burning as a world fire
		_other_fires.append({"pos": vp, "hrr_kw": float(v["hrr_cap_kw"]) * float(v["intensity"]), "radius_m": 0.9})
	for ex: Dictionary in _exposures:
		if bool(ex["ignited"]) and float(ex["intensity"]) > 0.05:
			_other_fires.append({"pos": ex["wall_pos"], "hrr_kw": 1150.0 * float(ex["intensity"]), "radius_m": 0.9})


# =============================================================================
# PUBLIC SETUP & CONFIGURATION
# =============================================================================

func setup(
	wd: WorldData,
	fire_eng: Node = null,
	bins_ref: Node = null,
	utility_ref: Node = null,
	instances: Dictionary = {},
	world_fx_ref: Node = null,
	crash_physics_ref: Node = null
) -> void:
	## Initializes spatial building/vegetation indices and pooled VFX/lights.
	## Pass main.gd's already-parsed `v5_inst` in `instances` when available to skip re-reading JSON.
	name = "RadiantHeatExposureEngine"
	world_data = wd
	fire_engine = fire_eng
	bins_ctrl = bins_ref
	utility_ctrl = utility_ref
	world_fx = world_fx_ref
	crash_physics = crash_physics_ref
	if fire_engine != null and "thermal_driver" in fire_engine:
		fire_engine.set("thermal_driver", self)   # one of the two delivers, never both
	set_physics_process(true)
	_rng.seed = 90915
	_method_schema_cache.clear()

	_index_world_data(instances)
	if not _visuals_ready:
		_build_visuals()
	reset_all()


func set_auxiliary_fire_sources(world_fx_ref: Node = null, crash_physics_ref: Node = null) -> void:
	## Optionally links WorldDestructionAndFire and VehicleCrashPhysics for automatic vehicle-fire radiation.
	world_fx = world_fx_ref
	crash_physics = crash_physics_ref


func set_firefighter_targets(player_ref: Node, turnout_ref: Node = null) -> void:
	## Optionally binds PlayerController and TurnoutDonningController directly (otherwise auto-discovered from parent).
	player_ctrl = player_ref
	if turnout_ref != null:
		turnout_ctrl = turnout_ref


func set_manual_fire_source(
	pos: Vector3,
	hrr_kw: float,
	label: String = "",
	flashover: bool = false,
	half_extents: Vector2 = Vector2.ZERO
) -> void:
	## Injects or updates a manual fire source (useful for scripted incidents, vehicle fires, or headless physics verification).
	_manual_fire = {
		"pos": pos,
		"hrr_kw": maxf(hrr_kw, 0.0),
		"label": label,
		"flashover": flashover,
		"half_extents": half_extents,
	}
	if hrr_kw > 0.0:
		_sim_accum = SIM_CADENCE_S


func clear_manual_fire_source() -> void:
	_manual_fire.clear()


func register_vehicle_fire(id: String, pos: Vector3, hrr_kw: float = 2200.0, radius_m: float = 1.8, flashover: bool = false) -> void:
	## Registers an active vehicle fire radiating heat onto nearby buildings, bins, shrubs, and trees.
	if hrr_kw <= 0.0:
		_vehicle_fires.erase(id)
		return
	_vehicle_fires[id] = {
		"pos": pos,
		"hrr_kw": hrr_kw,
		"radius_m": maxf(radius_m, 1.0),
		"flashover": flashover,
	}
	_sim_accum = SIM_CADENCE_S


func unregister_vehicle_fire(id: String) -> void:
	_vehicle_fires.erase(id)


# =============================================================================
# SFPE / NIST RADIANT HEAT FLUX FORMULA
# =============================================================================

static func compute_radiant_flux_kw_m2(hrr_kw: float, dist_m: float, flashover_boost: float = 1.0) -> float:
	## SFPE / NIST point-envelope radiant heat flux:
	##   q"(d) = (0.35 * Q_kW * boost) / (4 * pi * max(d, 1.5)^2)  [kW/m^2]
	if hrr_kw <= 0.0:
		return 0.0
	var d: float = maxf(dist_m, MIN_RADIANT_DIST_M)
	return (RADIANT_FRACTION * hrr_kw * maxf(flashover_boost, 0.0)) / (FOUR_PI * d * d)


# =============================================================================
# MAIN SIMULATION TICK
# =============================================================================

func tick(delta: float, rain_wetness: float = 0.0) -> void:
	## Advances radiant heat transfer, exposure pyrolysis/ignition, vegetation bridging,
	## external bin/utility forwarding (0.20 s cadence), and pooled VFX/lights.
	if delta <= 0.0:
		return
	var clamped_rain: float = clampf(rain_wetness, 0.0, 1.0)
	_clock += delta
	_sim_accum += delta

	# Bootstrap immediately on first tick whenever a live fire appears so telemetry is instant
	var sources: Array[Dictionary] = _collect_primary_fire_sources()
	var has_primary_fire: bool = not sources.is_empty()
	var first_scan: bool = false
	if has_primary_fire and not _scan_valid:
		_refresh_exposure_scan(sources[0], clamped_rain)
		first_scan = true

	var steps: int = 0
	while _sim_accum >= SIM_CADENCE_S and steps < MAX_SIM_SUBSTEPS:
		_sim_accum -= SIM_CADENCE_S
		steps += 1
		if has_primary_fire and not first_scan:
			var p0: Vector3 = sources[0]["pos"]
			if not _scan_valid or Vector2(p0.x - _last_scan_pos.x, p0.z - _last_scan_pos.z).length() > 10.0:
				_refresh_exposure_scan(sources[0], clamped_rain)
		first_scan = false
		_step_thermal_physics(SIM_CADENCE_S, sources, clamped_rain)

	if first_scan and steps == 0 and _sim_accum > 0.0:
		_step_thermal_physics(_sim_accum, sources, clamped_rain)
		_sim_accum = 0.0
	elif steps == MAX_SIM_SUBSTEPS and _sim_accum > SIM_CADENCE_S:
		_sim_accum = fmod(_sim_accum, SIM_CADENCE_S)

	if steps > 0 or first_scan:
		_refresh_other_fires(sources)
		_rebuild_light_spots()

	# NIST / NFPA 1971 firefighter turnout thermal protection, COHb/HCN toxicity, SCBA RMV & rehab cooling
	_tick_firefighter_physiology(delta, clamped_rain)

	# Visual puff advection & GPU buffer uploads (only when active items exist)
	if _visuals_ready:
		_update_puffs_and_visuals(delta)


func _step_thermal_physics(dt: float, primary_sources: Array[Dictionary], rain_wetness: float) -> void:
	var has_active_targets: bool = not _exposures.is_empty() or not _veg_targets.is_empty()
	if primary_sources.is_empty() and not has_active_targets:
		_peak_flux_kw_m2 = 0.0
		return

	# Forward primary fire radiant heat to linked bins_ctrl and utility_ctrl at 0.20 s cadence
	for src: Dictionary in primary_sources:
		var hrr_eff: float = float(src["hrr_kw"]) * float(src["flashover_boost"])
		if hrr_eff <= 1.0:
			continue
		var fpos: Vector3 = src["pos"]
		var ref_flux: float = compute_radiant_flux_kw_m2(float(src["hrr_kw"]), MIN_RADIANT_DIST_M, float(src["flashover_boost"]))
		_forward_radiant_to_bins(fpos, hrr_eff, ref_flux, dt, rain_wetness)
		_forward_radiant_to_utility(fpos, hrr_eff, ref_flux, dt, rain_wetness)

	# Gather secondary radiant emitters (burning trees/shrubs/grass & already-ignited exposure walls)
	# so fire can physically bridge across hedges & trees onto neighboring houses!
	var secondary_emitters: Array[Dictionary] = []
	for i in range(_veg_targets.size()):
		var v: Dictionary = _veg_targets[i]
		if bool(v["ignited"]) and float(v["intensity"]) > 0.05:
			var vhrr: float = float(v["hrr_cap_kw"]) * float(v["intensity"])
			v["hrr_kw"] = vhrr
			secondary_emitters.append({
				"kind": "veg",
				"idx": i,
				"pos": v["pos"],
				"hrr_kw": vhrr,
			})
		else:
			v["hrr_kw"] = 0.0

	for i in range(_exposures.size()):
		var ex: Dictionary = _exposures[i]
		if bool(ex["ignited"]) and float(ex["intensity"]) > 0.05:
			secondary_emitters.append({
				"kind": "exp",
				"idx": i,
				"pos": ex["wall_pos"],
				"hrr_kw": 1150.0 * float(ex["intensity"]),
			})

	var peak_flux: float = 0.0

	# --- 1. Update Neighboring Exposure Buildings ---
	for i in range(_exposures.size()):
		var ex: Dictionary = _exposures[i]
		var wpos: Vector3 = ex["wall_pos"]
		var base_flux: float = 0.0
		var boosted_primary: float = 0.0
		var nearest_d: float = float(ex["dist_m"])

		for si in range(primary_sources.size()):
			var src: Dictionary = primary_sources[si]
			var d_src: float = float(ex["dist_m"]) if (si == 0 and bool(src.get("is_structure", false))) else _dist_from_source(src, wpos)
			if si == 0:
				nearest_d = d_src
			var q_base: float = compute_radiant_flux_kw_m2(float(src["hrr_kw"]), d_src, 1.0)
			base_flux += q_base
			boosted_primary += q_base * float(src["flashover_boost"])

		var secondary_flux: float = 0.0
		for em: Dictionary in secondary_emitters:
			if str(em["kind"]) == "exp" and int(em["idx"]) == i:
				continue
			var d_em: float = wpos.distance_to(em["pos"] as Vector3)
			if d_em < 18.0:
				secondary_flux += compute_radiant_flux_kw_m2(float(em["hrr_kw"]), d_em, 1.0)

		var total_flux: float = boosted_primary + secondary_flux
		ex["dist_m"] = nearest_d
		ex["base_flux_kw_m2"] = base_flux
		ex["flux_kw_m2"] = total_flux
		peak_flux = maxf(peak_flux, total_flux)

		# Integrate surface energy balance
		var temp_c: float = float(ex["temp_c"])
		var moisture: float = float(ex["moisture"])
		var ignited: bool = bool(ex["ignited"])
		var intensity: float = float(ex["intensity"])
		var fuel: float = float(ex["fuel"])

		var q_self: float = (29.0 * intensity) if (ignited and fuel > 0.01) else 0.0
		var step_res: Vector2 = _integrate_surface_temp(
			temp_c, moisture, total_flux, q_self, H_EFF_SIDING, C_SURF_SIDING, rain_wetness, dt
		)
		temp_c = step_res.x
		moisture = step_res.y

		# Spawn thin white drying/off-gassing vapor while boiling or blistering hot
		if _visuals_ready and temp_c >= TEMP_BLISTER_C and not ignited:
			var vap_rate: float = clampf((temp_c - TEMP_BLISTER_C) / 140.0, 0.12, 0.85)
			ex["vapor_accum"] = float(ex["vapor_accum"]) + dt * vap_rate * 2.2
			while float(ex["vapor_accum"]) >= 1.0:
				ex["vapor_accum"] = float(ex["vapor_accum"]) - 1.0
				var sp: Vector3 = wpos + (ex["wall_normal"] as Vector3) * 0.12 + (ex["wall_tangent"] as Vector3) * _rng.randf_range(-1.1, 1.1) + Vector3.UP * _rng.randf_range(-0.4, 0.8)
				_spawn_steam_puff(sp, 0.35, 1.35, 2.8, 0.24 + 0.20 * vap_rate)

		# Stage 1: Siding Blistering / Melting (>= 120 C)
		if temp_c >= TEMP_BLISTER_C:
			var was_blistered: bool = bool(ex["blistering"])
			ex["blistering"] = true
			var target_blister: float = clampf((temp_c - 100.0) / 210.0, 0.12, 1.0)
			ex["blister_level"] = maxf(float(ex["blister_level"]), target_blister)
			if not was_blistered:
				siding_blistered.emit(str(ex["label"]), str(ex["address"]), wpos, temp_c)

		# Stage 2: Heavy Smoking Siding & Eaves (>= 250 C) -> exposure_threatened
		if temp_c >= TEMP_THREATENED_C:
			if not bool(ex["threatened"]):
				ex["threatened"] = true
				exposure_threatened.emit(str(ex["label"]), str(ex["address"]), wpos, temp_c)
			ex["char_level"] = maxf(float(ex["char_level"]), clampf((temp_c - 220.0) / 160.0, 0.15, 1.0))
			if _visuals_ready:
				ex["smoke_accum"] = float(ex["smoke_accum"]) + dt * (2.5 if not ignited else 4.2)
				while float(ex["smoke_accum"]) >= 1.0:
					ex["smoke_accum"] = float(ex["smoke_accum"]) - 1.0
					var eave_p: Vector3 = Vector3(wpos.x, float(ex["eave_y"]) - 0.25, wpos.z) + (ex["wall_normal"] as Vector3) * 0.44 + (ex["wall_tangent"] as Vector3) * _rng.randf_range(-1.4, 1.4)
					_spawn_smoke_puff(eave_p, 0.55 if not ignited else 0.75, 2.8 if not ignited else 4.2, 5.2, 0.45 if not ignited else 0.82)

		# Stage 3: EXPOSURE BUILDING IGNITES (>= 340 C) -> exposure_ignited
		if not ignited and temp_c >= TEMP_EXPOSURE_IGNITE_C and fuel > 0.05:
			ignited = true
			intensity = 0.52
			ex["ignited"] = true
			ex["char_level"] = maxf(float(ex["char_level"]), 0.65)
			exposure_ignited.emit(str(ex["label"]), str(ex["address"]), wpos)
		elif ignited:
			intensity = clampf(intensity + dt * 0.08 * (1.0 - 0.35 * rain_wetness), 0.25, 1.0)
			fuel = maxf(0.0, fuel - dt * 0.0022 * intensity)
			ex["char_level"] = maxf(float(ex["char_level"]), clampf(0.65 + 0.35 * intensity, 0.0, 1.0))
			if fuel <= 0.01:
				ignited = false
				intensity = 0.0
				ex["ignited"] = false

		ex["temp_c"] = temp_c
		ex["moisture"] = moisture
		ex["intensity"] = intensity
		ex["fuel"] = fuel

	# --- 2. Update Vegetation Targets (Trees, Shrubs, Hedges, Dry Grass & Bark-Dust) ---
	for i in range(_veg_targets.size()):
		var v: Dictionary = _veg_targets[i]
		var vpos: Vector3 = v["pos"]
		var base_flux: float = 0.0
		var boosted_primary: float = 0.0
		var nearest_d: float = float(v["dist_m"])

		for si in range(primary_sources.size()):
			var src: Dictionary = primary_sources[si]
			var d_src: float = _dist_from_source(src, vpos)
			if si == 0:
				nearest_d = d_src
			var q_base: float = compute_radiant_flux_kw_m2(float(src["hrr_kw"]), d_src, 1.0)
			base_flux += q_base
			boosted_primary += q_base * float(src["flashover_boost"])

		var secondary_flux: float = 0.0
		for em: Dictionary in secondary_emitters:
			if str(em["kind"]) == "veg" and int(em["idx"]) == i:
				continue
			var d_em: float = vpos.distance_to(em["pos"] as Vector3)
			if d_em < 14.0:
				secondary_flux += compute_radiant_flux_kw_m2(float(em["hrr_kw"]), d_em, 1.0)

		var total_flux: float = boosted_primary + secondary_flux
		v["dist_m"] = nearest_d
		v["base_flux_kw_m2"] = base_flux
		v["flux_kw_m2"] = total_flux
		peak_flux = maxf(peak_flux, total_flux)

		var is_tree: bool = str(v["kind"]) == "tree"
		var h_eff: float = H_EFF_TREE if is_tree else H_EFF_GRASS_SHRUB
		var c_surf: float = C_SURF_TREE if is_tree else C_SURF_GRASS_SHRUB
		var ign_temp: float = float(v["ign_temp_c"])

		var temp_c: float = float(v["temp_c"])
		var moisture: float = float(v["moisture"])
		var ignited: bool = bool(v["ignited"])
		var intensity: float = float(v["intensity"])
		var fuel: float = float(v["fuel"])

		var q_self: float = ((31.0 if is_tree else 23.0) * intensity) if (ignited and fuel > 0.01) else 0.0
		var step_res: Vector2 = _integrate_surface_temp(
			temp_c, moisture, total_flux, q_self, h_eff, c_surf, rain_wetness, dt
		)
		temp_c = step_res.x
		moisture = step_res.y

		# Scorching & off-gassing vapor before ignition
		if temp_c >= 115.0:
			v["scorched"] = true
			v["scorch_level"] = maxf(float(v["scorch_level"]), clampf((temp_c - 100.0) / 180.0, 0.15, 1.0))
			if _visuals_ready and not ignited and temp_c >= 130.0:
				v["vapor_accum"] = float(v["vapor_accum"]) + dt * 1.4
				while float(v["vapor_accum"]) >= 1.0:
					v["vapor_accum"] = float(v["vapor_accum"]) - 1.0
					_spawn_steam_puff(vpos + Vector3.UP * (1.2 if is_tree else 0.25), 0.30, 1.05, 2.2, 0.26)

		# Ignition
		if not ignited and temp_c >= ign_temp and fuel > 0.05:
			ignited = true
			intensity = 0.58 if is_tree else 0.55
			v["ignited"] = true
			v["scorched"] = true
			v["scorch_level"] = 1.0
			if str(v["cause"]).is_empty():
				v["cause"] = "radiant_heat"
			vegetation_ignited.emit(str(v["label"]), str(v["kind"]), vpos, str(v["cause"]))
		elif ignited:
			intensity = clampf(intensity + dt * (0.12 if is_tree else 0.14) * (1.0 - 0.35 * rain_wetness), 0.22, 1.0)
			fuel = maxf(0.0, fuel - dt * (0.0032 if is_tree else 0.0045) * intensity)
			if _visuals_ready:
				v["smoke_accum"] = float(v["smoke_accum"]) + dt * (3.2 if is_tree else 2.0)
				while float(v["smoke_accum"]) >= 1.0:
					v["smoke_accum"] = float(v["smoke_accum"]) - 1.0
					var top_h: float = float(v["flame_h"]) * (0.75 if is_tree else 0.85)
					_spawn_smoke_puff(vpos + Vector3.UP * top_h, 0.55 if is_tree else 0.38, 3.0 if is_tree else 1.8, 4.4, 0.72 if is_tree else 0.55)
			if fuel <= 0.01:
				ignited = false
				intensity = 0.0
				v["ignited"] = false

		v["temp_c"] = temp_c
		v["moisture"] = moisture
		v["intensity"] = intensity
		v["fuel"] = fuel

	_peak_flux_kw_m2 = peak_flux


func _integrate_surface_temp(
	temp_c: float,
	moisture: float,
	q_inc_kw_m2: float,
	q_self_kw_m2: float,
	h_eff: float,
	c_surf: float,
	rain_wetness: float,
	dt: float
) -> Vector2:
	## Radiative + convective/conductive energy balance with rain-wetness latent drying delay.
	var tk: float = maxf(temp_c + KELVIN_OFFSET, 250.0)
	var tak: float = AMBIENT_C + KELVIN_OFFSET
	var tk2: float = tk * tk
	var tak2: float = tak * tak
	var q_rad_loss: float = SURF_EMISSIVITY * SIGMA_KW * (tk2 * tk2 - tak2 * tak2)
	var q_conv_loss: float = h_eff * (temp_c - AMBIENT_C)
	var q_in: float = SURF_ABSORPTIVITY * q_inc_kw_m2 + q_self_kw_m2
	var q_net: float = q_in - q_conv_loss - q_rad_loss

	# Ambient rain gradually wets exposed surfaces when below boiling
	if rain_wetness > 0.01 and temp_c < 98.0:
		moisture = minf(1.0, moisture + rain_wetness * 0.08 * dt)
	elif rain_wetness <= 0.01 and temp_c < 60.0 and moisture > 0.0:
		moisture = maxf(0.0, moisture - 0.015 * dt)

	# Latent heat vaporization barrier around 100 C while wet
	if moisture > 0.001 and temp_c >= 96.0 and q_net > 0.0:
		var evap_energy_avail: float = q_net * dt
		var evap_energy_needed: float = moisture * RAIN_LATENT_KJ_M2
		if evap_energy_avail < evap_energy_needed:
			moisture = maxf(0.0, moisture - evap_energy_avail / RAIN_LATENT_KJ_M2)
			temp_c = minf(temp_c + (q_net * 0.12 / c_surf) * dt, 104.0)
			return Vector2(temp_c, moisture)
		else:
			var frac_left: float = (evap_energy_avail - evap_energy_needed) / maxf(evap_energy_avail, 1e-4)
			moisture = 0.0
			temp_c += (q_net * frac_left / c_surf) * dt
			return Vector2(clampf(temp_c, AMBIENT_C, 920.0), 0.0)

	temp_c += (q_net / c_surf) * dt
	return Vector2(clampf(temp_c, AMBIENT_C, 920.0), moisture)


# =============================================================================
# FIREFIGHTER EXPOSURE PROTECTION — WATER COOLING CURTAIN
# =============================================================================

func apply_water_cooling(
	hit_pos: Vector3,
	radius_m: float = 4.2,
	gpm: float = 150.0,
	delta: float = 0.05
) -> Dictionary:
	## Cools any exposure wall, burning tree, shrub, or dry grass patch within `radius_m`,
	## spawns billowing white steam when hitting surfaces > 110 C, extinguishes active
	## exposure/vegetation fires once cooled below 150 C (emitting `exposure_saved`),
	## and forwards cooling to linked `bins_ctrl.cool_bins_at(...)`.
	var eff_r: float = maxf(radius_m, 0.5)
	var eff_gpm: float = maxf(gpm, 10.0)
	var eff_dt: float = clampf(delta, 0.001, 1.0)

	# Latent heat cooling power of the hose stream spread over the impact cone (kW/m^2)
	var stream_kw: float = eff_gpm * GPM_TO_KGS * WATER_HVAP_KJ_KG * 0.22
	var footprint_m2: float = maxf(PI * eff_r * eff_r * 0.35, 3.5)
	var base_cool_kw_m2: float = stream_kw / footprint_m2

	var cooled_exp: int = 0
	var cooled_veg: int = 0
	var ext_exp: int = 0
	var ext_veg: int = 0
	var steam_spawned: int = 0
	var saved_labels: Array[String] = []

	# 1. Cool neighboring exposure building walls
	for ex: Dictionary in _exposures:
		var d: float = _dist_to_exposure_wall(hit_pos, ex)
		if d > eff_r:
			continue
		var falloff: float = clampf(1.0 - (d / eff_r) * 0.55, 0.45, 1.0)
		var prev_temp: float = float(ex["temp_c"])
		var dT: float = (base_cool_kw_m2 * falloff / C_SURF_SIDING) * eff_dt
		var new_temp: float = maxf(AMBIENT_C, prev_temp - dT)
		ex["temp_c"] = new_temp
		ex["moisture"] = clampf(float(ex["moisture"]) + 0.45 * eff_dt * (eff_gpm / 150.0), 0.0, 1.0)
		cooled_exp += 1

		if prev_temp > TEMP_STEAM_MIN_C:
			var puffs: int = 3 if prev_temp > 240.0 else 2
			for _k in range(puffs):
				var sp: Vector3 = (ex["wall_pos"] as Vector3) + (ex["wall_normal"] as Vector3) * 0.25 + Vector3(_rng.randf_range(-0.8, 0.8), _rng.randf_range(-0.4, 0.9), _rng.randf_range(-0.8, 0.8))
				_spawn_steam_puff(sp, 0.55, 2.3, 2.4, 0.72)
				steam_spawned += 1

		if bool(ex["ignited"]):
			ex["intensity"] = clampf(float(ex["intensity"]) - 0.55 * falloff * eff_dt * (eff_gpm / 150.0), 0.0, 1.0)
			if new_temp < TEMP_EXTINGUISH_C:
				ex["ignited"] = false
				ex["intensity"] = 0.0
				ex["threatened"] = false
				ext_exp += 1
				var lbl: String = str(ex["label"])
				saved_labels.append(lbl)
				exposure_saved.emit(lbl, ex["wall_pos"] as Vector3)
		elif bool(ex["threatened"]) and new_temp < TEMP_EXTINGUISH_C:
			ex["threatened"] = false

	# 2. Cool vegetation targets (trees, shrubs, hedges, dry grass)
	for v: Dictionary in _veg_targets:
		var vpos: Vector3 = v["pos"]
		var d: float = _dist_to_vegetation(hit_pos, v)
		if d > eff_r:
			continue
		var falloff: float = clampf(1.0 - (d / eff_r) * 0.55, 0.45, 1.0)
		var c_surf: float = C_SURF_TREE if str(v["kind"]) == "tree" else C_SURF_GRASS_SHRUB
		var prev_temp: float = float(v["temp_c"])
		var dT: float = (base_cool_kw_m2 * falloff / c_surf) * eff_dt
		var new_temp: float = maxf(AMBIENT_C, prev_temp - dT)
		v["temp_c"] = new_temp
		v["moisture"] = clampf(float(v["moisture"]) + 0.55 * eff_dt * (eff_gpm / 150.0), 0.0, 1.0)
		cooled_veg += 1

		if prev_temp > TEMP_STEAM_MIN_C:
			var puffs: int = 2
			for _k in range(puffs):
				var sp: Vector3 = vpos + Vector3(_rng.randf_range(-0.6, 0.6), _rng.randf_range(0.2, 1.4), _rng.randf_range(-0.6, 0.6))
				_spawn_steam_puff(sp, 0.45, 1.9, 2.2, 0.68)
				steam_spawned += 1

		if bool(v["ignited"]):
			v["intensity"] = clampf(float(v["intensity"]) - 0.65 * falloff * eff_dt * (eff_gpm / 150.0), 0.0, 1.0)
			if new_temp < TEMP_EXTINGUISH_C:
				v["ignited"] = false
				v["intensity"] = 0.0
				v["hrr_kw"] = 0.0
				ext_veg += 1
				var lbl: String = str(v["label"])
				saved_labels.append(lbl)
				exposure_saved.emit(lbl, vpos)

	# 3. Forward cooling to linked bins_ctrl.cool_bins_at(...)
	var bins_cooled: int = _forward_cool_bins(hit_pos, eff_r, eff_gpm, eff_dt)

	if _visuals_ready and (cooled_exp > 0 or cooled_veg > 0 or steam_spawned > 0):
		_sync_static_visual_buffers()
		_rebuild_light_spots()
		_update_lights()

	return {
		"hit": (cooled_exp + cooled_veg + bins_cooled) > 0,
		"cooled_exposures": cooled_exp,
		"cooled_vegetation": cooled_veg,
		"extinguished_exposures": ext_exp,
		"extinguished_vegetation": ext_veg,
		"saved_labels": saved_labels,
		"steam_spawned": steam_spawned,
		"bins_cooled": bins_cooled,
	}


# =============================================================================
# DIRECT VEGETATION IGNITION (E.G. DOWNED POWERLINE ELECTRICAL ARC)
# =============================================================================

func ignite_vegetation_at(world_pos: Vector3, cause: String = "arc", rain_wetness: float = 0.0) -> Dictionary:
	## Directly ignites nearby DRY off-road vegetation (grass/shrub/tree) from a downed powerline arc.
	## Real-world physics: wet surfaces and bare road asphalt NEVER catch fire from a downed wire!
	if rain_wetness >= 0.30:
		return {"ignited": false, "reason": "wet_surface"}
	var ground_y: float = world_data.sample_height(world_pos.x, world_pos.z) if world_data != null else world_pos.y
	var target_pos: Vector3 = Vector3(world_pos.x, ground_y, world_pos.z)

	# 1. Reuse existing tracked off-road vegetation target within 3.8 m if present
	var chosen: Dictionary = {}
	var best_d: float = 3.8
	for v: Dictionary in _veg_targets:
		var d: float = Vector2(float((v["pos"] as Vector3).x) - world_pos.x, float((v["pos"] as Vector3).z) - world_pos.z).length()
		if d < best_d:
			best_d = d
			chosen = v

	# 2. Otherwise ONLY ignite real indexed off-road GIS vegetation within 3.8 m (NEVER fake grass on asphalt!)
	if chosen.is_empty():
		chosen = _find_nearest_indexed_veg(target_pos, 3.8)
		if chosen.is_empty():
			return {"ignited": false, "reason": "non_combustible_surface"}
		# Respect target pool cap (evict coolest unignited non-arc target if over cap)
		if _veg_targets.size() >= MAX_VEG_TARGETS + MAX_ARC_VEG_EXTRA:
			var evict_idx: int = -1
			var lowest_t: float = 1e9
			for i in range(_veg_targets.size()):
				var cand: Dictionary = _veg_targets[i]
				if not bool(cand["ignited"]) and float(cand["temp_c"]) < lowest_t:
					lowest_t = float(cand["temp_c"])
					evict_idx = i
			if evict_idx >= 0:
				_veg_targets.remove_at(evict_idx)
		_veg_targets.append(chosen)

	chosen["temp_c"] = maxf(float(chosen["temp_c"]), 360.0)
	chosen["moisture"] = 0.0
	chosen["scorched"] = true
	chosen["scorch_level"] = 1.0
	chosen["ignited"] = true
	chosen["intensity"] = maxf(float(chosen["intensity"]), 0.72)
	chosen["fuel"] = maxf(float(chosen["fuel"]), 0.85)
	chosen["hrr_kw"] = float(chosen["hrr_cap_kw"]) * float(chosen["intensity"])
	chosen["cause"] = cause

	vegetation_ignited.emit(str(chosen["label"]), str(chosen["kind"]), chosen["pos"] as Vector3, cause)
	if _visuals_ready:
		_spawn_smoke_puff((chosen["pos"] as Vector3) + Vector3.UP * 0.7, 0.45, 2.0, 3.8, 0.65)
		_sync_static_visual_buffers()
		_rebuild_light_spots()
		_update_lights()

	return {
		"ignited": true,
		"label": str(chosen["label"]),
		"kind": str(chosen["kind"]),
		"pos": chosen["pos"] as Vector3,
		"cause": cause,
		"temp_c": float(chosen["temp_c"]),
		"hrr_kw": float(chosen["hrr_kw"]),
	}


# =============================================================================
# TELEMETRY & RESET
# =============================================================================

func get_exposure_summary() -> Dictionary:
	## Complete real-time telemetry for HUD, Chief C4 advisories, and verification.
	var max_temp: float = AMBIENT_C
	var heated_count: int = 0
	var melting_count: int = 0
	var threatened_count: int = 0
	var ignited_buildings: int = 0
	var ignited_trees: int = 0
	var ignited_shrubs_grass: int = 0
	var peak_flux: float = _peak_flux_kw_m2

	var exp_list: Array[Dictionary] = []
	for ex: Dictionary in _exposures:
		var t: float = float(ex["temp_c"])
		var f: float = float(ex["flux_kw_m2"])
		max_temp = maxf(max_temp, t)
		peak_flux = maxf(peak_flux, f)
		if t >= 45.0 or f >= 1.0:
			heated_count += 1
		if bool(ex["blistering"]) or t >= TEMP_BLISTER_C:
			melting_count += 1
		if bool(ex["threatened"]) or t >= TEMP_THREATENED_C:
			threatened_count += 1
		if bool(ex["ignited"]):
			ignited_buildings += 1
		exp_list.append({
			"label": str(ex["label"]),
			"address": str(ex["address"]),
			"wall_pos": ex["wall_pos"],
			"wall_normal": ex["wall_normal"],
			"dist_m": float(ex["dist_m"]),
			"base_flux_kw_m2": float(ex["base_flux_kw_m2"]),
			"flux_kw_m2": f,
			"temp_c": t,
			"blistering": bool(ex["blistering"]),
			"threatened": bool(ex["threatened"]),
			"ignited": bool(ex["ignited"]),
			"intensity": float(ex["intensity"]),
		})

	var veg_list: Array[Dictionary] = []
	for v: Dictionary in _veg_targets:
		var t: float = float(v["temp_c"])
		var f: float = float(v["flux_kw_m2"])
		peak_flux = maxf(peak_flux, f)
		if bool(v["ignited"]):
			if str(v["kind"]) == "tree":
				ignited_trees += 1
			else:
				ignited_shrubs_grass += 1
		veg_list.append({
			"label": str(v["label"]),
			"kind": str(v["kind"]),
			"pos": v["pos"],
			"dist_m": float(v["dist_m"]),
			"base_flux_kw_m2": float(v["base_flux_kw_m2"]),
			"flux_kw_m2": f,
			"temp_c": t,
			"scorched": bool(v["scorched"]),
			"ignited": bool(v["ignited"]),
			"intensity": float(v["intensity"]),
			"hrr_kw": float(v["hrr_kw"]),
			"cause": str(v["cause"]),
		})

	return {
		"active_exposures_count": _exposures.size(),
		"heated_exposures_count": heated_count,
		"max_exposure_temp_c": max_temp,
		"melting_count": melting_count,
		"threatened_count": threatened_count,
		"ignited_buildings": ignited_buildings,
		"ignited_trees": ignited_trees,
		"ignited_shrubs_grass": ignited_shrubs_grass,
		"ignited_trees_grass": ignited_trees + ignited_shrubs_grass,
		"tracked_vegetation_count": _veg_targets.size(),
		"peak_flux_kw_m2": peak_flux,
		"active_lights_count": _active_lights_count,
		"active_flames_count": _active_flames_count,
		"draw_calls_active": get_draw_call_count(),
		"exposures": exp_list,
		"vegetation": veg_list,
		"firefighter_physiology": get_firefighter_physiology(),
	}


func get_exposures() -> Array[Dictionary]:
	return get_exposure_summary()["exposures"]


func get_vegetation_targets() -> Array[Dictionary]:
	return get_exposure_summary()["vegetation"]


func get_draw_call_count() -> int:
	var n: int = 0
	for mm: MultiMeshInstance3D in [_wall_scorch_mm, _ground_scorch_mm, _flame_mm, _smoke_mm, _steam_mm]:
		if mm != null and mm.visible:
			n += 1
	return n


func reset_all() -> void:
	## Cleanly clears all active exposures, vegetation fires, scorch decals, flames, smoke, steam, and lights.
	_init_firefighter_physiology()
	_exposures.clear()
	_veg_targets.clear()
	_fire_building_obb.clear()
	_manual_fire.clear()
	_vehicle_fires.clear()
	_other_fires.clear()
	_last_scan_pos = Vector3(1e9, 0.0, 1e9)
	_scan_valid = false
	_sim_accum = 0.0
	_visual_accum = 0.0
	_peak_flux_kw_m2 = 0.0
	_active_lights_count = 0
	_active_flames_count = 0

	for p: Dictionary in _smoke_puffs:
		p["life"] = 0.0
		p["age"] = 0.0
	for p: Dictionary in _steam_puffs:
		p["life"] = 0.0
		p["age"] = 0.0
	_smoke_next = 0
	_steam_next = 0
	_smoke_active_hint = false
	_steam_active_hint = false
	_cached_light_spots.clear()

	for mm: MultiMeshInstance3D in [_wall_scorch_mm, _ground_scorch_mm, _flame_mm, _smoke_mm, _steam_mm]:
		if mm != null:
			mm.visible = false
			if mm.multimesh != null:
				mm.multimesh.visible_instance_count = 0

	for l: OmniLight3D in _lights:
		if l != null:
			l.visible = false
			l.light_energy = 0.0


# =============================================================================
# WORLD GEOMETRY INDEXING (COMPACT SPATIAL HASHES)
# =============================================================================

func _index_world_data(instances: Dictionary) -> void:
	_bldg_grid.clear()
	_tree_grid.clear()
	_shrub_grid.clear()
	_grass_grid.clear()
	_address_hash.clear()
	_indexed_bldg_count = 0
	_indexed_veg_count = 0

	# 1. Load street addresses from interior_floorplans.json
	var fp: Dictionary = _load_json(FLOORPLANS_PATH)
	for rec_key: String in ["buildings", "shells"]:
		for r in fp.get(rec_key, []):
			if typeof(r) != TYPE_DICTIONARY:
				continue
			var addr: String = str(r.get("address", "")).strip_edges()
			if not addr.is_empty():
				var k := Vector2i(roundi(float(r.get("gx", 0.0))), roundi(float(r.get("gz", 0.0))))
				_address_hash[k] = addr

	# 2. Obtain building OBBs & vegetation arrays from passed instances, world_data, or sim_v4_instances.json
	var data: Dictionary = instances
	if data.is_empty() and world_data != null:
		var wd_obbs: Variant = world_data.get("building_obbs")
		if typeof(wd_obbs) == TYPE_ARRAY and not (wd_obbs as Array).is_empty():
			data = {"building_obbs": wd_obbs}
			var wd_walkins: Variant = world_data.get("walkin_colliders")
			if typeof(wd_walkins) == TYPE_ARRAY:
				data["walkin_colliders"] = wd_walkins
	if data.is_empty() or (not data.has("building_obbs") and not data.has("walkin_colliders")):
		data = _load_json(INSTANCES_PATH)

	# Index walk-in buildings first (hero street buildings with exact eave heights), then building_obbs
	for key: String in ["walkin_colliders", "building_obbs"]:
		var is_walkin: bool = (key == "walkin_colliders")
		for b in data.get(key, []):
			if typeof(b) != TYPE_ARRAY or (b as Array).size() < 7:
				continue
			var arr: Array = b
			var gx: float = float(arr[0])
			var gz: float = float(arr[1])
			var y0: float = float(arr[5])
			var y_eave: float = float(arr[6]) if is_walkin else maxf(y0 + 3.0, float(arr[6]) - 0.9)
			var rec: Array = [gx, gz, float(arr[2]), float(arr[3]), float(arr[4]), y0, y_eave, 1 if is_walkin else 0]
			_put_grid(_bldg_grid, gx, gz, rec)
			_indexed_bldg_count += 1

	# Index real trees (conifers + broadleaves)
	for t in data.get("conifers", []):
		if typeof(t) == TYPE_ARRAY and (t as Array).size() >= 4:
			var a: Array = t
			_put_grid(_tree_grid, float(a[0]), float(a[2]), [1, float(a[0]), float(a[1]), float(a[2]), float(a[3])])
			_indexed_veg_count += 1
	for t in data.get("broadleaves", []):
		if typeof(t) == TYPE_ARRAY and (t as Array).size() >= 4:
			var a: Array = t
			_put_grid(_tree_grid, float(a[0]), float(a[2]), [0, float(a[0]), float(a[1]), float(a[2]), float(a[3])])
			_indexed_veg_count += 1

	# Index real shrubs & hedges
	for pair: Array in [["hedges_arborvitae", 2], ["hedges_boxwood", 1], ["bushes", 0]]:
		var sub: int = int(pair[1])
		for s in data.get(str(pair[0]), []):
			if typeof(s) == TYPE_ARRAY and (s as Array).size() >= 5:
				var a: Array = s
				_put_grid(_shrub_grid, float(a[0]), float(a[2]), [sub, float(a[0]), float(a[1]), float(a[2]), float(a[4])])
				_indexed_veg_count += 1

	# Index real bark-dust beds & dry grass tufts
	for pair: Array in [["bark_beds", 1], ["grass_tufts", 0]]:
		var sub: int = int(pair[1])
		for g in data.get(str(pair[0]), []):
			if typeof(g) == TYPE_ARRAY and (g as Array).size() >= 4:
				var a: Array = g
				var sc: float = float(a[4]) if a.size() >= 5 else float(a[3])
				_put_grid(_grass_grid, float(a[0]), float(a[2]), [sub, float(a[0]), float(a[1]), float(a[2]), sc])
				_indexed_veg_count += 1


func _put_grid(grid: Dictionary, gx: float, gz: float, item: Array) -> void:
	var k := Vector2i(floori(gx / CELL_SIZE), floori(gz / CELL_SIZE))
	if not grid.has(k):
		grid[k] = [item]
	else:
		(grid[k] as Array).append(item)


func _query_grid(grid: Dictionary, gx: float, gz: float, radius_m: float) -> Array:
	var out: Array = []
	var c_rad: int = maxi(1, ceili(radius_m / CELL_SIZE))
	var cx0: int = floori(gx / CELL_SIZE)
	var cz0: int = floori(gz / CELL_SIZE)
	for dx in range(-c_rad, c_rad + 1):
		for dz in range(-c_rad, c_rad + 1):
			var bucket: Variant = grid.get(Vector2i(cx0 + dx, cz0 + dz), null)
			if bucket != null:
				out.append_array(bucket as Array)
	return out


func _load_json(path: String) -> Dictionary:
	if not FileAccess.file_exists(path):
		return {}
	var parsed: Variant = JSON.parse_string(FileAccess.get_file_as_string(path))
	return parsed if typeof(parsed) == TYPE_DICTIONARY else {}


# =============================================================================
# FIRE SOURCE COLLECTION & EXPOSURE / VEGETATION DISCOVERY
# =============================================================================

func _collect_primary_fire_sources() -> Array[Dictionary]:
	var sources: Array[Dictionary] = []

	# 1. Manual fire source (highest priority when explicitly staged)
	if not _manual_fire.is_empty() and float(_manual_fire.get("hrr_kw", 0.0)) > 1.0:
		var fo: bool = bool(_manual_fire.get("flashover", false))
		sources.append({
			"pos": _manual_fire["pos"] as Vector3,
			"hrr_kw": float(_manual_fire["hrr_kw"]),
			"flashover_boost": FLASHOVER_BOOST_MAX if fo else 1.0,
			"is_structure": true,
			"half_extents": _manual_fire.get("half_extents", Vector2.ZERO),
			"radius_m": 0.0,
			"label": str(_manual_fire.get("label", "")),
		})

	# 2. Active FirePropagationEngine structure fire
	if fire_engine != null and is_instance_valid(fire_engine):
		var vvdc: Dictionary = fire_engine.call("get_vvdc_state") if fire_engine.has_method("get_vvdc_state") else {}
		var status: Dictionary = fire_engine.call("get_fire_status") if fire_engine.has_method("get_fire_status") else {}
		var active: bool = bool(vvdc.get("active", status.get("active", false)))
		var extinguished: bool = bool(vvdc.get("extinguished", status.get("extinguished", false)))
		if active and not extinguished:
			var hrr_kw: float = float(vvdc.get("hrr_kw", status.get("hrr_kw", 0.0)))
			if hrr_kw <= 0.1:
				var zd: Variant = fire_engine.get("zone_dynamics")
				if zd != null:
					var zd_hrr: Variant = zd.get("hrr_kw")
					if typeof(zd_hrr) in [TYPE_FLOAT, TYPE_INT]:
						hrr_kw = maxf(hrr_kw, float(zd_hrr))
			if hrr_kw <= 0.1:
				var active_cells: int = int(status.get("active_cells", 0))
				if active_cells > 0:
					hrr_kw = float(active_cells) * 180.0
			if hrr_kw > 1.0:
				var fpos: Vector3 = Vector3.ZERO
				var half_ext: Vector2 = Vector2.ZERO
				if fire_engine.has_method("get_active_compartment_info"):
					var ci: Dictionary = fire_engine.call("get_active_compartment_info")
					var fr: Transform3D = ci.get("frame", Transform3D.IDENTITY)
					fpos = fr.origin
					half_ext = ci.get("half", Vector2.ZERO)
				elif fire_engine.has_method("get_fire_center"):
					fpos = fire_engine.call("get_fire_center")
				elif fire_engine is Node3D:
					fpos = (fire_engine as Node3D).global_position

				var flash_boost: float = _compute_flashover_boost(vvdc, status)
				sources.append({
					"pos": fpos,
					"hrr_kw": hrr_kw,
					"flashover_boost": flash_boost,
					"is_structure": true,
					"half_extents": half_ext,
					"radius_m": 0.0,
					"label": str(vvdc.get("address", status.get("address", ""))),
					"from": "engine",
				})

	# 3. Registered manual vehicle fires
	for vid: String in _vehicle_fires.keys():
		var vf: Dictionary = _vehicle_fires[vid]
		sources.append({
			"pos": vf["pos"] as Vector3,
			"hrr_kw": float(vf["hrr_kw"]),
			"flashover_boost": FLASHOVER_BOOST_MAX if bool(vf.get("flashover", false)) else 1.0,
			"is_structure": false,
			"half_extents": Vector2.ZERO,
			"radius_m": float(vf.get("radius_m", 1.8)),
			"label": "VEHICLE FIRE",
		})

	# 4. Linked WorldDestructionAndFire outdoor/car fires
	if world_fx != null and is_instance_valid(world_fx) and world_fx.has_method("get_world_fires"):
		var wf_list: Variant = world_fx.call("get_world_fires")
		if typeof(wf_list) == TYPE_ARRAY:
			for wf in (wf_list as Array):
				if typeof(wf) != TYPE_DICTIONARY:
					continue
				var inten: float = float(wf.get("intensity", 0.0))
				if inten < 0.08:
					continue
				var kind: String = str(wf.get("kind", ""))
				var base_kw: float = 2400.0 if kind == "car" else (900.0 if kind == "tree" else 480.0)
				sources.append({
					"pos": wf.get("pos", Vector3.ZERO) as Vector3,
					"hrr_kw": base_kw * inten,
					"flashover_boost": 1.15 if (kind == "car" and inten > 0.75) else 1.0,
					"is_structure": false,
					"half_extents": Vector2.ZERO,
					"radius_m": 1.8 if kind == "car" else 0.9,
					"label": str(wf.get("label", kind.to_upper())),
					"from": "world",
				})

	# 5. Linked VehicleCrashPhysics engine-bay fires
	if crash_physics != null and is_instance_valid(crash_physics) and crash_physics.has_method("get_vehicle_fires"):
		var cf_list: Variant = crash_physics.call("get_vehicle_fires")
		if typeof(cf_list) == TYPE_ARRAY:
			for cf in (cf_list as Array):
				if typeof(cf) != TYPE_DICTIONARY:
					continue
				var inten: float = float(cf.get("intensity", 0.0))
				if inten < 0.08:
					continue
				sources.append({
					"pos": cf.get("pos", Vector3.ZERO) as Vector3,
					"hrr_kw": 2200.0 * inten,
					"flashover_boost": 1.15 if inten > 0.75 else 1.0,
					"is_structure": false,
					"half_extents": Vector2.ZERO,
					"radius_m": 1.8,
					"label": str(cf.get("desc", "VEHICLE FIRE")),
					"from": "wreck",
				})

	return sources


func _compute_flashover_boost(vvdc: Dictionary, status: Dictionary) -> float:
	var is_fo: bool = bool(vvdc.get("flashover_active", false)) or bool(status.get("flashover", false))
	var stage: String = str(vvdc.get("stage", status.get("stage", ""))).to_upper()
	if is_fo or stage in ["FLASHOVER", "POST_FLASHOVER", "FULLY_DEVELOPED", "BACKDRAFT"]:
		return FLASHOVER_BOOST_MAX
	var glow: float = float(vvdc.get("fire_glow_intensity", 0.0))
	var open_flames: bool = bool(vvdc.get("open_flames", false))
	if open_flames:
		return lerpf(1.15, FLASHOVER_BOOST_MAX, clampf(glow, 0.0, 1.0))
	if glow > 0.65:
		return lerpf(1.0, 1.25, clampf((glow - 0.65) / 0.35, 0.0, 1.0))
	return 1.0


func _refresh_exposure_scan(primary_source: Dictionary, rain_wetness: float = 0.0) -> void:
	## Discovers neighboring exposure buildings (within 26 m, excluding the fire building itself)
	## and up to 12 nearby vegetation targets (within 22 m: real trees, shrubs, hedges & dry grass).
	var fpos: Vector3 = primary_source["pos"] as Vector3
	_last_scan_pos = fpos
	_scan_valid = true

	# Resolve fire building OBB from spatial hash (when structure fire)
	_fire_building_obb.clear()
	var nearby_bldgs: Array = _query_grid(_bldg_grid, fpos.x, fpos.z, EXPOSURE_SCAN_RADIUS_M + 18.0)

	var best_fire_b: Array = []
	if bool(primary_source.get("is_structure", false)):
		var best_fd: float = 4.5
		for rec in nearby_bldgs:
			var b: Array = rec
			var d: float = _point_to_obb_distance_2d(b, fpos.x, fpos.z)
			if d < best_fd:
				best_fd = d
				best_fire_b = b
		if not best_fire_b.is_empty():
			_fire_building_obb = {
				"raw": best_fire_b,
				"gx": float(best_fire_b[0]),
				"gz": float(best_fire_b[1]),
				"lu": float(best_fire_b[2]),
				"lv": float(best_fire_b[3]),
				"yaw": float(best_fire_b[4]),
				"y0": float(best_fire_b[5]),
				"eave": float(best_fire_b[6]),
			}

	var anchor_x: float = float(_fire_building_obb.get("gx", fpos.x))
	var anchor_z: float = float(_fire_building_obb.get("gz", fpos.z))
	var side_a_dir: Vector3 = _resolve_side_a_direction(anchor_x, anchor_z)
	var side_b_dir: Vector3 = Vector3(-side_a_dir.z, 0.0, side_a_dir.x)
	var side_c_dir: Vector3 = -side_a_dir
	var side_d_dir: Vector3 = -side_b_dir

	# --- Discover neighboring exposure buildings within 26 m ---
	var candidates: Array[Dictionary] = []
	var seen_centers: Array[Vector2] = []
	for rec in nearby_bldgs:
		var b: Array = rec
		var bx: float = float(b[0])
		var bz: float = float(b[1])
		# Strictly exclude the burning building itself (and nested podium/shell duplicates)
		if not best_fire_b.is_empty():
			if absf(bx - float(best_fire_b[0])) < 1.8 and absf(bz - float(best_fire_b[1])) < 1.8:
				continue
			if _point_to_obb_distance_2d(b, fpos.x, fpos.z) <= 0.1:
				continue
		# Deduplicate walkin vs building_obb overlap
		var dup: bool = false
		for sc: Vector2 in seen_centers:
			if absf(sc.x - bx) < 1.8 and absf(sc.y - bz) < 1.8:
				dup = true
				break
		if dup:
			continue

		var ctr_dist: float = Vector2(bx - anchor_x, bz - anchor_z).length()
		if ctr_dist > EXPOSURE_SCAN_RADIUS_M + maxf(float(b[2]), float(b[3])) * 0.5:
			continue

		var geom: Dictionary = _compute_facing_wall_geometry(best_fire_b, fpos, b)
		var wall_dist: float = float(geom["dist_m"])
		if wall_dist > EXPOSURE_SCAN_RADIUS_M or ctr_dist > EXPOSURE_SCAN_RADIUS_M + 4.0:
			continue

		seen_centers.append(Vector2(bx, bz))

		# Determine tactical quadrant (EXPOSURE B / D / C / A)
		var rel: Vector3 = Vector3(bx - anchor_x, 0.0, bz - anchor_z).normalized()
		var dots: Array = [
			[rel.dot(side_b_dir), "B"],
			[rel.dot(side_d_dir), "D"],
			[rel.dot(side_c_dir), "C"],
			[rel.dot(side_a_dir), "A"],
		]
		var best_quad: String = "B"
		var best_dot: float = -2.0
		for dp: Array in dots:
			if float(dp[0]) > best_dot:
				best_dot = float(dp[0])
				best_quad = str(dp[1])

		var addr: String = _resolve_building_address(bx, bz)
		candidates.append({
			"raw": b,
			"quad": best_quad,
			"address": addr,
			"wall_pos": geom["wall_pos"],
			"wall_normal": geom["wall_normal"],
			"wall_tangent": geom["wall_tangent"],
			"wall_len": float(geom["wall_len"]),
			"dist_m": wall_dist,
			"y0": float(b[5]),
			"eave_y": _drawn_eave_y(b),
		})

	candidates.sort_custom(func(a: Dictionary, b: Dictionary) -> bool:
		return float(a["dist_m"]) < float(b["dist_m"])
	)

	# Preserve thermal state of already-tracked exposures if still nearby; rebuild list cleanly
	var old_by_key: Dictionary = {}
	for ex: Dictionary in _exposures:
		old_by_key[str(ex["key"])] = ex

	var next_exposures: Array[Dictionary] = []
	var quad_counts: Dictionary = {"A": 0, "B": 0, "C": 0, "D": 0}
	for c: Dictionary in candidates:
		if next_exposures.size() >= MAX_EXPOSURE_BUILDINGS:
			break
		var q: String = str(c["quad"])
		var qc: int = int(quad_counts[q]) + 1
		quad_counts[q] = qc
		var label: String = ("EXPOSURE %s" % q) if qc == 1 else ("EXPOSURE %s%d" % [q, qc])
		var raw: Array = c["raw"]
		var key: String = "%.1f_%.1f" % [float(raw[0]), float(raw[1])]
		if old_by_key.has(key):
			var kept: Dictionary = old_by_key[key]
			kept["label"] = label
			kept["wall_pos"] = c["wall_pos"]
			kept["wall_normal"] = c["wall_normal"]
			kept["wall_tangent"] = c["wall_tangent"]
			kept["dist_m"] = c["dist_m"]
			next_exposures.append(kept)
		else:
			var w_len: float = float(c["wall_len"])
			var h_wall: float = maxf(float(c["eave_y"]) - float(c["y0"]), 3.0)
			next_exposures.append({
				"key": key,
				"label": label,
				"address": str(c["address"]),
				"wall_pos": c["wall_pos"] as Vector3,
				"wall_normal": c["wall_normal"] as Vector3,
				"wall_tangent": c["wall_tangent"] as Vector3,
				"patch_w": clampf(w_len * 0.52, 2.8, 7.2),
				"patch_h": clampf(h_wall * 0.72, 2.3, 4.6),
				"y0": float(c["y0"]),
				"eave_y": float(c["eave_y"]),
				"dist_m": float(c["dist_m"]),
				"base_flux_kw_m2": 0.0,
				"flux_kw_m2": 0.0,
				"temp_c": AMBIENT_C,
				"moisture": clampf(rain_wetness * 0.75, 0.0, 1.0),
				"blistering": false,
				"blister_level": 0.0,
				"char_level": 0.0,
				"threatened": false,
				"ignited": false,
				"intensity": 0.0,
				"fuel": 1.0,
				"seed": _rng.randf_range(0.5, 95.0),
				"vapor_accum": 0.0,
				"smoke_accum": 0.0,
			})
	_exposures = next_exposures

	# --- Discover up to 12 nearby vegetation targets (trees, shrubs/hedges & dry grass/bark-dust) ---
	_discover_vegetation_targets(best_fire_b, fpos, nearby_bldgs, rain_wetness)


func _discover_vegetation_targets(fire_b: Array, fpos: Vector3, nearby_bldgs: Array, rain_wetness: float = 0.0) -> void:
	# Retain any already-ignited vegetation targets (e.g. from electrical arcs)
	var kept_ignited: Array[Dictionary] = []
	for v: Dictionary in _veg_targets:
		if bool(v["ignited"]):
			kept_ignited.append(v)

	var tree_cands: Array[Dictionary] = []
	var shrub_cands: Array[Dictionary] = []
	var grass_cands: Array[Dictionary] = []

	for t in _query_grid(_tree_grid, fpos.x, fpos.z, VEG_SCAN_RADIUS_M):
		var a: Array = t
		var p := Vector3(float(a[1]), float(a[2]), float(a[3]))
		var d: float = _dist_to_fire_envelope(fire_b, fpos, p)
		if d > VEG_SCAN_RADIUS_M:
			continue
		var is_conifer: bool = int(a[0]) == 1
		var tree_h: float = float(a[4])
		var flame_h: float = clampf(tree_h * 0.28, 3.2, 6.8)
		var hrr_cap: float = lerpf(520.0, 900.0, clampf((tree_h - 10.0) / 14.0, 0.0, 1.0)) if is_conifer else lerpf(420.0, 740.0, clampf((tree_h - 8.0) / 12.0, 0.0, 1.0))
		tree_cands.append(_make_veg_target(
			"DOUGLAS FIR" if is_conifer else "STREET TREE",
			"tree",
			p,
			Vector3.UP,
			d,
			flame_h,
			hrr_cap,
			TEMP_TREE_IGNITE_C if is_conifer else TEMP_TREE_IGNITE_C + 10.0
		))

	for s in _query_grid(_shrub_grid, fpos.x, fpos.z, VEG_SCAN_RADIUS_M):
		var a: Array = s
		var p := Vector3(float(a[1]), float(a[2]), float(a[3]))
		var d: float = _dist_to_fire_envelope(fire_b, fpos, p)
		if d > VEG_SCAN_RADIUS_M:
			continue
		var sub: int = int(a[0])
		var lbl: String = "ARBORVITAE HEDGE" if sub == 2 else ("BOXWOOD HEDGE" if sub == 1 else "YARD SHRUB")
		var norm: Vector3 = world_data.sample_normal(p.x, p.z) if world_data != null else Vector3.UP
		shrub_cands.append(_make_veg_target(
			lbl,
			"shrub",
			p,
			norm,
			d,
			clampf(0.95 + 0.35 * float(a[4]), 0.85, 1.40),
			460.0 if sub == 2 else 380.0,
			TEMP_SHRUB_IGNITE_C
		))

	for g in _query_grid(_grass_grid, fpos.x, fpos.z, VEG_SCAN_RADIUS_M):
		var a: Array = g
		var p := Vector3(float(a[1]), float(a[2]), float(a[3]))
		var d: float = _dist_to_fire_envelope(fire_b, fpos, p)
		if d > VEG_SCAN_RADIUS_M:
			continue
		var sub: int = int(a[0])
		var norm: Vector3 = world_data.sample_normal(p.x, p.z) if world_data != null else Vector3.UP
		grass_cands.append(_make_veg_target(
			"BARK-DUST BED" if sub == 1 else "DRY GRASS STRIP",
			"grass",
			p,
			norm,
			d,
			clampf(0.65 + 0.35 * float(a[4]), 0.60, 1.25),
			360.0,
			TEMP_GRASS_IGNITE_C
		))

	# Add deterministic yard dry-grass & foundation brush strips around the fire lot perimeter
	# (always ensuring realistic yard grass exists within radiant spread distance without sitting inside buildings)
	var yard_pts: Array[Vector3] = _generate_yard_grass_points(fire_b, fpos, nearby_bldgs)
	for yp: Vector3 in yard_pts:
		var d: float = _dist_to_fire_envelope(fire_b, fpos, yp)
		var norm: Vector3 = world_data.sample_normal(yp.x, yp.z) if world_data != null else Vector3.UP
		grass_cands.append(_make_veg_target(
			"DRY YARD GRASS",
			"grass",
			yp,
			norm,
			d,
			0.85,
			350.0,
			TEMP_GRASS_IGNITE_C
		))

	var by_dist := func(a: Dictionary, b: Dictionary) -> bool:
		return float(a["dist_m"]) < float(b["dist_m"])
	tree_cands.sort_custom(by_dist)
	shrub_cands.sort_custom(by_dist)
	grass_cands.sort_custom(by_dist)

	# Balanced selection up to MAX_VEG_TARGETS (12): closest 4 trees + 4 shrubs + 4 dry-grass/bark strips,
	# then fill any unused slots with nearest remaining vegetation.
	var picked: Array[Dictionary] = []
	picked.append_array(kept_ignited)

	var add_unique := func(pool: Array[Dictionary], quota: int) -> void:
		var added: int = 0
		for item: Dictionary in pool:
			if added >= quota or picked.size() >= MAX_VEG_TARGETS:
				break
			var ip: Vector3 = item["pos"]
			var too_close: bool = false
			for ex: Dictionary in picked:
				if ip.distance_squared_to(ex["pos"] as Vector3) < 2.25:
					too_close = true
					break
			if not too_close:
				picked.append(item)
				added += 1

	add_unique.call(tree_cands, 4)
	add_unique.call(shrub_cands, 4)
	add_unique.call(grass_cands, 4)

	# Backfill remaining slots up to 12 with closest vegetation of any type
	if picked.size() < MAX_VEG_TARGETS:
		var rest: Array[Dictionary] = []
		rest.append_array(tree_cands)
		rest.append_array(shrub_cands)
		rest.append_array(grass_cands)
		rest.sort_custom(by_dist)
		add_unique.call(rest, MAX_VEG_TARGETS - picked.size())

	var init_m: float = clampf(rain_wetness * 0.75, 0.0, 1.0)
	if init_m > 0.001:
		for item: Dictionary in picked:
			if not bool(item["ignited"]):
				item["moisture"] = maxf(float(item["moisture"]), init_m)
	_veg_targets = picked


func _generate_yard_grass_points(fire_b: Array, fpos: Vector3, nearby_bldgs: Array) -> Array[Vector3]:
	var out: Array[Vector3] = []
	var offsets: Array[Vector2] = []
	var cx: float = fpos.x
	var cz: float = fpos.z
	var yaw: float = 0.0
	if not fire_b.is_empty():
		cx = float(fire_b[0])
		cz = float(fire_b[1])
		yaw = float(fire_b[4])
		var hu: float = float(fire_b[2]) * 0.5
		var hv: float = float(fire_b[3]) * 0.5
		offsets = [
			Vector2(hu + 1.85, -hv * 0.45),
			Vector2(hu + 1.85, hv * 0.45),
			Vector2(0.0, hv + 1.65),
			Vector2(0.0, -(hv + 1.65)),
			Vector2(-(hu + 2.0), 0.0),
		]
	else:
		offsets = [
			Vector2(2.6, 0.0),
			Vector2(-2.6, 0.0),
			Vector2(0.0, 2.6),
			Vector2(0.0, -2.6),
		]

	var c: float = cos(yaw)
	var s: float = sin(yaw)
	for off: Vector2 in offsets:
		var wx: float = cx + off.x * c + off.y * s
		var wz: float = cz - off.x * s + off.y * c
		# Skip if inside any building OBB
		var blocked: bool = false
		for rec in nearby_bldgs:
			if _point_to_obb_distance_2d(rec as Array, wx, wz) < 0.35:
				blocked = true
				break
		if blocked:
			continue
		var gy: float = world_data.sample_height(wx, wz) if world_data != null else fpos.y
		out.append(Vector3(wx, gy, wz))
	return out


func _find_nearest_indexed_veg(pos: Vector3, max_radius: float) -> Dictionary:
	var best: Dictionary = {}
	var best_d: float = max_radius
	for s in _query_grid(_shrub_grid, pos.x, pos.z, max_radius):
		var a: Array = s
		var p := Vector3(float(a[1]), float(a[2]), float(a[3]))
		var d: float = Vector2(p.x - pos.x, p.z - pos.z).length()
		if d < best_d:
			best_d = d
			var sub: int = int(a[0])
			var norm: Vector3 = world_data.sample_normal(p.x, p.z) if world_data != null else Vector3.UP
			best = _make_veg_target(
				"ARBORVITAE HEDGE" if sub == 2 else "YARD SHRUB",
				"shrub", p, norm, d, 1.2, 420.0, TEMP_SHRUB_IGNITE_C
			)
	for g in _query_grid(_grass_grid, pos.x, pos.z, max_radius):
		var a: Array = g
		var p := Vector3(float(a[1]), float(a[2]), float(a[3]))
		var d: float = Vector2(p.x - pos.x, p.z - pos.z).length()
		if d < best_d:
			best_d = d
			var norm: Vector3 = world_data.sample_normal(p.x, p.z) if world_data != null else Vector3.UP
			best = _make_veg_target("DRY GRASS STRIP", "grass", p, norm, d, 0.9, 360.0, TEMP_GRASS_IGNITE_C)
	for t in _query_grid(_tree_grid, pos.x, pos.z, max_radius):
		var a: Array = t
		var p := Vector3(float(a[1]), float(a[2]), float(a[3]))
		var d: float = Vector2(p.x - pos.x, p.z - pos.z).length()
		if d < best_d:
			best_d = d
			var is_conifer: bool = int(a[0]) == 1
			var fh: float = clampf(float(a[4]) * 0.28, 3.2, 6.8)
			best = _make_veg_target(
				"DOUGLAS FIR" if is_conifer else "STREET TREE",
				"tree", p, Vector3.UP, d, fh, 780.0 if is_conifer else 620.0, TEMP_TREE_IGNITE_C
			)
	return best


func _make_veg_target(
	label: String,
	kind: String,
	pos: Vector3,
	ground_normal: Vector3,
	dist_m: float,
	flame_h: float,
	hrr_cap_kw: float,
	ign_temp_c: float
) -> Dictionary:
	return {
		"label": label,
		"kind": kind,
		"pos": pos,
		"normal": ground_normal.normalized(),
		"dist_m": dist_m,
		"flame_h": flame_h,
		"hrr_cap_kw": hrr_cap_kw,
		"ign_temp_c": ign_temp_c,
		"base_flux_kw_m2": 0.0,
		"flux_kw_m2": 0.0,
		"temp_c": AMBIENT_C,
		"moisture": 0.0,
		"scorched": false,
		"scorch_level": 0.0,
		"ignited": false,
		"intensity": 0.0,
		"fuel": 1.0,
		"hrr_kw": 0.0,
		"cause": "",
		"seed": _rng.randf_range(0.5, 95.0),
		"vapor_accum": 0.0,
		"smoke_accum": 0.0,
	}


# =============================================================================
# EXACT 2D OBB FACING WALL & DISTANCE GEOMETRY
# =============================================================================

func _obb_closest_wall_2d(b: Array, px: float, pz: float, corner_margin: float = 0.0) -> Dictionary:
	## Exact closest point and outward wall normal on OBB `b` ([gx, gz, lu, lv, yaw, y0, eave]) facing (px, pz).
	## Matches Godot Basis(Vector3.UP, yaw): u = (cos(yaw), -sin(yaw)), v = (sin(yaw), cos(yaw)).
	var gx: float = float(b[0])
	var gz: float = float(b[1])
	var hu: float = float(b[2]) * 0.5
	var hv: float = float(b[3]) * 0.5
	var yaw: float = float(b[4])
	var c: float = cos(yaw)
	var s: float = sin(yaw)

	var dx: float = px - gx
	var dz: float = pz - gz
	var u_p: float = dx * c - dz * s
	var v_p: float = dx * s + dz * c

	var ex: float = absf(u_p) - hu
	var ez: float = absf(v_p) - hv

	var cu: float = clampf(u_p, -hu, hu)
	var cv: float = clampf(v_p, -hv, hv)
	var nu: float = 0.0
	var nv: float = 0.0
	var tu: float = 0.0
	var tv: float = 0.0
	var wall_len: float = float(b[3])

	if ex >= ez:
		nu = 1.0 if u_p >= 0.0 else -1.0
		cu = hu * nu
		var mv: float = minf(corner_margin, maxf(hv - 0.5, 0.0))
		cv = clampf(v_p, -(hv - mv), hv - mv)
		tu = 0.0
		tv = 1.0
		wall_len = float(b[3])
	else:
		nv = 1.0 if v_p >= 0.0 else -1.0
		cv = hv * nv
		var mu: float = minf(corner_margin, maxf(hu - 0.5, 0.0))
		cu = clampf(u_p, -(hu - mu), hu - mu)
		tu = 1.0
		tv = 0.0
		wall_len = float(b[2])

	var wx: float = gx + cu * c + cv * s
	var wz: float = gz - cu * s + cv * c
	var nx: float = nu * c + nv * s
	var nz: float = -nu * s + nv * c
	var tx: float = tu * c + tv * s
	var tz: float = -tu * s + tv * c

	return {
		"pt": Vector2(wx, wz),
		"normal": Vector3(nx, 0.0, nz).normalized(),
		"tangent": Vector3(tx, 0.0, tz).normalized(),
		"wall_len": wall_len,
	}


func _point_to_obb_distance_2d(b: Array, px: float, pz: float) -> float:
	var dx: float = px - float(b[0])
	var dz: float = pz - float(b[1])
	var c: float = cos(float(b[4]))
	var s: float = sin(float(b[4]))
	var u: float = absf(dx * c - dz * s) - float(b[2]) * 0.5
	var v: float = absf(dx * s + dz * c) - float(b[3]) * 0.5
	return Vector2(maxf(u, 0.0), maxf(v, 0.0)).length() + minf(maxf(u, v), 0.0)


func _compute_facing_wall_geometry(fire_b: Array, fire_pos: Vector3, neighbor_b: Array) -> Dictionary:
	## Iteratively finds opposing closest points on the burning building envelope & neighboring exposure wall.
	var p1 := Vector2(fire_pos.x, fire_pos.z)
	if not fire_b.is_empty():
		p1 = Vector2(float(fire_b[0]), float(fire_b[1]))
	var r2: Dictionary = _obb_closest_wall_2d(neighbor_b, p1.x, p1.y, 0.45)
	if not fire_b.is_empty():
		for _i in range(3):
			var p2: Vector2 = r2["pt"]
			var r1: Dictionary = _obb_closest_wall_2d(fire_b, p2.x, p2.y, 0.0)
			p1 = r1["pt"]
			r2 = _obb_closest_wall_2d(neighbor_b, p1.x, p1.y, 0.45)

	var wp2: Vector2 = r2["pt"]
	var dist_m: float = wp2.distance_to(p1)
	var y0: float = float(neighbor_b[5])
	var eave_y: float = maxf(float(neighbor_b[6]), y0 + 3.0)
	var mid_y: float = clampf(y0 + 1.85, y0 + 1.15, eave_y - 0.65)
	return {
		"wall_pos": Vector3(wp2.x, mid_y, wp2.y),
		"wall_normal": r2["normal"] as Vector3,
		"wall_tangent": r2["tangent"] as Vector3,
		"wall_len": float(r2["wall_len"]),
		"dist_m": dist_m,
	}


func _drawn_eave_y(b: Array) -> float:
	## Eave of the roof on screen. The stored height is that of a collision box, up to 0.9 m above it, and smoke started there
	## hung in the air over the roof edge.
	var y: float = float(b[6])
	if fire_engine != null and is_instance_valid(fire_engine) and fire_engine.has_method("get_drawn_eave_y"):
		y = float(fire_engine.call("get_drawn_eave_y", float(b[0]), float(b[1]), y))
	return maxf(y, float(b[5]) + 2.4)


func _dist_to_fire_envelope(fire_b: Array, fire_pos: Vector3, target_pos: Vector3) -> float:
	if not fire_b.is_empty():
		return maxf(0.0, _point_to_obb_distance_2d(fire_b, target_pos.x, target_pos.z))
	return Vector2(target_pos.x - fire_pos.x, target_pos.z - fire_pos.z).length()


func _dist_from_source(src: Dictionary, target_pos: Vector3) -> float:
	if bool(src.get("is_structure", false)) and _fire_building_obb.has("raw"):
		var fpos: Vector3 = src["pos"]
		if absf(fpos.x - float(_fire_building_obb["gx"])) < 12.0 and absf(fpos.z - float(_fire_building_obb["gz"])) < 12.0:
			return maxf(0.0, _point_to_obb_distance_2d(_fire_building_obb["raw"] as Array, target_pos.x, target_pos.z))
	var d: float = (src["pos"] as Vector3).distance_to(target_pos)
	var rad: float = float(src.get("radius_m", 0.0))
	return maxf(0.0, d - rad)


func _dist_to_exposure_wall(hit_pos: Vector3, ex: Dictionary) -> float:
	var wpos: Vector3 = ex["wall_pos"]
	var wt: Vector3 = ex["wall_tangent"]
	var half_w: float = float(ex["patch_w"]) * 0.45
	var rel: Vector3 = hit_pos - wpos
	var proj_t: float = clampf(rel.dot(wt), -half_w, half_w)
	var clamped_y: float = clampf(hit_pos.y, float(ex["y0"]), float(ex["eave_y"]))
	var closest := Vector3(wpos.x + wt.x * proj_t, clamped_y, wpos.z + wt.z * proj_t)
	return minf(hit_pos.distance_to(wpos), hit_pos.distance_to(closest))


func _dist_to_vegetation(hit_pos: Vector3, v: Dictionary) -> float:
	var vpos: Vector3 = v["pos"]
	var top_y: float = vpos.y + (float(v["flame_h"]) * 0.75 if str(v["kind"]) == "tree" else 0.9)
	var closest := Vector3(vpos.x, clampf(hit_pos.y, vpos.y, top_y), vpos.z)
	return hit_pos.distance_to(closest)


func _resolve_side_a_direction(gx: float, gz: float) -> Vector3:
	## Determines Side A (street-facing address side) using closest point on road segments in WorldData.
	var q := Vector2(gx, gz)
	if world_data != null and not world_data.traffic_lanes.is_empty():
		var best_d2: float = 1e18
		var best_pt := Vector2(gx + 10.0, gz)
		for lane in world_data.traffic_lanes:
			if typeof(lane) != TYPE_DICTIONARY:
				continue
			var pts: Array = lane.get("pts", [])
			var n_pts: int = pts.size()
			if n_pts == 0:
				continue
			if n_pts == 1:
				var p0: Array = pts[0]
				if p0.size() >= 2:
					var v0 := Vector2(float(p0[0]), float(p0[1]))
					var d2: float = q.distance_squared_to(v0)
					if d2 < best_d2:
						best_d2 = d2
						best_pt = v0
				continue
			for i in range(n_pts - 1):
				var pa: Array = pts[i]
				var pb: Array = pts[i + 1]
				if pa.size() < 2 or pb.size() < 2:
					continue
				var a := Vector2(float(pa[0]), float(pa[1]))
				var b := Vector2(float(pb[0]), float(pb[1]))
				# Quick bbox reject before segment projection
				if absf(0.5 * (a.x + b.x) - gx) > absf(a.x - b.x) * 0.5 + 140.0:
					continue
				if absf(0.5 * (a.y + b.y) - gz) > absf(a.y - b.y) * 0.5 + 140.0:
					continue
				var cp: Vector2 = Geometry2D.get_closest_point_to_segment(q, a, b)
				var d2: float = q.distance_squared_to(cp)
				if d2 < best_d2:
					best_d2 = d2
					best_pt = cp
		if best_d2 < 1e17:
			var v := Vector3(best_pt.x - gx, 0.0, best_pt.y - gz)
			if v.length_squared() > 0.25:
				return v.normalized()
	if world_data != null and absf(gx - world_data.chavez_x) < 120.0:
		return Vector3(1.0 if world_data.chavez_x >= gx else -1.0, 0.0, 0.0)
	return Vector3.RIGHT


func _resolve_building_address(gx: float, gz: float) -> String:
	var rx: int = roundi(gx)
	var rz: int = roundi(gz)
	for dx in range(-2, 3):
		for dz in range(-2, 3):
			var k := Vector2i(rx + dx, rz + dz)
			if _address_hash.has(k):
				return str(_address_hash[k])
	if world_data != null:
		return world_data.find_nearest_street(gx, gz)
	return "Exposure Structure"


# =============================================================================
# SAFE DUCK-TYPED FORWARDING TO BINS_CTRL & UTILITY_CTRL
# =============================================================================

func _get_method_arg_schema(obj: Object, method_name: String) -> Array:
	var cache_key: String = "%d:%s" % [obj.get_instance_id(), method_name]
	if _method_schema_cache.has(cache_key):
		return _method_schema_cache[cache_key] as Array
	var schema: Array = []
	for m in obj.get_method_list():
		if str(m.get("name", "")) == method_name:
			var args: Array = m.get("args", [])
			for a in args:
				schema.append({"name": str(a.get("name", "")).to_lower(), "type": int(a.get("type", TYPE_NIL))})
			break
	_method_schema_cache[cache_key] = schema
	return schema


func _invoke_radiant_method(obj: Node, method_name: String, fire_pos: Vector3, hrr_kw: float, flux_kw_m2: float, dt: float, rain_wetness: float) -> void:
	var schema: Array = _get_method_arg_schema(obj, method_name)
	if schema.is_empty():
		return
	var call_args: Array = []
	for idx in range(schema.size()):
		var spec: Dictionary = schema[idx]
		var nm: String = str(spec["name"])
		var tp: int = int(spec["type"])
		if tp == TYPE_VECTOR3 or "pos" in nm or "origin" in nm or "center" in nm or "loc" in nm:
			call_args.append(fire_pos)
		elif "flux" in nm or "kw_m2" in nm:
			call_args.append(flux_kw_m2)
		elif "hrr" in nm or "heat" in nm or "kw" in nm or "power" in nm:
			call_args.append(hrr_kw)
		elif "rad" in nm or "range" in nm or "dist" in nm:
			call_args.append(EXPOSURE_SCAN_RADIUS_M)
		elif "rain" in nm or "wet" in nm:
			call_args.append(rain_wetness)
		elif "dt" in nm or "delta" in nm or "step" in nm or "time" in nm:
			call_args.append(dt)
		else:
			match idx:
				0: call_args.append(fire_pos)
				1: call_args.append(hrr_kw)
				2: call_args.append(dt)
				3: call_args.append(EXPOSURE_SCAN_RADIUS_M)
				_: call_args.append(0.0)
	obj.callv(method_name, call_args)


func _forward_radiant_to_bins(fire_pos: Vector3, hrr_kw: float, flux_kw_m2: float, dt: float, rain_wetness: float) -> void:
	if bins_ctrl == null or not is_instance_valid(bins_ctrl):
		return
	if bins_ctrl.has_method("apply_radiant_heat"):
		_invoke_radiant_method(bins_ctrl, "apply_radiant_heat", fire_pos, hrr_kw, flux_kw_m2, dt, rain_wetness)


func _forward_radiant_to_utility(fire_pos: Vector3, hrr_kw: float, flux_kw_m2: float, dt: float, rain_wetness: float) -> void:
	if utility_ctrl == null or not is_instance_valid(utility_ctrl):
		return
	if utility_ctrl.has_method("apply_radiant_heat_to_lines"):
		_invoke_radiant_method(utility_ctrl, "apply_radiant_heat_to_lines", fire_pos, hrr_kw, flux_kw_m2, dt, rain_wetness)


func _forward_cool_bins(hit_pos: Vector3, radius_m: float, gpm: float, dt: float) -> int:
	if bins_ctrl == null or not is_instance_valid(bins_ctrl):
		return 0
	if not bins_ctrl.has_method("cool_bins_at"):
		return 0
	var schema: Array = _get_method_arg_schema(bins_ctrl, "cool_bins_at")
	var call_args: Array = []
	for idx in range(schema.size()):
		var spec: Dictionary = schema[idx]
		var nm: String = str(spec["name"])
		var tp: int = int(spec["type"])
		if tp == TYPE_VECTOR3 or "pos" in nm or "hit" in nm or "origin" in nm:
			call_args.append(hit_pos)
		elif "rad" in nm or "range" in nm:
			call_args.append(radius_m)
		elif "gpm" in nm or "flow" in nm or "psi" in nm:
			call_args.append(gpm)
		elif "dt" in nm or "delta" in nm:
			call_args.append(dt)
		else:
			match idx:
				0: call_args.append(hit_pos)
				1: call_args.append(radius_m)
				2: call_args.append(gpm)
				3: call_args.append(dt)
				_: call_args.append(0.0)
	var res: Variant = bins_ctrl.callv("cool_bins_at", call_args)
	if typeof(res) == TYPE_INT:
		return int(res)
	if typeof(res) == TYPE_BOOL:
		return 1 if bool(res) else 0
	if typeof(res) == TYPE_DICTIONARY:
		var d: Dictionary = res
		return int(d.get("cooled", d.get("count", 1 if bool(d.get("hit", false)) else 0)))
	return 0


# =============================================================================
# VISUALS: 5 POOLED MULTIMESHES (<= 8 DRAW CALLS), 0 SHADOWS, MAX 3 OMNILIGHTS
# =============================================================================

func _build_visuals() -> void:
	_visuals_ready = true

	# Single shared 32x32x32 seamless 3D noise texture for blistering, charring, flames, smoke & steam
	var fn := FastNoiseLite.new()
	fn.seed = 915
	fn.noise_type = FastNoiseLite.TYPE_SIMPLEX_SMOOTH
	fn.frequency = 0.13
	fn.fractal_type = FastNoiseLite.FRACTAL_FBM
	fn.fractal_octaves = 3
	fn.fractal_gain = 0.48
	var slices: Array[Image] = fn.get_seamless_image_3d(32, 32, 32)
	_noise = ImageTexture3D.new()
	if not slices.is_empty():
		_noise.create(slices[0].get_format(), 32, 32, 32, false, slices)

	# 1. Wall blistering / melting siding scorch material
	var ws_shader := Shader.new()
	ws_shader.code = WALL_SCORCH_SHADER
	_wall_scorch_mat = ShaderMaterial.new()
	_wall_scorch_mat.shader = ws_shader
	_wall_scorch_mat.render_priority = 1
	_wall_scorch_mat.set_shader_parameter("noise_vol", _noise)

	# 2. Ground dry-grass / bark-dust scorch material
	var gs_shader := Shader.new()
	gs_shader.code = GROUND_SCORCH_SHADER
	_ground_scorch_mat = ShaderMaterial.new()
	_ground_scorch_mat.shader = gs_shader
	_ground_scorch_mat.render_priority = 0
	_ground_scorch_mat.set_shader_parameter("noise_vol", _noise)

	# 3-5. Volumetric HDR Flames, Dark Exposure Smoke & Acrid Vapor/Steam
	var vol_shader: Shader = null
	if ResourceLoader.exists(VOLUMETRIC_SHADER_PATH):
		vol_shader = load(VOLUMETRIC_SHADER_PATH) as Shader
	if vol_shader == null:
		vol_shader = Shader.new()
		vol_shader.code = FALLBACK_VFX_SHADER

	_flame_mat = _make_vol_mat(vol_shader, 0, 0, 3)
	_flame_mat.set_shader_parameter("energy", FLAME_HDR_ENERGY)
	_flame_mat.set_shader_parameter("soft_m", 0.30)

	_smoke_mat = _make_vol_mat(vol_shader, 1, 1, 2)
	_smoke_mat.set_shader_parameter("smoke_rgb", Vector3(0.052, 0.048, 0.046))
	_smoke_mat.set_shader_parameter("turbulence", 0.55)
	_smoke_mat.set_shader_parameter("soft_m", 0.65)

	_steam_mat = _make_vol_mat(vol_shader, 2, 1, 4)
	_steam_mat.set_shader_parameter("soft_m", 0.45)

	# Meshes
	var decal_quad := QuadMesh.new()
	decal_quad.size = Vector2.ONE

	var flame_card := QuadMesh.new()
	flame_card.size = Vector2.ONE
	flame_card.center_offset = Vector3(0.0, 0.5, 0.0)
	flame_card.subdivide_depth = 5

	var puff_quad := QuadMesh.new()
	puff_quad.size = Vector2.ONE

	_wall_scorch_mm = _make_mm("Exposure_WallScorch", WALL_SCORCH_CAP, _wall_scorch_mat, decal_quad, DECAL_LAYER)
	_ground_scorch_mm = _make_mm("Exposure_GroundScorch", GROUND_SCORCH_CAP, _ground_scorch_mat, decal_quad, DECAL_LAYER)
	_flame_mm = _make_mm("Exposure_Flames", FLAME_CAP, _flame_mat, flame_card, VFX_LAYER)
	_smoke_mm = _make_mm("Exposure_Smoke", SMOKE_PUFF_CAP, _smoke_mat, puff_quad, VFX_LAYER)
	_steam_mm = _make_mm("Exposure_VaporSteam", STEAM_PUFF_CAP, _steam_mat, puff_quad, VFX_LAYER)

	_wall_scorch_buf.resize(WALL_SCORCH_CAP * 16)
	_ground_scorch_buf.resize(GROUND_SCORCH_CAP * 16)
	_flame_buf.resize(FLAME_CAP * 16)
	_smoke_buf.resize(SMOKE_PUFF_CAP * 16)
	_steam_buf.resize(STEAM_PUFF_CAP * 16)

	_smoke_puffs.clear()
	for _i in range(SMOKE_PUFF_CAP):
		_smoke_puffs.append({"life": 0.0, "age": 0.0, "pos": Vector3.ZERO, "vel": Vector3.ZERO, "r0": 0.5, "r1": 2.5, "alpha": 0.5, "seed": 0.0})
	_steam_puffs.clear()
	for _i in range(STEAM_PUFF_CAP):
		_steam_puffs.append({"life": 0.0, "age": 0.0, "pos": Vector3.ZERO, "vel": Vector3.ZERO, "r0": 0.4, "r1": 1.8, "alpha": 0.5, "seed": 0.0})

	# Pooled max 3 flickering orange OmniLight3Ds (ZERO shadow casters!)
	_lights.clear()
	for i in range(MAX_EXPOSURE_LIGHTS):
		var l := OmniLight3D.new()
		l.name = "Exposure_Light_%d" % i
		l.light_color = Color(1.0, 0.36, 0.06)
		l.light_energy = 0.0
		l.omni_range = 14.0
		l.omni_attenuation = 1.25
		l.light_specular = 0.45
		l.shadow_enabled = false
		l.visible = false
		add_child(l)
		_lights.append(l)


func _make_vol_mat(sh: Shader, mode: int, shape: int, priority: int) -> ShaderMaterial:
	var m := ShaderMaterial.new()
	m.shader = sh
	m.render_priority = priority
	m.set_shader_parameter("mode", mode)
	m.set_shader_parameter("shape", shape)
	m.set_shader_parameter("noise_vol", _noise)
	return m


func _make_mm(nm: String, cap: int, mat: Material, mesh: Mesh, layer_mask: int) -> MultiMeshInstance3D:
	var mm := MultiMesh.new()
	mm.transform_format = MultiMesh.TRANSFORM_3D
	mm.use_custom_data = true
	mm.mesh = mesh
	mm.instance_count = cap
	mm.visible_instance_count = 0
	var mmi := MultiMeshInstance3D.new()
	mmi.name = nm
	mmi.multimesh = mm
	mmi.material_override = mat
	mmi.layers = layer_mask
	mmi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	mmi.gi_mode = GeometryInstance3D.GI_MODE_DISABLED
	mmi.ignore_occlusion_culling = true
	mmi.visible = false
	add_child(mmi)
	return mmi


func _spawn_smoke_puff(pos: Vector3, r0: float, r1: float, life: float, alpha: float) -> void:
	if _smoke_puffs.is_empty():
		return
	var p: Dictionary = _smoke_puffs[_smoke_next]
	_smoke_next = (_smoke_next + 1) % SMOKE_PUFF_CAP
	p["pos"] = pos
	p["vel"] = Vector3(_rng.randf_range(-0.35, 0.35), _rng.randf_range(2.2, 3.6), _rng.randf_range(-0.35, 0.35))
	p["r0"] = r0
	p["r1"] = r1
	p["life"] = life
	p["age"] = 0.0
	p["alpha"] = alpha
	p["seed"] = _rng.randf_range(0.0, 99.0)
	_smoke_active_hint = true


func _spawn_steam_puff(pos: Vector3, r0: float, r1: float, life: float, alpha: float) -> void:
	if _steam_puffs.is_empty():
		return
	var p: Dictionary = _steam_puffs[_steam_next]
	_steam_next = (_steam_next + 1) % STEAM_PUFF_CAP
	p["pos"] = pos
	p["vel"] = Vector3(_rng.randf_range(-0.55, 0.55), _rng.randf_range(1.6, 2.9), _rng.randf_range(-0.55, 0.55))
	p["r0"] = r0
	p["r1"] = r1
	p["life"] = life
	p["age"] = 0.0
	p["alpha"] = alpha
	p["seed"] = _rng.randf_range(0.0, 99.0)
	_steam_active_hint = true


func _update_puffs_and_visuals(delta: float) -> void:
	_visual_accum += delta
	if _visual_accum >= 0.05:
		var vdt: float = _visual_accum
		_visual_accum = 0.0
		_sync_static_visual_buffers()
		if _smoke_active_hint:
			_smoke_active_hint = _update_puff_pool(_smoke_puffs, _smoke_buf, _smoke_mm, vdt, 0.35)
		if _steam_active_hint:
			_steam_active_hint = _update_puff_pool(_steam_puffs, _steam_buf, _steam_mm, vdt, 0.55)
		_update_lights()

		if _wall_scorch_mm.visible:
			_wall_scorch_mat.set_shader_parameter("clock", _clock)
		if _ground_scorch_mm.visible:
			_ground_scorch_mat.set_shader_parameter("clock", _clock)
		if _flame_mm.visible:
			_flame_mat.set_shader_parameter("clock", _clock)
		if _smoke_mm.visible:
			_smoke_mat.set_shader_parameter("clock", _clock)
		if _steam_mm.visible:
			_steam_mat.set_shader_parameter("clock", _clock)


func _sync_static_visual_buffers() -> void:
	# 1. Wall blistering/melting siding decals (+0.04 m outward normal, 0 Z-fighting)
	var wn: int = 0
	var w_aabb := AABB()
	for ex: Dictionary in _exposures:
		var bl: float = float(ex["blister_level"])
		var ch: float = float(ex["char_level"])
		if bl < 0.02 and ch < 0.02:
			continue
		if wn >= WALL_SCORCH_CAP:
			break
		var zn: Vector3 = (ex["wall_normal"] as Vector3).normalized()
		var yn: Vector3 = Vector3.UP
		var xn: Vector3 = yn.cross(zn).normalized()
		var pw: float = float(ex["patch_w"])
		var ph: float = float(ex["patch_h"])
		var pos: Vector3 = (ex["wall_pos"] as Vector3) + zn * WALL_DECAL_OFFSET_M
		var glow01: float = clampf((float(ex["temp_c"]) - 240.0) / 170.0, 0.0, 1.0)
		if bool(ex["ignited"]):
			glow01 = maxf(glow01, 0.75 + 0.25 * float(ex["intensity"]))
		_write_instance(_wall_scorch_buf, wn, Basis(xn * pw, yn * ph, zn), pos, Color(float(ex["seed"]), bl, glow01, ch))
		var b := AABB(pos - Vector3(pw, ph, pw), Vector3(pw, ph, pw) * 2.0)
		w_aabb = b if wn == 0 else w_aabb.merge(b)
		wn += 1

	_wall_scorch_mm.visible = wn > 0
	_wall_scorch_mm.multimesh.visible_instance_count = wn
	if wn > 0:
		_wall_scorch_mm.multimesh.buffer = _wall_scorch_buf
		_wall_scorch_mm.custom_aabb = w_aabb

	# 2. Ground dry-grass & bark-dust scorch patches
	var gn: int = 0
	var g_aabb := AABB()
	for v: Dictionary in _veg_targets:
		var sc: float = float(v["scorch_level"])
		if sc < 0.02:
			continue
		if gn >= GROUND_SCORCH_CAP:
			break
		var zn: Vector3 = (v["normal"] as Vector3).normalized()
		var ref_v: Vector3 = Vector3.FORWARD if absf(zn.z) < 0.9 else Vector3.RIGHT
		var xn: Vector3 = zn.cross(ref_v).normalized()
		var yn: Vector3 = zn.cross(xn).normalized()
		var sz: float = 3.2 if str(v["kind"]) == "tree" else (2.4 if str(v["kind"]) == "shrub" else 2.8)
		var pos: Vector3 = (v["pos"] as Vector3) + zn * 0.035
		var ember01: float = float(v["intensity"]) if bool(v["ignited"]) else clampf((float(v["temp_c"]) - 200.0) / 140.0, 0.0, 0.5)
		_write_instance(_ground_scorch_buf, gn, Basis(xn * sz, yn * sz, zn), pos, Color(float(v["seed"]), sc, ember01, float(v["moisture"])))
		var b := AABB(pos - Vector3(sz, 1.0, sz), Vector3(sz * 2.0, 2.0, sz * 2.0))
		g_aabb = b if gn == 0 else g_aabb.merge(b)
		gn += 1

	_ground_scorch_mm.visible = gn > 0
	_ground_scorch_mm.multimesh.visible_instance_count = gn
	if gn > 0:
		_ground_scorch_mm.multimesh.buffer = _ground_scorch_buf
		_ground_scorch_mm.custom_aabb = g_aabb

	# 3. HDR Flames (exposure siding & eaves + torching trees + low crackling grass/shrub flames)
	var fn: int = 0
	var f_aabb := AABB()
	for ex: Dictionary in _exposures:
		if not bool(ex["ignited"]):
			continue
		var inten: float = clampf(float(ex["intensity"]), 0.1, 1.0)
		var wpos: Vector3 = ex["wall_pos"]
		var wn_dir: Vector3 = ex["wall_normal"]
		var wt_dir: Vector3 = ex["wall_tangent"]
		var sd: float = float(ex["seed"])
		var wall_h: float = maxf(float(ex["eave_y"]) - float(ex["y0"]), 3.0)
		# 5 layered flame cards creeping up the facing siding & licking under eaves
		for k in range(5):
			if fn >= FLAME_CAP:
				break
			var t_off: float = (float(k) - 2.0) * (float(ex["patch_w"]) * 0.17)
			var y_off: float = (0.35 if (k % 2 == 1) else -0.55) + 0.35 * inten
			var fp: Vector3 = wpos + wn_dir * 0.10 + wt_dir * t_off + Vector3.UP * y_off
			var fw: float = lerpf(1.05, 1.85, inten) * (1.0 - 0.10 * absf(float(k) - 2.0))
			var fh: float = clampf(lerpf(1.4, wall_h * 0.82, inten), 1.3, 4.2)
			_write_flame(fn, fp, fw, fh, sd + float(k) * 3.7, inten, wn_dir * 0.25)
			var b := AABB(fp - Vector3(fw, 0.5, fw), Vector3(fw * 2.0, fh + 1.0, fw * 2.0))
			f_aabb = b if fn == 0 else f_aabb.merge(b)
			fn += 1

	for v: Dictionary in _veg_targets:
		if not bool(v["ignited"]):
			continue
		var inten: float = clampf(float(v["intensity"]), 0.1, 1.0)
		var vpos: Vector3 = v["pos"]
		var sd: float = float(v["seed"])
		var kind: String = str(v["kind"])
		var cards: int = 4 if kind == "tree" else 3
		for k in range(cards):
			if fn >= FLAME_CAP:
				break
			var ang: float = sd + float(k) * (TAU / float(cards))
			var spread_r: float = (0.55 if kind == "tree" else 0.65) * (0.5 + 0.5 * float(k % 2))
			var y_base: float = (0.8 + float(k) * 0.65) if kind == "tree" else 0.02
			var fp: Vector3 = vpos + Vector3(cos(ang) * spread_r, y_base, sin(ang) * spread_r)
			var fw: float = lerpf(1.3, 2.3, inten) if kind == "tree" else lerpf(0.65, 1.25, inten)
			var fh: float = float(v["flame_h"]) * lerpf(0.65, 1.05, inten) * (1.0 - 0.12 * float(k))
			_write_flame(fn, fp, fw, fh, sd + float(k) * 5.3, inten, Vector3.ZERO)
			var b := AABB(fp - Vector3(fw, 0.5, fw), Vector3(fw * 2.0, fh + 1.0, fw * 2.0))
			f_aabb = b if fn == 0 else f_aabb.merge(b)
			fn += 1

	_active_flames_count = fn
	_flame_mm.visible = fn > 0
	_flame_mm.multimesh.visible_instance_count = fn
	if fn > 0:
		_flame_mm.multimesh.buffer = _flame_buf
		_flame_mm.custom_aabb = f_aabb


func _update_puff_pool(pool: Array[Dictionary], buf: PackedFloat32Array, mmi: MultiMeshInstance3D, delta: float, drag: float) -> bool:
	var n: int = 0
	var box := AABB()
	for p: Dictionary in pool:
		var life: float = float(p["life"])
		if life <= 0.0:
			continue
		var age: float = float(p["age"]) + delta
		if age >= life:
			p["life"] = 0.0
			continue
		p["age"] = age
		var vel: Vector3 = p["vel"]
		vel.x *= maxf(0.0, 1.0 - drag * delta)
		vel.z *= maxf(0.0, 1.0 - drag * delta)
		p["vel"] = vel
		var pos: Vector3 = (p["pos"] as Vector3) + vel * delta
		p["pos"] = pos

		var a01: float = clampf(age / life, 0.0, 1.0)
		var r: float = lerpf(float(p["r0"]), float(p["r1"]), pow(a01, 0.72))
		var fade: float = smoothstep(0.0, 0.12, a01) * (1.0 - smoothstep(0.45, 1.0, a01))
		var alpha: float = float(p["alpha"]) * fade
		if alpha < 0.005:
			continue

		var o: int = n * 16
		buf[o] = r; buf[o + 1] = 0.0; buf[o + 2] = 0.0; buf[o + 3] = pos.x
		buf[o + 4] = 0.0; buf[o + 5] = r; buf[o + 6] = 0.0; buf[o + 7] = pos.y
		buf[o + 8] = 0.0; buf[o + 9] = 0.0; buf[o + 10] = r; buf[o + 11] = pos.z
		buf[o + 12] = float(p["seed"]); buf[o + 13] = a01; buf[o + 14] = alpha; buf[o + 15] = 1.0
		var b := AABB(pos - Vector3.ONE * r, Vector3.ONE * r * 2.0)
		box = b if n == 0 else box.merge(b)
		n += 1

	mmi.visible = n > 0
	mmi.multimesh.visible_instance_count = n
	if n > 0:
		mmi.multimesh.buffer = buf
		mmi.custom_aabb = box
	return n > 0


func _rebuild_light_spots() -> void:
	## Recomputes the top 3 hottest ignited exposure walls / torching trees on thermal ticks.
	_cached_light_spots.clear()
	for ex: Dictionary in _exposures:
		if bool(ex["ignited"]):
			var inten: float = float(ex["intensity"])
			_cached_light_spots.append({
				"priority": 1000.0 + inten * 500.0,
				"pos": (ex["wall_pos"] as Vector3) + (ex["wall_normal"] as Vector3) * 0.95 + Vector3.UP * 0.4,
				"energy": lerpf(3.8, 8.2, inten),
				"range": lerpf(11.0, 18.0, inten),
			})
	for v: Dictionary in _veg_targets:
		if bool(v["ignited"]):
			var inten: float = float(v["intensity"])
			var is_tree: bool = str(v["kind"]) == "tree"
			_cached_light_spots.append({
				"priority": (700.0 if is_tree else 350.0) + inten * 250.0,
				"pos": (v["pos"] as Vector3) + Vector3.UP * (2.2 if is_tree else 0.75),
				"energy": lerpf(3.2, 6.8, inten) if is_tree else lerpf(1.8, 3.6, inten),
				"range": 14.0 if is_tree else 9.0,
			})
	if _cached_light_spots.size() > 1:
		_cached_light_spots.sort_custom(func(a: Dictionary, b: Dictionary) -> bool:
			return float(a["priority"]) > float(b["priority"])
		)


func _update_lights() -> void:
	## Applies organic flicker to up to 3 pooled orange OmniLight3Ds (shadow_enabled = false).
	var active_cnt: int = 0
	var in_tree: bool = is_inside_tree()
	for i in range(_lights.size()):
		var l: OmniLight3D = _lights[i]
		if i < _cached_light_spots.size():
			var hs: Dictionary = _cached_light_spots[i]
			var phase: float = float(i) * 2.17
			var flick: float = 0.82 + 0.11 * sin(_clock * 13.7 + phase) + 0.07 * sin(_clock * 23.1 + phase * 1.6)
			var lp: Vector3 = hs["pos"] as Vector3
			if in_tree and l.is_inside_tree():
				l.global_position = lp
			else:
				l.position = lp - position
			l.light_energy = float(hs["energy"]) * flick
			l.omni_range = float(hs["range"])
			l.visible = true
			active_cnt += 1
		else:
			if l.visible:
				l.visible = false
				l.light_energy = 0.0
	_active_lights_count = active_cnt


func _write_flame(n: int, pos: Vector3, w: float, h: float, seed: float, strength: float, lean: Vector3) -> void:
	var o: int = n * 16
	_flame_buf[o] = w; _flame_buf[o + 1] = 0.0; _flame_buf[o + 2] = 0.0; _flame_buf[o + 3] = pos.x
	_flame_buf[o + 4] = 0.0; _flame_buf[o + 5] = h; _flame_buf[o + 6] = 0.0; _flame_buf[o + 7] = pos.y
	_flame_buf[o + 8] = 0.0; _flame_buf[o + 9] = 0.0; _flame_buf[o + 10] = w; _flame_buf[o + 11] = pos.z
	_flame_buf[o + 12] = seed; _flame_buf[o + 13] = strength; _flame_buf[o + 14] = lean.x; _flame_buf[o + 15] = lean.z


func _write_instance(buf: PackedFloat32Array, n: int, b: Basis, p: Vector3, custom: Color) -> void:
	var o: int = n * 16
	for row in range(3):
		buf[o + row * 4] = b.x[row]
		buf[o + row * 4 + 1] = b.y[row]
		buf[o + row * 4 + 2] = b.z[row]
		buf[o + row * 4 + 3] = p[row]
	for k in range(4):
		buf[o + 12 + k] = custom[k]


# =============================================================================
# NIST / NFPA 1971 TURNOUT THERMAL PROTECTION, CO/HCN TOXICITY, SCBA & REHAB
# =============================================================================

static func compute_turnout_thermal_zone(flux_kw_m2: float, gas_temp_c: float = AMBIENT_C) -> String:
	## Classifies NIST / NFPA 1971 structural fireground thermal exposure tiers:
	##   SAFE (< 2.5 kW/m2, < 120 C)
	##   ROUTINE (2.5..12 kW/m2, 120..260 C)
	##   ELEVATED (12..20 kW/m2, 260..500 C)
	##   CRITICAL_FLASHOVER (> 20 kW/m2 or > 500 C)
	if flux_kw_m2 > FF_FLUX_FLASHOVER_KW_M2 or gas_temp_c > FF_TEMP_FLASHOVER_C:
		return "CRITICAL_FLASHOVER"
	if flux_kw_m2 > FF_FLUX_ROUTINE_MAX_KW_M2 or gas_temp_c > FF_TEMP_ROUTINE_MAX_C:
		return "ELEVATED"
	if flux_kw_m2 >= FF_FLUX_SAFE_KW_M2 or gas_temp_c >= FF_TEMP_SAFE_C:
		return "ROUTINE"
	return "SAFE"


static func compute_posture_radiant_flux_kw_m2(
	flux_raw: float,
	temp_upper_c: float,
	temp_lower_c: float,
	head_world_y: float,
	neutral_plane_world_y: float,
	in_smoke: bool,
	is_crouching: bool,
	flame_contact: bool = false
) -> Dictionary:
	## NIST two-zone compartment radiant + convective flux at firefighter head/torso height:
	##   - Standing ABOVE z_np in hot smoke layer: full optically-thick gas radiation + hot convective immersion (> 14 kW/m2 @ 450 C)
	##   - Crouching BELOW z_np in lower inflow layer: cool lower convection + overhead view-factor radiation (< 3.5 kW/m2 @ 450 C!)
	var above_np_frac: float = 0.0
	if in_smoke:
		above_np_frac = smoothstep(neutral_plane_world_y - 0.12, neutral_plane_world_y + 0.12, head_world_y)
		if is_crouching and head_world_y < neutral_plane_world_y:
			above_np_frac = 0.0
	var above_np: bool = in_smoke and head_world_y >= neutral_plane_world_y
	var below_np: bool = in_smoke and head_world_y < neutral_plane_world_y
	var local_gas_temp_c: float = lerpf(temp_lower_c, temp_upper_c, above_np_frac) if in_smoke else AMBIENT_C

	var q_rad_upper: float = 0.0
	var q_conv_upper: float = 0.0
	var q_upper_total: float = 0.0
	var q_below_total: float = 0.0
	if in_smoke and temp_upper_c > 60.0:
		var tu_k: float = temp_upper_c + KELVIN_OFFSET
		var ta_k: float = AMBIENT_C + KELVIN_OFFSET
		var tu2: float = tu_k * tu_k
		var ta2: float = ta_k * ta_k
		q_rad_upper = 0.72 * SIGMA_KW * maxf(0.0, tu2 * tu2 - ta2 * ta2)
		q_conv_upper = 0.015 * maxf(temp_upper_c - AMBIENT_C, 0.0)
		q_upper_total = q_rad_upper + q_conv_upper

		# Below neutral plane: firefighter breathes & crawls in cool inflow air under overhead smoke plane
		var clearance_m: float = maxf(0.0, neutral_plane_world_y - head_world_y)
		var overhead_vf: float = clampf(0.24 * exp(-0.55 * clearance_m), 0.14, 0.24)
		var q_conv_lower: float = 0.008 * maxf(temp_lower_c - 35.0, 0.0)
		q_below_total = overhead_vf * q_rad_upper + q_conv_lower

	var base_raw: float = maxf(flux_raw, FF_FLAME_CONTACT_FLUX if flame_contact else 0.0)
	var q_inc: float = maxf(base_raw, q_upper_total) if in_smoke else base_raw

	var q_eff: float = q_inc
	var posture_mult: float = 1.0
	if in_smoke:
		if flame_contact:
			posture_mult = lerpf(0.65, 1.0, above_np_frac)
			q_eff = q_inc * posture_mult
		else:
			var q_raw_posture: float = base_raw * lerpf(FF_CROUCH_HEAT_MULT, 1.0, above_np_frac)
			var q_zone_posture: float = lerpf(q_below_total, q_upper_total, above_np_frac)
			q_eff = maxf(q_raw_posture, q_zone_posture)
			posture_mult = clampf(q_eff / maxf(q_inc, 0.001), FF_CROUCH_HEAT_MULT * 0.65, 1.0) if q_inc > 0.01 else 1.0
	elif is_crouching and q_inc > FF_FLUX_SAFE_KW_M2 and not flame_contact:
		posture_mult = 0.72  # Outdoors: kneeling lowers view factor modestly without a compartment neutral plane
		q_eff = q_inc * posture_mult

	return {
		"incident_flux_kw_m2": q_inc,
		"effective_flux_kw_m2": q_eff,
		"upper_layer_flux_kw_m2": q_upper_total,
		"below_layer_flux_kw_m2": q_below_total,
		"posture_mult": posture_mult,
		"above_neutral_plane": above_np,
		"below_neutral_plane": below_np,
		"above_np_frac": above_np_frac,
		"local_gas_temp_c": local_gas_temp_c,
	}


static func compute_scba_rmv_lpm(
	exertion_01: float,
	core_temp_c: float = FF_CORE_REST_C,
	stored_energy_pct: float = 0.0,
	heat_flux_kw_m2: float = 0.0
) -> float:
	## Authentic 3M Scott 45-min SCBA respiratory minute volume (L/min):
	##   - Idle: ~40.0 L/min (45.0 min bottle)
	##   - Walking in gear (exertion ~0.16): ~47.4 L/min (~38.0 min bottle)
	##   - Heavy interior firefighting (exertion ~0.62..0.78 + heat stress): ~82..100 L/min (~18..22 min bottle)
	##   - Peak sprint / victim drag / flashover heat stress: ~115.0 L/min (~15.7 min bottle)
	var work: float = clampf(exertion_01, 0.0, 1.0)
	var flux_drive: float = clampf((heat_flux_kw_m2 - 3.5) / 14.0, 0.0, 1.0) * 0.22
	var thermal_drive: float = clampf(
		maxf(0.0, core_temp_c - 37.20) * 0.24
		+ clampf(stored_energy_pct * 0.01, 0.0, 1.0) * 0.22
		+ flux_drive,
		0.0,
		0.40
	)
	var load: float = clampf(work * 0.88 + thermal_drive * 0.42, 0.0, 1.0)
	return lerpf(FF_SCBA_RMV_IDLE_LPM, FF_SCBA_RMV_PEAK_LPM, pow(load, 1.18))


func _init_firefighter_physiology() -> void:
	_ff = {
		"thermal_zone": "SAFE",
		"incident_flux_kw_m2": 0.0,
		"effective_flux_kw_m2": 0.0,
		"local_gas_temp_c": AMBIENT_C,
		"above_neutral_plane": false,
		"below_neutral_plane": false,
		"above_np_frac": 0.0,
		"crouch_protection_factor": 1.0,
		"heat_flux_warning_tier": 0,
		"shell_temp_c": AMBIENT_C,
		"moisture_barrier_temp_c": 26.0,
		"liner_temp_c": 31.0,
		"turnout_wetness": 0.08,
		"stored_energy_kj_m2": 0.0,
		"stored_energy_pct": 0.0,
		"steam_scald_kw_m2": 0.0,
		"steam_scald_active": false,
		"skin_flux_kw_m2": 0.0,
		"skin_temp_c": FF_SKIN_REST_C,
		"core_temp_c": FF_CORE_REST_C,
		"burn_degree": 0,
		"burn_damage_delta": 0.0,
		"gear_coverage": 0.90,
		"in_turnouts": true,
		"on_air": false,
		"in_smoke": false,
		"co_ppm": 0.0,
		"hcn_ppm": 0.0,
		"cohb_pct": FF_COHB_BASELINE_PCT,
		"hcn_fed": 0.0,
		"toxicity_01": 0.0,
		"vision_blur_01": 0.0,
		"dizziness_01": 0.0,
		"coughing": false,
		"toxic_incapacitated": false,
		"exertion_01": 0.0,
		"heart_rate_bpm": FF_HR_REST_BPM,
		"breath_rate_bpm": 14.0,
		"scba_rmv_lpm": FF_SCBA_RMV_IDLE_LPM,
		"scba_psi": FF_SCBA_MAX_PSI,
		"scba_psi_per_min": FF_SCBA_RMV_IDLE_LPM * FF_SCBA_PSI_PER_L,
		"scba_minutes_remaining": FF_SCBA_CAPACITY_L / FF_SCBA_RMV_IDLE_LPM,
		"vibralert_active": false,
		"rehab_active": false,
		"rehab_cooling_rate": 0.0,
	}
	_ff_thermal_warn_cd = 0.0
	_ff_toxic_warn_cd = 0.0
	_ff_prev_rehab = false


func reset_firefighter_physiology() -> void:
	_init_firefighter_physiology()


func get_firefighter_physiology() -> Dictionary:
	if _ff.is_empty():
		_init_firefighter_physiology()
	return _ff.duplicate()


func apply_firefighter_water_cooling(delta: float) -> void:
	## Water mist/spray directly cools the outer shell, relieves stored turnout heat, and cools skin immediately.
	if delta <= 0.0:
		return
	if _ff.is_empty():
		_init_firefighter_physiology()
	var dt: float = clampf(delta, 0.0, 1.0)
	_ff["shell_temp_c"] = lerpf(float(_ff["shell_temp_c"]), AMBIENT_C, 1.0 - exp(-2.8 * dt))
	_ff["moisture_barrier_temp_c"] = lerpf(float(_ff["moisture_barrier_temp_c"]), 28.0, 1.0 - exp(-1.8 * dt))
	_ff["liner_temp_c"] = lerpf(float(_ff["liner_temp_c"]), 32.0, 1.0 - exp(-1.2 * dt))
	_ff["stored_energy_kj_m2"] = float(_ff["stored_energy_kj_m2"]) * exp(-0.55 * dt)
	_ff["stored_energy_pct"] = clampf(100.0 * float(_ff["stored_energy_kj_m2"]) / FF_TURNOUT_CAPACITY_KJ_M2, 0.0, 100.0)
	_ff["steam_scald_kw_m2"] = float(_ff["steam_scald_kw_m2"]) * exp(-4.0 * dt)
	_ff["skin_flux_kw_m2"] = float(_ff["skin_flux_kw_m2"]) * exp(-6.0 * dt)
	var st: float = float(_ff["skin_temp_c"])
	if st > 30.0:
		_ff["skin_temp_c"] = 30.0 + (st - 30.0) * exp(-2.5 * dt)
	_ff["turnout_wetness"] = clampf(float(_ff["turnout_wetness"]) + 0.35 * dt, 0.0, 1.0)


func step_firefighter_physiology(delta: float, inputs: Dictionary) -> Dictionary:
	## Deterministic NIST / NFPA 1971 layered turnout thermal protection, CO/HCN toxicity,
	## exertion-driven heart rate (68..188 BPM), Scott 45-min SCBA RMV (40..115 L/min) & rehab cooling step.
	if _ff.is_empty():
		_init_firefighter_physiology()
	if delta <= 0.0 or not is_finite(delta):
		return _ff.duplicate()

	var dt: float = clampf(delta, 0.0001, 1.0)
	var flux_raw: float = maxf(float(inputs.get("flux_kw_m2", 0.0)), 0.0)
	var flame_contact: bool = bool(inputs.get("flame_contact", false))
	var in_smoke: bool = bool(inputs.get("in_smoke", false))
	var head_y: float = float(inputs.get("head_world_y", 1.62))
	var z_np: float = float(inputs.get("neutral_plane_world_y", 1.25))
	var is_crouching: bool = bool(inputs.get("is_crouching", false))
	var temp_upper_c: float = float(inputs.get("temp_upper_c", AMBIENT_C))
	var temp_lower_c: float = float(inputs.get("temp_lower_c", AMBIENT_C))
	var steam_fraction: float = clampf(float(inputs.get("steam_fraction", 0.0)), 0.0, 1.0)
	var co_ppm: float = maxf(float(inputs.get("co_ppm", 0.0)), 0.0)
	var hcn_ppm: float = maxf(float(inputs.get("hcn_ppm", 0.0)), 0.0)
	var on_air: bool = bool(inputs.get("on_air", false))
	var in_turnouts: bool = bool(inputs.get("in_turnouts", true))
	var gear_coverage: float = clampf(float(inputs.get("gear_coverage", 0.90 if in_turnouts else 0.0)), 0.0, 1.0)
	var exertion_in: float = clampf(float(inputs.get("exertion_01", 0.0)), 0.0, 1.0)
	var rain_wetness: float = clampf(float(inputs.get("rain_wetness", 0.0)), 0.0, 1.0)
	var external_scba_psi: float = float(inputs.get("scba_psi", -1.0))

	if external_scba_psi >= 0.0:
		_ff["scba_psi"] = clampf(external_scba_psi, 0.0, FF_SCBA_MAX_PSI)
	var effective_on_air: bool = on_air and float(_ff["scba_psi"]) > 0.5

	# --- 1. NIST Two-Zone Neutral Plane Immersion & Posture Radiant Heat Flux ---
	var flux_eval: Dictionary = compute_posture_radiant_flux_kw_m2(
		flux_raw, temp_upper_c, temp_lower_c, head_y, z_np, in_smoke, is_crouching, flame_contact
	)
	var above_np_frac: float = float(flux_eval["above_np_frac"])
	var above_np: bool = bool(flux_eval["above_neutral_plane"])
	var below_np: bool = bool(flux_eval["below_neutral_plane"])
	var local_gas_temp_c: float = float(flux_eval["local_gas_temp_c"])
	var q_inc: float = float(flux_eval["incident_flux_kw_m2"])
	var q_eff: float = float(flux_eval["effective_flux_kw_m2"])
	var posture_mult: float = float(flux_eval["posture_mult"])
	var zone: String = compute_turnout_thermal_zone(q_eff, local_gas_temp_c)
	var warn_tier: int = 2 if q_eff > FF_FLUX_FLASHOVER_WARN_KW_M2 else (1 if q_eff > FF_FLUX_OSHA_LIMIT_KW_M2 else 0)

	# --- 2. Layered NFPA 1971 Turnout Ensemble (PBI Outer Shell -> Moisture Barrier -> Thermal Liner) ---
	var shell_t: float = float(_ff["shell_temp_c"])
	var mb_t: float = float(_ff["moisture_barrier_temp_c"])
	var liner_t: float = float(_ff["liner_temp_c"])
	var stored_kj: float = float(_ff["stored_energy_kj_m2"])
	var wetness: float = float(_ff["turnout_wetness"])
	var skin_t: float = float(_ff["skin_temp_c"])
	var skin_flux: float = float(_ff["skin_flux_kw_m2"])
	var core_t: float = float(_ff["core_temp_c"])

	var has_turnout_layers: bool = in_turnouts and gear_coverage >= 0.35
	var capacity_kj: float = FF_TURNOUT_CAPACITY_KJ_M2 * clampf(gear_coverage / 0.90, 0.25, 1.12) if has_turnout_layers else 0.0

	# Perspiration & ambient rain slowly hydrate the turnout moisture barrier
	if has_turnout_layers:
		var sweat_add: float = (0.004 * exertion_in + 0.006 * maxf(0.0, core_t - 37.2) + 0.03 * rain_wetness + 0.06 * steam_fraction) * dt
		wetness = clampf(wetness + sweat_add, 0.05, 1.0)
	else:
		wetness = maxf(0.0, wetness - 0.15 * dt)

	# Clean outdoor rehab detection: cool air (< 0.5 kW/m2), out of smoke
	var in_clean_air: bool = (not in_smoke) and (q_inc < 0.5) and (not flame_contact)
	var rehab_cooling_rate: float = 0.0
	if in_clean_air:
		if not in_turnouts and not effective_on_air:
			rehab_cooling_rate = 1.0          # Full rehab: turnouts & mask doffed in clean Portland air
		elif not effective_on_air:
			rehab_cooling_rate = 0.55         # Partial rehab: mask off, coat still on
		else:
			rehab_cooling_rate = 0.28         # Outside on air in full turnouts

	var rehab_active: bool = in_clean_air and (
		core_t > FF_CORE_REST_C + 0.15
		or stored_kj > 15.0
		or float(_ff["heart_rate_bpm"]) > FF_HR_REST_BPM + 8.0
		or float(_ff["cohb_pct"]) > FF_COHB_BASELINE_PCT + 1.0
	)

	var steam_scald_kw: float = float(_ff["steam_scald_kw_m2"])
	var burn_damage_delta: float = 0.0

	# Substep thermal integration for numerical stability across large dt
	var n_sub: int = maxi(1, ceili(dt / 0.05))
	var h: float = dt / float(n_sub)
	for _s in range(n_sub):
		if has_turnout_layers:
			# Outer PBI/Nomex shell temperature response
			var shell_eq: float = clampf(AMBIENT_C + q_eff * 19.5 + maxf(0.0, local_gas_temp_c - AMBIENT_C) * 0.45, AMBIENT_C, 680.0)
			var shell_k: float = (0.34 if shell_eq > shell_t else lerpf(0.10, 0.35, rehab_cooling_rate)) * (1.0 + 0.45 * rain_wetness)
			shell_t = lerpf(shell_t, shell_eq, 1.0 - exp(-shell_k * h))

			# Stored energy accumulation across the 3-layer composite:
			#   < 2.5 kW/m2: safe indefinitely (excess_flux = 0)
			#   2.5..12 kW/m2: slow buildup over minutes; standing in upper layer builds >5x faster than crouching below z_np
			#   > 20 kW/m2: nonlinear thermal compression + flashover breakthrough in seconds!
			var q_excess: float = maxf(0.0, q_eff - FF_FLUX_SAFE_KW_M2)
			if q_eff > FF_FLUX_FLASHOVER_KW_M2 or flame_contact or (above_np and temp_upper_c > FF_TEMP_FLASHOVER_C):
				var flash_sev: float = clampf((maxf(q_eff, FF_FLUX_FLASHOVER_KW_M2) - FF_FLUX_FLASHOVER_KW_M2) / 25.0, 0.0, 1.6)
				# Rapid high-flux thermal compression & breakdown even in full turnouts
				q_excess *= (2.2 + 3.2 * flash_sev)
			var shed_rate: float = lerpf(FF_TURNOUT_SHED_RATE, FF_REHAB_SHED_RATE, rehab_cooling_rate) * (1.0 + 0.8 * rain_wetness)
			if q_eff < FF_FLUX_SAFE_KW_M2 and not flame_contact:
				stored_kj = maxf(0.0, stored_kj - stored_kj * maxf(shed_rate, 0.025) * h)
			else:
				stored_kj = clampf(stored_kj + (q_excess - stored_kj * shed_rate * 0.45) * h, 0.0, capacity_kj)

			var stored_frac: float = clampf(stored_kj / maxf(capacity_kj, 1.0), 0.0, 1.0)

			# Middle Crosstech moisture barrier temperature
			var mb_eq: float = clampf(lerpf(28.0, shell_t * 0.56, 0.25 + 0.75 * stored_frac), AMBIENT_C, 340.0)
			var mb_k: float = 0.22 if mb_eq > mb_t else lerpf(0.06, 0.26, rehab_cooling_rate)
			mb_t = lerpf(mb_t, mb_eq, 1.0 - exp(-mb_k * h))

			# Steam-scald breakthrough: flashing trapped moisture/hose-steam when effective flux > 20 kW/m2 or moisture barrier > 100 C
			var high_flux_scald: float = smoothstep(FF_FLUX_FLASHOVER_KW_M2, 42.0, q_eff)
			var mb_boil: float = smoothstep(95.0, 150.0, mb_t)
			var steam_env: float = clampf(steam_fraction * smoothstep(100.0, 260.0, local_gas_temp_c), 0.0, 1.0)
			if high_flux_scald > 0.01 or (mb_boil > 0.05 and (wetness > 0.12 or steam_env > 0.1)):
				var scald_drive: float = maxf(high_flux_scald * (0.65 + 0.55 * wetness), mb_boil * (wetness * 0.55 + steam_env * 0.75))
				steam_scald_kw = clampf(scald_drive * 22.0 * posture_mult, 0.0, 28.0)
				wetness = maxf(0.04, wetness - 0.04 * scald_drive * h)
			else:
				steam_scald_kw = maxf(0.0, steam_scald_kw - 8.0 * h)

			# Inner thermal liner temperature facing skin
			var liner_eq: float = clampf(
				31.0 + 18.0 * stored_frac + 44.0 * smoothstep(0.55, 1.0, stored_frac) + steam_scald_kw * 2.1,
				AMBIENT_C,
				185.0
			)
			var liner_k: float = 0.28 if liner_eq > liner_t else lerpf(0.05, 0.24, rehab_cooling_rate)
			liner_t = lerpf(liner_t, liner_eq, 1.0 - exp(-liner_k * h))

			# Heat flux reaching skin:
			#   - Bare exposed patches (partial gear / missing hood/mask)
			#   - Conductive breakthrough once stored heat passes ~52% capacity
			#   - Residual stored-energy discharge even after stepping out if heavily soaked (> 60%)
			#   - Steam-scald latent condensation during flashover / superheated steam
			var bare_frac: float = clampf((0.88 - gear_coverage) / 0.42, 0.0, 1.0)
			var breakthrough_frac: float = smoothstep(0.52, 1.0, stored_frac)
			var conducted_kw: float = (maxf(q_eff, 6.0) * 0.55 + 9.5 * stored_frac) * breakthrough_frac
			var residual_discharge_kw: float = 5.5 * smoothstep(0.62, 1.0, stored_frac) if in_clean_air else 0.0
			var target_skin_flux: float = maxf(q_eff * bare_frac, conducted_kw + residual_discharge_kw) + steam_scald_kw
			skin_flux += (target_skin_flux - skin_flux) * (1.0 - exp(-h / 0.28))
		else:
			# Station uniform / doffed turnouts: minimal thermal barrier; rehab cools stored heat rapidly!
			shell_t = lerpf(shell_t, AMBIENT_C + q_eff * 6.0, 1.0 - exp(-0.45 * h))
			mb_t = lerpf(mb_t, AMBIENT_C, 1.0 - exp(-0.45 * h))
			liner_t = lerpf(liner_t, 31.0, 1.0 - exp(-0.45 * h))
			stored_kj = maxf(0.0, stored_kj * exp(-FF_REHAB_SHED_RATE * 2.4 * h))
			steam_scald_kw = 0.0
			var target_bare_flux: float = maxf(0.0, q_eff - 0.35)
			skin_flux += (target_bare_flux - skin_flux) * (1.0 - exp(-h / 0.22))

		# Epidermal temperature & burn integration
		var perf: float = FF_SKIN_PERFUSION if skin_flux > 0.4 else FF_SKIN_RECOVERY
		skin_t = clampf(skin_t + (skin_flux / FF_SKIN_HEAT_CAP - (skin_t - FF_SKIN_REST_C) * perf) * h, 28.0, FF_SKIN_MAX_C)

		if skin_t >= FF_SKIN_PAIN_C:
			var hp_rate: float = 6.0 * clampf(inverse_lerp(FF_SKIN_PAIN_C, FF_SKIN_BURN_2_C, skin_t), 0.0, 1.0)
			if skin_t >= FF_SKIN_BURN_2_C:
				hp_rate = lerpf(25.0, 40.0, clampf(inverse_lerp(FF_SKIN_BURN_2_C, FF_SKIN_BURN_3_C, skin_t), 0.0, 1.0))
			hp_rate *= clampf(skin_flux / 11.0, 0.05, 1.0)
			burn_damage_delta += hp_rate * h

	var stored_pct: float = clampf(100.0 * stored_kj / maxf(capacity_kj, FF_TURNOUT_CAPACITY_KJ_M2), 0.0, 100.0) if has_turnout_layers else 0.0
	var cur_deg: int = 3 if skin_t >= FF_SKIN_BURN_3_C else (2 if skin_t >= FF_SKIN_BURN_2_C else (1 if skin_t >= FF_SKIN_BURN_1_C else 0))
	var burn_deg: int = maxi(int(_ff["burn_degree"]), cur_deg)

	# --- 3. Core Temperature & Rehab Cooling ---
	var metabolic_heat: float = (0.0055 * exertion_in + 0.011 * (stored_pct * 0.01) + 0.014 * clampf(q_eff / 20.0, 0.0, 1.5))
	if in_turnouts:
		metabolic_heat *= 1.35  # Encapsulated turnout gear traps metabolic body heat
	if in_clean_air and exertion_in < 0.20:
		var cool_k: float = lerpf(0.018, 0.095, rehab_cooling_rate) * (1.0 + 0.35 * rain_wetness)
		var core_floor: float = FF_CORE_REST_C + (0.20 if in_turnouts else 0.0)
		core_t = lerpf(core_t, core_floor, 1.0 - exp(-cool_k * dt))
	else:
		var cool_passive: float = 0.008 if in_turnouts else 0.025
		core_t = clampf(core_t + (metabolic_heat - maxf(0.0, core_t - FF_CORE_REST_C) * cool_passive) * dt, FF_CORE_REST_C, FF_CORE_MAX_C)

	# --- 4. Exertion-Driven Heart Rate (68..188 BPM) & Scott 45-Min SCBA RMV (40..115 L/min) ---
	var cohb_pct: float = float(_ff["cohb_pct"])
	var hcn_fed: float = float(_ff["hcn_fed"])
	var hr_bpm: float = float(_ff["heart_rate_bpm"])

	var hr_work: float = 92.0 * exertion_in
	var hr_thermal: float = 15.0 * maxf(0.0, core_t - 37.15) + 12.0 * (stored_pct * 0.01) + (10.0 if zone == "CRITICAL_FLASHOVER" else 0.0)
	var hr_hypoxia: float = 18.0 * clampf((cohb_pct - 5.0) / 35.0, 0.0, 1.0)
	var hr_target: float = clampf(FF_HR_REST_BPM + hr_work + hr_thermal + hr_hypoxia, FF_HR_REST_BPM, FF_HR_MAX_BPM)
	var hr_rate: float = 0.16 if hr_target > hr_bpm else lerpf(0.038, 0.135, rehab_cooling_rate)
	hr_bpm = clampf(lerpf(hr_bpm, hr_target, 1.0 - exp(-hr_rate * dt)), FF_HR_REST_BPM, FF_HR_MAX_BPM)

	var rmv_lpm: float = compute_scba_rmv_lpm(exertion_in, core_t, stored_pct, q_eff)
	var breath_bpm: float = lerpf(13.5, 36.0, clampf((rmv_lpm - FF_SCBA_RMV_IDLE_LPM) / (FF_SCBA_RMV_PEAK_LPM - FF_SCBA_RMV_IDLE_LPM), 0.0, 1.0))

	# Integrate SCBA cylinder PSI when running standalone (when external_scba_psi < 0)
	var psi_per_min: float = rmv_lpm * FF_SCBA_PSI_PER_L
	if effective_on_air and external_scba_psi < 0.0:
		_ff["scba_psi"] = maxf(0.0, float(_ff["scba_psi"]) - (psi_per_min / 60.0) * dt)
	var cur_psi: float = float(_ff["scba_psi"])
	var air_l_rem: float = cur_psi / FF_SCBA_PSI_PER_L
	var mins_rem: float = air_l_rem / maxf(rmv_lpm, 1.0)
	var vibralert_now: bool = effective_on_air and cur_psi <= (FF_SCBA_MAX_PSI * FF_SCBA_VIBRALERT_FRAC + 15.0)

	# --- 5. Authentic CO / HCN Toxic Smoke Inhalation (COHb % + Purser HCN FED) ---
	var inhaled_mult: float = lerpf(0.18, 1.0, above_np_frac) if in_smoke else 0.0
	var inhaled_co_ppm: float = co_ppm * inhaled_mult
	var inhaled_hcn_ppm: float = hcn_ppm * inhaled_mult

	if in_smoke and not effective_on_air and (inhaled_co_ppm > 15.0 or inhaled_hcn_ppm > 1.0):
		# Stewart-Peterson / CFK uptake scaled by live RMV (L/min) with game-time pacing (2.5x)
		var cohb_eq: float = clampf(82.0 * inhaled_co_ppm / (inhaled_co_ppm + 500.0), 0.0, 82.0)
		var co_uptake_per_min: float = 3.317e-5 * pow(maxf(inhaled_co_ppm, 1.0), 1.036) * rmv_lpm * 2.5
		var sat_room: float = clampf((cohb_eq - cohb_pct) / maxf(cohb_eq, 1.0), 0.0, 1.0)
		cohb_pct = clampf(cohb_pct + (co_uptake_per_min / 60.0) * sat_room * dt, FF_COHB_BASELINE_PCT, 78.0)

		# SFPE Purser HCN incapacitation dose (accelerates markedly above ~80 ppm HCN)
		if inhaled_hcn_ppm > 2.0:
			var hcn_rate_per_min: float = (exp(minf(inhaled_hcn_ppm / 43.0, 6.5)) / 220.0) * (rmv_lpm / 40.0) * 2.0
			hcn_fed = clampf(hcn_fed + (hcn_rate_per_min / 60.0) * dt, 0.0, 1.5)
	else:
		# Clean outdoor air or sealed SCBA air washes out COHb and detoxifies HCN during rehab
		var clear_mult: float = 1.65 if (in_clean_air and not effective_on_air) else (1.35 if effective_on_air else 1.0)
		cohb_pct = lerpf(cohb_pct, FF_COHB_BASELINE_PCT, 1.0 - exp(-0.022 * clear_mult * dt))
		hcn_fed = maxf(0.0, hcn_fed - 0.028 * clear_mult * dt)

	var toxicity_01: float = clampf(maxf((cohb_pct - 4.0) / (FF_COHB_INCAP_PCT - 4.0), hcn_fed / FF_HCN_FED_INCAP), 0.0, 1.0)
	var vision_blur_01: float = clampf(smoothstep(FF_COHB_SYMPTOM_PCT, 38.0, cohb_pct) * 0.85 + smoothstep(0.18, 0.85, hcn_fed) * 0.45, 0.0, 1.0)
	var dizziness_01: float = clampf(smoothstep(FF_COHB_DIZZY_PCT, 44.0, cohb_pct) * 0.90 + smoothstep(0.25, 0.90, hcn_fed) * 0.55, 0.0, 1.0)
	var coughing: bool = (in_smoke and not effective_on_air and (above_np or inhaled_co_ppm > 45.0)) or (cohb_pct >= FF_COHB_SYMPTOM_PCT and not effective_on_air)
	var toxic_incap: bool = (cohb_pct >= FF_COHB_INCAP_PCT) or (hcn_fed >= FF_HCN_FED_INCAP)

	_ff["thermal_zone"] = zone
	_ff["incident_flux_kw_m2"] = q_inc
	_ff["effective_flux_kw_m2"] = q_eff
	_ff["local_gas_temp_c"] = local_gas_temp_c
	_ff["above_neutral_plane"] = above_np
	_ff["below_neutral_plane"] = below_np
	_ff["above_np_frac"] = above_np_frac
	_ff["crouch_protection_factor"] = 1.0 / maxf(posture_mult, 0.01)
	_ff["heat_flux_warning_tier"] = warn_tier
	_ff["shell_temp_c"] = shell_t
	_ff["moisture_barrier_temp_c"] = mb_t
	_ff["liner_temp_c"] = liner_t
	_ff["turnout_wetness"] = wetness
	_ff["stored_energy_kj_m2"] = stored_kj
	_ff["stored_energy_pct"] = stored_pct
	_ff["steam_scald_kw_m2"] = steam_scald_kw
	_ff["steam_scald_active"] = steam_scald_kw > 2.5
	_ff["skin_flux_kw_m2"] = skin_flux
	_ff["skin_temp_c"] = skin_t
	_ff["core_temp_c"] = core_t
	_ff["burn_degree"] = burn_deg
	_ff["burn_damage_delta"] = burn_damage_delta
	_ff["gear_coverage"] = gear_coverage
	_ff["in_turnouts"] = in_turnouts
	_ff["on_air"] = effective_on_air
	_ff["in_smoke"] = in_smoke
	_ff["co_ppm"] = co_ppm
	_ff["hcn_ppm"] = hcn_ppm
	_ff["cohb_pct"] = cohb_pct
	_ff["hcn_fed"] = hcn_fed
	_ff["toxicity_01"] = toxicity_01
	_ff["vision_blur_01"] = vision_blur_01
	_ff["dizziness_01"] = dizziness_01
	_ff["coughing"] = coughing
	_ff["toxic_incapacitated"] = toxic_incap
	_ff["exertion_01"] = exertion_in
	_ff["heart_rate_bpm"] = hr_bpm
	_ff["breath_rate_bpm"] = breath_bpm
	_ff["scba_rmv_lpm"] = rmv_lpm
	_ff["scba_psi_per_min"] = psi_per_min
	_ff["scba_minutes_remaining"] = mins_rem
	_ff["vibralert_active"] = vibralert_now
	_ff["rehab_active"] = rehab_active
	_ff["rehab_cooling_rate"] = rehab_cooling_rate

	# Emit throttled physiological alerts
	_ff_thermal_warn_cd = maxf(0.0, _ff_thermal_warn_cd - dt)
	if (stored_pct >= 55.0 or steam_scald_kw > 2.5 or skin_t >= FF_SKIN_PAIN_C) and _ff_thermal_warn_cd <= 0.0:
		_ff_thermal_warn_cd = 2.0
		firefighter_thermal_warning.emit(zone, stored_pct, skin_t, steam_scald_kw > 2.5)

	_ff_toxic_warn_cd = maxf(0.0, _ff_toxic_warn_cd - dt)
	if cohb_pct >= FF_COHB_SYMPTOM_PCT and not effective_on_air and in_smoke and _ff_toxic_warn_cd <= 0.0:
		_ff_toxic_warn_cd = 3.0
		firefighter_toxic_warning.emit(cohb_pct, co_ppm, hcn_ppm)

	if rehab_active != _ff_prev_rehab:
		_ff_prev_rehab = rehab_active
		firefighter_rehab_state_changed.emit(rehab_active, core_t, hr_bpm)

	return _ff.duplicate()


func _resolve_firefighter_nodes(delta: float) -> void:
	if is_instance_valid(player_ctrl) and is_instance_valid(turnout_ctrl) and is_instance_valid(scba_overlay):
		return
	_ff_node_scan_cd -= delta
	if _ff_node_scan_cd > 0.0:
		return
	_ff_node_scan_cd = 0.5
	var p: Node = get_parent()
	if p == null:
		return
	if not is_instance_valid(player_ctrl):
		var cand_p: Variant = p.get("player")
		if cand_p is Node and is_instance_valid(cand_p):
			player_ctrl = cand_p as Node
		else:
			player_ctrl = p.get_node_or_null(^"Player_Firefighter")
	if not is_instance_valid(turnout_ctrl):
		var cand_t: Variant = p.get("turnout_ctrl")
		if cand_t is Node and is_instance_valid(cand_t):
			turnout_ctrl = cand_t as Node
		elif is_instance_valid(player_ctrl):
			var pt: Variant = player_ctrl.get("turnout_ctrl")
			if pt is Node and is_instance_valid(pt):
				turnout_ctrl = pt as Node
	if not is_instance_valid(scba_overlay):
		var cand_s: Variant = p.get("scba_mask_overlay")
		if cand_s is Node and is_instance_valid(cand_s):
			scba_overlay = cand_s as Node
		else:
			scba_overlay = p.get_node_or_null(^"SCBAMaskOverlay")


func _tick_firefighter_physiology(delta: float, rain_wetness: float) -> void:
	_resolve_firefighter_nodes(delta)
	if not is_instance_valid(player_ctrl):
		return
	if "is_active" in player_ctrl and not bool(player_ctrl.get("is_active")):
		return
	if "is_god_mode" in player_ctrl and bool(player_ctrl.get("is_god_mode")):
		return

	var ppos: Vector3 = (player_ctrl as Node3D).global_position if player_ctrl is Node3D else Vector3.ZERO
	var head_y: float = float(player_ctrl.call("get_head_world_y")) if player_ctrl.has_method("get_head_world_y") else (ppos.y + 1.62)
	var crouching: bool = bool(player_ctrl.get("is_crouching")) if "is_crouching" in player_ctrl else false

	# Pull live fire & smoke chemistry from FirePropagationEngine
	var vvdc: Dictionary = {}
	var in_smoke: bool = false
	var z_np: float = ppos.y + 1.25
	var flux_kw: float = 0.0
	var flame_contact: bool = false
	if fire_engine != null and is_instance_valid(fire_engine):
		if fire_engine.has_method("get_vvdc_state"):
			vvdc = fire_engine.call("get_vvdc_state")
		if fire_engine.has_method("is_pos_in_smoke"):
			in_smoke = bool(fire_engine.call("is_pos_in_smoke", ppos))
		if fire_engine.has_method("get_smoke_neutral_plane_y"):
			z_np = float(fire_engine.call("get_smoke_neutral_plane_y"))
		if fire_engine.has_method("get_thermal_telemetry"):
			var therm: Dictionary = fire_engine.call("get_thermal_telemetry")
			var p_ex: Dictionary = therm.get("player", {})
			if not p_ex.is_empty():
				flux_kw = float(p_ex.get("flux_kwm2", 0.0))
				flame_contact = bool(p_ex.get("flame_contact", false))

	if flux_kw <= 0.01 and "thermal_flux_kwm2" in player_ctrl:
		flux_kw = maxf(flux_kw, float(player_ctrl.get("thermal_flux_kwm2")))

	var ex_01: float = 0.0
	if player_ctrl.has_method("get_exertion_snapshot"):
		var snap: Dictionary = player_ctrl.call("get_exertion_snapshot")
		ex_01 = float(snap.get("exertion_01", 0.0))

	var on_air: bool = false
	var in_turnouts: bool = true
	var coverage: float = 0.90
	var scba_psi_val: float = -1.0
	if is_instance_valid(turnout_ctrl):
		on_air = bool(turnout_ctrl.get("is_on_air")) if "is_on_air" in turnout_ctrl else false
		in_turnouts = bool(turnout_ctrl.get("is_in_turnouts")) if "is_in_turnouts" in turnout_ctrl else true
		if "air_psi" in turnout_ctrl:
			scba_psi_val = float(turnout_ctrl.get("air_psi"))
		if turnout_ctrl.has_method("get_thermal_protection"):
			var prot: Dictionary = turnout_ctrl.call("get_thermal_protection")
			coverage = float(prot.get("coverage", coverage))

	var inputs := {
		"flux_kw_m2": flux_kw,
		"flame_contact": flame_contact,
		"in_smoke": in_smoke,
		"head_world_y": head_y,
		"neutral_plane_world_y": z_np,
		"is_crouching": crouching,
		"temp_upper_c": float(vvdc.get("temp_upper_c", AMBIENT_C)),
		"temp_lower_c": float(vvdc.get("temp_lower_c", AMBIENT_C)),
		"steam_fraction": float(vvdc.get("steam_fraction", 0.0)),
		"co_ppm": float(vvdc.get("co_ppm", 0.0)),
		"hcn_ppm": float(vvdc.get("hcn_ppm", 0.0)),
		"on_air": on_air,
		"in_turnouts": in_turnouts,
		"gear_coverage": coverage,
		"exertion_01": ex_01,
		"rain_wetness": rain_wetness,
		"scba_psi": scba_psi_val,
	}
	var phys: Dictionary = step_firefighter_physiology(delta, inputs)
	if player_ctrl.has_method("apply_physiology_snapshot"):
		player_ctrl.call("apply_physiology_snapshot", phys, delta)
	# Feed live posture-corrected radiant flux, breathing cadence & Vibralert state directly to SCBAMaskOverlay
	if is_instance_valid(scba_overlay) and scba_overlay.has_method("update_mask_state") and on_air:
		scba_overlay.call("update_mask_state", {
			"heat_flux_kw_m2": float(phys["effective_flux_kw_m2"]),
			"exertion_01": float(phys["exertion_01"]),
			"breath_rate_bpm": float(phys["breath_rate_bpm"]),
			"scba_rmv_lpm": float(phys["scba_rmv_lpm"]),
			"below_neutral_plane": bool(phys["below_neutral_plane"]),
			"thermal_zone": str(phys["thermal_zone"]),
			"vibralert_active": bool(phys["vibralert_active"]),
		})
