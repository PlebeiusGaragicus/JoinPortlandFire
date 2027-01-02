class_name HydraulicsAndFoamEngine
extends Node3D
## V15H HYDRAULICS & FOAM ENGINE — Authentic NFPA / IFSTA Fire Pump Hydraulics Solver.
##
## Exact textbook Hazen-Williams friction loss, elevation head loss, smooth-bore / fog
## nozzle reaction force, pump cavitation / hydrant residual warning, recommended Pump
## Discharge Pressure (PDP) math for live learning / training HUD, AND a pooled Class-A
## Compressed Air Foam System (CAFS) blanket deposition layer (up to 96 batched foam
## patches in a single MultiMeshInstance3D, no shadows, 90 s fade-out).
##
## Discharge IDs and GPM/PSI conventions are verbatim with `pump_panel_controller.gd`
## (preconnect_1, preconnect_2, discharge_3, discharge_4) and `modular_hose_system.gd`
## (1.75" preconnects, 2.5" discharges, 5" LDH supply).
##
## PUBLIC API
##   setup(wd, pump_ref = null, hose_ref = null)
##   compute_line_hydraulics(line_id, pump_psi, length_m, elev_delta_m = 0.0, hydrant_psi = 0.0)
##   set_foam_percentage(pct)
##   deposit_foam_blanket(hit_pos, hit_normal, gpm, dt)
##   get_hydraulics_telemetry()
##   reset_all()


# ---------------------------------------------------------------------------
# Units & conversions
# ---------------------------------------------------------------------------
const FT_PER_M: float = 3.28084
const M_PER_FT: float = 0.3048
const PSI_PER_FT_ELEV: float = 0.434                      # ΔP_elev = 0.434 · Δh_ft
const PSI_PER_M_ELEV: float = 1.42388                     # 0.434 * 3.28084

# ---------------------------------------------------------------------------
# Pump limits & cavitation thresholds (verbatim with pump_panel_controller.gd)
# ---------------------------------------------------------------------------
const MAX_PUMP_GPM: float = 1500.0
const TANK_ONLY_SAFE_GPM: float = 500.0                   # Tank-to-pump over 500 GPM cavitates
const MIN_INTAKE_PSI_CAVITATION: float = 20.0             # Below this residual, pump cavitates
const MAX_PDP_PSI: float = 400.0

# ---------------------------------------------------------------------------
# IFSTA Hazen-Williams line specs: FL = C · (Q/100)^2 · (L/100)
#   C coefficients, nozzle type, design flow envelope and appliance loss.
# Discharge ids match PumpPanelController.DISCHARGE_SPECS exactly.
# ---------------------------------------------------------------------------
const LINE_SPECS: Dictionary = {
	"preconnect_1": {
		"c": 15.5, "diameter_in": 1.75, "nozzle_type": "fog",
		"nozzle_psi": 100.0, "tip_diameter_in": 0.0,
		"rated_gpm": 150.0, "gpm_min": 125.0, "gpm_max": 185.0,
		"appliance_loss_psi": 0.0, "label": "1.75\" Preconnect #1",
	},
	"preconnect_2": {
		"c": 15.5, "diameter_in": 1.75, "nozzle_type": "fog",
		"nozzle_psi": 100.0, "tip_diameter_in": 0.0,
		"rated_gpm": 150.0, "gpm_min": 125.0, "gpm_max": 185.0,
		"appliance_loss_psi": 0.0, "label": "1.75\" Preconnect #2",
	},
	"discharge_3": {
		"c": 2.0, "diameter_in": 2.5, "nozzle_type": "smooth",
		"nozzle_psi": 50.0, "tip_diameter_in": 1.125,
		"rated_gpm": 265.0, "gpm_min": 250.0, "gpm_max": 325.0,
		"appliance_loss_psi": 0.0, "label": "2.5\" Heavy Attack / Blitz #3",
	},
	"discharge_4": {
		"c": 2.0, "diameter_in": 2.5, "nozzle_type": "smooth",
		"nozzle_psi": 50.0, "tip_diameter_in": 1.125,
		"rated_gpm": 265.0, "gpm_min": 250.0, "gpm_max": 325.0,
		"appliance_loss_psi": 0.0, "label": "2.5\" Heavy Attack / Blitz #4",
	},
	"supply_5in": {
		"c": 0.08, "diameter_in": 5.0, "nozzle_type": "none",
		"nozzle_psi": 0.0, "tip_diameter_in": 0.0,
		"rated_gpm": 1000.0, "gpm_min": 500.0, "gpm_max": 1250.0,
		"appliance_loss_psi": 10.0, "label": "5.0\" LDH Hydrant Supply",
	},
}

# ---------------------------------------------------------------------------
# Class-A Compressed Air Foam System (CAFS)
# ---------------------------------------------------------------------------
const FOAM_TANK_CAPACITY_GAL: float = 30.0                # Pierce Enforcer Class-A foam cell
const FOAM_VALID_PCTS: Array[float] = [0.0, 0.003, 0.005, 0.01]  # 0.0 %, 0.3 %, 0.5 %, 1.0 %
const FOAM_BLANKET_POOL: int = 96                         # Batched MultiMeshInstance3D pool
const FOAM_BLANKET_FADE_S: float = 90.0                   # Patch fade duration
const FOAM_PATCH_MIN_R: float = 0.35
const FOAM_PATCH_MAX_R: float = 1.10
const FOAM_VAPOR_SUPPRESSION_RATIO: float = 2.2           # 2.2× faster vapor knockdown
const FOAM_DEPOSIT_COOLDOWN_S: float = 0.15               # Max ~6.7 patches / sec per nozzle
const FOAM_DRAW_RANGE_M: float = 140.0


# ---------------------------------------------------------------------------
# State
# ---------------------------------------------------------------------------
var world_data: WorldData = null
var pump_ref: Node = null
var hose_ref: Node = null

var foam_pct: float = 0.0
var foam_tank_gal: float = FOAM_TANK_CAPACITY_GAL

var cavitating: bool = false
var hydrant_residual_psi: float = 0.0
var total_discharge_gpm: float = 0.0

var last_pdp_by_line: Dictionary = {}
var last_fl_by_line: Dictionary = {}
var last_ep_by_line: Dictionary = {}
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
	reset_all()


func reset_all() -> void:
	## Everything back to a clean, fully stocked foam cell and no live patches.
	foam_pct = 0.0
	foam_tank_gal = FOAM_TANK_CAPACITY_GAL
	cavitating = false
	hydrant_residual_psi = 0.0
	total_discharge_gpm = 0.0
	last_pdp_by_line.clear()
	last_fl_by_line.clear()
	last_ep_by_line.clear()
	last_nr_by_line.clear()
	last_gpm_by_line.clear()
	last_nozzle_psi_by_line.clear()
	_foam_patches.clear()
	_foam_deposit_accum.clear()
	if _foam_mm != null and _foam_mm.multimesh != null:
		_foam_mm.multimesh.instance_count = 0
	set_process(false)


# ===========================================================================
# IFSTA HYDRAULIC SOLVER
# ===========================================================================

func compute_line_hydraulics(line_id: String, pump_psi: float, length_m: float,
		elev_delta_m: float = 0.0, hydrant_psi: float = 0.0) -> Dictionary:
	## Exact IFSTA hydraulic solution for `line_id` at `pump_psi` PSI through `length_m`
	## metres of hose with `elev_delta_m` metres of rise (positive = up a ladder or stair).
	## `hydrant_psi` is the live hydrant supply used for the cavitation check.
	var spec_v: Variant = LINE_SPECS.get(line_id, null)
	if spec_v == null:
		push_warning("HydraulicsAndFoamEngine: unknown line_id '%s'" % line_id)
		return _empty_result(line_id)
	var spec: Dictionary = spec_v

	var length_ft: float = maxf(0.0, length_m * FT_PER_M)
	var elev_delta_ft: float = elev_delta_m * FT_PER_M
	var pump_psi_c: float = maxf(0.0, pump_psi)

	var c_coeff: float = float(spec["c"])
	var rated_gpm: float = float(spec["rated_gpm"])
	var nozzle_psi_target: float = float(spec["nozzle_psi"])
	var appliance_loss: float = float(spec["appliance_loss_psi"])

	# Elevation head loss / gain: +0.434 PSI per ft up, negative for down.
	var elevation_psi: float = PSI_PER_FT_ELEV * elev_delta_ft

	# Fixed-point iteration: FL depends on GPM, GPM depends on nozzle PSI, nozzle PSI
	# depends on FL. Five damped passes converge to < 0.5 PSI on every real-world line.
	var gpm_est: float = 0.0
	var nozzle_psi_delivered: float = 0.0
	var friction_loss_psi: float = 0.0
	if nozzle_psi_target > 0.5 and pump_psi_c > 0.5:
		gpm_est = rated_gpm * sqrt(pump_psi_c / nozzle_psi_target)
	gpm_est = clampf(gpm_est, 0.0, float(spec["gpm_max"]) * 1.25)

	for _i in range(5):
		var q_hundreds: float = gpm_est / 100.0
		var l_hundreds: float = length_ft / 100.0
		friction_loss_psi = c_coeff * q_hundreds * q_hundreds * l_hundreds
		nozzle_psi_delivered = maxf(0.0, pump_psi_c - friction_loss_psi - elevation_psi - appliance_loss)
		var new_gpm: float = 0.0
		if nozzle_psi_target > 0.5:
			new_gpm = rated_gpm * sqrt(nozzle_psi_delivered / nozzle_psi_target)
		new_gpm = clampf(new_gpm, 0.0, float(spec["gpm_max"]) * 1.25)
		gpm_est = (gpm_est + new_gpm) * 0.5               # damped for stability

	# Recommended Pump Discharge Pressure: PDP = NP + FL + EP + ApplianceLoss
	var recommended_pdp: float = clampf(
		nozzle_psi_target + friction_loss_psi + elevation_psi + appliance_loss,
		0.0, MAX_PDP_PSI
	)

	# Nozzle Reaction Force (lbf)
	var nr_lbf: float = _nozzle_reaction(spec, nozzle_psi_delivered, gpm_est)

	# Cavitation & hydrant residual warning
	var cav: bool = _detect_cavitation(gpm_est, hydrant_psi)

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
		"nozzle_type": String(spec["nozzle_type"]),
		"nozzle_psi_target": nozzle_psi_target,
		"nozzle_psi_delivered": nozzle_psi_delivered,
		"flow_gpm": gpm_est,
		"friction_loss_psi": friction_loss_psi,
		"elevation_psi": elevation_psi,
		"appliance_loss_psi": appliance_loss,
		"recommended_pdp_psi": recommended_pdp,
		"nozzle_reaction_lbf": nr_lbf,
		"cavitating": cav,
	}
	last_pdp_by_line[line_id] = recommended_pdp
	last_fl_by_line[line_id] = friction_loss_psi
	last_ep_by_line[line_id] = elevation_psi
	last_nr_by_line[line_id] = nr_lbf
	last_gpm_by_line[line_id] = gpm_est
	last_nozzle_psi_by_line[line_id] = nozzle_psi_delivered
	hydrant_residual_psi = hydrant_psi
	cavitating = cav
	total_discharge_gpm = _sum_last_gpm()
	return result


func _nozzle_reaction(spec: Dictionary, nozzle_psi: float, gpm: float) -> float:
	## Smooth bore:  NR = 1.57 · d² · NP        (d in inches, NP in PSI, result lbf)
	## Fog nozzle:   NR = 0.0505 · Q · √NP      (Q in GPM, NP in PSI, result lbf)
	if nozzle_psi <= 0.5:
		return 0.0
	var ntype: String = String(spec["nozzle_type"])
	if ntype == "smooth":
		var d: float = float(spec["tip_diameter_in"])
		return 1.57 * d * d * nozzle_psi
	if ntype == "fog":
		return 0.0505 * gpm * sqrt(nozzle_psi)
	return 0.0


func _detect_cavitation(demand_gpm: float, hydrant_psi: float) -> bool:
	## Flags `cavitating = true` when discharge demand exceeds available supply:
	##   - Tank-to-pump with no hydrant: every GPM over 500 cavitates
	##   - Hydrant residual already below 20 PSI: cavitates
	##   - Large demand collapses the residual below 20 PSI: cavitates
	if hydrant_psi <= 0.5:
		return demand_gpm > TANK_ONLY_SAFE_GPM
	if hydrant_psi < MIN_INTAKE_PSI_CAVITATION:
		return true
	var drawdown_fraction: float = clampf(demand_gpm / MAX_PUMP_GPM, 0.0, 1.0)
	var residual_after: float = hydrant_psi - drawdown_fraction * (hydrant_psi - 10.0)
	return residual_after < MIN_INTAKE_PSI_CAVITATION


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
		"nozzle_type": "none", "nozzle_psi_target": 0.0, "nozzle_psi_delivered": 0.0,
		"flow_gpm": 0.0, "friction_loss_psi": 0.0, "elevation_psi": 0.0,
		"appliance_loss_psi": 0.0, "recommended_pdp_psi": 0.0,
		"nozzle_reaction_lbf": 0.0, "cavitating": false,
	}


# ===========================================================================
# CLASS-A COMPRESSED AIR FOAM SYSTEM
# ===========================================================================

func set_foam_percentage(pct: float) -> void:
	## Snaps the eductor setting to the nearest authentic Class-A percentage:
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

	# Drain the foam cell: Class-A injection fraction of the water flow over one cooldown.
	var foam_used_gal: float = (gpm * foam_pct / 60.0) * FOAM_DEPOSIT_COOLDOWN_S
	foam_tank_gal = maxf(0.0, foam_tank_gal - foam_used_gal)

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
	if _foam_patches.is_empty():
		set_process(false)
		return
	var dirty: bool = false
	for i in range(_foam_patches.size() - 1, -1, -1):
		var patch: Dictionary = _foam_patches[i]
		patch["age"] = float(patch["age"]) + delta
		if float(patch["age"]) >= float(patch["max_age"]):
			_foam_patches.remove_at(i)
		dirty = true
	if dirty:
		_sync_foam_multimesh()


# ===========================================================================
# TELEMETRY
# ===========================================================================

func get_hydraulics_telemetry() -> Dictionary:
	return {
		"foam_pct": foam_pct,
		"foam_tank_gal": foam_tank_gal,
		"foam_tank_capacity_gal": FOAM_TANK_CAPACITY_GAL,
		"foam_patches_active": _foam_patches.size(),
		"foam_patches_max": FOAM_BLANKET_POOL,
		"foam_vapor_suppression_ratio": FOAM_VAPOR_SUPPRESSION_RATIO,
		"cavitating": cavitating,
		"hydrant_residual_psi": hydrant_residual_psi,
		"total_discharge_gpm": total_discharge_gpm,
		"max_pump_gpm": MAX_PUMP_GPM,
		"last_pdp_by_line": last_pdp_by_line.duplicate(),
		"last_fl_by_line": last_fl_by_line.duplicate(),
		"last_ep_by_line": last_ep_by_line.duplicate(),
		"last_nr_by_line": last_nr_by_line.duplicate(),
		"last_gpm_by_line": last_gpm_by_line.duplicate(),
		"last_nozzle_psi_by_line": last_nozzle_psi_by_line.duplicate(),
	}
