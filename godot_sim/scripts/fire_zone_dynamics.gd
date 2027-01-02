class_name FireZoneDynamics
extends RefCounted
## V15S: real-time two-zone (ROOM + ATTIC) compartment fire model. Pure math: no nodes, no RNG, no clock.
##
## Spec: docs/V15S_NIST_READING_SMOKE_SPEC.md section 2. The structure follows NIST CFAST (SP 1026, TN 1889):
##   - Room pressure is solved, not assumed: every substep finds the floor pressure at which the volume leaving through all
##     openings, cracks, attic leaks and roof cuts equals the volume coming in plus thermal expansion and steam. The neutral
##     plane, both flow directions in a doorway and the lift from a roof cut all follow from that one balance.
##   - McCaffrey plume entrainment fills the layer, and the layer's depth is a volume balance.
##   - Walls conduct as h_k = sqrt(k rho c / t) until the heat is through, then k / delta (McCaffrey, Quintiere, Harkleroad).
##   - Kawagoe's limit, CFAST's lower oxygen limit, Gottuk's CO yields, Pagni-Joshi glass, Fleischmann's gravity current.
## Checked against 13 centre-burner tests in Steckler, Quintiere & Rinkinen, NBSIR 82-2520, and the MQH correlation.
##
## It is a training model, not a predictive one. Terms that are calibrated rather than derived are marked CAL below. The
## largest is GROWTH_TIME_SCALE: fire growth runs 7.5x faster than an NFPA "fast" fire so a scenario fits a game session.
## Wall heating runs on that same clock.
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
const O2_CRIT: float = 0.145                    # flaming starts to throttle below this
const O2_KJ: float = 1.1046 * 13100.0           # kJ released per kg of gas per unit O2 mole fraction
const HC_ROOM: float = 21500.0                  # kJ/kg
const AIR_KJ: float = 3000.0                    # kJ released per kg of air used up, whatever the fuel (Thornton)
const KW_PER_M3S: float = GAS_K * CP            # heat that makes gas swell by 1 m3/s at constant pressure
const KAWAGOE: float = 1500.0                   # kW / m^2.5
const SIGMA_KW: float = 5.67e-11                # kW/(m2 K4)
const H_VAP: float = 2613.0                     # kJ/kg, water at 15 C to steam at 100 C: 356 sensible + 2257 latent
const CP_STEAM: float = 2.0                     # kJ/(kg K), superheating that steam to the gas temperature
const STEAM_K: float = 1.61 * GAS_K             # steam density = GAS_K / 1.61 / T, which is 1700 times water at 100 C
const GPM_KGS: float = 0.06309

const SUBSTEP: float = 0.025
const MAX_DT: float = 1.0
const LEAK_M2: float = 0.045
const LEAK_ASQRTH: float = 0.045
const CEILING_LEAK_M2: float = 0.08
const P_MIN: float = -250.0                     # a building lets go of its weather stripping beyond about this
const P_MAX: float = 450.0
const GROWTH_TIME_SCALE: float = 7.5            # CAL: game-time compression of the t2 curve
# CAL: a closed room heats and cools GROWTH_TIME_SCALE too fast, so its gas would swell and shrink, and its pressure swing,
# by that much too. An open one is not affected: there the swelling comes from air that runs through.
const CLOSED_SWELL: float = 1.0 / GROWTH_TIME_SCALE
const ALPHA_ROOM: float = 0.0469 * GROWTH_TIME_SCALE * GROWTH_TIME_SCALE
const FILL_SCALE: float = 4.0                   # CAL: a young smoke layer fills faster to match; its steady depth is unchanged
const FIRE_BASE_M: float = 0.9                  # burning furniture stands off the floor
const FIRE_BASE_FULL_M: float = 0.15            # with the floor covering alight too
const RADIANT_FRACTION: float = 0.30            # CFAST default

# Heat loss to the walls. Lath and plaster on wood studs: k = 0.48 W/(m K), rho = 1440, c = 0.84, 19 mm.
const PLASTER_KRC: float = 0.58                 # kW2 s / (m4 K2). Gypsum board 0.18, ceramic fibre 0.01
const PLASTER_K_D: float = 0.025                # kW/(m2 K), once the heat is through
const WALL_SKIN_KJ: float = 0.50                # CAL: kJ/(m2 K) held by the skin itself
const WALL_CLOCK_MIN_S: float = 15.0
const WALL_MASS_KJ: float = 23.0 / GROWTH_TIME_SCALE    # kJ/(m2 K), all of the plaster: rho c x 19 mm, on that clock
const WALL_THROUGH_S: float = 225.0
const WALL_BACK_KW: float = 0.006               # from its back face into the stud space
const ALPHA_ATTIC: float = 0.0469 * GROWTH_TIME_SCALE * GROWTH_TIME_SCALE
const ROOM_CAP_KW: float = 7500.0
const ATTIC_CAP_KW: float = 4500.0
const FUEL_LOAD_KG_M2: float = 35.0

# Solid fuel does not burn: heat drives pyrolyzate out of it, and that gas burns once it is hot and finds oxygen.
const PYROLYSIS_ONSET_C: float = 280.0          # surface starts to char and give off visible smoke
const PYROLYSIS_FULL_C: float = 350.0
# CAL: wood (k rho c = 0.25) under 20 kW/m2 gains 300 K in about 44 s. GROWTH_TIME_SCALE makes that 6 s, so 20 * 6 / 300.
const SURFACE_KJ_M2K: float = 0.4
const LFL_YF: float = 0.055                     # lean limit, stoichiometric and rich limit of the smoke as a fuel
const STOICH_YF: float = 0.095
const UFL_YF: float = 0.28
const GAS_IGNITION_C: float = 500.0             # a smoke layer this hot lights and rolls over ...
const GAS_FULL_C: float = 590.0
const GAS_LFL_YF: float = LFL_YF                # ... if it is this rich in fuel ...
const GAS_MIN_O2: float = 0.126                 # ... and has this much oxygen. A room short of it is primed, not alight
const GAS_OUT_C: float = 450.0                  # once alight it holds on down to these
const GAS_OUT_YF: float = 0.030
const GAS_OUT_O2: float = 0.112

const FLASHOVER_C: float = 580.0                # with FLASHOVER_KW_M2 on the floor: the two criteria of ISO 9705 and NFPA 555
const FLASHOVER_KW_M2: float = 20.0
const GLASS_ONSET_C: float = 360.0
const GLASS_BLAST_PA: float = 850.0             # old single-strength panes go between this and ...
const GLASS_BLAST_SPREAD_PA: float = 550.0      # ... this much more, at up to half of it once heat has stressed them
const BLAST_FRONT_MPS: float = 35.0             # the flame front that carries the pressure through the rooms
const BD_OPENING_M2: float = 1.2
const BD_TEMP_C: float = 400.0
const BD_O2: float = 0.125
# The lean limit is the least that can go off at all. Fleischmann's NIST tests needed over 0.15 for a true backdraft, and
# between the two this model gives its weakest blast. Raise this to 0.15 to rule the weak ones out.
const BD_YF: float = LFL_YF
const BD_ROOF_M2: float = 0.8
const BD_PRIOR_M2: float = 0.6                  # a room already open this much breathes and burns instead
const BD_FROUDE: float = 0.44                   # Fleischmann, fully open wall. His doorway gave 0.35, his window 0.22
const BD_INRUSH_MIN_S: float = 1.8              # staging limits on distance to the seat / current speed
const BD_INRUSH_MAX_S: float = 2.6
const BD_ENTRAIN: float = 0.45                  # CAL: kg of hot layer the current folds in per kg of air
const BD_MIN_PA: float = 1500.0
const BD_MAX_PA: float = 4500.0
const BD_RELIEF: float = 0.0105                 # CAL: share of the closed-vessel pressure left, per V^(2/3) / A of opening
const BD_FLAME_MPS: float = 12.0                # turbulent flame speed through the mixed tongue
const BD_JET_MIN_MPS: float = 14.0
const BD_JET_MAX_MPS: float = 28.0
const BD_REACH_MIN_M: float = 10.0              # how far the burning jet is thrown clear of the opening, weakest to strongest
const BD_REACH_MAX_M: float = 14.0
const BLAST_SEC: float = 1.4
const BLAST_SHAPE_PEAK: float = 0.441           # maximum of sin^2(pi s) exp(-1.8 s)

# Breathing of a starved room: flamelets at the lean limit light and go out, and the gas swells and shrinks with them
const PUFF_KW: float = 200.0                    # CAL: heat release that swings with each breath
const PUFF_PA: float = 18.0                     # what that does to a closed room, for scaling pulse_amp
const PUFF_NECK_M: float = 2.0                  # CAL: inertial length of the cracks, room as a Helmholtz resonator
const PUFF_MIN_HZ: float = 1.1
const PUFF_MAX_HZ: float = 2.0

# Water. CAL shares of the flow that turn to steam, and where.
const WATER_GAS_LOW: float = 0.10               # a straight stream into the seat barely cools the gas on its way ...
const WATER_GAS_HIGH: float = 0.42              # ... a stream broken up on the ceiling does
const WATER_WALL: float = 0.10
const WATER_SEAT: float = 0.35                  # share that stays on burning surfaces, the rest runs off
const FUEL_KW_M2: float = 250.0                 # heat release of burning furniture per m2 of its floor area
const WATER_FILM_KG_M2: float = 0.45            # what it takes to wet them through

# --- geometry ---
var floor_area_m2: float = 30.0
var room_height_m: float = 2.65
var attic_height_m: float = 1.5
var ceiling_open_m2: float = 0.0                # pulled ceiling tiles / burned-through drywall
var spread_rate: float = 1.0
var seat_local: Vector3 = Vector3.ZERO          # where the fire sits, in the frame the vents are given in
var fire_base_m: float = FIRE_BASE_M
var wall_krc: float = PLASTER_KRC
var wall_k_d: float = PLASTER_K_D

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
var backdraft_opening_id: String = ""           # the opening that set the current or last backdraft off
var inrush_surge: float = 0.0                   # 0..1, the gulps in which a starved room draws its air
var thermal_glass_stress: float = 0.0           # worst closed window, 1 = breaks
var stage_name: String = "INCIPIENT"
var layer_emissivity: float = 0.0               # 1 - exp(-k L) of the smoke layer
var floor_flux_kwm2: float = 0.0                # layer radiation reaching the middle of the floor; flashover at 20
var ceiling_jet_c: float = AMBIENT_C            # Alpert, at the window line
var wall_hk: float = 0.0                        # conduction into the walls, kW/(m2 K)
var vent_limited: bool = false                  # the fuel gives off more than the air can burn
var equivalence_ratio: float = 0.0              # fuel supplied over what the air can burn, 1 = just enough
var co_mass_kg: float = 0.0
var hcn_mass_kg: float = 0.0
var steam_kgs: float = 0.0                      # water boiling off, kg/s ...
var steam_m3s: float = 0.0                      # ... and the room it takes up at the gas temperature
var external_flame_kw: float = 0.0              # unburned vapour leaving the room hot enough to burn outside
var hrr_rate_kws: float = 0.0                   # how fast heat release is climbing, kW/s over about 0.7 s
var inrush_velocity_mps: float = 0.0            # speed of the cold air current during an inrush
var blast_intensity: float = 0.0                # 0..1, how hard the mixed gas of a backdraft is burning
var blast_jet_mps: float = 0.0
var overpressure_pa: float = 0.0                # push at the ceiling, or of the blast

# The same under the names the smoke read-outs use
var neutral_plane_m: float:
	get:
		return neutral_plane_y
var o2_pct: float:
	get:
		return o2_fraction * 100.0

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
var _p_floor: float = 0.0                       # gauge pressure at the floor, from the volume balance
var _g_lo: float = 0.0                          # Pa per metre gained going up through the lower and the upper layer
var _g_up: float = 0.05
var _rho_l: float = RHO_A
var _rho_u: float = RHO_A
var _roof_now: float = 0.0
var _f_up: float = 0.0                          # m3/s: hot and cool gas out, air in, to the attic, out of the roof
var _f_lo: float = 0.0
var _f_in: float = 0.0
var _f_attic: float = 0.0
var _f_roof: float = 0.0
var _f_back: float = 0.0
var _q_net: float = 0.0                         # heat left in the gas, kW
var _q_puff: float = 0.0
var _wall_back_c: float = AMBIENT_C             # the plaster behind the skin
var _wall_clock: float = 0.0                    # seconds of heating the walls have had, on the compressed clock
var _p_blast: float = 0.0
var _bd: int = Backdraft.NONE
var _bd_strength: float = 0.0
var _bd_burn_kg: float = 0.0
var _bd_area: float = 0.0
var _bd_air_kg: float = 0.0                     # cold air that has run in under the layer
var _since_blast: float = 999.0
var _recent_open_m2: float = 0.0
var _since_open: float = 999.0
var _since_water: float = 999.0
var _water_kg: float = 0.0
var _water_atomize: float = 1.0
var _water_rate: float = 0.0
var _water_overhead: float = 0.5                # 0 = all of it at the seat, 1 = all of it into the overhead
var _ppv_flow: float = 0.0
var _ppv_pa: float = 0.0
var _grid_intensity: float = -1.0
var _grid_fuel: float = 1.0
var _grid_wet: float = 0.0
var _stage_hold: float = 0.0
var _auto_water_delay: float = 0.0
var _auto_water_left: float = 0.0
var _events: Dictionary = {}                    # handed out by step() and filled again by the next one
var _failed_glass: Array[Dictionary] = []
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
	neutral_plane_y = room_height_m * 0.8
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
	backdraft_opening_id = ""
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
	layer_emissivity = 0.0
	floor_flux_kwm2 = 0.0
	ceiling_jet_c = AMBIENT_C
	wall_hk = 0.0
	vent_limited = false
	equivalence_ratio = 0.0
	co_mass_kg = 0.0
	hcn_mass_kg = 0.0
	steam_kgs = 0.0
	steam_m3s = 0.0
	external_flame_kw = 0.0
	hrr_rate_kws = 0.0
	blast_intensity = 0.0
	blast_jet_mps = 0.0
	overpressure_pa = 0.0
	_p_floor = 0.0
	_q_net = 0.0
	_q_puff = 0.0
	_wall_clock = 0.0
	_wall_back_c = AMBIENT_C
	_bd_air_kg = 0.0
	_since_blast = 999.0
	_water_overhead = 0.5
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
		"blast_limit_pa": GLASS_BLAST_PA + GLASS_BLAST_SPREAD_PA * float((id.hash() >> 10) % 1000) * 0.001,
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
		_check_backdraft(id)
	return true


## Opens a vent fully and starts the backdraft even if that opening is smaller than the 1.2 m2 the free-running gate asks
## for. Everything else about the gate still holds: returns false, and opens nothing, unless the room is primed.
func open_vent_for_backdraft(id: String) -> bool:
	if not _vent_by_id.has(id) or _bd != Backdraft.NONE or not burning or not is_backdraft_primed():
		return false
	var v: Dictionary = _vent_by_id[id]
	if not _is_wall_opening(v["kind"]):
		return false
	open_vent(id, 1.0)
	if _bd == Backdraft.NONE:
		_start_inrush(id)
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
## overhead: share broken up in the hot gas under the ceiling (1) rather than driven into the burning seat (0). The first
## cools the smoke at once, the second puts the fire out.
func apply_water(gpm: float, psi: float, dt: float, overhead: float = 0.5) -> void:
	if not (is_finite(gpm) and is_finite(psi) and is_finite(dt)) or gpm <= 0.0 or psi <= 0.0 or dt <= 0.0:
		return
	var kg: float = minf(gpm * GPM_KGS * dt, 40.0 - _water_kg)
	if kg <= 0.0:
		return
	_water_overhead = (_water_overhead * _water_kg + clampf(overhead, 0.0, 1.0) * kg) / (_water_kg + kg)
	_water_kg += kg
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
	out["zero_plane_y"] = _zero_plane()
	out["exhaust_mps"] = CD * sqrt(2.0 * maxf(_p_at(y1), 0.0) / _rho_at(y1))
	out["intake_mps"] = CD * sqrt(2.0 * maxf(-_p_at(y0), 0.0) / RHO_A)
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


## Gauge pressure (Pa) at a height. Hot gas weighs less than the air outside, so it gains going up.
func _p_at(y: float) -> float:
	return _p_floor + _g_lo * minf(y, layer_interface_y) + _g_up * maxf(y - layer_interface_y, 0.0)


func _rho_at(y: float) -> float:
	return _rho_u if y > layer_interface_y else _rho_l


## Height at which the room is at outside pressure: above it gas leaves, below it air enters.
func _zero_plane() -> float:
	if _p_floor >= 0.0:
		return 0.0
	var p_zi: float = _p_floor + _g_lo * layer_interface_y
	if p_zi >= 0.0:
		return -_p_floor / maxf(_g_lo, 0.0001)
	return minf(layer_interface_y - p_zi / maxf(_g_up, 0.01), room_height_m)


## Flow through a strip of an opening that lies within one layer. cw = discharge coefficient x width; pa, pb = pressure at
## its lower and upper edge. Integrates sqrt(2 p / rho) exactly and splits the strip where the pressure changes sign.
func _strip(cw: float, dy: float, pa: float, pb: float, hot: bool) -> void:
	if dy <= 0.0:
		return
	var h_out: float = dy
	var h_in: float = 0.0
	if pa < 0.0 and pb > 0.0:
		h_in = dy * pa / (pa - pb)
		h_out = dy - h_in
	elif pa > 0.0 and pb < 0.0:
		h_out = dy * pa / (pa - pb)
		h_in = dy - h_out
	elif pa <= 0.0 and pb <= 0.0:
		h_out = 0.0
		h_in = dy
	if h_out > 0.0:
		var rho: float = _rho_u if hot else _rho_l
		var a: float = sqrt(2.0 * maxf(pa, 0.0) / rho)
		var b: float = sqrt(2.0 * maxf(pb, 0.0) / rho)
		var q: float = cw * h_out * 0.6667 * (a * a + a * b + b * b) / (a + b + 0.00001)
		if hot:
			_f_up += q
		else:
			_f_lo += q
	if h_in > 0.0:
		var c: float = sqrt(2.0 * maxf(-pa, 0.0) / RHO_A)
		var d: float = sqrt(2.0 * maxf(-pb, 0.0) / RHO_A)
		_f_in += cw * h_in * 0.6667 * (c * c + c * d + d * d) / (c + d + 0.00001)


func _crack(ca: float, p: float, hot: bool) -> void:
	if p < 0.0:
		_f_in += ca * sqrt(-2.0 * p / RHO_A)
	elif hot:
		_f_up += ca * sqrt(2.0 * p / _rho_u)
	else:
		_f_lo += ca * sqrt(2.0 * p / _rho_l)


## Volume leaving the room minus volume entering it, m3/s, if the floor were at this pressure. Fills in _f_*.
func _net_outflow(p_floor: float) -> float:
	_f_up = 0.0
	_f_lo = 0.0
	_f_in = 0.0
	var zi: float = layer_interface_y
	var hz: float = room_height_m
	var p_zi: float = p_floor + _g_lo * zi
	for i: int in _open_w.size():
		var cw: float = CD * _open_w[i]
		var y0: float = _open_y0[i]
		var y1: float = _open_y1[i]
		if y0 < zi:
			var ym: float = minf(y1, zi)
			_strip(cw, ym - y0, p_floor + _g_lo * y0, p_floor + _g_lo * ym, false)
		if y1 > zi:
			var yl: float = maxf(y0, zi)
			_strip(cw, y1 - yl, p_zi + _g_up * (yl - zi), p_zi + _g_up * (y1 - zi), true)
	# Envelope cracks: half near the ceiling, half near the floor
	var yc: float = 0.9 * hz
	_crack(0.5 * LEAK_M2 * CD_CRACK, p_zi + _g_up * (yc - zi) if yc > zi else p_floor + _g_lo * yc, yc > zi)
	_crack(0.5 * LEAK_M2 * CD_CRACK, p_floor + _g_lo * 0.05, false)
	# Ceiling: concealed leakage into the attic, and the stack through a roof cut
	var p_top: float = p_zi + _g_up * (hz - zi)
	var p_attic: float = p_top - 0.5 * attic_pressure_pa
	var leak: float = CD * (CEILING_LEAK_M2 + ceiling_open_m2) * sqrt(2.0 * absf(p_attic) / _rho_u)
	_f_attic = leak if p_attic > 0.0 else 0.0
	_f_back = 0.0 if p_attic > 0.0 else leak     # a room that breathes in gets the smoke it pushed up there back
	_f_roof = 0.0
	if _roof_now > 0.0:
		_f_roof = CD * 0.85 * _roof_now * sqrt(2.0 * maxf(p_top + _g_up * 0.7 * attic_height_m, 0.0) / _rho_u)
	return _f_up + _f_lo + _f_attic + _f_roof - _f_in - _f_back


## Finds the floor pressure at which the room lets out exactly `source` m3/s more than it takes in. The sum only ever rises
## with pressure, so bracket the root from the last answer and close in on it (Illinois false position). 4 - 8 evaluations.
func _solve_pressure(source: float) -> void:
	var a: float = _p_floor
	var fa: float = _net_outflow(a) - source
	var tol: float = 0.002 + 0.002 * absf(source)
	if absf(fa) <= tol:
		return
	var stride: float = maxf(0.4, 0.15 * absf(a)) * (-1.0 if fa > 0.0 else 1.0)
	var b: float = a
	var fb: float = fa
	for _i: int in 10:
		b = clampf(a + stride, P_MIN, P_MAX)
		fb = _net_outflow(b) - source
		if fa * fb <= 0.0 or b <= P_MIN or b >= P_MAX:
			break
		a = b
		fa = fb
		stride *= 3.0
	if fa * fb > 0.0 or absf(fb) <= tol:
		_p_floor = b
		return
	for _i: int in 12:
		var c: float = (a * fb - b * fa) / (fb - fa)
		var fc: float = _net_outflow(c) - source
		_p_floor = c
		if absf(fc) <= tol:
			return
		if fc * fb < 0.0:
			a = b
			fa = fb
		else:
			fa *= 0.5
		b = c
		fb = fc


## McCaffrey: air drawn into a fire plume up to height z, kg/s, for a fire of q kW (NIST SP 1026, eq. 3.44).
static func plume_entrainment(q: float, z: float) -> float:
	if q < 0.1 or z <= 0.0:
		return 0.0
	var x: float = z / pow(q, 0.4)
	if x < 0.08:
		return q * 0.011 * pow(x, 0.566)
	if x < 0.20:
		return q * 0.026 * pow(x, 0.909)
	return q * 0.124 * pow(x, 1.895)


## Gottuk, Roby & Beyler: kg of CO per kg of fuel against equivalence ratio, for smoke too cool to react (under 800 K) and
## hot enough to (over 900 K).
static func co_yield(phi: float, temp_k: float) -> float:
	var cool: float = 0.19 / 180.0 * rad_to_deg(atan(10.0 * (phi - 0.8))) + 0.095
	var hot: float = 0.22 / 180.0 * rad_to_deg(atan(10.0 * (phi - 1.25))) + 0.11
	return lerpf(cool, hot, clampf((temp_k - 800.0) / 100.0, 0.0, 1.0))


# ---------------------------------------------------------------- stepping

## Advances the model by dt seconds (at most 1 s per call), in substeps of at most 25 ms.
## The returned dictionary is reused by the next call: read it at once or duplicate it.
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
	_events["auto_broken_vents"] = _ev_broken
	_events["stage"] = stage_name
	_events["stage_changed"] = stage_name != old_stage
	_events["flashover_started"] = _ev_flashover
	_events["backdraft_started"] = _ev_bd_start
	_events["backdraft_detonated"] = _ev_bd_blast
	_events["backdraft_peak_pa"] = backdraft_peak_pa
	_clear_events()
	return _events


func _clear_events() -> void:
	if not _ev_broken.is_empty():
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
	_since_blast += h
	_recent_open_m2 /= 1.0 + h * 0.5
	var area: float = floor_area_m2
	var hz: float = room_height_m
	var tu: float = temp_upper_c
	var tuk: float = tu + KELVIN
	var ts: float = surface_temp_c
	var tw: float = wall_temp_c
	_rho_u = GAS_K / tuk
	_rho_l = GAS_K / (temp_lower_c + KELVIN)
	_g_up = maxf((RHO_A - _rho_u) * G, 0.0)
	_g_lo = maxf((RHO_A - _rho_l) * G, 0.0)
	_roof_now = roof
	var zi: float = layer_interface_y
	var depth: float = hz - zi
	var vu: float = area * depth
	var mu: float = maxf(_rho_u * vu, 6.0)
	var mz: float = maxf(_rho_u * vu + _rho_l * area * zi, 12.0)
	var x: float = o2_fraction
	var open_a: float = _open_area

	# --- backdraft clock ---
	_step_backdraft(h)
	var inrush: bool = _bd == Backdraft.INRUSH
	var blast: bool = _bd == Backdraft.DEFLAGRATION

	# --- breathing: lean flamelets catch, the gas swells and pushes smoke out, they starve, it shrinks and draws air in ---
	var contained: float = (1.0 - smoothstep(0.25, 1.2, open_a)) * (1.0 - smoothstep(0.2, 0.8, roof))
	var drive: float = (1.0 - smoothstep(0.108, 0.145, x)) * smoothstep(320.0, 480.0, tu) * contained
	puff_amp_pa = PUFF_PA * drive
	_q_puff = 0.0
	if puff_amp_pa > 0.5:
		# Helmholtz resonator: speed of sound in the smoke, neck area of the cracks, volume of the room
		var hemi: float = 20.05 * sqrt(tuk) / TAU * sqrt(LEAK_M2 / (area * hz * PUFF_NECK_M))
		puff_hz = clampf(hemi, PUFF_MIN_HZ, PUFF_MAX_HZ)
		puff_phase = fposmod(puff_phase + TAU * puff_hz * h, TAU)
		_q_puff = PUFF_KW * drive * (sin(puff_phase) + 0.25 * sin(2.0 * puff_phase + 0.4))
	else:
		puff_hz = 0.0

	var swell: float = lerpf(CLOSED_SWELL, 1.0, smoothstep(0.05, 0.6, open_a + roof))

	# --- pressure: what goes out = what comes in + expansion + steam + fan ---
	var fan: float = _ppv_flow * open_a / (open_a + 0.6)
	if _ppv_pa > 0.0 and _p_at(0.5 * hz) > _ppv_pa:
		fan = 0.0                                # the fan stalls at its rated pressure
	if inrush:
		# CAL: the cold tongue cools and shrinks the gas above it, and the room gulps
		_p_floor = (-22.0 * sin(PI * clampf(backdraft_timer / maxf(backdraft_inrush_sec, 0.1), 0.0, 1.0)) - 4.0) * (0.70 + 0.30 * inrush_surge)
	elif not blast:
		_solve_pressure((_q_net * swell + _q_puff) / KW_PER_M3S + steam_m3s + fan)
	pressure_pa = _p_at(0.5 * hz) + _p_blast if not inrush else _p_floor
	overpressure_pa = maxf(_p_at(hz), 0.0) + _p_blast if not inrush else 0.0

	# --- neutral plane: where the pressure crosses zero in the openings. Without openings, or while expansion pushes
	# outward over the whole height (a small early fire), there is no crossing: then it is the bottom of the smoke ---
	var np: float = maxf(0.35, 0.85 * zi)
	if inrush or blast:
		np = neutral_plane_y
	else:
		np = lerpf(np, maxf(np, _zero_plane()), clampf((open_a + roof) / 0.25, 0.0, 1.0))
	neutral_plane_y = (neutral_plane_y + h / 0.6 * clampf(np, 0.05 * hz, 0.97 * hz)) / (1.0 + h / 0.6)

	# --- flows, kg/s and m/s ---
	var m_out: float = _rho_u * _f_up + _rho_l * _f_lo
	var m_hot: float = _rho_u * _f_up
	var m_in: float = RHO_A * (_f_in + fan)
	var m_attic: float = _rho_u * _f_attic
	var m_roof: float = _rho_u * _f_roof
	var v_out: float = 0.0
	var v_in: float = 0.0
	for i: int in _open_w.size():
		v_out = maxf(v_out, CD * sqrt(2.0 * maxf(_p_at(_open_y1[i]), 0.0) / _rho_at(_open_y1[i])))
		v_in = maxf(v_in, CD * sqrt(2.0 * maxf(-_p_at(_open_y0[i]), 0.0) / RHO_A))
	if open_a < 0.1:
		v_out = maxf(v_out, CD * sqrt(2.0 * maxf(_p_at(0.9 * hz), 0.0) / _rho_at(0.9 * hz)))
		v_in = maxf(v_in, CD * sqrt(2.0 * maxf(-_p_at(0.05), 0.0) / RHO_A))
	var m_exch: float = 0.0
	if roof > 0.0:
		# CAL: with no make-up opening below, hot gas leaves and cold air drops through the same hole at 55% efficiency.
		var stack: float = _g_up * maxf(hz + 0.7 * attic_height_m - zi, 0.2)
		m_exch = 0.55 * CD * 0.85 * roof * sqrt(2.0 * _rho_u * stack) * (0.6 * roof / (open_a + 0.6 * roof))
	inrush_velocity_mps = 0.0
	if inrush:
		inrush_velocity_mps = _inrush_speed() * (0.75 + 0.5 * inrush_surge)      # each gulp, about the same mean
		v_in = inrush_velocity_mps
		v_out = 0.15
		m_in = 0.5 * RHO_A * _bd_area * v_in
		_bd_air_kg += m_in * h
		m_out = 0.05
		m_hot = 0.05
		m_attic *= 0.2
	elif blast:
		v_out = blast_jet_mps * clampf(1.15 - backdraft_timer / BLAST_SEC, 0.3, 1.0)
		v_in = 0.0
		m_in = 0.0
		m_out = mu * 0.5
		m_hot = m_out
	var m_fresh: float = m_in + m_exch
	var out_rate: float = (m_hot + m_attic + m_roof) / mu

	# --- combustion ---
	var fp_target: float = clampf((open_a + 0.5 * roof) / 0.8, 0.0, 1.0) if not inrush else 0.0
	var fp_sec: float = 3.0 if flashover_active else 16.0
	var fp_rate: float = h / (fp_sec if fp_target > _flow_path else 1.0)
	_flow_path = (_flow_path + fp_rate * fp_target) / (1.0 + fp_rate)
	# The fire seat draws on the incoming air as well as on the vitiated room gas; steam dilutes both.
	var x_seat: float = x + (O2_AMBIENT - x) * _flow_path * m_fresh / (m_fresh + 0.8)
	var chi: float = smoothstep(O2_LOL, O2_CRIT, x_seat * (1.0 - 0.75 * steam_fraction))
	var chi_room: float = smoothstep(O2_LOL, O2_CRIT, x)
	hrr_vent_max_kw = minf(KAWAGOE * (LEAK_ASQRTH + _open_asqrth + 0.72 * roof * sqrt(maxf(hz - neutral_plane_y, 0.4))), 16000.0)
	var wet: float = maxf(wetness, _grid_wet)
	var fuel: float = minf(fuel_remaining, _grid_fuel)
	var target: float = 0.0
	vent_limited = false
	if burning:
		_burn_time += h * spread_rate * (0.15 + 0.85 * chi)
		var demand: float = 55.0 + ALPHA_ROOM * _burn_time * _burn_time + 180.0 * maxf(_grid_intensity, 0.0)
		if flashover_active:
			demand = ROOM_CAP_KW                 # every surface gives off fuel at once: the jump of a flashover
		demand = minf(demand, ROOM_CAP_KW * clampf(fuel * 4.0, 0.0, 1.0)) * (1.0 - 0.97 * wet)
		# Flame everywhere finds all the air there is, and burns off what the room still holds within seconds: the surge of
		# a flashover, which then settles to what the openings let in.
		var mixed: float = maxf(chi, rollover) if flashover_active else chi
		var draw_sec: float = lerpf(14.0, 3.5, rollover) if flashover_active else 14.0
		var stored_air_kw: float = mz * maxf(x - O2_LOL, 0.0) * O2_KJ / draw_sec * mixed
		# An opening only feeds the fire once its air current has reached the seat.
		var fed_kw: float = lerpf(KAWAGOE * LEAK_ASQRTH, hrr_vent_max_kw, _flow_path)
		target = minf(demand * mixed, fed_kw * (0.35 + 0.65 * mixed) + stored_air_kw)
		vent_limited = demand > 150.0 and target < 0.9 * demand
		target = minf(target, (m_fresh * (O2_AMBIENT - x) + mz * maxf(x - O2_FLOOR, 0.0)) * O2_KJ)
		target += minf(85.0, demand) * smoothstep(O2_FLOOR, 0.11, x) * (1.0 - wet)
		if inrush:
			target = minf(target, 120.0)
	var hrr_was: float = hrr_kw
	var lag: float = h / ((0.6 if flashover_active else 1.2) if target > hrr_kw else 0.6)
	hrr_kw = (hrr_kw + lag * target) / (1.0 + lag)
	var q_blast: float = 0.0
	if blast:
		# CAL: 18% of the blast energy is released inside the room, the rest in the fireball outside.
		q_blast = 0.18 * _bd_burn_kg * HC_ROOM / BLAST_SEC
		hrr_kw = minf(maxf(hrr_kw, q_blast), 14000.0)
		q_blast = maxf(q_blast - hrr_kw, 0.0)
	hrr_rate_kws += ((hrr_kw - hrr_was) / h - hrr_rate_kws) * h / (h + 0.7)

	# --- species ---
	o2_fraction = clampf((x + h / mz * (m_fresh * O2_AMBIENT - hrr_kw / O2_KJ)) / (1.0 + h / mz * m_fresh), O2_FLOOR, O2_AMBIENT)
	var heat_f: float = pow(clampf((tu - 210.0) / 400.0, 0.0, 2.0), 1.35)
	# Stage 1: a hot surface gives off fuel vapour at the same rate law whether or not anything burns on it yet.
	var heat_s: float = pyrolysis * pow(clampf((ts - 210.0) / 400.0, 0.0, 2.0), 1.35)
	var gen: float = 0.011 * area * fuel * (1.0 - 0.9 * wet) * maxf(heat_f if burning else 0.0, heat_s)
	var burn: float = hrr_kw / HC_ROOM
	fuel_remaining = maxf(fuel_remaining - h * maxf(gen, burn) / (FUEL_LOAD_KG_M2 * area), 0.0)
	var use_stored: float = minf(_flow_path * chi / 5.5, burn / maxf(fuel_pyrolyzate_kg, 0.05))
	if blast:
		use_stored = 1.05 / BLAST_SEC            # exp(-1.05) leaves 35%
		gen = 0.0
	pyrolysis_kgs = gen
	# CAL: unburned vapour collects at the ceiling, so a roof cut drains it twice as fast as the layer average.
	# Tars condense out with the steam.
	var thin: float = 0.0 if blast else out_rate + (m_roof + m_exch) / mu + 0.4 * steam_fraction
	fuel_pyrolyzate_kg = minf((fuel_pyrolyzate_kg + h * maxf(gen - burn, 0.0)) / (1.0 + h * (use_stored + thin)), maxf(45.0, 0.5 * mu))
	# Fuel given off against what the air coming in, plus 20 s worth of the air already here, can burn
	var air_kw: float = hrr_kw + AIR_KJ * (m_fresh + mz / 20.0) * maxf(x - O2_CRIT, 0.0) / O2_AMBIENT
	var phi: float = clampf(maxf(gen, burn) * HC_ROOM / maxf(air_kw, 1.0), 0.0, 6.0)
	equivalence_ratio += (phi - equivalence_ratio) * h / (h + 1.5)
	var made: float = maxf(gen, burn)
	co_mass_kg = (co_mass_kg + h * made * co_yield(equivalence_ratio, tuk)) / (1.0 + h * (out_rate + (0.5 * use_stored if blast else 0.0)))
	# CAL: about a fifth of modern contents is nitrogen-bearing foam and nylon
	hcn_mass_kg = (hcn_mass_kg + h * made * lerpf(0.0008, 0.0045, smoothstep(0.8, 2.0, equivalence_ratio))) / (1.0 + h * out_rate)
	# Spray and condensing steam both wash soot out of the gas.
	var soot_gen: float = (0.085 + 0.175 * (1.0 - chi_room)) * gen + 0.012 * burn
	soot_mass_kg = minf((soot_mass_kg + h * soot_gen) / (1.0 + h * (out_rate + 0.06 * _water_rate + 0.8 * steam_fraction)), 8.0)
	var wood_target: float = 0.06 + 0.22 * smoothstep(300.0, 700.0, tw)
	wood_smoke_ratio += (wood_target - wood_smoke_ratio) * h / (h + 6.0)
	# Rich smoke that leaves above its ignition point burns as soon as it meets air
	external_flame_kw = (0.7 * fuel_mass_fraction * m_hot * HC_ROOM * smoothstep(GAS_IGNITION_C, GAS_FULL_C, tu)
		* (1.0 - smoothstep(0.10, 0.45, steam_fraction)))

	# --- water ---
	var q_gas: float = 0.0
	var q_wall: float = 0.0
	if _water_rate > 0.0:
		_since_water = 0.0
		var full: float = _water_rate * _water_atomize
		var share: float = lerpf(WATER_GAS_LOW, WATER_GAS_HIGH, _water_overhead) * (0.65 + 0.35 * smoothstep(120.0, 520.0, tu))
		share *= clampf(sqrt(vu / 70.0), 0.6, 2.0)     # the further drops fly through hot gas, the less of them is left
		q_gas = full * share * (H_VAP + CP_STEAM * maxf(tu - 100.0, 0.0)) * clampf((tu - 80.0) / 40.0, 0.0, 1.0)
		q_wall = full * WATER_WALL * H_VAP * clampf((tw - 100.0) / 60.0, 0.0, 1.0)
	# What stays on the burning surfaces wets them, unless their heat boils it off faster than it lands. That race sets the
	# critical flow rate: under it a line only holds the fire, over it the surfaces soak and the fire goes out.
	var boil: float = surface_flux_kwm2 / H_VAP
	# Only what burns needs wetting, about 1 m2 for every FUEL_KW_M2 of heat release.
	var alight: float = clampf(hrr_kw / FUEL_KW_M2, minf(8.0, area), area)
	var film: float = WATER_SEAT * (1.0 - 0.55 * _water_overhead) * _water_rate / alight if _water_rate > 0.0 else 0.0
	if _water_rate <= 0.0:
		boil *= 0.15                             # an unlit wet surface under cooling gas dries slowly
	wetness = clampf((wetness + h * film / WATER_FILM_KG_M2) / (1.0 + h * boil / WATER_FILM_KG_M2), 0.0, 1.0)
	_burn_time /= 1.0 + h * 0.9 * wetness
	# Soaked surfaces keep steaming, at about 1 g/(m2 s), until they cool.
	q_wall += 3.0 * 2.5 * area * wetness * clampf((tw - 100.0) / 60.0, 0.0, 1.0)
	water_cooling_kw = q_gas + q_wall
	steam_kgs = q_gas / (H_VAP + CP_STEAM * maxf(tu - 100.0, 0.0)) + q_wall / H_VAP
	# 1700:1 at 100 C, more in hotter gas.
	steam_m3s = steam_kgs * maxf(tuk, 373.15) / STEAM_K
	var steam_in: float = steam_m3s / (0.16 * vu + 4.0)
	steam_fraction = clampf((steam_fraction + h * steam_in) / (1.0 + h * (steam_in + 0.5 * out_rate + 0.06)), 0.0, 1.0)

	# --- what the layer radiates: grey soot and hot CO2 / H2O over the mean beam length of its slab ---
	var edge: float = 4.0 * sqrt(area)
	var beam: float = 3.6 * vu / (2.0 * area + edge * depth)
	layer_emissivity = 1.0 - exp(-(0.22 + 900.0 * soot_mass_kg / maxf(vu, 4.0)) * beam)
	var eps: float = layer_emissivity
	var r2: float = area / PI
	var see_floor: float = r2 / (r2 + zi * zi)   # of a hot disc overhead, from the middle of the floor
	var tak: float = AMBIENT_C + KELVIN
	floor_flux_kwm2 = see_floor * eps * SIGMA_KW * maxf(tuk * tuk * tuk * tuk - tak * tak * tak * tak, 0.0)

	# --- energy ---
	var soaked_up: float = 0.6 * eps * clampf(depth / hz, 0.0, 1.0)               # flame radiation the smoke itself stops
	var q_up: float = (1.0 - RADIANT_FRACTION * (1.0 - soaked_up)) * hrr_kw
	var q_rad: float = hrr_kw - q_up
	var base: float = lerpf(fire_base_m, minf(fire_base_m, FIRE_BASE_FULL_M), smoothstep(600.0, 2500.0, hrr_kw))
	var m_plume: float = plume_entrainment(hrr_kw, zi - base)
	# A plume cannot draw in so much air that it ends up cooler than the layer it has to push into
	m_plume = minf(m_plume, (1.0 - RADIANT_FRACTION) * hrr_kw / (CP * maxf(tu - temp_lower_c, 10.0)) * 1.6)
	# Fire all through the room stirs it: what comes in goes straight into the smoke. Otherwise the fresh air stays below and
	# lifts the layer, once an opening or a roof cut lets enough of the smoke out.
	var ent: float = maxf(m_plume, 0.9 * rollover * m_in)
	var skin: float = maxf(area - roof + edge * depth - open_a, 4.0)
	var twk: float = tw + KELVIN
	var tsk: float = ts + KELVIN
	var u_wall: float = skin * (0.013 + 0.012 * smoothstep(100.0, 500.0, tu)
		+ 1.0 / (1.0 / maxf(eps, 0.02) + 0.11) * SIGMA_KW * (tuk * tuk + twk * twk) * (tuk + twk))
	var u_floor: float = area * (0.004 + see_floor * eps * SIGMA_KW * (tuk * tuk + tsk * tsk) * (tuk + tsk))
	var u_open: float = (0.5 * open_a + roof) * eps * SIGMA_KW * (tuk * tuk + tak * tak) * (tuk + tak)
	var cu: float = mu * CP
	var mix: float = ent * CP
	if inrush:
		mix = 0.15 * m_in * CP                   # the current runs under the hot layer and barely mixes until it ignites
	var heat_in: float = q_up + q_blast - q_gas + mix * temp_lower_c + u_wall * tw + u_floor * ts + (m_exch * CP + u_open) * AMBIENT_C
	temp_upper_c = clampf((tu + h / cu * heat_in) / (1.0 + h / cu * (mix + m_exch * CP + u_wall + u_floor + u_open)), AMBIENT_C, 1150.0)

	# Walls: a thin skin over a slab that conducts as if endless until the heat comes out at the back
	if tu > tw and tu > 40.0:
		_wall_clock += h * GROWTH_TIME_SCALE
	wall_hk = maxf(sqrt(wall_krc / maxf(_wall_clock, WALL_CLOCK_MIN_S)), wall_k_d)
	var cw: float = WALL_SKIN_KJ * skin
	wall_temp_c = clampf((tw + h / cw * (0.55 * q_rad - q_wall + u_wall * tu + skin * wall_hk * _wall_back_c))
		/ (1.0 + h / cw * (u_wall + skin * wall_hk)), AMBIENT_C, 1100.0)
	# The back of the plaster starts to warm once heat has crossed it, at about L2 / 4 alpha
	var k_back: float = h / WALL_MASS_KJ * smoothstep(WALL_THROUGH_S, 4.0 * WALL_THROUGH_S, _wall_clock)
	_wall_back_c = (_wall_back_c + k_back * (wall_hk * tw + WALL_BACK_KW * AMBIENT_C)) / (1.0 + k_back * (wall_hk + WALL_BACK_KW))

	var cl: float = maxf(mz - mu, 12.0) * CP
	var hm: float = 0.004 * area
	var lo_in: float = (m_in + m_exch) * CP
	temp_lower_c = clampf((temp_lower_c + h / cl * (0.25 * q_rad - 0.1 * q_gas + hm * tu + lo_in * AMBIENT_C))
		/ (1.0 + h / cl * (hm + lo_in)), AMBIENT_C, 520.0)
	temp_lower_c = minf(temp_lower_c, temp_upper_c)
	var q_layer: float = q_up - q_gas - u_wall * (tu - tw) - u_floor * (tu - ts) - u_open * (tu - AMBIENT_C)
	_q_net = clampf(q_layer + 0.25 * q_rad, -6000.0, 6000.0)
	_step_surface(h, tuk, wet)

	# --- smoke layer depth: entrained air and expansion fill it, whatever leaves above the interface drains it ---
	if not blast and not inrush:
		var grow: float = (ent + gen) / _rho_l + swell * q_layer / KW_PER_M3S + steam_m3s + _f_back - _f_up - _f_attic - _f_roof
		grow *= lerpf(FILL_SCALE, 1.0, smoothstep(100.0, 350.0, tu))
		# CAL: in a closed hot room, smoke cools on the walls, sinks and banks down below the base of the fire.
		var sink: float = 0.15 * contained * smoothstep(250.0, 500.0, tu)
		layer_interface_y = clampf((zi - h / area * grow) / (1.0 + h * sink), 0.05 * hz, 0.97 * hz)

	upper_mass_kg = GAS_K / (temp_upper_c + KELVIN) * area * (hz - layer_interface_y)
	fuel_mass_fraction = fuel_pyrolyzate_kg / maxf(upper_mass_kg, 8.0)
	exhaust_velocity_mps = v_out
	intake_velocity_mps = v_in
	# Alpert ceiling jet, out at the walls where the windows are
	var r_jet: float = 0.5 * sqrt(area)
	var jet_rise: float = minf(5.38 * pow(maxf(hrr_kw, 0.0) / r_jet, 0.6667) / maxf(hz - base, 1.0), 400.0)
	ceiling_jet_c = temp_upper_c + jet_rise * (1.0 - smoothstep(300.0, 800.0, temp_upper_c))
	_step_gas_flame(h, blast)

	# --- flashover: hot, flaming, fed by an opening, and 20 kW/m2 on the floor. A closed room burning off its last air
	# does not count. ---
	if not flashover_active:
		var fed: bool = hrr_kw >= 1000.0 and _flow_path * hrr_vent_max_kw > 900.0
		if fed and temp_upper_c >= FLASHOVER_C and floor_flux_kwm2 >= FLASHOVER_KW_M2:
			flashover_active = true
			_ev_flashover = true
	elif temp_upper_c < 480.0 or hrr_kw < 400.0:
		flashover_active = false


## Heat balance of the exposed fuel surfaces: radiation from the smoke layer and the flames plus convection, against
## re-radiation and water. Radiation is linearised about the present state, which keeps the implicit step stable.
func _step_surface(h: float, tuk: float, wet: float) -> void:
	var tsk: float = surface_temp_c + KELVIN
	var eps: float = 0.15 + 0.80 * layer_emissivity    # hot walls and ceiling show through clear gas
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
	# Past the rich limit it only burns along the edge where air gets to it
	var rich_out: float = 1.0 - 0.5 * smoothstep(UFL_YF, UFL_YF + 0.12, fuel_mass_fraction)
	var want: float = heat * smoothstep(O2_LOL, 0.130, o2_fraction) * dry * rich_out if gas_ignited else 0.0
	if flashover_active:
		want = maxf(want, heat * dry)            # every surface feeds flame now
	if blast:
		want = 1.0
	elif _bd == Backdraft.INRUSH:
		want = 0.0
	rollover = (rollover + h / 0.5 * want) / (1.0 + h / 0.5)
	var vented: float = smoothstep(0.1, 0.6, _open_area) * clampf(exhaust_velocity_mps / 2.0, 0.0, 1.0)
	var rich: float = smoothstep(GAS_OUT_YF, 0.08, fuel_mass_fraction)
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
	# What the room pushed up through the ceiling this substep
	var m_ra: float = _rho_u * (_f_attic + _f_roof)
	var p_ceiling: float = clampf(_p_at(room_height_m) + _p_blast, 0.0, 120.0)
	if _bd == Backdraft.INRUSH:
		m_ra *= 0.2
		p_ceiling = 0.0
	elif _bd == Backdraft.DEFLAGRATION:
		m_ra = CD * (CEILING_LEAK_M2 + ceiling_open_m2 + 0.85 * roof) * sqrt(2.0 * _rho_u * maxf(p_ceiling - 0.5 * attic_pressure_pa, 0.0))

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


## Pagni-Joshi: a pane fails when its heated centre is 75-98 C hotter than the edge shaded by the frame. A blast takes the
## rest, each as the pressure reaches it and passes what that pane, weakened by the heat it has had, can hold.
func _step_glass(h: float) -> void:
	var worst: float = 0.0
	if _glass.is_empty():
		thermal_glass_stress = 0.0
		return
	var gas_c: float = ceiling_jet_c
	var hot: bool = gas_c >= GLASS_ONSET_C
	var blast: bool = _bd == Backdraft.DEFLAGRATION
	var source: Vector3 = _vent_by_id[backdraft_opening_id]["pos_local"] if blast and _vent_by_id.has(backdraft_opening_id) else seat_local
	var tk: float = gas_c + KELVIN
	# CAL: half of the black-body flux reaches the pane through the cooler, sooty boundary layer.
	var rate: float = 0.86 * (0.012 * (gas_c - AMBIENT_C) + 0.45 * SIGMA_KW * tk * tk * tk * tk) / 8.4
	_failed_glass.clear()
	for v: Dictionary in _glass:
		var s: float = v["glass_stress"]
		if hot:
			s += h * rate / float(v["glass_limit_c"])
		else:
			s /= 1.0 + h * 0.03
		v["glass_stress"] = s
		worst = maxf(worst, s)
		var push: float = 0.0
		if blast:
			push = _blast_pressure(backdraft_timer - source.distance_to(v["pos_local"]) / BLAST_FRONT_MPS)
		if s >= 1.0 or push >= float(v["blast_limit_pa"]) * (1.0 - 0.5 * minf(s, 1.0)):
			_failed_glass.append(v)
	thermal_glass_stress = minf(worst, 1.0)
	for v: Dictionary in _failed_glass:
		v["glass_stress"] = 1.0
		v["broken_by_heat"] = true
		if _ev_broken.is_empty():
			_ev_broken = []                      # never grow a list that an earlier step() has already handed out
		_ev_broken.append(v["id"])
		open_vent(v["id"], 1.0)


# ---------------------------------------------------------------- backdraft

## True while a sudden opening of 1.2 m2 or more would set off a backdraft.
func is_backdraft_primed() -> bool:
	return (
		o2_fraction <= BD_O2
		and fuel_mass_fraction >= BD_YF
		and temp_upper_c >= BD_TEMP_C
		and _roof_area() < BD_ROOF_M2
		and not flashover_active
		and steam_fraction < 0.35
		and _open_area - _recent_open_m2 < BD_PRIOR_M2
	)


func _check_backdraft(id: String) -> void:
	_rebuild_vents()
	if _bd != Backdraft.NONE or _recent_open_m2 < BD_OPENING_M2 or not burning or not is_backdraft_primed():
		return
	_start_inrush(id)


func _start_inrush(id: String) -> void:
	backdraft_opening_id = id
	_bd_area = maxf(_open_area, BD_OPENING_M2)
	_bd_air_kg = 0.0
	_set_backdraft(Backdraft.INRUSH)
	# How long the cold current takes from the opening to the glowing seat
	var away: Vector3 = (_vent_by_id[id]["pos_local"] as Vector3) - seat_local
	var dist: float = maxf(Vector2(away.x, away.z).length(), 1.0)
	backdraft_inrush_sec = clampf(dist / _inrush_speed(), BD_INRUSH_MIN_S, BD_INRUSH_MAX_S)
	_size_blast(0.5 * RHO_A * _bd_area * _inrush_speed() * backdraft_inrush_sec)
	_ev_bd_start = true


## Gravity current of cold air under the hot layer (Fleischmann): u = 0.44 sqrt(g H (rho_a - rho_u) / rho_a).
func _inrush_speed() -> float:
	var lighter: float = clampf(1.0 - GAS_K / (temp_upper_c + KELVIN) / RHO_A, 0.05, 1.0)
	return BD_FROUDE * sqrt(G * maxf(_open_top - _open_bot, 0.5) * lighter)


## Pressure and jet of the coming blast, from the air that has run in and the fuel it has folded in on the way. The mix
## burns at constant volume as far as the opening lets it: p = (gamma - 1) E / V, less what vents. Expansion drives the jet.
func _size_blast(air_kg: float) -> void:
	var volume: float = floor_area_m2 * room_height_m
	var mixed_kg: float = minf(air_kg * minf(BD_ENTRAIN * fuel_mass_fraction, STOICH_YF / (1.0 - STOICH_YF)), fuel_pyrolyzate_kg)
	var energy: float = mixed_kg * HC_ROOM
	var closed_pa: float = 0.4 * energy / volume * 1000.0
	backdraft_peak_pa = clampf(closed_pa * BD_RELIEF * pow(volume, 0.6667) / _bd_area, BD_MIN_PA, BD_MAX_PA)
	_bd_strength = (backdraft_peak_pa - BD_MIN_PA) / (BD_MAX_PA - BD_MIN_PA)
	var burn_sec: float = sqrt(floor_area_m2) / BD_FLAME_MPS
	blast_jet_mps = clampf(energy / burn_sec / (KW_PER_M3S * _bd_area), BD_JET_MIN_MPS, BD_JET_MAX_MPS)


func _blast_pressure(t: float) -> float:
	if t <= 0.0 or t >= BLAST_SEC:
		return 0.0
	var s: float = t / BLAST_SEC
	var w: float = sin(PI * s)
	return backdraft_peak_pa * w * w * exp(-1.8 * s) / BLAST_SHAPE_PEAK


## 0..1, how hard the current or last backdraft goes off, from 1.5 kPa to 4.5 kPa.
func get_backdraft_strength() -> float:
	return _bd_strength


func _set_backdraft(s: int) -> void:
	_bd = s
	backdraft_stage = BACKDRAFT_NAMES[s]
	backdraft_timer = 0.0
	inrush_surge = 0.0
	_p_blast = 0.0


func _step_backdraft(h: float) -> void:
	# The mixed tongue flares in under a tenth of a second, then burns out as its fuel does
	blast_intensity = clampf(_since_blast / 0.08, 0.0, 1.0) * exp(-maxf(_since_blast - 0.3, 0.0) / 0.55) if _since_blast < 6.0 else 0.0
	if _bd == Backdraft.NONE:
		return
	backdraft_timer += h
	match _bd:
		Backdraft.INRUSH:
			if backdraft_timer >= backdraft_inrush_sec:
				_size_blast(_bd_air_kg)
				_set_backdraft(Backdraft.DEFLAGRATION)
				_bd_burn_kg = 0.65 * fuel_pyrolyzate_kg
				_since_blast = 0.0
				_ev_bd_blast = true
			else:
				# CAL: gulps at about 1.6 Hz that quicken and run together into one long breath just before it lights
				var t: float = backdraft_timer
				inrush_surge = 0.5 - 0.5 * cos(TAU * (1.6 * t + 0.25 * t * t))
				inrush_surge = lerpf(inrush_surge, 1.0, smoothstep(0.75, 1.0, t / backdraft_inrush_sec))
		Backdraft.DEFLAGRATION:
			_p_blast = _blast_pressure(backdraft_timer)
			if backdraft_timer >= BLAST_SEC:
				_set_backdraft(Backdraft.POST_FLASHOVER)
				_p_floor = 0.0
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
	if _since_water < 4.0 and (steam_fraction >= 0.22 or wetness > 0.5):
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
##   density 0..1 is for display; extinction_m is the spec's 0..7.5 per metre range for Beer-Lambert shaders;
##   smoke_optical_density is the real thing, log10 per metre
##   neutral_plane_m is that of the openings; in a closed room, the height down to which smoke has banked
##   pressure_pa is at mid-height and signed; overpressure_pa is the push at the ceiling, or of a blast
##   pulse_amp 0..1, pulse_wave -1..1 (negative = breathing in)
##   inrush_surge 0..1 is the suction at a backdraft's opening; fireball_reach_m how far its jet will be thrown
func get_vvdc_state() -> Dictionary:
	return fill_vvdc_state({})


## The same into a dictionary the caller keeps, which saves a seventy-key allocation every frame.
func fill_vvdc_state(into: Dictionary) -> Dictionary:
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
		wave = clampf((sin(puff_phase) + 0.25 * sin(2.0 * puff_phase + 0.4)) / 1.15, -1.0, 1.0) * puff_amp_pa / PUFF_PA
	into["stage"] = stage_name
	into["volume"] = volume
	into["velocity_mps"] = exhaust_velocity_mps
	into["vent_velocity_mps"] = exhaust_velocity_mps
	into["density"] = clampf(sigma_vis / 7.5, 0.0, 1.0)
	into["extinction_m"] = sigma_vis
	into["smoke_optical_density"] = sigma / 2.3026
	into["color_rgb"] = color
	into["turbulence"] = turb
	into["pulse_hz"] = puff_hz
	into["pulse_phase"] = puff_phase
	into["pulse_amp"] = puff_amp_pa / PUFF_PA if puff_hz > 0.0 else 0.0
	into["pulse_wave"] = wave
	into["steam_fraction"] = steam_fraction
	into["steam_kgs"] = steam_kgs
	into["steam_m3s"] = steam_m3s
	into["wood_ratio"] = wood_smoke_ratio
	into["neutral_plane_y"] = neutral_plane_y
	into["neutral_plane_m"] = neutral_plane_y
	into["layer_interface_y"] = layer_interface_y
	into["temp_upper_c"] = temp_upper_c
	into["temp_lower_c"] = temp_lower_c
	into["o2_pct"] = o2_fraction * 100.0
	into["co_ppm"] = clampf(co_mass_kg / maxf(upper_mass_kg, 8.0) * 28.97 / 28.01 * 1000000.0, 0.0, 120000.0)
	into["hcn_ppm"] = clampf(hcn_mass_kg / maxf(upper_mass_kg, 8.0) * 28.97 / 27.03 * 1000000.0, 0.0, 12000.0)
	into["equivalence_ratio"] = equivalence_ratio
	into["hrr_kw"] = hrr_kw
	into["hrr_vent_max_kw"] = hrr_vent_max_kw
	into["hrr_rate_kws"] = hrr_rate_kws
	into["external_flame_kw"] = external_flame_kw
	into["vent_limited"] = vent_limited
	into["water_cooling_kw"] = water_cooling_kw
	into["fuel_mass_fraction"] = fuel_mass_fraction
	into["pyrolysis_fuel_frac"] = fuel_mass_fraction
	into["surface_temp_c"] = surface_temp_c
	into["surface_flux_kwm2"] = surface_flux_kwm2
	into["floor_flux_kw_m2"] = floor_flux_kwm2
	into["layer_emissivity"] = layer_emissivity
	into["ceiling_jet_c"] = ceiling_jet_c
	into["pyrolysis"] = pyrolysis
	into["pyrolysis_kgs"] = pyrolysis_kgs
	into["ignition_stage"] = get_ignition_stage()
	into["gas_ignited"] = gas_ignited
	into["rollover_intensity"] = rollover
	into["lintel_flame"] = lintel_flame
	into["pressure_pa"] = pressure_pa
	into["overpressure_pa"] = overpressure_pa
	into["attic_temp_c"] = attic_temp_c
	into["attic_wood_ratio"] = attic_wood_ratio
	into["attic_pressure_pa"] = attic_pressure_pa
	into["attic_smoke_density"] = attic_smoke_density
	into["attic_color_rgb"] = attic_color
	into["eave_velocity_mps"] = eave_push_velocity_mps
	into["backdraft_primed"] = _bd == Backdraft.NONE and is_backdraft_primed()
	into["backdraft_stage"] = backdraft_stage
	into["backdraft_progress"] = progress
	into["fireball_radius_m"] = fireball
	into["fireball_reach_m"] = lerpf(BD_REACH_MIN_M, BD_REACH_MAX_M, _bd_strength)
	into["inrush_surge"] = inrush_surge
	into["inrush_velocity_mps"] = inrush_velocity_mps
	into["blast_intensity"] = blast_intensity
	into["intake_velocity_mps"] = intake_velocity_mps
	into["fire_glow_intensity"] = glow
	into["flashover_active"] = flashover_active
	into["chief_read_summary"] = READS[stage_name]
	return into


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
			_stage_room(480.0, 430.0, 0.134, 0.05, 1.1, 0.35, 50.0, 200.0)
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
			_stage_room(705.0, 640.0, 0.120, 0.07, 0.9, 0.35, 55.0, 3800.0)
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
	_wall_clock = burn_s * GROWTH_TIME_SCALE
	_wall_back_c = AMBIENT_C + 0.012 * burn_s * (tw - AMBIENT_C)      # soaked through, if it has burned for long
	equivalence_ratio = lerpf(0.5, 2.5, smoothstep(0.02, 0.12, yf))
	co_mass_kg = 0.25 * fuel_pyrolyzate_kg
	hcn_mass_kg = 0.01 * fuel_pyrolyzate_kg
	hrr_kw = hrr


func _stage_attic(t: float, soot: float, burn_s: float, wood: float) -> void:
	attic_temp_c = t
	attic_soot_kg = soot * floor_area_m2 / 30.0
	attic_wood_ratio = wood
	_attic_time = burn_s
