class_name TacticalToolsController
extends CanvasLayer
## V11-G3 / V17 TACTICAL FIREFIGHTING INSTRUMENTATION:
##   1. Handheld FLIR K65 / MSA Fire-Service Thermal Imaging Camera (TIC) — NFPA 1801 TI Basic Plus
##      - Mode 0: OFF (0.00 ms GPU/CPU cost)
##      - Mode 1: HANDHELD PIP CORNER SCREEN (ruggedized yellow/black FLIR K65 housing at bottom-right)
##      - Mode 2: FULLSCREEN THERMAL VISOR (full-screen NFPA 1801 TI Basic Plus thermal overlay)
##      - Authentic TI Basic Plus thresholds: grayscale 0–150 C, yellow 150–300 C, orange 300–450 C, bright red > 450 C
##      - Live NFPA telemetry: center spot reticle + spot temperature (°F & °C) reading live CFAST gas layer /
##        ceiling jet / fire seat / attic & wall-void overhaul hotspots / 33–37 C warm human signatures through
##        zero-visibility black smoke, vertical 0–650 C color bar with live marker, battery gauge, auto-NUC badge,
##        pulsing concealed/overhaul hotspot alerts, and 8-slot dynamic 3D->UV world heat-source projection!
##   2. Portable MSA Altair 4XR 4-Gas Detector (O2% / CO ppm / LEL% / HCN ppm + H2S compat)
##      - Auto-surfaces whenever a BOEC Natural Gas Leak (`gas_leak`) call is active, or toggled manually
##      - Live O2 (20.9..7.5%), CO (0..1,999 ppm), LEL (0..100% — natural-gas leaks & pre-backdraft pyrolysis
##        fuel-rich gas surges!), and HCN (0..200 ppm from FireZoneDynamics)
##      - Authentic OSHA / NIOSH / PF&R alarm thresholds: O2 < 19.5%, CO >= 35 / 200 ppm, LEL >= 10%, HCN >= 4.7 ppm
##      - Spawns physical NW Natural Gas Meter & Brass Quarter-Turn Curb Shutoff Valve at incident edge
##      - Interactive `[E] Shut Off NW Natural Gas Main Valve` rotates brass valve 90 deg closed,
##        stops LEL alarm (LEL -> 0%), and emits `gas_leak_mitigated(address)`.
##      - Any number of ruptured building meters at once (register_dynamic_gas_leak), each with its own curb valve.
##        Closing one emits `dynamic_gas_leak_secured`, never `gas_leak_mitigated`: that one completes the BOEC call.

signal tic_mode_changed(mode: int)
signal gas_meter_toggled(visible: bool)
signal gas_alarm_state_changed(alarm_active: bool, lel_pct: float)
signal gas_leak_mitigated(address: String)
signal dynamic_gas_leak_secured(meter_id: int, address: String)

enum TicMode {
	OFF = 0,
	PIP = 1,
	FULLSCREEN = 2,
}

const TIC_SHADER_PATH: String = "res://shaders/thermal_tic_overlay.gdshader"
const MAX_HEAT_SPOTS: int = 8
const AMBIENT_TEMP_F: float = 68.0
const MAX_TEMP_F: float = 1420.0
const TI_SCALE_MIN_C: float = 0.0                # NFPA 1801 TI Basic Plus scale floor (0 C / 32 F)
const TI_GRAYSCALE_MAX_C: float = 150.0          # 0–150 C: crisp white-hot monochrome grayscale
const TI_YELLOW_MAX_C: float = 300.0             # 150–300 C: bright NFPA yellow
const TI_ORANGE_MAX_C: float = 450.0             # 300–450 C: vivid NFPA orange (> 450 C: bright red)
const TI_SCALE_MAX_C: float = 650.0              # Vertical color bar upper anchor (650 C / 1202 F)
const VICTIM_TEMP_MIN_C: float = 33.0            # Warm human thermal signature floor (33 C / 91.4 F)
const VICTIM_TEMP_MAX_C: float = 37.5            # Warm human thermal signature ceiling (37.5 C / 99.5 F)
const VICTIM_LABEL_RANGE_M: float = 24.0
const VICTIM_SHAPE_RANGE_M: float = 45.0
const PIP_SAMPLE_RECT := Vector4(0.24, 0.22, 0.52, 0.56)
const GAS_VALVE_INTERACT_RANGE_M: float = 4.5
const GAS_ALARM_LEL_THRESHOLD: float = 10.0      # OSHA 10% LEL Low Combustible Alarm (>= 10% LEL)
const GAS_STEL_LEL: float = 20.0                 # MSA High LEL Explosive Warning (>= 20% LEL)
const GAS_HIGH_ALARM_LEL: int = 50               # Critical Explosive Atmosphere (>= 50% LEL)
const GAS_ALARM_CO_THRESHOLD: float = 35.0       # NIOSH/OSHA TWA Low Alarm (>= 35 ppm)
const GAS_ALARM_CO_STEL: float = 200.0           # NIOSH Ceiling / STEL High Alarm (>= 200 ppm)
const GAS_ALARM_CO_IDLH: float = 1200.0          # NIOSH IDLH Critical (>= 1,200 ppm)
const GAS_ALARM_O2_THRESHOLD: float = 19.5       # OSHA Oxygen-Deficient Low Alarm (< 19.5%)
const GAS_ALARM_O2_IDLH: float = 16.0            # Severe Hypoxia IDLH (< 16.0%)
const GAS_ALARM_O2_HIGH: float = 23.5            # OSHA Oxygen-Enriched High Alarm (> 23.5%)
const GAS_ALARM_HCN_THRESHOLD: float = 4.7       # NIOSH STEL / PF&R Toxic-Twins HCN Alarm (>= 4.7 ppm)
const GAS_ALARM_HCN_HIGH: float = 10.0           # OSHA PEL High HCN Alarm (>= 10.0 ppm)
const GAS_ALARM_HCN_IDLH: float = 50.0           # NIOSH HCN IDLH Critical (>= 50.0 ppm)
const GAS_HCN_SENSOR_MAX: float = 200.0          # Electrochemical HCN sensor ceiling (ppm)
const GAS_ALARM_H2S_TWA: float = 10.0            # MSA Low Alarm (10 ppm)
const GAS_ALARM_H2S_STEL: float = 15.0           # OSHA/NIOSH STEL (15 ppm)
const GAS_ALARM_H2S_IDLH: float = 100.0          # NIOSH IDLH (100 ppm)
const GAS_CO_SENSOR_MAX: float = 1999.0          # the ALTAIR 4XR reads CO to 1,999 ppm
const GAS_FIRE_RANGE_M: float = 12.0
const GAS_METER_HEIGHT_M: float = 1.15           # clipped to the chest strap
const GAS_LOWER_LAYER_SHARE: float = 0.14        # smoke mixed into the air under the hot layer
const GAS_OUTDOOR_SHARE: float = 0.08            # smoke plume spilling right outside a burning doorway/window
const NUC_INTERVAL_SEC: float = 28.0             # FLIR K65 periodic VOx microbolometer auto-NUC shutter interval
const NUC_DURATION_SEC: float = 0.36             # Mechanical NUC shutter calibration pulse duration
# Meter readout colours, all 6:1 or better on its slate screen
const GAS_COL_CRITICAL := Color("ff6b6b")
const GAS_COL_WARNING := Color("fbbf24")
const GAS_COL_SAFE := Color("4ade80")
const GAS_STROBE_HZ: float = 3.0              # WCAG 2.3.1: no more than three flashes a second
const GAS_SHUTOFF_COPY := "CLOSE CURB GAS SHUTOFF [E]"
const DYNAMIC_LEAK_RANGE_M: float = 45.0
const DYNAMIC_LEAK_SHOW_M: float = 60.0          # the meter comes up by itself this close to an open ruptured meter
const CHIRP_SAMPLE_RATE: int = 22050

# External scene references (all optional / duck-typed for clean decoupled integration)
var world_data: WorldData = null
var fire_engine: Node = null
var dispatch_manager: Node = null
var audio_manager: Node = null
var crash_physics: Node = null
var living_npcs: Node = null
var camera_override: Camera3D = null
var victim_rescue: Node = null                   # VictimSearchAndRescue

# Live TIC state
var tic_mode: int = TicMode.OFF
var spot_temp_f: float = AMBIENT_TEMP_F
var spot_temp_c: float = 20.0
var spot_target_kind: String = "AMBIENT"
var spot_color_band: String = "GRAYSCALE"
var max_visible_temp_f: float = AMBIENT_TEMP_F
var concealed_hotspot_detected: bool = false
var _overhaul_hotspot_detected: bool = false
var active_hotspot_count: int = 0
var battery_pct: float = 94.0
var _nuc_timer: float = 0.0
var _nuc_elapsed: float = -1.0
var _nuc_pulse: float = 0.0
var _nuc_seed: float = 1.0

# Live 4-Gas Detector & Gas Leak state
var gas_meter_manual_visible: bool = false
var gas_meter_visible: bool = false
var gas_leak_active: bool = false
var gas_valve_closed: bool = false
var gas_leak_address: String = ""
var gas_leak_pos: Vector3 = Vector3.ZERO
var lel_pct: float = 0.0
var co_ppm: float = 0.0
var o2_pct: float = 20.9
var hcn_ppm: float = 0.0
var h2s_ppm: float = 0.0
var pyrolysis_lel_pct: float = 0.0
var backdraft_lel_surge: bool = false
var peak_lel_pct: float = 0.0
var peak_co_ppm: float = 0.0
var peak_hcn_ppm: float = 0.0
var min_o2_pct: float = 20.9
var gas_alarm_tier: String = "NORMAL"
## Ruptured building meters: id -> {"pos", "addr", "valve_pos", "closed", "burning", "node", "pivot", "ring", "ring_mat"}
var _dynamic_leaks: Dictionary = {}
var _dynamic_near: bool = false
var gas_alarm_active: bool = false

var _hud_visible: bool = true
var _is_setup: bool = false
var _clock: float = 0.0
var _chirp_timer: float = 0.0
var _dispatch_poll_timer: float = 0.0
var _last_dispatch_key: String = ""
var _auto_scan_done: bool = false

# Pre-allocated buffers (zero per-frame allocations while TIC is running)
var _heat_spots: PackedVector4Array = PackedVector4Array()
var _custom_heat_sources: Dictionary = {}  # id -> {"pos", "temp_c", "radius_m", "kind", "concealed"}
var _candidates: Array[Dictionary] = []
var _victim_marks: Array[Dictionary] = []  # projected body shapes of this frame, drawn by _TicVictimOverlay
var _concealed_marks: Array[Dictionary] = []  # hidden attic/wall-void/overhaul hotspots highlighted in viewfinder

# Shaders & UI nodes
var _tic_shader: Shader = null
var _tic_pip_mat: ShaderMaterial = null
var _tic_full_mat: ShaderMaterial = null

var _root: Control = null

# Fullscreen TIC Visor nodes
var _full_root: Control = null
var _full_rect: ColorRect = null
var _full_reticle: _TicReticleOverlay = null
var _full_victims: _TicVictimOverlay = null
var _full_temp_bar: _NfpaTempBar = null
var _full_temp_lbl: Label = null
var _full_hdr_lbl: Label = null
var _full_battery: _BatteryIcon = null
var _full_concealed_banner: PanelContainer = null
var _full_concealed_lbl: Label = null

# Handheld PIP FLIR K65 nodes
var _pip_root: PanelContainer = null
var _pip_screen_rect: ColorRect = null
var _pip_reticle: _TicReticleOverlay = null
var _pip_victims: _TicVictimOverlay = null
var _pip_temp_bar: _NfpaTempBar = null
var _pip_temp_lbl: Label = null
var _pip_battery: _BatteryIcon = null
var _pip_concealed_banner: PanelContainer = null
var _pip_concealed_lbl: Label = null

# Ruggedized Yellow MSA Altair 4XR 4-Gas Meter nodes
var _gas_root: PanelContainer = null
var _gas_led_l: ColorRect = null
var _gas_led_r: ColorRect = null
var _gas_lel_hdr: Label = null
var _gas_co_hdr: Label = null
var _gas_o2_hdr: Label = null
var _gas_hcn_hdr: Label = null
var _gas_lel_val: Label = null
var _gas_co_val: Label = null
var _gas_o2_val: Label = null
var _gas_hcn_val: Label = null
var _gas_h2s_val: Label = null
var _gas_alarm_strip: PanelContainer = null
var _gas_alarm_lbl: Label = null
var _gas_status_lbl: Label = null

# 3D NW Natural Gas Meter & Brass Quarter-Turn Shutoff Valve nodes
var _gas_valve_node: Node3D = null
var _valve_handle_pivot: Node3D = null
var _valve_ring_mesh: MeshInstance3D = null
var _valve_ring_mat: StandardMaterial3D = null
var _valve_hiss_mesh: MeshInstance3D = null
var _valve_target_angle: float = 0.0
var _valve_current_angle: float = 0.0

# Optional lightweight piezo chirp fallback player (used only if audio_mgr lacks play_gas_meter_chirp)
var _fallback_chirp_player: AudioStreamPlayer = null
var _fallback_chirp_wav: AudioStreamWAV = null
var _fallback_high_alarm_wav: AudioStreamWAV = null
var _fallback_clunk_wav: AudioStreamWAV = null


static func ti_basic_plus_band(temp_c: float) -> String:
	if temp_c >= TI_ORANGE_MAX_C:
		return "RED"
	if temp_c >= TI_YELLOW_MAX_C:
		return "ORANGE"
	if temp_c >= TI_GRAYSCALE_MAX_C:
		return "YELLOW"
	return "GRAYSCALE"


static func ti_basic_plus_color(temp_c: float) -> Color:
	if temp_c >= TI_ORANGE_MAX_C:
		return Color(1.0, 0.18, 0.12, 0.98)
	if temp_c >= TI_YELLOW_MAX_C:
		return Color(1.0, 0.52, 0.08, 0.98)
	if temp_c >= TI_GRAYSCALE_MAX_C:
		return Color(1.0, 0.92, 0.16, 0.98)
	return Color(0.96, 0.99, 1.0, 0.96)


# =============================================================================
# VECTOR OVERLAY SUB-CONTROLS (Crisp Retina Vector Graphics, Zero External PNGs)
# =============================================================================

class _TicReticleOverlay extends Control:
	var is_pip: bool = false
	var sample_rect: Vector4 = Vector4(0.0, 0.0, 1.0, 1.0)
	var spot_temp_f: float = 68.0
	var concealed: bool = false
	var nuc_active: bool = false
	var clock_t: float = 0.0
	var concealed_marks: Array[Dictionary] = []

	func _draw() -> void:
		var sz := size
		if sz.x < 10.0 or sz.y < 10.0:
			return
		var ctr := sz * 0.5
		var half := 16.0 if is_pip else 26.0
		var corner := 6.0 if is_pip else 10.0
		var gap := 4.5 if is_pip else 6.5
		var arm := 10.0 if is_pip else 16.0
		var temp_c := (spot_temp_f - 32.0) / 1.8
		var col := Color(0.96, 0.99, 1.0, 0.94)
		if temp_c >= 450.0:
			col = Color(1.0, 0.18, 0.12, 0.98)
		elif temp_c >= 300.0:
			col = Color(1.0, 0.52, 0.08, 0.96)
		elif temp_c >= 150.0 or concealed:
			col = Color(1.0, 0.92, 0.16, 0.96)
		var frame_col := Color(0.92, 0.96, 1.0, 0.72)
		var shadow := Color(0.0, 0.0, 0.0, 0.76)
		var lw := 1.8 if is_pip else 2.2
		var font := ThemeDB.fallback_font

		# Hidden smoldering attic / wall-void / overhaul hotspot brackets (TI Basic Plus colorized!)
		if not concealed_marks.is_empty():
			var pulse := 0.65 + 0.35 * sin(clock_t * 7.5)
			for hm: Dictionary in concealed_marks:
				var uv: Vector2 = hm["uv"]
				var pt := Vector2((uv.x - sample_rect.x) / sample_rect.z, (uv.y - sample_rect.y) / sample_rect.w) * sz
				if pt.x < 8.0 or pt.x > sz.x - (54.0 if is_pip else 92.0) or pt.y < 8.0 or pt.y > sz.y - 8.0:
					continue
				var h_tc: float = float(hm.get("temp_c", 220.0))
				var h_col := Color(1.0, 0.92, 0.16, 0.95)
				if h_tc >= 450.0:
					h_col = Color(1.0, 0.18, 0.12, 0.98)
				elif h_tc >= 300.0:
					h_col = Color(1.0, 0.52, 0.08, 0.96)
				var r_px := clampf(float(hm.get("rad", 0.06)) / sample_rect.w * sz.y * 0.45, 9.0 if is_pip else 14.0, 22.0 if is_pip else 36.0)
				# Subtle glowing heat pocket halo + pulsing diamond bracket
				draw_circle(pt, r_px * 0.85, Color(h_col.r, h_col.g, h_col.b, 0.14 * pulse))
				var d_pts := PackedVector2Array([
					pt + Vector2(0.0, -r_px),
					pt + Vector2(r_px, 0.0),
					pt + Vector2(0.0, r_px),
					pt + Vector2(-r_px, 0.0),
					pt + Vector2(0.0, -r_px),
				])
				draw_polyline(d_pts, shadow, 3.2, true)
				draw_polyline(d_pts, Color(h_col.r, h_col.g, h_col.b, lerpf(0.68, 1.0, pulse)), 1.6, true)
				draw_circle(pt, 2.2 if is_pip else 3.0, h_col)
				if font != null:
					var tag_kind := str(hm.get("tag", "VOID"))
					var h_lbl := ("%s %d°C" % [tag_kind, roundi(h_tc)]) if not is_pip else ("%d°C" % roundi(h_tc))
					var fsz := 9 if is_pip else 11
					var tw := font.get_string_size(h_lbl, HORIZONTAL_ALIGNMENT_LEFT, -1, fsz).x
					var lpos := Vector2(clampf(pt.x - tw * 0.5, 6.0, maxf(sz.x - tw - (56.0 if is_pip else 96.0), 6.0)), clampf(pt.y - r_px - 4.0, fsz + 4.0, sz.y - 6.0))
					draw_string_outline(font, lpos, h_lbl, HORIZONTAL_ALIGNMENT_LEFT, -1, fsz, 3, shadow)
					draw_string(font, lpos, h_lbl, HORIZONTAL_ALIGNMENT_LEFT, -1, fsz, h_col)

		# FLIR K65 outer viewfinder corner framing brackets (all 4 screen corners)
		var inset_x := 10.0 if is_pip else 26.0
		var inset_y := 10.0 if is_pip else 22.0
		var right_pad := 54.0 if is_pip else 92.0
		var f_arm := 11.0 if is_pip else 22.0
		var corners: Array[Array] = [
			[Vector2(inset_x, inset_y), Vector2(1.0, 1.0)],
			[Vector2(sz.x - right_pad, inset_y), Vector2(-1.0, 1.0)],
			[Vector2(inset_x, sz.y - inset_y), Vector2(1.0, -1.0)],
			[Vector2(sz.x - right_pad, sz.y - inset_y), Vector2(-1.0, -1.0)],
		]
		for pass_idx in range(2):
			var fc := shadow if pass_idx == 0 else frame_col
			var fw := 3.0 if pass_idx == 0 else 1.4
			for c_pair: Array in corners:
				var pt: Vector2 = c_pair[0]
				var dir: Vector2 = c_pair[1]
				draw_line(pt, pt + Vector2(dir.x * f_arm, 0.0), fc, fw, true)
				draw_line(pt, pt + Vector2(0.0, dir.y * f_arm), fc, fw, true)

		# Center FLIR K65 spot-meter corner brackets + crosshairs with dark contrast outline
		for pass_idx in range(2):
			var c := shadow if pass_idx == 0 else col
			var w := (lw + 2.0) if pass_idx == 0 else lw
			for sx: float in [-1.0, 1.0]:
				for sy: float in [-1.0, 1.0]:
					var p := ctr + Vector2(sx * half, sy * half)
					draw_line(p, p + Vector2(-sx * corner, 0.0), c, w, true)
					draw_line(p, p + Vector2(0.0, -sy * corner), c, w, true)
			# Center target hairlines + fine spot-meter circle
			draw_line(ctr + Vector2(-arm, 0.0), ctr + Vector2(-gap, 0.0), c, w, true)
			draw_line(ctr + Vector2(gap, 0.0), ctr + Vector2(arm, 0.0), c, w, true)
			draw_line(ctr + Vector2(0.0, -arm), ctr + Vector2(0.0, -gap), c, w, true)
			draw_line(ctr + Vector2(0.0, gap), ctr + Vector2(0.0, arm), c, w, true)
			draw_arc(ctr, 3.6 if is_pip else 5.2, 0.0, TAU, 18, c, 2.6 if pass_idx == 0 else 1.2, true)
		draw_circle(ctr, 1.6 if is_pip else 2.2, col)

		# Auto-NUC shutter calibration indicator badge (top-left inside corner bracket)
		if nuc_active:
			var npos := Vector2(inset_x + 8.0, inset_y + (16.0 if is_pip else 22.0))
			draw_circle(npos + Vector2(4.0, -4.0), 3.5 if is_pip else 4.5, Color(0.28, 0.96, 0.45, 0.96))
			if font != null:
				var fsize := 10 if is_pip else 13
				draw_string_outline(font, npos + Vector2(12.0, 0.0), "NUC", HORIZONTAL_ALIGNMENT_LEFT, -1, fsize, 3, Color(0.0, 0.0, 0.0, 0.85))
				draw_string(font, npos + Vector2(12.0, 0.0), "NUC", HORIZONTAL_ALIGNMENT_LEFT, -1, fsize, Color(0.50, 1.0, 0.62))


## Human shapes seen through smoke and drywall (33-37 C pure white-hot silhouette), with temperature marker in range.
class _TicVictimOverlay extends Control:
	const HALO := Color(0.84, 0.92, 1.0)
	const BODY := Color(0.95, 0.97, 0.99, 0.95)
	const CORE := Color(1.0, 1.0, 1.0, 0.98)
	## [joint a, joint b, thickness in metres], joints in VictimSearchAndRescue.JOINTS order
	const BONES: Array = [[1, 2, 0.30], [3, 4, 0.11], [4, 5, 0.09], [6, 7, 0.11], [7, 8, 0.09], [9, 10, 0.15], [10, 11, 0.11], [12, 13, 0.15], [13, 14, 0.11]]
	const HEAD_R: float = 0.125

	var is_pip: bool = false
	var sample_rect: Vector4 = Vector4(0.0, 0.0, 1.0, 1.0)
	var marks: Array[Dictionary] = []          # {"uv": PackedVector2Array, "per_m": float, "label": String, "fallback": bool}

	func show_marks(m: Array[Dictionary]) -> void:
		marks = m
		visible = not m.is_empty()
		if visible:
			queue_redraw()

	func _draw() -> void:
		if size.x < 10.0 or size.y < 10.0:
			return
		for m in marks:
			var px: float = float(m["per_m"]) / sample_rect.w * size.y
			if bool(m.get("fallback", false)):
				var c_uv: Vector2 = m["center_uv"]
				var c_pt := Vector2((c_uv.x - sample_rect.x) / sample_rect.z, (c_uv.y - sample_rect.y) / sample_rect.w) * size
				var torso_r := clampf(0.24 * px, 5.0, size.y * 0.28)
				draw_circle(c_pt, torso_r * 1.65, Color(HALO, 0.14))
				draw_circle(c_pt, torso_r * 1.25, Color(HALO, 0.22))
				draw_circle(c_pt, torso_r, BODY)
				draw_circle(c_pt, torso_r * 0.58, CORE)
				var fpts := PackedVector2Array([c_pt])
				if bool(m.get("has_head", false)):
					var h_uv: Vector2 = m["head_uv"]
					var h_pt := Vector2((h_uv.x - sample_rect.x) / sample_rect.z, (h_uv.y - sample_rect.y) / sample_rect.w) * size
					var hr := clampf(HEAD_R * px, 3.0, size.y * 0.16)
					draw_circle(h_pt, hr * 1.45, Color(HALO, 0.20))
					draw_circle(h_pt, hr, CORE)
					fpts.append(h_pt)
				if str(m["label"]) != "":
					_marker(fpts, px, str(m["label"]))
				continue
			var pts := PackedVector2Array()
			for uv: Vector2 in m["uv"]:
				pts.append(Vector2((uv.x - sample_rect.x) / sample_rect.z, (uv.y - sample_rect.y) / sample_rect.w) * size)
			_shape(pts, px * 1.75, Color(HALO, 0.12))
			_shape(pts, px * 1.30, Color(HALO, 0.20))
			_shape(pts, px, BODY)
			_shape(pts, px * 0.58, CORE)
			if str(m["label"]) != "":
				_marker(pts, px, str(m["label"]))

	func _shape(pts: PackedVector2Array, px: float, col: Color) -> void:
		for b: Array in BONES:
			var w := maxf(float(b[2]) * px, 1.5)
			draw_line(pts[b[0]], pts[b[1]], col, w)
			draw_circle(pts[b[0]], w * 0.5, col)
			draw_circle(pts[b[1]], w * 0.5, col)
		draw_circle(pts[0], maxf(HEAD_R * px, 2.0), col)

	func _marker(pts: PackedVector2Array, px: float, text: String) -> void:
		var box := Rect2(pts[0], Vector2.ZERO)
		for p in pts:
			box = box.expand(p)
		box = box.grow(clampf(HEAD_R * px + 5.0, 8.0, 48.0))
		var arm := 6.0 if is_pip else 10.0
		for c: Vector2 in [Vector2(0, 0), Vector2(1, 0), Vector2(0, 1), Vector2(1, 1)]:
			var at := box.position + box.size * c
			var into := Vector2.ONE - c * 2.0
			for pass_i in range(2):
				var col := Color(0.0, 0.0, 0.0, 0.65) if pass_i == 0 else Color(0.92, 0.98, 1.0, 0.95)
				var w := 3.0 if pass_i == 0 else 1.5
				draw_line(at, at + Vector2(into.x * arm, 0.0), col, w)
				draw_line(at, at + Vector2(0.0, into.y * arm), col, w)
		var font := ThemeDB.fallback_font
		if font == null:
			return
		var fsize := 10 if is_pip else 13
		var tw := font.get_string_size(text, HORIZONTAL_ALIGNMENT_LEFT, -1, fsize).x
		var at := Vector2(clampf(box.get_center().x - tw * 0.5, 4.0, maxf(size.x - tw - 4.0, 4.0)), clampf(box.position.y - 5.0, fsize + 2.0, size.y - 4.0))
		draw_string_outline(font, at, text, HORIZONTAL_ALIGNMENT_LEFT, -1, fsize, 4, Color(0.0, 0.0, 0.0, 0.85))
		draw_string(font, at, text, HORIZONTAL_ALIGNMENT_LEFT, -1, fsize, Color(0.96, 0.99, 1.0))


class _NfpaTempBar extends Control:
	var spot_temp_f: float = 68.0
	var is_pip: bool = false

	# Authentic NFPA 1801 TI Basic Plus vertical scale (0 C bottom -> 650 C top):
	#   0.000 - 0.231 (0–150 C):   Crisp white-hot monochrome grayscale
	#   0.231 - 0.462 (150–300 C): Bright NFPA yellow alert band
	#   0.462 - 0.692 (300–450 C): Vivid glowing NFPA orange band
	#   0.692 - 1.000 (> 450 C):   Intense bright NFPA red flame alert band
	const BAR_STOPS := [
		[0.000, Color(0.04, 0.045, 0.05)],  # 0 C (32 F) Cold black
		[0.115, Color(0.46, 0.47, 0.49)],   # 75 C Mid white-hot gray
		[0.230, Color(0.98, 0.99, 1.00)],   # 150 C (302 F) Peak white-hot grayscale
		[0.232, Color(1.00, 0.95, 0.34)],   # 150 C TI Basic Plus Yellow onset
		[0.460, Color(1.00, 0.88, 0.08)],   # 300 C (572 F) Bright Yellow top
		[0.463, Color(1.00, 0.60, 0.05)],   # 300 C TI Basic Plus Orange onset
		[0.690, Color(1.00, 0.34, 0.02)],   # 450 C (842 F) Deep Orange top
		[0.693, Color(0.98, 0.14, 0.09)],   # 450 C TI Basic Plus Bright Red onset
		[1.000, Color(1.00, 0.08, 0.06)],   # 650 C+ (1202 F+)
	]

	func _sample_bar(f: float) -> Color:
		var t := clampf(f, 0.0, 1.0)
		for i in range(BAR_STOPS.size() - 1):
			var a: Array = BAR_STOPS[i]
			var b: Array = BAR_STOPS[i + 1]
			if t <= float(b[0]):
				var u := (t - float(a[0])) / maxf(float(b[0]) - float(a[0]), 0.0001)
				return (a[1] as Color).lerp(b[1] as Color, u)
		return BAR_STOPS[BAR_STOPS.size() - 1][1]

	func _draw() -> void:
		var sz := size
		if sz.x < 10.0 or sz.y < 30.0:
			return
		var bar_w := 10.0 if is_pip else 16.0
		var pad_y := 12.0 if is_pip else 18.0
		var bar_x := sz.x - bar_w - 4.0
		var bar_h := maxf(sz.y - pad_y * 2.0, 20.0)

		# Dark recessed frame behind bar
		draw_rect(Rect2(bar_x - 2.0, pad_y - 2.0, bar_w + 4.0, bar_h + 4.0), Color(0.03, 0.04, 0.06, 0.88), true)

		# Smooth NFPA 1801 TI Basic Plus vertical gradient (bottom = 0 C / 32 F, top = 650 C / 1202 F)
		var segs := 40
		var seg_h := bar_h / float(segs)
		for i in range(segs):
			var frac := float(i) / float(segs - 1)
			var y := pad_y + bar_h - (float(i) + 1.0) * seg_h
			draw_rect(Rect2(bar_x, y, bar_w, seg_h + 0.6), _sample_bar(frac), true)

		draw_rect(Rect2(bar_x, pad_y, bar_w, bar_h), Color(0.88, 0.92, 0.96, 0.78), false, 1.0)

		# Scale ticks aligned strictly to NFPA 1801 TI Basic Plus thresholds (0 C, 150 C, 300 C, 450 C, 650 C)
		var font := ThemeDB.fallback_font
		var fsize := 9 if is_pip else 11
		var ticks: Array = [[1.0, "650°C"], [0.692, "450°C"], [0.462, "300°C"], [0.231, "150°C"], [0.0, "0°C"]] if not is_pip else [[1.0, "650°"], [0.692, "450°"], [0.462, "300°"], [0.231, "150°"], [0.0, "0°C"]]
		for tk: Array in ticks:
			var frac := float(tk[0])
			var ty := pad_y + bar_h * (1.0 - frac)
			draw_line(Vector2(bar_x - 4.0, ty), Vector2(bar_x, ty), Color(0.95, 0.97, 1.0, 0.88), 1.2)
			if font != null:
				draw_string(font, Vector2(0.0, ty + 3.5), str(tk[1]), HORIZONTAL_ALIGNMENT_RIGHT, bar_x - 6.0, fsize, Color(0.95, 0.97, 1.0, 0.94))

		# Live moving temperature caret arrow along left side of bar
		var spot_c := (spot_temp_f - 32.0) / 1.8
		var norm := clampf((spot_c - 0.0) / (650.0 - 0.0), 0.0, 1.0)
		var cy := pad_y + bar_h * (1.0 - norm)
		var tri := PackedVector2Array([
			Vector2(bar_x - 1.0, cy),
			Vector2(bar_x - (7.0 if is_pip else 9.0), cy - (4.0 if is_pip else 5.5)),
			Vector2(bar_x - (7.0 if is_pip else 9.0), cy + (4.0 if is_pip else 5.5)),
		])
		var caret_col := Color.WHITE
		if spot_c >= 450.0:
			caret_col = Color(1.0, 0.18, 0.12)
		elif spot_c >= 300.0:
			caret_col = Color(1.0, 0.52, 0.08)
		elif spot_c >= 150.0:
			caret_col = Color(1.0, 0.92, 0.16)
		draw_colored_polygon(tri, caret_col)


class _BatteryIcon extends Control:
	var pct: float = 94.0

	func _draw() -> void:
		var w := size.x - 4.0
		var h := size.y - 4.0
		if w < 10.0 or h < 6.0:
			return
		var bx := 1.0
		var by := 2.0
		draw_rect(Rect2(bx, by, w - 3.0, h), Color(0.92, 0.96, 1.0, 0.9), false, 1.2)
		draw_rect(Rect2(bx + w - 2.5, by + h * 0.28, 2.5, h * 0.44), Color(0.92, 0.96, 1.0, 0.9), true)
		var bars := clampi(ceili(pct / 25.0), 0, 4)
		var fill_col := Color(0.28, 0.94, 0.45) if pct > 35.0 else Color(1.0, 0.30, 0.20)
		var inner_w := (w - 9.0) / 4.0
		for i in range(bars):
			draw_rect(Rect2(bx + 2.5 + float(i) * (inner_w + 1.0), by + 2.0, maxf(inner_w - 0.5, 1.5), h - 4.0), fill_col, true)


# =============================================================================
# LIFECYCLE & SETUP
# =============================================================================

func _init() -> void:
	layer = 6
	name = "TacticalToolsController"
	_heat_spots.resize(MAX_HEAT_SPOTS)
	for i in range(MAX_HEAT_SPOTS):
		_heat_spots[i] = Vector4.ZERO


func _ready() -> void:
	layer = 6
	if not _is_setup:
		_build_ui_and_audio()


func _exit_tree() -> void:
	if is_instance_valid(_gas_valve_node):
		_gas_valve_node.queue_free()
		_gas_valve_node = null
	clear_all_dynamic_gas_leaks()


func setup(wd: WorldData, fire_eng: Node = null, dispatch_mgr: Node = null, audio_mgr: Node = null) -> void:
	world_data = wd
	fire_engine = fire_eng
	dispatch_manager = dispatch_mgr
	audio_manager = audio_mgr
	if not _is_setup:
		_build_ui_and_audio()
	_is_setup = true
	_sync_tic_visibility()
	_sync_gas_meter_visibility()


func set_extra_sources(crash_phys: Node = null, npcs: Node = null) -> void:
	crash_physics = crash_phys
	living_npcs = npcs


## VictimSearchAndRescue, or anything with get_victim_heat_signatures(). Pass null to disconnect.
func set_victim_rescue_controller(vctrl: Node) -> void:
	victim_rescue = vctrl


func set_camera_override(cam: Camera3D) -> void:
	camera_override = cam


func set_hud_visible(vis: bool) -> void:
	_hud_visible = vis
	visible = vis
	if _root != null:
		_root.visible = vis


func is_hud_visible() -> bool:
	return _hud_visible


# =============================================================================
# 1. THERMAL IMAGING CAMERA (TIC) PUBLIC API
# =============================================================================

func toggle_tic() -> int:
	set_tic_mode((tic_mode + 1) % 3)
	return tic_mode


func set_tic_mode(mode: int) -> void:
	var clamped := clampi(mode, TicMode.OFF, TicMode.FULLSCREEN)
	if clamped == tic_mode and _is_setup:
		_sync_tic_visibility()
		return
	tic_mode = clamped
	if tic_mode == TicMode.OFF:
		concealed_hotspot_detected = false
		_overhaul_hotspot_detected = false
		active_hotspot_count = 0
		_victim_marks.clear()
		_concealed_marks.clear()
		spot_temp_f = AMBIENT_TEMP_F
		spot_temp_c = (AMBIENT_TEMP_F - 32.0) / 1.8
		spot_target_kind = "AMBIENT"
		spot_color_band = "GRAYSCALE"
		_nuc_elapsed = -1.0
		_nuc_pulse = 0.0
	else:
		_nuc_timer = 0.0
	_sync_tic_visibility()
	tic_mode_changed.emit(tic_mode)


func get_tic_mode() -> int:
	return tic_mode


func is_tic_fullscreen() -> bool:
	return tic_mode == TicMode.FULLSCREEN


func trigger_nuc_calibration() -> void:
	_nuc_timer = 0.0
	_nuc_elapsed = 0.0
	_nuc_seed = fmod(_nuc_seed + 1.37, 97.0)


func register_heat_source(id: String, world_pos: Vector3, temp_c: float, radius_m: float = 0.85,
		kind: String = "patient", concealed: bool = false) -> void:
	_custom_heat_sources[id] = {
		"pos": world_pos,
		"temp_c": temp_c,
		"radius_m": maxf(radius_m, 0.25),
		"kind": kind,
		"concealed": concealed,
	}


func unregister_heat_source(id: String) -> void:
	_custom_heat_sources.erase(id)


func clear_custom_heat_sources() -> void:
	_custom_heat_sources.clear()


func get_tic_telemetry() -> Dictionary:
	return {
		"mode": tic_mode,
		"spot_temp_f": spot_temp_f,
		"spot_temp_c": (spot_temp_f - 32.0) / 1.8,
		"spot_target_kind": spot_target_kind,
		"spot_color_band": spot_color_band,
		"max_temp_f": max_visible_temp_f,
		"concealed_hotspot": concealed_hotspot_detected,
		"overhaul_hotspot": _overhaul_hotspot_detected,
		"concealed_marks_count": _concealed_marks.size(),
		"hotspot_count": active_hotspot_count,
		"heat_spots": _heat_spots.duplicate(),
		"battery_pct": battery_pct,
		"victims_in_view": _victim_marks.size(),
		"nuc_active": _nuc_pulse > 0.01,
	}


# =============================================================================
# 2. 4-GAS DETECTOR & INTERACTIVE GAS MAIN SHUTOFF PUBLIC API
# =============================================================================

func toggle_gas_meter() -> bool:
	gas_meter_manual_visible = not gas_meter_manual_visible
	_sync_gas_meter_visibility()
	gas_meter_toggled.emit(gas_meter_visible)
	return gas_meter_visible


func set_gas_meter_visible(vis: bool) -> void:
	gas_meter_manual_visible = vis
	_sync_gas_meter_visibility()
	gas_meter_toggled.emit(gas_meter_visible)


func is_gas_meter_visible() -> bool:
	return gas_meter_visible


func start_gas_leak_incident(world_pos: Vector3, address: String = "") -> Node3D:
	gas_leak_active = true
	gas_valve_closed = false
	peak_lel_pct = 0.0
	gas_leak_pos = world_pos
	gas_leak_address = address if not address.is_empty() else (
		world_data.find_nearest_street(world_pos.x, world_pos.z) if world_data != null else "SE Portland FMA 09"
	)
	_valve_target_angle = 0.0
	_valve_current_angle = 0.0
	var valve_pos := _compute_valve_edge_position(world_pos)
	_spawn_or_place_gas_valve(valve_pos)
	_sync_gas_meter_visibility()
	return _gas_valve_node


func clear_gas_leak_incident() -> void:
	gas_leak_active = false
	gas_valve_closed = false
	gas_leak_address = ""
	if is_instance_valid(_gas_valve_node):
		_gas_valve_node.queue_free()
		_gas_valve_node = null
		_valve_handle_pivot = null
		_valve_ring_mesh = null
		_valve_ring_mat = null
		_valve_hiss_mesh = null
	_sync_gas_meter_visibility()


func get_gas_valve_node() -> Node3D:
	return _gas_valve_node if is_instance_valid(_gas_valve_node) else null


func _valve_world_pos() -> Vector3:
	if not is_instance_valid(_gas_valve_node):
		return gas_leak_pos
	return _gas_valve_node.global_position if _gas_valve_node.is_inside_tree() else _gas_valve_node.position


## A building meter has been sheared off. `valve_pos` is where its curb valve goes. Registering an id again replaces it.
func register_dynamic_gas_leak(id: int, pos: Vector3, addr: String, valve_pos: Vector3) -> void:
	clear_dynamic_gas_leak(id)
	var leak := {"pos": pos, "addr": addr, "valve_pos": valve_pos, "closed": false, "burning": false}
	leak.merge(_build_curb_valve(valve_pos))
	_dynamic_leaks[id] = leak
	_update_dynamic_near()


## Forgets a leak and removes its curb valve.
func clear_dynamic_gas_leak(id: int) -> void:
	if not _dynamic_leaks.has(id):
		return
	var node: Variant = _dynamic_leaks[id]["node"]
	if is_instance_valid(node):
		(node as Node).queue_free()
	_dynamic_leaks.erase(id)
	_settle_if_gas_stopped()
	_update_dynamic_near()


func clear_all_dynamic_gas_leaks() -> void:
	for id: int in _dynamic_leaks.keys():
		clear_dynamic_gas_leak(id)


## A lit jet burns its own gas: far less LEL around it, but carbon monoxide instead.
func set_dynamic_gas_leak_burning(id: int, burning: bool) -> void:
	if _dynamic_leaks.has(id):
		_dynamic_leaks[id]["burning"] = burning


func has_open_dynamic_leak() -> bool:
	for leak: Dictionary in _dynamic_leaks.values():
		if not bool(leak["closed"]):
			return true
	return false


func get_open_dynamic_leak_ids() -> Array[int]:
	var out: Array[int] = []
	for id: int in _dynamic_leaks:
		if not bool(_dynamic_leaks[id]["closed"]):
			out.append(id)
	return out


func _any_gas_flowing() -> bool:
	return (gas_leak_active and not gas_valve_closed) or has_open_dynamic_leak()


## The LEL reading and its alarm stop at once when the last open source is shut.
func _settle_if_gas_stopped() -> void:
	if _any_gas_flowing():
		return
	var prev_alarm := gas_alarm_active
	lel_pct = pyrolysis_lel_pct if pyrolysis_lel_pct >= 0.5 else 0.0
	gas_alarm_active = (
		lel_pct >= GAS_ALARM_LEL_THRESHOLD
		or co_ppm >= GAS_ALARM_CO_THRESHOLD
		or o2_pct < GAS_ALARM_O2_THRESHOLD
		or o2_pct > GAS_ALARM_O2_HIGH
		or hcn_ppm >= GAS_ALARM_HCN_THRESHOLD
		or h2s_ppm >= GAS_ALARM_H2S_TWA
	)
	if not gas_alarm_active:
		gas_alarm_tier = "NORMAL"
	if prev_alarm != gas_alarm_active:
		gas_alarm_state_changed.emit(gas_alarm_active, lel_pct)
	_refresh_gas_meter_ui()


func _update_dynamic_near() -> void:
	var near := false
	var actor := _resolve_actor_position()
	for leak: Dictionary in _dynamic_leaks.values():
		if not bool(leak["closed"]) and _flat_dist(actor, leak["pos"]) < DYNAMIC_LEAK_SHOW_M:
			near = true
			break
	if near != _dynamic_near:
		_dynamic_near = near
		_sync_gas_meter_visibility()


static func _flat_dist(a: Vector3, b: Vector3) -> float:
	return Vector2(a.x - b.x, a.z - b.z).length()


## Id of the closest open curb valve in reach, or -1.
func _dynamic_valve_in_reach(player_pos: Vector3, reach: float) -> int:
	var best := -1
	var best_d := reach
	for id: int in _dynamic_leaks:
		var leak: Dictionary = _dynamic_leaks[id]
		var vpos: Vector3 = leak["valve_pos"]
		var d := _flat_dist(player_pos, vpos)
		if not bool(leak["closed"]) and d <= best_d and absf(player_pos.y - vpos.y) <= 3.5:
			best = id
			best_d = d
	return best


## True when the BOEC incident's own valve is open, in reach, and no farther than curb valve `dyn_id`.
func _incident_valve_first(player_pos: Vector3, dyn_id: int) -> bool:
	if not gas_leak_active or gas_valve_closed or not is_instance_valid(_gas_valve_node):
		return false
	var d := _flat_dist(player_pos, _valve_world_pos())
	return d <= GAS_VALVE_INTERACT_RANGE_M and d <= _flat_dist(player_pos, _dynamic_leaks[dyn_id]["valve_pos"])


func get_gas_valve_prompt(player_pos: Vector3) -> Dictionary:
	var dyn := _dynamic_valve_in_reach(player_pos, GAS_VALVE_INTERACT_RANGE_M)
	if dyn >= 0 and not _incident_valve_first(player_pos, dyn):
		var leak: Dictionary = _dynamic_leaks[dyn]
		return {
			"found": true,
			"prompt": "[E] Close Curb Gas Shutoff — %s" % str(leak["addr"]),
			"pos": leak["valve_pos"],
			"node": leak["node"],
			"meter_id": dyn,
		}
	if not gas_leak_active or gas_valve_closed or not is_instance_valid(_gas_valve_node):
		return {"found": false, "prompt": "", "pos": Vector3.ZERO, "node": null}
	var vpos := _valve_world_pos()
	var dist := Vector2(player_pos.x - vpos.x, player_pos.z - vpos.z).length()
	var vert := absf(player_pos.y - vpos.y)
	if dist <= GAS_VALVE_INTERACT_RANGE_M and vert <= 3.5:
		return {
			"found": true,
			"prompt": "[E] Shut Off NW Natural Gas Main Valve",
			"pos": vpos,
			"node": _gas_valve_node,
		}
	return {"found": false, "prompt": "", "pos": vpos, "node": _gas_valve_node}


## Closes the nearest open valve in reach. "meter_id" is the ruptured building meter it fed, or -1 for the BOEC incident.
func shut_off_gas_valve(player_pos: Vector3) -> Dictionary:
	var dyn := _dynamic_valve_in_reach(player_pos, GAS_VALVE_INTERACT_RANGE_M + 0.5)
	if dyn >= 0 and not _incident_valve_first(player_pos, dyn):
		return _shut_dynamic_valve(dyn)
	if not gas_leak_active or not is_instance_valid(_gas_valve_node):
		return {"did": "", "message": ""}
	if gas_valve_closed:
		return {"did": "already_closed", "message": "Gas main valve already shut off."}
	var vpos := _valve_world_pos()
	var dist := Vector2(player_pos.x - vpos.x, player_pos.z - vpos.z).length()
	if dist > GAS_VALVE_INTERACT_RANGE_M + 0.5:
		return {"did": "", "message": ""}

	# Rotate brass quarter-turn curb shutoff valve 90 degrees closed!
	gas_valve_closed = true
	_valve_target_angle = PI * 0.5
	_valve_current_angle = PI * 0.5
	if is_instance_valid(_valve_handle_pivot):
		_valve_handle_pivot.rotation.y = _valve_current_angle
	if is_instance_valid(_valve_hiss_mesh):
		_valve_hiss_mesh.visible = false
	if _valve_ring_mat != null:
		_valve_ring_mat.albedo_color = Color(0.18, 0.94, 0.48, 0.55)
		_valve_ring_mat.emission = Color(0.12, 0.92, 0.45)

	# Immediately silence LEL alarm & clear LEL reading toward 0% (unless a ruptured building meter is still open)
	_settle_if_gas_stopped()
	_play_valve_clunk_sfx()

	gas_leak_mitigated.emit(gas_leak_address)
	return {
		"did": "shut_off",
		"meter_id": -1,
		"message": "Gas main secured — LEL dropping to 0%!",
	}


func _shut_dynamic_valve(id: int) -> Dictionary:
	var leak: Dictionary = _dynamic_leaks[id]
	leak["closed"] = true
	leak["burning"] = false
	if is_instance_valid(leak["pivot"]):
		(leak["pivot"] as Node3D).rotation.y = PI * 0.5
	var ring_mat: StandardMaterial3D = leak["ring_mat"]
	ring_mat.albedo_color = Color(0.18, 0.94, 0.48, 0.55)
	ring_mat.emission = Color(0.12, 0.92, 0.45)
	ring_mat.emission_energy_multiplier = 0.45
	_settle_if_gas_stopped()
	_update_dynamic_near()
	_play_valve_clunk_sfx()
	dynamic_gas_leak_secured.emit(id, str(leak["addr"]))
	return {
		"did": "shut_off",
		"meter_id": id,
		"message": "Curb valve closed — gas secured at %s" % str(leak["addr"]),
	}


func get_gas_readings() -> Dictionary:
	return {
		"lel_pct": lel_pct,
		"co_ppm": co_ppm,
		"o2_pct": o2_pct,
		"hcn_ppm": hcn_ppm,
		"h2s_ppm": h2s_ppm,
		"pyrolysis_lel_pct": pyrolysis_lel_pct,
		"backdraft_lel_surge": backdraft_lel_surge,
		"peak_lel_pct": peak_lel_pct,
		"peak_co_ppm": peak_co_ppm,
		"peak_hcn_ppm": peak_hcn_ppm,
		"min_o2_pct": min_o2_pct,
		"alarm_tier": gas_alarm_tier,
		"alarm_active": gas_alarm_active,
		"gas_leak_active": gas_leak_active,
		"valve_closed": gas_valve_closed,
		"address": gas_leak_address,
		"open_dynamic_leaks": get_open_dynamic_leak_ids().size(),
	}


# =============================================================================
# FRAME LOOP (Zero cost when TIC is OFF and no gas leak / meter active!)
# =============================================================================

func _process(delta: float) -> void:
	var dt := minf(delta, 0.1)
	_clock += dt

	# Auto-discover optional sibling scene sources once if main.gd didn't pass them
	if not _auto_scan_done and is_inside_tree():
		_auto_scan_done = true
		_discover_optional_scene_nodes()

	# Periodically check DispatchManager for newly triggered BOEC Natural Gas Leak calls (4 Hz)
	_dispatch_poll_timer += dt
	if _dispatch_poll_timer >= 0.25:
		_dispatch_poll_timer = 0.0
		_poll_dispatch_for_gas_leak()
		if not _dynamic_leaks.is_empty():
			_update_dynamic_near()

	for leak: Dictionary in _dynamic_leaks.values():
		if not bool(leak["closed"]) and is_instance_valid(leak["ring"]):
			var beat := 0.5 + 0.5 * sin(_clock * 5.2)
			(leak["ring_mat"] as StandardMaterial3D).emission_energy_multiplier = 1.1 + 1.4 * beat
			(leak["ring"] as Node3D).scale = Vector3(1.0 + 0.08 * beat, 1.0, 1.0 + 0.08 * beat)

	# Animate subtle highlight ring / handle on active NW Natural Gas Main Valve
	if is_instance_valid(_gas_valve_node):
		if is_instance_valid(_valve_handle_pivot) and absf(_valve_current_angle - _valve_target_angle) > 0.002:
			_valve_current_angle = move_toward(_valve_current_angle, _valve_target_angle, dt * 6.0)
			_valve_handle_pivot.rotation.y = _valve_current_angle
		if is_instance_valid(_valve_ring_mesh) and _valve_ring_mat != null:
			var pulse := 0.55 + 0.45 * sin(_clock * (5.2 if not gas_valve_closed else 1.8))
			_valve_ring_mat.emission_energy_multiplier = (1.1 + 1.4 * pulse) if not gas_valve_closed else 0.45
			var s := 1.0 + 0.08 * pulse if not gas_valve_closed else 0.92
			_valve_ring_mesh.scale = Vector3(s, 1.0, s)

	# 1. TIC update — STRICTLY SKIPPED when OFF (0.00 ms GPU & CPU cost!)
	if tic_mode != TicMode.OFF:
		update_tic_frame(dt)

	# 2. 4-Gas Detector update (only when visible or gas leak active!)
	if gas_meter_visible or gas_leak_active or _dynamic_near:
		var actor_pos := _resolve_actor_position()
		update_gas_readings(actor_pos, dt)


# =============================================================================
# TIC HEAT-SOURCE PROJECTION & TELEMETRY
# =============================================================================

func update_tic_frame(delta: float, cam_arg: Camera3D = null) -> Dictionary:
	if tic_mode == TicMode.OFF:
		return get_tic_telemetry()

	var cam := cam_arg if cam_arg != null else _get_active_camera()
	var vp_size := Vector2(1600.0, 960.0)
	if is_inside_tree() and get_viewport() != null:
		var r := get_viewport().get_visible_rect().size
		if r.x > 16.0 and r.y > 16.0:
			vp_size = r
	var aspect := vp_size.x / maxf(vp_size.y, 1.0)

	# Slow realistic battery drain (~0.015%/s) + periodic FLIR K65 auto-NUC shutter calibration pulse
	battery_pct = maxf(18.0, battery_pct - delta * 0.015)
	_nuc_timer += delta
	if _nuc_elapsed < 0.0 and _nuc_timer >= NUC_INTERVAL_SEC:
		trigger_nuc_calibration()
	if _nuc_elapsed >= 0.0:
		_nuc_elapsed += delta
		if _nuc_elapsed >= NUC_DURATION_SEC:
			_nuc_elapsed = -1.0
			_nuc_pulse = 0.0
		else:
			_nuc_pulse = clampf(_nuc_elapsed / NUC_DURATION_SEC, 0.0, 1.0)
	else:
		_nuc_pulse = 0.0

	# Collect all candidate 3D heat sources into _candidates
	_candidates.clear()
	_gather_fire_engine_heat_sources()
	_gather_dispatch_heat_sources()
	_gather_scene_patient_and_vehicle_sources()
	_gather_custom_heat_sources()
	_gather_victim_heat_sources()
	_victim_marks.clear()
	_concealed_marks.clear()

	# Project candidates into screen UV space & prioritize concealed attic/wall-void overhaul hotspots + victims
	var chosen_concealed: Array[Dictionary] = []
	var chosen_general: Array[Dictionary] = []
	var chosen_victims: Array[Dictionary] = []
	var best_spot_temp_f := AMBIENT_TEMP_F + sin(_clock * 1.3) * 0.4
	var best_spot_kind := "AMBIENT"
	var peak_visible_f := best_spot_temp_f
	var saw_concealed := false
	var saw_overhaul := false

	if cam != null and is_instance_valid(cam):
		var cam_xf := cam.global_transform if cam.is_inside_tree() else cam.transform
		var cam_pos := cam_xf.origin
		var cam_fwd := -cam_xf.basis.z

		# 1. Sample live CFAST two-zone gas layer / ceiling jet / attic thermal stratification along center ray!
		var cfast_spot := _sample_cfast_spot_temp(cam_pos, cam_fwd)
		if bool(cfast_spot.get("hit", false)):
			var cfast_f := clampf(float(cfast_spot["temp_c"]) * 1.8 + 32.0, 32.0, MAX_TEMP_F)
			if cfast_f > best_spot_temp_f:
				best_spot_temp_f = cfast_f
				best_spot_kind = str(cfast_spot["kind"])
			peak_visible_f = maxf(peak_visible_f, cfast_f)

		# 2. Evaluate all projected 3D heat sources (fire seat, concealed attic/wall-void overhaul pockets, victims, vehicles)
		for src: Dictionary in _candidates:
			var wpos: Vector3 = src["pos"]
			var to_src := wpos - cam_pos
			var dist := to_src.length()
			if dist < 0.25 or dist > 260.0:
				continue
			var dir := to_src / dist
			var align := cam_fwd.dot(dir)
			if align <= 0.08:
				continue

			var uv := _project_world_to_uv(cam, wpos, vp_size)
			# Accept hotspots inside or near screen edges so large plumes bleed onto edge cleanly
			if uv.x < -0.22 or uv.x > 1.22 or uv.y < -0.22 or uv.y > 1.22:
				continue

			var temp_c: float = float(src["temp_c"])
			var temp_f := clampf(temp_c * 1.8 + 32.0, 32.0, MAX_TEMP_F)
			var is_concealed: bool = bool(src["concealed"])
			var kind: String = str(src["kind"])
			var is_overhaul := (kind == "overhaul_hotspot" or kind == "wall_void" or kind == "attic_void" or kind == "smoldering_void")
			var is_human := (kind == "victim" or kind == "victim_head" or kind == "patient" or kind == "person")
			var intensity := _temp_to_thermal_intensity(temp_c, kind, is_concealed)
			var radius_m: float = float(src["radius_m"])
			var rad_uv := clampf((radius_m * 0.62) / maxf(dist, 1.4), 0.024, 0.24)

			# Concealed attic / wall-void / overhaul hotspot visibility check (within active TIC viewfinder)
			var in_view := _uv_in_active_tic_frame(uv)
			if (is_concealed or is_overhaul) and in_view and dist < 65.0 and intensity >= 0.52:
				if is_concealed:
					saw_concealed = true
				if is_overhaul:
					saw_overhaul = true
					saw_concealed = true
				if _concealed_marks.size() < 6:
					var htag := "OVERHAUL" if kind == "overhaul_hotspot" else ("WALL VOID" if kind == "wall_void" else ("ATTIC" if kind == "attic_fire" or kind == "attic_void" else "VOID"))
					_concealed_marks.append({
						"uv": uv,
						"rad": rad_uv,
						"temp_c": temp_c,
						"tag": htag,
						"is_overhaul": is_overhaul,
					})

			if in_view:
				peak_visible_f = maxf(peak_visible_f, temp_f)

			# Center reticle spot temperature measurement (center UV = (0.5, 0.5))
			var d_ret := (uv - Vector2(0.5, 0.5)) * Vector2(aspect, 1.0)
			var ret_d := d_ret.length()
			var overlap := exp(-(ret_d * ret_d) / maxf(rad_uv * rad_uv * 1.15, 0.0008))
			# Also account for close direct angular look-at (helps tight attic cells & headless math)
			var ang_overlap := smoothstep(0.955, 0.996, align) * clampf(1.0 - dist / 55.0, 0.0, 1.0)
			var spot_w := maxf(overlap, ang_overlap * 0.85)
			if spot_w > 0.04:
				# Physically accurate atmospheric IR attenuation on delta above ambient (preserves 33-37 C human accuracy!)
				var smoke_atten := clampf(1.0 - dist * 0.004, 0.78, 1.0)
				var atten_f := AMBIENT_TEMP_F + (temp_f - AMBIENT_TEMP_F) * smoke_atten
				var measured_f := lerpf(AMBIENT_TEMP_F, atten_f, clampf(spot_w, 0.0, 1.0))
				if is_human and ret_d < 0.065 and best_spot_temp_f < 140.0:
					# Direct reticle lock onto warm human body in cool/smoky room reads crisp 33-37 C cleanly
					best_spot_temp_f = maxf(best_spot_temp_f, atten_f)
					best_spot_kind = "VICTIM"
				elif measured_f > best_spot_temp_f:
					best_spot_temp_f = measured_f
					best_spot_kind = _spot_label_for_kind(kind, is_concealed)

			var score := intensity * (2.0 if (is_concealed or is_overhaul) else 1.0) * (1.0 / (0.35 + ret_d * 2.2)) * (1.0 / (1.0 + dist * 0.06))
			var item := {
				"uv": uv,
				"rad": rad_uv,
				"intensity": intensity,
				"score": score,
			}
			if kind == "victim" or kind == "victim_head":
				chosen_victims.append(item)
			elif is_concealed or is_overhaul:
				chosen_concealed.append(item)
			else:
				chosen_general.append(item)

		_project_victims(cam, cam_xf, vp_size)

	chosen_concealed.sort_custom(func(a: Dictionary, b: Dictionary) -> bool: return float(a["score"]) > float(b["score"]))
	chosen_general.sort_custom(func(a: Dictionary, b: Dictionary) -> bool: return float(a["score"]) > float(b["score"]))

	# Reserve up to 4 slots for concealed attic/overhaul hotspots so room flames never crowd out hidden extension!
	# A victim's torso always gets a slot: nobody is missed because the room around them is burning.
	var filled := 0
	for it: Dictionary in chosen_victims:
		if filled >= 2:
			break
		var uv: Vector2 = it["uv"]
		_heat_spots[filled] = Vector4(uv.x, uv.y, float(it["rad"]), float(it["intensity"]))
		filled += 1
	var max_c := mini(chosen_concealed.size(), 4)
	for i in range(max_c):
		var it := chosen_concealed[i]
		var uv: Vector2 = it["uv"]
		_heat_spots[filled] = Vector4(uv.x, uv.y, float(it["rad"]), float(it["intensity"]))
		filled += 1
	for it: Dictionary in chosen_general:
		if filled >= MAX_HEAT_SPOTS:
			break
		var uv: Vector2 = it["uv"]
		_heat_spots[filled] = Vector4(uv.x, uv.y, float(it["rad"]), float(it["intensity"]))
		filled += 1
	# Backfill remaining slots with any extra concealed cells
	for i in range(max_c, chosen_concealed.size()):
		if filled >= MAX_HEAT_SPOTS:
			break
		var it := chosen_concealed[i]
		var uv: Vector2 = it["uv"]
		_heat_spots[filled] = Vector4(uv.x, uv.y, float(it["rad"]), float(it["intensity"]))
		filled += 1
	active_hotspot_count = filled
	for i in range(filled, MAX_HEAT_SPOTS):
		_heat_spots[i] = Vector4.ZERO

	# Smooth spot temp response (~140ms thermal detector response time, immediate snap if delta >= 0.08)
	var blend := clampf(1.0 - exp(-maxf(delta, 0.016) * 14.0), 0.25, 1.0)
	spot_temp_f = clampf(lerpf(spot_temp_f, best_spot_temp_f, blend), 32.0, MAX_TEMP_F)
	spot_temp_c = (spot_temp_f - 32.0) / 1.8
	spot_target_kind = best_spot_kind
	spot_color_band = ti_basic_plus_band(spot_temp_c)
	max_visible_temp_f = clampf(peak_visible_f, AMBIENT_TEMP_F, MAX_TEMP_F)
	concealed_hotspot_detected = saw_concealed
	_overhaul_hotspot_detected = saw_overhaul

	# Push updated uniforms to active TIC ShaderMaterial
	var active_mat := _tic_pip_mat if tic_mode == TicMode.PIP else _tic_full_mat
	if active_mat != null:
		active_mat.set_shader_parameter("heat_spots", _heat_spots)
		active_mat.set_shader_parameter("aspect_ratio", aspect)
		active_mat.set_shader_parameter("nuc_pulse", _nuc_pulse)
		active_mat.set_shader_parameter("nuc_seed", _nuc_seed)

	_refresh_tic_ui()
	return get_tic_telemetry()


static func _spot_label_for_kind(kind: String, concealed: bool) -> String:
	match kind:
		"victim", "victim_head", "patient", "person":
			return "VICTIM"
		"overhaul_hotspot":
			return "OVERHAUL VOID"
		"wall_void", "smoldering_void":
			return "WALL VOID"
		"attic_fire", "attic_void":
			return "ATTIC VOID" if concealed else "ATTIC FIRE"
		"room_fire", "dispatch_fire":
			return "FIRE SEAT"
		"vehicle_fire":
			return "VEHICLE FIRE"
		_:
			return "HOTSPOT" if concealed else "SURFACE"


## Samples the live CFAST two-zone gas layer / ceiling jet / attic temperature along the TIC center sightline.
func _sample_cfast_spot_temp(cam_pos: Vector3, cam_fwd: Vector3) -> Dictionary:
	var miss := {"hit": false, "temp_c": 20.0, "kind": "AMBIENT"}
	if fire_engine == null or not is_instance_valid(fire_engine):
		return miss
	if not fire_engine.has_method("get_active_compartment_info") or not fire_engine.has_method("get_vvdc_state"):
		return miss
	var info: Dictionary = fire_engine.call("get_active_compartment_info")
	if not (bool(info.get("active", false)) or bool(info.get("extinguished", false))):
		return miss
	var gas: Dictionary = fire_engine.call("get_vvdc_state")
	if gas.is_empty():
		var zd: Variant = fire_engine.get("zone_dynamics")
		if zd is Object and (zd as Object).has_method("get_vvdc_state"):
			gas = (zd as Object).call("get_vvdc_state")
	if gas.is_empty():
		return miss

	var frame: Transform3D = info["frame"]
	var half: Vector2 = info["half"]
	var room_h := maxf(float(info.get("ceiling_y", 2.65)) - float(info.get("floor_y", 0.0)), 2.0)
	var attic_h := 1.6
	var inv := frame.affine_inverse()
	var ro := inv * cam_pos
	var rd := (inv.basis * cam_fwd).normalized()

	# Pure scalar ray-AABB slab intersection against compartment + attic thermal box
	var bmin := Vector3(-half.x, 0.0, -half.y)
	var bmax := Vector3(half.x, room_h + attic_h, half.y)
	var t_enter := -1e9
	var t_exit := 1e9
	for axis in range(3):
		var o_a: float = ro[axis]
		var d_a: float = rd[axis]
		var lo: float = bmin[axis]
		var hi: float = bmax[axis]
		if absf(d_a) < 1e-6:
			if o_a < lo or o_a > hi:
				return miss
		else:
			var t0 := (lo - o_a) / d_a
			var t1 := (hi - o_a) / d_a
			if t0 > t1:
				var tmp := t0
				t0 = t1
				t1 = tmp
			t_enter = maxf(t_enter, t0)
			t_exit = minf(t_exit, t1)
			if t_enter > t_exit:
				return miss
	if t_exit < 0.05 or t_enter > 35.0:
		return miss

	var t_sample := minf(t_exit * 0.65, 3.8) if t_enter <= 0.0 else lerpf(t_enter, minf(t_exit, t_enter + 4.0), 0.35)
	var hit_pt := ro + rd * t_sample
	var y_rel := clampf(hit_pt.y, 0.0, room_h + attic_h)
	var temp_upper := float(gas.get("temp_upper_c", 20.0))
	var temp_lower := float(gas.get("temp_lower_c", 20.0))
	var ceil_jet := float(gas.get("ceiling_jet_c", temp_upper))
	var surf_c := float(gas.get("surface_temp_c", temp_lower))
	var attic_c := float(gas.get("attic_temp_c", 20.0))
	var layer_y := float(gas.get("layer_interface_y", room_h * 0.8))

	var tc := 20.0
	var kind := "LOWER LAYER"
	if y_rel > room_h + 0.05 and attic_c > 45.0:
		# Aiming up into attic void space above ceiling drywall
		tc = maxf(temp_upper * 0.85, attic_c * 0.82)
		kind = "ATTIC VOID"
	elif y_rel >= room_h - 0.35 and maxf(ceil_jet, temp_upper) > 40.0:
		tc = maxf(ceil_jet, temp_upper)
		kind = "CEILING JET" if ceil_jet > temp_upper + 15.0 else "GAS LAYER"
	else:
		var upper_w := smoothstep(layer_y - 0.25, layer_y + 0.25, y_rel)
		tc = lerpf(temp_lower, temp_upper, upper_w)
		if upper_w >= 0.45:
			kind = "GAS LAYER"
		elif rd.y < -0.22 and surf_c > tc + 18.0:
			tc = lerpf(tc, surf_c, 0.65)
			kind = "FLOOR / FUEL"
		else:
			kind = "LOWER LAYER"

	if tc <= 23.0:
		return miss
	var dist_atten := clampf(1.0 - maxf(t_enter, 0.0) * 0.005, 0.78, 1.0)
	tc = 20.0 + (tc - 20.0) * dist_atten
	return {"hit": true, "temp_c": tc, "kind": kind}


func _project_world_to_uv(cam: Camera3D, world_pos: Vector3, vp_size: Vector2) -> Vector2:
	# Primary path: native Camera3D.unproject_position() into viewport pixel coordinates
	if cam.is_inside_tree() and cam.get_viewport() != null:
		var screen_pt := cam.unproject_position(world_pos)
		if is_finite(screen_pt.x) and is_finite(screen_pt.y) and vp_size.x > 16.0 and vp_size.y > 16.0:
			var uv := Vector2(screen_pt.x / vp_size.x, screen_pt.y / vp_size.y)
			if absf(uv.x) < 10.0 and absf(uv.y) < 10.0:
				return uv
	# Analytical perspective fallback (guarantees exact projection even in minimal headless scenes)
	var cam_xf := cam.global_transform if cam.is_inside_tree() else cam.transform
	var local := cam_xf.affine_inverse() * world_pos
	var depth := maxf(-local.z, 0.05)
	var tan_half := tan(deg_to_rad(cam.fov * 0.5))
	var aspect := vp_size.x / maxf(vp_size.y, 1.0)
	var ndc_x := local.x / (depth * tan_half * aspect)
	var ndc_y := local.y / (depth * tan_half)
	return Vector2(0.5 + ndc_x * 0.5, 0.5 - ndc_y * 0.5)


func _uv_in_active_tic_frame(uv: Vector2) -> bool:
	if tic_mode == TicMode.PIP:
		return (
			uv.x >= PIP_SAMPLE_RECT.x - 0.06 and uv.x <= PIP_SAMPLE_RECT.x + PIP_SAMPLE_RECT.z + 0.06
			and uv.y >= PIP_SAMPLE_RECT.y - 0.06 and uv.y <= PIP_SAMPLE_RECT.y + PIP_SAMPLE_RECT.w + 0.06
		)
	return uv.x >= -0.05 and uv.x <= 1.05 and uv.y >= -0.05 and uv.y <= 1.05


func _temp_to_thermal_intensity(temp_c: float, kind: String, concealed: bool) -> float:
	if kind == "victim" or kind == "victim_head":
		# Warm 33–37 C human body: unmistakable peak white-hot monochrome (strictly below 0.52 / 150 C yellow threshold!)
		var body_t := clampf((temp_c - VICTIM_TEMP_MIN_C) / maxf(VICTIM_TEMP_MAX_C - VICTIM_TEMP_MIN_C, 0.5), 0.0, 1.0)
		return lerpf(0.478, 0.506, body_t) if kind == "victim" else lerpf(0.450, 0.482, body_t)
	if kind == "patient" or kind == "person":
		# Warm human body (33–37 C / 91–99 F): crisp white-hot through blinding black smoke
		return clampf(0.468 + (temp_c - VICTIM_TEMP_MIN_C) * 0.0085, 0.455, 0.508)
	# Exact NFPA 1801 TI Basic Plus thresholds:
	#     0 - 150 C (32 - 302 F)  -> 0.06 .. 0.515 (crisp white-hot monochrome grayscale)
	#   150 - 300 C (302 - 572 F) -> 0.52 .. 0.680 (bright NFPA yellow)
	#   300 - 450 C (572 - 842 F) -> 0.68 .. 0.840 (vivid NFPA orange)
	#       > 450 C (> 842 F)     -> 0.84 .. 1.000 (intense bright red)
	var base := 0.06
	if temp_c < TI_GRAYSCALE_MAX_C:
		base = lerpf(0.06, 0.515, clampf((temp_c - TI_SCALE_MIN_C) / (TI_GRAYSCALE_MAX_C - TI_SCALE_MIN_C), 0.0, 1.0))
	elif temp_c < TI_YELLOW_MAX_C:
		base = lerpf(0.52, 0.68, (temp_c - TI_GRAYSCALE_MAX_C) / (TI_YELLOW_MAX_C - TI_GRAYSCALE_MAX_C))
	elif temp_c < TI_ORANGE_MAX_C:
		base = lerpf(0.68, 0.84, (temp_c - TI_YELLOW_MAX_C) / (TI_ORANGE_MAX_C - TI_YELLOW_MAX_C))
	else:
		base = lerpf(0.84, 1.00, clampf((temp_c - TI_ORANGE_MAX_C) / 220.0, 0.0, 1.0))
	if kind == "overhaul_hotspot" or kind == "wall_void" or kind == "attic_void" or kind == "smoldering_void":
		# Hidden/exposed overhaul pockets (~180-420 C) show unmistakably in yellow-orange thermal alert!
		return clampf(maxf(base, 0.60), 0.58, 0.96)
	if concealed:
		# Concealed attic fires bleed unmistakably through drywall in yellow/orange/crimson!
		return clampf(maxf(base, 0.62), 0.60, 0.96)
	return clampf(base, 0.06, 1.0)


func _gather_fire_engine_heat_sources() -> void:
	if fire_engine == null or not is_instance_valid(fire_engine):
		return
	var raw_cells: Variant = fire_engine.get("cells")
	if typeof(raw_cells) != TYPE_ARRAY:
		return
	var cells_arr: Array = raw_cells
	for c_var: Variant in cells_arr:
		if typeof(c_var) != TYPE_DICTIONARY:
			continue
		var c: Dictionary = c_var
		var temp_c := float(c.get("temp_c", 22.0))
		var inten := float(c.get("intensity", 0.0))
		var burning := bool(c.get("burning", false))
		if not burning and temp_c < 95.0 and inten < 0.04:
			continue
		var layer_i := int(c.get("layer", 0))
		var is_open := bool(c.get("open", false))
		var is_concealed := (layer_i == 1 and not is_open)
		var eff_temp_c := maxf(temp_c, 280.0 + inten * 490.0) if burning else temp_c
		var pos: Vector3 = c.get("pos", Vector3.ZERO)
		_candidates.append({
			"pos": pos,
			"temp_c": eff_temp_c,
			"radius_m": 1.65 if is_concealed else 1.45,
			"kind": "attic_fire" if layer_i == 1 else "room_fire",
			"concealed": is_concealed,
		})


func _gather_dispatch_heat_sources() -> void:
	if dispatch_manager == null or not is_instance_valid(dispatch_manager):
		return
	var call_var: Variant = dispatch_manager.get("active_call")
	if typeof(call_var) != TYPE_DICTIONARY:
		return
	var call: Dictionary = call_var
	if call.is_empty() or _is_gas_leak_call(call):
		return
	var found_actor_patient := false
	var actors_var: Variant = dispatch_manager.get("_actors")
	if typeof(actors_var) == TYPE_ARRAY:
		for act: Variant in (actors_var as Array):
			if typeof(act) == TYPE_OBJECT and is_instance_valid(act) and str(act.get("role")) == "patient":
				var n3 := act.get("root") as Node3D
				if n3 != null and is_instance_valid(n3):
					var ppos := n3.global_position if n3.is_inside_tree() else n3.position
					_candidates.append({
						"pos": ppos + Vector3(0.0, 0.55, 0.0),
						"temp_c": 37.0,
						"radius_m": 0.90,
						"kind": "patient",
						"concealed": false,
					})
					found_actor_patient = true
	var cx := float(call.get("x", 0.0))
	var cy := float(call.get("y", world_data.sample_height(cx, float(call.get("z", 0.0))) if world_data != null else 48.6))
	var cz := float(call.get("z", 0.0))
	var ct := str(call.get("call_type", call.get("type", ""))).to_lower()
	var cat := str(call.get("category", "")).to_lower()
	if ct == "car_fire" or "vehicle fire" in cat:
		_candidates.append({
			"pos": Vector3(cx, cy + 1.25, cz),
			"temp_c": 620.0,
			"radius_m": 1.85,
			"kind": "vehicle_fire",
			"concealed": false,
		})
	elif (not found_actor_patient) and ("medical" in ct or "overdose" in ct or "medical" in cat or "ems" in cat or call.has("patient")):
		_candidates.append({
			"pos": Vector3(cx, cy + 0.65, cz),
			"temp_c": 37.2,
			"radius_m": 0.95,
			"kind": "patient",
			"concealed": false,
		})
	elif _candidates.is_empty() and ("fire" in ct or "fire" in cat or ct.is_empty()):
		# Dispatch beacon structure fire fallback when FirePropagationEngine has no cells ignited yet
		_candidates.append({
			"pos": Vector3(cx, cy + 2.4, cz),
			"temp_c": 640.0,
			"radius_m": 2.4,
			"kind": "dispatch_fire",
			"concealed": false,
		})


func _gather_scene_patient_and_vehicle_sources() -> void:
	if not is_inside_tree():
		return
	var tree := get_tree()
	if tree == null:
		return
	# Downed / trapped scene patients tagged via groups
	for grp: String in ["patients", "scene_patients", "downed_patients"]:
		for n: Node in tree.get_nodes_in_group(grp):
			if n is Node3D and is_instance_valid(n) and (n as Node3D).visible:
				_candidates.append({
					"pos": (n as Node3D).global_position + Vector3(0.0, 0.75, 0.0),
					"temp_c": 37.0,
					"radius_m": 0.85,
					"kind": "patient",
					"concealed": false,
				})
	# Burning / smoking wrecked vehicles tagged via groups
	for grp: String in ["burning_vehicles", "tic_heat_source"]:
		for n: Node in tree.get_nodes_in_group(grp):
			if n is Node3D and is_instance_valid(n) and (n as Node3D).visible:
				var tc := float(n.get_meta("thermal_temp_c", 480.0))
				var rm := float(n.get_meta("thermal_radius_m", 1.5))
				var conc := bool(n.get_meta("thermal_concealed", false))
				var kind := str(n.get_meta("thermal_kind", "vehicle_fire"))
				_candidates.append({
					"pos": (n as Node3D).global_position + Vector3(0.0, 1.0, 0.0),
					"temp_c": tc,
					"radius_m": rm,
					"kind": kind,
					"concealed": conc,
				})
	# Active MVC crash wrecks (hot engine bays & entrapped occupants)
	if crash_physics != null and is_instance_valid(crash_physics):
		var wrecks_var: Variant = crash_physics.get("_wrecks")
		if typeof(wrecks_var) == TYPE_ARRAY:
			for w: Variant in (wrecks_var as Array):
				if typeof(w) == TYPE_OBJECT and is_instance_valid(w):
					var root_v: Variant = w.get("root")
					if root_v is Node3D and is_instance_valid(root_v):
						var wpos := (root_v as Node3D).global_position
						_candidates.append({
							"pos": wpos + Vector3(0.0, 0.95, 0.0),
							"temp_c": 310.0,
							"radius_m": 1.35,
							"kind": "vehicle_fire",
							"concealed": false,
						})


func _gather_custom_heat_sources() -> void:
	for id: String in _custom_heat_sources:
		_candidates.append(_custom_heat_sources[id])


func _victim_signatures() -> Array:
	if victim_rescue == null or not is_instance_valid(victim_rescue) or not victim_rescue.has_method("get_victim_heat_signatures"):
		return []
	return (victim_rescue.call("get_victim_heat_signatures") as Array).filter(func(s: Dictionary) -> bool:
		return not bool(s.get("rescued", false)) and not bool(s.get("carried", false)))


func _gather_victim_heat_sources() -> void:
	for s: Dictionary in _victim_signatures():
		var temp_c := clampf(float(s.get("temp_c", 36.8)), VICTIM_TEMP_MIN_C, VICTIM_TEMP_MAX_C)
		_candidates.append({"pos": s["pos"], "temp_c": temp_c, "radius_m": 0.55, "kind": "victim", "concealed": false})
		var joints: PackedVector3Array = s.get("joints", PackedVector3Array())
		if not joints.is_empty():
			_candidates.append({"pos": joints[0], "temp_c": temp_c, "radius_m": 0.26, "kind": "victim_head", "concealed": false})


func _project_victims(cam: Camera3D, cam_xf: Transform3D, vp_size: Vector2) -> void:
	## Body outlines for the overlay (33-37 C warm human thermal signatures through zero-visibility black smoke).
	## A victim seen in the viewfinder within label range counts as located.
	var inv := cam_xf.affine_inverse()
	for s: Dictionary in _victim_signatures():
		var pos: Vector3 = s["pos"]
		var dist := cam_xf.origin.distance_to(pos)
		var depth := -(inv * pos).z
		if dist > VICTIM_SHAPE_RANGE_M or depth < 0.25:
			continue
		var center_uv := _project_world_to_uv(cam, pos, vp_size)
		if not _uv_in_active_tic_frame(center_uv):
			continue
		var near := dist <= VICTIM_LABEL_RANGE_M
		if near and _hud_visible and victim_rescue.has_method("notify_tic_spotted"):
			victim_rescue.call("notify_tic_spotted", str(s["name"]))
		var tc_v := clampf(float(s.get("temp_c", 36.8)), VICTIM_TEMP_MIN_C, VICTIM_TEMP_MAX_C)
		var tf_v := roundi(tc_v * 1.8 + 32.0)
		var lbl := ""
		if near:
			lbl = ("VICTIM %d°F/%d°C" % [tf_v, roundi(tc_v)]) if tic_mode == TicMode.PIP else ("VICTIM %d°F / %.1f°C" % [tf_v, tc_v])
		var per_m := 0.5 / (tan(deg_to_rad(cam.fov * 0.5)) * maxf(depth, 0.35))
		var uvs := PackedVector2Array()
		var joints: PackedVector3Array = s.get("joints", PackedVector3Array())
		for j: Vector3 in joints:
			if -(inv * j).z < 0.15:
				break                                # a limb is beside or behind the lens
			uvs.append(_project_world_to_uv(cam, j, vp_size))
		if uvs.size() >= 15:
			_victim_marks.append({
				"uv": uvs, "per_m": per_m,
				"label": lbl, "fallback": false,
			})
		else:
			# Close-range fallback so crawling right next to a victim in zero-vis smoke NEVER hides their thermal body!
			var has_head := not joints.is_empty() and -(inv * joints[0]).z >= 0.15
			var head_uv := _project_world_to_uv(cam, joints[0], vp_size) if has_head else center_uv
			_victim_marks.append({
				"center_uv": center_uv, "head_uv": head_uv, "has_head": has_head,
				"per_m": per_m, "label": lbl, "fallback": true,
			})


# =============================================================================
# 4-GAS DETECTOR SIMULATION & DISPATCH INTEGRATION
# =============================================================================

func update_gas_readings(player_pos: Vector3, delta: float) -> Dictionary:
	var dt := maxf(delta, 0.001)

	# 1. Natural Gas LEL% from active unmitigated gas_leak incident
	var target_lel := 0.0
	if gas_leak_active and not gas_valve_closed:
		var source_pos := _valve_world_pos() if is_instance_valid(_gas_valve_node) else gas_leak_pos
		var d_leak := Vector2(player_pos.x - gas_leak_pos.x, player_pos.z - gas_leak_pos.z).length()
		var d_valve := Vector2(player_pos.x - source_pos.x, player_pos.z - source_pos.z).length()
		var d := minf(d_leak, d_valve)
		if d < 45.0:
			# 45m -> 0%, 24m -> ~11% (crosses ALARM > 10% LEL), 8m -> ~52%, <=2m -> ~78-85% LEL!
			var prox := clampf(1.0 - (d / 45.0), 0.0, 1.0)
			var plume := pow(prox, 1.65) * 82.0
			# Subtle turbulent natural-gas wind gust variation
			var gust := (sin(_clock * 2.3) * 0.6 + cos(_clock * 4.1) * 0.4) * clampf(prox * 4.5, 0.0, 3.8)
			target_lel = clampf(plume + gust, 0.0, 85.0)

	# 1B. Ruptured building meters: 100% LEL at the break, ~82% at 6 m, ~11% at 33 m. The worst one sets the reading.
	var leak_co := 0.0
	for leak: Dictionary in _dynamic_leaks.values():
		if bool(leak["closed"]):
			continue
		var d_dyn := _flat_dist(player_pos, leak["pos"])
		if d_dyn >= DYNAMIC_LEAK_RANGE_M:
			continue
		var prox_dyn := 1.0 - d_dyn / DYNAMIC_LEAK_RANGE_M
		var gust_dyn := (sin(_clock * 2.3) * 0.6 + cos(_clock * 4.1) * 0.4) * clampf(prox_dyn * 4.5, 0.0, 3.0)
		var plume_dyn := pow(prox_dyn, 1.65) * 110.0 + gust_dyn
		if bool(leak["burning"]):
			plume_dyn *= 0.22
			leak_co = maxf(leak_co, 95.0 * clampf(1.0 - d_dyn / 14.0, 0.0, 1.0))
		target_lel = maxf(target_lel, clampf(plume_dyn, 0.0, 100.0))

	# 2. Carbon Monoxide (CO ppm), O2 %, Pyrolysis LEL %, Hydrogen Cyanide (HCN ppm), and trace H2S from active structure fire!
	var target_co := 0.0
	var fire_o2 := 20.9
	var fire_pyro_lel := 0.0
	var target_hcn := 0.0
	var target_h2s := 0.0
	var fire_bd_surge := false
	var measured := false                            # from the NIST CFAST gas model (get_vvdc_state / zone_dynamics)
	if fire_engine != null and is_instance_valid(fire_engine) and fire_engine.has_method("get_vvdc_state") \
			and fire_engine.has_method("get_active_compartment_info"):
		var air := _sample_fire_gas(player_pos)
		target_co = float(air["co_ppm"])
		fire_o2 = float(air["o2_pct"])
		fire_pyro_lel = float(air["pyrolysis_lel"])
		target_hcn = float(air["hcn_ppm"])
		target_h2s = float(air["h2s_ppm"])
		fire_bd_surge = bool(air["backdraft_surge"])
		measured = true
	elif fire_engine != null and is_instance_valid(fire_engine) and fire_engine.has_method("get_fire_status"):
		var st: Dictionary = fire_engine.call("get_fire_status")
		if bool(st.get("active", false)):
			var fcenter: Vector3 = fire_engine.call("get_fire_center") if fire_engine.has_method("get_fire_center") else Vector3.ZERO
			var d_fire := player_pos.distance_to(fcenter)
			var active_cells := float(st.get("active_cells", 0))
			var fire_scale := clampf(0.35 + active_cells / 14.0, 0.35, 1.0)
			if d_fire < 32.0:
				# Inside active smoke (<12m): climbs into 120..450 ppm CO and 4.7..18 ppm HCN!
				var smoke_p := clampf(1.0 - (d_fire / 32.0), 0.0, 1.0)
				var interior_boost := 1.0 + smoothstep(14.0, 5.5, d_fire) * 0.65
				target_co = clampf(pow(smoke_p, 1.25) * 285.0 * fire_scale * interior_boost, 0.0, 450.0)
				target_hcn = clampf(target_co * 0.032, 0.0, 35.0)
				if bool(st.get("backdraft_primed", false)) and d_fire < 12.0:
					fire_pyro_lel = clampf((1.0 - d_fire / 12.0) * 48.0, 12.0, 65.0)
					fire_bd_surge = true
	elif dispatch_manager != null and is_instance_valid(dispatch_manager):
		var call_var: Variant = dispatch_manager.get("active_call")
		if typeof(call_var) == TYPE_DICTIONARY:
			var call: Dictionary = call_var
			if not call.is_empty() and not _is_gas_leak_call(call):
				var fpos := Vector3(float(call.get("x", 0.0)), float(call.get("y", 48.6)), float(call.get("z", 0.0)))
				var df := player_pos.distance_to(fpos)
				if df < 24.0:
					target_co = clampf(pow(1.0 - df / 24.0, 1.3) * 260.0, 0.0, 320.0)
					target_hcn = clampf(target_co * 0.028, 0.0, 22.0)

	pyrolysis_lel_pct = fire_pyro_lel
	backdraft_lel_surge = fire_bd_surge
	var leak_only_lel := target_lel
	target_lel = maxf(target_lel, fire_pyro_lel)
	var displacing_co := leak_co if measured else maxf(target_co, leak_co)
	target_co = maxf(target_co, leak_co)

	# 3. Oxygen (O2%): displaced by a gas plume (20.9% down to 18.8%), or burned up in the fire room, whichever is lower
	var displacement := clampf((displacing_co / 450.0) * 1.65 + (leak_only_lel / 85.0) * 1.55, 0.0, 2.1)
	var target_o2 := minf(clampf(20.9 - displacement, 18.8, 20.9), fire_o2)

	# Smooth electrochemical/catalytic sensor lag (fast purge when gas shut off!)
	var flowing := _any_gas_flowing()
	var shut_off := not flowing and (gas_valve_closed or not _dynamic_leaks.is_empty()) and fire_pyro_lel < 0.5
	var lel_rate := 5.5 if shut_off else (4.2 if fire_bd_surge else 2.8)
	var k_lel := clampf(1.0 - exp(-dt * lel_rate), 0.0, 1.0)
	var k_gas := clampf(1.0 - exp(-dt * 2.6), 0.0, 1.0)
	lel_pct = lerpf(lel_pct, target_lel, k_lel)
	if shut_off and lel_pct < 0.25:
		lel_pct = 0.0
	co_ppm = lerpf(co_ppm, target_co, k_gas)
	if co_ppm < 0.5 and target_co <= 0.0:
		co_ppm = 0.0
	o2_pct = lerpf(o2_pct, target_o2, k_gas)
	hcn_ppm = lerpf(hcn_ppm, target_hcn, k_gas)
	if hcn_ppm < 0.05 and target_hcn <= 0.0:
		hcn_ppm = 0.0
	h2s_ppm = lerpf(h2s_ppm, target_h2s, k_gas)
	if h2s_ppm < 0.1 and target_h2s <= 0.0:
		h2s_ppm = 0.0

	peak_lel_pct = maxf(peak_lel_pct, lel_pct)
	peak_co_ppm = maxf(peak_co_ppm, co_ppm)
	peak_hcn_ppm = maxf(peak_hcn_ppm, hcn_ppm)
	min_o2_pct = minf(min_o2_pct, o2_pct)

	# Authentic OSHA / NIOSH / PF&R TWA, STEL, and IDLH alarm evaluation
	# Thresholds: O2 < 19.5%, CO >= 35 / 200 ppm, LEL >= 10%, HCN >= 4.7 ppm (+ H2S >= 10 ppm)
	var lel_alarm := (not shut_off and lel_pct >= GAS_ALARM_LEL_THRESHOLD)
	var co_alarm := (co_ppm >= GAS_ALARM_CO_THRESHOLD)
	var o2_alarm := (o2_pct < GAS_ALARM_O2_THRESHOLD or o2_pct > GAS_ALARM_O2_HIGH)
	var hcn_alarm := (hcn_ppm >= GAS_ALARM_HCN_THRESHOLD)
	var h2s_alarm := (h2s_ppm >= GAS_ALARM_H2S_TWA)
	var prev_alarm := gas_alarm_active
	gas_alarm_active = lel_alarm or co_alarm or o2_alarm or hcn_alarm or h2s_alarm

	if (not shut_off and lel_pct >= float(GAS_HIGH_ALARM_LEL)) or co_ppm >= GAS_ALARM_CO_IDLH or o2_pct < GAS_ALARM_O2_IDLH or hcn_ppm >= GAS_ALARM_HCN_IDLH or h2s_ppm >= GAS_ALARM_H2S_IDLH:
		gas_alarm_tier = "IDLH / CRITICAL"
	elif (not shut_off and lel_pct >= GAS_STEL_LEL) or co_ppm >= GAS_ALARM_CO_STEL or o2_pct < 18.0 or hcn_ppm >= GAS_ALARM_HCN_HIGH or h2s_ppm >= GAS_ALARM_H2S_STEL:
		gas_alarm_tier = "STEL / HIGH"
	elif gas_alarm_active:
		gas_alarm_tier = "TWA / LOW"
	else:
		gas_alarm_tier = "NORMAL"

	if gas_alarm_active != prev_alarm:
		gas_alarm_state_changed.emit(gas_alarm_active, lel_pct)

	# Audio alarm chirp when any OSHA/PF&R threshold is exceeded (cadence scales from Low -> STEL -> IDLH!)
	if gas_alarm_active:
		var alarm_norm := clampf(
			maxf(
				maxf(lel_pct / 50.0, co_ppm / 250.0),
				maxf(maxf((19.5 - o2_pct) / 3.5, hcn_ppm / 15.0), h2s_ppm / 20.0)
			),
			0.25, 1.0
		)
		var period := lerpf(0.62, 0.20, alarm_norm)
		_chirp_timer += dt
		if _chirp_timer >= period:
			_chirp_timer = 0.0
			_emit_gas_alarm_chirp(alarm_norm)
	else:
		_chirp_timer = 0.0

	_refresh_gas_meter_ui()
	return get_gas_readings()


## O2 (%), CO (ppm), pyrolysis LEL (%), HCN (ppm), and trace synthetic H2S (ppm) at chest height, pulled directly
## from FirePropagationEngine.get_vvdc_state() / FireZoneDynamics. Hot upper layer holds peak concentration; below the
## neutral plane and outside walls it thins with fresh air out to 12 m, surging dynamically when a pre-backdraft
## compartment puffs fuel-rich pyrolysis gases out of openings and cracks!
func _sample_fire_gas(player_pos: Vector3) -> Dictionary:
	var clean := {"co_ppm": 0.0, "o2_pct": 20.9, "pyrolysis_lel": 0.0, "hcn_ppm": 0.0, "h2s_ppm": 0.0, "backdraft_surge": false, "in_smoke": false}
	var info: Dictionary = fire_engine.call("get_active_compartment_info")
	if not (bool(info.get("active", false)) or bool(info.get("extinguished", false))):
		return clean
	var half: Vector2 = info["half"]
	var local := (info["frame"] as Transform3D).affine_inverse() * player_pos
	var room_h := maxf(float(info.get("ceiling_y", 2.65)) - float(info.get("floor_y", 0.0)), 2.0)
	var gap := Vector3(maxf(absf(local.x) - half.x, 0.0), maxf(maxf(local.y - room_h, -1.0 - local.y), 0.0), maxf(absf(local.z) - half.y, 0.0)).length()
	if gap >= GAS_FIRE_RANGE_M:
		return clean
	var gas: Dictionary = fire_engine.call("get_vvdc_state")
	if gas.is_empty():
		var zd: Variant = fire_engine.get("zone_dynamics")
		if zd is Object and (zd as Object).has_method("get_vvdc_state"):
			gas = (zd as Object).call("get_vvdc_state")
	if gas.is_empty():
		return clean

	var vent_vel := float(gas.get("vent_velocity_mps", 0.0))
	var pulse_wave := float(gas.get("pulse_wave", 0.0))
	var bd_primed := bool(gas.get("backdraft_primed", false))
	var bd_stage := str(gas.get("backdraft_stage", "NONE"))
	var stage_s := str(gas.get("stage", ""))
	var is_vent_starved := bd_primed or stage_s == "VENT_LIMITED_PUMPING" or bd_stage == "INRUSH"

	var share := 0.0
	if gap <= 0.0:
		var layer := float(gas.get("layer_interface_y", room_h))
		share = lerpf(GAS_LOWER_LAYER_SHARE, 1.0, smoothstep(layer - 0.22, layer + 0.22, local.y + GAS_METER_HEIGHT_M))
	else:
		# Doorway/window spill plume strengthens with vent push and pre-backdraft breathing puffs!
		var puff_boost := maxf(0.0, pulse_wave) * (0.18 if is_vent_starved else 0.07)
		var spill_base := clampf(GAS_OUTDOOR_SHARE + clampf(vent_vel * 0.025, 0.0, 0.14) + puff_boost, GAS_OUTDOOR_SHARE, 0.36)
		share = spill_base * pow(1.0 - gap / GAS_FIRE_RANGE_M, 1.75)

	var co := clampf(float(gas.get("co_ppm", 0.0)) * share, 0.0, GAS_CO_SENSOR_MAX)
	var o2 := clampf(lerpf(20.9, float(gas.get("o2_pct", 20.9)), share), 7.5, 20.9)

	# Unburned fuel-rich pyrolysis gases (LFL = 0.055 mass fraction in FireZoneDynamics -> 100% LEL!)
	var fuel_frac := float(gas.get("pyrolysis_fuel_frac", gas.get("fuel_mass_fraction", 0.0)))
	var pyro := float(gas.get("pyrolysis", 0.0))
	var raw_pyro_lel := (fuel_frac / 0.055) * 100.0 + pyro * 12.0
	if is_vent_starved:
		var surge_wave := 0.85 + 0.25 * maxf(0.0, pulse_wave)
		raw_pyro_lel = maxf(raw_pyro_lel, 55.0) * surge_wave
	var pyro_lel := clampf(raw_pyro_lel * share, 0.0, 100.0)
	if is_vent_starved and gap <= 2.5:
		pyro_lel = maxf(pyro_lel, clampf((38.0 + 18.0 * maxf(0.0, pulse_wave)) * (1.0 - gap / 4.0), 12.0, 100.0))

	# Live Hydrogen Cyanide (HCN ppm) directly from FireZoneDynamics (PF&R "Toxic Twins": CO + HCN)
	var hcn := clampf(float(gas.get("hcn_ppm", 0.0)) * share, 0.0, GAS_HCN_SENSOR_MAX)

	# Trace H2S in heavy synthetic furnishings smoke (low wood_ratio, heavy CO)
	var wood_ratio := float(gas.get("wood_ratio", 0.65))
	var synth := clampf((0.50 - wood_ratio) / 0.40, 0.0, 1.0)
	var h2s := clampf(synth * smoothstep(250.0, 1200.0, co) * 12.0, 0.0, 25.0)
	var bd_surge := is_vent_starved and pyro_lel >= GAS_ALARM_LEL_THRESHOLD
	return {
		"co_ppm": co, "o2_pct": o2, "pyrolysis_lel": pyro_lel,
		"hcn_ppm": hcn, "h2s_ppm": h2s, "backdraft_surge": bd_surge, "in_smoke": share > 0.05,
	}


func _poll_dispatch_for_gas_leak() -> void:
	if dispatch_manager == null or not is_instance_valid(dispatch_manager):
		return
	var call_var: Variant = dispatch_manager.get("active_call")
	if typeof(call_var) != TYPE_DICTIONARY:
		return
	var call: Dictionary = call_var
	if call.is_empty():
		if _last_dispatch_key != "":
			_last_dispatch_key = ""
			if gas_leak_active:
				clear_gas_leak_incident()
		return
	if not _is_gas_leak_call(call):
		return
	var key := "%s|%.1f|%.1f" % [str(call.get("name", "")), float(call.get("x", 0.0)), float(call.get("z", 0.0))]
	if key == _last_dispatch_key:
		return
	var cx := float(call.get("x", 0.0))
	var cz := float(call.get("z", 0.0))
	var cy := float(call.get("y", world_data.sample_height(cx, cz) if world_data != null else 48.6))
	var call_pos := Vector3(cx, cy, cz)
	var addr := str(call.get("address", call.get("name", "SE Portland Gas Leak")))
	# Deduplicate: if start_gas_leak_incident() was already called for this active call
	# (same address or within 35 m), bind _last_dispatch_key and NEVER restart/move the valve!
	if gas_leak_active:
		var norm_active := gas_leak_address.strip_edges().to_lower()
		var norm_call := addr.strip_edges().to_lower()
		var same_addr := (
			not norm_active.is_empty()
			and not norm_call.is_empty()
			and (norm_active == norm_call or norm_active in norm_call or norm_call in norm_active)
		)
		var dist_xz := Vector2(gas_leak_pos.x - call_pos.x, gas_leak_pos.z - call_pos.z).length()
		var valve_dist_xz := Vector2(_valve_world_pos().x - call_pos.x, _valve_world_pos().z - call_pos.z).length() if is_instance_valid(_gas_valve_node) else INF
		if same_addr or dist_xz <= 35.0 or valve_dist_xz <= 35.0:
			_last_dispatch_key = key
			return
	_last_dispatch_key = key
	start_gas_leak_incident(call_pos, addr)


func _is_gas_leak_call(call: Dictionary) -> bool:
	for k: String in ["type", "kind", "call_type", "incident_type", "category", "name"]:
		var val := str(call.get(k, "")).to_lower()
		if val == "gas_leak" or "gas_leak" in val or "natural gas" in val or "gas leak" in val or "odor of gas" in val:
			return true
	return false


func _emit_gas_alarm_chirp(intensity: float) -> void:
	if audio_manager != null and is_instance_valid(audio_manager) and audio_manager.has_method("play_gas_meter_chirp"):
		audio_manager.call("play_gas_meter_chirp", intensity)
		return
	var is_high := (gas_alarm_tier == "IDLH / CRITICAL" or gas_alarm_tier == "STEL / HIGH")
	var wav := _fallback_high_alarm_wav if (is_high and _fallback_high_alarm_wav != null) else _fallback_chirp_wav
	if _fallback_chirp_player != null and wav != null and is_inside_tree():
		_fallback_chirp_player.stream = wav
		_fallback_chirp_player.volume_db = lerpf(-14.0, -7.0, clampf(intensity, 0.0, 1.0))
		_fallback_chirp_player.pitch_scale = lerpf(0.96, 1.16, clampf(intensity, 0.0, 1.0))
		_fallback_chirp_player.play()


func _play_valve_clunk_sfx() -> void:
	if audio_manager != null and is_instance_valid(audio_manager):
		if audio_manager.has_method("play_hydrant_wrench"):
			audio_manager.call("play_hydrant_wrench")
			return
		if audio_manager.has_method("play_collision_bump"):
			audio_manager.call("play_collision_bump", 0.45)
			return
	if _fallback_chirp_player != null and _fallback_clunk_wav != null and is_inside_tree():
		_fallback_chirp_player.stream = _fallback_clunk_wav
		_fallback_chirp_player.volume_db = -9.0
		_fallback_chirp_player.pitch_scale = 1.0
		_fallback_chirp_player.play()


# =============================================================================
# 3D PHYSICAL NW NATURAL GAS METER & BRASS QUARTER-TURN SHUTOFF VALVE
# =============================================================================

func _compute_valve_edge_position(incident_pos: Vector3) -> Vector3:
	# Place cleanly at the curb/side edge of the incident building (~4.5m offset), grounded on DEM!
	var vx := incident_pos.x + 4.2
	var vz := incident_pos.z + 2.4
	var vy := incident_pos.y
	if world_data != null:
		vy = world_data.sample_height(vx, vz)
	return Vector3(vx, vy, vz)


func _resolve_world_parent() -> Node:
	var p := get_parent()
	if p is Node3D:
		return p
	if is_inside_tree() and get_tree().current_scene is Node3D:
		return get_tree().current_scene
	return self


func _spawn_or_place_gas_valve(world_pos: Vector3) -> void:
	if is_instance_valid(_gas_valve_node):
		if _gas_valve_node.is_inside_tree():
			_gas_valve_node.global_position = world_pos
		else:
			_gas_valve_node.position = world_pos
		if is_instance_valid(_valve_handle_pivot):
			_valve_handle_pivot.rotation.y = 0.0
		if is_instance_valid(_valve_hiss_mesh):
			_valve_hiss_mesh.visible = true
		if _valve_ring_mat != null:
			_valve_ring_mat.albedo_color = Color(1.0, 0.78, 0.08, 0.65)
			_valve_ring_mat.emission = Color(1.0, 0.66, 0.05)
		return

	var root := Node3D.new()
	root.name = "NWNaturalGasMainValve"
	_resolve_world_parent().add_child(root)
	if root.is_inside_tree():
		root.global_position = world_pos
	else:
		root.position = world_pos
	_gas_valve_node = root

	# Shared lean PBR materials (zero shadow-casting lights, pure material craft)
	var mat_pad := _pbr_mat(Color(0.56, 0.57, 0.56), 0.88, 0.0)
	var mat_pipe := _pbr_mat(Color(0.42, 0.45, 0.48), 0.42, 0.68)
	var mat_meter := _pbr_mat(Color(0.58, 0.61, 0.64), 0.46, 0.42)
	var mat_yellow := _pbr_mat(Color(0.95, 0.76, 0.06), 0.34, 0.08, Color(0.95, 0.72, 0.05), 0.35)
	var mat_brass := _pbr_mat(Color(0.84, 0.66, 0.22), 0.26, 0.88, Color(0.86, 0.66, 0.16), 0.22)
	var mat_glass := _pbr_mat(Color(0.14, 0.18, 0.20), 0.12, 0.15)
	var mat_red_tag := _pbr_mat(Color(0.86, 0.14, 0.10), 0.38, 0.05, Color(0.90, 0.16, 0.10), 0.45)

	# 1. Concrete utility meter pad
	_add_box_mesh(root, "ConcretePad", Vector3(0.70, 0.08, 0.50), Vector3(0.0, 0.04, 0.0), mat_pad)

	# 2. High-visibility safety-yellow NW Natural protective bollard post
	_add_cyl_mesh(root, "YellowBollard", 0.055, 0.055, 0.96, Vector3(-0.34, 0.48, 0.16), mat_yellow)
	_add_cyl_mesh(root, "BollardCap", 0.060, 0.060, 0.06, Vector3(-0.34, 0.97, 0.16), mat_red_tag)

	# 3. Underground steel service riser + regulator elbow + house feed manifold
	_add_cyl_mesh(root, "ServiceRiser", 0.026, 0.026, 0.74, Vector3(-0.14, 0.37, 0.0), mat_pipe)
	_add_cyl_mesh(root, "RegulatorBell", 0.075, 0.075, 0.09, Vector3(-0.14, 0.76, 0.0), mat_meter)
	_add_box_mesh(root, "ManifoldBar", Vector3(0.32, 0.045, 0.045), Vector3(0.02, 0.84, 0.0), mat_pipe)
	_add_cyl_mesh(root, "HouseReturnPipe", 0.024, 0.024, 0.80, Vector3(0.18, 0.44, 0.0), mat_pipe)

	# 4. Authentic NW Natural cast-aluminum residential/commercial gas meter box + dial window
	_add_box_mesh(root, "MeterHousing", Vector3(0.28, 0.34, 0.20), Vector3(0.02, 0.62, 0.0), mat_meter)
	_add_box_mesh(root, "MeterDialGlass", Vector3(0.13, 0.08, 0.02), Vector3(0.02, 0.68, 0.105), mat_glass)
	_add_box_mesh(root, "UtilityStripe", Vector3(0.24, 0.05, 0.015), Vector3(0.02, 0.52, 0.104), mat_yellow)

	# 5. Brass Quarter-Turn Curb Shutoff Valve Body + Rotatable 90-deg T-Lug Handle!
	_add_cyl_mesh(root, "BrassValveBody", 0.044, 0.044, 0.12, Vector3(-0.14, 0.52, 0.0), mat_brass)
	var pivot := Node3D.new()
	pivot.name = "BrassQuarterTurnHandle"
	pivot.position = Vector3(-0.14, 0.52, 0.055)
	root.add_child(pivot)
	_valve_handle_pivot = pivot
	# Handle bar aligned parallel (0 deg) when OPEN, rotates 90 deg perpendicular when CLOSED!
	_add_box_mesh(pivot, "ValveStem", Vector3(0.036, 0.036, 0.05), Vector3(0.0, 0.0, 0.015), mat_brass)
	_add_box_mesh(pivot, "ValveLugBar", Vector3(0.038, 0.17, 0.028), Vector3(0.0, 0.0, 0.045), mat_brass)
	_add_box_mesh(pivot, "ValveLockTab", Vector3(0.052, 0.042, 0.018), Vector3(0.0, 0.06, 0.048), mat_yellow)

	# 6. Visual highlight ring around meter/valve (yellow pulsing when OPEN -> emerald when CLOSED)
	var ring_mi := MeshInstance3D.new()
	ring_mi.name = "ValveHighlightRing"
	var torus := TorusMesh.new()
	torus.inner_radius = 0.44
	torus.outer_radius = 0.52
	torus.rings = 18
	torus.ring_segments = 8
	ring_mi.mesh = torus
	ring_mi.position = Vector3(0.0, 0.10, 0.0)
	ring_mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	_valve_ring_mat = StandardMaterial3D.new()
	_valve_ring_mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	_valve_ring_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	_valve_ring_mat.albedo_color = Color(1.0, 0.78, 0.08, 0.65)
	_valve_ring_mat.emission_enabled = true
	_valve_ring_mat.emission = Color(1.0, 0.66, 0.05)
	_valve_ring_mat.emission_energy_multiplier = 1.8
	ring_mi.material_override = _valve_ring_mat
	root.add_child(ring_mi)
	_valve_ring_mesh = ring_mi

	# 7. Subtle translucent escaping gas shimmer cone above riser (disappears when valve is shut!)
	var hiss_mi := MeshInstance3D.new()
	hiss_mi.name = "GasLeakPlumeHint"
	var cone := CylinderMesh.new()
	cone.top_radius = 0.24
	cone.bottom_radius = 0.03
	cone.height = 0.85
	cone.radial_segments = 12
	hiss_mi.mesh = cone
	hiss_mi.position = Vector3(-0.14, 1.18, 0.0)
	hiss_mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	var hmat := StandardMaterial3D.new()
	hmat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	hmat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	hmat.albedo_color = Color(0.95, 0.90, 0.45, 0.18)
	hiss_mi.material_override = hmat
	root.add_child(hiss_mi)
	_valve_hiss_mesh = hiss_mi

	# 8. StaticBody3D collider for physical solid presence & interaction raycasts (Layer 5 = Props)
	var sb := StaticBody3D.new()
	sb.name = "GasMeterCollider"
	sb.collision_layer = 16
	sb.collision_mask = 0
	var cs := CollisionShape3D.new()
	var bx := BoxShape3D.new()
	bx.size = Vector3(0.82, 1.05, 0.56)
	cs.shape = bx
	cs.position = Vector3(-0.04, 0.52, 0.04)
	sb.add_child(cs)
	root.add_child(sb)


## Cast-iron curb box with a quarter-turn brass stem, set in the planting strip for one ruptured building meter.
func _build_curb_valve(world_pos: Vector3) -> Dictionary:
	var root := Node3D.new()
	root.name = "CurbGasShutoff"
	_resolve_world_parent().add_child(root)
	if root.is_inside_tree():
		root.global_position = world_pos
	else:
		root.position = world_pos
	var iron := _pbr_mat(Color(0.20, 0.21, 0.22), 0.72, 0.55)
	var yellow := _pbr_mat(Color(0.95, 0.76, 0.06), 0.40, 0.05, Color(0.95, 0.72, 0.05), 0.35)
	var brass := _pbr_mat(Color(0.84, 0.66, 0.22), 0.26, 0.88, Color(0.86, 0.66, 0.16), 0.22)
	_add_cyl_mesh(root, "CurbBox", 0.17, 0.19, 0.40, Vector3(0.0, -0.13, 0.0), iron)
	_add_cyl_mesh(root, "LidRing", 0.145, 0.145, 0.02, Vector3(0.0, 0.075, 0.0), yellow)
	_add_cyl_mesh(root, "ValveStem", 0.030, 0.030, 0.34, Vector3(0.0, 0.24, 0.0), brass)
	var pivot := Node3D.new()
	pivot.name = "CurbValveHandle"
	pivot.position = Vector3(0.0, 0.43, 0.0)
	root.add_child(pivot)
	_add_box_mesh(pivot, "HandleBar", Vector3(0.34, 0.035, 0.045), Vector3.ZERO, brass)
	_add_box_mesh(pivot, "HandleTip", Vector3(0.05, 0.045, 0.055), Vector3(0.16, 0.0, 0.0), yellow)
	var torus := TorusMesh.new()
	torus.inner_radius = 0.38
	torus.outer_radius = 0.45
	torus.rings = 18
	torus.ring_segments = 8
	var ring := MeshInstance3D.new()
	ring.name = "CurbValveRing"
	ring.mesh = torus
	ring.position = Vector3(0.0, 0.10, 0.0)
	ring.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	var ring_mat := StandardMaterial3D.new()
	ring_mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	ring_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	ring_mat.albedo_color = Color(1.0, 0.78, 0.08, 0.65)
	ring_mat.emission_enabled = true
	ring_mat.emission = Color(1.0, 0.66, 0.05)
	ring.material_override = ring_mat
	root.add_child(ring)
	return {"node": root, "pivot": pivot, "ring": ring, "ring_mat": ring_mat}


func _pbr_mat(col: Color, rough: float, metal: float, emit := Color.BLACK, emit_e: float = 0.0) -> StandardMaterial3D:
	var m := StandardMaterial3D.new()
	m.albedo_color = col
	m.roughness = rough
	m.metallic = metal
	if emit_e > 0.0:
		m.emission_enabled = true
		m.emission = emit
		m.emission_energy_multiplier = emit_e
	return m


func _add_box_mesh(parent: Node3D, nm: String, sz: Vector3, pos: Vector3, mat: Material) -> MeshInstance3D:
	var mi := MeshInstance3D.new()
	mi.name = nm
	var bm := BoxMesh.new()
	bm.size = sz
	mi.mesh = bm
	mi.position = pos
	mi.material_override = mat
	mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	parent.add_child(mi)
	return mi


func _add_cyl_mesh(parent: Node3D, nm: String, rt: float, rb: float, h: float, pos: Vector3, mat: Material) -> MeshInstance3D:
	var mi := MeshInstance3D.new()
	mi.name = nm
	var cm := CylinderMesh.new()
	cm.top_radius = rt
	cm.bottom_radius = rb
	cm.height = h
	cm.radial_segments = 12
	mi.mesh = cm
	mi.position = pos
	mi.material_override = mat
	mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	parent.add_child(mi)
	return mi


# =============================================================================
# UI CONSTRUCTION (FLIR K65 PIP + FULLSCREEN VISOR + MSA ALTAIR 4XR 4-GAS METER)
# =============================================================================

func _build_ui_and_audio() -> void:
	_tic_shader = load(TIC_SHADER_PATH) as Shader
	if _tic_shader == null:
		push_warning("TacticalToolsController: could not load " + TIC_SHADER_PATH)

	_tic_full_mat = ShaderMaterial.new()
	_tic_full_mat.shader = _tic_shader
	_tic_full_mat.set_shader_parameter("mode_pip", 0.0)
	_tic_full_mat.set_shader_parameter("sample_rect", Vector4(0.0, 0.0, 1.0, 1.0))
	_tic_full_mat.set_shader_parameter("heat_spots", _heat_spots)

	_tic_pip_mat = ShaderMaterial.new()
	_tic_pip_mat.shader = _tic_shader
	_tic_pip_mat.set_shader_parameter("mode_pip", 1.0)
	_tic_pip_mat.set_shader_parameter("sample_rect", PIP_SAMPLE_RECT)
	_tic_pip_mat.set_shader_parameter("heat_spots", _heat_spots)

	_root = Control.new()
	_root.name = "TacticalToolsRoot"
	_root.set_anchors_preset(Control.PRESET_FULL_RECT)
	_root.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_root.visible = _hud_visible
	visible = _hud_visible
	add_child(_root)

	_build_fullscreen_tic_ui()
	_build_pip_tic_ui()
	_build_gas_meter_ui()
	_build_fallback_audio()

	_sync_tic_visibility()
	_sync_gas_meter_visibility()


func _style_box(bg: Color, border: Color, bw: int = 2, radius: int = 8, pad: int = 6) -> StyleBoxFlat:
	var sb := StyleBoxFlat.new()
	sb.bg_color = bg
	sb.border_color = border
	sb.set_border_width_all(bw)
	sb.set_corner_radius_all(radius)
	sb.set_content_margin_all(pad)
	return sb


func _build_fullscreen_tic_ui() -> void:
	_full_root = Control.new()
	_full_root.name = "TIC_FullscreenVisor"
	_full_root.set_anchors_preset(Control.PRESET_FULL_RECT)
	_full_root.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_full_root.visible = false
	_root.add_child(_full_root)

	# Fullscreen thermal shader reading live Metal framebuffer
	_full_rect = ColorRect.new()
	_full_rect.name = "ThermalScreenFull"
	_full_rect.set_anchors_preset(Control.PRESET_FULL_RECT)
	_full_rect.color = Color.WHITE
	_full_rect.material = _tic_full_mat
	_full_rect.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_full_root.add_child(_full_rect)

	# Top NFPA FLIR K65 Header Bar
	var top_bar := PanelContainer.new()
	top_bar.add_theme_stylebox_override("panel", _style_box(Color(0.04, 0.05, 0.07, 0.78), Color(0.95, 0.76, 0.08, 0.75), 2, 6, 6))
	top_bar.set_anchors_preset(Control.PRESET_CENTER_TOP)
	top_bar.offset_left = -210
	top_bar.offset_right = 210
	top_bar.offset_top = 18
	top_bar.offset_bottom = 52
	top_bar.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_full_root.add_child(top_bar)

	var hb := HBoxContainer.new()
	hb.alignment = BoxContainer.ALIGNMENT_CENTER
	hb.add_theme_constant_override("separation", 14)
	hb.mouse_filter = Control.MOUSE_FILTER_IGNORE
	top_bar.add_child(hb)

	_full_hdr_lbl = Label.new()
	_full_hdr_lbl.text = "FLIR K65 • PF&R E9   |   NFPA 1801 TI BASIC+"
	_full_hdr_lbl.add_theme_font_size_override("font_size", 13)
	_full_hdr_lbl.add_theme_color_override("font_color", Color(0.98, 0.85, 0.22))
	hb.add_child(_full_hdr_lbl)

	_full_battery = _BatteryIcon.new()
	_full_battery.custom_minimum_size = Vector2(30, 16)
	_full_battery.mouse_filter = Control.MOUSE_FILTER_IGNORE
	hb.add_child(_full_battery)

	# Pulsing Concealed Attic Hotspot Alert Banner
	_full_concealed_banner = PanelContainer.new()
	_full_concealed_banner.add_theme_stylebox_override("panel", _style_box(Color(0.45, 0.04, 0.03, 0.90), Color(1.0, 0.30, 0.14, 0.95), 2, 6, 6))
	_full_concealed_banner.set_anchors_preset(Control.PRESET_CENTER_TOP)
	_full_concealed_banner.offset_left = -205
	_full_concealed_banner.offset_right = 205
	_full_concealed_banner.offset_top = 60
	_full_concealed_banner.offset_bottom = 94
	_full_concealed_banner.visible = false
	_full_concealed_banner.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_full_root.add_child(_full_concealed_banner)

	_full_concealed_lbl = Label.new()
	_full_concealed_lbl.text = "▲ CONCEALED HOTSPOT DETECTED — CHECK ATTIC ▲"
	_full_concealed_lbl.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	_full_concealed_lbl.add_theme_font_size_override("font_size", 13)
	_full_concealed_lbl.add_theme_color_override("font_color", Color(1.0, 0.92, 0.32))
	_full_concealed_banner.add_child(_full_concealed_lbl)

	# Center precision thermal reticle overlay
	_full_victims = _TicVictimOverlay.new()
	_full_victims.is_pip = false
	_full_victims.set_anchors_preset(Control.PRESET_FULL_RECT)
	_full_victims.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_full_victims.visible = false
	_full_root.add_child(_full_victims)

	_full_reticle = _TicReticleOverlay.new()
	_full_reticle.is_pip = false
	_full_reticle.set_anchors_preset(Control.PRESET_FULL_RECT)
	_full_reticle.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_full_root.add_child(_full_reticle)

	# Live digital center spot temperature readout (dual °F / °C + live CFAST target tag) directly below center reticle
	var temp_pill := PanelContainer.new()
	temp_pill.add_theme_stylebox_override("panel", _style_box(Color(0.03, 0.04, 0.06, 0.84), Color(1.0, 1.0, 1.0, 0.42), 1, 5, 4))
	temp_pill.set_anchors_preset(Control.PRESET_CENTER)
	temp_pill.offset_left = -124
	temp_pill.offset_right = 124
	temp_pill.offset_top = 34
	temp_pill.offset_bottom = 66
	temp_pill.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_full_root.add_child(temp_pill)

	_full_temp_lbl = Label.new()
	_full_temp_lbl.text = "68°F / 20°C"
	_full_temp_lbl.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	_full_temp_lbl.add_theme_font_size_override("font_size", 15)
	_full_temp_lbl.add_theme_color_override("font_color", Color(0.96, 0.98, 1.0))
	temp_pill.add_child(_full_temp_lbl)

	# Right-side vertical NFPA 1801 TI Basic Plus color temperature bar (0 C .. 650 C)
	_full_temp_bar = _NfpaTempBar.new()
	_full_temp_bar.is_pip = false
	_full_temp_bar.set_anchors_preset(Control.PRESET_CENTER_RIGHT)
	_full_temp_bar.offset_left = -90
	_full_temp_bar.offset_right = -18
	_full_temp_bar.offset_top = -170
	_full_temp_bar.offset_bottom = 170
	_full_temp_bar.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_full_root.add_child(_full_temp_bar)


func _build_pip_tic_ui() -> void:
	# Ruggedized yellow/black FLIR K65 handheld corner housing at bottom-right (above SimHUD bottom bar)
	_pip_root = PanelContainer.new()
	_pip_root.name = "TIC_HandheldPIP"
	_pip_root.add_theme_stylebox_override("panel", _style_box(Color(0.94, 0.75, 0.07, 0.98), Color(0.09, 0.10, 0.12, 1.0), 4, 14, 7))
	_pip_root.set_anchors_preset(Control.PRESET_BOTTOM_RIGHT)
	_pip_root.offset_left = -362
	_pip_root.offset_right = -16
	_pip_root.offset_top = -362
	_pip_root.offset_bottom = -108
	_pip_root.visible = false
	_pip_root.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_root.add_child(_pip_root)

	# Inner charcoal protective rubber bezel
	var bezel := PanelContainer.new()
	bezel.add_theme_stylebox_override("panel", _style_box(Color(0.07, 0.08, 0.10, 1.0), Color(0.24, 0.26, 0.30, 0.9), 2, 10, 6))
	bezel.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_pip_root.add_child(bezel)

	var vb := VBoxContainer.new()
	vb.add_theme_constant_override("separation", 4)
	vb.mouse_filter = Control.MOUSE_FILTER_IGNORE
	bezel.add_child(vb)

	# Top molded FLIR K65 • PF&R E9 header strip + Battery Icon
	var hdr := HBoxContainer.new()
	hdr.add_theme_constant_override("separation", 6)
	hdr.mouse_filter = Control.MOUSE_FILTER_IGNORE
	vb.add_child(hdr)

	var title_lbl := Label.new()
	title_lbl.text = "FLIR K65 • PF&R E9"
	title_lbl.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	title_lbl.add_theme_font_size_override("font_size", 11)
	title_lbl.add_theme_color_override("font_color", Color(0.98, 0.82, 0.16))
	hdr.add_child(title_lbl)

	var badge_lbl := Label.new()
	badge_lbl.text = "TI BASIC+"
	badge_lbl.add_theme_font_size_override("font_size", 10)
	badge_lbl.add_theme_color_override("font_color", Color(0.68, 0.86, 1.0))
	hdr.add_child(badge_lbl)

	_pip_battery = _BatteryIcon.new()
	_pip_battery.custom_minimum_size = Vector2(26, 14)
	_pip_battery.mouse_filter = Control.MOUSE_FILTER_IGNORE
	hdr.add_child(_pip_battery)

	# Recessed Live Thermal LCD Viewport
	var screen_wrap := Control.new()
	screen_wrap.size_flags_vertical = Control.SIZE_EXPAND_FILL
	screen_wrap.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	screen_wrap.clip_contents = true
	screen_wrap.mouse_filter = Control.MOUSE_FILTER_IGNORE
	vb.add_child(screen_wrap)

	_pip_screen_rect = ColorRect.new()
	_pip_screen_rect.name = "ThermalScreenPIP"
	_pip_screen_rect.set_anchors_preset(Control.PRESET_FULL_RECT)
	_pip_screen_rect.color = Color.WHITE
	_pip_screen_rect.material = _tic_pip_mat
	_pip_screen_rect.mouse_filter = Control.MOUSE_FILTER_IGNORE
	screen_wrap.add_child(_pip_screen_rect)

	_pip_victims = _TicVictimOverlay.new()
	_pip_victims.is_pip = true
	_pip_victims.sample_rect = PIP_SAMPLE_RECT
	_pip_victims.set_anchors_preset(Control.PRESET_FULL_RECT)
	_pip_victims.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_pip_victims.visible = false
	screen_wrap.add_child(_pip_victims)

	_pip_reticle = _TicReticleOverlay.new()
	_pip_reticle.is_pip = true
	_pip_reticle.sample_rect = PIP_SAMPLE_RECT
	_pip_reticle.set_anchors_preset(Control.PRESET_FULL_RECT)
	_pip_reticle.mouse_filter = Control.MOUSE_FILTER_IGNORE
	screen_wrap.add_child(_pip_reticle)

	_pip_temp_bar = _NfpaTempBar.new()
	_pip_temp_bar.is_pip = true
	_pip_temp_bar.set_anchors_preset(Control.PRESET_RIGHT_WIDE)
	_pip_temp_bar.offset_left = -54
	_pip_temp_bar.offset_right = -2
	_pip_temp_bar.offset_top = 4
	_pip_temp_bar.offset_bottom = -4
	_pip_temp_bar.mouse_filter = Control.MOUSE_FILTER_IGNORE
	screen_wrap.add_child(_pip_temp_bar)

	# Live digital dual spot temp pill (°F / °C) inside bottom-center of PIP screen
	var pip_temp_bg := PanelContainer.new()
	pip_temp_bg.add_theme_stylebox_override("panel", _style_box(Color(0.03, 0.04, 0.06, 0.84), Color(1.0, 1.0, 1.0, 0.38), 1, 4, 2))
	pip_temp_bg.set_anchors_preset(Control.PRESET_CENTER_BOTTOM)
	pip_temp_bg.offset_left = -66
	pip_temp_bg.offset_right = 50
	pip_temp_bg.offset_top = -28
	pip_temp_bg.offset_bottom = -4
	pip_temp_bg.mouse_filter = Control.MOUSE_FILTER_IGNORE
	screen_wrap.add_child(pip_temp_bg)

	_pip_temp_lbl = Label.new()
	_pip_temp_lbl.text = "68°F / 20°C"
	_pip_temp_lbl.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	_pip_temp_lbl.add_theme_font_size_override("font_size", 12)
	_pip_temp_lbl.add_theme_color_override("font_color", Color(0.96, 0.99, 1.0))
	pip_temp_bg.add_child(_pip_temp_lbl)

	# Pulsing Concealed Hotspot Banner inside top of PIP LCD
	_pip_concealed_banner = PanelContainer.new()
	_pip_concealed_banner.add_theme_stylebox_override("panel", _style_box(Color(0.55, 0.04, 0.03, 0.92), Color(1.0, 0.35, 0.14, 0.95), 1, 4, 2))
	_pip_concealed_banner.set_anchors_preset(Control.PRESET_TOP_WIDE)
	_pip_concealed_banner.offset_left = 4
	_pip_concealed_banner.offset_right = -52
	_pip_concealed_banner.offset_top = 4
	_pip_concealed_banner.offset_bottom = 26
	_pip_concealed_banner.visible = false
	_pip_concealed_banner.mouse_filter = Control.MOUSE_FILTER_IGNORE
	screen_wrap.add_child(_pip_concealed_banner)

	_pip_concealed_lbl = Label.new()
	_pip_concealed_lbl.text = "CONCEALED HOTSPOT DETECTED"
	_pip_concealed_lbl.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	_pip_concealed_lbl.add_theme_font_size_override("font_size", 10)
	_pip_concealed_lbl.add_theme_color_override("font_color", Color(1.0, 0.94, 0.25))
	_pip_concealed_banner.add_child(_pip_concealed_lbl)


func _build_gas_meter_ui() -> void:
	# Compact ruggedized yellow MSA Altair 4XR clipped neatly at bottom-left (zero overlap with top-left cards!)
	_gas_root = PanelContainer.new()
	_gas_root.name = "MSA_Altair_4XR_GasMeter"
	_gas_root.add_theme_stylebox_override("panel", _style_box(Color(0.95, 0.77, 0.07, 0.97), Color(0.10, 0.11, 0.13, 1.0), 4, 14, 7))
	_gas_root.set_anchors_preset(Control.PRESET_BOTTOM_LEFT)
	_gas_root.offset_left = 14
	_gas_root.offset_right = 278
	_gas_root.offset_top = -204
	_gas_root.offset_bottom = -16
	_gas_root.visible = false
	_gas_root.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_root.add_child(_gas_root)

	var inner := PanelContainer.new()
	inner.add_theme_stylebox_override("panel", _style_box(Color(0.08, 0.09, 0.11, 1.0), Color(0.24, 0.26, 0.28, 0.95), 2, 9, 7))
	inner.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_gas_root.add_child(inner)

	var vb := VBoxContainer.new()
	vb.add_theme_constant_override("separation", 5)
	vb.mouse_filter = Control.MOUSE_FILTER_IGNORE
	inner.add_child(vb)

	# Top LED alarm lenses + MSA ALTAIR 4XR badge
	var top_h := HBoxContainer.new()
	top_h.add_theme_constant_override("separation", 6)
	top_h.mouse_filter = Control.MOUSE_FILTER_IGNORE
	vb.add_child(top_h)

	_gas_led_l = _make_gas_led(top_h)

	var brand := Label.new()
	brand.text = "MSA ALTAIR 4XR • PF&R"
	brand.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	brand.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	brand.add_theme_font_size_override("font_size", 11)
	brand.add_theme_color_override("font_color", Color(0.98, 0.82, 0.14))
	top_h.add_child(brand)

	_gas_led_r = _make_gas_led(top_h)

	# Recessed Backlit 4-Gas LCD Readout Grid (O2 / CO / LEL / HCN — PF&R Fireground Config!)
	var lcd := PanelContainer.new()
	lcd.add_theme_stylebox_override("panel", _style_box(Color(0.05, 0.10, 0.11, 1.0), Color(0.32, 0.45, 0.48, 0.75), 1, 5, 6))
	lcd.mouse_filter = Control.MOUSE_FILTER_IGNORE
	vb.add_child(lcd)

	var grid := GridContainer.new()
	grid.columns = 2
	grid.add_theme_constant_override("h_separation", 10)
	grid.add_theme_constant_override("v_separation", 4)
	grid.mouse_filter = Control.MOUSE_FILTER_IGNORE
	lcd.add_child(grid)

	var o2_pair := _make_gas_cell_pair(grid, "O2", "20.9%")
	_gas_o2_hdr = o2_pair[0]
	_gas_o2_val = o2_pair[1]
	var co_pair := _make_gas_cell_pair(grid, "CO", "0 ppm")
	_gas_co_hdr = co_pair[0]
	_gas_co_val = co_pair[1]
	var lel_pair := _make_gas_cell_pair(grid, "LEL", "0%")
	_gas_lel_hdr = lel_pair[0]
	_gas_lel_val = lel_pair[1]
	var hcn_pair := _make_gas_cell_pair(grid, "HCN", "0.0 ppm")
	_gas_hcn_hdr = hcn_pair[0]
	_gas_hcn_val = hcn_pair[1]
	_gas_h2s_val = _gas_hcn_val

	# Flashing LEL / CO / O2 / HCN Alarm Banner
	_gas_alarm_strip = PanelContainer.new()
	_gas_alarm_strip.add_theme_stylebox_override("panel", _style_box(Color(0.75, 0.06, 0.04, 0.96), Color(1.0, 0.40, 0.25, 1.0), 1, 4, 3))
	_gas_alarm_strip.visible = false
	_gas_alarm_strip.mouse_filter = Control.MOUSE_FILTER_IGNORE
	vb.add_child(_gas_alarm_strip)

	_gas_alarm_lbl = Label.new()
	_gas_alarm_lbl.text = "ALARM >= 10% LEL"
	_gas_alarm_lbl.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	_gas_alarm_lbl.add_theme_font_size_override("font_size", 11)
	_gas_alarm_lbl.add_theme_color_override("font_color", Color.WHITE)
	_gas_alarm_strip.add_child(_gas_alarm_lbl)

	_gas_status_lbl = Label.new()
	_gas_status_lbl.text = "NORMAL AIR • 4-GAS READY"
	_gas_status_lbl.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	_gas_status_lbl.add_theme_font_size_override("font_size", 10)
	_gas_status_lbl.add_theme_color_override("font_color", GAS_COL_SAFE)
	vb.add_child(_gas_status_lbl)


## One alarm lens. The child panel's soft shadow is its glow.
func _make_gas_led(parent: Node) -> ColorRect:
	var led := ColorRect.new()
	led.custom_minimum_size = Vector2(12, 10)
	led.size_flags_vertical = Control.SIZE_SHRINK_CENTER
	led.mouse_filter = Control.MOUSE_FILTER_IGNORE
	parent.add_child(led)
	var glow := Panel.new()
	glow.name = "Glow"
	glow.set_anchors_preset(Control.PRESET_FULL_RECT)
	glow.mouse_filter = Control.MOUSE_FILTER_IGNORE
	glow.visible = false
	var sb := StyleBoxFlat.new()
	sb.bg_color = Color(1.0, 0.36, 0.30)
	sb.shadow_color = Color(1.0, 0.10, 0.06, 0.75)
	sb.shadow_size = 9
	glow.add_theme_stylebox_override("panel", sb)
	led.add_child(glow)
	_set_gas_led(led, false, false)
	return led


func _set_gas_led(led: ColorRect, alarm: bool, lit: bool) -> void:
	led.color = GAS_COL_SAFE if not alarm else (Color(1.0, 0.16, 0.10) if lit else Color(0.34, 0.04, 0.04))
	(led.get_node("Glow") as Panel).visible = alarm and lit


func _make_gas_cell(grid: GridContainer, gas_name: String, init_val: String) -> Label:
	return _make_gas_cell_pair(grid, gas_name, init_val)[1]


func _make_gas_cell_pair(grid: GridContainer, gas_name: String, init_val: String) -> Array[Label]:
	var box := VBoxContainer.new()
	box.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	box.add_theme_constant_override("separation", 0)
	box.mouse_filter = Control.MOUSE_FILTER_IGNORE
	grid.add_child(box)

	var hdr := Label.new()
	hdr.text = gas_name
	hdr.add_theme_font_size_override("font_size", 9)
	hdr.add_theme_color_override("font_color", Color("cbd5e1"))
	box.add_child(hdr)

	var val := Label.new()
	val.text = init_val
	val.add_theme_font_size_override("font_size", 15)
	val.add_theme_color_override("font_color", GAS_COL_SAFE)
	box.add_child(val)
	return [hdr, val]


func _build_fallback_audio() -> void:
	_fallback_chirp_player = AudioStreamPlayer.new()
	_fallback_chirp_player.name = "GasMeterPiezoFallback"
	add_child(_fallback_chirp_player)

	# Pre-bake authentic 3.1 kHz MSA Altair TWA/Low dual-pulse piezo alarm chirp (110ms)
	var n := int(CHIRP_SAMPLE_RATE * 0.11)
	var s := PackedFloat32Array()
	s.resize(n)
	for i in range(n):
		var t := float(i) / float(CHIRP_SAMPLE_RATE)
		var pulse := 1.0 if (t < 0.042 or (t > 0.058 and t < 0.102)) else 0.0
		var env := minf(1.0, t / 0.003) * minf(1.0, (0.11 - t) / 0.005)
		s[i] = (sin(TAU * 3120.0 * t) * 0.65 + sin(TAU * 6240.0 * t) * 0.20) * pulse * env * 0.42
	_fallback_chirp_wav = _make_wav_16bit(s)

	# Pre-bake urgent MSA Altair STEL/IDLH High-Alarm rapid 3.4/2.75 kHz alternating warble (140ms)
	var nh := int(CHIRP_SAMPLE_RATE * 0.14)
	var sh := PackedFloat32Array()
	sh.resize(nh)
	for i in range(nh):
		var t := float(i) / float(CHIRP_SAMPLE_RATE)
		var freq := 3420.0 if (int(t * 28.0) % 2 == 0) else 2740.0
		var env := minf(1.0, t / 0.003) * minf(1.0, (0.14 - t) / 0.006)
		sh[i] = (sin(TAU * freq * t) * 0.72 + sin(TAU * freq * 2.0 * t) * 0.18) * env * 0.48
	_fallback_high_alarm_wav = _make_wav_16bit(sh)

	# Pre-bake brass quarter-turn wrench shutoff clunk (120ms)
	var n2 := int(CHIRP_SAMPLE_RATE * 0.12)
	var s2 := PackedFloat32Array()
	s2.resize(n2)
	for i in range(n2):
		var t := float(i) / float(CHIRP_SAMPLE_RATE)
		var env := exp(-t * 34.0)
		s2[i] = (sin(TAU * 220.0 * t) * 0.55 + sin(TAU * 780.0 * t) * 0.35 + sin(TAU * 1440.0 * t) * 0.18) * env * 0.6
	_fallback_clunk_wav = _make_wav_16bit(s2)


func _make_wav_16bit(samples: PackedFloat32Array) -> AudioStreamWAV:
	var wav := AudioStreamWAV.new()
	wav.format = AudioStreamWAV.FORMAT_16_BITS
	wav.mix_rate = CHIRP_SAMPLE_RATE
	wav.stereo = false
	var bytes := PackedByteArray()
	bytes.resize(samples.size() * 2)
	for i in range(samples.size()):
		var v := int(clampf(samples[i], -1.0, 1.0) * 32760.0)
		bytes[i * 2] = v & 0xFF
		bytes[i * 2 + 1] = (v >> 8) & 0xFF
	wav.data = bytes
	return wav


# =============================================================================
# UI REFRESH & HELPERS
# =============================================================================

func _sync_tic_visibility() -> void:
	if _pip_root != null:
		_pip_root.visible = (tic_mode == TicMode.PIP)
	if _full_root != null:
		_full_root.visible = (tic_mode == TicMode.FULLSCREEN)
	if _root != null:
		_root.visible = _hud_visible
	visible = _hud_visible


func _sync_gas_meter_visibility() -> void:
	gas_meter_visible = gas_meter_manual_visible or gas_leak_active or _dynamic_near
	if _gas_root != null:
		_gas_root.visible = gas_meter_visible
	if _root != null:
		_root.visible = _hud_visible
	visible = _hud_visible


func _refresh_tic_ui() -> void:
	var tf_int := roundi(spot_temp_f)
	var tc_val := (spot_temp_f - 32.0) / 1.8
	var tc_int := roundi(tc_val)
	var tf_str := ("%d,%03d°F" % [tf_int / 1000, tf_int % 1000]) if tf_int >= 1000 else ("%d°F" % tf_int)
	var temp_str := "%s / %d°C" % [tf_str, tc_int]
	var full_temp_str := ("%s  •  %s" % [temp_str, spot_target_kind]) if (spot_target_kind != "AMBIENT" and not spot_target_kind.is_empty()) else temp_str
	var temp_col := ti_basic_plus_color(tc_val)

	var pulse_alpha := 0.58 + 0.42 * sin(_clock * 8.5)
	var nuc_on := _nuc_pulse > 0.01

	if tic_mode == TicMode.FULLSCREEN:
		if _full_temp_lbl != null:
			_full_temp_lbl.text = full_temp_str
			_full_temp_lbl.add_theme_color_override("font_color", temp_col)
		if _full_hdr_lbl != null:
			_full_hdr_lbl.text = "FLIR K65 • PF&R E9   |   NFPA 1801 TI BASIC+" + ("  [NUC]" if nuc_on else "")
		if _full_victims != null:
			_full_victims.show_marks(_victim_marks)
		if _full_reticle != null:
			_full_reticle.spot_temp_f = spot_temp_f
			_full_reticle.concealed = concealed_hotspot_detected
			_full_reticle.nuc_active = nuc_on
			_full_reticle.clock_t = _clock
			_full_reticle.concealed_marks = _concealed_marks
			_full_reticle.queue_redraw()
		if _full_temp_bar != null:
			_full_temp_bar.spot_temp_f = spot_temp_f
			_full_temp_bar.queue_redraw()
		if _full_battery != null:
			_full_battery.pct = battery_pct
			_full_battery.queue_redraw()
		if _full_concealed_banner != null:
			_full_concealed_banner.visible = concealed_hotspot_detected
			_full_concealed_banner.modulate.a = pulse_alpha
			if _full_concealed_lbl != null:
				_full_concealed_lbl.text = "▲ OVERHAUL HOTSPOT DETECTED — PULL CEILING/WALL ▲" if _overhaul_hotspot_detected else "▲ CONCEALED HOTSPOT DETECTED — CHECK ATTIC ▲"
	elif tic_mode == TicMode.PIP:
		if _pip_temp_lbl != null:
			_pip_temp_lbl.text = temp_str
			_pip_temp_lbl.add_theme_color_override("font_color", temp_col)
		if _pip_victims != null:
			_pip_victims.show_marks(_victim_marks)
		if _pip_reticle != null:
			_pip_reticle.spot_temp_f = spot_temp_f
			_pip_reticle.concealed = concealed_hotspot_detected
			_pip_reticle.nuc_active = nuc_on
			_pip_reticle.clock_t = _clock
			_pip_reticle.concealed_marks = _concealed_marks
			_pip_reticle.queue_redraw()
		if _pip_temp_bar != null:
			_pip_temp_bar.spot_temp_f = spot_temp_f
			_pip_temp_bar.queue_redraw()
		if _pip_battery != null:
			_pip_battery.pct = battery_pct
			_pip_battery.queue_redraw()
		if _pip_concealed_banner != null:
			_pip_concealed_banner.visible = concealed_hotspot_detected
			_pip_concealed_banner.modulate.a = pulse_alpha
			if _pip_concealed_lbl != null:
				_pip_concealed_lbl.text = "OVERHAUL HOTSPOT — PULL DRYWALL" if _overhaul_hotspot_detected else "CONCEALED HOTSPOT DETECTED"


func _refresh_gas_meter_ui() -> void:
	if _gas_lel_val == null:
		return
	var lel_i := clampi(roundi(lel_pct), 0, 100)
	var co_i := roundi(co_ppm)
	var h2s_i := roundi(h2s_ppm)

	_gas_o2_val.text = "%.1f%%" % o2_pct
	_gas_co_val.text = "%d ppm" % co_i
	_gas_lel_val.text = "%d%%" % lel_i
	if _gas_hcn_val != null:
		_gas_hcn_val.text = ("%.1f ppm" % hcn_ppm) if hcn_ppm < 100.0 else ("%d ppm" % roundi(hcn_ppm))

	var o2_crit := (o2_pct < GAS_ALARM_O2_THRESHOLD or o2_pct > GAS_ALARM_O2_HIGH)
	var co_high := (co_ppm >= GAS_ALARM_CO_STEL)
	var co_low := (co_ppm >= GAS_ALARM_CO_THRESHOLD)
	var lel_crit := (lel_pct >= GAS_ALARM_LEL_THRESHOLD)
	var hcn_high := (hcn_ppm >= GAS_ALARM_HCN_HIGH)
	var hcn_low := (hcn_ppm >= GAS_ALARM_HCN_THRESHOLD)

	_gas_o2_val.add_theme_color_override("font_color", GAS_COL_CRITICAL if o2_crit else (GAS_COL_WARNING if o2_pct < 20.2 else GAS_COL_SAFE))
	_gas_co_val.add_theme_color_override("font_color", GAS_COL_CRITICAL if co_high else (GAS_COL_WARNING if co_low else GAS_COL_SAFE))
	_gas_lel_val.add_theme_color_override("font_color", GAS_COL_CRITICAL if lel_crit else (GAS_COL_WARNING if lel_pct > 2.0 else GAS_COL_SAFE))
	if _gas_hcn_val != null:
		_gas_hcn_val.add_theme_color_override("font_color", GAS_COL_CRITICAL if hcn_high else (GAS_COL_WARNING if hcn_low else GAS_COL_SAFE))

	if _gas_o2_hdr != null:
		_gas_o2_hdr.text = "O2  [LOW!]" if o2_pct < GAS_ALARM_O2_THRESHOLD else ("O2  [HIGH!]" if o2_pct > GAS_ALARM_O2_HIGH else "O2")
		_gas_o2_hdr.add_theme_color_override("font_color", GAS_COL_CRITICAL if o2_crit else Color("cbd5e1"))
	if _gas_co_hdr != null:
		_gas_co_hdr.text = "CO  [STEL!]" if co_high else ("CO  [TWA!]" if co_low else "CO")
		_gas_co_hdr.add_theme_color_override("font_color", GAS_COL_CRITICAL if co_high else (GAS_COL_WARNING if co_low else Color("cbd5e1")))
	if _gas_lel_hdr != null:
		_gas_lel_hdr.text = "LEL [PYRO!]" if backdraft_lel_surge else ("LEL [ALARM!]" if lel_crit else "LEL")
		_gas_lel_hdr.add_theme_color_override("font_color", GAS_COL_CRITICAL if lel_crit else Color("cbd5e1"))
	if _gas_hcn_hdr != null:
		_gas_hcn_hdr.text = "HCN [IDLH!]" if hcn_ppm >= GAS_ALARM_HCN_IDLH else ("HCN [STEL!]" if hcn_low else "HCN")
		_gas_hcn_hdr.add_theme_color_override("font_color", GAS_COL_CRITICAL if hcn_high else (GAS_COL_WARNING if hcn_low else Color("cbd5e1")))

	var flash_on := fmod(_clock * GAS_STROBE_HZ, 1.0) < 0.55
	if gas_alarm_active:
		_set_gas_led(_gas_led_l, true, flash_on)
		_set_gas_led(_gas_led_r, true, not flash_on)
		_gas_alarm_strip.visible = true
		_gas_alarm_strip.modulate.a = 1.0 if flash_on else 0.86      # the text has to stay readable
		if backdraft_lel_surge and lel_pct >= GAS_ALARM_LEL_THRESHOLD:
			_gas_alarm_lbl.text = "PYROLYSIS LEL SURGE (%d%%) — BACKDRAFT!" % lel_i
		elif lel_i >= GAS_HIGH_ALARM_LEL:
			_gas_alarm_lbl.text = "HIGH ALARM — EXPLOSIVE! (%d%% LEL)" % lel_i
		elif lel_pct >= GAS_STEL_LEL:
			_gas_alarm_lbl.text = "LEL HIGH ALARM! (%d%% LEL)" % lel_i
		elif lel_pct >= GAS_ALARM_LEL_THRESHOLD:
			_gas_alarm_lbl.text = "ALARM >= 10%% LEL (%d%%)" % lel_i
		elif hcn_ppm >= GAS_ALARM_HCN_IDLH:
			_gas_alarm_lbl.text = "HCN IDLH! (%.0f PPM) — SCBA!" % hcn_ppm
		elif co_ppm >= GAS_ALARM_CO_IDLH:
			_gas_alarm_lbl.text = "CO IDLH! (%d PPM) — SCBA!" % co_i
		elif o2_pct < GAS_ALARM_O2_IDLH:
			_gas_alarm_lbl.text = "O2 IDLH CRITICAL! (%.1f%%)" % o2_pct
		elif hcn_ppm >= GAS_ALARM_HCN_THRESHOLD:
			_gas_alarm_lbl.text = "HCN >= 4.7 PPM TOXIC! (%.1f PPM)" % hcn_ppm
		elif co_ppm >= GAS_ALARM_CO_STEL:
			_gas_alarm_lbl.text = "CO STEL HIGH ALARM! (%d PPM)" % co_i
		elif o2_pct < GAS_ALARM_O2_THRESHOLD:
			_gas_alarm_lbl.text = "O2 LOW <19.5%% (%.1f%%)" % o2_pct
		elif co_ppm >= GAS_ALARM_CO_THRESHOLD:
			_gas_alarm_lbl.text = "CO TWA ALARM >=35 (%d PPM)" % co_i
		elif h2s_ppm >= GAS_ALARM_H2S_STEL:
			_gas_alarm_lbl.text = "H2S STEL ALARM! (%d PPM)" % h2s_i
		else:
			_gas_alarm_lbl.text = "GAS ALARM (%d PPM H2S)" % h2s_i
		if _any_gas_flowing():
			_gas_status_lbl.text = GAS_SHUTOFF_COPY
		elif co_low and hcn_low:
			_gas_status_lbl.text = "TOXIC TWINS CO+HCN • SCBA REQ"
		else:
			_gas_status_lbl.text = "OSHA %s • SCBA REQ" % gas_alarm_tier
		_gas_status_lbl.add_theme_color_override("font_color", GAS_COL_CRITICAL)
	else:
		_set_gas_led(_gas_led_l, false, false)
		_set_gas_led(_gas_led_r, false, false)
		_gas_alarm_strip.visible = false
		if _dynamic_near:
			_gas_status_lbl.text = GAS_SHUTOFF_COPY
			_gas_status_lbl.add_theme_color_override("font_color", GAS_COL_WARNING)
		elif gas_valve_closed:
			_gas_status_lbl.text = "GAS MAIN SECURED • LEL 0%"
			_gas_status_lbl.add_theme_color_override("font_color", Color(0.45, 0.94, 0.98))
		elif gas_leak_active:
			_gas_status_lbl.text = "GAS CALL ACTIVE • SWEEP AREA"
			_gas_status_lbl.add_theme_color_override("font_color", GAS_COL_WARNING)
		else:
			_gas_status_lbl.text = "NORMAL AIR • 4-GAS READY"
			_gas_status_lbl.add_theme_color_override("font_color", GAS_COL_SAFE)


func _get_active_camera() -> Camera3D:
	if camera_override != null and is_instance_valid(camera_override):
		return camera_override
	if is_inside_tree() and get_viewport() != null:
		return get_viewport().get_camera_3d()
	return null


func _resolve_actor_position() -> Vector3:
	if is_inside_tree() and get_parent() != null:
		var player_node := get_parent().get_node_or_null("Player_Firefighter") as Node3D
		if player_node != null and is_instance_valid(player_node):
			return player_node.global_position
	var cam := _get_active_camera()
	if cam != null:
		return cam.global_position
	return Vector3.ZERO


func _discover_optional_scene_nodes() -> void:
	var p := get_parent()
	if p == null:
		return
	for c: Node in p.get_children():
		if crash_physics == null and c.get_script() != null and str(c.get_script().resource_path).ends_with("vehicle_crash_physics.gd"):
			crash_physics = c
		elif living_npcs == null and c.get_script() != null and str(c.get_script().resource_path).ends_with("living_npcs.gd"):
			living_npcs = c
