class_name ReadingSmokeSizeUpHUD
extends CanvasLayer
## Wave 15S — Battalion Chief 360° "Reading Smoke" (Dave Dodson VVDC) Size-Up Training Overlay
## & Automatic Battalion Chief C4 External Radio Callout Advisor.
##
## Features:
##   - Sleek, unobtrusive dark-glass right-edge card (336 px wide, y=248..~575 on 1600x960)
##     positioned cleanly in the right-margin corridor between SimHUD's top-right Objective
##     Checklist (y <= 236) and TacticalToolsController's FLIR K65 TIC PIP (y >= 598), with
##     zero overlap against the minimap, top-left telemetry, ALTAIR 4XR gas meter, or bottom keybar.
##   - OFF by default in clean cinematic mode unless active fire + explicitly enabled via
##     toggle_visible() / [F4], OR auto-shown in Training Mode when within 65 m of an active fire.
##   - 1:1 data contract with FireZoneDynamics.get_vvdc_state() / FirePropagationEngine telemetry:
##       1. VOLUME   (LIGHT / MODERATE / HEAVY / PRESSURIZED FULL)
##       2. VELOCITY (LAZY LAMINAR / TURBULENT PUSH / PULSING / PUMPING! / VIOLENT JET / INRUSH SUCTION)
##       3. DENSITY  (WISPY TRANSLUCENT / THICK OPAQUE / BLACK FUEL-RICH)
##       4. COLOR    (Live painted pill: WHITE STEAM / LIGHT GREY / BROWN WOOD / ATTIC / TURBULENT BLACK / ORANGE ROLLOVER)
##   - Chief Tactical Interpretation that quotes the live numbers behind it (backdraft primed, flashover, steam knockdown),
##     and a Compartment Telemetry Footer:
##     `Upper: 612°C / 1134°F | O2: 12.4% | Fuel: 8.1%`
##     `Neutral Plane: 0.85 m / 2.8 ft | HRR: 2.4 MW`
##     `Floor Flux: 17.2 kW/m²` with a gauge marked at 20, where a room flashes over
##   - Automatic Battalion Chief C4 radio transition callouts via `chief_smoke_callout(headline, radio_line, severity)`
##     fired ONCE per major smoke regime transition with anti-spam hysteresis and cooldown.

signal chief_smoke_callout(headline: String, radio_line: String, severity: String)
signal overlay_visibility_changed(shown: bool)

enum SmokeRegime {
	NONE = 0,
	INCIPIENT = 1,
	FUEL_LIMITED = 2,
	ATTIC_PUSH = 3,
	VENT_LIMITED_PUMPING = 4,
	FLASHOVER = 5,
	BACKDRAFT_INRUSH = 6,
	WATER_STEAM_SHIFT = 7,
}

# V15 AAA Studio HUD layout bounds calibrated for 1600x960 (clamped on smaller viewports):
#   - Top-Left Player Stats:   x=[14, 342],  y=[14, 108]
#   - Top-Left Tool/Hydrant:   x=[14, 328],  y=[118, 208]
#   - Top-Left Objectives:     x=[14, 300],  y=[216, 370]
#   - Top-Right Radar:         x=[1362,1586], y=[14, 238]
#   - Top-Right GPS Strip:     x=[1362,1586], y=[242, 282]
#   - ALTAIR 4XR Gas (if on):  x=[14, 274],  y=[378, 554]
#   - FLIR K65 TIC PIP:        x=[1238,1584], y=[598, 852]
#   - SCBA/Roof micro-strip:   x=[380, 1220], y=[-88..-58] bottom-anchored
#   - Transient [E] prompt:    x=centered,    y=[-48..-16] bottom-anchored
#   -> Chief VVDC Card:        x=[1250,1586], y=[292, <=586]  (ZERO OVERLAP — ReadingSmoke sits
#      cleanly below the top-right minimap+GPS, strictly above the FLIR TIC PIP).
const CARD_WIDTH: float = 336.0
const CARD_RIGHT_MARGIN: float = 14.0
const CARD_TOP_Y: float = 292.0
const CARD_MAX_HEIGHT: float = 304.0
const CARD_MIN_TOP_Y: float = 84.0
const CARD_BOTTOM_CLEARANCE: float = 68.0
const AUTO_SHOW_RANGE_M: float = 65.0

const FLASHOVER_FLUX_KW_M2: float = FireZoneDynamics.FLASHOVER_KW_M2
const FLUX_GAUGE_MAX: float = 40.0
const FUEL_LEAN_PCT: float = FireZoneDynamics.LFL_YF * 100.0

const DEFAULT_CALLOUT_COOLDOWN_SEC: float = 6.5
const DEFAULT_REANNOUNCE_COOLDOWN_SEC: float = 18.0
const POLL_INTERVAL_SEC: float = 0.12

# Palette (matches V15 unified SimHUD / TacticalMinimap matte obsidian-slate design language)
const COL_BG := Color(0.045, 0.055, 0.072, 0.78)
const COL_INNER_BG := Color(0.035, 0.045, 0.060, 0.84)
const COL_BORDER := Color(1.0, 1.0, 1.0, 0.14)
const COL_TEXT_PRIMARY := Color(0.94, 0.96, 0.99, 0.98)
const COL_TEXT_MUTED := Color(0.66, 0.74, 0.84, 0.90)
const COL_EMERALD := Color(0.30, 0.95, 0.61)
const COL_AMBER := Color(1.0, 0.76, 0.28)
const COL_ORANGE := Color(1.0, 0.45, 0.14)
const COL_CRIMSON := Color(1.0, 0.27, 0.23)
const COL_CYAN := Color(0.32, 0.88, 1.0)
const COL_WOOD_BROWN := Color(0.45, 0.31, 0.20)
const COL_PYROLYSIS_TAN := Color(0.76, 0.64, 0.34)
const COL_STEAM_WHITE := Color(0.90, 0.93, 0.96)
const COL_LIGHT_GREY := Color(0.77, 0.80, 0.84)
const COL_SOOT_BLACK := Color(0.08, 0.075, 0.075)

const REGIME_NAMES := {
	SmokeRegime.NONE: "NONE",
	SmokeRegime.INCIPIENT: "INCIPIENT",
	SmokeRegime.FUEL_LIMITED: "FUEL_LIMITED",
	SmokeRegime.ATTIC_PUSH: "ATTIC_PUSH",
	SmokeRegime.VENT_LIMITED_PUMPING: "VENT_LIMITED_PUMPING",
	SmokeRegime.FLASHOVER: "FLASHOVER",
	SmokeRegime.BACKDRAFT_INRUSH: "BACKDRAFT_INRUSH",
	SmokeRegime.WATER_STEAM_SHIFT: "WATER_STEAM_SHIFT",
}

const REGIME_PRIORITY := {
	SmokeRegime.NONE: 0,
	SmokeRegime.INCIPIENT: 1,
	SmokeRegime.FUEL_LIMITED: 1,
	SmokeRegime.ATTIC_PUSH: 2,
	SmokeRegime.VENT_LIMITED_PUMPING: 3,
	SmokeRegime.FLASHOVER: 4,
	SmokeRegime.BACKDRAFT_INRUSH: 5,
	SmokeRegime.WATER_STEAM_SHIFT: 3,
}

# Public configuration
var training_mode: bool = false
var radio_callouts_enabled: bool = true
var callout_cooldown_sec: float = DEFAULT_CALLOUT_COOLDOWN_SEC
var reannounce_cooldown_sec: float = DEFAULT_REANNOUNCE_COOLDOWN_SEC
var auto_show_range_m: float = AUTO_SHOW_RANGE_M
var fire_source: Object = null
var actor_node: Node3D = null

# Visibility & state tracking
var _hud_visible: bool = true
var _mobile_mode: bool = false
var _active_fire: bool = false
var _distance_to_fire_m: float = 9999.0
## 0 = auto (OFF in clean cinematic mode; ON in training_mode within 65m), 1 = user forced ON, -1 = user dismissed
var _manual_override_state: int = 0
var _card_shown: bool = false

# Live VVDC physics snapshot
var _current_regime: int = SmokeRegime.NONE
var _volume_frac: float = 0.0
var _volume_label: String = "LIGHT"
var _velocity_mps: float = 0.0
var _turbulence: float = 0.0
var _puff_hz: float = 0.0
var _puff_phase: float = 0.0
var _inrush_pull: float = 0.0
var _velocity_mode: int = 0   # 0=laminar, 1=turbulent, 2=pulsing, 3=violent_jet, 4=inrush
var _velocity_label: String = "LAZY LAMINAR (0.0 m/s)"
var _density_frac: float = 0.0
var _density_sigma: float = 0.0
var _density_label: String = "WISPY TRANSLUCENT"
var _color_label: String = "LIGHT GREY"
var _color_swatch: Color = COL_LIGHT_GREY
var _color_rollover_glow: float = 0.0
var _steam_fraction: float = 0.0
var _wood_smoke_ratio: float = 0.0
var _pyrolysis: float = 0.0
var _temp_upper_c: float = 22.0
var _o2_pct: float = 20.9
var _neutral_plane_m: float = 2.40
var _hrr_mw: float = 0.0
var _floor_flux: float = -1.0                   # kW/m², negative when the source does not report it. Fuel likewise
var _fuel_pct: float = -1.0
var _blast_pa: float = 0.0                      # highest pressure of the backdraft under way
var _velocity_peak: float = 0.0                 # crest of a pulsing push, held so that the number can be read
var _bd_stage: String = ""
var _bd_primed: bool = false
var _flashed: bool = true                       # a source that only names the regime means the real thing
var _knocked_down: bool = false
var _red_flag_callout: String = "THIN LAMINAR GREY SMOKE — EARLY CONTENTS FIRE — HIGH NEUTRAL PLANE"
var _interpretation_text: String = "Thin wispy light-grey laminar smoke — early contents fire, high neutral plane."
var _telemetry_plain_text: String = "Upper: 22°C / 72°F | HRR: 0.00 MW"
var _sizeup_viewed_sec: float = 0.0
var _regimes_observed: Array[String] = []
var _red_flags_observed: int = 0

# Radio callout anti-spam state
var _sim_clock: float = 0.0
var _poll_accum: float = 0.0
var _last_announced_regime: int = SmokeRegime.NONE
var _last_announced_priority: int = 0
var _last_any_callout_time: float = -1000.0
var _regime_announced_times: Dictionary = {}   # int(SmokeRegime) -> float
var _last_callout_headline: String = ""
var _last_callout_radio_line: String = ""
var _last_callout_severity: String = ""
var _tx_flash_timer: float = 0.0
var _pulse_clock: float = 0.0

# Optional radio sink (only used if caller explicitly calls connect_radio_sink)
var _radio_sink: Object = null
var _subtitle_hud_sink: Object = null

# UI nodes
var _root: Control = null
var _card: PanelContainer = null
var _card_style: StyleBoxFlat = null
var _regime_pill: PanelContainer = null
var _regime_pill_style: StyleBoxFlat = null
var _regime_pill_label: Label = null
var _key_hint_label: Label = null

var _volume_bar: _VvdcMeterBar = null
var _volume_value_label: Label = null
var _velocity_bar: _VelocityWaveBar = null
var _velocity_value_label: Label = null
var _density_bar: _VvdcMeterBar = null
var _density_value_label: Label = null
var _color_pill: _SmokeColorPill = null
var _neutral_plane_bar: _NeutralPlaneBar = null
var _neutral_plane_value_label: Label = null

var _interp_panel: PanelContainer = null
var _interp_style: StyleBoxFlat = null
var _interp_tx_badge: Label = null
var _red_flag_label: Label = null
var _interp_label: Label = null

var _telemetry_footer: RichTextLabel = null
var _flux_gauge: _FluxGauge = null


# =============================================================================
# CUSTOM RETINA VECTOR GAUGE CONTROLS (Zero External Assets)
# =============================================================================

class _VvdcMeterBar extends Control:
	var fill_frac: float = 0.0
	var fill_color: Color = Color(0.55, 0.72, 0.88)
	var border_color: Color = Color(1.0, 1.0, 1.0, 0.22)
	var pulse_amount: float = 0.0
	var pulse_phase: float = 0.0
	var dark_soot_mode: bool = false

	func _draw() -> void:
		var r := Rect2(Vector2.ZERO, size)
		if r.size.x < 4.0 or r.size.y < 4.0:
			return
		var bg := StyleBoxFlat.new()
		bg.bg_color = Color(0.08, 0.11, 0.16, 0.92)
		bg.border_color = border_color
		bg.set_border_width_all(1)
		bg.set_corner_radius_all(3)
		draw_style_box(bg, r)

		var clamped := clampf(fill_frac, 0.0, 1.0)
		var inner_w := (r.size.x - 2.0) * clamped
		if inner_w >= 2.0:
			var fill_rect := Rect2(1.0, 1.0, inner_w, r.size.y - 2.0)
			var col := fill_color
			if pulse_amount > 0.01:
				var p := 0.5 + 0.5 * sin(pulse_phase)
				col = col.lerp(Color(1.0, 0.36, 0.18), p * pulse_amount * 0.45)
			var fg := StyleBoxFlat.new()
			fg.bg_color = col
			fg.set_corner_radius_all(2)
			if dark_soot_mode:
				fg.border_color = Color(0.95, 0.42, 0.18, 0.72)
				fg.border_width_right = 2
			draw_style_box(fg, fill_rect)
			# Crisp top highlight sheen
			draw_rect(Rect2(2.0, 1.5, maxf(0.0, inner_w - 2.0), 2.0), Color(1.0, 1.0, 1.0, 0.16), true)

		# 4-tier Dodson calibration ticks (25%, 50%, 75%)
		for i in range(1, 4):
			var tx := r.size.x * (float(i) * 0.25)
			draw_line(Vector2(tx, 2.0), Vector2(tx, r.size.y - 2.0), Color(1.0, 1.0, 1.0, 0.14), 1.0)


class _FluxGauge extends Control:
	## Heat on the floor, with a mark where a room flashes over.
	var flux: float = 0.0
	var mark: float = 20.0
	var full: float = 40.0

	func _draw() -> void:
		if size.x < 8.0 or size.y < 4.0:
			return
		draw_rect(Rect2(Vector2.ZERO, size), Color(0.08, 0.11, 0.16, 0.92), true)
		var near := clampf(flux / mark, 0.0, 1.0)
		var col := Color(0.30, 0.95, 0.61).lerp(Color(1.0, 0.76, 0.28), smoothstep(0.25, 0.60, near)).lerp(Color(1.0, 0.27, 0.23), smoothstep(0.70, 1.0, near))
		draw_rect(Rect2(0.0, 0.0, size.x * clampf(flux / full, 0.0, 1.0), size.y), col, true)
		var x := size.x * mark / full
		draw_line(Vector2(x, 0.0), Vector2(x, size.y), Color(1.0, 1.0, 1.0, 0.95), 2.0)


class _NeutralPlaneBar extends Control:
	## Live compartment neutral-plane indicator: left = floor (0 m), right = ceiling (2.65 m).
	## Smoke layer fills from the ceiling downward; white tick marks 0.90 m (3 ft crouched helmet line).
	var neutral_plane_m: float = 2.40
	var ceiling_m: float = 2.65
	var accent_color: Color = Color(0.32, 0.88, 1.0)

	func _draw() -> void:
		var r := Rect2(Vector2.ZERO, size)
		if r.size.x < 8.0 or r.size.y < 5.0:
			return
		var bg := StyleBoxFlat.new()
		bg.bg_color = Color(0.08, 0.12, 0.18, 0.92)
		bg.border_color = Color(1.0, 1.0, 1.0, 0.20)
		bg.set_border_width_all(1)
		bg.set_corner_radius_all(3)
		draw_style_box(bg, r)

		var inner_w := r.size.x - 2.0
		var inner_h := r.size.y - 2.0
		var np_frac := clampf(neutral_plane_m / maxf(ceiling_m, 1.0), 0.0, 1.0)
		# Clean air below neutral plane (left side) vs hot smoke bank above neutral plane (right side)
		var split_x := 1.0 + inner_w * np_frac
		var smoke_w := maxf(0.0, (1.0 + inner_w) - split_x)
		if smoke_w >= 1.5:
			var smoke_col := Color(accent_color.r, accent_color.g, accent_color.b, 0.62)
			draw_rect(Rect2(split_x, 1.0, smoke_w, inner_h), smoke_col, true)
		# Crisp glowing neutral-plane interface line
		draw_line(Vector2(split_x, 1.0), Vector2(split_x, r.size.y - 1.0), Color(1.0, 0.96, 0.85, 0.95), 2.0)
		# 0.90 m (3 ft) firefighter crouch threshold tick
		var crouch_x := 1.0 + inner_w * clampf(0.90 / maxf(ceiling_m, 1.0), 0.0, 1.0)
		draw_line(Vector2(crouch_x, 1.0), Vector2(crouch_x, r.size.y - 1.0), Color(1.0, 0.36, 0.28, 0.70), 1.0)


class _VelocityWaveBar extends Control:
	## Animated flow-regime visualizer:
	## mode 0 = laminar smooth lines, 1 = turbulent eddies, 2 = breathing pulse,
	## 3 = violent jet streaks, 4 = inward suction chevrons (BACKDRAFT INRUSH!)
	var flow_mode: int = 0
	var speed_norm: float = 0.15
	var turbulence: float = 0.15
	var anim_clock: float = 0.0
	var puff_phase: float = 0.0
	var accent_color: Color = Color(0.45, 0.85, 0.96)

	func _draw() -> void:
		var r := Rect2(Vector2.ZERO, size)
		if r.size.x < 8.0 or r.size.y < 6.0:
			return
		var bg := StyleBoxFlat.new()
		bg.bg_color = Color(0.07, 0.10, 0.15, 0.94)
		bg.border_color = Color(accent_color.r, accent_color.g, accent_color.b, 0.42)
		bg.set_border_width_all(1)
		bg.set_corner_radius_all(3)
		draw_style_box(bg, r)

		var w := r.size.x - 4.0
		var h := r.size.y - 4.0
		var mid_y := r.size.y * 0.5
		var amp_max := maxf(2.0, h * 0.38)

		if flow_mode == 4:
			# BACKDRAFT INRUSH: flashing inward suction chevrons pulling LEFT (<<<)
			var flash := 0.55 + 0.45 * sin(anim_clock * 14.0)
			var col := Color(1.0, 0.30, 0.16, 0.95).lerp(Color(1.0, 0.88, 0.24, 1.0), flash * 0.55)
			draw_rect(Rect2(1.0, 1.0, r.size.x - 2.0, r.size.y - 2.0), Color(0.55, 0.06, 0.04, 0.42 * flash), true)
			var spacing := 14.0
			var shift := fmod(anim_clock * 54.0, spacing)
			var cx := r.size.x - 6.0 - shift
			while cx > 6.0:
				var p_tip := Vector2(cx - 4.5, mid_y)
				var p_top := Vector2(cx + 2.5, mid_y - amp_max)
				var p_bot := Vector2(cx + 2.5, mid_y + amp_max)
				draw_line(p_top, p_tip, col, 1.8, true)
				draw_line(p_tip, p_bot, col, 1.8, true)
				cx -= spacing
			return

		# Subtle speed fill backdrop
		var fill_w := w * clampf(speed_norm, 0.06, 1.0)
		var pulse_mod := 1.0
		if flow_mode == 2:
			pulse_mod = 0.55 + 0.45 * sin(puff_phase)
			fill_w = w * clampf(0.28 + 0.72 * pulse_mod, 0.12, 1.0)
		draw_rect(
			Rect2(2.0, 2.0, fill_w, h),
			Color(accent_color.r, accent_color.g, accent_color.b, 0.22 if flow_mode != 2 else (0.18 + 0.30 * pulse_mod)),
			true
		)

		# Live flow waveform
		var pts := PackedVector2Array()
		var segs := 20
		var scroll := anim_clock * (2.6 + speed_norm * 9.5)
		for i in range(segs + 1):
			var u := float(i) / float(segs)
			var x := 2.0 + u * w
			var wave := 0.0
			if flow_mode == 0:
				wave = sin(u * 7.0 - scroll * 0.65) * 0.32
			elif flow_mode == 1:
				wave = sin(u * 13.0 - scroll) * 0.55 + sin(u * 27.0 - scroll * 1.8) * 0.35 * turbulence
			elif flow_mode == 2:
				wave = sin(u * 10.0 - scroll * 0.9) * (0.25 + 0.75 * pulse_mod)
			else:
				wave = sin(u * 19.0 - scroll * 1.55) * 0.65 + cos(u * 35.0 - scroll * 2.4) * 0.35
			pts.append(Vector2(x, mid_y + wave * amp_max))
		if pts.size() >= 2:
			draw_polyline(pts, accent_color, 1.6, true)

		# Breathing beat indicator pip on right end during PULSING / PUMPING!
		if flow_mode == 2:
			var pip_r := 2.4 + 1.5 * pulse_mod
			draw_circle(Vector2(r.size.x - 7.0, mid_y), pip_r, Color(1.0, 0.30, 0.22, 0.55 + 0.45 * pulse_mod))


class _SmokeColorPill extends Control:
	## Live painted smoke color swatch pill with automatic high-contrast label & molten rollover glow.
	var swatch_color: Color = Color(0.77, 0.80, 0.84)
	var label_text: String = "LIGHT GREY"
	var rollover_glow: float = 0.0
	var anim_clock: float = 0.0

	func _draw() -> void:
		var r := Rect2(Vector2.ZERO, size)
		if r.size.x < 10.0 or r.size.y < 8.0:
			return
		var luma := swatch_color.r * 0.299 + swatch_color.g * 0.587 + swatch_color.b * 0.114
		var is_dark := luma < 0.45

		var pill := StyleBoxFlat.new()
		pill.bg_color = swatch_color
		pill.set_corner_radius_all(5)
		pill.set_border_width_all(1)
		if rollover_glow > 0.25:
			var flicker := 0.72 + 0.28 * sin(anim_clock * 11.0)
			pill.border_color = Color(1.0, 0.50, 0.12, 0.92 * flicker)
		elif is_dark:
			pill.border_color = Color(0.86, 0.90, 0.96, 0.42)
		else:
			pill.border_color = Color(0.18, 0.24, 0.32, 0.55)
		draw_style_box(pill, r)

		# Molten internal fire-rollover glow painted inside black smoke pill for ORANGE ROLLOVER
		if rollover_glow > 0.15:
			var pulse := 0.80 + 0.20 * sin(anim_clock * 9.5)
			var glow_w := r.size.x * clampf(0.42 + 0.26 * rollover_glow, 0.35, 0.75)
			var glow_x := (r.size.x - glow_w) * 0.5
			var outer_glow := StyleBoxFlat.new()
			outer_glow.bg_color = Color(0.96, 0.34, 0.05, 0.62 * rollover_glow * pulse)
			outer_glow.set_corner_radius_all(4)
			draw_style_box(outer_glow, Rect2(glow_x, 2.0, glow_w, r.size.y - 4.0))
			var core_glow := StyleBoxFlat.new()
			core_glow.bg_color = Color(1.0, 0.64, 0.14, 0.50 * rollover_glow * pulse)
			core_glow.set_corner_radius_all(3)
			draw_style_box(core_glow, Rect2(glow_x + glow_w * 0.22, 4.0, glow_w * 0.56, maxf(2.0, r.size.y - 8.0)))

		# Subtle top bevel sheen
		draw_rect(Rect2(3.0, 1.5, maxf(0.0, r.size.x - 6.0), 2.0), Color(1.0, 1.0, 1.0, 0.16), true)

		# High-contrast centered label
		var font := ThemeDB.fallback_font
		if font != null:
			var font_sz := 10
			var txt_col := Color(0.98, 0.99, 1.0, 0.98) if (is_dark or rollover_glow > 0.25) else Color(0.07, 0.10, 0.15, 0.98)
			var ascent := font.get_ascent(font_sz)
			var descent := font.get_descent(font_sz)
			var base_y := (r.size.y + ascent - descent) * 0.5
			if is_dark or rollover_glow > 0.25:
				draw_string(font, Vector2(1.0, base_y + 1.0), label_text, HORIZONTAL_ALIGNMENT_CENTER, r.size.x, font_sz, Color(0.0, 0.0, 0.0, 0.78))
			draw_string(font, Vector2(0.0, base_y), label_text, HORIZONTAL_ALIGNMENT_CENTER, r.size.x, font_sz, txt_col)


# =============================================================================
# LIFECYCLE & INPUT
# =============================================================================

func _ready() -> void:
	name = "ReadingSmokeSizeUpHUD"
	layer = 4
	_build_ui()
	_sync_card_layout()
	call_deferred("_sync_card_layout")
	_refresh_visibility()
	var vp := get_viewport()
	if vp != null and not vp.size_changed.is_connected(_sync_card_layout):
		vp.size_changed.connect(_sync_card_layout)


func _process(delta: float) -> void:
	var dt := clampf(delta, 0.0, 0.1)
	advance_clock(dt)
	if fire_source != null and is_instance_valid(fire_source):
		_poll_accum += dt
		if _poll_accum >= POLL_INTERVAL_SEC:
			_poll_accum = 0.0
			update_from_fire_source(fire_source)


func _unhandled_input(event: InputEvent) -> void:
	if not (event is InputEventKey):
		return
	var kev := event as InputEventKey
	if not kev.pressed or kev.echo:
		return
	if kev.keycode == KEY_F4:
		toggle_visible()
		var vp := get_viewport()
		if vp != null:
			vp.set_input_as_handled()


# =============================================================================
# PUBLIC SETUP, VISIBILITY & TOGGLE API
# =============================================================================

func setup(fire_src: Object = null, actor_ref: Node3D = null, enable_training_mode: bool = false) -> void:
	fire_source = fire_src
	actor_node = actor_ref
	training_mode = enable_training_mode
	_refresh_visibility()


func set_fire_source(fire_src: Object) -> void:
	fire_source = fire_src


func set_actor_node(actor_ref: Node3D) -> void:
	actor_node = actor_ref


func set_training_mode(enabled: bool) -> void:
	training_mode = enabled
	_refresh_visibility()


func set_hud_visible(vis: bool) -> void:
	_hud_visible = vis
	_refresh_visibility()


func set_mobile_mode(is_mobile: bool) -> void:
	_mobile_mode = is_mobile
	if _key_hint_label != null:
		_key_hint_label.visible = not _mobile_mode


## Optional helper to forward Chief C4 radio callouts straight into BOECRadioAudio / SimHUD
## when main.gd prefers direct wiring rather than connecting to `chief_smoke_callout`.
func connect_radio_sink(boec_radio_ref: Object = null, sim_hud_ref: Object = null) -> void:
	_radio_sink = boec_radio_ref
	_subtitle_hud_sink = sim_hud_ref


## Toggles the Chief's 360° VVDC Size-Up card ([F4]).
## Respects the clean cinematic policy: stays hidden when no fire is active, but remembers
## the enabled state so it appears as soon as a fire activates. Returns true if visible now.
func toggle_visible() -> bool:
	if _card_shown:
		_manual_override_state = -1
	else:
		if _active_fire:
			_manual_override_state = 1
		else:
			_manual_override_state = 0 if _manual_override_state == 1 else 1
	_refresh_visibility()
	return _card_shown


func set_overlay_enabled(enabled: bool) -> void:
	_manual_override_state = 1 if enabled else -1
	_refresh_visibility()


func is_card_visible() -> bool:
	return _card_shown


func get_card_rect() -> Rect2:
	if _card == null:
		return Rect2()
	return Rect2(_card.position, _card.size)


func get_current_regime_name() -> String:
	return str(REGIME_NAMES.get(_current_regime, "NONE"))


func get_red_flag_callout() -> String:
	return _red_flag_callout


func get_dodson_sizeup_summary() -> Dictionary:
	var np_status := "HIGH"
	if _neutral_plane_m < 1.0:
		np_status = "CRITICAL LOW"
	elif _neutral_plane_m < 1.65:
		np_status = "BANKING MID"
	return {
		"regime": get_current_regime_name(),
		"volume": _volume_label,
		"velocity": _velocity_label,
		"density": _density_label,
		"color": _color_label,
		"neutral_plane_m": _neutral_plane_m,
		"neutral_plane_status": np_status,
		"red_flag_callout": _red_flag_callout,
		"sizeup_viewed_sec": _sizeup_viewed_sec,
		"regimes_observed": _regimes_observed.duplicate(),
		"red_flags_observed": _red_flags_observed,
		"card_visible": _card_shown,
	}


func reset_for_new_incident() -> void:
	_manual_override_state = 0
	_active_fire = false
	_current_regime = SmokeRegime.NONE
	_last_announced_regime = SmokeRegime.NONE
	_last_announced_priority = 0
	_last_any_callout_time = -1000.0
	_regime_announced_times.clear()
	_last_callout_headline = ""
	_last_callout_radio_line = ""
	_last_callout_severity = ""
	_red_flag_callout = "THIN LAMINAR GREY SMOKE — EARLY CONTENTS FIRE — HIGH NEUTRAL PLANE"
	_sizeup_viewed_sec = 0.0
	_regimes_observed.clear()
	_red_flags_observed = 0
	_tx_flash_timer = 0.0
	_velocity_peak = 0.0
	_refresh_visibility()


## Advances internal animation & radio-cooldown clocks (called by _process and headless tests).
func advance_clock(dt: float) -> void:
	if dt <= 0.0:
		return
	_sim_clock += dt
	_pulse_clock += dt
	if _card_shown and _active_fire:
		_sizeup_viewed_sec += dt
	if _puff_hz > 0.05:
		_puff_phase = fmod(_puff_phase + TAU * _puff_hz * dt, TAU)
	else:
		_puff_phase = fmod(_puff_phase + dt * 3.0, TAU)
	if _tx_flash_timer > 0.0:
		_tx_flash_timer = maxf(0.0, _tx_flash_timer - dt)
		if _interp_tx_badge != null:
			_interp_tx_badge.visible = _tx_flash_timer > 0.0
			_interp_tx_badge.modulate.a = clampf(_tx_flash_timer / 0.65, 0.0, 1.0)
	if _card_shown:
		_tick_visual_animations()


# =============================================================================
# LIVE VVDC TELEMETRY INGESTION (1:1 with FireZoneDynamics.get_vvdc_state())
# =============================================================================

## Pulls live smoke state from a FireZoneDynamics or FirePropagationEngine instance (duck-typed).
func update_from_fire_source(fire_src: Object = null, distance_m: float = -1.0) -> void:
	var src := fire_src if fire_src != null else fire_source
	if src == null or not is_instance_valid(src):
		return
	var state: Dictionary = {}
	if src.has_method("get_vvdc_state"):
		var res: Variant = src.call("get_vvdc_state")
		if res is Dictionary:
			state = (res as Dictionary).duplicate()
	elif src.has_method("get_vvdc_telemetry"):
		var res: Variant = src.call("get_vvdc_telemetry")
		if res is Dictionary:
			state = (res as Dictionary).duplicate()
	elif src.has_method("get_reading_smoke_telemetry"):
		var res: Variant = src.call("get_reading_smoke_telemetry")
		if res is Dictionary:
			state = (res as Dictionary).duplicate()
	elif src.has_method("get_fire_status"):
		var res: Variant = src.call("get_fire_status")
		if res is Dictionary:
			state = (res as Dictionary).duplicate()

	if state.is_empty():
		return

	# Merge fire status active/extinguished flag if querying a composite engine
	if not state.has("active") and src.has_method("get_fire_status"):
		var fs: Variant = src.call("get_fire_status")
		if fs is Dictionary:
			var fsd := fs as Dictionary
			state["active"] = bool(fsd.get("active", false))
			if fsd.has("extinguished"):
				state["extinguished"] = bool(fsd.get("extinguished", false))

	var dist := distance_m
	if dist < 0.0 and src.has_method("get_fire_center"):
		var fc: Variant = src.call("get_fire_center")
		if fc is Vector3:
			dist = _compute_distance_to_point(fc as Vector3)

	update_vvdc_state(state, dist)


## Ingests a VVDC telemetry dictionary directly (matching FireZoneDynamics.get_vvdc_state()
## and FirePropagationEngine.get_reading_smoke_telemetry() 1:1).
func update_vvdc_state(state: Dictionary, distance_m: float = -1.0) -> void:
	if distance_m >= 0.0:
		_distance_to_fire_m = distance_m
	elif state.has("distance_m"):
		_distance_to_fire_m = maxf(0.0, float(state.get("distance_m", 9999.0)))

	var was_active := _active_fire
	var extinguished := bool(state.get("extinguished", false))
	var active_flag := bool(state.get("active", true)) and (not extinguished)
	if state.has("regime") and str(state.get("regime", "")).to_upper() == "NONE":
		active_flag = false
	_active_fire = active_flag

	if not _active_fire:
		if was_active:
			_current_regime = SmokeRegime.NONE
		_refresh_visibility()
		return

	if not was_active:
		# Fresh fire start: restore automatic training-mode visibility if previously dismissed
		if _manual_override_state == -1:
			_manual_override_state = 0

	# Flatten optional nested room/attic/vvdc sub-dicts while preserving top-level overrides
	var merged: Dictionary = {}
	for sub_key: String in ["attic", "room", "vvdc"]:
		if state.has(sub_key) and state[sub_key] is Dictionary:
			var sub_d := state[sub_key] as Dictionary
			for k: Variant in sub_d.keys():
				merged[k] = sub_d[k]
	for k: Variant in state.keys():
		merged[k] = state[k]

	# 1. Extract core compartment thermodynamics (supporting both SI fraction and % / kW / MW aliases)
	_temp_upper_c = _pick_float(merged, ["temp_upper_c", "upper_temp_c", "room_temp_upper_c", "room_avg_temp_c", "max_temp_c"], 22.0)
	var raw_o2 := _pick_float(merged, ["o2_pct", "o2_percent"], -1.0)
	if raw_o2 < 0.0:
		var o2_frac := _pick_float(merged, ["o2_fraction", "o2"], 0.209)
		raw_o2 = o2_frac * 100.0 if o2_frac <= 1.0 else o2_frac
	_o2_pct = clampf(raw_o2, 0.0, 21.0)
	_neutral_plane_m = maxf(0.0, _pick_float(merged, ["neutral_plane_m", "neutral_plane_y", "layer_interface_y", "smoke_layer_m"], 2.20))

	if merged.has("hrr_mw"):
		_hrr_mw = maxf(0.0, float(merged.get("hrr_mw", 0.0)))
	else:
		var hrr_kw := _pick_float(merged, ["hrr_kw", "hrr", "heat_release_kw"], 0.0)
		_hrr_mw = maxf(0.0, hrr_kw / 1000.0)

	_floor_flux = _pick_float(merged, ["floor_flux_kw_m2", "floor_flux_kwm2"], -1.0)
	var fuel := _pick_float(merged, ["pyrolysis_fuel_frac", "fuel_mass_fraction"], -1.0)
	_fuel_pct = fuel * 100.0 if fuel >= 0.0 else -1.0
	_pyrolysis = clampf(_pick_float(merged, ["pyrolysis", "pyrolysis_frac"], 0.0), 0.0, 1.0)
	_bd_stage = str(merged.get("backdraft_stage", "")).to_upper()
	_blast_pa = maxf(_blast_pa, _pick_float(merged, ["overpressure_pa", "pressure_pa"], 0.0)) if _bd_stage == "DEFLAGRATION" else 0.0
	_bd_primed = bool(merged.get("backdraft_primed", false))
	_flashed = bool(merged.get("flashover_active", true))
	_knocked_down = str(merged.get("stage", "")) == "KNOCKDOWN"

	# 2. Extract VVDC physical descriptors
	_volume_frac = clampf(_pick_float(merged, ["vvdc_volume", "volume", "volume_frac", "smoke_volume"], 0.25), 0.0, 1.0)
	_velocity_mps = maxf(0.0, _pick_float(merged, ["vvdc_velocity_mps", "vent_velocity_mps", "velocity_mps", "exit_velocity_mps", "v_out_mps", "velocity"], 1.0))
	_velocity_peak = maxf(_velocity_mps, _velocity_peak * 0.94)
	_turbulence = clampf(_pick_float(merged, ["vvdc_turbulence", "turbulence"], 0.15), 0.0, 1.0)
	_puff_hz = maxf(0.0, _pick_float(merged, ["puff_hz", "breathing_hz", "pulse_hz"], 0.0))
	if bool(merged.get("is_pulsing", false)) or bool(merged.get("is_pumping", false)):
		_puff_hz = maxf(_puff_hz, 0.60)
	_inrush_pull = clampf(_pick_float(merged, ["inrush_pull", "inward_suction", "backdraft_inrush_strength"], 0.0), 0.0, 1.0)
	if bool(merged.get("inrush_active", false)) or bool(merged.get("backdraft_inrush_active", false)):
		_inrush_pull = maxf(_inrush_pull, 1.0)
	_steam_fraction = clampf(_pick_float(merged, ["steam_fraction", "vvdc_steam_mix", "steam_mix"], 0.0), 0.0, 1.0)
	# Wood smoke shows from outside as far as the attic has smoke in it and pushes it out
	var attic_wood := _pick_float(merged, ["attic_wood_ratio"], 0.0)
	if merged.has("attic_smoke_density") and merged.has("eave_velocity_mps"):
		attic_wood *= clampf(1.6 * float(merged["attic_smoke_density"]), 0.0, 1.0) * smoothstep(0.4, 1.4, float(merged["eave_velocity_mps"]))
	_wood_smoke_ratio = clampf(maxf(_pick_float(merged, ["wood_smoke_ratio", "wood_ratio"], 0.0), attic_wood), 0.0, 1.0)

	if merged.has("vvdc_density_sigma") or merged.has("density_sigma") or merged.has("sigma_t") or merged.has("extinction_sigma"):
		_density_sigma = maxf(0.0, _pick_float(merged, ["vvdc_density_sigma", "density_sigma", "sigma_t", "extinction_sigma"], 0.4))
		_density_frac = clampf(_density_sigma / 5.5, 0.0, 1.0)
	else:
		_density_frac = clampf(_pick_float(merged, ["vvdc_density", "density", "density_frac"], 0.25), 0.0, 1.0)
		_density_sigma = _density_frac * 5.5

	# 3. Classify canonical SmokeRegime (exact string/enum match + physics fallback)
	var regime := _classify_regime(merged)
	_current_regime = regime
	var rname := get_current_regime_name()
	if not _regimes_observed.has(rname) and rname != "NONE":
		_regimes_observed.append(rname)
		if regime in [SmokeRegime.ATTIC_PUSH, SmokeRegime.VENT_LIMITED_PUMPING, SmokeRegime.FLASHOVER, SmokeRegime.BACKDRAFT_INRUSH]:
			_red_flags_observed += 1

	# 4. Derive Dodson VVDC labels & live painted color swatch
	_compute_vvdc_labels(merged, regime)

	# 5. Update UI widgets & visibility
	_apply_state_to_ui(regime)
	_refresh_visibility()

	# 6. Evaluate Battalion Chief C4 automatic radio transition callout
	_maybe_emit_chief_callout(regime)


func get_vvdc_display_snapshot() -> Dictionary:
	return {
		"visible": _card_shown,
		"active_fire": _active_fire,
		"distance_m": _distance_to_fire_m,
		"regime": get_current_regime_name(),
		"volume_label": _volume_label,
		"volume_frac": _volume_frac,
		"velocity_label": _velocity_label,
		"velocity_mps": _velocity_mps,
		"puff_hz": _puff_hz,
		"density_label": _density_label,
		"density_frac": _density_frac,
		"color_label": _color_label,
		"color_swatch": _color_swatch,
		"red_flag_callout": _red_flag_callout,
		"interpretation": _interpretation_text,
		"temp_upper_c": _temp_upper_c,
		"neutral_plane_m": _neutral_plane_m,
		"floor_flux_kw_m2": _floor_flux,
		"fuel_pct": _fuel_pct,
		"o2_pct": _o2_pct,
		"hrr_mw": _hrr_mw,
		"telemetry_footer": _telemetry_plain_text,
		"last_callout_headline": _last_callout_headline,
		"last_callout_radio_line": _last_callout_radio_line,
		"last_callout_severity": _last_callout_severity,
	}


# =============================================================================
# REGIME CLASSIFICATION & DODSON VVDC INTERPRETATION
# =============================================================================

func _classify_regime(state: Dictionary) -> int:
	# Explicit regime key (string or FireZoneDynamics integer enum 0..6 — including FireZoneDynamics' "stage")
	var raw_regime: Variant = null
	for k: String in ["regime", "regime_name", "vvdc_regime", "fire_regime", "stage", "state"]:
		if state.has(k):
			raw_regime = state.get(k)
			break

	if raw_regime is String:
		var token := (raw_regime as String).strip_edges().to_upper().replace("-", "_").replace(" ", "_")
		match token:
			"INCIPIENT", "EARLY":
				return SmokeRegime.INCIPIENT
			"FUEL_LIMITED", "GROWTH":
				return SmokeRegime.FUEL_LIMITED
			"ATTIC_PUSH", "ATTIC_EAVE_PUSH", "ATTIC_EXTENSION", "ATTIC", "EAVE_PUSH":
				return SmokeRegime.ATTIC_PUSH
			"VENT_LIMITED", "VENT_LIMITED_PUMPING", "PUMPING", "BREATHING", "BLACK_FIRE":
				return SmokeRegime.VENT_LIMITED_PUMPING
			"FLASHOVER", "FLOW_PATH", "DOOR_OPEN_GROWTH", "RAPID_GROWTH", "VENTILATION_INDUCED_FLASHOVER":
				return SmokeRegime.FLASHOVER
			"BACKDRAFT", "BACKDRAFT_INRUSH", "BACKDRAFT_BLAST", "BACKDRAFT_DETONATED", "SMOKE_EXPLOSION":
				return SmokeRegime.BACKDRAFT_INRUSH
			"SUPPRESSION_STEAM", "WATER_STEAM_SHIFT", "WATER_ON_FIRE", "READING_WATER", "STEAM_SHIFT", "SUPPRESSION", "KNOCKDOWN":
				return SmokeRegime.WATER_STEAM_SHIFT
	elif raw_regime is int:
		# Matches spec §2.3 FireRegime enum (0..6)
		match int(raw_regime):
			0: return SmokeRegime.INCIPIENT
			1: return SmokeRegime.FUEL_LIMITED
			2: return SmokeRegime.ATTIC_PUSH
			3: return SmokeRegime.VENT_LIMITED_PUMPING
			4: return SmokeRegime.FLASHOVER
			5: return SmokeRegime.BACKDRAFT_INRUSH
			6: return SmokeRegime.WATER_STEAM_SHIFT

	# Physics-driven fallback classification (NIST CFAST / Dodson thresholds)
	var bd_phase := int(state.get("backdraft_phase", 0))
	if bool(state.get("backdraft_inrush", false)) or bool(state.get("backdraft_active", false)) or bd_phase == 1 or bd_phase == 2 or _inrush_pull >= 0.35:
		return SmokeRegime.BACKDRAFT_INRUSH
	if _steam_fraction >= 0.35 or bool(state.get("steam_shift", false)) or bool(state.get("suppression_active", false)):
		return SmokeRegime.WATER_STEAM_SHIFT
	if _temp_upper_c >= 600.0 or bool(state.get("flashover", false)) or bool(state.get("flow_path_active", false)):
		return SmokeRegime.FLASHOVER
	if (_o2_pct < 14.0 and _temp_upper_c >= 340.0) or _puff_hz >= 0.25 or bool(state.get("backdraft_primed", false)):
		return SmokeRegime.VENT_LIMITED_PUMPING
	if (_wood_smoke_ratio >= 0.55 and _temp_upper_c >= 160.0) or bool(state.get("attic_push", false)) or bool(state.get("attic_extension", false)):
		return SmokeRegime.ATTIC_PUSH
	if _temp_upper_c >= 160.0 or _hrr_mw >= 0.25:
		return SmokeRegime.FUEL_LIMITED
	return SmokeRegime.INCIPIENT


func _compute_vvdc_labels(state: Dictionary, regime: int) -> void:
	# 1. VOLUME
	var vol_lbl_override := _pick_string(state, ["vvdc_volume_label", "volume_label"])
	if not vol_lbl_override.is_empty():
		_volume_label = vol_lbl_override.to_upper()
	elif _volume_frac >= 0.82 or regime == SmokeRegime.VENT_LIMITED_PUMPING or regime == SmokeRegime.FLASHOVER or regime == SmokeRegime.BACKDRAFT_INRUSH:
		_volume_label = "PRESSURIZED FULL"
		_volume_frac = maxf(_volume_frac, 0.86)
	elif _volume_frac >= 0.56:
		_volume_label = "HEAVY"
	elif _volume_frac >= 0.28:
		_volume_label = "MODERATE"
	else:
		_volume_label = "LIGHT"

	# 2. VELOCITY
	var bd_phase := int(state.get("backdraft_phase", 0))
	var sucking := _bd_stage == "INRUSH"
	if _bd_stage == "" or _bd_stage == "NONE":
		sucking = bd_phase == 1 or _inrush_pull >= 0.35 or _velocity_mps < 6.5
	if regime == SmokeRegime.BACKDRAFT_INRUSH and sucking:
		_velocity_mode = 4
		var inrush_spd := _pick_float(state, ["inrush_velocity_mps", "intake_velocity_mps"], _velocity_mps)
		_velocity_label = "INRUSH SUCTION!! (-%.1f m/s)" % inrush_spd
	elif regime == SmokeRegime.BACKDRAFT_INRUSH:
		_velocity_mode = 3
		_velocity_label = "VIOLENT JET (%.1f m/s)" % _velocity_mps
	elif regime == SmokeRegime.VENT_LIMITED_PUMPING or _puff_hz >= 0.25:
		_velocity_mode = 2
		var hz := _puff_hz if _puff_hz >= 0.15 else 0.6
		_puff_hz = hz
		_velocity_label = "PUMPING! %.1f Hz, %.1f m/s" % [hz, _velocity_peak]
	elif _velocity_mps >= 6.0 or (regime == SmokeRegime.FLASHOVER and _velocity_mps >= 5.2):
		_velocity_mode = 3
		_velocity_label = "VIOLENT JET (%.1f m/s)" % _velocity_mps
	elif _turbulence >= 0.42 or _velocity_mps >= 2.5 or regime == SmokeRegime.ATTIC_PUSH or regime == SmokeRegime.FLASHOVER:
		_velocity_mode = 1
		_velocity_label = "TURBULENT PUSH (%.1f m/s)" % _velocity_mps
	else:
		_velocity_mode = 0
		_velocity_label = "LAZY LAMINAR (%.1f m/s)" % _velocity_mps

	# 3. DENSITY
	if regime == SmokeRegime.WATER_STEAM_SHIFT or _steam_fraction >= 0.45:
		_density_label = "THICK OPAQUE" if _density_frac >= 0.48 else "WISPY TRANSLUCENT"
	elif _density_frac >= 0.68 or _density_sigma >= 3.2 or regime == SmokeRegime.VENT_LIMITED_PUMPING or regime == SmokeRegime.FLASHOVER or regime == SmokeRegime.BACKDRAFT_INRUSH:
		_density_label = "BLACK FUEL-RICH"
		_density_frac = maxf(_density_frac, 0.74)
	elif _density_frac >= 0.34 or _density_sigma >= 1.2 or regime == SmokeRegime.ATTIC_PUSH:
		_density_label = "THICK OPAQUE"
	else:
		_density_label = "WISPY TRANSLUCENT"

	# 4. COLOR + Live Painted Color Pill
	var raw_albedo: Variant = _pick_variant(state, ["vvdc_albedo_rgb", "albedo_rgb", "smoke_color", "color_rgb", "color", "albedo"])
	var parsed_col := _parse_color(raw_albedo)
	var fire_glow := clampf(_pick_float(state, ["fire_glow", "rollover_glow", "internal_glow"], 0.0), 0.0, 1.0)
	_color_rollover_glow = 0.0

	if regime == SmokeRegime.WATER_STEAM_SHIFT or _steam_fraction >= 0.45:
		_color_label = "WHITE STEAM"
		_color_swatch = parsed_col.lerp(COL_STEAM_WHITE, 0.55) if parsed_col.a > 0.5 else COL_STEAM_WHITE
	elif regime == SmokeRegime.BACKDRAFT_INRUSH or (regime == SmokeRegime.FLASHOVER and (_flashed or fire_glow >= 0.45)):
		_color_label = "ORANGE ROLLOVER"
		_color_swatch = Color(0.11, 0.08, 0.07)
		_color_rollover_glow = maxf(0.85, fire_glow)
	elif regime == SmokeRegime.FLASHOVER:
		_color_label = "TURBULENT BLACK"
		_color_swatch = COL_SOOT_BLACK
		_color_rollover_glow = maxf(0.35, fire_glow)
	elif regime == SmokeRegime.VENT_LIMITED_PUMPING:
		if _bd_primed or _pyrolysis >= 0.25 or (_fuel_pct >= FUEL_LEAN_PCT and _o2_pct < 14.0):
			_color_label = "PULSING TAN/YELLOW"
			_color_swatch = parsed_col.lerp(COL_PYROLYSIS_TAN, 0.65) if parsed_col.a > 0.5 else COL_PYROLYSIS_TAN
		else:
			_color_label = "TURBULENT BLACK"
			_color_swatch = parsed_col.lerp(COL_SOOT_BLACK, 0.65) if parsed_col.a > 0.5 else COL_SOOT_BLACK
	elif regime == SmokeRegime.ATTIC_PUSH or _wood_smoke_ratio >= 0.50:
		_color_label = "BROWN WOOD / ATTIC"
		_color_swatch = parsed_col.lerp(COL_WOOD_BROWN, 0.45) if parsed_col.a > 0.5 else COL_WOOD_BROWN
	else:
		_color_label = "LIGHT GREY"
		_color_swatch = parsed_col.lerp(COL_LIGHT_GREY, 0.45) if parsed_col.a > 0.5 else COL_LIGHT_GREY

	var override_lbl := _pick_string(state, ["vvdc_color_label", "color_label", "color_name"]).to_upper()
	if override_lbl in ["WHITE STEAM", "LIGHT GREY", "BROWN WOOD / ATTIC", "PULSING TAN/YELLOW", "TURBULENT BLACK", "ORANGE ROLLOVER"]:
		_color_label = override_lbl

	# 5. Live Dave Dodson Tactical Red-Flag Callout & Interpretation Line
	_red_flag_callout = _get_red_flag_for_regime(regime)
	_interpretation_text = _get_interpretation_for_regime(regime)

	# 6. Compact Compartment Telemetry Footer
	_telemetry_plain_text = _telemetry_text(false)


func _get_red_flag_for_regime(regime: int) -> String:
	match regime:
		SmokeRegime.FLASHOVER:
			return "TURBULENT BLACK FAST-PUSHING SMOKE — FLASHOVER IMMINENT"
		SmokeRegime.VENT_LIMITED_PUMPING:
			return "PULSING TAN/YELLOW SMOKE AT CLOSED DOOR — BACKDRAFT RISK — COOL & VENT BEFORE ENTRY"
		SmokeRegime.WATER_STEAM_SHIFT:
			return "WHITE STEAM KNOCKDOWN — FIRE DARKENING DOWN"
		SmokeRegime.BACKDRAFT_INRUSH:
			return "SMOKE SUCKING INWARD AT DOOR — BACKDRAFT INRUSH — GET DOWN!"
		SmokeRegime.ATTIC_PUSH:
			return "PRESSURIZED BROWN EAVE SMOKE — ATTIC / STRUCTURAL WOOD — PULL CEILING"
		SmokeRegime.FUEL_LIMITED:
			return "DARKENING FASTER SMOKE — GROWING FIRE — DEPLOY ATTACK LINE"
		SmokeRegime.INCIPIENT:
			return "THIN LAMINAR GREY SMOKE — EARLY CONTENTS FIRE — HIGH NEUTRAL PLANE"
		_:
			return "MONITORING EXTERIOR SMOKE CONDITIONS (VVDC)"


func _telemetry_text(colored: bool) -> String:
	## The footer's readings, for the card with BBCode or for snapshots without.
	var hot := "#ff6b6b"
	var warn := "#fbbf24"
	var calm := "#e2e8f0"
	var paint := func(hex: String, text: String) -> String:
		return "[color=%s]%s[/color]" % [hex, text] if colored else text
	var temp: String = paint.call(hot if _temp_upper_c >= 550.0 else (warn if _temp_upper_c >= 300.0 else calm),
		"%d°C / %d°F" % [roundi(_temp_upper_c), roundi(_temp_upper_c * 1.8 + 32.0)])
	var hrr: String = paint.call("#ff7b3b" if _hrr_mw >= 2.0 else (warn if _hrr_mw >= 0.8 else calm),
		("%.1f MW" if _hrr_mw >= 1.0 else "%.2f MW") % _hrr_mw)
	var plane: String = paint.call(warn if _neutral_plane_m < 1.10 else calm, "%.2f m / %.1f ft" % [_neutral_plane_m, _neutral_plane_m * 3.2808])
	var o2: String = paint.call(hot if _o2_pct <= 13.5 else (warn if _o2_pct <= 16.0 else "#4ade80"), "%.1f%%" % _o2_pct)
	var out := "Upper: %s | O2: %s" % [temp, o2]
	if _fuel_pct >= 0.0:
		out += " | Fuel: " + str(paint.call(hot if _fuel_pct >= FUEL_LEAN_PCT else calm, "%.1f%%" % _fuel_pct))
	out += "\nNeutral Plane: %s | HRR: %s" % [plane, hrr]
	if _floor_flux >= 0.0:
		out += "\nFloor Flux: %s (flashover at %d)" % [
			paint.call(hot if _floor_flux >= 0.7 * FLASHOVER_FLUX_KW_M2 else (warn if _floor_flux >= 5.0 else calm), "%.1f kW/m²" % _floor_flux),
			roundi(FLASHOVER_FLUX_KW_M2)]
	return out


func _get_interpretation_for_regime(regime: int) -> String:
	## What the smoke says and what to do about it, with the readings that say so. Three lines of the card at most.
	var upper := roundi(_temp_upper_c)
	match regime:
		SmokeRegime.INCIPIENT:
			return "Thin light-grey laminar smoke, high neutral plane: early contents fire. Good time for an interior attack."
		SmokeRegime.FUEL_LIMITED:
			return "Smoke darkening and banking down: growing fire that still has air. Get water on it before it runs short."
		SmokeRegime.ATTIC_PUSH:
			return "PRESSURIZED BROWN SMOKE FROM EAVES: attic and structural wood involved! Pull ceiling, watch for truss failure."
		SmokeRegime.VENT_LIMITED_PUMPING:
			if _bd_primed and _fuel_pct >= 0.0:
				return "BACKDRAFT PRIMED: %d°C, %.1f%% O2, %.0f%% fuel. NO ENTRY! Vent the roof BEFORE opening any door." % [upper, _o2_pct, _fuel_pct]
			return "BLACK SMOKE PULSING: starved of air and filling with fuel. BACKDRAFT RISK! Vent roof BEFORE forcing entry!"
		SmokeRegime.FLASHOVER:
			if not _flashed:
				if _floor_flux >= 0.0:
					return "FLASHOVER RISK: %.0f of %d kW/m² on the floor and the fire has air. Cool the overhead NOW or get out!" % [
						_floor_flux, roundi(FLASHOVER_FLUX_KW_M2)]
				return "FLOW PATH OPEN: air drawing low, black smoke roaring high. FLASHOVER RISK! Cool the overhead NOW!"
			if _floor_flux >= 0.0:
				return "FLASHOVER: %.0f kW/m² on the floor, %d°C overhead. Room untenable, even in gear. Hit it hard from the opening!" % [_floor_flux, upper]
			return "FLASHOVER: the whole room is burning. Untenable, even in gear. Hit it hard from the opening!"
		SmokeRegime.BACKDRAFT_INRUSH:
			if _bd_stage == "DEFLAGRATION":
				var blast := "%.1f kPa blast, f" % (_blast_pa / 1000.0) if _blast_pa >= 300.0 else "F"
				return "BACKDRAFT! " + blast + "ireball out of the opening and glass going. STAY DOWN!"
			return "BACKDRAFT INRUSH: smoke sucked back inside. GET DOWN and clear of the opening!!"
		SmokeRegime.WATER_STEAM_SHIFT:
			if _knocked_down:
				return "KNOCKDOWN: upper layer at %d°C, lazy steam, no push. Overhaul and check for extension." % upper
			return "STEAM KNOCKDOWN: %d°C and falling, %d%% steam overhead. Good water! Keep flowing, then ventilate." % [
				upper, roundi(_steam_fraction * 100.0)]
		_:
			return "Standing by, monitoring exterior smoke conditions."


# =============================================================================
# BATTALION CHIEF C4 AUTOMATIC RADIO SIZE-UP CALLOUTS (ANTI-SPAM COOLDOWN)
# =============================================================================

func _maybe_emit_chief_callout(regime: int) -> void:
	if not radio_callouts_enabled or regime == SmokeRegime.NONE:
		return
	# Normalize FUEL_LIMITED into INCIPIENT callout bucket so early growth doesn't double-key C4
	var callout_key := SmokeRegime.INCIPIENT if regime == SmokeRegime.FUEL_LIMITED else regime
	if callout_key == _last_announced_regime:
		return

	# Block rapid chattering back to a recently announced regime
	if _regime_announced_times.has(callout_key):
		var elapsed_same := _sim_clock - float(_regime_announced_times[callout_key])
		if elapsed_same < reannounce_cooldown_sec:
			return

	var new_prio := int(REGIME_PRIORITY.get(callout_key, 1))
	var elapsed_any := _sim_clock - _last_any_callout_time
	var is_first := _last_announced_regime == SmokeRegime.NONE
	var is_escalation := new_prio > _last_announced_priority
	var is_water_milestone := callout_key == SmokeRegime.WATER_STEAM_SHIFT
	var is_critical_life_safety := callout_key == SmokeRegime.BACKDRAFT_INRUSH or callout_key == SmokeRegime.FLASHOVER

	if not (is_first or is_escalation or is_water_milestone or is_critical_life_safety or elapsed_any >= callout_cooldown_sec):
		return

	var payload := _callout_payload_for_regime(callout_key)
	var headline := str(payload["headline"])
	var radio_line := str(payload["radio_line"])
	var severity := str(payload["severity"])

	_last_announced_regime = callout_key
	_last_announced_priority = new_prio
	_last_any_callout_time = _sim_clock
	_regime_announced_times[callout_key] = _sim_clock
	_last_callout_headline = headline
	_last_callout_radio_line = radio_line
	_last_callout_severity = severity
	_tx_flash_timer = 4.2
	if _interp_tx_badge != null:
		_interp_tx_badge.visible = true
		_interp_tx_badge.modulate.a = 1.0

	chief_smoke_callout.emit(headline, radio_line, severity)

	if _radio_sink != null and is_instance_valid(_radio_sink) and _radio_sink.has_method("announce_tactical_transmission"):
		_radio_sink.call("announce_tactical_transmission", "CHIEF_C4", radio_line, "CHIEF VANCE (C4)")
	elif _subtitle_hud_sink != null and is_instance_valid(_subtitle_hud_sink) and _subtitle_hud_sink.has_method("show_radio_subtitle"):
		_subtitle_hud_sink.call("show_radio_subtitle", "CHIEF VANCE (C4)", radio_line, 5.2)


func _callout_payload_for_regime(regime: int) -> Dictionary:
	match regime:
		SmokeRegime.INCIPIENT, SmokeRegime.FUEL_LIMITED:
			return {
				"headline": "C4 360° SIZE-UP: THIN LAMINAR GREY SMOKE",
				"radio_line": "Engine 9 from Battalion 4 on TAC-2 — light wispy grey laminar smoke, high neutral plane. Early contents fire — good visibility for interior attack.",
				"severity": "INFO",
			}
		SmokeRegime.ATTIC_PUSH:
			return {
				"headline": "C4 360° WARNING: PRESSURIZED BROWN EAVE SMOKE",
				"radio_line": "Engine 9, Battalion 4 on 360! Pressurized brown wood smoke pushing from the eaves — attic and structural wood involvement! Pull ceiling and watch roof trusses!",
				"severity": "WARNING",
			}
		SmokeRegime.VENT_LIMITED_PUMPING:
			return {
				"headline": "C4 RED FLAG: PULSING TAN/YELLOW SMOKE — BACKDRAFT RISK!",
				"radio_line": "HOLD ENTRY, Engine 9! Battalion 4 on TAC-2 — pulsing tan/yellow smoke at the closed door, fuel-rich and oxygen-starved — BACKDRAFT RISK! Cool and vent BEFORE entry!",
				"severity": "CRITICAL",
			}
		SmokeRegime.FLASHOVER:
			return {
				"headline": "C4 RED FLAG: TURBULENT BLACK FAST-PUSHING SMOKE — FLASHOVER IMMINENT!",
				"radio_line": "Engine 9 from Battalion 4 on TAC-2 — turbulent black fast-pushing smoke with ceiling rollover — FLASHOVER IMMINENT! Cool the overhead immediately or withdraw!",
				"severity": "CRITICAL",
			}
		SmokeRegime.BACKDRAFT_INRUSH:
			return {
				"headline": "C4 EMERGENCY: BACKDRAFT INRUSH — GET DOWN!!",
				"radio_line": "ALL COMPANIES ON TAC-2, GET DOWN!! Smoke sucking back inward at the doorway — BACKDRAFT INRUSH! Clear the opening!",
				"severity": "CRITICAL",
			}
		SmokeRegime.WATER_STEAM_SHIFT:
			return {
				"headline": "C4 READS WATER: WHITE STEAM KNOCKDOWN — FIRE DARKENING DOWN",
				"radio_line": "Good water on the seat, Engine 9! Battalion 4 reading white steam knockdown from Side Alpha — fire darkening down and smoke velocity dropping!",
				"severity": "POSITIVE",
			}
		_:
			return {
				"headline": "C4 360° SMOKE UPDATE",
				"radio_line": "Battalion 4 monitoring exterior smoke conditions on TAC-2.",
				"severity": "INFO",
			}


# =============================================================================
# UI CONSTRUCTION & STYLING
# =============================================================================

func _panel_style(bg: Color, border: Color, left_w: int = 1, radius: int = 8, pad_h: int = 10, pad_v: int = 8) -> StyleBoxFlat:
	var sb := StyleBoxFlat.new()
	sb.bg_color = bg
	sb.border_color = border
	sb.border_width_left = left_w
	sb.border_width_right = 1
	sb.border_width_top = 1
	sb.border_width_bottom = 1
	sb.set_corner_radius_all(radius)
	sb.content_margin_left = pad_h
	sb.content_margin_right = pad_h
	sb.content_margin_top = pad_v
	sb.content_margin_bottom = pad_v
	return sb


func _build_ui() -> void:
	_root = Control.new()
	_root.name = "ReadingSmokeRoot"
	_root.set_anchors_preset(Control.PRESET_FULL_RECT)
	_root.mouse_filter = Control.MOUSE_FILTER_IGNORE
	add_child(_root)

	_card = PanelContainer.new()
	_card.name = "ChiefSmokeSizeUpCard"
	_card_style = _panel_style(COL_BG, Color(COL_AMBER.r, COL_AMBER.g, COL_AMBER.b, 0.45), 3, 9, 10, 8)
	_card.add_theme_stylebox_override("panel", _card_style)
	_card.anchor_left = 1.0
	_card.anchor_right = 1.0
	_card.anchor_top = 0.0
	_card.anchor_bottom = 0.0
	_card.offset_left = -(CARD_RIGHT_MARGIN + CARD_WIDTH)
	_card.offset_right = -CARD_RIGHT_MARGIN
	_card.offset_top = CARD_TOP_Y
	_card.offset_bottom = CARD_TOP_Y
	_card.custom_minimum_size = Vector2(CARD_WIDTH, 0.0)
	_card.size_flags_vertical = Control.SIZE_SHRINK_BEGIN
	_card.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_card.visible = false
	_root.add_child(_card)

	var vb := VBoxContainer.new()
	vb.add_theme_constant_override("separation", 4)
	vb.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_card.add_child(vb)

	# 1. Header Strip
	var hdr := HBoxContainer.new()
	hdr.add_theme_constant_override("separation", 5)
	hdr.mouse_filter = Control.MOUSE_FILTER_IGNORE
	vb.add_child(hdr)

	var title_lbl := Label.new()
	title_lbl.text = "CHIEF 360° SMOKE SIZE-UP"
	title_lbl.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	title_lbl.add_theme_font_size_override("font_size", 11)
	title_lbl.add_theme_color_override("font_color", COL_AMBER)
	title_lbl.mouse_filter = Control.MOUSE_FILTER_IGNORE
	hdr.add_child(title_lbl)

	_regime_pill = PanelContainer.new()
	_regime_pill_style = _panel_style(Color(0.10, 0.22, 0.30, 0.92), Color(COL_CYAN.r, COL_CYAN.g, COL_CYAN.b, 0.70), 1, 5, 6, 2)
	_regime_pill.add_theme_stylebox_override("panel", _regime_pill_style)
	_regime_pill.mouse_filter = Control.MOUSE_FILTER_IGNORE
	hdr.add_child(_regime_pill)

	_regime_pill_label = Label.new()
	_regime_pill_label.text = "VVDC"
	_regime_pill_label.add_theme_font_size_override("font_size", 9)
	_regime_pill_label.add_theme_color_override("font_color", COL_CYAN)
	_regime_pill_label.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_regime_pill.add_child(_regime_pill_label)

	_key_hint_label = Label.new()
	_key_hint_label.text = "[F4]"
	_key_hint_label.add_theme_font_size_override("font_size", 9)
	_key_hint_label.add_theme_color_override("font_color", Color(0.68, 0.75, 0.84, 0.80))
	_key_hint_label.mouse_filter = Control.MOUSE_FILTER_IGNORE
	hdr.add_child(_key_hint_label)

	var div1 := ColorRect.new()
	div1.color = Color(1.0, 1.0, 1.0, 0.12)
	div1.custom_minimum_size = Vector2(0.0, 1.0)
	div1.mouse_filter = Control.MOUSE_FILTER_IGNORE
	vb.add_child(div1)

	# 2. Four Live VVDC Gauge Rows (Volume, Velocity, Density, Color) + Neutral Plane Micro-Gauge
	var vvdc_box := VBoxContainer.new()
	vvdc_box.add_theme_constant_override("separation", 3)
	vvdc_box.mouse_filter = Control.MOUSE_FILTER_IGNORE
	vb.add_child(vvdc_box)

	# Row 1: VOLUME
	var vol_row := _make_vvdc_row(vvdc_box, "VOLUME")
	_volume_bar = _VvdcMeterBar.new()
	_volume_bar.custom_minimum_size = Vector2(96.0, 12.0)
	_volume_bar.size_flags_vertical = Control.SIZE_SHRINK_CENTER
	_volume_bar.mouse_filter = Control.MOUSE_FILTER_IGNORE
	vol_row.add_child(_volume_bar)
	_volume_value_label = _make_value_label(vol_row, "LIGHT")

	# Row 2: VELOCITY
	var vel_row := _make_vvdc_row(vvdc_box, "VELOCITY")
	_velocity_bar = _VelocityWaveBar.new()
	_velocity_bar.custom_minimum_size = Vector2(96.0, 14.0)
	_velocity_bar.size_flags_vertical = Control.SIZE_SHRINK_CENTER
	_velocity_bar.mouse_filter = Control.MOUSE_FILTER_IGNORE
	vel_row.add_child(_velocity_bar)
	_velocity_value_label = _make_value_label(vel_row, "LAZY LAMINAR (0.0 m/s)")

	# Row 3: DENSITY
	var den_row := _make_vvdc_row(vvdc_box, "DENSITY")
	_density_bar = _VvdcMeterBar.new()
	_density_bar.custom_minimum_size = Vector2(96.0, 12.0)
	_density_bar.size_flags_vertical = Control.SIZE_SHRINK_CENTER
	_density_bar.mouse_filter = Control.MOUSE_FILTER_IGNORE
	den_row.add_child(_density_bar)
	_density_value_label = _make_value_label(den_row, "WISPY TRANSLUCENT")

	# Row 4: COLOR (Live Painted Swatch Pill)
	var col_row := _make_vvdc_row(vvdc_box, "COLOR")
	_color_pill = _SmokeColorPill.new()
	_color_pill.custom_minimum_size = Vector2(180.0, 18.0)
	_color_pill.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_color_pill.size_flags_vertical = Control.SIZE_SHRINK_CENTER
	_color_pill.mouse_filter = Control.MOUSE_FILTER_IGNORE
	col_row.add_child(_color_pill)

	# Row 5: NEUTRAL PLANE HEIGHT (Live Compartment Smoke-Layer Gauge)
	var np_row := _make_vvdc_row(vvdc_box, "NEUT. PL")
	_neutral_plane_bar = _NeutralPlaneBar.new()
	_neutral_plane_bar.custom_minimum_size = Vector2(96.0, 12.0)
	_neutral_plane_bar.size_flags_vertical = Control.SIZE_SHRINK_CENTER
	_neutral_plane_bar.mouse_filter = Control.MOUSE_FILTER_IGNORE
	np_row.add_child(_neutral_plane_bar)
	_neutral_plane_value_label = _make_value_label(np_row, "2.40 m / 7.9 ft (HIGH)")

	# 3. Live Chief Tactical Red-Flag & Interpretation Card
	_interp_panel = PanelContainer.new()
	_interp_style = _panel_style(COL_INNER_BG, Color(COL_CYAN.r, COL_CYAN.g, COL_CYAN.b, 0.55), 3, 6, 8, 5)
	_interp_panel.add_theme_stylebox_override("panel", _interp_style)
	_interp_panel.mouse_filter = Control.MOUSE_FILTER_IGNORE
	vb.add_child(_interp_panel)

	var interp_vb := VBoxContainer.new()
	interp_vb.add_theme_constant_override("separation", 2)
	interp_vb.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_interp_panel.add_child(interp_vb)

	var interp_hdr := HBoxContainer.new()
	interp_hdr.add_theme_constant_override("separation", 6)
	interp_hdr.mouse_filter = Control.MOUSE_FILTER_IGNORE
	interp_vb.add_child(interp_hdr)

	var interp_title := Label.new()
	interp_title.text = "DODSON READING SMOKE RED-FLAG"
	interp_title.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	interp_title.add_theme_font_size_override("font_size", 9)
	interp_title.add_theme_color_override("font_color", COL_TEXT_MUTED)
	interp_title.mouse_filter = Control.MOUSE_FILTER_IGNORE
	interp_hdr.add_child(interp_title)

	_interp_tx_badge = Label.new()
	_interp_tx_badge.text = "● C4 RADIO TX"
	_interp_tx_badge.add_theme_font_size_override("font_size", 9)
	_interp_tx_badge.add_theme_color_override("font_color", COL_AMBER)
	_interp_tx_badge.visible = false
	_interp_tx_badge.mouse_filter = Control.MOUSE_FILTER_IGNORE
	interp_hdr.add_child(_interp_tx_badge)

	_red_flag_label = Label.new()
	_red_flag_label.text = _red_flag_callout
	_red_flag_label.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_red_flag_label.add_theme_font_size_override("font_size", 10)
	_red_flag_label.add_theme_color_override("font_color", COL_AMBER)
	_red_flag_label.mouse_filter = Control.MOUSE_FILTER_IGNORE
	interp_vb.add_child(_red_flag_label)

	_interp_label = Label.new()
	_interp_label.text = _interpretation_text
	_interp_label.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_interp_label.add_theme_font_size_override("font_size", 10)
	_interp_label.add_theme_color_override("font_color", COL_TEXT_PRIMARY)
	_interp_label.mouse_filter = Control.MOUSE_FILTER_IGNORE
	interp_vb.add_child(_interp_label)

	# 4. Compact Compartment Telemetry Footer
	var footer_panel := PanelContainer.new()
	footer_panel.add_theme_stylebox_override("panel", _panel_style(Color(0.024, 0.038, 0.062, 0.92), Color(1.0, 1.0, 1.0, 0.12), 1, 5, 7, 4))
	footer_panel.mouse_filter = Control.MOUSE_FILTER_IGNORE
	vb.add_child(footer_panel)

	_telemetry_footer = RichTextLabel.new()
	_telemetry_footer.bbcode_enabled = true
	_telemetry_footer.fit_content = true
	_telemetry_footer.scroll_active = false
	_telemetry_footer.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_telemetry_footer.add_theme_font_size_override("normal_font_size", 10)
	_telemetry_footer.add_theme_color_override("default_color", Color(0.84, 0.90, 0.96))
	_telemetry_footer.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_telemetry_footer.text = _telemetry_plain_text
	_telemetry_footer.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	var footer_vb := VBoxContainer.new()
	footer_vb.add_theme_constant_override("separation", 3)
	footer_vb.mouse_filter = Control.MOUSE_FILTER_IGNORE
	footer_panel.add_child(footer_vb)
	footer_vb.add_child(_telemetry_footer)
	_flux_gauge = _FluxGauge.new()
	_flux_gauge.mark = FLASHOVER_FLUX_KW_M2
	_flux_gauge.full = FLUX_GAUGE_MAX
	_flux_gauge.custom_minimum_size = Vector2(0.0, 5.0)
	_flux_gauge.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_flux_gauge.visible = false
	footer_vb.add_child(_flux_gauge)


func _make_vvdc_row(parent: Node, title: String) -> HBoxContainer:
	var row := HBoxContainer.new()
	row.add_theme_constant_override("separation", 7)
	row.mouse_filter = Control.MOUSE_FILTER_IGNORE
	parent.add_child(row)

	var lbl := Label.new()
	lbl.text = title
	lbl.custom_minimum_size = Vector2(58.0, 0.0)
	lbl.add_theme_font_size_override("font_size", 10)
	lbl.add_theme_color_override("font_color", COL_TEXT_MUTED)
	lbl.mouse_filter = Control.MOUSE_FILTER_IGNORE
	row.add_child(lbl)
	return row


func _make_value_label(parent: Node, initial_text: String) -> Label:
	var lbl := Label.new()
	lbl.text = initial_text
	lbl.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	lbl.horizontal_alignment = HORIZONTAL_ALIGNMENT_RIGHT
	lbl.clip_text = true
	lbl.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
	lbl.add_theme_font_size_override("font_size", 10)
	lbl.add_theme_color_override("font_color", COL_TEXT_PRIMARY)
	lbl.mouse_filter = Control.MOUSE_FILTER_IGNORE
	parent.add_child(lbl)
	return lbl


func _apply_state_to_ui(regime: int) -> void:
	if _card == null:
		return

	var accent := COL_CYAN
	var pill_text := "INCIPIENT"
	var pill_bg := Color(0.08, 0.22, 0.30, 0.94)
	var interp_bg := COL_INNER_BG
	var vol_col := COL_CYAN
	var den_col := Color(0.68, 0.74, 0.80)
	var is_critical := false
	var soot_mode := false

	match regime:
		SmokeRegime.INCIPIENT:
			accent = COL_CYAN
			pill_text = "INCIPIENT"
			pill_bg = Color(0.08, 0.22, 0.30, 0.94)
			vol_col = Color(0.54, 0.84, 0.96)
			den_col = Color(0.72, 0.76, 0.82)
		SmokeRegime.FUEL_LIMITED:
			accent = Color(0.95, 0.78, 0.34)
			pill_text = "GROWTH"
			pill_bg = Color(0.28, 0.22, 0.06, 0.94)
			vol_col = COL_AMBER
			den_col = Color(0.52, 0.55, 0.60)
		SmokeRegime.ATTIC_PUSH:
			accent = COL_AMBER
			pill_text = "ATTIC PUSH"
			pill_bg = Color(0.32, 0.19, 0.07, 0.96)
			interp_bg = Color(0.14, 0.08, 0.03, 0.90)
			vol_col = COL_AMBER
			den_col = COL_WOOD_BROWN.lightened(0.12)
		SmokeRegime.VENT_LIMITED_PUMPING:
			accent = COL_CRIMSON
			pill_text = "BACKDRAFT RISK" if _bd_primed else "PUMPING!"
			pill_bg = Color(0.42, 0.06, 0.05, 0.96)
			interp_bg = Color(0.20, 0.04, 0.04, 0.92)
			vol_col = COL_CRIMSON
			den_col = Color(0.13, 0.12, 0.12)
			is_critical = true
			soot_mode = true
		SmokeRegime.FLASHOVER:
			accent = COL_ORANGE
			pill_text = "FLASHOVER!" if _flashed else "PRE-FLASHOVER"
			pill_bg = Color(0.45, 0.11, 0.03, 0.96)
			interp_bg = Color(0.22, 0.06, 0.02, 0.92)
			vol_col = COL_ORANGE
			den_col = Color(0.14, 0.11, 0.10)
			is_critical = true
			soot_mode = true
		SmokeRegime.BACKDRAFT_INRUSH:
			accent = COL_CRIMSON
			pill_text = "BACKDRAFT!!"
			pill_bg = Color(0.56, 0.04, 0.03, 0.98)
			interp_bg = Color(0.28, 0.03, 0.03, 0.95)
			vol_col = COL_CRIMSON
			den_col = Color(0.14, 0.10, 0.09)
			is_critical = true
			soot_mode = true
		SmokeRegime.WATER_STEAM_SHIFT:
			accent = COL_EMERALD
			pill_text = "KNOCKDOWN" if _knocked_down else "STEAM SHIFT"
			pill_bg = Color(0.06, 0.28, 0.18, 0.96)
			interp_bg = Color(0.03, 0.13, 0.09, 0.90)
			vol_col = COL_EMERALD
			den_col = COL_STEAM_WHITE

	_card_style.border_color = Color(accent.r, accent.g, accent.b, 0.72 if is_critical else 0.45)
	_regime_pill_style.bg_color = pill_bg
	_regime_pill_style.border_color = Color(accent.r, accent.g, accent.b, 0.85)
	_regime_pill_label.text = pill_text
	_regime_pill_label.add_theme_color_override("font_color", Color.WHITE if is_critical else accent)

	# Volume gauge
	_volume_bar.fill_frac = _volume_frac
	_volume_bar.fill_color = vol_col
	_volume_bar.pulse_amount = 1.0 if is_critical else 0.0
	_volume_bar.dark_soot_mode = false
	_volume_bar.queue_redraw()
	_volume_value_label.text = _volume_label
	_volume_value_label.add_theme_color_override("font_color", accent if is_critical else COL_TEXT_PRIMARY)

	# Velocity gauge
	_velocity_bar.flow_mode = _velocity_mode
	_velocity_bar.speed_norm = clampf(_velocity_mps / 9.0, 0.08, 1.0)
	_velocity_bar.turbulence = _turbulence
	_velocity_bar.accent_color = accent
	_velocity_bar.queue_redraw()
	_velocity_value_label.text = _velocity_label
	_velocity_value_label.add_theme_color_override("font_color", accent if (_velocity_mode >= 2) else COL_TEXT_PRIMARY)

	# Density gauge
	_density_bar.fill_frac = _density_frac
	_density_bar.fill_color = den_col
	_density_bar.pulse_amount = 0.8 if is_critical else 0.0
	_density_bar.dark_soot_mode = soot_mode
	_density_bar.queue_redraw()
	_density_value_label.text = _density_label
	_density_value_label.add_theme_color_override("font_color", COL_ORANGE if soot_mode else COL_TEXT_PRIMARY)

	# Color swatch pill
	_color_pill.swatch_color = _color_swatch
	_color_pill.label_text = _color_label
	_color_pill.rollover_glow = _color_rollover_glow
	_color_pill.queue_redraw()

	# Neutral plane visual bar & height readout
	if _neutral_plane_bar != null:
		var np_col := COL_CRIMSON if _neutral_plane_m < 1.0 else (COL_AMBER if _neutral_plane_m < 1.65 else COL_EMERALD)
		var np_tag := "LOW!" if _neutral_plane_m < 1.0 else ("MID" if _neutral_plane_m < 1.65 else "HIGH")
		_neutral_plane_bar.neutral_plane_m = _neutral_plane_m
		_neutral_plane_bar.accent_color = np_col
		_neutral_plane_bar.queue_redraw()
		_neutral_plane_value_label.text = "%.2f m / %.1f ft (%s)" % [_neutral_plane_m, _neutral_plane_m * 3.2808, np_tag]
		_neutral_plane_value_label.add_theme_color_override("font_color", np_col)

	# Tactical red-flag & interpretation box
	_interp_style.bg_color = interp_bg
	_interp_style.border_color = Color(accent.r, accent.g, accent.b, 0.82 if is_critical else 0.55)
	if _red_flag_label != null:
		_red_flag_label.text = _red_flag_callout
		_red_flag_label.add_theme_color_override("font_color", accent if (is_critical or regime == SmokeRegime.WATER_STEAM_SHIFT or regime == SmokeRegime.ATTIC_PUSH) else COL_AMBER)
	_interp_label.text = _interpretation_text
	_interp_label.add_theme_color_override("font_color", Color(1.0, 0.94, 0.90) if is_critical else COL_TEXT_PRIMARY)

	_telemetry_footer.text = _telemetry_text(true)
	_flux_gauge.visible = _floor_flux >= 0.0
	_flux_gauge.flux = maxf(_floor_flux, 0.0)
	_flux_gauge.queue_redraw()

	_sync_card_layout()
	call_deferred("_sync_card_layout")


func _tick_visual_animations() -> void:
	if _velocity_bar != null:
		_velocity_bar.anim_clock = _pulse_clock
		_velocity_bar.puff_phase = _puff_phase
		_velocity_bar.queue_redraw()
	if _volume_bar != null and _volume_bar.pulse_amount > 0.01:
		_volume_bar.pulse_phase = _puff_phase
		_volume_bar.queue_redraw()
	if _density_bar != null and _density_bar.pulse_amount > 0.01:
		_density_bar.pulse_phase = _puff_phase
		_density_bar.queue_redraw()
	if _color_pill != null and _color_pill.rollover_glow > 0.15:
		_color_pill.anim_clock = _pulse_clock
		_color_pill.queue_redraw()


func _should_show_card() -> bool:
	if not _hud_visible:
		return false
	if not _active_fire:
		return false
	if _manual_override_state == 1:
		return true
	if _manual_override_state == -1:
		return false
	return training_mode and (_distance_to_fire_m <= auto_show_range_m)


func _refresh_visibility() -> void:
	var want := _should_show_card()
	if _card != null:
		_card.visible = want
		if want:
			_sync_card_layout()
	call_deferred("_sync_card_layout")
	if want != _card_shown:
		_card_shown = want
		overlay_visibility_changed.emit(_card_shown)


func _sync_card_layout() -> void:
	if _card == null:
		return
	var vp := get_viewport()
	var vp_size := vp.get_visible_rect().size if vp != null else Vector2(1600.0, 960.0)
	if vp_size.x < 100.0 or vp_size.y < 100.0:
		vp_size = Vector2(1600.0, 960.0)

	var card_w := minf(CARD_WIDTH, maxf(260.0, vp_size.x - 28.0))
	_card.custom_minimum_size = Vector2(card_w, 0.0)
	var min_h := _card.get_combined_minimum_size().y
	var card_h := clampf(min_h if min_h > 40.0 else 308.0, 220.0, CARD_MAX_HEIGHT)

	# On standard 1600x960 desktop: anchors cleanly at y=248 (12 px below Objective Checklist, >=16 px above FLIR TIC PIP).
	# On shorter viewports: gracefully slides upward so it never touches the bottom keybar!
	var max_top := maxf(CARD_MIN_TOP_Y, vp_size.y - card_h - CARD_BOTTOM_CLEARANCE)
	var top_y := minf(CARD_TOP_Y, max_top)
	if vp_size.y >= 900.0:
		# Strictly stay above FLIR K65 PIP (vp_size.y - 362) with a clean vertical gutter
		var pip_top := vp_size.y - 362.0
		top_y = minf(top_y, maxf(CARD_MIN_TOP_Y, pip_top - card_h - 10.0))

	_card.offset_left = -(CARD_RIGHT_MARGIN + card_w)
	_card.offset_right = -CARD_RIGHT_MARGIN
	_card.offset_top = top_y
	_card.offset_bottom = top_y + card_h


# =============================================================================
# UTILITY HELPERS
# =============================================================================

func _compute_distance_to_point(target_world: Vector3) -> float:
	if actor_node != null and is_instance_valid(actor_node):
		return actor_node.global_position.distance_to(target_world)
	var vp := get_viewport()
	if vp != null:
		var cam := vp.get_camera_3d()
		if cam != null and is_instance_valid(cam):
			return cam.global_position.distance_to(target_world)
	return _distance_to_fire_m


static func _pick_float(d: Dictionary, keys: Array[String], fallback: float) -> float:
	for k in keys:
		if d.has(k):
			var v: Variant = d.get(k)
			if v is float or v is int:
				var f := float(v)
				if not is_nan(f) and not is_inf(f):
					return f
	return fallback


static func _pick_variant(d: Dictionary, keys: Array[String]) -> Variant:
	for k in keys:
		if d.has(k):
			return d.get(k)
	return null


static func _pick_string(d: Dictionary, keys: Array[String]) -> String:
	for k in keys:
		if d.has(k):
			var v: Variant = d.get(k)
			if v is String:
				var s := (v as String).strip_edges()
				if not s.is_empty():
					return s
	return ""


static func _parse_color(val: Variant) -> Color:
	if val is Color:
		var c := val as Color
		return Color(clampf(c.r, 0.0, 1.0), clampf(c.g, 0.0, 1.0), clampf(c.b, 0.0, 1.0), 1.0)
	if val is Vector3:
		var v := val as Vector3
		return Color(clampf(v.x, 0.0, 1.0), clampf(v.y, 0.0, 1.0), clampf(v.z, 0.0, 1.0), 1.0)
	if val is Array:
		var arr := val as Array
		if arr.size() >= 3:
			return Color(clampf(float(arr[0]), 0.0, 1.0), clampf(float(arr[1]), 0.0, 1.0), clampf(float(arr[2]), 0.0, 1.0), 1.0)
	return Color(0.0, 0.0, 0.0, 0.0)
