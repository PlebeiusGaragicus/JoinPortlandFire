class_name RoofSoundingAndCollapse
extends Node3D
## V17 AUTHENTIC NIST / UL FSRI / NDS TR-10 / EUROCODE 5 & 3 STRUCTURAL CHARRING,
## ROOF SOUNDING & MULTI-MODE ROOF / BUILDING COLLAPSE PHYSICS!
##
##   - Classifies every active Portland FMA 09 building into its real PF&R construction class:
##       * LEGACY_TIMBER     (Type V-B Heavy Solid-Sawn 2x10 Douglas fir, pre-1965 Craftsman/Bungalow)
##       * LIGHTWEIGHT_TRUSS (Type V-B Modern Engineered Wood Truss / TJI I-Joist, 1975+ Infill/Apartment)
##       * URM_BRICK         (Type III Unreinforced Masonry, 1905-1935 Hawthorne/Belmont/Division Commercial)
##       * UNPROTECTED_STEEL (Type II Unprotected Steel Bar-Joist / Girder, Commercial/Grocery)
##   - Per-building 1.5 m x 1.5 m structural integrity grids tracking real:
##       * char_depth_mm (NDS TR-10 / Eurocode 5 beta_0 = 0.65 mm/min scaled nonlinearly by T_upper & q_flux),
##       * effective uncharred cross-section (d_char + 7.0 mm heated zero-strength layer) & S_ratio,
##       * lightweight 9.5 mm OSB web + >380 C stamped steel gusset plate rapid brittle loss (~2.5x faster),
##       * Eurocode 3 / NIST NCSTAR steel yield factor k_y(T), modulus k_E(T), and thermal elongation (12e-6 * dT * L),
##       * URM brick outward parapet/wall lean & 1.5x wall-height NFPA 1500 Collapse Zone,
##       * water-cooling arrest (< 290 C sets char rate to 0.0 mm/min and stabilizes unyielded steel).
##   - 4-Stage Progressive Roof & Building Collapse:
##       * Stage 1 (reserve > 0.65): SOLID surface char
##       * Stage 2 (reserve 0.65..0.30): SPONGY catenary sag (0.05..0.28 m), creaks, URM wall lean
##       * Stage 3 (reserve 0.30..0.12): Local Roof Burn-Through / Bay Cave-In, real vent hole, fall-through
##       * Stage 4 (reserve <= 0.12): Full Structural/Roof Collapse (V-Shape, Inverted-V, Lean-To/Pancake,
##                                    Outward URM Brick Wall into 1.5x Collapse Zone, Mid-Span Steel Collapse)
##   - Sounding mode auto-engages when the firefighter is on a tracked deck with a long tool.
##   - Syncs live per-bay state & triggers on-demand 3D framing visuals/collapse on DestructibleStructureManager.

signal roof_sounded(probe_pos: Vector3, integrity: float, verdict: String, status_text: String)
signal firefighter_fell_through(pos: Vector3, surface_type: String, building_id: String, drop_m: float)
signal structural_collapse_warning(building_id: String, stage: int, strategy: String, collapse_zone_m: float, warning_text: String)
signal roof_bay_collapsed(pos: Vector3, building_id: String, bay_index: int, vent_area_m2: float)
signal building_collapse_triggered(pos: Vector3, building_id: String, collapse_mode: String, collapse_zone_m: float)
signal pyrolysis_smoke_detected(pos: Vector3, building_id: String, vent_source: String)

enum ConstructionType {
	LEGACY_TIMBER,      ## Type V-B Heavy Solid-Sawn Timber (pre-1965 Portland Craftsman / Bungalow)
	LIGHTWEIGHT_TRUSS,  ## Type V-B Modern Engineered Wood Truss / TJI I-Joist (1975+)
	URM_BRICK,          ## Type III Unreinforced Masonry (1905-1935 Hawthorne / Belmont / Division Commercial)
	UNPROTECTED_STEEL,  ## Type II Unprotected Steel Bar-Joist / Girder (Commercial / Grocery)
}

enum CollapseStage {
	STAGE_1_SOLID = 1,
	STAGE_2_SPONGY_SAG = 2,
	STAGE_3_LOCAL_BURNTHROUGH = 3,
	STAGE_4_FULL_COLLAPSE = 4,
}

const CONSTRUCTION_NAMES: Array[String] = [
	"LEGACY_TIMBER",
	"LIGHTWEIGHT_TRUSS",
	"URM_BRICK",
	"UNPROTECTED_STEEL",
]

const CONSTRUCTION_LABELS: Array[String] = [
	"Type V-B Legacy Heavy Sawn Timber",
	"Type V-B Modern Lightweight Engineered Truss",
	"Type III Unreinforced Masonry (URM)",
	"Type II Unprotected Steel Bar-Joist",
]

const COLLAPSE_STAGE_NAMES: Array[String] = [
	"STAGE 1 — SOLID",
	"STAGE 2 — SPONGY / SAG",
	"STAGE 3 — LOCAL BURN-THROUGH",
	"STAGE 4 — FULL COLLAPSE",
]

# --- Preserved V15F Sounding & Collapse Constants ---------------------------------------------------------------------
const CELL_M: float = 1.5
const PROBE_AHEAD_M: float = 0.85                   ## Sounded cell is 0.85 m ahead of the lead boot
const AUTO_STRIDE_M: float = 0.78                   ## Steps farther than this auto-sound
const ON_SURFACE_VY_M: float = 1.2                  ## Within +-1.2 m of a deck counts as standing on it
const COLLAPSE_THRESHOLD: float = 0.26              ## Fall-through integrity cut-off
const COLLAPSE_SPRINT_THRESHOLD: float = 0.40       ## Sprinting / jumping onto an unsounded deck: more brittle
const SOLID_FLOOR: float = 0.65                     ## Above here: crisp SOLID knock
const CRITICAL_FLOOR: float = 0.28                  ## Below here: loud timber crack
const DROP_M: float = 2.9                           ## Default fall-through drop (one story)
const DROP_SAFETY_M: float = 0.15                   ## Firefighter never ends up below terrain by less than this
const RING_LIFE_S: float = 1.6
const DEBRIS_LIFE_S: float = 7.5
const DEBRIS_PER_COLLAPSE: int = 8
const DEBRIS_CAP: int = 16
const DEG_RATE_PER_S: float = 0.022                 ## Legacy fallback constant (preserved for compatibility)
const DEG_SIGMA_M: float = 6.5                      ## Radial fall-off of cell heating around the fire seat
const FIRE_WARM_C: float = 220.0                    ## Legacy warm threshold
const FIRE_HOT_C: float = 650.0                     ## Reference fully-developed fire temperature (C)
const AUDIO_MIX_RATE: int = 22050

# --- NIST / UL FSRI / NDS TR-10 / Eurocode 5 & 3 Constants ------------------------------------------------------------
const STRUCTURAL_TIME_SCALE: float = 7.5            ## Aligned with FireZoneDynamics.GROWTH_TIME_SCALE (set 1.0 for real-time NIST)
const AMBIENT_C: float = 20.0
const KELVIN: float = 273.15
const SIGMA_KW: float = 5.67e-11                    ## Stefan-Boltzmann constant, kW / (m^2 K^4)
const WOOD_PYROLYSIS_ONSET_C: float = 300.0         ## Wood char-front isotherm (Eurocode 5 / NDS TR-10)
const WATER_ARREST_TEMP_C: float = 290.0            ## Water suppression below 290 C arrests charring completely
const LEGACY_BETA_0_MM_MIN: float = 0.65            ## NDS TR-10 / EN 1995-1-2 nominal 1D char rate (Douglas fir)
const LEGACY_WIDTH_MM: float = 38.0                 ## Nominal 2x10 dressed Douglas fir width (mm)
const LEGACY_DEPTH_MM: float = 235.0                ## Nominal 2x10 dressed Douglas fir depth (mm)
const LEGACY_ZERO_STRENGTH_MM: float = 7.0          ## EN 1995-1-2 heated zero-strength pyrolysis layer d_0 (mm)
const LEGACY_ZERO_RAMP_MM: float = 5.5              ## Char depth over which k_0 * d_0 reaches full 7.0 mm
const LEGACY_LOAD_UTILIZATION: float = 0.16         ## Service fire-load bending utilization ratio (ASD/LRFD fire comb.)

const TRUSS_WEB_MM: float = 9.5                     ## Engineered I-joist / truss OSB web thickness (3/8 in)
const TRUSS_DEPTH_MM: float = 241.0                 ## Standard 9-1/2 in engineered wood I-joist / truss depth
const TRUSS_CHORD_B_MM: float = 38.0                ## 2x4 truss chord width
const TRUSS_CHORD_D_MM: float = 89.0                ## 2x4 truss chord depth
const TRUSS_OSB_BETA_0_MM_MIN: float = 0.72         ## OSB adhesive/flakeboard char rate (mm/min at 650 C)
const TRUSS_WEB_ZERO_MM: float = 0.70               ## Thin-web pyrolysis depth (mm)
const TRUSS_GUSSET_WARN_C: float = 220.0            ## Gusset-plate heat transfer into teeth -> hollow/spongy sounding warning (C)
const TRUSS_GUSSET_FAIL_C: float = 380.0            ## Stamped steel gusset tooth-withdrawal failure onset (C)
const TRUSS_GUSSET_RATE_PER_S: float = 0.00335      ## Gusset withdrawal reserve loss rate at 650 C (1x real time)
const TRUSS_LOAD_UTILIZATION: float = 0.22          ## Higher utilization on engineered lightweight members

const SOUNDING_CHAR_SPONGY_MM: float = 6.0          ## Char depth > 6 mm triggers spongy deflection & hollow drum pitch shift
const HEALTHY_DEFLECTION_MAX_MM: float = 4.0        ## Healthy structural deck stays strictly firm (< 4 mm deflection)
const SPONGY_DEFLECTION_MIN_MM: float = 12.0        ## Heat-weakened deck spongy underfoot sink floor (mm)
const SPONGY_DEFLECTION_MAX_MM: float = 35.0        ## Severe heat-weakened underfoot sink ceiling (mm)
const PYROLYSIS_WISP_CAP: int = 18                  ## Pooled pressurized brown pyrolysis smoke wisps
const PYROLYSIS_WISP_LIFE_S: float = 2.4

const URM_JOIST_WIDTH_MM: float = 48.0              ## Heavy timber / bowstring joists pocketed into brick walls
const URM_JOIST_DEPTH_MM: float = 285.0
const URM_LOAD_UTILIZATION: float = 0.18
const URM_WALL_LEAN_COLLAPSE_DEG: float = 6.5       ## Outward wall/parapet lean triggering outward collapse

const STEEL_THERMAL_EXPANSION: float = 12.0e-6      ## ASTM A36 / A992 steel expansion coefficient (1/C)
const STEEL_LOAD_UTILIZATION: float = 0.32          ## Commercial bar-joist fire load ratio (T_cr ~ 630-665 C)
const STEEL_SECTION_FACTOR: float = 240.0           ## Unprotected open-web bar-joist A_m / V (1/m)
const STEEL_RHO_C: float = 7850.0 * 600.0           ## J / (m^3 K)

const COLLAPSE_ZONE_HEIGHT_MULT: float = 1.5        ## NFPA 1500 Collapse Zone = 1.5 x wall height
const STAGE_2_RESERVE: float = 0.65                 ## Stage 1 (>0.65) -> Stage 2 (0.65..0.30)
const STAGE_3_RESERVE: float = 0.30                 ## Stage 2 -> Stage 3 Local Burn-Through (0.30..0.12)
const STAGE_4_RESERVE: float = 0.12                 ## Stage 3 -> Stage 4 Full Structural Collapse (<=0.12)
const Q_FLUX_REF_KWM2: float = 36.798               ## Exact combined radiant+convective flux at 650 C above 300 C front

const SURFACE_ROOF := "roof"
const SURFACE_FLOOR := "upper_floor"

const LONG_TOOLS := {
	"ny_hook": true, "axe": true, "fire_axe": true, "flathead_axe": true,
	"halligan": true, "sledge": true, "pike_pole": true,
}

# --- Configurable Time Scale (7.5 gameplay default, 1.0 real-time NIST) -----------------------------------------------
var structural_time_scale: float = STRUCTURAL_TIME_SCALE

# --- References -------------------------------------------------------------------------------------------------------
var _wd: WorldData
var _fire_eng: Node
var _player: Node3D
var _destructible_mgr: Node

# --- Building / surface registry --------------------------------------------------------------------------------------
var _buildings: Dictionary = {}
var _building_ids: Array[String] = []
var _active_building_id: String = ""

# --- Sounding state ---------------------------------------------------------------------------------------------------
var _in_sounding: bool = false
var _since_last_sound_m: float = 0.0
var _last_player_xz: Vector2 = Vector2.INF * 0
var _last_probe_pos: Vector3 = Vector3.ZERO
var _last_verdict: String = ""
var _last_status_text: String = ""
var _last_integrity: float = 1.0
var _last_surface: String = ""
var _last_building: String = ""
var _last_deflection_mm: float = 0.0
var _last_acoustic_response: String = "CRISP_SOLID"
var _last_acoustic_pitch_hz: float = 325.0
var _last_roof_assembly_label: String = ""
var _last_pyrolysis_source: String = ""
var _underfoot_sink_cooldown: float = 0.0
var _collapse_cooldown: float = 0.0                 ## Prevents the same boot placement from exploding repeatedly
var _sync_accum: float = 0.0

# --- Visuals / audio pools --------------------------------------------------------------------------------------------
var _rings: Array = []                              ## [{node, t, dur, color, base_y, sink_m}]
var _ring_mesh_solid: TorusMesh
var _ring_mesh_spongy: TorusMesh
var _ring_mesh_critical: TorusMesh
var _wisp_mesh: QuadMesh
var _pyrolysis_wisps: Array = []                    ## [{node, mat, vel, t, dur, base_scale}]
var _breach_nodes: Array[Node3D] = []
var _debris: Array = []                             ## [{node, t}]
var _sound_streams: Dictionary = {}                 ## verdict -> AudioStreamWAV
var _crash_stream: AudioStreamWAV
var _creak_stream: AudioStreamWAV
var _audio_players: Array[AudioStreamPlayer3D] = []
var _rng := RandomNumberGenerator.new()


func _init() -> void:
	name = "RoofSoundingAndCollapse"
	_rng.randomize()


func _ready() -> void:
	_build_shared_meshes()
	_build_procedural_audio()
	_resolve_destructible_mgr()


# =============================================================================
# PUBLIC API (ALL V15F METHODS PRESERVED + V17 NIST/UL-FSRI EXTENSIONS)
# =============================================================================

func setup(wd: WorldData, fire_eng: Node = null, player_ref: Node3D = null) -> void:
	_wd = wd
	_fire_eng = fire_eng
	_player = player_ref
	_resolve_destructible_mgr()
	if _ring_mesh_solid == null:
		_build_shared_meshes()
	if _sound_streams.is_empty():
		_build_procedural_audio()


func set_destructible_manager(dm: Node) -> void:
	_destructible_mgr = dm


func tick(delta: float, player_pos: Vector3, player_fwd: Vector3, on_floor: bool,
		equipped_tool_id: String, is_sprinting: bool) -> void:
	delta = clampf(delta, 0.0, 0.2)
	_collapse_cooldown = maxf(0.0, _collapse_cooldown - delta)
	_underfoot_sink_cooldown = maxf(0.0, _underfoot_sink_cooldown - delta)
	_update_from_fire(delta, player_pos)
	_update_ambient_pyrolysis_wisps(delta)
	_update_visuals(delta)
	var surf_info := _locate_surface(player_pos)
	var is_long_tool: bool = LONG_TOOLS.has(equipped_tool_id)
	var was_sounding := _in_sounding
	_in_sounding = on_floor and is_long_tool and surf_info["found"]
	if not _in_sounding:
		_since_last_sound_m = 0.0
		_last_player_xz = Vector2.INF * 0
	else:
		var here := Vector2(player_pos.x, player_pos.z)
		if _last_player_xz != Vector2.INF * 0:
			_since_last_sound_m += here.distance_to(_last_player_xz)
		_last_player_xz = here
		if not was_sounding:
			_since_last_sound_m = 0.0           # Fresh engagement: do not auto-sound immediately
		elif _since_last_sound_m >= AUTO_STRIDE_M:
			_since_last_sound_m = 0.0
			sound_deck_now(player_pos, player_fwd)
	# Underfoot spongy sink & collapse check - runs even when the firefighter is not in sounding mode.
	if on_floor and surf_info["found"]:
		var b: Dictionary = _buildings[surf_info["building_id"]]
		var s: Dictionary = b["surfaces"][surf_info["surface"]]
		var idx: int = surf_info["cell_index"]
		if idx >= 0 and idx < s["integrity"].size():
			var integ: float = s["integrity"][idx]
			var char_mm: float = float(s["char_depth_mm"][idx])
			var mem_temp: float = float(s["member_temp_c"][idx])
			var sag_m: float = float(s["sag_m"][idx])
			var ctype: int = int(b.get("construction_type", ConstructionType.LEGACY_TIMBER))
			var defl_mm: float = compute_sounding_deflection_mm(ctype, integ, char_mm, mem_temp, sag_m)
			_last_deflection_mm = defl_mm
			if defl_mm >= SPONGY_DEFLECTION_MIN_MM and _underfoot_sink_cooldown <= 0.0:
				_apply_underfoot_sink_feedback(defl_mm)
				_underfoot_sink_cooldown = 0.65
			if _collapse_cooldown <= 0.0:
				var already_col: bool = s["collapsed"][idx] != 0
				var threshold := COLLAPSE_THRESHOLD
				if is_sprinting and not _in_sounding:
					threshold = COLLAPSE_SPRINT_THRESHOLD
				if already_col or integ < threshold:
					_trigger_collapse(surf_info["building_id"], surf_info["surface"], idx, player_pos)


func sound_deck_now(player_pos: Vector3, player_fwd: Vector3) -> Dictionary:
	var fwd := player_fwd
	fwd.y = 0.0
	if fwd.length_squared() < 1.0e-4:
		fwd = Vector3.FORWARD
	fwd = fwd.normalized()
	var probe: Vector3 = player_pos + fwd * PROBE_AHEAD_M
	var surf_info := _locate_surface(Vector3(probe.x, player_pos.y, probe.z))
	var integrity := 1.0
	var char_mm := 0.0
	var member_temp_c := AMBIENT_C
	var sag_m := 0.0
	var ctype: int = ConstructionType.LEGACY_TIMBER
	var pitched: bool = true
	var has_ridge: bool = true
	var roof_geom: String = "pitched_gable"
	var surface_type := SURFACE_ROOF
	var building_id := ""
	var b_ref: Dictionary = {}
	if surf_info["found"]:
		var b: Dictionary = _buildings[surf_info["building_id"]]
		b_ref = b
		var s: Dictionary = b["surfaces"][surf_info["surface"]]
		var idx: int = surf_info["cell_index"]
		ctype = int(b.get("construction_type", ConstructionType.LEGACY_TIMBER))
		pitched = bool(b.get("pitched", true))
		has_ridge = pitched and bool(b.get("has_ridge", pitched))
		roof_geom = str(b.get("roof_geometry", "pitched_gable" if has_ridge else ("pitched_hip" if pitched else "flat_membrane")))
		if idx >= 0 and idx < s["integrity"].size():
			integrity = float(s["integrity"][idx])
			char_mm = float(s["char_depth_mm"][idx])
			member_temp_c = float(s["member_temp_c"][idx])
			sag_m = float(s["sag_m"][idx])
		var geom_y: float = compute_roof_deck_y_for_geometry(b, probe.x, probe.z, float(s["deck_y"])) if surf_info["surface"] == SURFACE_ROOF else float(s["deck_y"])
		probe.y = geom_y - sag_m + 0.02
		surface_type = surf_info["surface"]
		building_id = surf_info["building_id"]
	else:
		probe.y = player_pos.y - 0.05

	var diag: Dictionary = evaluate_sounding_diagnostics(ctype, integrity, char_mm, member_temp_c, pitched, has_ridge, sag_m)
	var verdict: String = str(diag["verdict"])
	var status: String = str(diag["status_text"])
	var defl_mm: float = float(diag["deflection_mm"])
	var acoustic: Dictionary = diag["acoustic"]
	var pyro_active: bool = bool(diag["pyrolysis_smoke_active"])
	var pyro_source: String = str(diag["pyrolysis_vent_source"])

	_spawn_ring(probe, verdict, defl_mm)
	_play_sounding_acoustic(probe, verdict, acoustic)
	_strike_character_sound(clampf(1.0 + (1.0 - integrity) * 0.5 + clampf(defl_mm / 35.0, 0.0, 0.6), 0.6, 2.0))
	if defl_mm >= SPONGY_DEFLECTION_MIN_MM:
		_apply_underfoot_sink_feedback(defl_mm)
	if pyro_active:
		_spawn_pyrolysis_puff_cluster(probe, b_ref, pitched, has_ridge, clampf((defl_mm - 10.0) / 25.0, 0.35, 1.0))
		pyrolysis_smoke_detected.emit(probe, building_id, pyro_source)

	_last_probe_pos = probe
	_last_verdict = verdict
	_last_status_text = status
	_last_integrity = integrity
	_last_surface = surface_type
	_last_building = building_id
	_last_deflection_mm = defl_mm
	_last_acoustic_response = str(acoustic["response"])
	_last_acoustic_pitch_hz = float(acoustic["pitch_hz"])
	_last_roof_assembly_label = str(diag["roof_assembly_label"])
	_last_pyrolysis_source = pyro_source if pyro_active else ""
	roof_sounded.emit(probe, integrity, verdict, status)
	return {
		"probe_pos": probe,
		"integrity": integrity,
		"verdict": verdict,
		"status_text": status,
		"callout": status,
		"surface": surface_type,
		"building_id": building_id,
		"char_depth_mm": char_mm,
		"member_temp_c": member_temp_c,
		"sag_m": sag_m,
		"deflection_mm": defl_mm,
		"acoustic_response": str(acoustic["response"]),
		"acoustic_pitch_hz": float(acoustic["pitch_hz"]),
		"acoustic_pitch_shift": float(acoustic["pitch_shift_ratio"]),
		"roof_assembly_id": str(diag["roof_assembly_id"]),
		"roof_assembly_label": str(diag["roof_assembly_label"]),
		"roof_geometry": roof_geom,
		"pitched": pitched,
		"has_ridge": has_ridge,
		"pyrolysis_smoke_active": pyro_active,
		"pyrolysis_vent_source": pyro_source,
	}


func is_in_sounding_mode() -> bool:
	return _in_sounding


func get_sounding_status() -> Dictionary:
	var st := get_structural_integrity_state()
	return {
		"in_mode": _in_sounding,
		"in_sounding_mode": _in_sounding,
		"last_probe_pos": _last_probe_pos,
		"last_verdict": _last_verdict,
		"verdict": _last_verdict,
		"last_status_text": _last_status_text,
		"status_text": _last_status_text,
		"last_integrity": _last_integrity,
		"integrity": _last_integrity,
		"last_surface": _last_surface,
		"last_building": _last_building,
		"underfoot_deflection_mm": _last_deflection_mm,
		"deflection_mm": _last_deflection_mm,
		"acoustic_response": _last_acoustic_response,
		"acoustic_pitch_hz": _last_acoustic_pitch_hz,
		"roof_assembly_label": _last_roof_assembly_label if not _last_roof_assembly_label.is_empty() else str(st.get("roof_assembly_label", "")),
		"roof_geometry": str(st.get("roof_geometry", "pitched_gable")),
		"pitched": bool(st.get("pitched", true)),
		"has_ridge": bool(st.get("has_ridge", false)),
		"pyrolysis_vent_source": _last_pyrolysis_source,
		"tracked_buildings": _building_ids.size(),
		"active_building": _active_building_id,
		"construction_type": str(st.get("construction_type", "LEGACY_TIMBER")),
		"max_char_mm": float(st.get("max_char_mm", 0.0)),
		"min_reserve_ratio": float(st.get("min_reserve_ratio", 1.0)),
		"collapse_stage": int(st.get("collapse_stage", 1)),
		"collapse_zone_m": float(st.get("collapse_zone_m", 0.0)),
		"evacuate_ordered": bool(st.get("evacuate_ordered", false)),
		"strategy_recommendation": str(st.get("strategy_recommendation", "OFFENSIVE")),
	}


## Live NIST / UL FSRI / PF&R Battalion Chief structural integrity telemetry for HUD, size-up, and tests.
func get_structural_integrity_state(building_id: String = "") -> Dictionary:
	var bid := building_id if not building_id.is_empty() else _active_building_id
	if bid.is_empty() and not _building_ids.is_empty():
		bid = _building_ids[-1]
	if bid.is_empty() or not _buildings.has(bid):
		return {
			"active": false,
			"building_id": "",
			"address": "",
			"construction_type": CONSTRUCTION_NAMES[ConstructionType.LEGACY_TIMBER],
			"construction_type_id": ConstructionType.LEGACY_TIMBER,
			"construction_label": CONSTRUCTION_LABELS[ConstructionType.LEGACY_TIMBER],
			"roof_assembly_id": "craftsman_skip_sheathing",
			"roof_assembly_label": "1910s-1930s Craftsman 2x6 Rafters & Skip Sheathing",
			"roof_geometry": "pitched_gable",
			"pitched": true,
			"has_ridge": true,
			"max_char_mm": 0.0,
			"avg_char_mm": 0.0,
			"max_member_temp_c": AMBIENT_C,
			"min_section_modulus_ratio": 1.0,
			"steel_yield_ky": 1.0,
			"steel_expansion_mm": 0.0,
			"min_reserve_ratio": 1.0,
			"roof_sag_m": 0.0,
			"roof_sag_cm": 0.0,
			"wall_lean_deg": 0.0,
			"collapse_stage": CollapseStage.STAGE_1_SOLID,
			"collapse_stage_name": COLLAPSE_STAGE_NAMES[0],
			"collapse_mode": "V_SHAPE_ROOF",
			"wall_height_m": 3.8,
			"collapse_zone_m": 5.7,
			"collapsed_bays": 0,
			"total_bays": 0,
			"vent_open_m2": 0.0,
			"est_collapse_sec": -1.0,
			"water_arrested": false,
			"evacuate_ordered": false,
			"strategy_recommendation": "OFFENSIVE",
			"warning_cues": [] as Array[String],
			"warning_text": "",
		}
	var b: Dictionary = _buildings[bid]
	var ctype: int = int(b["construction_type"])
	var stage: int = int(b["collapse_stage"])
	var min_res: float = float(b["min_reserve_ratio"])
	var max_char: float = float(b["max_char_mm"])
	var max_sag: float = float(b["max_sag_m"])
	var lean_deg: float = float(b["wall_lean_deg"])
	var cz_m: float = float(b["collapse_zone_m"])
	var ev_ord: bool = min_res < STAGE_3_RESERVE or stage >= CollapseStage.STAGE_3_LOCAL_BURNTHROUGH
	var strategy := "OFFENSIVE"
	if ev_ord:
		strategy = "DEFENSIVE — EVACUATE COLLAPSE ZONE"
	elif min_res < 0.50 or stage >= CollapseStage.STAGE_2_SPONGY_SAG:
		strategy = "TRANSITIONAL"
	var cues := _build_warning_cues(b)
	var warn_text := _build_warning_text(b, strategy)
	var total_bays := 0
	if b["surfaces"].has(SURFACE_ROOF):
		total_bays = (b["surfaces"][SURFACE_ROOF]["integrity"] as PackedFloat32Array).size()
	var is_pitched: bool = bool(b.get("pitched", true))
	var b_has_ridge: bool = is_pitched and bool(b.get("has_ridge", is_pitched))
	var prof: Dictionary = get_roof_assembly_profile(ctype, is_pitched)
	var defl_mm: float = compute_sounding_deflection_mm(ctype, min_res, max_char, float(b["max_member_temp_c"]), max_sag)
	return {
		"active": true,
		"building_id": bid,
		"address": str(b.get("address", bid)),
		"construction_type": CONSTRUCTION_NAMES[ctype],
		"construction_type_id": ctype,
		"construction_label": CONSTRUCTION_LABELS[ctype],
		"roof_assembly_id": str(prof["assembly_id"]),
		"roof_assembly_label": str(prof["assembly_label"]),
		"roof_geometry": str(b.get("roof_geometry", "pitched_gable" if b_has_ridge else ("pitched_hip" if is_pitched else "flat_membrane"))),
		"pitched": is_pitched,
		"has_ridge": b_has_ridge,
		"sounding_deflection_mm": defl_mm,
		"max_char_mm": max_char,
		"avg_char_mm": float(b["avg_char_mm"]),
		"max_member_temp_c": float(b["max_member_temp_c"]),
		"min_section_modulus_ratio": float(b["min_section_ratio"]),
		"steel_yield_ky": float(b["steel_yield_ky"]),
		"steel_expansion_mm": float(b["steel_expansion_m"]) * 1000.0,
		"min_reserve_ratio": min_res,
		"roof_sag_m": max_sag,
		"roof_sag_cm": max_sag * 100.0,
		"wall_lean_deg": lean_deg,
		"collapse_stage": stage,
		"collapse_stage_name": COLLAPSE_STAGE_NAMES[clampi(stage - 1, 0, COLLAPSE_STAGE_NAMES.size() - 1)],
		"collapse_mode": str(b["collapse_mode"]),
		"wall_height_m": float(b["wall_height_m"]),
		"collapse_zone_m": cz_m,
		"collapsed_bays": int(b["collapsed_bays"]),
		"total_bays": total_bays,
		"vent_open_m2": float(b["vent_open_m2"]),
		"est_collapse_sec": float(b["est_collapse_sec"]),
		"water_arrested": bool(b["water_arrested"]),
		"evacuate_ordered": ev_ord,
		"strategy_recommendation": strategy,
		"warning_cues": cues,
		"warning_text": warn_text,
	}


func set_cell_integrity_for_test(world_pos: Vector3, surface_type: String, integrity: float) -> void:
	## Deterministic control of a single cell for verification and staged scenes. Lazily registers a
	## 12 m x 12 m axis-aligned grid at world_pos if none exists there yet.
	var surface := surface_type if (surface_type == SURFACE_ROOF or surface_type == SURFACE_FLOOR) else SURFACE_ROOF
	var bid := _ensure_test_building(world_pos, surface)
	var b: Dictionary = _buildings[bid]
	if not b["surfaces"].has(surface):
		_add_surface(b, surface, world_pos.y)
	var s: Dictionary = b["surfaces"][surface]
	var idx := _cell_index(b, world_pos.x, world_pos.z)
	if idx < 0 or idx >= s["integrity"].size():
		return
	var clamped := clampf(integrity, 0.0, 1.0)
	s["integrity"][idx] = clamped
	# Derive matching physical char & sag so telemetry and sounding strings stay physically coherent
	var eq_char := lerpf(5.0, 0.0, (clamped - SOLID_FLOOR) / maxf(1.0 - SOLID_FLOOR, 0.01)) if clamped >= SOLID_FLOOR else lerpf(14.5, 6.2, clamped / maxf(SOLID_FLOOR, 0.01))
	s["char_depth_mm"][idx] = eq_char
	s["sag_m"][idx] = _compute_sag_m(int(b["construction_type"]), clamped, float(b["span_m"]))
	if clamped >= 1.0:
		s["collapsed"][idx] = 0
	_recompute_building_aggregates(b, 0.0, false)


func reset_all() -> void:
	_buildings.clear()
	_building_ids.clear()
	_active_building_id = ""
	_in_sounding = false
	_since_last_sound_m = 0.0
	_last_player_xz = Vector2.INF * 0
	_collapse_cooldown = 0.0
	_underfoot_sink_cooldown = 0.0
	_sync_accum = 0.0
	_last_verdict = ""
	_last_status_text = ""
	_last_integrity = 1.0
	_last_deflection_mm = 0.0
	_last_acoustic_response = "CRISP_SOLID"
	_last_acoustic_pitch_hz = 325.0
	_last_roof_assembly_label = ""
	_last_pyrolysis_source = ""
	for r in _rings:
		var n: Node = r["node"]
		if is_instance_valid(n):
			n.queue_free()
	_rings.clear()
	for w in _pyrolysis_wisps:
		var wn: Node = w["node"]
		if is_instance_valid(wn):
			wn.queue_free()
	_pyrolysis_wisps.clear()
	for h in _breach_nodes:
		if is_instance_valid(h):
			h.queue_free()
	_breach_nodes.clear()
	for d in _debris:
		var dn: Node = d["node"]
		if is_instance_valid(dn):
			dn.queue_free()
	_debris.clear()
	for p in _audio_players:
		if is_instance_valid(p):
			p.queue_free()
	_audio_players.clear()


# =============================================================================
# PURE NIST / UL FSRI / NDS TR-10 / EUROCODE 5 & 3 PHYSICS EQUATIONS
# =============================================================================

## Classifies any Portland FMA 09 building into its real PF&R construction class.
static func classify_construction_type(meta: Dictionary) -> int:
	if meta.has("construction_type"):
		var raw: Variant = meta["construction_type"]
		if typeof(raw) == TYPE_INT:
			return clampi(int(raw), 0, CONSTRUCTION_NAMES.size() - 1)
		var rs := str(raw).to_upper()
		var idx := CONSTRUCTION_NAMES.find(rs)
		if idx >= 0:
			return idx
	var year: int = int(meta.get("year", 0))
	var use_s: String = str(meta.get("use", "")).to_lower()
	var tmpl: String = str(meta.get("template", "")).to_lower()
	var addr: String = str(meta.get("address", meta.get("label", ""))).to_lower()
	var stories: int = maxi(1, int(meta.get("stories", 1)))
	var lu: float = float(meta.get("lu", 12.0))
	var lv: float = float(meta.get("lv", 10.0))
	var area: float = lu * lv
	var pitched: bool = bool(meta.get("pitched", true))
	var is_multifamily: bool = "multi" in use_s or "apartment" in tmpl or "adu" in tmpl
	var is_residential: bool = "residential" in use_s or is_multifamily or "craftsman" in tmpl or "foursquare" in tmpl or "ranch" in tmpl or "bungalow" in tmpl
	var is_commercial: bool = (
		not is_residential and (
			"commercial" in use_s or "storefront" in tmpl or "firehouse" in tmpl
			or "grocery" in addr or "market" in addr or "warehouse" in addr
			or "fred meyer" in addr or "safeway" in addr or "new seasons" in addr
			or "hawthorne" in addr or "belmont" in addr or "division" in addr or "stark" in addr
			or (not pitched and area >= 220.0)
		)
	)
	if is_commercial:
		var is_big_box: bool = (
			"grocery" in addr or "market" in addr or "warehouse" in addr
			or "fred meyer" in addr or "safeway" in addr or "new seasons" in addr
			or "auto" in addr or (year >= 1950) or (year == 0 and area >= 450.0)
		)
		if is_big_box:
			return ConstructionType.UNPROTECTED_STEEL
		return ConstructionType.URM_BRICK
	if year >= 1975 or "multifamily" in tmpl or "cesar_apartments" in tmpl or (is_multifamily and (year == 0 or year >= 1970)):
		return ConstructionType.LIGHTWEIGHT_TRUSS
	if (year > 0 and year < 1965) or "craftsman" in tmpl or "foursquare" in tmpl or "ranch" in tmpl or "bungalow" in tmpl:
		return ConstructionType.LEGACY_TIMBER
	if not pitched and area >= 420.0:
		return ConstructionType.UNPROTECTED_STEEL
	if not pitched and area >= 150.0:
		return ConstructionType.URM_BRICK
	if stories >= 3 or area >= 260.0:
		return ConstructionType.LIGHTWEIGHT_TRUSS
	return ConstructionType.LEGACY_TIMBER


static func construction_type_name(ctype: int) -> String:
	return CONSTRUCTION_NAMES[clampi(ctype, 0, CONSTRUCTION_NAMES.size() - 1)]


static func construction_type_label(ctype: int) -> String:
	return CONSTRUCTION_LABELS[clampi(ctype, 0, CONSTRUCTION_LABELS.size() - 1)]


static func collapse_mode_for_building(ctype: int, stories: int, pitched: bool) -> String:
	match ctype:
		ConstructionType.URM_BRICK:
			return "OUTWARD_URM_WALL"
		ConstructionType.UNPROTECTED_STEEL:
			return "MIDSPAN_STEEL_ROOF"
		ConstructionType.LIGHTWEIGHT_TRUSS:
			return "LEAN_TO_PANCAKE" if stories >= 2 else "V_SHAPE_ROOF"
		_:
			return "V_SHAPE_ROOF" if pitched else "INVERTED_V_ROOF"


## Radiative + convective incident heat flux q_flux (kW/m^2) from upper gas layer onto pyrolyzing surface.
static func compute_radiative_flux_kwm2(gas_temp_c: float, surface_temp_c: float = WOOD_PYROLYSIS_ONSET_C) -> float:
	if gas_temp_c <= surface_temp_c:
		return 0.0
	var gk: float = gas_temp_c + KELVIN
	var sk: float = surface_temp_c + KELVIN
	var q_rad: float = 0.80 * SIGMA_KW * maxf(0.0, gk * gk * gk * gk - sk * sk * sk * sk)
	var q_conv: float = 0.025 * (gas_temp_c - surface_temp_c)
	return q_rad + q_conv


## NDS TR-10 / Eurocode 5 wood charring rate (mm/min), scaled nonlinearly by gas temp > 300 C & radiative flux.
## Returns exact 0.0 mm/min whenever gas_temp_c < 290 C (water cooling arrest) or <= 300 C pyrolysis onset.
static func compute_wood_char_rate_mm_min(gas_temp_c: float, beta_0: float = LEGACY_BETA_0_MM_MIN,
		wetness: float = 0.0, q_flux_kwm2: float = -1.0) -> float:
	if gas_temp_c < WATER_ARREST_TEMP_C or gas_temp_c <= WOOD_PYROLYSIS_ONSET_C:
		return 0.0
	var theta: float = clampf((gas_temp_c - WOOD_PYROLYSIS_ONSET_C) / (FIRE_HOT_C - WOOD_PYROLYSIS_ONSET_C), 0.0, 2.5)
	var q_flux: float = q_flux_kwm2 if q_flux_kwm2 >= 0.0 else compute_radiative_flux_kwm2(gas_temp_c, WOOD_PYROLYSIS_ONSET_C)
	var f_thermal: float = pow(theta, 0.55) * pow(maxf(q_flux / Q_FLUX_REF_KWM2, 0.0), 0.45)
	var wet_shield: float = 1.0 - clampf(wetness, 0.0, 1.0) * 0.85
	return beta_0 * f_thermal * wet_shield


## NDS TR-10 / Eurocode 5 EN 1995-1-2 reduced cross-section bending section modulus ratio:
##   b_eff = max(0, b - 2 * (d_char + d_zero)), d_eff = max(0, d - (d_char + d_zero))
##   S_ratio = (b_eff * d_eff^2) / (b * d^2)
static func compute_wood_section_modulus_ratio(b_mm: float, d_mm: float, char_depth_mm: float,
		zero_strength_mm: float = LEGACY_ZERO_STRENGTH_MM, ramp_mm: float = LEGACY_ZERO_RAMP_MM) -> float:
	if char_depth_mm <= 0.0 or b_mm <= 0.0 or d_mm <= 0.0:
		return 1.0
	var k_0: float = minf(1.0, char_depth_mm / maxf(ramp_mm, 0.1))
	var d_eff_loss: float = char_depth_mm + zero_strength_mm * k_0
	var b_eff: float = maxf(0.0, b_mm - 2.0 * d_eff_loss)
	var d_eff: float = maxf(0.0, d_mm - d_eff_loss)
	return clampf((b_eff * d_eff * d_eff) / (b_mm * d_mm * d_mm), 0.0, 1.0)


## Eurocode 3 (EN 1993-1-2 Table 3.1) / NIST NCSTAR carbon steel yield strength retention factor k_y(T).
## Exact anchor points: 1.0@<=400C, 0.78@500C, 0.47@600C, 0.23@700C, 0.11@800C, 0.06@900C, 0.0@>=1200C.
static func compute_steel_yield_factor_ky(steel_temp_c: float) -> float:
	if steel_temp_c <= 400.0:
		return 1.0
	if steel_temp_c <= 500.0:
		return lerpf(1.00, 0.78, (steel_temp_c - 400.0) / 100.0)
	if steel_temp_c <= 600.0:
		return lerpf(0.78, 0.47, (steel_temp_c - 500.0) / 100.0)
	if steel_temp_c <= 700.0:
		return lerpf(0.47, 0.23, (steel_temp_c - 600.0) / 100.0)
	if steel_temp_c <= 800.0:
		return lerpf(0.23, 0.11, (steel_temp_c - 700.0) / 100.0)
	if steel_temp_c <= 900.0:
		return lerpf(0.11, 0.06, (steel_temp_c - 800.0) / 100.0)
	if steel_temp_c < 1200.0:
		return lerpf(0.06, 0.00, (steel_temp_c - 900.0) / 300.0)
	return 0.0


## Eurocode 3 (EN 1993-1-2 Table 3.1) elastic modulus retention factor k_E(T) for realistic catenary sag.
static func compute_steel_modulus_factor_ke(steel_temp_c: float) -> float:
	if steel_temp_c <= 100.0:
		return 1.0
	if steel_temp_c <= 500.0:
		return lerpf(1.00, 0.60, (steel_temp_c - 100.0) / 400.0)
	if steel_temp_c <= 600.0:
		return lerpf(0.60, 0.31, (steel_temp_c - 500.0) / 100.0)
	if steel_temp_c <= 700.0:
		return lerpf(0.31, 0.13, (steel_temp_c - 600.0) / 100.0)
	if steel_temp_c <= 800.0:
		return lerpf(0.13, 0.09, (steel_temp_c - 700.0) / 100.0)
	if steel_temp_c < 1200.0:
		return lerpf(0.09, 0.00, (steel_temp_c - 800.0) / 400.0)
	return 0.0


## Steel thermal expansion elongation: delta_L = 12e-6 * dT * span_m (pushes bearing walls outward!).
static func compute_steel_expansion_m(steel_temp_c: float, span_m: float, ambient_c: float = AMBIENT_C) -> float:
	return STEEL_THERMAL_EXPANSION * maxf(0.0, steel_temp_c - ambient_c) * maxf(span_m, 1.0)


static func compute_structural_stage(min_reserve: float) -> int:
	if min_reserve > STAGE_2_RESERVE:
		return CollapseStage.STAGE_1_SOLID
	if min_reserve > STAGE_3_RESERVE:
		return CollapseStage.STAGE_2_SPONGY_SAG
	if min_reserve > STAGE_4_RESERVE:
		return CollapseStage.STAGE_3_LOCAL_BURNTHROUGH
	return CollapseStage.STAGE_4_FULL_COLLAPSE


static func _compute_sag_m(ctype: int, reserve: float, span_m: float) -> float:
	var loss := clampf(1.0 - reserve, 0.0, 1.0)
	if loss <= 0.10:
		return 0.0
	var span_scale := clampf(span_m / 8.0, 0.7, 1.8)
	match ctype:
		ConstructionType.LIGHTWEIGHT_TRUSS:
			# UL FSRI: engineered trusses exhibit far less warning sag before brittle snap!
			var u := smoothstep(0.25, 0.90, loss)
			return (0.015 + 0.085 * u * u) * span_scale
		ConstructionType.UNPROTECTED_STEEL:
			# Softening steel girders sag deeply before mid-span plastic hinge collapse
			var u := smoothstep(0.15, 0.92, loss)
			return (0.04 + 0.34 * u * u) * span_scale
		_:
			# Heavy sawn timber & URM roof joists give clear 0.05..0.28 m Stage 2-3 catenary sag warning
			var u := smoothstep(0.20, 0.88, loss)
			return (0.03 + 0.25 * u * u) * span_scale


## Distinguishes authentic Portland FMA 09 roof framing assemblies for Battalion-Chief roof sounding diagnostics.
static func get_roof_assembly_profile(ctype: int, pitched: bool = true) -> Dictionary:
	match ctype:
		ConstructionType.LIGHTWEIGHT_TRUSS:
			return {
				"assembly_id": "lightweight_gusset_truss",
				"assembly_label": "Modern Lightweight Wooden Gusset-Plate Trusses",
				"rafter_spec": "2x4 Engineered Wood Trusses w/ Stamped Metal Gusset Plates + OSB",
				"base_pitch_hz": 275.0,
				"healthy_deflection_mm": 2.6,
				"char_spongy_mm": SOUNDING_CHAR_SPONGY_MM,
				"gusset_warn_c": TRUSS_GUSSET_WARN_C,
			}
		ConstructionType.URM_BRICK:
			return {
				"assembly_id": "urm_bowstring_roof",
				"assembly_label": "Commercial Type III URM Bowstring / Heavy Bar-Joist Roof",
				"rafter_spec": "Type III URM Bowstring Truss / Pocketed Heavy Joists + Built-Up Roof",
				"base_pitch_hz": 240.0,
				"healthy_deflection_mm": 2.2,
				"char_spongy_mm": SOUNDING_CHAR_SPONGY_MM,
				"gusset_warn_c": 999.0,
			}
		ConstructionType.UNPROTECTED_STEEL:
			return {
				"assembly_id": "commercial_steel_bar_joist",
				"assembly_label": "Commercial Type II Open-Web Steel Bar-Joist & Metal Deck",
				"rafter_spec": "Unprotected Open-Web Steel Bar-Joists + Corrugated Q-Deck",
				"base_pitch_hz": 410.0,
				"healthy_deflection_mm": 1.9,
				"char_spongy_mm": 999.0,
				"gusset_warn_c": 380.0,
			}
		_:
			return {
				"assembly_id": "craftsman_skip_sheathing" if pitched else "legacy_heavy_timber_flat",
				"assembly_label": "1910s-1930s Craftsman 2x6 Rafters & Skip Sheathing" if pitched else "Legacy Dimensional 2x8 Timber Deck",
				"rafter_spec": "Dimensional 2x6 Douglas Fir @ 16 in OC + 1x6 Skip Sheathing" if pitched else "Solid-Sawn Douglas Fir Joists + Plank Deck",
				"base_pitch_hz": 325.0,
				"healthy_deflection_mm": 1.7,
				"char_spongy_mm": SOUNDING_CHAR_SPONGY_MM,
				"gusset_warn_c": 999.0,
			}


## Authentic underfoot / sounding-tool deck deflection (mm):
##   - Healthy structural deck: firm < 4.0 mm (1.7..3.8 mm depending on roof assembly).
##   - Heat-weakened / charring attic deck (char > 6 mm, lightweight truss gusset > 220 C, steel >= 380 C, or reserve < 0.65):
##     spongy 12.0..35.0 mm tactile/visual sink!
static func compute_sounding_deflection_mm(ctype: int, integrity: float, char_depth_mm: float,
		member_temp_c: float, sag_m: float = 0.0) -> float:
	var prof: Dictionary = get_roof_assembly_profile(ctype, true)
	var base_mm: float = float(prof["healthy_deflection_mm"])
	var is_gusset_exposed: bool = ctype == ConstructionType.LIGHTWEIGHT_TRUSS and member_temp_c > TRUSS_GUSSET_WARN_C
	var is_steel_soft: bool = ctype == ConstructionType.UNPROTECTED_STEEL and member_temp_c >= 380.0
	var is_char_weak: bool = ctype != ConstructionType.UNPROTECTED_STEEL and char_depth_mm > SOUNDING_CHAR_SPONGY_MM
	var is_reserve_weak: bool = integrity < SOLID_FLOOR
	if not (is_gusset_exposed or is_steel_soft or is_char_weak or is_reserve_weak):
		var wear_integ: float = clampf((1.0 - integrity) / maxf(1.0 - SOLID_FLOOR, 0.01), 0.0, 1.0)
		var wear_char: float = clampf(char_depth_mm / SOUNDING_CHAR_SPONGY_MM, 0.0, 1.0) if ctype != ConstructionType.UNPROTECTED_STEEL else 0.0
		var wear_temp: float = clampf((member_temp_c - AMBIENT_C) / (TRUSS_GUSSET_WARN_C - AMBIENT_C), 0.0, 1.0) if ctype == ConstructionType.LIGHTWEIGHT_TRUSS else clampf((member_temp_c - AMBIENT_C) / 360.0, 0.0, 1.0)
		var wear: float = maxf(wear_integ, maxf(wear_char * 0.8, wear_temp * 0.7))
		return clampf(base_mm + wear * (3.75 - base_mm), 1.0, HEALTHY_DEFLECTION_MAX_MM - 0.15)
	var w_integ: float = clampf((SOLID_FLOOR - integrity) / maxf(SOLID_FLOOR - CRITICAL_FLOOR, 0.01), 0.0, 1.0)
	var w_char: float = clampf((char_depth_mm - SOUNDING_CHAR_SPONGY_MM) / 10.0, 0.0, 1.0) if ctype != ConstructionType.UNPROTECTED_STEEL else 0.0
	var w_gusset: float = clampf((member_temp_c - TRUSS_GUSSET_WARN_C) / 180.0, 0.0, 1.0) if ctype == ConstructionType.LIGHTWEIGHT_TRUSS else 0.0
	var w_steel: float = clampf((member_temp_c - 380.0) / 260.0, 0.0, 1.0) if ctype == ConstructionType.UNPROTECTED_STEEL else 0.0
	var w_sag: float = clampf(sag_m / 0.25, 0.0, 1.0)
	var sev: float = maxf(maxf(w_integ, w_char), maxf(maxf(w_gusset, w_steel), w_sag))
	return clampf(lerpf(SPONGY_DEFLECTION_MIN_MM, SPONGY_DEFLECTION_MAX_MM, clampf(0.10 + 0.90 * sev, 0.0, 1.0)), SPONGY_DEFLECTION_MIN_MM, SPONGY_DEFLECTION_MAX_MM)


## Acoustic sounding response & pitch shift: crisp solid knock vs hollow drum-like weakened pitch drop vs cracking failure.
static func compute_sounding_acoustic_profile(ctype: int, integrity: float, char_depth_mm: float,
		member_temp_c: float, pitched: bool = true) -> Dictionary:
	var prof: Dictionary = get_roof_assembly_profile(ctype, pitched)
	var base_hz: float = float(prof["base_pitch_hz"])
	var defl_mm: float = compute_sounding_deflection_mm(ctype, integrity, char_depth_mm, member_temp_c, 0.0)
	var is_critical: bool = (
		integrity < CRITICAL_FLOOR
		or (ctype == ConstructionType.LIGHTWEIGHT_TRUSS and (member_temp_c >= TRUSS_GUSSET_FAIL_C or char_depth_mm >= 9.0))
		or (ctype == ConstructionType.UNPROTECTED_STEEL and member_temp_c >= 580.0)
		or (ctype != ConstructionType.UNPROTECTED_STEEL and char_depth_mm >= 13.5)
	)
	if is_critical:
		var ratio_c: float = 0.44
		return {
			"response": "CRACKING_FAILURE",
			"pitch_hz": base_hz * ratio_c,
			"base_pitch_hz": base_hz,
			"pitch_shift_ratio": ratio_c,
			"decay_ms": 215.0,
			"stream_key": "critical",
		}
	if defl_mm >= SPONGY_DEFLECTION_MIN_MM:
		var sev: float = clampf((defl_mm - SPONGY_DEFLECTION_MIN_MM) / (SPONGY_DEFLECTION_MAX_MM - SPONGY_DEFLECTION_MIN_MM), 0.0, 1.0)
		var ratio_s: float = lerpf(0.64, 0.48, sev)
		return {
			"response": "HOLLOW_DRUM",
			"pitch_hz": base_hz * ratio_s,
			"base_pitch_hz": base_hz,
			"pitch_shift_ratio": ratio_s,
			"decay_ms": lerpf(145.0, 205.0, sev),
			"stream_key": "spongy",
		}
	var mild_drop: float = clampf((1.0 - integrity) * 0.14, 0.0, 0.06)
	var ratio_ok: float = 1.0 - mild_drop
	return {
		"response": "CRISP_SOLID",
		"pitch_hz": base_hz * ratio_ok,
		"base_pitch_hz": base_hz,
		"pitch_shift_ratio": ratio_ok,
		"decay_ms": 55.0,
		"stream_key": "solid_steel" if ctype == ConstructionType.UNPROTECTED_STEEL else "solid",
	}


## Complete Battalion-Chief roof sounding diagnostic (pure & deterministic; respects real flat vs pitched geometry).
static func evaluate_sounding_diagnostics(ctype: int, integrity: float, char_depth_mm: float,
		member_temp_c: float, pitched: bool = true, has_ridge: bool = true, sag_m: float = 0.0) -> Dictionary:
	var eff_has_ridge: bool = pitched and has_ridge
	var prof: Dictionary = get_roof_assembly_profile(ctype, pitched)
	var defl_mm: float = compute_sounding_deflection_mm(ctype, integrity, char_depth_mm, member_temp_c, sag_m)
	var acoustic: Dictionary = compute_sounding_acoustic_profile(ctype, integrity, char_depth_mm, member_temp_c, pitched)
	var verdict: String = "solid"
	if str(acoustic["response"]) == "CRACKING_FAILURE":
		verdict = "critical"
	elif defl_mm >= SPONGY_DEFLECTION_MIN_MM:
		verdict = "spongy"
	var pyro_active: bool = (verdict != "solid") and (
		char_depth_mm > SOUNDING_CHAR_SPONGY_MM
		or member_temp_c > TRUSS_GUSSET_WARN_C
		or integrity < SOLID_FLOOR
	)
	var pyro_source: String = "membrane_seams_and_parapet"
	if pitched:
		pyro_source = "shingle_nails_and_ridge_vent" if eff_has_ridge else "shingle_nails"
	var res_pct: int = roundi(clampf(integrity, 0.0, 1.0) * 100.0)
	var status: String = ""
	if verdict == "solid":
		match ctype:
			ConstructionType.LIGHTWEIGHT_TRUSS:
				status = "SOLID DECK — LIGHTWEIGHT TRUSSES (%.1f mm DEFLECTION, %d%% RESERVE) — MONITOR ATTIC HEAT" % [defl_mm, res_pct]
			ConstructionType.URM_BRICK:
				status = "SOLID DECK — TYPE III URM BOWSTRING/JOIST (%.1f mm DEFLECTION, %d%% RESERVE)" % [defl_mm, res_pct]
			ConstructionType.UNPROTECTED_STEEL:
				status = "SOLID DECK — TYPE II STEEL BAR-JOIST (%.1f mm DEFLECTION, %d%% RESERVE)" % [defl_mm, res_pct]
			_:
				var tag := "2x6 RAFTERS & SKIP SHEATHING" if pitched else "HEAVY TIMBER DECK"
				status = "SOLID DECK — %s (%.1f mm DEFLECTION, %d%% RESERVE)" % [tag, defl_mm, res_pct]
	elif verdict == "spongy":
		match ctype:
			ConstructionType.LIGHTWEIGHT_TRUSS:
				status = "ROOF FEELS SPONGY — LIGHTWEIGHT TRUSS EXPOSURE — GET OFF ROOF! (%.0f mm SINK, GUSSET %.0f C)" % [defl_mm, member_temp_c]
			ConstructionType.URM_BRICK:
				status = "ROOF FEELS SPONGY — TYPE III URM BOWSTRING/JOIST CHAR %.1f mm (%.0f mm SINK, %d%% RESERVE) — EVACUATE ROOF!" % [char_depth_mm, defl_mm, res_pct]
			ConstructionType.UNPROTECTED_STEEL:
				status = "ROOF FEELS SPONGY — STEEL BAR-JOIST %.0f C (%.0f mm SINK, %d%% RESERVE) — GET OFF ROOF!" % [member_temp_c, defl_mm, res_pct]
			_:
				status = "ROOF FEELS SPONGY — 2x6 RAFTER CHAR %.1f mm (%.0f mm SINK, %d%% RESERVE) — BACK OUT TO BEARING WALL!" % [char_depth_mm, defl_mm, res_pct]
	else:
		match ctype:
			ConstructionType.LIGHTWEIGHT_TRUSS:
				status = "CRITICAL — ROOF FEELS SPONGY — LIGHTWEIGHT TRUSS EXPOSURE — GET OFF ROOF NOW! (GUSSET %.0f C, %.0f mm SINK)" % [member_temp_c, defl_mm]
			ConstructionType.URM_BRICK:
				status = "CRITICAL — EVACUATE URM BOWSTRING ROOF & COLLAPSE ZONE! CHAR %.1f mm (%.0f mm SINK, %d%% RESERVE)" % [char_depth_mm, defl_mm, res_pct]
			ConstructionType.UNPROTECTED_STEEL:
				status = "CRITICAL — EVACUATE ROOF! STEEL BAR-JOIST %.0f C (%.0f mm SINK, %d%% RESERVE)" % [member_temp_c, defl_mm, res_pct]
			_:
				status = "CRITICAL — EVACUATE ROOF! 2x6 RAFTER CHAR %.1f mm (%.0f mm SINK, %d%% RESERVE)" % [char_depth_mm, defl_mm, res_pct]
	return {
		"verdict": verdict,
		"status_text": status,
		"deflection_mm": defl_mm,
		"acoustic": acoustic,
		"roof_assembly_id": str(prof["assembly_id"]),
		"roof_assembly_label": str(prof["assembly_label"]),
		"pitched": pitched,
		"has_ridge": eff_has_ridge,
		"pyrolysis_smoke_active": pyro_active,
		"pyrolysis_vent_source": pyro_source,
	}


## Computes roof deck surface elevation without ever assuming a flat roof has a gable ridge.
static func compute_roof_deck_y_for_geometry(b: Dictionary, wx: float, wz: float, base_deck_y: float) -> float:
	if not bool(b.get("pitched", true)) or not bool(b.get("has_roof_slope", false)):
		return base_deck_y
	var eave_y: float = float(b.get("eave_y", base_deck_y))
	var peak_y: float = float(b.get("peak_y", eave_y))
	if peak_y <= eave_y + 0.05:
		return base_deck_y
	var center: Vector3 = b.get("center", Vector3.ZERO)
	var dx: float = wx - center.x
	var dz: float = wz - center.z
	var yaw: float = float(b.get("yaw", 0.0))
	var cs: float = cos(yaw)
	var sn: float = sin(yaw)
	var lx: float = absf(dx * cs - dz * sn)
	var ly: float = absf(dx * sn + dz * cs)
	var half_span: float = maxf(minf(float(b.get("lu", 8.0)), float(b.get("lv", 8.0))) * 0.5, 1.0)
	var cross: float = ly if float(b.get("lu", 8.0)) >= float(b.get("lv", 8.0)) else lx
	var t: float = clampf(cross / half_span, 0.0, 1.0)
	return lerpf(peak_y, eave_y, t)


# =============================================================================
# FIRE <-> NIST / UL FSRI STRUCTURAL INTEGRITY STEPPER
# =============================================================================

func _update_from_fire(delta: float, player_pos: Vector3) -> void:
	if _fire_eng == null or not is_instance_valid(_fire_eng) or not _fire_eng.has_method("get_fire_status"):
		return
	var status: Dictionary = _fire_eng.call("get_fire_status")
	if status.is_empty():
		return
	var fire_active: bool = bool(status.get("active", false))
	var extinguished: bool = bool(status.get("extinguished", false))
	var water_on: bool = bool(status.get("water_on", false))
	var attic_c: float = float(status.get("max_temp_c", AMBIENT_C))
	var upper_c: float = float(status.get("temp_upper_c", float(status.get("room_avg_temp_c", attic_c))))
	var q_flux: float = -1.0
	if _fire_eng.has_method("get_vvdc_state"):
		var vv: Dictionary = _fire_eng.call("get_vvdc_state")
		attic_c = maxf(attic_c, float(vv.get("attic_temp_c", attic_c)))
		upper_c = maxf(upper_c, float(vv.get("temp_upper_c", upper_c)))
		if vv.has("floor_flux_kw_m2"):
			var ff := float(vv.get("floor_flux_kw_m2", 0.0))
			if ff > 0.1:
				q_flux = maxf(ff, compute_radiative_flux_kwm2(maxf(attic_c, upper_c)))
	if not fire_active and not extinguished and _active_building_id.is_empty():
		return
	var fire_center := Vector3.ZERO
	if _fire_eng.has_method("get_fire_center"):
		fire_center = _fire_eng.call("get_fire_center")
	else:
		fire_center = player_pos
	var bid := _active_building_id
	if fire_active:
		bid = _ensure_fire_building(fire_center, status)
		_active_building_id = bid
	if bid.is_empty() or not _buildings.has(bid):
		return
	step_building_structural_physics(bid, upper_c, attic_c, fire_center, delta, water_on or extinguished, q_flux)


## Advances NIST/UL-FSRI structural physics for one tracked building. Callable directly from tests too!
func step_building_structural_physics(bid: String, upper_temp_c: float, attic_temp_c: float,
		fire_center: Vector3, delta: float, water_active: bool = false, q_flux_override: float = -1.0) -> Dictionary:
	if delta <= 0.0 or not _buildings.has(bid):
		return get_structural_integrity_state(bid)
	var b: Dictionary = _buildings[bid]
	var ctype: int = int(b["construction_type"])
	var dt_eff: float = delta * maxf(structural_time_scale, 0.01)
	var peak_c: float = maxf(upper_temp_c, attic_temp_c)
	var prev_min_reserve: float = float(b["min_reserve_ratio"])
	var water_arrest: bool = peak_c < WATER_ARREST_TEMP_C

	# Step roof surface grid with attic/upper layer peak temperature
	if b["surfaces"].has(SURFACE_ROOF):
		_step_surface_grid(b, SURFACE_ROOF, fire_center, peak_c, dt_eff, water_active, q_flux_override)
	if b["surfaces"].has(SURFACE_FLOOR):
		_step_surface_grid(b, SURFACE_FLOOR, fire_center, maxf(upper_temp_c, peak_c * 0.85), dt_eff, water_active, q_flux_override)

	# URM brick outward parapet/wall lean & steel tie-rod relaxation
	if ctype == ConstructionType.URM_BRICK:
		_step_urm_wall_lean(b, peak_c, dt_eff, water_arrest)
	elif ctype == ConstructionType.UNPROTECTED_STEEL:
		var exp_m := compute_steel_expansion_m(float(b["max_member_temp_c"]), float(b["span_m"]))
		b["steel_expansion_m"] = exp_m
		# Thermal expansion pushes exterior bearing walls outward (half elongation per bearing wall)
		var wall_h := maxf(float(b["wall_height_m"]), 3.0)
		b["wall_lean_deg"] = rad_to_deg(atan((0.5 * exp_m) / wall_h))

	_recompute_building_aggregates(b, delta, water_arrest)
	_process_collapse_stages(b, delta, prev_min_reserve)
	_sync_to_destructible_mgr(b, delta)
	return get_structural_integrity_state(bid)


func _step_surface_grid(b: Dictionary, surface: String, fire_center: Vector3, gas_temp_c: float,
		dt_eff: float, water_active: bool, q_flux_override: float) -> void:
	var s: Dictionary = b["surfaces"][surface]
	var integ: PackedFloat32Array = s["integrity"]
	var chars: PackedFloat32Array = s["char_depth_mm"]
	var temps: PackedFloat32Array = s["member_temp_c"]
	var peaks: PackedFloat32Array = s["peak_temp_c"]
	var gussets: PackedFloat32Array = s["gusset_reserve"]
	var sags: PackedFloat32Array = s["sag_m"]
	var wets: PackedFloat32Array = s["wetness"]
	var collapsed: PackedByteArray = s["collapsed"]

	var ctype: int = int(b["construction_type"])
	var span_m: float = float(b["span_m"])
	var center3: Vector3 = b["center"]
	var center_xz := Vector2(center3.x, center3.z)
	var fire_xz := Vector2(fire_center.x, fire_center.z)
	var yaw: float = float(b["yaw"])
	var lu: float = float(b["lu"])
	var lv: float = float(b["lv"])
	var nu: int = int(s["nu"])
	var nv: int = int(s["nv"])
	var cs: float = cos(yaw)
	var sn: float = sin(yaw)
	var sigma2: float = DEG_SIGMA_M * DEG_SIGMA_M

	for v in nv:
		for u in nu:
			var idx: int = v * nu + u
			if collapsed[idx] != 0:
				integ[idx] = 0.0
				continue
			var lx: float = (float(u) + 0.5) * CELL_M - lu * 0.5
			var ly: float = (float(v) + 0.5) * CELL_M - lv * 0.5
			var wx: float = center_xz.x + lx * cs + ly * sn
			var wz: float = center_xz.y - lx * sn + ly * cs
			var d2: float = (wx - fire_xz.x) * (wx - fire_xz.x) + (wz - fire_xz.y) * (wz - fire_xz.y)
			# Spatial thermal plume profile across the roof deck (peak 1.0 over fire seat, tapering radially)
			var falloff: float = exp(-d2 / sigma2)
			var local_gas_c: float = lerpf(AMBIENT_C, gas_temp_c, clampf(0.18 + 0.82 * falloff, 0.0, 1.0)) if gas_temp_c > AMBIENT_C else gas_temp_c
			if water_active:
				wets[idx] = minf(1.0, wets[idx] + dt_eff * 0.04)
			elif local_gas_c > 120.0 and wets[idx] > 0.0:
				wets[idx] = maxf(0.0, wets[idx] - dt_eff * 0.004)
			var wet: float = wets[idx]
			var t_mem: float = temps[idx]

			if ctype == ConstructionType.UNPROTECTED_STEEL:
				# Eurocode 3 lumped-capacitance unprotected bar-joist heating & water cooling recovery
				var gk: float = local_gas_c + KELVIN
				var sk: float = t_mem + KELVIN
				var q_conv_w: float = 25.0 * (local_gas_c - t_mem)
				var q_rad_w: float = 0.70 * 5.67e-8 * (gk * gk * gk * gk - sk * sk * sk * sk)
				var q_net_w: float = q_conv_w + q_rad_w
				if water_active and local_gas_c < WATER_ARREST_TEMP_C:
					q_net_w = minf(q_net_w, -180.0 * maxf(0.0, t_mem - 85.0))
				var dT_s: float = (STEEL_SECTION_FACTOR / STEEL_RHO_C) * q_net_w * dt_eff
				if dT_s >= 0.0:
					t_mem = minf(t_mem + dT_s, maxf(local_gas_c, t_mem))
				else:
					var floor_c: float = AMBIENT_C if water_active else minf(local_gas_c, t_mem)
					t_mem = maxf(AMBIENT_C, maxf(floor_c, t_mem + dT_s))
				temps[idx] = t_mem
				peaks[idx] = maxf(peaks[idx], t_mem)
				var ky: float = compute_steel_yield_factor_ky(t_mem)
				var raw_res: float = clampf((ky - STEEL_LOAD_UTILIZATION) / (1.0 - STEEL_LOAD_UTILIZATION), 0.0, 1.0)
				# If steel heated > 500 C, retains partial permanent plastic creep loss even after cooling;
				# if already yielded past Stage 4 (peak > 625 C), does not recover!
				var peak_t: float = peaks[idx]
				if peak_t >= 628.0:
					integ[idx] = minf(integ[idx], raw_res)
				else:
					var perm_loss: float = clampf((peak_t - 500.0) / 160.0, 0.0, 0.32) if peak_t > 500.0 else 0.0
					var max_recov: float = maxf(0.0, 1.0 - perm_loss)
					integ[idx] = clampf(minf(raw_res, max_recov), 0.0, 1.0)
				var ke: float = compute_steel_modulus_factor_ke(t_mem)
				var sag_now: float = _compute_sag_m(ctype, integ[idx], span_m) * clampf(1.0 / maxf(ke, 0.25) * 0.45, 0.5, 1.6)
				sags[idx] = maxf(sags[idx] * 0.85, sag_now)
				continue

			# Timber / Truss / URM thermal member tracking
			var target_mem_c: float = local_gas_c * (1.0 - wet * 0.55)
			if local_gas_c < WATER_ARREST_TEMP_C:
				# Water cooling arrest: cool surface below pyrolysis & zero out charring rate
				var cool_rate: float = 0.045 if water_active else 0.018
				t_mem = lerpf(t_mem, minf(local_gas_c, 95.0 if water_active else local_gas_c), clampf(dt_eff * cool_rate, 0.0, 1.0))
				temps[idx] = maxf(AMBIENT_C, t_mem)
				peaks[idx] = maxf(peaks[idx], temps[idx])
				# Lightweight metal gusset plates conduct heat into 3/8" wood teeth starting at > 220 C
				# (char rate stays strictly 0.0 mm/min below 290 C; water cooling stops softening immediately)
				if ctype == ConstructionType.LIGHTWEIGHT_TRUSS and not water_active and temps[idx] > TRUSS_GUSSET_WARN_C:
					var gw: float = clampf((temps[idx] - TRUSS_GUSSET_WARN_C) / (TRUSS_GUSSET_FAIL_C - TRUSS_GUSSET_WARN_C), 0.0, 1.0)
					gussets[idx] = maxf(0.45, gussets[idx] - 0.00045 * gw * (1.0 - wet * 0.85) * dt_eff)
					integ[idx] = minf(integ[idx], gussets[idx])
					sags[idx] = maxf(sags[idx], _compute_sag_m(ctype, integ[idx], span_m))
				continue
			t_mem = lerpf(t_mem, target_mem_c, clampf(dt_eff * 0.025, 0.0, 1.0))
			temps[idx] = t_mem
			peaks[idx] = maxf(peaks[idx], t_mem)

			var local_q: float = q_flux_override * clampf(0.20 + 0.80 * falloff, 0.0, 1.0) if q_flux_override >= 0.0 else -1.0
			match ctype:
				ConstructionType.LEGACY_TIMBER:
					var beta: float = compute_wood_char_rate_mm_min(local_gas_c, LEGACY_BETA_0_MM_MIN, wet, local_q)
					chars[idx] += beta * (dt_eff / 60.0)
					var s_rat: float = compute_wood_section_modulus_ratio(
						LEGACY_WIDTH_MM, LEGACY_DEPTH_MM, chars[idx], LEGACY_ZERO_STRENGTH_MM, LEGACY_ZERO_RAMP_MM)
					integ[idx] = clampf((s_rat - LEGACY_LOAD_UTILIZATION) / (1.0 - LEGACY_LOAD_UTILIZATION), 0.0, 1.0)
				ConstructionType.LIGHTWEIGHT_TRUSS:
					var beta_osb: float = compute_wood_char_rate_mm_min(local_gas_c, TRUSS_OSB_BETA_0_MM_MIN, wet, local_q)
					chars[idx] += beta_osb * (dt_eff / 60.0)
					var s_web: float = compute_wood_section_modulus_ratio(
						TRUSS_WEB_MM, TRUSS_DEPTH_MM, chars[idx], TRUSS_WEB_ZERO_MM, 1.5)
					var s_chord: float = compute_wood_section_modulus_ratio(
						TRUSS_CHORD_B_MM, TRUSS_CHORD_D_MM, chars[idx], 5.0, 5.0)
					var s_comp: float = 0.78 * s_web + 0.22 * s_chord
					var res_web: float = clampf((s_comp - TRUSS_LOAD_UTILIZATION) / (1.0 - TRUSS_LOAD_UTILIZATION), 0.0, 1.0)
					# Steel gusset plate tooth withdrawal accelerates sharply above 380 C
					if local_gas_c > TRUSS_GUSSET_FAIL_C and local_gas_c >= WATER_ARREST_TEMP_C:
						var g_fac: float = pow(clampf((local_gas_c - TRUSS_GUSSET_FAIL_C) / (FIRE_HOT_C - TRUSS_GUSSET_FAIL_C), 0.0, 2.5), 1.35)
						gussets[idx] = maxf(0.0, gussets[idx] - TRUSS_GUSSET_RATE_PER_S * g_fac * (1.0 - wet * 0.85) * dt_eff)
					integ[idx] = minf(res_web, gussets[idx])
				ConstructionType.URM_BRICK:
					var beta_urm: float = compute_wood_char_rate_mm_min(local_gas_c, LEGACY_BETA_0_MM_MIN, wet, local_q)
					chars[idx] += beta_urm * (dt_eff / 60.0)
					var s_urm: float = compute_wood_section_modulus_ratio(
						URM_JOIST_WIDTH_MM, URM_JOIST_DEPTH_MM, chars[idx], LEGACY_ZERO_STRENGTH_MM, LEGACY_ZERO_RAMP_MM)
					var res_joist: float = clampf((s_urm - URM_LOAD_UTILIZATION) / (1.0 - URM_LOAD_UTILIZATION), 0.0, 1.0)
					integ[idx] = minf(res_joist, float(b["parapet_tie_reserve"]))
			sags[idx] = maxf(sags[idx], _compute_sag_m(ctype, integ[idx], span_m))


func _step_urm_wall_lean(b: Dictionary, peak_c: float, dt_eff: float, water_arrest: bool) -> void:
	if water_arrest or peak_c < WATER_ARREST_TEMP_C:
		return
	var tie_res: float = float(b["parapet_tie_reserve"])
	# Beam-pocket levering from sagging timber joists + tie-rod thermal relaxation above 350 C
	var sag_leverage: float = clampf(float(b["max_sag_m"]) / 0.22, 0.0, 1.5)
	var therm_fac: float = clampf((peak_c - 320.0) / 330.0, 0.0, 2.0)
	var tie_loss: float = (0.00085 * therm_fac + 0.0014 * sag_leverage) * dt_eff
	tie_res = maxf(0.0, tie_res - tie_loss)
	b["parapet_tie_reserve"] = tie_res
	# Outward parapet lean grows non-linearly from 0 deg -> 6.5+ deg as tie reserve fails
	var lean_frac: float = clampf(1.0 - tie_res, 0.0, 1.0)
	var lean_deg: float = URM_WALL_LEAN_COLLAPSE_DEG * pow(lean_frac, 1.55) * 1.15
	b["wall_lean_deg"] = maxf(float(b["wall_lean_deg"]), lean_deg)


func _recompute_building_aggregates(b: Dictionary, real_delta: float, water_arrest: bool) -> void:
	var ctype: int = int(b["construction_type"])
	var prev_min: float = float(b["min_reserve_ratio"])
	var min_res: float = 1.0
	var max_char: float = 0.0
	var sum_char: float = 0.0
	var count_cells: int = 0
	var max_temp: float = AMBIENT_C
	var max_sag: float = 0.0
	var col_bays: int = 0
	var min_sec: float = 1.0

	if b["surfaces"].has(SURFACE_ROOF):
		var s: Dictionary = b["surfaces"][SURFACE_ROOF]
		var integ: PackedFloat32Array = s["integrity"]
		var chars: PackedFloat32Array = s["char_depth_mm"]
		var temps: PackedFloat32Array = s["member_temp_c"]
		var sags: PackedFloat32Array = s["sag_m"]
		var cols: PackedByteArray = s["collapsed"]
		count_cells = integ.size()
		for i in count_cells:
			var r: float = integ[i]
			min_res = minf(min_res, r)
			max_char = maxf(max_char, chars[i])
			sum_char += chars[i]
			max_temp = maxf(max_temp, temps[i])
			max_sag = maxf(max_sag, sags[i])
			if cols[i] != 0:
				col_bays += 1

	if ctype == ConstructionType.URM_BRICK:
		min_res = minf(min_res, float(b["parapet_tie_reserve"]))
		if float(b["wall_lean_deg"]) >= URM_WALL_LEAN_COLLAPSE_DEG:
			min_res = minf(min_res, STAGE_4_RESERVE * 0.85)
		min_sec = compute_wood_section_modulus_ratio(URM_JOIST_WIDTH_MM, URM_JOIST_DEPTH_MM, max_char, LEGACY_ZERO_STRENGTH_MM, LEGACY_ZERO_RAMP_MM)
	elif ctype == ConstructionType.UNPROTECTED_STEEL:
		var ky := compute_steel_yield_factor_ky(max_temp)
		b["steel_yield_ky"] = ky
		min_sec = ky
	elif ctype == ConstructionType.LIGHTWEIGHT_TRUSS:
		var sw := compute_wood_section_modulus_ratio(TRUSS_WEB_MM, TRUSS_DEPTH_MM, max_char, TRUSS_WEB_ZERO_MM, 1.5)
		var sc := compute_wood_section_modulus_ratio(TRUSS_CHORD_B_MM, TRUSS_CHORD_D_MM, max_char, 5.0, 5.0)
		min_sec = 0.78 * sw + 0.22 * sc
	else:
		min_sec = compute_wood_section_modulus_ratio(LEGACY_WIDTH_MM, LEGACY_DEPTH_MM, max_char, LEGACY_ZERO_STRENGTH_MM, LEGACY_ZERO_RAMP_MM)

	b["min_reserve_ratio"] = min_res
	b["max_char_mm"] = max_char
	b["avg_char_mm"] = sum_char / float(maxi(count_cells, 1))
	b["max_member_temp_c"] = max_temp
	b["max_sag_m"] = max_sag
	b["min_section_ratio"] = min_sec
	b["collapsed_bays"] = col_bays
	b["water_arrested"] = water_arrest and (max_char > 0.05 or max_temp > 80.0)
	var stage: int = CollapseStage.STAGE_4_FULL_COLLAPSE if bool(b["full_collapsed"]) else compute_structural_stage(min_res)
	b["collapse_stage"] = stage

	if real_delta > 0.0001:
		var inst_rate: float = maxf(0.0, (prev_min - min_res) / real_delta)
		var ema: float = float(b["reserve_decay_rate"])
		if water_arrest:
			ema = 0.0
		elif inst_rate > 0.0:
			ema = inst_rate if ema <= 0.00001 else lerpf(ema, inst_rate, clampf(real_delta * 1.5, 0.05, 0.5))
		else:
			ema = maxf(0.0, ema - real_delta * 0.002)
		b["reserve_decay_rate"] = ema

	var rate: float = float(b["reserve_decay_rate"])
	if stage >= CollapseStage.STAGE_4_FULL_COLLAPSE or min_res <= STAGE_4_RESERVE:
		b["est_collapse_sec"] = 0.0
	elif water_arrest or rate <= 0.00005:
		b["est_collapse_sec"] = -1.0
	else:
		b["est_collapse_sec"] = maxf(0.0, (min_res - STAGE_4_RESERVE) / rate)


func _process_collapse_stages(b: Dictionary, delta: float, _prev_min_reserve: float) -> void:
	var bid: String = b["id"]
	var stage: int = int(b["collapse_stage"])
	var prev_emitted: int = int(b["warning_stage_emitted"])
	b["creak_cooldown"] = maxf(0.0, float(b["creak_cooldown"]) - delta)
	b["bay_cave_cooldown"] = maxf(0.0, float(b["bay_cave_cooldown"]) - delta)

	# Emit Battalion Chief stage escalation warnings
	if stage > prev_emitted and stage >= CollapseStage.STAGE_2_SPONGY_SAG:
		b["warning_stage_emitted"] = stage
		var strat := "DEFENSIVE — EVACUATE COLLAPSE ZONE" if stage >= CollapseStage.STAGE_3_LOCAL_BURNTHROUGH else "TRANSITIONAL"
		structural_collapse_warning.emit(bid, stage, strat, float(b["collapse_zone_m"]), _build_warning_text(b, strat))

	# Stage 2+: periodic audible timber creaking / cracking warning cues
	if stage >= CollapseStage.STAGE_2_SPONGY_SAG and not bool(b["full_collapsed"]) and not bool(b["water_arrested"]):
		if float(b["creak_cooldown"]) <= 0.0:
			var center: Vector3 = b["center"]
			var deck_y: float = float(b["surfaces"][SURFACE_ROOF]["deck_y"]) if b["surfaces"].has(SURFACE_ROOF) else center.y + 3.0
			_play_creak(Vector3(center.x, deck_y, center.z))
			b["creak_cooldown"] = _rng.randf_range(5.0, 8.5) if stage == CollapseStage.STAGE_2_SPONGY_SAG else _rng.randf_range(2.5, 4.5)

	# Stage 3: automatic local roof burn-through / bay cave-in for bays <= 0.30 reserve
	if stage >= CollapseStage.STAGE_3_LOCAL_BURNTHROUGH and not bool(b["full_collapsed"]) and float(b["bay_cave_cooldown"]) <= 0.0:
		if b["surfaces"].has(SURFACE_ROOF):
			var s: Dictionary = b["surfaces"][SURFACE_ROOF]
			var integ: PackedFloat32Array = s["integrity"]
			var cols: PackedByteArray = s["collapsed"]
			var worst_idx: int = -1
			var worst_val: float = STAGE_3_RESERVE
			for i in integ.size():
				if cols[i] == 0 and integ[i] <= worst_val:
					worst_val = integ[i]
					worst_idx = i
			if worst_idx >= 0:
				_trigger_stage3_bay_burnthrough(b, SURFACE_ROOF, worst_idx)
				b["bay_cave_cooldown"] = 2.0

	# Stage 4: Full Structural / Roof Collapse!
	if stage >= CollapseStage.STAGE_4_FULL_COLLAPSE and not bool(b["full_collapsed"]):
		_trigger_stage4_full_collapse(b)


func _trigger_stage3_bay_burnthrough(b: Dictionary, surface: String, cell_index: int) -> void:
	var bid: String = b["id"]
	var s: Dictionary = b["surfaces"][surface]
	var cols: PackedByteArray = s["collapsed"]
	if cols[cell_index] != 0:
		return
	cols[cell_index] = 1
	s["integrity"][cell_index] = 0.0
	var cell_world := _cell_world_pos(b, s, cell_index)
	_spawn_breach_hole(cell_world, float(b["yaw"]))
	_spawn_debris(cell_world)
	_play_crash(cell_world)
	var vent_area := CELL_M * CELL_M
	b["vent_open_m2"] = float(b["vent_open_m2"]) + vent_area
	b["collapsed_bays"] = int(b["collapsed_bays"]) + 1
	# Open real vertical ventilation in FirePropagationEngine / FireZoneDynamics
	if _fire_eng != null and is_instance_valid(_fire_eng) and _fire_eng.has_method("register_roof_ventilation"):
		_fire_eng.call("register_roof_ventilation", cell_world, vent_area)
	# Drive 3D framing cave-in on DestructibleStructureManager
	_resolve_destructible_mgr()
	if _destructible_mgr != null and is_instance_valid(_destructible_mgr) and _destructible_mgr.has_method("trigger_structural_bay_collapse"):
		_destructible_mgr.call("trigger_structural_bay_collapse", bid, cell_world, cell_index)
	# Drop firefighter if standing on or right next to the failed bay!
	if _player != null and is_instance_valid(_player):
		var pp: Vector3 = _player.global_position
		if Vector2(pp.x - cell_world.x, pp.z - cell_world.z).length() <= CELL_M * 1.1 and absf(pp.y - float(s["deck_y"])) <= ON_SURFACE_VY_M:
			_drop_firefighter_through(b, s, cell_world, surface, pp)
	roof_bay_collapsed.emit(cell_world, bid, cell_index, vent_area)


func _trigger_stage4_full_collapse(b: Dictionary) -> void:
	b["full_collapsed"] = true
	b["collapse_stage"] = CollapseStage.STAGE_4_FULL_COLLAPSE
	b["est_collapse_sec"] = 0.0
	var bid: String = b["id"]
	var mode: String = str(b["collapse_mode"])
	var cz_m: float = float(b["collapse_zone_m"])
	var center: Vector3 = b["center"]
	var deck_y: float = float(b["surfaces"][SURFACE_ROOF]["deck_y"]) if b["surfaces"].has(SURFACE_ROOF) else center.y + 3.2
	var collapse_pos := Vector3(center.x, deck_y, center.z)
	_play_crash(collapse_pos)
	_spawn_debris(collapse_pos)
	# Open major vertical vent area in fire dynamics
	b["vent_open_m2"] = float(b["vent_open_m2"]) + 6.0
	if _fire_eng != null and is_instance_valid(_fire_eng) and _fire_eng.has_method("register_roof_ventilation"):
		_fire_eng.call("register_roof_ventilation", collapse_pos, 6.0)
	# Execute 3D multi-mode structural collapse on DestructibleStructureManager
	_resolve_destructible_mgr()
	if _destructible_mgr != null and is_instance_valid(_destructible_mgr) and _destructible_mgr.has_method("trigger_full_structural_collapse"):
		_destructible_mgr.call("trigger_full_structural_collapse", bid, mode)
	# Drop firefighter if still on the roof / upper floor during full collapse
	if _player != null and is_instance_valid(_player):
		var surf_info := _locate_surface(_player.global_position)
		if bool(surf_info["found"]) and str(surf_info["building_id"]) == bid:
			var s: Dictionary = b["surfaces"][surf_info["surface"]]
			_drop_firefighter_through(b, s, _player.global_position, str(surf_info["surface"]), _player.global_position)
	building_collapse_triggered.emit(collapse_pos, bid, mode, cz_m)


func _sync_to_destructible_mgr(b: Dictionary, delta: float) -> void:
	_sync_accum += delta
	if _sync_accum < 0.15:
		return
	_sync_accum = 0.0
	_resolve_destructible_mgr()
	if _destructible_mgr == null or not is_instance_valid(_destructible_mgr) or not _destructible_mgr.has_method("sync_structural_state_from_roof_grid"):
		return
	var st := get_structural_integrity_state(str(b["id"]))
	if b["surfaces"].has(SURFACE_ROOF):
		var s: Dictionary = b["surfaces"][SURFACE_ROOF]
		st["grid_nu"] = int(s["nu"])
		st["grid_nv"] = int(s["nv"])
		st["grid_integrity"] = s["integrity"]
		st["grid_char_mm"] = s["char_depth_mm"]
		st["grid_temp_c"] = s["member_temp_c"]
		st["grid_sag_m"] = s["sag_m"]
		st["grid_wetness"] = s["wetness"]
		st["grid_collapsed"] = s["collapsed"]
		st["center"] = b["center"]
		st["yaw"] = b["yaw"]
		st["lu"] = b["lu"]
		st["lv"] = b["lv"]
	_destructible_mgr.call("sync_structural_state_from_roof_grid", str(b["id"]), st)


func _build_warning_cues(b: Dictionary) -> Array[String]:
	var cues: Array[String] = []
	var ctype: int = int(b["construction_type"])
	var max_char: float = float(b["max_char_mm"])
	var max_sag_cm: float = float(b["max_sag_m"]) * 100.0
	var lean_deg: float = float(b["wall_lean_deg"])
	var max_temp: float = float(b["max_member_temp_c"])
	var stage: int = int(b["collapse_stage"])
	var is_pitched: bool = bool(b.get("pitched", true))
	var b_has_ridge: bool = is_pitched and bool(b.get("has_ridge", is_pitched))
	if bool(b["water_arrested"]):
		cues.append("Water cooling arrested charring (<290 C)")
	if max_sag_cm >= 4.0:
		if is_pitched and b_has_ridge:
			cues.append("Roof ridge/deck catenary sag %.0f cm" % max_sag_cm)
		elif is_pitched:
			cues.append("Pitched roof deck catenary sag %.0f cm" % max_sag_cm)
		else:
			cues.append("Flat roof deck catenary sag %.0f cm" % max_sag_cm)
	if max_char > SOUNDING_CHAR_SPONGY_MM or (ctype == ConstructionType.LIGHTWEIGHT_TRUSS and max_temp > TRUSS_GUSSET_WARN_C):
		if is_pitched and b_has_ridge:
			cues.append("Pressurized brown pyrolysis smoke puffing from shingle nails & ridge vent")
		elif is_pitched:
			cues.append("Pressurized brown pyrolysis smoke puffing from shingle nail lines")
		else:
			cues.append("Pressurized brown pyrolysis smoke puffing from membrane seams & parapet flashing")
	if ctype == ConstructionType.URM_BRICK and lean_deg >= 0.8:
		cues.append("URM brick parapet outward lean %.1f deg — mortar smoke push" % lean_deg)
	if ctype == ConstructionType.UNPROTECTED_STEEL and max_temp >= 480.0:
		var exp_mm := float(b["steel_expansion_m"]) * 1000.0
		cues.append("Steel bar-joists %.0f C (k_y=%.2f, +%.0f mm thrust)" % [max_temp, float(b["steel_yield_ky"]), exp_mm])
	if ctype == ConstructionType.LIGHTWEIGHT_TRUSS and max_temp >= TRUSS_GUSSET_FAIL_C:
		cues.append("Lightweight truss gusset plates >380 C — sudden brittle failure hazard")
	elif ctype == ConstructionType.LIGHTWEIGHT_TRUSS and max_temp > TRUSS_GUSSET_WARN_C:
		cues.append("ROOF FEELS SPONGY — LIGHTWEIGHT TRUSS EXPOSURE — GET OFF ROOF! (gussets %.0f C)" % max_temp)
	if max_char >= 2.0 and ctype != ConstructionType.UNPROTECTED_STEEL:
		cues.append("Structural rafter/joist char depth %.1f mm" % max_char)
	if stage >= CollapseStage.STAGE_2_SPONGY_SAG:
		cues.append("Audible timber cracking / structural groan")
	if stage >= CollapseStage.STAGE_3_LOCAL_BURNTHROUGH:
		cues.append("Collapse Zone %.1f m (1.5x wall height) — EVACUATE" % float(b["collapse_zone_m"]))
	return cues


func _build_warning_text(b: Dictionary, strategy: String) -> String:
	var ctype: int = int(b["construction_type"])
	var stage: int = int(b["collapse_stage"])
	var res_pct := roundi(clampf(float(b["min_reserve_ratio"]), 0.0, 1.0) * 100.0)
	var cz_m: float = float(b["collapse_zone_m"])
	var etc: float = float(b["est_collapse_sec"])
	var etc_s := ("ARRESTED" if bool(b["water_arrested"]) else ("COLLAPSED" if etc == 0.0 else ("~%.0fs" % etc if etc > 0.0 else "STABLE")))
	if stage >= CollapseStage.STAGE_4_FULL_COLLAPSE:
		return "COLLAPSE (%s) — %s | CLEAR %.0fm COLLAPSE ZONE!" % [str(b["collapse_mode"]), CONSTRUCTION_LABELS[ctype], cz_m]
	if stage >= CollapseStage.STAGE_3_LOCAL_BURNTHROUGH:
		return "EVACUATE ROOF & INTERIOR — %s | %d%% RESERVE | ETC %s | ZONE %.0fm" % [CONSTRUCTION_LABELS[ctype], res_pct, etc_s, cz_m]
	if stage >= CollapseStage.STAGE_2_SPONGY_SAG:
		if ctype == ConstructionType.UNPROTECTED_STEEL:
			return "%s — STEEL %.0f C (%d%% RESERVE) | ETC %s | %s" % [CONSTRUCTION_LABELS[ctype], float(b["max_member_temp_c"]), res_pct, etc_s, strategy]
		return "%s — CHAR %.1f mm / SAG %.0f cm (%d%% RESERVE) | ETC %s" % [CONSTRUCTION_LABELS[ctype], float(b["max_char_mm"]), float(b["max_sag_m"]) * 100.0, res_pct, etc_s]
	return "%s — SOLID (%d%% RESERVE)" % [CONSTRUCTION_LABELS[ctype], res_pct]


# =============================================================================
# BUILDING REGISTRY
# =============================================================================

func _resolve_destructible_mgr() -> void:
	if _destructible_mgr != null and is_instance_valid(_destructible_mgr):
		return
	var host := get_parent()
	if host == null:
		return
	for n in host.get_children():
		if n != self and n.has_method("get_active_construction_metadata"):
			_destructible_mgr = n
			return


func _ensure_fire_building(fire_center: Vector3, status: Dictionary) -> String:
	var bid := ""
	for id in _building_ids:
		var b: Dictionary = _buildings[id]
		var c: Vector3 = b["center"]
		if Vector2(c.x - fire_center.x, c.z - fire_center.z).length_squared() < 400.0:
			bid = id
			break
	if bid != "":
		return bid
	var lu := 16.0
	var lv := 12.0
	var yaw := 0.0
	var floor_y: float = _sample_ground(fire_center) + 0.1
	var ceiling_y := floor_y + 2.8
	var roof_y := floor_y + 3.2
	var ground_y: float = floor_y - 0.1
	var stories: int = 1
	var pitched: bool = true
	var has_ridge: bool = true
	var eave_y: float = roof_y
	var peak_y: float = roof_y
	var wall_height_m: float = 3.8
	var meta: Dictionary = {"address": str(status.get("address", ""))}

	if _fire_eng != null and is_instance_valid(_fire_eng) and _fire_eng.has_method("get_active_compartment_info"):
		var info: Dictionary = _fire_eng.call("get_active_compartment_info")
		if not info.is_empty():
			var frame: Transform3D = info.get("frame", Transform3D.IDENTITY)
			var outer: Rect2 = info.get("outer", Rect2(-8.0, -6.0, 16.0, 12.0))
			fire_center = frame.origin
			yaw = frame.basis.get_euler().y
			lu = maxf(outer.size.x, 6.0)
			lv = maxf(outer.size.y, 6.0)
			floor_y = float(info.get("floor_y", floor_y))
			ceiling_y = float(info.get("ceiling_y", floor_y + 2.8))
			roof_y = ceiling_y + 0.35
			eave_y = roof_y
			peak_y = roof_y
			ground_y = floor_y - 0.12
			wall_height_m = maxf(3.4, roof_y - ground_y + 0.5)
		var drawn_roof: Variant = _fire_eng.get("_roof")
		if drawn_roof is Dictionary and not (drawn_roof as Dictionary).is_empty():
			var dr: Dictionary = drawn_roof
			pitched = bool(dr.get("pitched", pitched))
			eave_y = float(dr.get("eave", roof_y))
			peak_y = float(dr.get("peak", eave_y)) if pitched else eave_y
			has_ridge = pitched and (bool(dr.get("gabled", false)) or float(dr.get("ridge", 0.0)) > 0.2)
			roof_y = eave_y

	# Enrich with real DestructibleStructureManager construction metadata if active
	_resolve_destructible_mgr()
	if _destructible_mgr != null and is_instance_valid(_destructible_mgr) and _destructible_mgr.has_method("get_active_construction_metadata"):
		var dm_meta: Dictionary = _destructible_mgr.call("get_active_construction_metadata", fire_center)
		if bool(dm_meta.get("found", false)):
			meta.merge(dm_meta, true)
			stories = maxi(1, int(dm_meta.get("stories", stories)))
			pitched = bool(dm_meta.get("pitched", pitched))
			has_ridge = pitched and bool(dm_meta.get("has_ridge", has_ridge))
			wall_height_m = maxf(3.2, float(dm_meta.get("wall_height_m", wall_height_m)))
			if dm_meta.has("roof_y"):
				roof_y = float(dm_meta["roof_y"])
				eave_y = roof_y
			if dm_meta.has("peak_y"):
				peak_y = float(dm_meta["peak_y"]) if pitched else eave_y
			if dm_meta.has("building_id") and not str(dm_meta["building_id"]).is_empty():
				bid = str(dm_meta["building_id"])

	meta["lu"] = lu
	meta["lv"] = lv
	meta["stories"] = stories
	meta["pitched"] = pitched
	meta["has_ridge"] = pitched and has_ridge
	meta["eave_y"] = eave_y
	meta["peak_y"] = peak_y if pitched else eave_y
	if bid.is_empty():
		bid = "bld_%s" % str(status.get("address", "%.0f_%.0f" % [fire_center.x, fire_center.z]))
	if _buildings.has(bid):
		return bid
	var b := _new_building(bid, fire_center, yaw, lu, lv, ground_y, meta, wall_height_m, stories, pitched)
	_add_surface(b, SURFACE_ROOF, roof_y)
	if roof_y - ceiling_y > 1.0 or stories >= 2:
		_add_surface(b, SURFACE_FLOOR, ceiling_y + 0.10)
	_buildings[bid] = b
	_building_ids.append(bid)
	return bid


func _ensure_test_building(world_pos: Vector3, surface: String) -> String:
	var snap := Vector2(snappedf(world_pos.x, 2.0), snappedf(world_pos.z, 2.0))
	var bid := "test_%.0f_%.0f" % [snap.x, snap.y]
	if _buildings.has(bid):
		return bid
	var center := Vector3(snap.x, world_pos.y, snap.y)
	var b := _new_building(bid, center, 0.0, 12.0, 12.0, world_pos.y - 3.3, {}, 3.8, 1, true)
	_add_surface(b, surface, world_pos.y)
	_buildings[bid] = b
	_building_ids.append(bid)
	return bid


## Registers a deterministic building directly (useful for staged scenarios & unit verification).
func register_building_for_physics(bid: String, center: Vector3, lu: float, lv: float,
		deck_y: float, ground_y: float, meta: Dictionary = {}) -> String:
	var stories: int = maxi(1, int(meta.get("stories", 1)))
	var pitched: bool = bool(meta.get("pitched", true))
	var wall_h: float = float(meta.get("wall_height_m", maxf(3.6, deck_y - ground_y + 0.6)))
	var m := meta.duplicate()
	m["lu"] = lu
	m["lv"] = lv
	m["stories"] = stories
	m["pitched"] = pitched
	if not m.has("eave_y"):
		m["eave_y"] = deck_y
	if not m.has("peak_y"):
		m["peak_y"] = deck_y
	var b := _new_building(bid, center, float(meta.get("yaw", 0.0)), lu, lv, ground_y, m, wall_h, stories, pitched)
	_add_surface(b, SURFACE_ROOF, deck_y)
	if stories >= 2:
		_add_surface(b, SURFACE_FLOOR, ground_y + (deck_y - ground_y) * 0.5)
	_buildings[bid] = b
	if not _building_ids.has(bid):
		_building_ids.append(bid)
	_active_building_id = bid
	return bid


func _new_building(id: String, center: Vector3, yaw: float, lu: float, lv: float, ground_y: float,
		meta: Dictionary = {}, wall_height_m: float = 3.8, stories: int = 1, pitched: bool = true) -> Dictionary:
	var nu: int = maxi(1, int(ceil(lu / CELL_M)))
	var nv: int = maxi(1, int(ceil(lv / CELL_M)))
	var ctype: int = classify_construction_type(meta)
	var span_m: float = minf(lu, lv)
	var eff_wall_h: float = wall_height_m
	if ctype == ConstructionType.URM_BRICK:
		eff_wall_h = maxf(wall_height_m, 4.2 + float(stories - 1) * 3.2 + 1.15) # includes brick parapet
	var eff_has_ridge: bool = pitched and bool(meta.get("has_ridge", pitched))
	var roof_geom: String = "flat_membrane"
	if pitched:
		roof_geom = "pitched_gable" if eff_has_ridge else "pitched_hip"
	var eave_y_val: float = float(meta.get("eave_y", meta.get("roof_y", center.y)))
	var has_explicit_peak: bool = pitched and meta.has("peak_y") and float(meta["peak_y"]) > eave_y_val + 0.05
	var peak_y_val: float = float(meta.get("peak_y", eave_y_val)) if has_explicit_peak else eave_y_val
	return {
		"id": id,
		"address": str(meta.get("address", id)),
		"center": center,
		"yaw": yaw,
		"lu": float(nu) * CELL_M,
		"lv": float(nv) * CELL_M,
		"nu": nu,
		"nv": nv,
		"ground_y": ground_y,
		"stories": stories,
		"pitched": pitched,
		"has_ridge": eff_has_ridge,
		"has_roof_slope": has_explicit_peak,
		"roof_geometry": roof_geom,
		"eave_y": eave_y_val,
		"peak_y": peak_y_val,
		"span_m": span_m,
		"wall_height_m": eff_wall_h,
		"collapse_zone_m": eff_wall_h * COLLAPSE_ZONE_HEIGHT_MULT,
		"construction_type": ctype,
		"collapse_mode": collapse_mode_for_building(ctype, stories, pitched),
		"collapse_stage": CollapseStage.STAGE_1_SOLID,
		"full_collapsed": false,
		"wall_lean_deg": 0.0,
		"parapet_tie_reserve": 1.0,
		"steel_expansion_m": 0.0,
		"steel_yield_ky": 1.0,
		"max_char_mm": 0.0,
		"avg_char_mm": 0.0,
		"max_member_temp_c": AMBIENT_C,
		"min_section_ratio": 1.0,
		"min_reserve_ratio": 1.0,
		"max_sag_m": 0.0,
		"reserve_decay_rate": 0.0,
		"est_collapse_sec": -1.0,
		"water_arrested": false,
		"vent_open_m2": 0.0,
		"collapsed_bays": 0,
		"creak_cooldown": 3.0,
		"bay_cave_cooldown": 0.0,
		"pyrolysis_cooldown": 0.4,
		"warning_stage_emitted": 1,
		"surfaces": {},
	}


func _add_surface(b: Dictionary, surface: String, deck_y: float) -> void:
	var nu: int = int(b["nu"])
	var nv: int = int(b["nv"])
	var n: int = nu * nv
	var integ := PackedFloat32Array()
	integ.resize(n)
	var chars := PackedFloat32Array()
	chars.resize(n)
	var temps := PackedFloat32Array()
	temps.resize(n)
	var peaks := PackedFloat32Array()
	peaks.resize(n)
	var gussets := PackedFloat32Array()
	gussets.resize(n)
	var sags := PackedFloat32Array()
	sags.resize(n)
	var wets := PackedFloat32Array()
	wets.resize(n)
	var col := PackedByteArray()
	col.resize(n)
	for i in n:
		integ[i] = 1.0
		chars[i] = 0.0
		temps[i] = AMBIENT_C
		peaks[i] = AMBIENT_C
		gussets[i] = 1.0
		sags[i] = 0.0
		wets[i] = 0.0
	b["surfaces"][surface] = {
		"deck_y": deck_y,
		"nu": nu,
		"nv": nv,
		"integrity": integ,
		"char_depth_mm": chars,
		"member_temp_c": temps,
		"peak_temp_c": peaks,
		"gusset_reserve": gussets,
		"sag_m": sags,
		"wetness": wets,
		"collapsed": col,
	}


func _cell_index(b: Dictionary, wx: float, wz: float) -> int:
	var center: Vector3 = b["center"]
	var dx: float = wx - center.x
	var dz: float = wz - center.z
	var yaw: float = float(b["yaw"])
	var cs: float = cos(yaw)
	var sn: float = sin(yaw)
	var lx: float = dx * cs - dz * sn
	var ly: float = dx * sn + dz * cs
	var nu: int = int(b["nu"])
	var nv: int = int(b["nv"])
	var u: int = int(floor((lx + float(nu) * CELL_M * 0.5) / CELL_M))
	var v: int = int(floor((ly + float(nv) * CELL_M * 0.5) / CELL_M))
	if u < 0 or u >= nu or v < 0 or v >= nv:
		return -1
	return v * nu + u


func _locate_surface(player_pos: Vector3) -> Dictionary:
	var out: Dictionary = {"found": false, "building_id": "", "surface": "", "cell_index": -1}
	var best_dy := ON_SURFACE_VY_M + 0.001
	for id in _building_ids:
		var b: Dictionary = _buildings[id]
		var idx := _cell_index(b, player_pos.x, player_pos.z)
		if idx < 0:
			continue
		for surf in b["surfaces"]:
			var s: Dictionary = b["surfaces"][surf]
			var sag: float = float(s["sag_m"][idx]) if idx < (s["sag_m"] as PackedFloat32Array).size() else 0.0
			var deck_y: float = float(s["deck_y"])
			var base_y: float = compute_roof_deck_y_for_geometry(b, player_pos.x, player_pos.z, deck_y) if surf == SURFACE_ROOF else deck_y
			var dy := minf(absf(player_pos.y - (base_y - sag)), absf(player_pos.y - (deck_y - sag)))
			if dy < best_dy:
				best_dy = dy
				out = {"found": true, "building_id": id, "surface": surf, "cell_index": idx}
	return out


func _sample_ground(pos: Vector3) -> float:
	if _wd != null and is_instance_valid(_wd) and _wd.has_method("sample_walk_height"):
		return float(_wd.call("sample_walk_height", pos.x, pos.z))
	return pos.y - 3.0


# =============================================================================
# UNDERFOOT FALL-THROUGH COLLAPSE
# =============================================================================

func _trigger_collapse(bid: String, surface: String, cell_index: int, player_pos: Vector3) -> void:
	var b: Dictionary = _buildings[bid]
	var s: Dictionary = b["surfaces"][surface]
	var s_col: PackedByteArray = s["collapsed"]
	var newly_collapsed := s_col[cell_index] == 0
	s_col[cell_index] = 1
	s["integrity"][cell_index] = 0.0
	var cell_world := _cell_world_pos(b, s, cell_index)
	if newly_collapsed:
		_spawn_breach_hole(cell_world, float(b["yaw"]))
		_spawn_debris(cell_world)
		_play_crash(cell_world)
		b["collapsed_bays"] = int(b["collapsed_bays"]) + 1
		if surface == SURFACE_ROOF:
			var vent_area := CELL_M * CELL_M
			b["vent_open_m2"] = float(b["vent_open_m2"]) + vent_area
			if _fire_eng != null and is_instance_valid(_fire_eng) and _fire_eng.has_method("register_roof_ventilation"):
				_fire_eng.call("register_roof_ventilation", cell_world, vent_area)
			_resolve_destructible_mgr()
			if _destructible_mgr != null and is_instance_valid(_destructible_mgr) and _destructible_mgr.has_method("trigger_structural_bay_collapse"):
				_destructible_mgr.call("trigger_structural_bay_collapse", bid, cell_world, cell_index)
			roof_bay_collapsed.emit(cell_world, bid, cell_index, vent_area)
	_drop_firefighter_through(b, s, cell_world, surface, player_pos)


func _drop_firefighter_through(b: Dictionary, s: Dictionary, cell_world: Vector3, surface: String, player_pos: Vector3) -> void:
	if _collapse_cooldown > 0.0:
		return
	var drop_target_y: float = maxf(float(s["deck_y"]) - DROP_M, float(b["ground_y"]) + DROP_SAFETY_M)
	drop_target_y = minf(drop_target_y, player_pos.y - 0.20)
	var drop_m := player_pos.y - drop_target_y
	if _player != null and is_instance_valid(_player) and _player.has_method("trigger_floor_collapse_drop"):
		_player.call("trigger_floor_collapse_drop", drop_target_y)
	_collapse_cooldown = 1.2
	firefighter_fell_through.emit(cell_world, surface, str(b["id"]), drop_m)


func _cell_world_pos(b: Dictionary, s: Dictionary, cell_index: int) -> Vector3:
	var nu: int = int(b["nu"])
	var u: int = cell_index % nu
	var v: int = cell_index / nu
	var lu: float = float(b["lu"])
	var lv: float = float(b["lv"])
	var lx: float = (float(u) + 0.5) * CELL_M - lu * 0.5
	var ly: float = (float(v) + 0.5) * CELL_M - lv * 0.5
	var yaw: float = float(b["yaw"])
	var cs: float = cos(yaw)
	var sn: float = sin(yaw)
	var center: Vector3 = b["center"]
	var wx: float = center.x + lx * cs + ly * sn
	var wz: float = center.z - lx * sn + ly * cs
	return Vector3(wx, float(s["deck_y"]), wz)


func _spawn_breach_hole(pos: Vector3, yaw: float) -> void:
	if not is_inside_tree():
		return
	var root := Node3D.new()
	root.name = "CollapseBreach"
	root.transform = Transform3D(Basis(Vector3.UP, yaw), pos + Vector3(0.0, 0.02, 0.0))
	var dark := StandardMaterial3D.new()
	dark.albedo_color = Color(0.03, 0.02, 0.02)
	dark.roughness = 1.0
	dark.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	dark.cull_mode = BaseMaterial3D.CULL_DISABLED
	var void_plane := MeshInstance3D.new()
	var pm := PlaneMesh.new()
	pm.size = Vector2(1.55, 1.55)
	void_plane.mesh = pm
	void_plane.material_override = dark
	void_plane.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	root.add_child(void_plane)
	var splinter := StandardMaterial3D.new()
	splinter.albedo_color = Color(0.09, 0.06, 0.04)
	splinter.roughness = 0.9
	splinter.emission_enabled = true
	splinter.emission = Color(0.85, 0.22, 0.03)
	splinter.emission_energy_multiplier = 0.75
	var jagged_len := 1.55
	for i in 4:
		var jag := MeshInstance3D.new()
		var jm := BoxMesh.new()
		jm.size = Vector3(jagged_len, 0.08, 0.08)
		jag.mesh = jm
		jag.material_override = splinter
		jag.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		var off := 0.78
		match i:
			0:
				jag.position = Vector3(0.0, 0.05, -off)
			1:
				jag.position = Vector3(0.0, 0.05, off)
			2:
				jag.position = Vector3(-off, 0.05, 0.0)
				jag.rotation.y = PI * 0.5
			3:
				jag.position = Vector3(off, 0.05, 0.0)
				jag.rotation.y = PI * 0.5
		root.add_child(jag)
	add_child(root)
	_breach_nodes.append(root)


func _spawn_debris(pos: Vector3) -> void:
	if not is_inside_tree():
		return
	while _debris.size() + DEBRIS_PER_COLLAPSE > DEBRIS_CAP and _debris.size() > 0:
		var oldest: Dictionary = _debris[0]
		var on: Node = oldest["node"]
		if is_instance_valid(on):
			on.queue_free()
		_debris.remove_at(0)
	var mat := StandardMaterial3D.new()
	mat.albedo_color = Color(0.085, 0.055, 0.035)
	mat.roughness = 0.95
	for i in DEBRIS_PER_COLLAPSE:
		var rb := RigidBody3D.new()
		rb.name = "CollapseDebris%d" % i
		rb.mass = 3.6
		rb.can_sleep = true
		rb.sleeping = false
		rb.continuous_cd = false
		var cs := CollisionShape3D.new()
		var box := BoxShape3D.new()
		box.size = Vector3(0.32, 0.06, 0.16)
		cs.shape = box
		rb.add_child(cs)
		var mi := MeshInstance3D.new()
		var bm := BoxMesh.new()
		bm.size = Vector3(0.32, 0.06, 0.16)
		mi.mesh = bm
		mi.material_override = mat
		mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		rb.add_child(mi)
		var jitter := Vector3(_rng.randf_range(-0.45, 0.45), 0.0, _rng.randf_range(-0.45, 0.45))
		rb.transform = Transform3D(
			Basis(Vector3.UP, _rng.randf_range(-PI, PI)) * Basis(Vector3.RIGHT, _rng.randf_range(-0.6, 0.6)),
			pos + Vector3(0.0, -0.10, 0.0) + jitter)
		add_child(rb)
		rb.linear_velocity = Vector3(_rng.randf_range(-1.0, 1.0), -2.3, _rng.randf_range(-1.0, 1.0))
		rb.angular_velocity = Vector3(_rng.randf_range(-3.0, 3.0), _rng.randf_range(-3.0, 3.0), _rng.randf_range(-3.0, 3.0))
		_debris.append({"node": rb, "t": DEBRIS_LIFE_S})


# =============================================================================
# VISUAL PROBE RING
# =============================================================================

func _build_shared_meshes() -> void:
	_ring_mesh_solid = _make_ring_mesh()
	_ring_mesh_spongy = _make_ring_mesh()
	_ring_mesh_critical = _make_ring_mesh()
	_wisp_mesh = QuadMesh.new()
	_wisp_mesh.size = Vector2(0.32, 0.32)


static func _make_ring_mesh() -> TorusMesh:
	var m := TorusMesh.new()
	m.inner_radius = 0.40
	m.outer_radius = 0.48
	m.ring_segments = 48
	m.rings = 12
	return m


func _spawn_ring(pos: Vector3, verdict: String, deflection_mm: float = 0.0) -> void:
	if not is_inside_tree():
		return
	var mi := MeshInstance3D.new()
	mi.name = "RoofSoundRing"
	var col := _verdict_color(verdict)
	var mat := StandardMaterial3D.new()
	mat.albedo_color = Color(col.r, col.g, col.b, 0.85)
	mat.emission_enabled = true
	mat.emission = col
	mat.emission_energy_multiplier = 4.5
	mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	mi.material_override = mat
	mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	match verdict:
		"solid":
			mi.mesh = _ring_mesh_solid
		"spongy":
			mi.mesh = _ring_mesh_spongy
		_:
			mi.mesh = _ring_mesh_critical
	var sink_m: float = clampf(deflection_mm * 0.001, 0.0, 0.045)
	var base_y: float = pos.y + 0.01
	mi.transform = Transform3D(Basis.IDENTITY, Vector3(pos.x, base_y - sink_m, pos.z))
	add_child(mi)
	_rings.append({"node": mi, "t": RING_LIFE_S, "dur": RING_LIFE_S, "mat": mat, "color": col, "verdict": verdict, "base_y": base_y, "sink_m": sink_m})


func _update_ambient_pyrolysis_wisps(delta: float) -> void:
	if not is_inside_tree():
		return
	for id in _building_ids:
		var b: Dictionary = _buildings[id]
		if bool(b.get("full_collapsed", false)) or bool(b.get("water_arrested", false)):
			continue
		var ctype: int = int(b.get("construction_type", ConstructionType.LEGACY_TIMBER))
		var max_char: float = float(b.get("max_char_mm", 0.0))
		var max_temp: float = float(b.get("max_member_temp_c", AMBIENT_C))
		var active_pyro: bool = max_char > SOUNDING_CHAR_SPONGY_MM or (ctype == ConstructionType.LIGHTWEIGHT_TRUSS and max_temp > TRUSS_GUSSET_WARN_C)
		if not active_pyro or not b["surfaces"].has(SURFACE_ROOF):
			continue
		var cd: float = float(b.get("pyrolysis_cooldown", 0.4)) - delta
		if cd > 0.0:
			b["pyrolysis_cooldown"] = cd
			continue
		b["pyrolysis_cooldown"] = _rng.randf_range(0.65, 1.15)
		var s: Dictionary = b["surfaces"][SURFACE_ROOF]
		var chars: PackedFloat32Array = s["char_depth_mm"]
		var temps: PackedFloat32Array = s["member_temp_c"]
		var hot_idx: int = -1
		var best_score: float = 0.0
		for i in chars.size():
			var sc: float = chars[i] + (maxf(0.0, temps[i] - TRUSS_GUSSET_WARN_C) * 0.05 if ctype == ConstructionType.LIGHTWEIGHT_TRUSS else 0.0)
			if sc > best_score:
				best_score = sc
				hot_idx = i
		if hot_idx >= 0:
			var wp: Vector3 = _cell_world_pos(b, s, hot_idx)
			wp.y = compute_roof_deck_y_for_geometry(b, wp.x, wp.z, float(s["deck_y"]))
			var is_pitched: bool = bool(b.get("pitched", true))
			var b_has_ridge: bool = is_pitched and bool(b.get("has_ridge", is_pitched))
			_spawn_pyrolysis_puff_cluster(wp, b, is_pitched, b_has_ridge, clampf(best_score / 12.0, 0.35, 1.0))


func _spawn_pyrolysis_puff_cluster(pos: Vector3, b: Dictionary, pitched: bool, has_ridge: bool, intensity: float) -> void:
	if not is_inside_tree():
		return
	if _wisp_mesh == null:
		_build_shared_meshes()
	# Nail-hole / membrane-seam wisp directly at the sounded / heated spot
	_spawn_single_pyrolysis_wisp(pos + Vector3(_rng.randf_range(-0.18, 0.18), 0.04, _rng.randf_range(-0.18, 0.18)), intensity, 0.34)
	if pitched and has_ridge and not b.is_empty():
		# Only pitched roofs with a real ridge emit secondary ridge-vent pyrolysis wisps (NEVER flat roofs!)
		var c: Vector3 = b.get("center", pos)
		var peak_y: float = float(b.get("peak_y", pos.y + 0.6))
		var ridge_p := Vector3(lerpf(pos.x, c.x, 0.65), maxf(pos.y, peak_y) + 0.06, lerpf(pos.z, c.z, 0.65))
		_spawn_single_pyrolysis_wisp(ridge_p, intensity * 1.15, 0.46)
	elif not pitched:
		# Flat roof membrane blister / parapet seam wisp
		_spawn_single_pyrolysis_wisp(pos + Vector3(_rng.randf_range(-0.45, 0.45), 0.05, _rng.randf_range(-0.45, 0.45)), intensity * 0.9, 0.40)


func _spawn_single_pyrolysis_wisp(pos: Vector3, intensity: float, base_scale: float) -> void:
	while _pyrolysis_wisps.size() >= PYROLYSIS_WISP_CAP and not _pyrolysis_wisps.is_empty():
		var old: Dictionary = _pyrolysis_wisps[0]
		var on: Node = old["node"]
		if is_instance_valid(on):
			on.queue_free()
		_pyrolysis_wisps.remove_at(0)
	var mi := MeshInstance3D.new()
	mi.name = "PyrolysisSmokeWisp"
	mi.mesh = _wisp_mesh
	var mat := StandardMaterial3D.new()
	# Pressurized tan-brown wood pyrolysis smoke
	mat.albedo_color = Color(0.42, 0.27, 0.15, clampf(0.42 + 0.36 * intensity, 0.35, 0.78))
	mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	mat.billboard_mode = BaseMaterial3D.BILLBOARD_ENABLED
	mat.cull_mode = BaseMaterial3D.CULL_DISABLED
	mi.material_override = mat
	mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	mi.transform = Transform3D(Basis.from_scale(Vector3.ONE * base_scale), pos)
	add_child(mi)
	var vel := Vector3(_rng.randf_range(-0.18, 0.18), _rng.randf_range(0.65, 1.35) * (0.7 + 0.6 * intensity), _rng.randf_range(-0.18, 0.18))
	_pyrolysis_wisps.append({"node": mi, "mat": mat, "vel": vel, "t": PYROLYSIS_WISP_LIFE_S, "dur": PYROLYSIS_WISP_LIFE_S, "base_scale": base_scale, "alpha": mat.albedo_color.a})


static func _verdict_color(verdict: String) -> Color:
	match verdict:
		"solid":
			return Color(0.10, 1.0, 0.35)
		"spongy":
			return Color(1.0, 0.70, 0.12)
		_:
			return Color(1.0, 0.15, 0.10)


func _update_visuals(delta: float) -> void:
	var still: Array = []
	for r in _rings:
		var t: float = float(r["t"]) - delta
		if t <= 0.0 or not is_instance_valid(r["node"]):
			var n: Node = r["node"]
			if is_instance_valid(n):
				n.queue_free()
			continue
		r["t"] = t
		var dur: float = float(r["dur"])
		var u: float = 1.0 - (t / dur)
		var mat: StandardMaterial3D = r["mat"]
		if mat:
			var pulse: float = 1.0
			match String(r["verdict"]):
				"spongy":
					pulse = 0.7 + 0.5 * sin(u * TAU * 2.5)
				"critical":
					pulse = 0.7 + 0.8 * sin(u * TAU * 4.5)
			mat.emission_energy_multiplier = maxf(0.0, 4.5 * (1.0 - u) * pulse)
			var c: Color = r["color"]
			mat.albedo_color = Color(c.r, c.g, c.b, (1.0 - u) * 0.85)
		var mi: MeshInstance3D = r["node"]
		var grow: float = 1.0 + u * 0.35
		mi.scale = Vector3(grow, 1.0, grow)
		var sink_m: float = float(r.get("sink_m", 0.0))
		if sink_m > 0.004:
			var bounce: float = exp(-u * 6.0) * cos(u * TAU * 1.8)
			mi.position.y = float(r.get("base_y", mi.position.y)) - sink_m * clampf(0.45 + 0.55 * bounce, 0.0, 1.0)
		still.append(r)
	_rings = still
	var live_wisps: Array = []
	for w in _pyrolysis_wisps:
		var t: float = float(w["t"]) - delta
		if t <= 0.0 or not is_instance_valid(w["node"]):
			var wn: Node = w["node"]
			if is_instance_valid(wn):
				wn.queue_free()
			continue
		w["t"] = t
		var dur: float = float(w["dur"])
		var u: float = 1.0 - (t / dur)
		var wn_mi: MeshInstance3D = w["node"]
		var vel: Vector3 = w["vel"]
		wn_mi.position += vel * delta
		vel.y *= exp(-delta * 0.55)
		w["vel"] = vel
		var sc: float = float(w["base_scale"]) * (1.0 + u * 2.2)
		wn_mi.scale = Vector3.ONE * sc
		var wmat: StandardMaterial3D = w["mat"]
		if wmat:
			var c_w: Color = wmat.albedo_color
			wmat.albedo_color = Color(c_w.r, c_w.g, c_w.b, float(w["alpha"]) * (1.0 - u) * smoothstep(0.0, 0.14, u))
		live_wisps.append(w)
	_pyrolysis_wisps = live_wisps
	var live_debris: Array = []
	for d in _debris:
		var t: float = float(d["t"]) - delta
		if t <= 0.0:
			var dn: Node = d["node"]
			if is_instance_valid(dn):
				dn.queue_free()
			continue
		d["t"] = t
		live_debris.append(d)
	_debris = live_debris
	var live_audio: Array[AudioStreamPlayer3D] = []
	for p in _audio_players:
		if not is_instance_valid(p):
			continue
		if p.playing:
			live_audio.append(p)
		else:
			p.queue_free()
	_audio_players = live_audio


# =============================================================================
# CHARACTER + AUDIO HOOKS
# =============================================================================

func _strike_character_sound(strength: float) -> void:
	var ch: Object = _resolve_character()
	if ch != null and ch.has_method("trigger_roof_sound_strike"):
		ch.call("trigger_roof_sound_strike", strength)


func _resolve_character() -> Object:
	if _player == null or not is_instance_valid(_player):
		return null
	if _player.has_method("trigger_roof_sound_strike"):
		return _player
	var ch: Variant = _player.get("character")
	if ch == null:
		return null
	if ch is Object and is_instance_valid(ch):
		return ch
	return null


func _apply_underfoot_sink_feedback(deflection_mm: float) -> void:
	if _player == null or not is_instance_valid(_player):
		return
	var norm: float = clampf((deflection_mm - SPONGY_DEFLECTION_MIN_MM) / (SPONGY_DEFLECTION_MAX_MM - SPONGY_DEFLECTION_MIN_MM), 0.15, 1.0)
	if _player.has_method("apply_tool_impact_feedback"):
		_player.call("apply_tool_impact_feedback", 0.22 + 0.45 * norm, Vector3.DOWN)


func _play_sound(pos: Vector3, verdict: String) -> void:
	if not _sound_streams.has(verdict) or not is_inside_tree():
		return
	_spawn_audio_player(pos, _sound_streams[verdict])


func _play_sounding_acoustic(pos: Vector3, verdict: String, acoustic: Dictionary) -> void:
	if not is_inside_tree():
		return
	var key: String = str(acoustic.get("stream_key", verdict))
	if not _sound_streams.has(key):
		key = verdict
	if not _sound_streams.has(key):
		return
	var pl := _spawn_audio_player(pos, _sound_streams[key])
	var shift: float = float(acoustic.get("pitch_shift_ratio", 1.0))
	if key == "spongy":
		# Spongy WAV is already synthesized at low hollow drum pitch; modulate around 0.85..1.12
		pl.pitch_scale = clampf(0.75 + 0.55 * shift, 0.72, 1.18)
	elif key == "critical":
		pl.pitch_scale = clampf(0.85 + 0.30 * shift, 0.78, 1.10)
	else:
		pl.pitch_scale = clampf(float(acoustic.get("pitch_hz", 310.0)) / 310.0, 0.72, 1.42)


func _play_crash(pos: Vector3) -> void:
	if _crash_stream == null or not is_inside_tree():
		return
	_spawn_audio_player(pos, _crash_stream)


func _play_creak(pos: Vector3) -> void:
	if _creak_stream == null or not is_inside_tree():
		return
	_spawn_audio_player(pos, _creak_stream)


func _spawn_audio_player(pos: Vector3, stream: AudioStream) -> AudioStreamPlayer3D:
	var pl := AudioStreamPlayer3D.new()
	pl.unit_size = 14.0
	pl.max_distance = 45.0
	pl.transform.origin = pos
	pl.stream = stream
	pl.autoplay = true
	add_child(pl)
	_audio_players.append(pl)
	return pl


# =============================================================================
# PROCEDURAL 22 050 HZ PCM BUILD (SOLID / SPONGY / CRITICAL + CREAK + CRASH)
# =============================================================================

func _build_procedural_audio() -> void:
	_sound_streams["solid"] = _build_solid_stream()
	_sound_streams["solid_steel"] = _build_solid_steel_stream()
	_sound_streams["spongy"] = _build_spongy_stream()
	_sound_streams["critical"] = _build_critical_stream()
	_crash_stream = _build_crash_stream()
	_creak_stream = _build_creak_stream()


static func _make_wav(pcm: PackedByteArray) -> AudioStreamWAV:
	var s := AudioStreamWAV.new()
	s.format = AudioStreamWAV.FORMAT_16_BITS
	s.mix_rate = AUDIO_MIX_RATE
	s.stereo = false
	s.data = pcm
	return s


static func _write_s16(pcm: PackedByteArray, i: int, sample: float) -> void:
	var v: int = clampi(int(round(clampf(sample, -1.0, 1.0) * 32000.0)), -32767, 32767)
	if v < 0:
		v += 65536
	pcm[i * 2] = v & 0xFF
	pcm[i * 2 + 1] = (v >> 8) & 0xFF


static func _build_solid_stream() -> AudioStreamWAV:
	var dur := 0.055
	var n: int = int(float(AUDIO_MIX_RATE) * dur)
	var pcm := PackedByteArray()
	pcm.resize(n * 2)
	for i in n:
		var t: float = float(i) / float(AUDIO_MIX_RATE)
		var env: float = exp(-t * 90.0)
		var s: float = sin(TAU * 310.0 * t) * 0.55 + sin(TAU * 620.0 * t) * 0.35
		_write_s16(pcm, i, s * env * 0.9)
	return _make_wav(pcm)


static func _build_solid_steel_stream() -> AudioStreamWAV:
	# Crisp metallic Q-deck / open-web steel bar-joist ring when healthy
	var dur := 0.085
	var n: int = int(float(AUDIO_MIX_RATE) * dur)
	var pcm := PackedByteArray()
	pcm.resize(n * 2)
	for i in n:
		var t: float = float(i) / float(AUDIO_MIX_RATE)
		var env: float = exp(-t * 48.0)
		var s: float = sin(TAU * 410.0 * t) * 0.48 + sin(TAU * 985.0 * t) * 0.32 + sin(TAU * 1640.0 * t) * 0.20
		_write_s16(pcm, i, s * env * 0.85)
	return _make_wav(pcm)


static func _build_spongy_stream() -> AudioStreamWAV:
	# Hollow drum-like pitch-shifted deck response with low resonant membrane boom + timber flex creak
	var dur := 0.175
	var n: int = int(float(AUDIO_MIX_RATE) * dur)
	var pcm := PackedByteArray()
	pcm.resize(n * 2)
	var rng := RandomNumberGenerator.new()
	rng.seed = 0x10CE10
	var creak := 0.0
	for i in n:
		var t: float = float(i) / float(AUDIO_MIX_RATE)
		var env: float = exp(-t * 17.0)
		var drum: float = sin(TAU * (108.0 - 24.0 * t) * t) * 0.65 + sin(TAU * 164.0 * t) * 0.28
		var nz: float = rng.randf_range(-1.0, 1.0)
		creak = lerpf(creak, nz, 0.14)
		_write_s16(pcm, i, (drum + creak * 0.20) * env * 0.92)
	return _make_wav(pcm)


static func _build_critical_stream() -> AudioStreamWAV:
	var dur := 0.20
	var n: int = int(float(AUDIO_MIX_RATE) * dur)
	var pcm := PackedByteArray()
	pcm.resize(n * 2)
	var rng := RandomNumberGenerator.new()
	rng.seed = 0xC0A51EE
	for i in n:
		var t: float = float(i) / float(AUDIO_MIX_RATE)
		var crack_env: float = exp(-t * 55.0) * (1.0 - exp(-t * 900.0))
		var rumble_env: float = exp(-t * 11.0)
		var crack: float = rng.randf_range(-1.0, 1.0) * crack_env * 1.4
		var rumble: float = sin(TAU * (90.0 - 40.0 * t) * t) * rumble_env * 0.8
		var splinter: float = sin(TAU * 1850.0 * t) * exp(-t * 180.0) * 0.4
		_write_s16(pcm, i, (crack + rumble + splinter) * 0.9)
	return _make_wav(pcm)


static func _build_creak_stream() -> AudioStreamWAV:
	# Stage 2/3 timber strain groan & stick-slip crack warning cue
	var dur := 0.65
	var n: int = int(float(AUDIO_MIX_RATE) * dur)
	var pcm := PackedByteArray()
	pcm.resize(n * 2)
	var rng := RandomNumberGenerator.new()
	rng.seed = 0x57A11E
	var phase := 0.0
	var slip := 0.0
	for i in n:
		var t: float = float(i) / float(AUDIO_MIX_RATE)
		var u: float = t / dur
		var hz: float = 34.0 + 42.0 * u * u
		phase += hz / float(AUDIO_MIX_RATE)
		if phase >= 1.0:
			phase -= 1.0
			slip = rng.randf_range(0.5, 1.0)
		slip *= 0.992
		var env: float = sin(PI * u)
		var tone: float = sin(TAU * (155.0 + 45.0 * u) * t) * 0.55 + sin(TAU * 310.0 * t) * 0.25
		var pop: float = rng.randf_range(-1.0, 1.0) * exp(-absf(t - 0.42) * 140.0) * 0.75
		_write_s16(pcm, i, (tone * slip * env * 0.8 + pop) * 0.85)
	return _make_wav(pcm)


static func _build_crash_stream() -> AudioStreamWAV:
	var dur := 1.1
	var n: int = int(float(AUDIO_MIX_RATE) * dur)
	var pcm := PackedByteArray()
	pcm.resize(n * 2)
	var rng := RandomNumberGenerator.new()
	rng.seed = 0xC7A5417E
	for i in n:
		var t: float = float(i) / float(AUDIO_MIX_RATE)
		var slam_env: float = exp(-t * 4.5)
		var tail_env: float = exp(-t * 2.2) * (1.0 - exp(-t * 60.0))
		var slam: float = sin(TAU * (55.0 + 25.0 * exp(-t * 8.0)) * t) * slam_env * 1.1
		var clatter: float = rng.randf_range(-1.0, 1.0) * tail_env * 0.55
		var mid: float = sin(TAU * 220.0 * t + 0.5 * sin(TAU * 8.0 * t)) * exp(-t * 3.0) * 0.35
		_write_s16(pcm, i, (slam + clatter + mid) * 0.85)
	return _make_wav(pcm)
