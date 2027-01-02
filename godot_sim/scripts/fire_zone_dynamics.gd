class_name FireZoneDynamics
extends RefCounted
## V15S: real-time two-zone (ROOM + ATTIC) compartment fire model. Pure math: no nodes, no RNG, no clock.
##
## Spec: docs/V15S_NIST_READING_SMOKE_SPEC.md section 2. The structure follows NIST CFAST (mass, energy and species
## balances per zone, hydrostatic vent flow, lower oxygen limit), with Kawagoe's vent limit, Rockett's neutral plane,
## Pagni-Joshi glass failure and the Fleischmann / Gottuk backdraft gate.
##
## It is a training model, not a predictive one. Terms that are calibrated rather than derived are marked CAL below. The
## largest is GROWTH_TIME_SCALE: fire growth runs 7.5x faster than an NFPA "fast" fire so a scenario fits a game session.
##
## Usage:
##   var z := FireZoneDynamics.new()
##   z.setup(30.0, 2.65, 1.5)
##   z.add_vent("front_door", "door", pos, normal, 0.91, 2.08, 0.0)
##   z.ignite()
##   var ev := z.step(delta)            # ev.auto_broken_vents, ev.flashover_started, ev.backdraft_detonated ...
##   var smoke := z.get_vvdc_state()
##
## Burning happens in two stages. Heated surfaces first give off pyrolyzate (surface_temp_c, pyrolysis, Y_f); that smoke then
## burns where it is hot, rich and has air (rollover in the layer, lintel_flame at the openings). See get_ignition_stage().
##
## Heights are metres above the room floor. Vent areas are m2, pressures gauge Pa, temperatures C. Colours are linear RGB.

enum Backdraft { NONE, INRUSH, DEFLAGRATION, POST_FLASHOVER }

const BACKDRAFT_NAMES: Array[String] = ["NONE", "INRUSH", "DEFLAGRATION", "POST_FLASHOVER"]

const AMBIENT_C: float = 20.0
const KELVIN: float = 273.15
const GAS_K: float = 352.99                     # P0 / R: density = GAS_K / T
const RHO_A: float = GAS_K / (AMBIENT_C + KELVIN)
const CP: float = 1.08                          # kJ/(kg K)
const G: float = 9.81
const CD: float = 0.70
const CD_CRACK: float = 0.40                    # CAL: friction in narrow cracks
const O2_AMBIENT: float = 0.209
const O2_FLOOR: float = 0.075
const O2_LOL: float = 0.100
const O2_CRIT: float = 0.155
const O2_KJ: float = 1.1046 * 13100.0           # kJ released per kg of gas per unit O2 mole fraction
const HC_ROOM: float = 21500.0                  # kJ/kg
const KAWAGOE: float = 1500.0                   # kW / m^2.5
const SIGMA_KW: float = 5.67e-11                # kW/(m2 K4)
const H_VAP: float = 2613.0                     # kJ/kg, water at 15 C to steam at 100 C
const GPM_KGS: float = 0.06309

const SUBSTEP: float = 0.025
const MAX_DT: float = 1.0
const LEAK_M2: float = 0.045
const LEAK_ASQRTH: float = 0.045
const CEILING_LEAK_M2: float = 0.08
const GROWTH_TIME_SCALE: float = 7.5            # CAL: game-time compression of the t2 curve
const ALPHA_ROOM: float = 0.0469 * GROWTH_TIME_SCALE * GROWTH_TIME_SCALE
const FILL_SCALE: float = 4.0                   # CAL: a young smoke layer fills faster to match; its steady depth is unchanged
const FIRE_BASE_M: float = 0.9                  # burning furniture stands off the floor
const ALPHA_ATTIC: float = 0.0469 * GROWTH_TIME_SCALE * GROWTH_TIME_SCALE
const ROOM_CAP_KW: float = 7500.0
const ATTIC_CAP_KW: float = 4500.0
const FUEL_LOAD_KG_M2: float = 35.0

# Solid fuel does not burn: heat drives pyrolyzate out of it, and that gas burns once it is hot and finds oxygen.
const PYROLYSIS_ONSET_C: float = 280.0          # surface starts to char and give off visible smoke
const PYROLYSIS_FULL_C: float = 350.0
# CAL: wood (k rho c = 0.25) under 20 kW/m2 gains 300 K in about 44 s. GROWTH_TIME_SCALE makes that 6 s, so 20 * 6 / 300.
const SURFACE_KJ_M2K: float = 0.4
const GAS_IGNITION_C: float = 520.0             # a smoke layer this hot lights ...
const GAS_FULL_C: float = 600.0
const GAS_LFL_YF: float = 0.08                  # ... if it is this rich in fuel ...
const GAS_MIN_O2: float = 0.11                  # ... and has this much oxygen to burn with
const GAS_OUT_C: float = 480.0                  # once alight it holds on down to these
const GAS_OUT_YF: float = 0.035
const GAS_OUT_O2: float = 0.102

const FLASHOVER_C: float = 600.0
const GLASS_ONSET_C: float = 360.0
const GLASS_BLAST_PA: float = 1800.0
const BD_OPENING_M2: float = 1.2
const BD_TEMP_C: float = 420.0
const BD_O2: float = 0.135
const BD_YF: float = 0.16
const BD_ROOF_M2: float = 0.8
const BD_PRIOR_M2: float = 0.6                  # a room already open this much breathes and burns instead
const BLAST_SEC: float = 1.4
const BLAST_SHAPE_PEAK: float = 0.441           # maximum of sin^2(pi s) exp(-1.8 s)

# --- geometry ---
var floor_area_m2: float = 30.0
var room_height_m: float = 2.65
var attic_height_m: float = 1.5
var ceiling_open_m2: float = 0.0                # pulled ceiling tiles / burned-through drywall
var spread_rate: float = 1.0

# --- room zone ---
var temp_upper_c: float = AMBIENT_C
var temp_lower_c: float = AMBIENT_C
var wall_temp_c: float = AMBIENT_C              # heated skin of the walls and ceiling
var surface_temp_c: float = AMBIENT_C           # exposed face of the contents and finishes, which is what pyrolyzes
var surface_flux_kwm2: float = 0.0              # radiant and convective heat arriving at that face
var pyrolysis: float = 0.0                      # 0..1, how hard the heated surfaces are off-gassing
var pyrolysis_kgs: float = 0.0                  # fuel vapour released, kg/s
var gas_ignited: bool = false                   # the smoke layer itself is burning
var rollover: float = 0.0                       # 0..1, flame running through the ceiling smoke
var lintel_flame: float = 0.0                   # 0..1, smoke that burns as it meets outside air at the top of an opening
var o2_fraction: float = O2_AMBIENT
var fuel_pyrolyzate_kg: float = 0.0
var fuel_mass_fraction: float = 0.0             # Y_f
var soot_mass_kg: float = 0.0
var wood_smoke_ratio: float = 0.0
var hrr_kw: float = 0.0
var hrr_vent_max_kw: float = 0.0
var pressure_pa: float = 0.0
var neutral_plane_y: float = 1.3
var layer_interface_y: float = 2.5
var upper_mass_kg: float = 10.0
var water_cooling_kw: float = 0.0
var steam_fraction: float = 0.0
var wetness: float = 0.0
var fuel_remaining: float = 1.0
var puff_hz: float = 0.0
var puff_phase: float = 0.0
var puff_amp_pa: float = 0.0
var exhaust_velocity_mps: float = 0.0           # fastest outflow, at the top of an opening or crack
var intake_velocity_mps: float = 0.0
var flashover_active: bool = false
var backdraft_stage: String = "NONE"
var backdraft_timer: float = 0.0                # seconds into the current backdraft stage
var backdraft_inrush_sec: float = 0.0
var backdraft_peak_pa: float = 0.0
var thermal_glass_stress: float = 0.0           # worst closed window, 1 = breaks
var stage_name: String = "INCIPIENT"

# --- attic zone ---
var attic_temp_c: float = AMBIENT_C
var attic_smoke_density: float = 0.0
var attic_soot_kg: float = 0.0
var attic_pressure_pa: float = 0.0
var attic_wood_ratio: float = 0.85
var attic_hrr_kw: float = 0.0
var eave_push_velocity_mps: float = 0.0
var roof_vent_area_m2: float = 0.0

var vents: Array[Dictionary] = []
var burning: bool = false
var attic_burning: bool = false
var sim_time: float = 0.0

var _vent_by_id: Dictionary = {}
var _vents_dirty: bool = true
var _open_w: PackedFloat32Array = PackedFloat32Array()
var _open_y0: PackedFloat32Array = PackedFloat32Array()
var _open_y1: PackedFloat32Array = PackedFloat32Array()
var _glass: Array[Dictionary] = []
var _open_area: float = 0.0
var _open_asqrth: float = 0.0
var _open_bot: float = 0.0
var _open_top: float = 0.0
var _eave_m2: float = 0.28
var _gable_m2: float = 0.16

var _burn_time: float = 0.0
var _attic_time: float = 0.0
var _flow_path: float = 0.0                     # 0..1, how far fresh air has reached the fire seat
var _p_dyn: float = 0.0
var _q_loss: float = 0.0
var _p_blast: float = 0.0
var _bd: int = Backdraft.NONE
var _bd_strength: float = 0.0
var _bd_burn_kg: float = 0.0
var _bd_area: float = 0.0
var _recent_open_m2: float = 0.0
var _since_open: float = 999.0
var _since_water: float = 999.0
var _water_kg: float = 0.0
var _water_atomize: float = 1.0
var _water_rate: float = 0.0
var _ppv_flow: float = 0.0
var _ppv_pa: float = 0.0
var _grid_intensity: float = -1.0
var _grid_fuel: float = 1.0
var _grid_wet: float = 0.0
var _stage_hold: float = 0.0
var _auto_water_delay: float = 0.0
var _auto_water_left: float = 0.0
var _ev_broken: Array[String] = []
var _ev_flashover: bool = false
var _ev_bd_start: bool = false
var _ev_bd_blast: bool = false


# ---------------------------------------------------------------- setup

func setup(floor_area: float, room_height: float = 2.65, attic_height: float = 1.5) -> void:
	floor_area_m2 = clampf(floor_area, 6.0, 400.0)
	room_height_m = clampf(room_height, 2.0, 8.0)
	attic_height_m = clampf(attic_height, 0.6, 6.0)
	reset()


## Returns every gas and fire state to a cold, unburned building. Vents keep their geometry and opening.
func reset() -> void:
	temp_upper_c = AMBIENT_C
	temp_lower_c = AMBIENT_C
	wall_temp_c = AMBIENT_C
	surface_temp_c = AMBIENT_C
	surface_flux_kwm2 = 0.0
	pyrolysis = 0.0
	pyrolysis_kgs = 0.0
	gas_ignited = false
	rollover = 0.0
	lintel_flame = 0.0
	o2_fraction = O2_AMBIENT
	fuel_pyrolyzate_kg = 0.0
	fuel_mass_fraction = 0.0
	soot_mass_kg = 0.0
	wood_smoke_ratio = 0.0
	hrr_kw = 0.0
	hrr_vent_max_kw = 0.0
	pressure_pa = 0.0
	neutral_plane_y = room_height_m * 0.5
	layer_interface_y = room_height_m * 0.95
	upper_mass_kg = 10.0
	water_cooling_kw = 0.0
	steam_fraction = 0.0
	wetness = 0.0
	fuel_remaining = 1.0
	puff_hz = 0.0
	puff_phase = 0.0
	puff_amp_pa = 0.0
	exhaust_velocity_mps = 0.0
	intake_velocity_mps = 0.0
	flashover_active = false
	_set_backdraft(Backdraft.NONE)
	backdraft_inrush_sec = 0.0
	backdraft_peak_pa = 0.0
	thermal_glass_stress = 0.0
	stage_name = "INCIPIENT"
	attic_temp_c = AMBIENT_C
	attic_smoke_density = 0.0
	attic_soot_kg = 0.0
	attic_pressure_pa = 0.0
	attic_wood_ratio = 0.85
	attic_hrr_kw = 0.0
	eave_push_velocity_mps = 0.0
	burning = false
	attic_burning = false
	sim_time = 0.0
	_burn_time = 0.0
	_attic_time = 0.0
	_flow_path = 0.0
	_p_dyn = 0.0
	_q_loss = 0.0
	_p_blast = 0.0
	_recent_open_m2 = 0.0
	_since_open = 999.0
	_since_water = 999.0
	_water_kg = 0.0
	_water_rate = 0.0
	_stage_hold = 0.0
	_auto_water_delay = 0.0
	_auto_water_left = 0.0
	_clear_events()
	for v: Dictionary in vents:
		v["glass_stress"] = 0.0
	_vents_dirty = true


func ignite(seed_attic: bool = false) -> void:
	burning = true
	hrr_kw = maxf(hrr_kw, 35.0)
	if seed_attic:
		attic_burning = true


## Optional link to the cellular fire grid: summed room cell intensity, mean remaining fuel (0..1), mean wetness (0..1).
## A negative intensity returns to the built-in growth curve.
func set_grid_coupling(intensity_sum: float, mean_fuel: float = 1.0, mean_wetness: float = 0.0) -> void:
	_grid_intensity = intensity_sum
	_grid_fuel = clampf(mean_fuel, 0.0, 1.0) if intensity_sum >= 0.0 else 1.0
	_grid_wet = clampf(mean_wetness, 0.0, 1.0) if intensity_sum >= 0.0 else 0.0


# ---------------------------------------------------------------- vents

## kind: "door", "window", "breach", "eave", "gable" or "roof_vent". Adding an existing id replaces it.
## Eaves and gables feed the attic; until the first of each is added the attic has 0.28 m2 of soffit and 0.16 m2 of gable.
func add_vent(id: String, kind: String, pos_local: Vector3, normal_local: Vector3, width_m: float, height_m: float,
		sill_y: float = 0.0, open_fraction: float = 0.0) -> void:
	var v: Dictionary = {
		"id": id, "kind": kind, "pos_local": pos_local, "normal_local": normal_local,
		"width_m": maxf(width_m, 0.01), "height_m": maxf(height_m, 0.01), "sill_y": maxf(sill_y, 0.0),
		"open_fraction": clampf(open_fraction, 0.0, 1.0), "broken_by_heat": false, "glass_stress": 0.0,
		"glass_limit_c": 75.0 + float(absi(id.hash()) % 1000) * 0.023,
	}
	if _vent_by_id.has(id):
		vents[vents.find(_vent_by_id[id])] = v
	else:
		vents.append(v)
	_vent_by_id[id] = v
	_vents_dirty = true


func has_vent(id: String) -> bool:
	return _vent_by_id.has(id)


func clear_vents() -> void:
	vents.clear()
	_vent_by_id.clear()
	_vents_dirty = true


## Opens a vent. A large opening on a primed compartment starts a backdraft. Returns false for an unknown id.
func open_vent(id: String, fraction: float = 1.0) -> bool:
	if not _vent_by_id.has(id):
		return false
	var v: Dictionary = _vent_by_id[id]
	var before: float = v["open_fraction"]
	var after: float = clampf(fraction, 0.0, 1.0)
	v["open_fraction"] = after
	_vents_dirty = true
	if after > before and _is_wall_opening(v["kind"]):
		# Summed over about 2 s, so a door that swings open over several frames still counts as one opening.
		_recent_open_m2 += (after - before) * float(v["width_m"]) * float(v["height_m"])
		_since_open = 0.0
		_check_backdraft()
	return true


## Closes a vent. Broken glass stays open. Returns false if nothing was closed.
func close_vent(id: String) -> bool:
	if not _vent_by_id.has(id):
		return false
	var v: Dictionary = _vent_by_id[id]
	if v["broken_by_heat"]:
		return false
	v["open_fraction"] = 0.0
	_vents_dirty = true
	return true


## Roof cut. The crew also punches the ceiling below it, so most of the area reaches the room. Cuts add up.
func register_roof_ventilation(area_m2: float = 1.49) -> void:
	roof_vent_area_m2 = clampf(roof_vent_area_m2 + maxf(area_m2, 0.0), 0.0, 12.0)


## Positive-pressure fan. A flow of zero turns it off.
func set_ppv_airflow(flow_m3s: float, fan_pressure_pa: float = 32.0) -> void:
	_ppv_flow = clampf(flow_m3s, 0.0, 15.0)
	_ppv_pa = clampf(fan_pressure_pa, 0.0, 45.0) if _ppv_flow > 0.0 else 0.0


## Water that reached the fire area over dt. Call it per nozzle per frame; step() uses it up, so no water is lost or
## counted twice when the two run at different rates.
func apply_water(gpm: float, psi: float, dt: float) -> void:
	if not (is_finite(gpm) and is_finite(psi) and is_finite(dt)) or gpm <= 0.0 or psi <= 0.0 or dt <= 0.0:
		return
	_water_kg = minf(_water_kg + gpm * GPM_KGS * dt, 40.0)
	_water_atomize = clampf(0.55 + 0.45 * sqrt(psi / 125.0), 0.55, 1.1)


## Outflow and inflow of one wall opening, for its smoke emitter. Positive speeds: out of the top, in at the bottom.
func get_vent_flow(id: String) -> Dictionary:
	var out: Dictionary = {"exhaust_mps": 0.0, "intake_mps": 0.0, "zero_plane_y": neutral_plane_y}
	if not _vent_by_id.has(id):
		return out
	var v: Dictionary = _vent_by_id[id]
	if not _is_wall_opening(v["kind"]) or float(v["open_fraction"]) <= 0.01:
		return out
	if _bd == Backdraft.INRUSH:
		out["intake_mps"] = intake_velocity_mps
		return out
	if _bd == Backdraft.DEFLAGRATION:
		out["exhaust_mps"] = exhaust_velocity_mps
		return out
	var y0: float = v["sill_y"]
	var y1: float = minf(y0 + float(v["height_m"]), room_height_m)
	var rho_u: float = GAS_K / (temp_upper_c + KELVIN)
	var grad: float = _stack_gradient(y1, rho_u)
	var yz: float = neutral_plane_y - pressure_pa / grad
	out["zero_plane_y"] = yz
	out["exhaust_mps"] = CD * sqrt(2.0 * grad * maxf(y1 - yz, 0.0) / rho_u)
	out["intake_mps"] = CD * sqrt(2.0 * grad * maxf(yz - y0, 0.0) / RHO_A)
	return out


func _is_wall_opening(kind: String) -> bool:
	return kind == "door" or kind == "window" or kind == "breach"


func _rebuild_vents() -> void:
	_vents_dirty = false
	_open_w.clear()
	_open_y0.clear()
	_open_y1.clear()
	_glass.clear()
	_open_area = 0.0
	_open_asqrth = 0.0
	_open_bot = 0.0
	_open_top = 0.0
	var eave: float = 0.0
	var gable: float = 0.0
	var has_eave: bool = false
	var has_gable: bool = false
	for v: Dictionary in vents:
		var kind: String = v["kind"]
		var f: float = v["open_fraction"]
		var w: float = float(v["width_m"]) * f
		var hv: float = v["height_m"]
		if kind == "eave":
			has_eave = true
			eave += w * hv
		elif kind == "gable":
			has_gable = true
			gable += w * hv
		elif _is_wall_opening(kind):
			if kind == "window" and f < 0.5 and not v["broken_by_heat"]:
				_glass.append(v)
			var y0: float = minf(v["sill_y"], room_height_m - 0.05)
			var y1: float = minf(y0 + hv, room_height_m)
			var a: float = w * (y1 - y0)
			if a > 0.001:
				_open_w.append(w)
				_open_y0.append(y0)
				_open_y1.append(y1)
				_open_area += a
				_open_asqrth += a * sqrt(y1 - y0)
				_open_bot += a * y0
				_open_top += a * y1
	if _open_area > 0.0:
		_open_bot /= _open_area
		_open_top /= _open_area
	_eave_m2 = eave if has_eave else 0.28
	_gable_m2 = gable if has_gable else 0.16


## Roof area from both register_roof_ventilation() and any "roof_vent" entries.
func _roof_area() -> float:
	var a: float = roof_vent_area_m2
	for v: Dictionary in vents:
		if v["kind"] == "roof_vent":
			a += float(v["width_m"]) * float(v["height_m"]) * float(v["open_fraction"])
	return a


## Hydrostatic gradient (Pa/m) across an opening whose top is y1: full strength once the hot layer covers the top. It
## starts a little earlier, because the ceiling jet spills out before a settled layer has formed.
func _stack_gradient(y1: float, rho_u: float) -> float:
	var immersed: float = clampf((y1 + 0.4 - layer_interface_y) / 0.4, 0.0, 1.0)
	var rho_l: float = GAS_K / (temp_lower_c + KELVIN)
	var drho: float = maxf(RHO_A - lerpf(rho_l, rho_u, immersed), 0.0)
	return maxf(drho * G, 0.05)


# ---------------------------------------------------------------- stepping

## Advances the model by dt seconds (at most 1 s per call), in substeps of at most 25 ms.
func step(dt: float) -> Dictionary:
	var old_stage: String = stage_name
	if is_finite(dt) and dt > 0.0:
		dt = minf(dt, MAX_DT)
		_run_auto_water(dt)
		if _vents_dirty:
			_rebuild_vents()
		_water_rate = _water_kg / dt
		_water_kg = 0.0
		var roof: float = _roof_area()
		var n: int = maxi(ceili(dt / SUBSTEP - 0.0001), 1)
		var h: float = dt / float(n)
		for i: int in n:
			if _vents_dirty:
				_rebuild_vents()
			_substep(h, roof)
			_step_attic(h, roof)
			_step_glass(h)
		_update_stage(dt)
	# Events raised between steps, such as a backdraft started by open_vent(), are reported by the next step.
	var events: Dictionary = {
		"auto_broken_vents": _ev_broken,
		"stage": stage_name,
		"stage_changed": stage_name != old_stage,
		"flashover_started": _ev_flashover,
		"backdraft_started": _ev_bd_start,
		"backdraft_detonated": _ev_bd_blast,
		"backdraft_peak_pa": backdraft_peak_pa,
	}
	_clear_events()
	return events


func _clear_events() -> void:
	_ev_broken = []
	_ev_flashover = false
	_ev_bd_start = false
	_ev_bd_blast = false


func _run_auto_water(dt: float) -> void:
	if _auto_water_left <= 0.0:
		return
	if _auto_water_delay > 0.0:
		_auto_water_delay -= dt
		return
	_auto_water_left -= dt
	apply_water(150.0, 125.0, dt)


## One substep. Every balance has the form dx/dt = S - L x and is advanced as x = (x + h S) / (1 + h L), which stays
## positive and bounded for any h.
func _substep(h: float, roof: float) -> void:
	sim_time += h
	_since_open += h
	_since_water += h
	_recent_open_m2 /= 1.0 + h * 0.5
	var area: float = floor_area_m2
	var hz: float = room_height_m
	var tu: float = temp_upper_c
	var tuk: float = tu + KELVIN
	var rho_u: float = GAS_K / tuk
	var zi: float = layer_interface_y
	var vu: float = area * (hz - zi)
	var mu: float = maxf(rho_u * vu, 6.0)
	var mz: float = maxf(rho_u * vu + GAS_K / (temp_lower_c + KELVIN) * area * zi, 12.0)
	var x: float = o2_fraction
	var open_a: float = _open_area

	# --- backdraft clock ---
	_step_backdraft(h)
	var inrush: bool = _bd == Backdraft.INRUSH
	var blast: bool = _bd == Backdraft.DEFLAGRATION

	# --- pressure: expansion, breathing, fan, blast ---
	var dyn: float = clampf(0.0045 * (hrr_kw - _q_loss - water_cooling_kw), -18.0, 35.0)
	dyn /= 1.0 + open_a / 0.15 + roof / 0.35
	_p_dyn = (_p_dyn + h / 0.3 * dyn) / (1.0 + h / 0.3)
	var contained: float = (1.0 - smoothstep(0.25, 1.2, open_a)) * (1.0 - smoothstep(0.2, 0.8, roof))
	puff_amp_pa = 18.0 * (1.0 - smoothstep(0.105, 0.145, x)) * smoothstep(320.0, 480.0, tu) * contained
	var p_puff: float = 0.0
	if puff_amp_pa > 0.5:
		puff_hz = clampf(0.35 + 0.5 * clampf((tu - 340.0) / 340.0, 0.0, 1.0) * sqrt(80.0 / maxf(area * hz, 30.0)), 0.35, 0.85)
		puff_phase = fposmod(puff_phase + TAU * puff_hz * h, TAU)
		p_puff = puff_amp_pa * (sin(puff_phase) + 0.25 * sin(2.0 * puff_phase + 0.4))
	else:
		puff_hz = 0.0
	var p_steady: float = _p_dyn + _ppv_pa / (1.0 + open_a)
	var p_flow: float = p_steady + p_puff
	pressure_pa = p_flow + _p_blast
	if inrush:
		pressure_pa = -22.0 * sin(PI * clampf(backdraft_timer / maxf(backdraft_inrush_sec, 0.1), 0.0, 1.0)) - 4.0

	# --- neutral plane (Rockett), lifted by roof openings, sunk when the box is sealed ---
	var np: float = maxf(0.18 * hz, 0.85 * zi)
	if open_a > 0.02:
		var r_np: float = 1.0 / (1.0 + pow(tuk / (AMBIENT_C + KELVIN), 0.3333))
		np = lerpf(np, _open_bot + r_np * (_open_top - _open_bot), clampf(open_a / 0.25, 0.0, 1.0))
	np += 0.55 * hz * roof / (roof + open_a + 0.25) - 0.022 * p_steady
	np = clampf(np, 0.12 * hz, 0.92 * hz)
	neutral_plane_y = (neutral_plane_y + h / 0.6 * np) / (1.0 + h / 0.6)

	# --- wall openings: exact integral of a linear pressure profile above and below the zero-pressure plane ---
	var m_out: float = 0.0
	var m_in: float = 0.0
	var v_out: float = 0.0
	var v_in: float = 0.0
	for i: int in _open_w.size():
		var y0: float = _open_y0[i]
		var y1: float = _open_y1[i]
		var grad: float = _stack_gradient(y1, rho_u)
		var yz: float = neutral_plane_y - p_flow / grad
		if y1 > yz:
			var ho: float = y1 - maxf(y0, yz)
			var vb: float = CD * sqrt(2.0 * grad * maxf(y0 - yz, 0.0) / rho_u)
			var vt: float = CD * sqrt(2.0 * grad * (y1 - yz) / rho_u)
			m_out += rho_u * _open_w[i] * ho * 0.6667 * (vt * vt + vt * vb + vb * vb) / (vt + vb + 0.0001)
			v_out = maxf(v_out, vt)
		if y0 < yz:
			var hi: float = minf(y1, yz) - y0
			var wt: float = CD * sqrt(2.0 * grad * maxf(yz - y1, 0.0) / RHO_A)
			var wb: float = CD * sqrt(2.0 * grad * (yz - y0) / RHO_A)
			m_in += RHO_A * _open_w[i] * hi * 0.6667 * (wb * wb + wb * wt + wt * wt) / (wb + wt + 0.0001)
			v_in = maxf(v_in, wb)

	# --- envelope cracks: half the leakage near the ceiling, half near the floor ---
	var g_leak: float = _stack_gradient(hz, rho_u)
	var z_leak: float = neutral_plane_y - p_flow / g_leak
	var p_hi: float = g_leak * (0.9 * hz - z_leak)
	var p_lo: float = g_leak * (0.05 - z_leak)
	for p_c: float in [p_hi, p_lo]:
		if p_c >= 0.0:
			var v1: float = CD_CRACK * sqrt(2.0 * p_c / rho_u)
			m_out += 0.5 * LEAK_M2 * rho_u * v1
			if open_a < 0.1:
				v_out = maxf(v_out, v1)
		else:
			var v2: float = CD_CRACK * sqrt(-2.0 * p_c / RHO_A)
			m_in += 0.5 * LEAK_M2 * RHO_A * v2
			if open_a < 0.1:
				v_in = maxf(v_in, v2)
	if _ppv_flow > 0.0:
		var fan: float = RHO_A * _ppv_flow * open_a / (open_a + 0.6)
		m_in += fan
		m_out += fan * rho_u / RHO_A

	# --- ceiling: concealed leakage into the attic, plus the stack through a roof cut ---
	var grad_up: float = maxf((RHO_A - rho_u) * G, 0.0)
	var p_ceiling: float = maxf(grad_up * (hz - neutral_plane_y) + p_flow - 0.5 * attic_pressure_pa, 0.0)
	var m_attic: float = CD * (CEILING_LEAK_M2 + ceiling_open_m2) * sqrt(2.0 * rho_u * p_ceiling)
	var m_roof: float = 0.0
	var m_exch: float = 0.0
	if roof > 0.0:
		var share: float = open_a / (open_a + 0.6 * roof)
		var p_stack: float = grad_up * maxf(hz + 0.7 * attic_height_m - neutral_plane_y, 0.2)
		# CAL: with no make-up opening below, hot gas leaves and cold air drops through the same hole at 55% efficiency.
		m_roof = CD * 0.85 * roof * sqrt(2.0 * rho_u * p_stack) * (0.55 + 0.45 * share)
		m_exch = m_roof * (1.0 - share)
	if inrush:
		v_in = _inrush_speed()
		v_out = 0.15
		m_in = 0.5 * RHO_A * _bd_area * v_in
		m_out = 0.05
		m_attic *= 0.2
	elif blast:
		v_out = lerpf(14.0, 22.0, _bd_strength) * clampf(1.15 - backdraft_timer / BLAST_SEC, 0.3, 1.0)
		v_in = 0.0
		m_in = 0.0
		m_out = mu * 0.5
	var m_fresh: float = m_in + m_exch
	var out_rate: float = (m_out + m_attic + m_roof) / mu

	# --- combustion ---
	var fp_target: float = clampf((open_a + 0.5 * roof) / 0.8, 0.0, 1.0) if not inrush else 0.0
	var fp_rate: float = h / (16.0 if fp_target > _flow_path else 1.0)
	_flow_path = (_flow_path + fp_rate * fp_target) / (1.0 + fp_rate)
	# The fire seat draws on the incoming air as well as on the vitiated room gas; steam dilutes both.
	var x_seat: float = x + (O2_AMBIENT - x) * _flow_path * m_fresh / (m_fresh + 0.8)
	var chi: float = smoothstep(O2_LOL, O2_CRIT, x_seat * (1.0 - 0.75 * steam_fraction))
	var chi_room: float = smoothstep(O2_LOL, O2_CRIT, x)
	hrr_vent_max_kw = minf(KAWAGOE * (LEAK_ASQRTH + _open_asqrth + 0.72 * roof * sqrt(maxf(hz - neutral_plane_y, 0.4))), 16000.0)
	var wet: float = maxf(wetness, _grid_wet)
	var fuel: float = minf(fuel_remaining, _grid_fuel)
	var target: float = 0.0
	if burning:
		_burn_time += h * spread_rate * (0.15 + 0.85 * chi)
		var demand: float = 55.0 + ALPHA_ROOM * _burn_time * _burn_time + 180.0 * maxf(_grid_intensity, 0.0)
		demand = minf(demand, ROOM_CAP_KW * clampf(fuel * 4.0, 0.0, 1.0)) * (1.0 - 0.85 * wet)
		var stored_air_kw: float = mz * maxf(x - O2_LOL, 0.0) * O2_KJ / 14.0 * chi
		# An opening only feeds the fire once its air current has reached the seat.
		var fed_kw: float = lerpf(KAWAGOE * LEAK_ASQRTH, hrr_vent_max_kw, _flow_path)
		target = minf(demand * chi, fed_kw * (0.35 + 0.65 * chi) + stored_air_kw)
		target = minf(target, (m_fresh * (O2_AMBIENT - x) + mz * maxf(x - O2_FLOOR, 0.0)) * O2_KJ)
		target += minf(85.0, demand) * smoothstep(O2_FLOOR, 0.11, x) * (1.0 - wet)
		if inrush:
			target = minf(target, 120.0)
	var lag: float = h / (1.2 if target > hrr_kw else 0.6)
	hrr_kw = (hrr_kw + lag * target) / (1.0 + lag)
	var q_blast: float = 0.0
	if blast:
		# CAL: 18% of the blast energy is released inside the room, the rest in the fireball outside.
		q_blast = 0.18 * _bd_burn_kg * HC_ROOM / BLAST_SEC
		hrr_kw = minf(maxf(hrr_kw, q_blast), 14000.0)
		q_blast = maxf(q_blast - hrr_kw, 0.0)

	# --- species ---
	o2_fraction = clampf((x + h / mz * (m_fresh * O2_AMBIENT - hrr_kw / O2_KJ)) / (1.0 + h / mz * m_fresh), O2_FLOOR, O2_AMBIENT)
	var heat_f: float = pow(clampf((tu - 210.0) / 400.0, 0.0, 2.0), 1.35)
	# Stage 1: a hot surface gives off fuel vapour at the same rate law whether or not anything burns on it yet.
	var heat_s: float = pyrolysis * pow(clampf((surface_temp_c - 210.0) / 400.0, 0.0, 2.0), 1.35)
	var gen: float = 0.011 * area * fuel * (1.0 - 0.9 * wet) * maxf(heat_f if burning else 0.0, heat_s)
	var burn: float = hrr_kw / HC_ROOM
	fuel_remaining = maxf(fuel_remaining - h * maxf(gen, burn) / (FUEL_LOAD_KG_M2 * area), 0.0)
	var use_stored: float = minf(_flow_path * chi / 5.5, burn / maxf(fuel_pyrolyzate_kg, 0.05))
	if blast:
		use_stored = 1.05 / BLAST_SEC            # exp(-1.05) leaves 35%
		gen = 0.0
	pyrolysis_kgs = gen
	# CAL: unburned vapour collects at the ceiling, so a roof cut drains it twice as fast as the layer average.
	var pyr_loss: float = use_stored + (0.0 if blast else out_rate + m_roof / mu)
	fuel_pyrolyzate_kg = minf((fuel_pyrolyzate_kg + h * maxf(gen - burn, 0.0)) / (1.0 + h * pyr_loss), 45.0)
	# Spray and condensing steam both wash soot out of the gas.
	var soot_gen: float = (0.085 + 0.175 * (1.0 - chi_room)) * gen + 0.012 * burn
	soot_mass_kg = minf((soot_mass_kg + h * soot_gen) / (1.0 + h * (out_rate + 0.06 * _water_rate + 0.8 * steam_fraction)), 8.0)
	var wood_target: float = 0.06 + 0.22 * smoothstep(300.0, 700.0, wall_temp_c)
	wood_smoke_ratio += (wood_target - wood_smoke_ratio) * h / (h + 6.0)

	# --- water ---
	var q_gas: float = 0.0
	var q_wall: float = 0.0
	if _water_rate > 0.0:
		_since_water = 0.0
		var full: float = 0.9 * _water_rate * H_VAP * _water_atomize
		q_gas = 0.75 * full * (0.14 + 0.34 * smoothstep(120.0, 520.0, tu)) * clampf((tu - 80.0) / 40.0, 0.0, 1.0)
		q_wall = 0.25 * full * 0.48 * clampf((wall_temp_c - 100.0) / 60.0, 0.0, 1.0)
		wetness = minf(wetness + h * 1.05 * _water_rate / area, 1.0)
		_burn_time /= 1.0 + h * 2.0 * _water_rate / area
	else:
		wetness = maxf(wetness - h * 0.004 * smoothstep(120.0, 400.0, tu), 0.0)
	# Soaked surfaces keep steaming, at about 1 g/(m2 s), until they cool.
	q_wall += 3.0 * 2.5 * area * wetness * clampf((wall_temp_c - 100.0) / 60.0, 0.0, 1.0)
	water_cooling_kw = q_gas + q_wall
	# 1700:1 at 100 C, more in hotter gas.
	var steam_in: float = 1.7 * water_cooling_kw / H_VAP * maxf(tuk / 373.15, 1.0) / (0.32 * vu + 6.0)
	steam_fraction = clampf((steam_fraction + h * steam_in) / (1.0 + h * (steam_in + 0.5 * out_rate + 0.06)), 0.0, 1.0)

	# --- energy ---
	var qc: float = 0.7 * hrr_kw
	var m_plume: float = 0.071 * pow(qc, 0.3333) * pow(maxf(zi - FIRE_BASE_M, 0.02), 1.6667) if qc > 0.0 else 0.0
	var skin: float = area + 4.0 * sqrt(area) * (hz - zi)
	# Radiation raises the exchange with the walls, and the walls' loss to the structure behind them, once very hot.
	var ha: float = 0.024 * skin * (1.0 + 5.0 * smoothstep(550.0, 950.0, tu))
	var cu: float = mu * CP
	var mix: float = (maxf(m_plume, 0.7 * m_in) + m_exch) * CP
	if inrush:
		mix = 0.15 * m_in * CP                   # the current runs under the hot layer and barely mixes until it ignites
	temp_upper_c = clampf((tu + h / cu * (qc + q_blast - q_gas + mix * temp_lower_c + ha * wall_temp_c)) / (1.0 + h / cu * (mix + ha)), AMBIENT_C, 1150.0)
	# CAL: 1.8 kJ/(m2 K) is the gypsum depth heated in some 20 s.
	var cw: float = 1.8 * skin
	var hd: float = skin * (0.003 + 0.16 * smoothstep(550.0, 900.0, wall_temp_c))
	wall_temp_c = clampf((wall_temp_c + h / cw * (0.22 * hrr_kw - q_wall + ha * tu + hd * AMBIENT_C)) / (1.0 + h / cw * (ha + hd)), AMBIENT_C, 1100.0)
	var cl: float = maxf(mz - mu, 12.0) * CP
	var hm: float = 0.01 * area
	var lo_in: float = (m_in + m_exch) * CP
	temp_lower_c = clampf((temp_lower_c + h / cl * (0.08 * hrr_kw - 0.1 * q_gas + hm * tu + lo_in * AMBIENT_C)) / (1.0 + h / cl * (hm + lo_in)), AMBIENT_C, 520.0)
	temp_lower_c = minf(temp_lower_c, temp_upper_c)
	_q_loss = ha * (tu - wall_temp_c) + mix * (tu - temp_lower_c)
	_step_surface(h, tuk, wet)

	# --- smoke layer depth ---
	var ra: float = rho_u * area / lerpf(FILL_SCALE, 1.0, smoothstep(100.0, 350.0, tu))
	var rise: float = m_out + m_attic + m_roof - m_exch
	if blast:
		rise = 0.0
	# CAL: in a closed hot room, smoke cools on the walls, sinks and banks down below the base of the fire.
	var sink: float = 0.15 * contained * smoothstep(250.0, 500.0, tu)
	layer_interface_y = clampf((zi + h / ra * rise) / (1.0 + h * (m_plume / ra / maxf(zi, 0.05) + sink)), 0.05 * hz, 0.97 * hz)

	upper_mass_kg = GAS_K / (temp_upper_c + KELVIN) * area * (hz - layer_interface_y)
	fuel_mass_fraction = fuel_pyrolyzate_kg / maxf(upper_mass_kg, 8.0)
	exhaust_velocity_mps = v_out
	intake_velocity_mps = v_in
	_step_gas_flame(h, blast)

	# --- flashover: hot, flaming, and fed by an opening. A closed room burning off its last air does not count. ---
	if not flashover_active:
		if temp_upper_c >= FLASHOVER_C and hrr_kw >= 1000.0 and _flow_path * hrr_vent_max_kw > 900.0:
			flashover_active = true
			_ev_flashover = true
	elif temp_upper_c < 480.0 or hrr_kw < 400.0:
		flashover_active = false


## Heat balance of the exposed fuel surfaces: radiation from the smoke layer and the flames plus convection, against
## re-radiation and water. Radiation is linearised about the present state, which keeps the implicit step stable.
func _step_surface(h: float, tuk: float, wet: float) -> void:
	var tsk: float = surface_temp_c + KELVIN
	var sooty: float = 1.0 - exp(-900.0 * soot_mass_kg / maxf(floor_area_m2 * (room_height_m - layer_interface_y), 4.0))
	var eps: float = 0.25 + 0.65 * sooty         # clear hot gas radiates weakly, thick smoke almost like a black body
	var h_rad: float = eps * SIGMA_KW * (tuk * tuk + tsk * tsk) * (tuk + tsk)
	var h_conv: float = 0.015
	# Radiant third of the fire, spread over floor, walls and ceiling
	var q_flame: float = 0.35 * hrr_kw / (2.0 * floor_area_m2 + 4.0 * sqrt(floor_area_m2) * room_height_m)
	surface_flux_kwm2 = eps * SIGMA_KW * tuk * tuk * tuk * tuk + h_conv * maxf(tuk - tsk, 0.0) + q_flame
	var h_back: float = 0.006                    # into the solid behind the face
	var h_wet: float = 0.30 * wet                # a wet face is held near the boiling point
	var k: float = h / SURFACE_KJ_M2K
	surface_temp_c = clampf((surface_temp_c + k * (q_flame + (h_rad + h_conv) * (tuk - KELVIN) + h_back * AMBIENT_C + h_wet * minf(surface_temp_c, 90.0)))
		/ (1.0 + k * (h_rad + h_conv + h_back + h_wet)), AMBIENT_C, 1100.0)
	pyrolysis = smoothstep(PYROLYSIS_ONSET_C, PYROLYSIS_FULL_C, surface_temp_c) * clampf(4.0 * minf(fuel_remaining, _grid_fuel), 0.0, 1.0) * (1.0 - wet)


## Stage 2: the vapour burns. Inside, the layer needs heat, fuel and oxygen together. At an opening the last is outdoors,
## so smoke too short of air to burn in the room can still light as it leaves. The heat of both is part of hrr_kw already.
func _step_gas_flame(h: float, blast: bool) -> void:
	var hot: bool = temp_upper_c >= GAS_IGNITION_C
	if not gas_ignited:
		gas_ignited = hot and fuel_mass_fraction >= GAS_LFL_YF and o2_fraction >= GAS_MIN_O2 and hrr_kw > 50.0
	elif temp_upper_c < GAS_OUT_C or fuel_mass_fraction < GAS_OUT_YF or o2_fraction < GAS_OUT_O2 or steam_fraction > 0.45:
		gas_ignited = false
	var heat: float = smoothstep(GAS_OUT_C, GAS_FULL_C, temp_upper_c)
	var dry: float = 1.0 - smoothstep(0.10, 0.45, steam_fraction)
	var want: float = heat * smoothstep(O2_LOL, 0.135, o2_fraction) * dry if gas_ignited else 0.0
	if flashover_active:
		want = maxf(want, heat * dry)            # every surface feeds flame now
	if blast:
		want = 1.0
	elif _bd == Backdraft.INRUSH:
		want = 0.0
	rollover = (rollover + h / 0.5 * want) / (1.0 + h / 0.5)
	var vented: float = smoothstep(0.1, 0.6, _open_area) * clampf(exhaust_velocity_mps / 2.0, 0.0, 1.0)
	var rich: float = smoothstep(GAS_OUT_YF, GAS_LFL_YF, fuel_mass_fraction)
	var out: float = smoothstep(GAS_IGNITION_C, GAS_FULL_C, temp_upper_c) * maxf(rich, rollover) * vented * dry
	lintel_flame = (lintel_flame + h / 0.4 * (0.0 if _bd == Backdraft.INRUSH else out)) / (1.0 + h / 0.4)


## "NONE", "OFF_GASSING" (surfaces smoke, nothing overhead burns) or "GAS_IGNITION" (the smoke itself burns).
func get_ignition_stage() -> String:
	if rollover > 0.05 or lintel_flame > 0.05:
		return "GAS_IGNITION"
	return "OFF_GASSING" if pyrolysis > 0.02 else "NONE"


func _step_attic(h: float, roof: float) -> void:
	var area: float = floor_area_m2
	var ta: float = attic_temp_c
	var rho: float = GAS_K / (ta + KELVIN)
	var m: float = maxf(rho * area * attic_height_m * 0.5, 6.0)   # half: the roof slopes to the eaves
	var rho_u: float = GAS_K / (temp_upper_c + KELVIN)
	var p_ceiling: float = maxf((RHO_A - rho_u) * G * (room_height_m - neutral_plane_y) + pressure_pa, 0.0)
	p_ceiling = minf(p_ceiling, 120.0)
	var p_net: float = maxf(p_ceiling - 0.5 * attic_pressure_pa, 0.0)
	var m_ra: float = CD * (CEILING_LEAK_M2 + ceiling_open_m2 + 0.85 * roof) * sqrt(2.0 * rho_u * p_net)
	if _bd == Backdraft.INRUSH:
		m_ra *= 0.2

	if not attic_burning and ta > 260.0:
		attic_burning = true
	var target: float = 0.0
	if attic_burning:
		_attic_time += h * spread_rate
		var limit: float = KAWAGOE * (_eave_m2 * 0.387 + _gable_m2 * 0.707 + 0.72 * roof * sqrt(0.5 * attic_height_m))
		target = minf(120.0 + ALPHA_ATTIC * _attic_time * _attic_time, minf(limit, ATTIC_CAP_KW))
		target *= 1.0 - 0.85 * maxf(wetness, _grid_wet)
	attic_hrr_kw = (attic_hrr_kw + h * target) / (1.0 + h)

	# Stack and expansion pressure, plus part of the room's own push, all relieved by a roof cut.
	var relief: float = 1.0 / (1.0 + roof / 0.35)
	attic_pressure_pa = (0.55 * (RHO_A - rho) * G * attic_height_m + clampf(0.0045 * attic_hrr_kw, 0.0, 8.0) + 0.10 * p_ceiling) * relief
	eave_push_velocity_mps = CD * sqrt(2.0 * attic_pressure_pa / rho)
	var m_ex: float = rho * (_eave_m2 + _gable_m2) * 0.6 * eave_push_velocity_mps
	m_ex += rho * roof * CD * sqrt(2.0 * (RHO_A - rho) * G * attic_height_m / rho)

	var c: float = m * CP
	var hl: float = 0.013 * area
	var k_in: float = m_ra * CP
	var k_ex: float = maxf(m_ex - m_ra, 0.0) * CP
	attic_temp_c = clampf((ta + h / c * (0.8 * attic_hrr_kw + k_in * temp_upper_c + (k_ex + hl) * AMBIENT_C)) / (1.0 + h / c * (k_in + k_ex + hl)), AMBIENT_C, 1100.0)

	# CAL: rafters, sheathing and paper give off tar from about 120 C; drywall and insulation filter 45% of room soot.
	var wood: float = 0.15 * 0.036 * area * pow(clampf((ta - 120.0) / 300.0, 0.0, 2.0), 1.35) * (1.0 - 0.9 * wetness)
	wood += 0.03 * attic_hrr_kw / 17200.0
	var synth: float = 0.55 * m_ra * soot_mass_kg / maxf(upper_mass_kg, 8.0)
	var room_wood: float = synth * wood_smoke_ratio
	var total: float = attic_soot_kg + h * (wood + synth)
	if total > 0.0005:
		attic_wood_ratio = clampf((attic_soot_kg * attic_wood_ratio + h * (wood + room_wood)) / total, 0.0, 1.0)
	attic_soot_kg = minf(total / (1.0 + h * (m_ex / m + 0.06 * _water_rate)), 8.0)
	attic_smoke_density = 1.0 - exp(-4400.0 * attic_soot_kg / (area * attic_height_m) / 14.0)


## Pagni-Joshi: a pane fails when its heated centre is 75-98 C hotter than the edge shaded by the frame.
func _step_glass(h: float) -> void:
	var worst: float = 0.0
	if _glass.is_empty():
		thermal_glass_stress = 0.0
		return
	var hot: bool = temp_upper_c >= GLASS_ONSET_C
	var blast: bool = _p_blast >= GLASS_BLAST_PA
	var tk: float = temp_upper_c + KELVIN
	# CAL: half of the black-body flux reaches the pane through the cooler, sooty boundary layer.
	var rate: float = 0.86 * (0.012 * (temp_upper_c - AMBIENT_C) + 0.45 * SIGMA_KW * tk * tk * tk * tk) / 8.4
	var failed: Array[Dictionary] = []
	for v: Dictionary in _glass:
		var s: float = v["glass_stress"]
		if hot:
			s += h * rate / float(v["glass_limit_c"])
		else:
			s /= 1.0 + h * 0.03
		v["glass_stress"] = s
		worst = maxf(worst, s)
		if s >= 1.0 or blast:
			failed.append(v)
	thermal_glass_stress = minf(worst, 1.0)
	for v: Dictionary in failed:
		v["glass_stress"] = 1.0
		v["broken_by_heat"] = true
		_ev_broken.append(v["id"])
		open_vent(v["id"], 1.0)


# ---------------------------------------------------------------- backdraft

## True while a sudden opening of 1.2 m2 or more would set off a backdraft.
func is_backdraft_primed() -> bool:
	return (
		o2_fraction < BD_O2
		and fuel_mass_fraction >= BD_YF
		and temp_upper_c >= BD_TEMP_C
		and _roof_area() < BD_ROOF_M2
		and not flashover_active
		and _open_area - _recent_open_m2 < BD_PRIOR_M2
	)


func _check_backdraft() -> void:
	_rebuild_vents()
	if _bd != Backdraft.NONE or _recent_open_m2 < BD_OPENING_M2 or not burning or not is_backdraft_primed():
		return
	_bd_area = maxf(_open_area, BD_OPENING_M2)
	_bd_strength = clampf((fuel_mass_fraction - BD_YF) / 0.14, 0.0, 1.0)
	_set_backdraft(Backdraft.INRUSH)
	backdraft_inrush_sec = clampf(sqrt(floor_area_m2 * 1.2) / _inrush_speed(), 1.5, 2.6)
	backdraft_peak_pa = lerpf(4000.0, 8500.0, _bd_strength)
	_ev_bd_start = true


## Fleischmann gravity current, v = 0.38 sqrt(g' H). CAL: doubled for the suction of the cooling, contracting room gas.
func _inrush_speed() -> float:
	var g_red: float = G * (1.0 - GAS_K / (temp_upper_c + KELVIN) / RHO_A)
	return clampf(2.1 * 0.38 * sqrt(maxf(g_red, 0.1) * maxf(_open_top - _open_bot, 0.5)), 2.2, 3.6)


func _set_backdraft(s: int) -> void:
	_bd = s
	backdraft_stage = BACKDRAFT_NAMES[s]
	backdraft_timer = 0.0
	_p_blast = 0.0


func _step_backdraft(h: float) -> void:
	if _bd == Backdraft.NONE:
		return
	backdraft_timer += h
	match _bd:
		Backdraft.INRUSH:
			if backdraft_timer >= backdraft_inrush_sec:
				_set_backdraft(Backdraft.DEFLAGRATION)
				_bd_burn_kg = 0.65 * fuel_pyrolyzate_kg
				_ev_bd_blast = true
		Backdraft.DEFLAGRATION:
			var s: float = clampf(backdraft_timer / BLAST_SEC, 0.0, 1.0)
			var w: float = sin(PI * s)
			_p_blast = backdraft_peak_pa * w * w * exp(-1.8 * s) / BLAST_SHAPE_PEAK
			if s >= 1.0:
				_set_backdraft(Backdraft.POST_FLASHOVER)
				_flow_path = 1.0
				hrr_kw = minf(hrr_kw, hrr_vent_max_kw)
				_burn_time = maxf(_burn_time, 55.0)
		Backdraft.POST_FLASHOVER:
			if temp_upper_c < 250.0:
				_set_backdraft(Backdraft.NONE)


# ---------------------------------------------------------------- stage and read-out

func _update_stage(dt: float) -> void:
	_stage_hold += dt
	var s: String = _classify()
	# A short dwell stops flicker at a threshold. Backdraft phases switch at once.
	if s != stage_name and (_stage_hold >= 0.4 or _bd == Backdraft.INRUSH or _bd == Backdraft.DEFLAGRATION):
		stage_name = s
		_stage_hold = 0.0


func _classify() -> String:
	if _bd == Backdraft.INRUSH:
		return "BACKDRAFT_INRUSH"
	if _bd == Backdraft.DEFLAGRATION:
		return "BACKDRAFT_BLAST"
	if wetness > 0.5 and hrr_kw < 250.0 and temp_upper_c < 300.0 and _since_water > 1.5:
		return "KNOCKDOWN"
	if _since_water < 4.0 and steam_fraction >= 0.35:
		return "WATER_STEAM_SHIFT"
	if flashover_active:
		return "FLASHOVER"
	if o2_fraction < 0.140 and temp_upper_c >= 340.0 and _open_area < BD_OPENING_M2 and roof_vent_area_m2 < BD_ROOF_M2:
		return "VENT_LIMITED_PUMPING"
	if temp_upper_c >= 340.0 and (_since_open < 16.0 or hrr_kw > 1500.0) and _open_area > 0.4:
		return "RAPID_GROWTH"
	if attic_temp_c >= 195.0 and eave_push_velocity_mps >= 1.0:
		return "ATTIC_PUSH"
	if temp_upper_c < 160.0 and hrr_kw < 250.0:
		return "INCIPIENT"
	return "GROWTH"


const READS: Dictionary = {
	"INCIPIENT": "Light wispy white smoke, slow and laminar. Small fire, early stage.",
	"GROWTH": "Grey smoke thickening and rising with heat. Growing fire, still has air.",
	"ATTIC_PUSH": "Brown smoke pushing from eaves and gables. Fire is in the attic, structural wood is heating.",
	"VENT_LIMITED_PUMPING": "Dense black smoke puffing in and out of cracks. Starved for air. Do not open up without water and a roof vent.",
	"RAPID_GROWTH": "Air is feeding the fire. Black smoke speeding up, flashover is close.",
	"FLASHOVER": "Turbulent black smoke roaring out with fire behind it. Room has flashed over.",
	"BACKDRAFT_INRUSH": "Smoke is being sucked back in. Backdraft imminent, get clear of the opening.",
	"BACKDRAFT_BLAST": "Backdraft. Fireball out the opening, glass is going.",
	"WATER_STEAM_SHIFT": "Black smoke turning to slow white steam. Water is on the fire.",
	"KNOCKDOWN": "Light lazy steam, no push. Fire knocked down, start overhaul and check for extension.",
}


## Everything the smoke shaders, aperture emitters and size-up HUD read. Colours are linear-RGB Color values.
##   density 0..1 is for display; extinction_m is the spec's 0..7.5 per metre range for Beer-Lambert shaders
##   pulse_amp 0..1, pulse_wave -1..1 (negative = breathing in)
func get_vvdc_state() -> Dictionary:
	var vu: float = maxf(floor_area_m2 * (room_height_m - layer_interface_y), 4.0)
	var heat: float = smoothstep(200.0, 600.0, temp_upper_c)
	var sigma: float = lerpf(8700.0, 4400.0, wood_smoke_ratio) * soot_mass_kg / vu
	# True extinction reaches tens per metre, which every shader would draw as a solid: compress it to 0..7.5.
	var sigma_vis: float = 7.5 * (1.0 - exp(-sigma / 14.0))
	var steam_mix: float = smoothstep(0.10, 0.60, steam_fraction)
	sigma_vis = lerpf(sigma_vis, 2.4, steam_mix)
	var fill: float = clampf((room_height_m - layer_interface_y) / (room_height_m - 0.45), 0.0, 1.0)
	var presence: float = clampf((temp_upper_c - AMBIENT_C) / 15.0, 0.0, 1.0)
	var volume: float = presence * clampf(0.12 + 1.1 * fill * (0.25 + 0.75 * smoothstep(60.0, 420.0, temp_upper_c)), 0.0, 1.0)

	var dark: float = 1.0 - exp(-sigma / 7.0)
	var color: Color = Color(0.82, 0.85, 0.88).lerp(Color(0.24, 0.24, 0.25), smoothstep(0.0, 0.55, dark))
	color = color.lerp(Color(0.046, 0.042, 0.040), smoothstep(0.45, 0.95, dark))
	color = color.lerp(Color(0.16, 0.10, 0.06), 0.25 * wood_smoke_ratio * dark)
	# Pyrolyzate: whitish tan while it is thin, brown-black once the layer is rich in it
	color = color.lerp(Color(0.60, 0.51, 0.39), 0.60 * pyrolysis * (1.0 - smoothstep(0.35, 0.85, dark)))
	color = color.lerp(Color(0.062, 0.046, 0.034), 0.45 * pyrolysis * smoothstep(0.04, 0.16, fuel_mass_fraction))
	var steam_color: Color = Color(0.84, 0.87, 0.90)
	color = color.lerp(steam_color, steam_mix)

	var starved: float = 1.0 - smoothstep(0.115, 0.150, o2_fraction)
	var turb: float = 0.06 + 0.09 * exhaust_velocity_mps + 0.40 * heat + 0.15 * starved * heat
	turb = clampf(turb * (1.0 - 0.45 * steam_mix), 0.05, 1.0) if presence > 0.0 else 0.0
	if _bd == Backdraft.DEFLAGRATION:
		turb = 1.0

	var brown: Color = Color(0.43, 0.31, 0.21).lerp(Color(0.30, 0.20, 0.12), attic_smoke_density)
	var attic_color: Color = Color(0.06, 0.055, 0.05).lerp(brown, smoothstep(0.15, 0.75, attic_wood_ratio))
	attic_color = attic_color.lerp(steam_color, 0.8 * steam_mix)

	var progress: float = 0.0
	var fireball: float = 0.0
	match _bd:
		Backdraft.INRUSH:
			progress = clampf(backdraft_timer / maxf(backdraft_inrush_sec, 0.1), 0.0, 1.0)
		Backdraft.DEFLAGRATION:
			progress = clampf(backdraft_timer / BLAST_SEC, 0.0, 1.0)
			fireball = lerpf(7.0, 11.0, _bd_strength) * (1.0 - pow(1.0 - minf(progress / 0.6, 1.0), 2.0))
		Backdraft.POST_FLASHOVER:
			progress = 1.0
	var glow: float = clampf(hrr_kw / 3500.0, 0.0, 1.0) * smoothstep(250.0, 650.0, temp_upper_c) * (1.0 - 0.8 * steam_mix)
	if _bd == Backdraft.DEFLAGRATION:
		glow = 1.5
	var wave: float = 0.0
	if puff_hz > 0.0:
		wave = clampf((sin(puff_phase) + 0.25 * sin(2.0 * puff_phase + 0.4)) / 1.15, -1.0, 1.0) * puff_amp_pa / 18.0
	return {
		"stage": stage_name,
		"volume": volume,
		"velocity_mps": exhaust_velocity_mps,
		"density": clampf(sigma_vis / 7.5, 0.0, 1.0),
		"extinction_m": sigma_vis,
		"color_rgb": color,
		"turbulence": turb,
		"pulse_hz": puff_hz,
		"pulse_phase": puff_phase,
		"pulse_amp": puff_amp_pa / 18.0 if puff_hz > 0.0 else 0.0,
		"pulse_wave": wave,
		"steam_fraction": steam_fraction,
		"wood_ratio": wood_smoke_ratio,
		"neutral_plane_y": neutral_plane_y,
		"layer_interface_y": layer_interface_y,
		"temp_upper_c": temp_upper_c,
		"temp_lower_c": temp_lower_c,
		"o2_pct": o2_fraction * 100.0,
		"co_ppm": clampf(250000.0 * fuel_mass_fraction + 10000.0 * (O2_AMBIENT - o2_fraction), 0.0, 120000.0),
		"hrr_kw": hrr_kw,
		"hrr_vent_max_kw": hrr_vent_max_kw,
		"water_cooling_kw": water_cooling_kw,
		"fuel_mass_fraction": fuel_mass_fraction,
		"surface_temp_c": surface_temp_c,
		"surface_flux_kwm2": surface_flux_kwm2,
		"pyrolysis": pyrolysis,
		"pyrolysis_kgs": pyrolysis_kgs,
		"ignition_stage": get_ignition_stage(),
		"gas_ignited": gas_ignited,
		"rollover_intensity": rollover,
		"lintel_flame": lintel_flame,
		"pressure_pa": pressure_pa,
		"attic_temp_c": attic_temp_c,
		"attic_wood_ratio": attic_wood_ratio,
		"attic_pressure_pa": attic_pressure_pa,
		"attic_smoke_density": attic_smoke_density,
		"attic_color_rgb": attic_color,
		"eave_velocity_mps": eave_push_velocity_mps,
		"backdraft_primed": _bd == Backdraft.NONE and is_backdraft_primed(),
		"backdraft_stage": backdraft_stage,
		"backdraft_progress": progress,
		"fireball_radius_m": fireball,
		"intake_velocity_mps": intake_velocity_mps,
		"fire_glow_intensity": glow,
		"flashover_active": flashover_active,
		"chief_read_summary": READS[stage_name],
	}


# ---------------------------------------------------------------- presets

## Sets initial conditions for a named situation; the model then runs from there. Roof cuts and fans are cleared, wall
## openings are closed, and a default door, window, eaves and gable are added if the building has no door or window.
## With auto_stimulus, "door_open_flashover" opens the door at once and "water_steam_shift" runs a 150 GPM line for 6 s
## after a 1 s look at the black smoke. Pass false to open the door or flow water yourself.
func preset_scenario(scenario_name: String, auto_stimulus: bool = true) -> bool:
	if not scenario_name in ["incipient", "attic_eave_push", "vent_limited_pumping", "door_open_flashover", "pre_backdraft", "water_steam_shift"]:
		push_warning("FireZoneDynamics: unknown scenario '%s'" % scenario_name)
		return false
	var door: String = _first_vent("door")
	var window: String = _first_vent("window")
	if door == "":
		door = "preset_door"
		add_vent(door, "door", Vector3(0.0, 1.04, 2.5), Vector3.BACK, 0.91, 2.08, 0.0)
	if window == "":
		window = "preset_window"
		add_vent(window, "window", Vector3(3.0, 1.6, 0.0), Vector3.RIGHT, 1.1, 1.3, 0.95)
	reset()
	roof_vent_area_m2 = 0.0
	ceiling_open_m2 = 0.0
	set_ppv_airflow(0.0)
	set_grid_coupling(-1.0)
	for v: Dictionary in vents:
		if _is_wall_opening(v["kind"]) or v["kind"] == "roof_vent":
			v["open_fraction"] = 0.0
			v["broken_by_heat"] = false
	match scenario_name:
		"incipient":
			_vent_by_id[window]["open_fraction"] = 1.0
			ignite()
		"attic_eave_push":
			ignite(true)
			_stage_room(250.0, 190.0, 0.175, 0.01, 0.06, 1.4, 16.0, 500.0)
			_stage_attic(215.0, 0.05, 9.0, 0.85)
		"vent_limited_pumping":
			ignite()
			_stage_room(570.0, 520.0, 0.118, 0.13, 1.3, 0.25, 50.0, 150.0)
			_stage_attic(170.0, 0.10, 0.0, 0.8)
		"door_open_flashover":
			ignite()
			_stage_room(480.0, 430.0, 0.125, 0.11, 1.1, 0.35, 50.0, 200.0)
			_stage_attic(150.0, 0.08, 0.0, 0.8)
			if auto_stimulus:
				open_vent(door)
		"pre_backdraft":
			ignite()
			_stage_room(510.0, 480.0, 0.115, 0.19, 1.5, 0.2, 50.0, 110.0)
			_stage_attic(165.0, 0.10, 0.0, 0.8)
		"water_steam_shift":
			ignite()
			_vent_by_id[door]["open_fraction"] = 1.0
			_stage_room(680.0, 480.0, 0.135, 0.12, 0.9, 1.0, 55.0, 3800.0)
			_stage_attic(200.0, 0.10, 0.0, 0.8)
			_flow_path = 1.0
			flashover_active = true
			gas_ignited = true
			rollover = 1.0
			lintel_flame = 1.0
			if auto_stimulus:
				_auto_water_delay = 1.0
				_auto_water_left = 6.0
	_rebuild_vents()
	if open_area_m2() > 0.05:
		neutral_plane_y = _open_bot + 0.42 * (_open_top - _open_bot)
	# A 1 ms step fills in the flows, so the first frame already shows moving smoke.
	_substep(0.001, 0.0)
	_step_attic(0.001, 0.0)
	stage_name = _classify()
	return true


func open_area_m2() -> float:
	if _vents_dirty:
		_rebuild_vents()
	return _open_area


func _first_vent(kind: String) -> String:
	for v: Dictionary in vents:
		if v["kind"] == kind:
			return v["id"]
	return ""


func _stage_room(tu: float, tw: float, o2: float, yf: float, soot: float, zi: float, burn_s: float, hrr: float) -> void:
	temp_upper_c = tu
	wall_temp_c = tw
	surface_temp_c = tw                          # a room staged this hot has had time to heat its contents too
	temp_lower_c = minf(AMBIENT_C + 0.18 * (tu - AMBIENT_C), 200.0)
	o2_fraction = o2
	layer_interface_y = zi
	upper_mass_kg = GAS_K / (tu + KELVIN) * floor_area_m2 * (room_height_m - zi)
	fuel_mass_fraction = yf
	fuel_pyrolyzate_kg = yf * maxf(upper_mass_kg, 8.0)
	soot_mass_kg = soot * floor_area_m2 / 30.0
	wood_smoke_ratio = 0.06 + 0.22 * smoothstep(300.0, 700.0, tw)
	neutral_plane_y = maxf(0.18 * room_height_m, 0.85 * zi)
	_burn_time = burn_s
	hrr_kw = hrr


func _stage_attic(t: float, soot: float, burn_s: float, wood: float) -> void:
	attic_temp_c = t
	attic_soot_kg = soot * floor_area_m2 / 30.0
	attic_wood_ratio = wood
	_attic_time = burn_s
