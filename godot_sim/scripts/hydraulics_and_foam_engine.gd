class_name HydraulicsAndFoamEngine
extends Node3D
## V17 NEON-HYDRAULICS-PUMP — Authentic PF&R Engine 9 (Unit A171, Pierce Enforcer,
## Waterous 1,500 GPM) NFPA / IFSTA / Hazen-Williams Hydraulics & Class-A Foam Engine.
##
## Exact textbook Pump Discharge Pressure equation:
##     PDP = NP + FL + EP + AP
##   - Fog nozzle (100 PSI standard / 75 PSI low-pressure), Smooth-bore (50 PSI handline / 80 PSI master stream)
##   - Exact Hazen-Williams Friction Loss: FL = C · (Q / 100)^2 · (L / 100)
##       * 1.75" attack line (BHL / Preconnects / Rear Bed #1): C = 15.5
##       * 2.5"  heavy attack / blitz (Discharges #3/#4 / Rear Bed #2): C = 2.0
##       * 3.0"  hydrant supply w/ Rear Hydrant Gate (Beds #3/#4): C = 0.8 (AP = 10 PSI above 350 GPM)
##       * 1.0"  officer-side red rubber booster reel (25-40 GPM): C = 150.0
##       * 5.0"  LDH hydrant supply: C = 0.08 (AP = 10 PSI above 350 GPM)
##   - Real Elevation Pressure: EP = 0.434 · Δh_ft (~5 PSI per story / 1.42388 PSI/m)
##   - Waterous 1,500 GPM pump cavitation & compound vacuum (-15 to -30" Hg) physics
##   - Dual 3" siamesed hydrant supply hydraulics (C = 0.8 single / C = 0.2 siamesed dual)
##   - Dynamic Water-Hammer shockwave (+35 to +90 PSI rapid bail closure, softened by Waterous governor)
##   - Hose-Kink flow restriction (> 115° bend) & 500-gallon booster tank slosh/drawdown telemetry
##   - Class-A Silv-Ex Foam Proportioner (30-gal cell, 0.3% A171 default / 0.5% / 1.0%, 1.35x knockdown)
##   - Real NFPA Nozzle Reaction Force:
##       * Fog:         NR = 0.0505 · Q_gpm · sqrt(NP_psi)   [lbf]
##       * Smooth-bore: NR = 1.57 · d_in^2 · NP_psi          [lbf]
##   - Pooled Class-A CAFS blanket deposition layer (96 batched MultiMeshInstance3D patches, 90 s fade).
##
## PUBLIC API (100% backwards-compatible + Wave NEON-SLOSH-HOSE-HYDRAULICS upgrades)
##   setup(wd, pump_ref = null, hose_ref = null)
##   get_tank_water_gallons() -> float
##   get_tank_fill_fraction() -> float
##   get_tank_water_kg() -> float
##   set_tank_water_gallons(gal)
##   consume_tank_water(flow_gpm, dt) -> float
##   calc_tank_drawdown_seconds(tank_gal_avail, flow_gpm) -> float
##   compute_line_hydraulics(line_id, pump_psi, length_m, elev_delta_m = 0.0, hydrant_psi = 0.0, nozzle_psi_override = -1.0, kink_severity = 0.0, supply_line_count = 1)
##   compute_pdp_exact(nozzle_psi, c_coeff, flow_gpm, length_ft, elev_delta_ft = 0.0, appliance_loss_psi = 0.0)
##   calc_friction_loss_psi(c_coeff, flow_gpm, length_ft)
##   calc_siamesed_c_coeff(single_c, line_count)
##   calc_elevation_pressure_psi(elev_delta_m)
##   calc_elevation_pressure_from_positions(nozzle_world_pos, engine_world_pos)
##   calc_nozzle_reaction_lbf(nozzle_type, nozzle_psi, flow_gpm, tip_diameter_in = 0.0)
##   calc_water_hammer_surge_psi(flow_drop_gpm, close_time_s, governor_engaged = true, line_length_ft = 200.0)
##   calc_kink_flow_multiplier(max_bend_deg, kink_count = 1)
##   trigger_water_hammer(flow_drop_gpm, close_time_s = 0.08, governor_engaged = true, line_length_ft = 200.0)
##   step_water_hammer(dt)
##   evaluate_pump_cavitation(demand_gpm, hydrant_psi, hydrant_open, tank_open, tank_gal, supply_kinked = false, time_s = 0.0, supply_line_count = 1)
##   set_fog_low_pressure(enabled)
##   set_foam_percentage(pct)
##   toggle_foam(force_state = -1)
##   cycle_foam_ratio()
##   consume_foam_concentrate(water_gpm, dt)
##   get_foam_effectiveness_mult()
##   get_nozzle_reaction_lbf(line_id = "")
##   get_bhl_chart_pdp(line_id, length_ft, flow_gpm = -1.0, elev_delta_ft = 0.0, low_pressure_fog = false)
##   deposit_foam_blanket(hit_pos, hit_normal, gpm, dt)
##   get_hydraulics_telemetry()
##   reset_all()


# ---------------------------------------------------------------------------
# Units & conversions
# ---------------------------------------------------------------------------
const FT_PER_M: float = 3.28084
const M_PER_FT: float = 0.3048
const PSI_PER_FT_ELEV: float = 0.434                      # ΔP_elev = 0.434 · Δh_ft (~5 PSI / story)
const PSI_PER_M_ELEV: float = 1.42388                     # 0.434 * 3.28084
const PSI_PER_STORY_FT: float = 11.52                     # ~5.0 PSI per standard commercial/residential story

# ---------------------------------------------------------------------------
# Waterous 1,500 GPM Pump limits, booster tank & cavitation thresholds
# ---------------------------------------------------------------------------
const MAX_PUMP_GPM: float = 1500.0
const BOOSTER_TANK_MIN_GAL: float = 500.0
const BOOSTER_TANK_CAPACITY_GAL: float = 500.0            # Engine 9 A171 500-gal Pierce Enforcer booster tank
const BOOSTER_TANK_MAX_GAL: float = 750.0
const LOW_TANK_WARNING_GAL: float = 125.0                 # 25% of 500-gal booster tank
const LOW_TANK_WARNING_FRAC: float = 0.25
const WATER_KG_PER_GAL: float = 3.78541                   # ~1,892.7 kg (4,173 lb) full 500-gal slosh load
const TANK_ONLY_SAFE_GPM: float = 500.0                   # Tank-to-pump over 500 GPM cavitates
const MIN_INTAKE_PSI_CAVITATION: float = 20.0             # Below 20 PSI residual, pump cavitates
const CAVITATION_VACUUM_START_INHG: float = -15.0         # Compound intake gauge vacuum onset
const MAX_VACUUM_INHG: float = -30.0                      # Max compound gauge vacuum (-30" Hg)
const MAX_PDP_PSI: float = 400.0
const APPLIANCE_FLOW_THRESHOLD_GPM: float = 350.0         # NFPA/IFSTA: add appliance loss above 350 GPM
const HYDRANT_GATE_APPLIANCE_LOSS_PSI: float = 10.0       # Rear 3" hydrant gate valve loss > 350 GPM
const MASTER_STREAM_APPLIANCE_LOSS_PSI: float = 25.0      # Deck gun / portable monitor appliance loss
const FOG_STANDARD_NOZZLE_PSI: float = 100.0
const FOG_LOW_PRESSURE_NOZZLE_PSI: float = 75.0
const SMOOTH_BORE_HANDLINE_PSI: float = 50.0
const SMOOTH_BORE_MASTER_STREAM_PSI: float = 80.0
const TWO_FF_BRACE_REACTION_LBF: float = 95.0             # >95 lbf (2.5" heavy attack ~110-145 lbf) requires 2-FF brace
const SUPPLY_3IN_SINGLE_C: float = 0.8                    # Single 3" hydrant supply (IFSTA)
const SUPPLY_3IN_SIAMESED_C: float = 0.2                  # Dual siamesed 3" supply: C / 2^2 = 0.8 / 4 = 0.2
const KINK_ANGLE_THRESHOLD_DEG: float = 115.0             # Sharp >115 deg bend pinches jacket & restricts flow
const WATER_HAMMER_MIN_PSI: float = 35.0                  # Rapid high-GPM bail slam lower shockwave band
const WATER_HAMMER_MAX_PSI: float = 90.0                  # Clamped Joukowsky water-hammer surge ceiling
const WATER_HAMMER_GOVERNOR_ATTEN: float = 0.32           # Waterous FRC PumpBoss governor / relief valve softening
const WATER_HAMMER_DECAY_RATE: float = 3.8                # Exponential damping rate (1/s)
const WATER_HAMMER_FREQ_HZ: float = 6.5                   # Acoustic shockwave ringing frequency (Hz)
const ALERT_CAVITATION: String = "CAVITATION — OPEN HYDRANT SUPPLY / TANK-TO-PUMP!"

# ---------------------------------------------------------------------------
# Engine 9 (Unit A171) BHL PRESSURES FOG NOZZLE chart (1.75" C = 15.5)
# Printed directly on Engine 9's stainless driver-side pump panel!
# ---------------------------------------------------------------------------
const BHL_CHART_A171_FOG: Dictionary = {
	150: 110.0,
	200: 125.0,
	250: 140.0,
	300: 150.0,
	400: 160.0,
	500: 175.0,
}

# ---------------------------------------------------------------------------
# Authentic PF&R Engine 9 (A171) NFPA / IFSTA Hazen-Williams Line Specs:
#     FL = C · (Q / 100)^2 · (L / 100)
# Discharge IDs match PumpPanelController & ModularHoseSystem verbatim.
# ---------------------------------------------------------------------------
const LINE_SPECS: Dictionary = {
	"preconnect_1": {
		"c": 15.5, "diameter_in": 1.75, "nozzle_type": "fog",
		"nozzle_psi": 75.0, "low_pressure_psi": 75.0, "standard_fog_psi": 100.0, "tip_diameter_in": 0.9375,
		"rated_gpm": 150.0, "gpm_min": 150.0, "gpm_max": 185.0,
		"default_length_ft": 200.0, "appliance_loss_psi": 0.0,
		"label": "1.75\" Driver Preconnect #1 (Teal/Green)",
	},
	"preconnect_2": {
		"c": 15.5, "diameter_in": 1.75, "nozzle_type": "fog",
		"nozzle_psi": 75.0, "low_pressure_psi": 75.0, "standard_fog_psi": 100.0, "tip_diameter_in": 0.9375,
		"rated_gpm": 165.0, "gpm_min": 150.0, "gpm_max": 185.0,
		"default_length_ft": 200.0, "appliance_loss_psi": 0.0,
		"label": "1.75\" Officer Preconnect #2 (Yellow)",
	},
	"preconnect_3": {
		"c": 15.5, "diameter_in": 1.75, "nozzle_type": "smooth",
		"nozzle_psi": 50.0, "low_pressure_psi": 50.0, "standard_fog_psi": 75.0, "tip_diameter_in": 0.9375,
		"rated_gpm": 185.0, "gpm_min": 150.0, "gpm_max": 185.0,
		"default_length_ft": 200.0, "appliance_loss_psi": 0.0,
		"label": "1.75\" Officer Preconnect #3 (Red/Pink 15/16\" SB)",
	},
	"booster_reel": {
		"c": 150.0, "diameter_in": 1.0, "nozzle_type": "fog",
		"nozzle_psi": 100.0, "low_pressure_psi": 75.0, "standard_fog_psi": 100.0, "tip_diameter_in": 0.0,
		"rated_gpm": 35.0, "gpm_min": 25.0, "gpm_max": 40.0,
		"default_length_ft": 150.0, "appliance_loss_psi": 0.0,
		"label": "1.0\" Officer Red Rubber Booster Reel",
	},
	"discharge_3": {
		"c": 2.0, "diameter_in": 2.5, "nozzle_type": "smooth",
		"nozzle_psi": 50.0, "low_pressure_psi": 50.0, "standard_fog_psi": 50.0, "tip_diameter_in": 1.25,
		"rated_gpm": 325.0, "gpm_min": 250.0, "gpm_max": 325.0,
		"default_length_ft": 200.0, "appliance_loss_psi": 0.0,
		"label": "2.5\" Heavy Attack / Blitz #3 (1-1/4\" SB)",
	},
	"discharge_4": {
		"c": 2.0, "diameter_in": 2.5, "nozzle_type": "smooth",
		"nozzle_psi": 50.0, "low_pressure_psi": 50.0, "standard_fog_psi": 50.0, "tip_diameter_in": 1.25,
		"rated_gpm": 325.0, "gpm_min": 250.0, "gpm_max": 325.0,
		"default_length_ft": 200.0, "appliance_loss_psi": 0.0,
		"label": "2.5\" Heavy Attack / Blitz #4 (1-1/4\" SB)",
	},
	"rear_attack_175": {
		"c": 15.5, "diameter_in": 1.75, "nozzle_type": "fog",
		"nozzle_psi": 75.0, "low_pressure_psi": 75.0, "standard_fog_psi": 100.0, "tip_diameter_in": 0.9375,
		"rated_gpm": 165.0, "gpm_min": 150.0, "gpm_max": 185.0,
		"default_length_ft": 600.0, "appliance_loss_psi": 0.0,
		"label": "1.75\" Rear Attack Bed #1 (600 ft)",
	},
	"rear_attack_250": {
		"c": 2.0, "diameter_in": 2.5, "nozzle_type": "smooth",
		"nozzle_psi": 50.0, "low_pressure_psi": 50.0, "standard_fog_psi": 50.0, "tip_diameter_in": 1.25,
		"rated_gpm": 325.0, "gpm_min": 250.0, "gpm_max": 325.0,
		"default_length_ft": 600.0, "appliance_loss_psi": 0.0,
		"label": "2.5\" Rear Heavy Attack Bed #2 (600 ft 1-1/4\" SB)",
	},
	"supply_3in": {
		"c": 0.8, "diameter_in": 3.0, "nozzle_type": "none",
		"nozzle_psi": 0.0, "low_pressure_psi": 0.0, "tip_diameter_in": 0.0,
		"rated_gpm": 600.0, "gpm_min": 300.0, "gpm_max": 900.0,
		"default_length_ft": 600.0, "appliance_loss_psi": HYDRANT_GATE_APPLIANCE_LOSS_PSI,
		"label": "3.0\" Hydrant Supply (w/ Hydrant Gate)",
	},
	"supply_3in_dual": {
		"c": 0.2, "diameter_in": 3.0, "nozzle_type": "none",
		"nozzle_psi": 0.0, "low_pressure_psi": 0.0, "tip_diameter_in": 0.0,
		"rated_gpm": 1200.0, "gpm_min": 600.0, "gpm_max": 1500.0,
		"default_length_ft": 600.0, "appliance_loss_psi": HYDRANT_GATE_APPLIANCE_LOSS_PSI,
		"label": "Dual Siamesed 3.0\" Hydrant Supply (C = 0.2)",
	},
	"rear_supply_3in_1": {
		"c": 0.8, "diameter_in": 3.0, "nozzle_type": "none",
		"nozzle_psi": 0.0, "low_pressure_psi": 0.0, "tip_diameter_in": 0.0,
		"rated_gpm": 600.0, "gpm_min": 300.0, "gpm_max": 900.0,
		"default_length_ft": 600.0, "appliance_loss_psi": HYDRANT_GATE_APPLIANCE_LOSS_PSI,
		"label": "3.0\" Rear Supply Bed #3 (Hydrant Gate #1)",
	},
	"rear_supply_3in_2": {
		"c": 0.8, "diameter_in": 3.0, "nozzle_type": "none",
		"nozzle_psi": 0.0, "low_pressure_psi": 0.0, "tip_diameter_in": 0.0,
		"rated_gpm": 600.0, "gpm_min": 300.0, "gpm_max": 900.0,
		"default_length_ft": 600.0, "appliance_loss_psi": HYDRANT_GATE_APPLIANCE_LOSS_PSI,
		"label": "3.0\" Rear Supply Bed #4 (Hydrant Gate #2)",
	},
	"master_stream": {
		"c": 0.8, "diameter_in": 3.0, "nozzle_type": "smooth",
		"nozzle_psi": 80.0, "low_pressure_psi": 80.0, "tip_diameter_in": 1.75,
		"rated_gpm": 800.0, "gpm_min": 500.0, "gpm_max": 1250.0,
		"default_length_ft": 100.0, "appliance_loss_psi": MASTER_STREAM_APPLIANCE_LOSS_PSI,
		"label": "Master Stream / Deck Gun (80 PSI Smooth-Bore)",
	},
	"supply_5in": {
		"c": 0.08, "diameter_in": 5.0, "nozzle_type": "none",
		"nozzle_psi": 0.0, "low_pressure_psi": 0.0, "tip_diameter_in": 0.0,
		"rated_gpm": 1000.0, "gpm_min": 500.0, "gpm_max": 1250.0,
		"default_length_ft": 600.0, "appliance_loss_psi": HYDRANT_GATE_APPLIANCE_LOSS_PSI,
		"label": "5.0\" LDH Hydrant Supply",
	},
}

# ---------------------------------------------------------------------------
# Class-A Silv-Ex Compressed Air Foam System (Engine 9 A171 — 0.3% default)
# ---------------------------------------------------------------------------
const FOAM_TANK_CAPACITY_GAL: float = 30.0                # Pierce Enforcer 30-gal Class-A foam cell
const FOAM_DEFAULT_PRESET_PCT: float = 0.003              # 0.3% — exact LED setting on real Engine 9 A171!
const FOAM_VALID_PCTS: Array[float] = [0.0, 0.003, 0.005, 0.01]  # 0.0 %, 0.3 %, 0.5 %, 1.0 %
const FOAM_ACTIVE_RATIOS: Array[float] = [0.003, 0.005, 0.01]
const FOAM_KNOCKDOWN_MULT: float = 1.35                   # 1.35x knockdown efficiency on Class A fires
const FOAM_BLANKET_POOL: int = 96                         # Batched MultiMeshInstance3D pool
const FOAM_BLANKET_FADE_S: float = 90.0                   # Patch fade duration
const FOAM_PATCH_MIN_R: float = 0.35
const FOAM_PATCH_MAX_R: float = 1.10
const FOAM_VAPOR_SUPPRESSION_RATIO: float = 2.2           # 2.2x faster vapor knockdown
const FOAM_DEPOSIT_COOLDOWN_S: float = 0.15               # Max ~6.7 patches / sec per nozzle
const FOAM_DRAW_RANGE_M: float = 140.0


# ---------------------------------------------------------------------------
# State
# ---------------------------------------------------------------------------
var world_data: WorldData = null
var pump_ref: Node = null
var hose_ref: Node = null

var fog_low_pressure: bool = true                         # true = PF&R 75 PSI LP fog, false = 100 PSI standard fog
var booster_tank_capacity_gal: float = BOOSTER_TANK_CAPACITY_GAL
var booster_tank_gal: float = BOOSTER_TANK_CAPACITY_GAL
var pressure_governor_enabled: bool = true                # Waterous FRC PumpBoss electronic pressure governor / relief
var water_hammer_peak_psi: float = 0.0
var water_hammer_psi: float = 0.0
var _water_hammer_t: float = -1.0
var foam_enabled: bool = false
var foam_ratio_preset: float = FOAM_DEFAULT_PRESET_PCT    # 0.3% pre-dialed on Engine 9 A171
var foam_pct: float = 0.0                                 # Live injected percentage (0.0 when disabled)
var foam_tank_gal: float = FOAM_TANK_CAPACITY_GAL

var cavitating: bool = false
var intake_vacuum_inhg: float = 0.0                       # 0.0 normally; -15 to -30" Hg under cavitation
var cavitation_flow_mult: float = 1.0                     # Drops nozzle delivery when pump cavitates
var cavitation_alert: String = ""
var hydrant_residual_psi: float = 0.0
var total_discharge_gpm: float = 0.0

var last_pdp_by_line: Dictionary = {}
var last_fl_by_line: Dictionary = {}
var last_ep_by_line: Dictionary = {}
var last_ap_by_line: Dictionary = {}
var last_nr_by_line: Dictionary = {}
var last_gpm_by_line: Dictionary = {}
var last_nozzle_psi_by_line: Dictionary = {}

var _foam_mm: MultiMeshInstance3D = null
var _foam_mat: StandardMaterial3D = null
var _foam_patches: Array = []                             # [{xform, age, max_age, radius}, ...]
var _foam_deposit_accum: Dictionary = {}                  # key -> seconds until next patch
var _rng: RandomNumberGenerator = null


# ===========================================================================
# LIFECYCLE
# ===========================================================================

func _ready() -> void:
	name = "HydraulicsAndFoamEngine"
	_rng = RandomNumberGenerator.new()
	_rng.randomize()
	_build_foam_multimesh()
	set_process(false)


func setup(wd: WorldData, pump_panel_ref: Node = null, hose_system_ref: Node = null) -> void:
	world_data = wd
	pump_ref = pump_panel_ref
	hose_ref = hose_system_ref
	if pump_ref != null and pump_ref.has_method("set_hydraulics_engine"):
		pump_ref.call("set_hydraulics_engine", self)
	reset_all()


func reset_all() -> void:
	## Clean Waterous pump, full 500-gal booster tank & full 30-gal Class-A foam cell (0.3% A171 preset ready).
	fog_low_pressure = true
	booster_tank_gal = booster_tank_capacity_gal
	pressure_governor_enabled = true
	water_hammer_peak_psi = 0.0
	water_hammer_psi = 0.0
	_water_hammer_t = -1.0
	foam_enabled = false
	foam_ratio_preset = FOAM_DEFAULT_PRESET_PCT
	foam_pct = 0.0
	foam_tank_gal = FOAM_TANK_CAPACITY_GAL
	cavitating = false
	intake_vacuum_inhg = 0.0
	cavitation_flow_mult = 1.0
	cavitation_alert = ""
	hydrant_residual_psi = 0.0
	total_discharge_gpm = 0.0
	last_pdp_by_line.clear()
	last_fl_by_line.clear()
	last_ep_by_line.clear()
	last_ap_by_line.clear()
	last_nr_by_line.clear()
	last_gpm_by_line.clear()
	last_nozzle_psi_by_line.clear()
	_foam_patches.clear()
	_foam_deposit_accum.clear()
	if _foam_mm != null and _foam_mm.multimesh != null:
		_foam_mm.multimesh.instance_count = 0
	set_process(false)


# ===========================================================================
# 500-GALLON BOOSTER TANK GETTERS (FOR ENGINE 9 SUSPENSION & SLOSH DYNAMICS)
# ===========================================================================

func get_tank_water_gallons() -> float:
	## Returns live PF&R Engine 9 (A171) onboard booster tank water in gallons (default 500.0 gal).
	if is_instance_valid(pump_ref):
		if pump_ref.has_method("get_tank_water_gallons"):
			booster_tank_gal = float(pump_ref.call("get_tank_water_gallons"))
			return booster_tank_gal
		if "tank_gal" in pump_ref:
			booster_tank_gal = clampf(float(pump_ref.get("tank_gal")), 0.0, maxf(booster_tank_capacity_gal, 1.0))
			return booster_tank_gal
	return clampf(booster_tank_gal, 0.0, maxf(booster_tank_capacity_gal, 1.0))


func get_tank_fill_fraction() -> float:
	## Returns normalized booster tank fill fraction 0.0..1.0 for 19.5-ton chassis slosh dynamics.
	if is_instance_valid(pump_ref) and pump_ref.has_method("get_tank_fill_fraction"):
		return clampf(float(pump_ref.call("get_tank_fill_fraction")), 0.0, 1.0)
	var cap: float = maxf(booster_tank_capacity_gal, 1.0)
	if is_instance_valid(pump_ref) and "tank_capacity_gal" in pump_ref:
		cap = maxf(float(pump_ref.get("tank_capacity_gal")), 1.0)
	return clampf(get_tank_water_gallons() / cap, 0.0, 1.0)


func get_tank_water_kg() -> float:
	return get_tank_water_gallons() * WATER_KG_PER_GAL


func set_tank_water_gallons(gal: float) -> void:
	booster_tank_gal = clampf(gal, 0.0, maxf(booster_tank_capacity_gal, 1.0))


func is_tank_low() -> bool:
	return get_tank_fill_fraction() <= LOW_TANK_WARNING_FRAC


func consume_tank_water(flow_gpm: float, dt: float) -> float:
	## Standalone booster tank drawdown: 500 gal at 150 GPM = 200.0 s (3 min 20 s).
	if flow_gpm <= 0.0 or dt <= 0.0 or booster_tank_gal <= 0.0:
		return 0.0
	var used: float = minf(booster_tank_gal, (flow_gpm / 60.0) * dt)
	booster_tank_gal = maxf(0.0, booster_tank_gal - used)
	return used


static func calc_tank_drawdown_seconds(tank_gal_avail: float, flow_gpm: float) -> float:
	if tank_gal_avail <= 0.0 or flow_gpm <= 0.0:
		return 0.0
	return (tank_gal_avail / flow_gpm) * 60.0


# ===========================================================================
# EXACT NFPA / HAZEN-WILLIAMS HYDRAULIC FORMULAS
# ===========================================================================

static func calc_friction_loss_psi(c_coeff: float, flow_gpm: float, length_ft: float) -> float:
	## Exact Hazen-Williams NFPA formula: FL = C · (Q / 100)^2 · (L / 100)
	var q_h: float = maxf(0.0, flow_gpm) / 100.0
	var l_h: float = maxf(0.0, length_ft) / 100.0
	return maxf(0.0, c_coeff) * q_h * q_h * l_h


static func calc_siamesed_c_coeff(single_c: float, line_count: int) -> float:
	## IFSTA parallel/siamesed supply hose rule: C_eff = C_single / N^2 (dual 3" => 0.8 / 4 = 0.2).
	var n: int = maxi(1, line_count)
	return maxf(0.0, single_c) / float(n * n)


static func calc_water_hammer_surge_psi(flow_drop_gpm: float, close_time_s: float,
		governor_engaged: bool = true, line_length_ft: float = 200.0) -> float:
	## Damped Joukowsky water-hammer surge (+35 to +90 PSI when a high-GPM nozzle bail is slammed
	## shut rapidly; softened automatically when Waterous FRC PumpBoss pressure governor/relief is on).
	var dq: float = maxf(0.0, flow_drop_gpm)
	if dq < 35.0:
		return 0.0
	var slam: float = clampf(1.0 - (maxf(0.0, close_time_s) - 0.05) / 0.55, 0.0, 1.0)
	if slam <= 0.01:
		return 0.0
	var q_norm: float = clampf((dq - 35.0) / 265.0, 0.0, 1.0)
	var len_scale: float = clampf(0.85 + 0.15 * (maxf(50.0, line_length_ft) / 200.0), 0.85, 1.15)
	var raw_psi: float = clampf(
		lerpf(WATER_HAMMER_MIN_PSI, WATER_HAMMER_MAX_PSI, clampf(q_norm * len_scale, 0.0, 1.0)) * slam,
		0.0, WATER_HAMMER_MAX_PSI
	)
	if governor_engaged:
		return clampf(raw_psi * WATER_HAMMER_GOVERNOR_ATTEN, 0.0, WATER_HAMMER_MAX_PSI)
	return raw_psi


static func calc_kink_flow_multiplier(max_bend_deg: float, kink_count: int = 1) -> Dictionary:
	## Sharp hose-kink resistance (> 115 deg bend around a doorframe or corner) dynamically cuts
	## flow & adds pinch backpressure until straightened.
	if max_bend_deg <= KINK_ANGLE_THRESHOLD_DEG or kink_count <= 0:
		return {"kinked": false, "severity": 0.0, "flow_mult": 1.0, "extra_fl_psi": 0.0}
	var base_sev: float = clampf((max_bend_deg - KINK_ANGLE_THRESHOLD_DEG) / 60.0, 0.0, 1.0)
	var sev: float = clampf(base_sev + 0.15 * float(maxi(0, kink_count - 1)), 0.0, 1.0)
	return {
		"kinked": true,
		"severity": sev,
		"flow_mult": lerpf(0.82, 0.18, sev),
		"extra_fl_psi": lerpf(12.0, 75.0, sev),
	}


func trigger_water_hammer(flow_drop_gpm: float, close_time_s: float = 0.08,
		governor_engaged: bool = true, line_length_ft: float = 200.0) -> float:
	var surge: float = calc_water_hammer_surge_psi(flow_drop_gpm, close_time_s, governor_engaged, line_length_ft)
	if surge <= 0.5:
		return 0.0
	water_hammer_peak_psi = clampf(maxf(water_hammer_peak_psi * 0.4, surge), 0.0, WATER_HAMMER_MAX_PSI)
	water_hammer_psi = water_hammer_peak_psi
	_water_hammer_t = 0.0
	set_process(true)
	return water_hammer_peak_psi


func step_water_hammer(dt: float) -> float:
	if _water_hammer_t < 0.0 or dt <= 0.0:
		return water_hammer_psi
	_water_hammer_t += dt
	var env: float = water_hammer_peak_psi * exp(-WATER_HAMMER_DECAY_RATE * _water_hammer_t)
	if env < 0.25:
		water_hammer_peak_psi = 0.0
		water_hammer_psi = 0.0
		_water_hammer_t = -1.0
		return 0.0
	var wave: float = 0.65 + 0.35 * cos(TAU * WATER_HAMMER_FREQ_HZ * _water_hammer_t)
	water_hammer_psi = clampf(env * wave, 0.0, WATER_HAMMER_MAX_PSI)
	return water_hammer_psi


static func calc_elevation_pressure_psi(elev_delta_m: float) -> float:
	## Exact Elevation Pressure: EP = 0.434 · Δh_ft (~5 PSI per story / 1.42388 PSI/m).
	## Positive when nozzle is above Engine 9, negative when below (head gain).
	return PSI_PER_FT_ELEV * (elev_delta_m * FT_PER_M)


static func calc_elevation_pressure_from_positions(nozzle_world_pos: Vector3, engine_world_pos: Vector3) -> float:
	## Computes exact EP directly from live nozzle vs Engine 9 world elevation.
	return calc_elevation_pressure_psi(nozzle_world_pos.y - engine_world_pos.y)


static func calc_appliance_loss_psi(spec_appliance_psi: float, flow_gpm: float) -> float:
	## Per NFPA 1002 / IFSTA: hydrant gate & wye appliance loss applies above 350 GPM.
	if spec_appliance_psi <= 0.0:
		return 0.0
	return spec_appliance_psi if flow_gpm > APPLIANCE_FLOW_THRESHOLD_GPM else 0.0


static func calc_nozzle_reaction_lbf(nozzle_type: String, nozzle_psi: float,
		flow_gpm: float, tip_diameter_in: float = 0.0) -> float:
	## Exact NFPA Nozzle Reaction Force (lbf):
	##   - Fog nozzle:   NR = 0.0505 · Q_gpm · sqrt(NP_psi)
	##   - Smooth-bore:  NR = 1.57 · d_in^2 · NP_psi
	if nozzle_psi <= 0.5:
		return 0.0
	if nozzle_type == "smooth":
		return 1.57 * tip_diameter_in * tip_diameter_in * nozzle_psi
	if nozzle_type == "fog":
		return 0.0505 * maxf(0.0, flow_gpm) * sqrt(nozzle_psi)
	return 0.0


static func compute_pdp_exact(nozzle_psi: float, c_coeff: float, flow_gpm: float,
		length_ft: float, elev_delta_ft: float = 0.0, appliance_loss_psi: float = 0.0) -> Dictionary:
	## Exact textbook Pump Discharge Pressure: PDP = NP + FL + EP + AP.
	var np: float = maxf(0.0, nozzle_psi)
	var fl: float = calc_friction_loss_psi(c_coeff, flow_gpm, length_ft)
	var ep: float = PSI_PER_FT_ELEV * elev_delta_ft
	var ap: float = calc_appliance_loss_psi(appliance_loss_psi, flow_gpm)
	var pdp: float = clampf(np + fl + ep + ap, 0.0, MAX_PDP_PSI)
	return {
		"pdp_psi": pdp,
		"np_psi": np,
		"fl_psi": fl,
		"ep_psi": ep,
		"ap_psi": ap,
	}


func set_fog_low_pressure(enabled: bool) -> void:
	## Toggle between standard 100 PSI fog nozzle and 75 PSI low-pressure fog nozzle.
	fog_low_pressure = enabled


func get_bhl_chart_pdp(line_id: String, length_ft: float, flow_gpm: float = -1.0,
		elev_delta_ft: float = 0.0, low_pressure_fog: bool = false) -> Dictionary:
	## Computes the Pump Operator recommended PDP for `line_id` at `length_ft` (matching
	## Engine 9 A171's BHL PRESSURES FOG NOZZLE chart on 1.75" hose!).
	var spec_v: Variant = LINE_SPECS.get(line_id, null)
	if spec_v == null:
		return {"ok": false, "pdp_psi": 0.0, "np_psi": 0.0, "fl_psi": 0.0, "ep_psi": 0.0, "ap_psi": 0.0}
	var spec: Dictionary = spec_v
	var q: float = flow_gpm if flow_gpm > 0.0 else float(spec["rated_gpm"])
	var ntype: String = String(spec["nozzle_type"])
	var np: float = float(spec.get("low_pressure_psi", FOG_LOW_PRESSURE_NOZZLE_PSI)) if (low_pressure_fog and ntype == "fog") else float(spec.get("standard_fog_psi", spec["nozzle_psi"]) if (not low_pressure_fog and ntype == "fog") else spec["nozzle_psi"])
	var out: Dictionary = compute_pdp_exact(np, float(spec["c"]), q, length_ft, elev_delta_ft, float(spec["appliance_loss_psi"]))
	out["ok"] = true
	out["line_id"] = line_id
	out["flow_gpm"] = q
	out["length_ft"] = length_ft
	out["nozzle_reaction_lbf"] = calc_nozzle_reaction_lbf(ntype, np, q, float(spec["tip_diameter_in"]))
	out["two_ff_brace_required"] = float(out["nozzle_reaction_lbf"]) >= TWO_FF_BRACE_REACTION_LBF
	return out


func compute_line_hydraulics(line_id: String, pump_psi: float, length_m: float,
		elev_delta_m: float = 0.0, hydrant_psi: float = 0.0,
		nozzle_psi_override: float = -1.0, kink_severity: float = 0.0,
		supply_line_count: int = 1) -> Dictionary:
	## Exact closed-form NFPA hydraulic solution for `line_id` at `pump_psi` PSI through
	## `length_m` metres of hose with `elev_delta_m` metres of rise (positive = uphill / upper floors).
	## Solves PDP = NP + FL + EP + AP analytically to machine precision (zero fixed-point drift,
	## even on high-C 1" booster lines and 600 ft 1.75" rear beds!). Supports live hose-kink
	## restriction (`kink_severity` 0..1) and siamesed dual 3" supply (`supply_line_count >= 2`).
	var spec_v: Variant = LINE_SPECS.get(line_id, null)
	if spec_v == null:
		push_warning("HydraulicsAndFoamEngine: unknown line_id '%s'" % line_id)
		return _empty_result(line_id)
	var spec: Dictionary = spec_v

	var length_ft: float = maxf(0.0, length_m * FT_PER_M)
	var elev_delta_ft: float = elev_delta_m * FT_PER_M
	var pump_psi_c: float = maxf(0.0, pump_psi)
	var kink_sev: float = clampf(kink_severity, 0.0, 1.0)
	var kink_flow_mult: float = lerpf(0.82, 0.18, kink_sev) if kink_sev > 0.001 else 1.0
	var kink_extra_fl: float = lerpf(12.0, 75.0, kink_sev) if kink_sev > 0.001 else 0.0

	var c_coeff: float = float(spec["c"])
	if String(spec["nozzle_type"]) == "none" and absf(float(spec["diameter_in"]) - 3.0) < 0.1 and line_id != "supply_3in_dual" and supply_line_count > 1:
		c_coeff = calc_siamesed_c_coeff(c_coeff, supply_line_count)
	var rated_gpm: float = float(spec["rated_gpm"])
	var gpm_max: float = float(spec["gpm_max"])
	var ntype: String = String(spec["nozzle_type"])
	var nozzle_psi_target: float = float(spec["nozzle_psi"])
	if nozzle_psi_override > 0.0:
		nozzle_psi_target = nozzle_psi_override
	elif ntype == "fog":
		nozzle_psi_target = float(spec.get("low_pressure_psi", FOG_LOW_PRESSURE_NOZZLE_PSI)) if fog_low_pressure else float(spec.get("standard_fog_psi", FOG_STANDARD_NOZZLE_PSI))
	var spec_appliance: float = float(spec["appliance_loss_psi"])

	# Elevation Pressure: EP = 0.434 · Δh_ft (~5 PSI per story)
	var elevation_psi: float = PSI_PER_FT_ELEV * elev_delta_ft

	# Exact rated-flow PDP = NP + FL(Q_rated) + EP + AP(Q_rated)
	var rated_fl: float = calc_friction_loss_psi(c_coeff, rated_gpm, length_ft)
	var rated_ap: float = calc_appliance_loss_psi(spec_appliance, rated_gpm)
	var recommended_pdp: float = clampf(
		nozzle_psi_target + rated_fl + elevation_psi + rated_ap,
		0.0, MAX_PDP_PSI
	)

	# Exact closed-form live delivery at `pump_psi_c`:
	# Since Q = Q_rated * sqrt(NP / NP_target) and FL = rated_fl * (Q / Q_rated)^2 = rated_fl * (NP / NP_target),
	# we have: NP + FL = NP * (1 + rated_fl / NP_target) = max(0, P_pump - EP - AP)
	var gpm_est: float = 0.0
	var nozzle_psi_delivered: float = 0.0
	var friction_loss_psi: float = 0.0
	var appliance_loss_used: float = 0.0

	if nozzle_psi_target > 0.5 and pump_psi_c > 0.5:
		var kink_imp_scale: float = 1.0 / maxf(kink_flow_mult * kink_flow_mult, 0.032) if kink_sev > 0.001 else 1.0
		var impedance: float = 1.0 + ((rated_fl * kink_imp_scale + kink_extra_fl) / nozzle_psi_target)
		var net0: float = maxf(0.0, pump_psi_c - elevation_psi)
		var np0: float = net0 / impedance
		var q0: float = rated_gpm * sqrt(np0 / nozzle_psi_target)
		if spec_appliance > 0.0 and q0 > APPLIANCE_FLOW_THRESHOLD_GPM:
			var net1: float = maxf(0.0, pump_psi_c - elevation_psi - spec_appliance)
			var np1: float = net1 / impedance
			var q1: float = rated_gpm * sqrt(np1 / nozzle_psi_target)
			if q1 > APPLIANCE_FLOW_THRESHOLD_GPM:
				gpm_est = q1
				nozzle_psi_delivered = np1
				appliance_loss_used = spec_appliance
			else:
				gpm_est = APPLIANCE_FLOW_THRESHOLD_GPM
				nozzle_psi_delivered = nozzle_psi_target * pow(gpm_est / maxf(rated_gpm, 0.1), 2.0)
				appliance_loss_used = maxf(0.0, pump_psi_c - elevation_psi - nozzle_psi_delivered - calc_friction_loss_psi(c_coeff, gpm_est, length_ft))
		else:
			gpm_est = q0
			nozzle_psi_delivered = np0
			appliance_loss_used = 0.0

		var q_cap: float = gpm_max * 1.25
		if gpm_est > q_cap:
			gpm_est = q_cap
			appliance_loss_used = calc_appliance_loss_psi(spec_appliance, gpm_est)
			friction_loss_psi = calc_friction_loss_psi(c_coeff, gpm_est, length_ft) + (kink_extra_fl if kink_sev > 0.001 else 0.0)
			nozzle_psi_delivered = maxf(0.0, pump_psi_c - friction_loss_psi - elevation_psi - appliance_loss_used)
		else:
			friction_loss_psi = calc_friction_loss_psi(c_coeff, gpm_est, length_ft) + (maxf(0.0, net0 - nozzle_psi_delivered - calc_friction_loss_psi(c_coeff, gpm_est, length_ft) - appliance_loss_used) if kink_sev > 0.001 else 0.0)
	elif ntype == "none" and pump_psi_c > 0.5:
		# Supply hose (3" single C = 0.8 / dual siamesed C = 0.2 w/ Hydrant Gate, or 5" LDH C = 0.08): solve Q from pressure drop
		var k_fl: float = c_coeff * (length_ft / 100.0) / 10000.0
		if k_fl > 1e-8:
			var net_s0: float = maxf(0.0, pump_psi_c - elevation_psi)
			var qs0: float = sqrt(net_s0 / k_fl) * kink_flow_mult
			if spec_appliance > 0.0 and qs0 > APPLIANCE_FLOW_THRESHOLD_GPM:
				var net_s1: float = maxf(0.0, pump_psi_c - elevation_psi - spec_appliance)
				var qs1: float = sqrt(net_s1 / k_fl) * kink_flow_mult
				if qs1 > APPLIANCE_FLOW_THRESHOLD_GPM:
					gpm_est = minf(qs1, gpm_max)
					appliance_loss_used = spec_appliance
				else:
					gpm_est = APPLIANCE_FLOW_THRESHOLD_GPM
					appliance_loss_used = maxf(0.0, net_s0 - calc_friction_loss_psi(c_coeff, gpm_est, length_ft))
			else:
				gpm_est = minf(qs0, gpm_max)
				appliance_loss_used = 0.0
			friction_loss_psi = calc_friction_loss_psi(c_coeff, gpm_est, length_ft)
		else:
			gpm_est = rated_gpm * kink_flow_mult
			appliance_loss_used = calc_appliance_loss_psi(spec_appliance, gpm_est)

	# Nozzle Reaction Force (lbf)
	var nr_lbf: float = calc_nozzle_reaction_lbf(
		ntype, nozzle_psi_delivered, gpm_est, float(spec["tip_diameter_in"])
	)

	# Waterous pump cavitation & compound vacuum check
	var cav_info: Dictionary = evaluate_pump_cavitation(
		gpm_est, hydrant_psi, hydrant_psi > 0.5, hydrant_psi <= 0.5, get_tank_water_gallons(),
		kink_sev > 0.25 and ntype == "none", 0.0, supply_line_count
	)
	var cav: bool = bool(cav_info["cavitating"])

	var result: Dictionary = {
		"line_id": line_id,
		"label": spec["label"],
		"pump_psi": pump_psi_c,
		"length_m": length_m,
		"length_ft": length_ft,
		"elev_delta_m": elev_delta_m,
		"elev_delta_ft": elev_delta_ft,
		"hydrant_psi": hydrant_psi,
		"coefficient_c": c_coeff,
		"diameter_in": float(spec["diameter_in"]),
		"tip_diameter_in": float(spec["tip_diameter_in"]),
		"nozzle_type": ntype,
		"nozzle_mode": "fog_lp75" if (ntype == "fog" and absf(nozzle_psi_target - FOG_LOW_PRESSURE_NOZZLE_PSI) < 1.0) else ntype,
		"nozzle_psi_target": nozzle_psi_target,
		"nozzle_psi_delivered": nozzle_psi_delivered,
		"flow_gpm": gpm_est,
		"friction_loss_psi": friction_loss_psi,
		"rated_friction_loss_psi": rated_fl,
		"elevation_psi": elevation_psi,
		"appliance_loss_psi": appliance_loss_used,
		"rated_appliance_loss_psi": rated_ap,
		"recommended_pdp_psi": recommended_pdp,
		"nozzle_reaction_lbf": nr_lbf,
		"two_ff_brace_required": nr_lbf >= TWO_FF_BRACE_REACTION_LBF,
		"kink_severity": kink_sev,
		"kink_flow_mult": kink_flow_mult,
		"supply_line_count": maxi(1, supply_line_count),
		"siamesed_dual": supply_line_count >= 2 or line_id == "supply_3in_dual",
		"cavitating": cav,
		"intake_vacuum_inhg": float(cav_info["intake_vacuum_inhg"]),
		"cavitation_alert": String(cav_info["alert"]),
		"foam_pct": foam_pct,
		"foam_effectiveness_mult": get_foam_effectiveness_mult(),
	}
	last_pdp_by_line[line_id] = recommended_pdp
	last_fl_by_line[line_id] = friction_loss_psi
	last_ep_by_line[line_id] = elevation_psi
	last_ap_by_line[line_id] = appliance_loss_used
	last_nr_by_line[line_id] = nr_lbf
	last_gpm_by_line[line_id] = gpm_est
	last_nozzle_psi_by_line[line_id] = nozzle_psi_delivered
	hydrant_residual_psi = float(cav_info["residual_psi"])
	cavitating = cav
	intake_vacuum_inhg = float(cav_info["intake_vacuum_inhg"])
	cavitation_flow_mult = float(cav_info["flow_multiplier"])
	cavitation_alert = String(cav_info["alert"])
	total_discharge_gpm = _sum_last_gpm()
	return result


func evaluate_pump_cavitation(demand_gpm: float, hydrant_psi: float,
		hydrant_open: bool, tank_open: bool, tank_gal: float,
		supply_kinked: bool = false, time_s: float = 0.0,
		supply_line_count: int = 1) -> Dictionary:
	## Authentic Waterous 1,500 GPM centrifugal pump intake & cavitation physics:
	##   - Tank-to-pump only: safe up to 500 GPM; above 500 GPM intake drops into -15 to -30" Hg vacuum
	##   - Hydrant closed / tank empty / supply kinked while discharging: deep vacuum (-20 to -30" Hg),
	##     erratic cavitation pulses, nozzle flow collapse & tactical alert!
	##   - Hydrant open & flowing: single 3" supply (C = 0.8) vs siamesed dual 3" supply (C = 0.2)
	##     Hazen-Williams residual drawdown; < 20 PSI residual triggers cavitation & rumble.
	var q: float = maxf(0.0, demand_gpm)
	var hyd_active: bool = hydrant_open and hydrant_psi > 0.5
	var tank_active: bool = tank_open and tank_gal > 0.1
	var n_sup: int = maxi(1, supply_line_count)
	var supply_c: float = calc_siamesed_c_coeff(SUPPLY_3IN_SINGLE_C, n_sup)

	var cav: bool = false
	var residual_psi: float = 0.0
	var vac_inhg: float = 0.0
	var severity: float = 0.0
	var flow_mult: float = 1.0
	var pulse_psi: float = 0.0

	if not hyd_active and not tank_active:
		# No open water source (tank dry or valves shut)
		residual_psi = 0.0
		if q > 1.0:
			cav = true
			severity = 1.0
			vac_inhg = lerpf(-22.0, MAX_VACUUM_INHG, clampf(q / 300.0, 0.0, 1.0))
			flow_mult = 0.0
	elif not hyd_active and tank_active:
		# Onboard 500-gal booster tank only (max ~500 GPM through tank-to-pump baffle)
		residual_psi = 0.0
		if q > TANK_ONLY_SAFE_GPM:
			cav = true
			severity = clampf((q - TANK_ONLY_SAFE_GPM) / 400.0, 0.15, 1.0)
			vac_inhg = lerpf(CAVITATION_VACUUM_START_INHG, MAX_VACUUM_INHG, severity)
			flow_mult = clampf(TANK_ONLY_SAFE_GPM / maxf(q, 1.0), 0.32, 0.92)
		elif tank_gal < 25.0 and q > 20.0:
			# Vortexing at bottom of nearly empty booster tank
			var low_t: float = clampf(1.0 - tank_gal / 25.0, 0.0, 1.0)
			cav = true
			severity = clampf(0.35 + 0.65 * low_t, 0.0, 1.0)
			vac_inhg = lerpf(-12.0, -26.0, low_t)
			flow_mult = lerpf(0.82, 0.25, low_t)
	else:
		# Portland Water Bureau hydrant connected & open (single 3" C=0.8 vs dual siamesed 3" C=0.2)
		var single_vs_dual_cap: float = MAX_PUMP_GPM if n_sup >= 2 else 1150.0
		var eff_cap_gpm: float = single_vs_dual_cap * (0.28 if supply_kinked else 1.0)
		var eff_static: float = hydrant_psi * (0.45 if supply_kinked else 1.0)
		var ratio: float = clampf(q / maxf(eff_cap_gpm, 1.0), 0.0, 1.6)
		# Hazen-Williams hydrant + supply line drawdown curve: ΔP ∝ Q^1.85 (4x lower hose FL when siamesed!)
		var line_drag_scale: float = 0.55 if n_sup >= 2 else 1.0
		var drawdown: float = pow(ratio, 1.85) * (eff_static - 6.0) * line_drag_scale
		residual_psi = eff_static - drawdown
		if supply_kinked and q > 150.0:
			cav = true
			severity = clampf((q - 150.0) / 350.0, 0.35, 1.0)
			vac_inhg = lerpf(CAVITATION_VACUUM_START_INHG, -28.0, severity)
			residual_psi = minf(residual_psi, 0.0)
			flow_mult = lerpf(0.65, 0.28, severity)
		elif residual_psi < MIN_INTAKE_PSI_CAVITATION:
			cav = true
			var deficit: float = clampf((MIN_INTAKE_PSI_CAVITATION - residual_psi) / MIN_INTAKE_PSI_CAVITATION, 0.0, 1.5)
			severity = clampf(deficit, 0.12, 1.0)
			vac_inhg = lerpf(CAVITATION_VACUUM_START_INHG, MAX_VACUUM_INHG, clampf(deficit - 0.15, 0.0, 1.0)) if residual_psi <= 2.0 else 0.0
			flow_mult = lerpf(0.88, 0.38, severity)

	if cav:
		# Erratic centrifugal impeller vapor-collapse pressure pulses (±10 to ±28 PSI shudder)
		var wave: float = 0.55 * sin(time_s * 23.0) + 0.30 * sin(time_s * 41.0) + 0.15 * cos(time_s * 67.0)
		pulse_psi = (wave * 24.0 - 12.0) * severity

	var gauge_reading: float = vac_inhg if vac_inhg < -0.1 else maxf(0.0, residual_psi)
	return {
		"cavitating": cav,
		"severity": severity,
		"residual_psi": residual_psi,
		"intake_vacuum_inhg": vac_inhg,
		"intake_gauge_reading": gauge_reading,
		"flow_multiplier": flow_mult,
		"pressure_pulse_psi": pulse_psi,
		"supply_c_coeff": supply_c,
		"supply_line_count": n_sup,
		"siamesed_dual": n_sup >= 2,
		"alert": ALERT_CAVITATION if cav else "",
	}


func get_nozzle_reaction_lbf(line_id: String = "") -> float:
	## Returns live NFPA nozzle reaction force (lbf) for `line_id`, or for the currently
	## active/held attack line when `line_id == ""`.
	var target_id: String = line_id
	if target_id == "" and hose_ref != null and is_instance_valid(hose_ref) and hose_ref.has_method("get_held_line_discharge_id"):
		target_id = String(hose_ref.call("get_held_line_discharge_id"))
	if target_id != "":
		if pump_ref != null and is_instance_valid(pump_ref) and pump_ref.has_method("get_nozzle_reaction_lbf"):
			var live_nr: float = float(pump_ref.call("get_nozzle_reaction_lbf", target_id))
			if live_nr > 0.0:
				return live_nr
		if last_nr_by_line.has(target_id):
			return float(last_nr_by_line[target_id])
		return 0.0
	var max_nr: float = 0.0
	for id: String in last_nr_by_line:
		max_nr = maxf(max_nr, float(last_nr_by_line[id]))
	return max_nr


func _nozzle_reaction(spec: Dictionary, nozzle_psi: float, gpm: float) -> float:
	return calc_nozzle_reaction_lbf(String(spec["nozzle_type"]), nozzle_psi, gpm, float(spec["tip_diameter_in"]))


func _detect_cavitation(demand_gpm: float, hydrant_psi: float) -> bool:
	var info: Dictionary = evaluate_pump_cavitation(
		demand_gpm, hydrant_psi, hydrant_psi > 0.5, hydrant_psi <= 0.5, BOOSTER_TANK_CAPACITY_GAL
	)
	return bool(info["cavitating"])


func _sum_last_gpm() -> float:
	var s: float = 0.0
	for id: String in last_gpm_by_line:
		s += float(last_gpm_by_line[id])
	return s


func _empty_result(line_id: String) -> Dictionary:
	return {
		"line_id": line_id, "label": "UNKNOWN",
		"pump_psi": 0.0, "length_m": 0.0, "length_ft": 0.0,
		"elev_delta_m": 0.0, "elev_delta_ft": 0.0, "hydrant_psi": 0.0,
		"coefficient_c": 0.0, "diameter_in": 0.0, "tip_diameter_in": 0.0,
		"nozzle_type": "none", "nozzle_mode": "none",
		"nozzle_psi_target": 0.0, "nozzle_psi_delivered": 0.0,
		"flow_gpm": 0.0, "friction_loss_psi": 0.0, "rated_friction_loss_psi": 0.0,
		"elevation_psi": 0.0, "appliance_loss_psi": 0.0, "rated_appliance_loss_psi": 0.0,
		"recommended_pdp_psi": 0.0, "nozzle_reaction_lbf": 0.0,
		"cavitating": false, "intake_vacuum_inhg": 0.0, "cavitation_alert": "",
		"foam_pct": foam_pct, "foam_effectiveness_mult": get_foam_effectiveness_mult(),
	}


# ===========================================================================
# CLASS-A SILV-EX FOAM PROPORTIONING (ENGINE 9 A171 — 0.3% / 0.5% / 1.0%)
# ===========================================================================

func set_foam_percentage(pct: float) -> void:
	## Snaps the Class-A proportioner to the nearest authentic A171 setting:
	## 0.0 % (off), 0.3 %, 0.5 %, 1.0 %.
	var clamped: float = clampf(pct, 0.0, 0.01)
	var best: float = 0.0
	var best_d: float = INF
	for v: float in FOAM_VALID_PCTS:
		var d: float = absf(clamped - v)
		if d < best_d:
			best_d = d
			best = v
	foam_pct = best
	foam_enabled = foam_pct > 0.0
	if foam_enabled:
		foam_ratio_preset = foam_pct


func toggle_foam(force_state: int = -1) -> bool:
	## Engages or disengages the Class-A foam proportioner at its dialed preset (0.3% default on A171).
	var next_on: bool = not foam_enabled
	if force_state == 0:
		next_on = false
	elif force_state == 1:
		next_on = true
	foam_enabled = next_on and foam_tank_gal > 0.001
	foam_pct = foam_ratio_preset if foam_enabled else 0.0
	return foam_enabled


func cycle_foam_ratio() -> float:
	## Cycles authentic Engine 9 Class-A foam settings: OFF -> 0.3% -> 0.5% -> 1.0% -> OFF.
	var idx: int = 0
	for i in range(FOAM_VALID_PCTS.size()):
		if absf(foam_pct - FOAM_VALID_PCTS[i]) < 0.0005:
			idx = i
			break
	var next_pct: float = FOAM_VALID_PCTS[(idx + 1) % FOAM_VALID_PCTS.size()]
	set_foam_percentage(next_pct)
	return foam_pct


func consume_foam_concentrate(water_gpm: float, dt: float) -> float:
	## Drains the 30-gal Class-A foam cell proportionally to live water flow (Q · pct).
	if not foam_enabled or foam_pct <= 0.0 or foam_tank_gal <= 0.0 or water_gpm <= 0.0 or dt <= 0.0:
		return 0.0
	var used_gal: float = (water_gpm * foam_pct / 60.0) * dt
	var actual: float = minf(foam_tank_gal, used_gal)
	foam_tank_gal = maxf(0.0, foam_tank_gal - actual)
	if foam_tank_gal <= 0.0001:
		foam_tank_gal = 0.0
		foam_enabled = false
		foam_pct = 0.0
	return actual


func get_foam_effectiveness_mult() -> float:
	## Returns 1.35x knockdown efficiency on Class A structural/car/brush fires when Class-A
	## foam proportioning (0.3% / 0.5% / 1.0%) is engaged and concentrate remains in the 30-gal tank.
	if foam_pct > 0.0 and foam_tank_gal > 0.001:
		return FOAM_KNOCKDOWN_MULT
	return 1.0


func deposit_foam_blanket(hit_pos: Vector3, hit_normal: Vector3, gpm: float, dt: float) -> bool:
	## Lays a glistening, frothy Class-A foam patch at the nozzle hit location. Patches
	## are batched in one `MultiMeshInstance3D` (1 draw call, shadows OFF) and fade over
	## 90 s. Returns true when a patch was placed this call.
	if foam_pct <= 0.0 or foam_tank_gal <= 0.0 or gpm <= 1.0 or dt <= 0.0:
		return false
	if _foam_mm == null:
		return false

	var cd_left: float = float(_foam_deposit_accum.get("main", 0.0)) - dt
	if cd_left > 0.0:
		_foam_deposit_accum["main"] = cd_left
		return false
	_foam_deposit_accum["main"] = FOAM_DEPOSIT_COOLDOWN_S

	var normal: Vector3 = hit_normal.normalized() if hit_normal.length_squared() > 0.0001 else Vector3.UP
	var radius: float = clampf(FOAM_PATCH_MIN_R + sqrt(maxf(gpm, 1.0)) * 0.035,
		FOAM_PATCH_MIN_R, FOAM_PATCH_MAX_R)

	# Drain the 30-gal foam cell: Class-A injection fraction of the water flow over one cooldown.
	consume_foam_concentrate(gpm, FOAM_DEPOSIT_COOLDOWN_S)

	# Orient a flat froth dome to the surface normal with random yaw.
	var tangent: Vector3 = Vector3.RIGHT if absf(normal.y) < 0.95 else Vector3.FORWARD
	var bx: Vector3 = normal.cross(tangent).normalized()
	var bz: Vector3 = bx.cross(normal).normalized()
	var yaw: float = _rng.randf() * TAU
	var bas: Basis = Basis(bx, normal, bz) * Basis(Vector3.UP, yaw)
	bas = bas.scaled(Vector3(radius, radius * 0.45, radius))
	var xform: Transform3D = Transform3D(bas, hit_pos + normal * 0.015)

	if _foam_patches.size() >= FOAM_BLANKET_POOL:
		_foam_patches.remove_at(0)                          # FIFO: oldest patch out
	_foam_patches.append({
		"xform": xform,
		"age": 0.0,
		"max_age": FOAM_BLANKET_FADE_S,
		"radius": radius,
	})
	_sync_foam_multimesh()
	set_process(true)
	return true


func _build_foam_multimesh() -> void:
	if _foam_mm != null and is_instance_valid(_foam_mm):
		return
	_foam_mat = StandardMaterial3D.new()
	_foam_mat.albedo_color = Color(0.965, 0.970, 0.985, 0.92)
	_foam_mat.metallic = 0.02
	_foam_mat.roughness = 0.42
	_foam_mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	_foam_mat.shading_mode = BaseMaterial3D.SHADING_MODE_PER_PIXEL
	_foam_mat.specular_mode = BaseMaterial3D.SPECULAR_SCHLICK_GGX
	_foam_mat.rim_enabled = true
	_foam_mat.rim = 0.34
	_foam_mat.rim_tint = 0.72
	_foam_mat.cull_mode = BaseMaterial3D.CULL_DISABLED
	_foam_mat.vertex_color_use_as_albedo = false

	# Low froth dome: batched, decal-ish, visually reads as wet surfactant foam.
	var mesh: SphereMesh = SphereMesh.new()
	mesh.radius = 0.5
	mesh.height = 0.22
	mesh.radial_segments = 16
	mesh.rings = 5
	mesh.material = _foam_mat

	var mm: MultiMesh = MultiMesh.new()
	mm.transform_format = MultiMesh.TRANSFORM_3D
	mm.use_colors = true
	mm.mesh = mesh
	mm.instance_count = 0

	_foam_mm = MultiMeshInstance3D.new()
	_foam_mm.name = "FoamBlanket_Pool"
	_foam_mm.multimesh = mm
	_foam_mm.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	_foam_mm.visibility_range_end = FOAM_DRAW_RANGE_M
	add_child(_foam_mm)


func _sync_foam_multimesh() -> void:
	if _foam_mm == null or _foam_mm.multimesh == null:
		return
	var mm: MultiMesh = _foam_mm.multimesh
	var n: int = _foam_patches.size()
	if mm.instance_count != n:
		mm.instance_count = n
	for i in range(n):
		var patch: Dictionary = _foam_patches[i]
		var age: float = float(patch["age"])
		var max_age: float = float(patch["max_age"])
		var alpha: float = clampf(1.0 - age / maxf(max_age, 0.001), 0.0, 1.0)
		mm.set_instance_transform(i, patch["xform"])
		mm.set_instance_color(i, Color(1.0, 1.0, 1.0, alpha))


func _process(delta: float) -> void:
	var keep_running: bool = false
	if _water_hammer_t >= 0.0:
		step_water_hammer(delta)
		keep_running = _water_hammer_t >= 0.0
	if not _foam_patches.is_empty():
		var dirty: bool = false
		for i in range(_foam_patches.size() - 1, -1, -1):
			var patch: Dictionary = _foam_patches[i]
			patch["age"] = float(patch["age"]) + delta
			if float(patch["age"]) >= float(patch["max_age"]):
				_foam_patches.remove_at(i)
			dirty = true
		if dirty:
			_sync_foam_multimesh()
		keep_running = keep_running or not _foam_patches.is_empty()
	if not keep_running:
		set_process(false)


# ===========================================================================
# TELEMETRY
# ===========================================================================

func get_hydraulics_telemetry() -> Dictionary:
	return {
		"tank_water_gallons": get_tank_water_gallons(),
		"tank_fill_fraction": get_tank_fill_fraction(),
		"tank_water_kg": get_tank_water_kg(),
		"tank_low_warning": is_tank_low(),
		"pressure_governor_enabled": pressure_governor_enabled,
		"water_hammer_psi": water_hammer_psi,
		"water_hammer_peak_psi": water_hammer_peak_psi,
		"foam_enabled": foam_enabled,
		"foam_pct": foam_pct,
		"foam_ratio_preset": foam_ratio_preset,
		"foam_effectiveness_mult": get_foam_effectiveness_mult(),
		"foam_tank_gal": foam_tank_gal,
		"foam_tank_capacity_gal": FOAM_TANK_CAPACITY_GAL,
		"foam_patches_active": _foam_patches.size(),
		"foam_patches_max": FOAM_BLANKET_POOL,
		"foam_vapor_suppression_ratio": FOAM_VAPOR_SUPPRESSION_RATIO,
		"fog_low_pressure": fog_low_pressure,
		"cavitating": cavitating,
		"intake_vacuum_inhg": intake_vacuum_inhg,
		"cavitation_flow_mult": cavitation_flow_mult,
		"cavitation_alert": cavitation_alert,
		"hydrant_residual_psi": hydrant_residual_psi,
		"total_discharge_gpm": total_discharge_gpm,
		"max_pump_gpm": MAX_PUMP_GPM,
		"active_nozzle_reaction_lbf": get_nozzle_reaction_lbf(),
		"last_pdp_by_line": last_pdp_by_line.duplicate(),
		"last_fl_by_line": last_fl_by_line.duplicate(),
		"last_ep_by_line": last_ep_by_line.duplicate(),
		"last_ap_by_line": last_ap_by_line.duplicate(),
		"last_nr_by_line": last_nr_by_line.duplicate(),
		"last_gpm_by_line": last_gpm_by_line.duplicate(),
		"last_nozzle_psi_by_line": last_nozzle_psi_by_line.duplicate(),
	}
