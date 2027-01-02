class_name TacticalMinimapHUD
extends CanvasLayer
## V10-J GTA-Style Rotating Tactical FMA 09 Minimap Radar, Hydrant Drill HUD & Interaction Prompt:
##   - Bottom-left 210x210 heading-up rotating circular tactical radar (cleanly above SimHUD bottom bar)
##   - Real OSM street polylines from world_data.traffic_lanes + continuous FMA 09 arterial corridors
##     (SE Cesar E. Chavez Blvd highlighted, arterials thick light-gray, BOEC fire-block grid context)
##   - Portland Fire Station 9 red/gold Maltese Cross at (-10, 0)
##   - Nearby Portland Water Bureau Fire Hydrants as glowing cyan/yellow dots + pulsing ring on nearest
##   - Live AI traffic blips + Engine 9 crimson apparatus marker with subtle strobe pips
##   - Active BOEC Fire / MVC Incident pulsing orange-red beacon + rim arrow & distance when > 220m
##   - Sleek Equipped Tool & Active Structure Fire Telemetry Badge (knockdown % + pulsing Attic Warning)
##   - Turn-by-turn GPS strip docked above the radar while a call is active, via update_gps_guidance()
##   - Responding C4 / AMR / PPB unit blips via update_unit_markers()
##   - Floating centered Interaction Prompt pill (e.g. "[E] Open Compartment L2") when context_prompt != ""
##   - Toggleable via toggle_radar() (F3 key in main.gd; V15F moved off [M] now used for MAYDAY Radio) and synced cleanly with set_hud_visible() (F1)

const RADAR_SIZE: float = 210.0
const RADAR_HALF: float = 105.0
const RADAR_DISC_R: float = 95.0
const DEFAULT_ZOOM_M: float = 220.0
const TOOL_HEADER_TEXT := "EQUIPPED TOOL  [F3: RADAR]"
const CARRY_ACCENT := Color(0.30, 0.95, 0.61)
const STATION9_POS_XZ := Vector2(-10.0, 0.0)
const GPS_3D_MAX_CHEVRONS: int = 48
const GPS_3D_CHEVRON_SPACING_M: float = 9.0
const GPS_3D_HEIGHT_OFFSET_M: float = 0.14
const GPS_3D_TICK_S: float = 1.0 / 30.0
const GPS_3D_ALPHA: float = 0.65

# Continuous OSM FMA 09 arterial corridors (mirrors TrafficManager.CORRIDORS so Chavez/Hawthorne/Belmont
# never show fragment gaps near Station 9 where sim_runtime.json traffic_lanes has split segments).
const ARTERIAL_CORRIDORS := [
	{"name": "chavez", "tier": 3, "pts": [[-54.9, -1120.0], [-55.1, -969.1], [-44.3, -416.2], [-46.1, -357.1], [-46.5, -319.5], [-46.0, -288.7], [-46.2, -279.5], [-45.7, -261.0], [-42.8, -227.0], [-41.9, -216.7], [-39.7, -166.6], [-38.0, -145.8], [-37.0, -120.0], [-36.3, -22.5], [-26.1, 460.0], [-22.8, 820.0]]},
	{"name": "hawthorne", "tier": 2, "pts": [[-1545.0, -160.4], [-1410.4, -160.1], [-1307.9, -159.6], [-1164.1, -159.2], [-811.1, -158.1], [-499.7, -157.6], [-160.0, -156.6], [774.1, -153.8], [815.0, -153.0]]},
	{"name": "belmont", "tier": 2, "pts": [[-1355.0, -645.8], [-1239.6, -644.6], [-1074.2, -643.4], [-942.2, -646.3], [-91.9, -644.2], [-76.3, -645.9], [-37.5, -658.1], [-14.5, -659.6], [218.7, -659.2], [764.4, -656.9], [1186.9, -656.1]]},
	{"name": "division", "tier": 2, "pts": [[-1640.0, 647.0], [-1294.7, 648.6], [-49.0, 651.0], [193.3, 650.9], [219.3, 649.2], [247.2, 634.9], [278.5, 603.7], [302.9, 597.0], [864.9, 592.4], [1351.6, 588.7], [1860.0, 585.8]]},
	{"name": "stark_w", "tier": 1, "pts": [[-1800.0, -966.7], [-664.8, -962.5], [-268.2, -961.8], [-161.7, -962.2], [98.0, -960.8]]},
	{"name": "stark_e", "tier": 1, "pts": [[228.0, -960.6], [1550.0, -957.8]]},
	{"name": "se_50th", "tier": 2, "pts": [[842.5, -118.0], [864.0, 297.2], [868.9, 559.7], [886.5, 625.5], [884.9, 988.6], [857.7, 1111.5], [857.8, 1375.0]]},
	{"name": "se_30th", "tier": 1, "pts": [[-971.0, -952.0], [-972.8, -825.6], [-973.7, -653.2], [-972.0, -487.4], [-971.5, -170.0]]},
	{"name": "glisan_e", "tier": 2, "pts": [[105.0, -1754.4], [533.3, -1752.5], [565.8, -1755.2], [605.0, -1764.2], [1679.9, -1760.1], [1855.0, -1759.9]]},
	{"name": "glisan_w", "tier": 1, "pts": [[-905.0, -1758.2], [-451.8, -1756.1], [-225.0, -1755.7]]},
]

# Major FMA 09 parks rendered as subtle emerald patches on the tactical radar
const PARK_ZONES := [
	Rect2(-664.0, -1346.0, 600.0, 377.0),   # Laurelhurst Park
	Rect2(1604.0, -649.0, 522.0, 1224.0),   # Mt. Tabor Park
]

const AGENCY_COLORS := {
	"E9": Color(0.98, 0.24, 0.20),
	"C4": Color(0.97, 0.98, 1.00),
	"B4": Color(0.97, 0.98, 1.00),
	"BC4": Color(0.97, 0.98, 1.00),
	"BATTALION 4": Color(0.97, 0.98, 1.00),
	"TRUCK": Color(1.00, 0.72, 0.18),
	"TRUCK 19": Color(1.00, 0.72, 0.18),
	"T19": Color(1.00, 0.72, 0.18),
	"L19": Color(1.00, 0.72, 0.18),
	"T1": Color(1.00, 0.72, 0.18),
	"T9": Color(1.00, 0.72, 0.18),
	"T25": Color(1.00, 0.72, 0.18),
	"LADDER": Color(1.00, 0.72, 0.18),
	"AMR": Color(0.32, 0.72, 1.00),
	"M309": Color(0.32, 0.72, 1.00),
	"MEDIC": Color(0.32, 0.72, 1.00),
	"PPB": Color(0.32, 0.92, 1.00),
	"E2": Color(1.00, 0.44, 0.24),
}

# NFPA 291 Portland Water Bureau hydrant flow-capacity bonnet colors
const NFPA_HYD_BLUE := Color(0.20, 0.64, 1.00, 0.98)           # Class AA: >= 1500 GPM (arterials)
const NFPA_HYD_GREEN := Color(0.22, 0.90, 0.46, 0.98)          # Class A:  1000–1499 GPM (collectors)
const NFPA_HYD_ORANGE := Color(1.00, 0.58, 0.14, 0.98)         # Class B:  500–999 GPM (residential)
const NFPA_HYD_RED := Color(0.96, 0.24, 0.22, 0.98)            # Class C:  < 500 GPM (dead-ends / hills)
const NFPA_HYD_CONNECTED_CYAN := Color(0.16, 0.96, 1.00, 1.0)  # Active connected hydrant glow

const COLLAPSE_AMBER := Color(1.00, 0.72, 0.16, 0.92)
const COLLAPSE_CRIMSON := Color(1.00, 0.22, 0.20, 0.96)
const HOSE_ATTACK_COL := Color(1.00, 0.36, 0.20, 0.94)
const HOSE_SUPPLY_COL := Color(1.00, 0.82, 0.26, 0.94)
const HOSE_SUPPLY_FLOW_COL := Color(0.18, 0.95, 1.00, 0.98)

var world_data: WorldData
var zoom_radius_m: float = DEFAULT_ZOOM_M
var radar_enabled: bool = true
var hud_visible: bool = true

var _root: Control
var _bottom_left_row: HBoxContainer
var _radar_align: VBoxContainer
var _badge_align: VBoxContainer
var _radar_frame: PanelContainer
var _radar_canvas: _RadarCanvas
var _badge_panel: PanelContainer
var _tool_icon_canvas: _ToolIconCanvas
var _tool_name_label: Label
var _tool_row: HBoxContainer
var _tool_hdr_label: Label
var _tool_divider: ColorRect
var _carried_victim_name: String = ""
var _modal_open: bool = false
var _aerial_mode: bool = false
var _hydrant_label: RichTextLabel
var _fire_box: VBoxContainer
var _fire_pct_label: Label
var _fire_bar_fill: ColorRect
var _fire_bar_bg: Control
var _fire_detail_label: Label
var _attic_badge: PanelContainer
var _attic_label: Label
var _prompt_anchor: CenterContainer
var _prompt_panel: PanelContainer
var _prompt_label: RichTextLabel
var _mobile_mode: bool = false

# Pre-baked geometry for fast O(visible) _draw()
# Each entry: {"pts": PackedVector2Array, "rect": Rect2, "tier": int} (tier: 1=tertiary, 2=arterial, 3=Chavez)
var _streets: Array[Dictionary] = []
var _fire_block_lines: Array[Dictionary] = []
var _hydrants_xz: PackedVector2Array = PackedVector2Array()
var _hydrants_gpm: PackedFloat32Array = PackedFloat32Array()
var _hydrants_nfpa_tier: PackedInt32Array = PackedInt32Array()  # 3=Blue, 2=Green, 1=Orange, 0=Red

# V17 Battalion Chief Command-Board live tactical overlays
var _connected_hyd_override: int = -2   # -2 = auto-detect from ModularHoseSystem/fire_status, -1 = none, >=0 = explicit idx
var _connected_hyd_idx: int = -1
var _collapse_zone_active: bool = false
var _collapse_zone_explicit: bool = false
var _collapse_zone_center: Vector3 = Vector3.ZERO
var _collapse_zone_radius_m: float = 0.0
var _collapse_zone_severity: String = ""
var _wind_override_active: bool = false
var _wind_dir_deg: float = 215.0        # Meteorological FROM deg (0=N, 90=E, 180=S, 270=W)
var _wind_speed_mph: float = 5.0
var _hose_runs_override: bool = false
var _explicit_hose_runs: Array[Dictionary] = []
var _live_hose_runs: Array[Dictionary] = []
var _siblings_checked: bool = false
var _sib_weather_ctrl: Node = null
var _sib_modular_hose: Node = null
var _sib_roof_sounding: Node = null
var _sib_ic_orders: Node = null
var _sib_fire_engine: Node = null
var _sib_c4_fleet: Node = null
var _sibling_poll_accum: float = 0.0

# Pre-allocated fire building footprint & zero-allocation radar draw buffers (60-FPS lightweight)
var _fire_bldg_active: bool = false
var _fire_bldg_flashover: bool = false
var _fire_bldg_center: Vector3 = Vector3.ZERO
var _fire_bldg_half_max: float = 5.5
var _fire_bldg_height_m: float = 7.5
var _fire_bldg_xz: PackedVector2Array = PackedVector2Array()
var _unit_markers_explicit: bool = false
var _auto_unit_markers: Array[Dictionary] = []
var _disc_poly_1: PackedVector2Array = PackedVector2Array()
var _disc_poly_2: PackedVector2Array = PackedVector2Array()
var _fov_poly: PackedVector2Array = PackedVector2Array()
var _chev_out_poly: PackedVector2Array = PackedVector2Array()
var _chev_in_poly: PackedVector2Array = PackedVector2Array()
var _star_pts: PackedVector2Array = PackedVector2Array()
var _collapse_poly: PackedVector2Array = PackedVector2Array()
var _bldg_radar_poly: PackedVector2Array = PackedVector2Array()
var _cone_poly: PackedVector2Array = PackedVector2Array()
var _tri_buf: PackedVector2Array = PackedVector2Array()
var _quad_buf: PackedVector2Array = PackedVector2Array()
var _poly5_buf: PackedVector2Array = PackedVector2Array()

# Live radar state updated via update_radar()
var _actor_pos: Vector3 = Vector3(-28.4, 48.7, -7.8)
var _heading_rad: float = 0.0
var _engine9_pos: Vector3 = Vector3(-22.2, 48.7, -4.55)
var _active_call: Dictionary = {}
var _fire_status: Dictionary = {}
var _traffic_positions: PackedVector3Array = PackedVector3Array()
var _equipped_tool_name: String = ""
var _context_prompt: String = ""

var _gps_panel: PanelContainer
var _gps_arrow_canvas: _GpsArrowCanvas
var _gps_main_label: RichTextLabel
var _gps_sub_label: RichTextLabel
var _gps: Dictionary = {}
var _gps_path: PackedVector2Array = PackedVector2Array()
var _explicit_gps_route: PackedVector2Array = PackedVector2Array()
var _unit_markers: Array = []
var _tactical_markers: Array[Dictionary] = []

# V12 3D Holographic Road-Surface GPS Chevrons (1 single shadowless MultiMeshInstance3D, max 48 pooled!)
var _gps_3d_world_root: Node3D = null
var _gps_3d_mm_inst: MultiMeshInstance3D = null
var _gps_3d_mm: MultiMesh = null
var _gps_3d_enabled: bool = true
var _gps_3d_active_count: int = 0
var _gps_3d_accum: float = 0.0
var _gps_3d_positions: PackedVector3Array = PackedVector3Array()

var _nearest_hyd_idx: int = -1
var _nearest_hyd_dist_m: float = 9999.0
var _nearest_hyd_xz: Vector2 = Vector2.ZERO
var _pulse_t: float = 0.0
var _redraw_accum: float = 0.0


class _RadarCanvas extends Control:
	var owner_hud: TacticalMinimapHUD

	func _draw() -> void:
		if owner_hud != null:
			owner_hud._draw_radar_canvas(self)


class _ToolIconCanvas extends Control:
	var owner_hud: TacticalMinimapHUD

	func _draw() -> void:
		if owner_hud != null:
			owner_hud._draw_tool_icon(self)


class _GpsArrowCanvas extends Control:
	var owner_hud: TacticalMinimapHUD

	func _draw() -> void:
		if owner_hud != null:
			owner_hud._draw_gps_arrow(self)


func _init() -> void:
	_init_radar_draw_buffers()


func _ready() -> void:
	name = "TacticalMinimapHUD"
	layer = 2
	if _tri_buf.size() != 3:
		_init_radar_draw_buffers()
	_build_ui()
	_apply_mobile_layout()
	_sync_visibility()
	var vp := get_viewport()
	if vp != null and not vp.size_changed.is_connected(_on_viewport_resized):
		vp.size_changed.connect(_on_viewport_resized)


func _init_radar_draw_buffers() -> void:
	var center := Vector2(RADAR_HALF, RADAR_HALF)
	_disc_poly_1.resize(24)
	_disc_poly_2.resize(24)
	for i in range(24):
		var u := Vector2.from_angle(TAU * float(i) / 24.0)
		_disc_poly_1[i] = u * (RADAR_DISC_R - 1.0)
		_disc_poly_2[i] = u * (RADAR_DISC_R - 2.0)

	_fov_poly.resize(10)
	_fov_poly[0] = center
	var half_fov := deg_to_rad(30.0)
	for k in range(9):
		var a := -PI * 0.5 - half_fov + (2.0 * half_fov) * (float(k) / 8.0)
		_fov_poly[k + 1] = center + Vector2(cos(a), sin(a)) * 32.0

	_chev_out_poly = PackedVector2Array([
		center + Vector2(0.0, -9.0),
		center + Vector2(7.0, 6.5),
		center + Vector2(0.0, 3.2),
		center + Vector2(-7.0, 6.5),
	])
	_chev_in_poly = PackedVector2Array([
		center + Vector2(0.0, -7.2),
		center + Vector2(5.2, 5.0),
		center + Vector2(0.0, 2.2),
		center + Vector2(-5.2, 5.0),
	])
	_star_pts.resize(16)
	_collapse_poly.resize(28)
	_bldg_radar_poly.resize(4)
	_cone_poly.resize(8)
	_tri_buf.resize(3)
	_quad_buf.resize(4)
	_poly5_buf.resize(5)
	_fire_bldg_xz.resize(4)


func _exit_tree() -> void:
	if is_instance_valid(_gps_3d_mm_inst):
		_gps_3d_mm_inst.queue_free()
	_gps_3d_mm_inst = null
	_gps_3d_mm = null


func setup(wd: WorldData) -> void:
	world_data = wd
	_bake_world_geometry()
	_refresh_nearest_hydrant()
	if _radar_canvas:
		_radar_canvas.queue_redraw()


## Mounts the optional 3D Holographic Road-Surface GPS Navigation Chevron overlay inside `world_root`.
## Uses strictly 1 single shadowless MultiMeshInstance3D (pooled max 48 chevrons, pure blend_add/unshaded).
func setup_3d_route_overlay(world_root: Node3D, wd: WorldData = null) -> void:
	if wd != null:
		world_data = wd
	if world_root == null:
		return
	if is_instance_valid(_gps_3d_mm_inst) and _gps_3d_world_root == world_root:
			return
	if is_instance_valid(_gps_3d_mm_inst):
		_gps_3d_mm_inst.queue_free()
	_gps_3d_world_root = world_root

	var mm := MultiMesh.new()
	mm.transform_format = MultiMesh.TRANSFORM_3D
	mm.use_colors = true
	mm.mesh = _build_gps_chevron_mesh()
	mm.instance_count = GPS_3D_MAX_CHEVRONS
	mm.visible_instance_count = 0

	var mat := StandardMaterial3D.new()
	mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	mat.blend_mode = BaseMaterial3D.BLEND_MODE_ADD
	mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	mat.depth_draw_mode = BaseMaterial3D.DEPTH_DRAW_DISABLED
	mat.vertex_color_use_as_albedo = true
	mat.cull_mode = BaseMaterial3D.CULL_DISABLED
	mat.albedo_color = Color(1.0, 1.0, 1.0, 1.0)

	var mmi := MultiMeshInstance3D.new()
	mmi.name = "GPS_3D_Route_Chevrons_MM"
	mmi.multimesh = mm
	mmi.material_override = mat
	mmi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	mmi.custom_aabb = AABB(Vector3(-2400.0, -50.0, -2400.0), Vector3(4800.0, 450.0, 4800.0))
	mmi.visible = false
	world_root.add_child(mmi)

	_gps_3d_mm = mm
	_gps_3d_mm_inst = mmi


func set_gps_3d_visible(vis: bool) -> void:
	_gps_3d_enabled = vis


func is_gps_3d_visible() -> bool:
	return _gps_3d_enabled


func set_gps_route(pts: Variant) -> void:
	## Sets an explicit OSM GPS route polyline (PackedVector2Array, PackedVector3Array, or Array of Vector2/Vector3/[x,z]).
	## Pass an empty array to clear.
	var parsed := PackedVector2Array()
	if pts is PackedVector2Array:
		parsed = pts
	elif pts is PackedVector3Array:
		var p3 := pts as PackedVector3Array
		parsed.resize(p3.size())
		for i in range(p3.size()):
			parsed[i] = Vector2(p3[i].x, p3[i].z)
	elif pts is Array:
		for item in (pts as Array):
			if item is Vector2:
				parsed.append(item as Vector2)
			elif item is Vector3:
				var v3 := item as Vector3
				parsed.append(Vector2(v3.x, v3.z))
			elif item is Array and (item as Array).size() >= 2:
				var a := item as Array
				parsed.append(Vector2(float(a[0]), float(a[1])))
	_explicit_gps_route = parsed
	if radar_enabled and _radar_canvas:
		_radar_canvas.queue_redraw()


func get_gps_3d_multimesh_instance() -> MultiMeshInstance3D:
	return _gps_3d_mm_inst


func get_gps_3d_active_chevron_count() -> int:
	return _gps_3d_active_count


func get_gps_3d_chevron_positions() -> PackedVector3Array:
	return _gps_3d_positions.slice(0, _gps_3d_active_count)


func toggle_radar() -> void:
	set_radar_visible(not radar_enabled)


func _on_viewport_resized() -> void:
	if not _context_prompt.is_empty():
		_update_context_prompt()
	else:
		_update_prompt_layout()


func set_radar_visible(vis: bool) -> void:
	radar_enabled = vis
	_sync_visibility()
	_on_viewport_resized()


func set_hud_visible(vis: bool) -> void:
	hud_visible = vis
	_sync_visibility()


## In mobile touch mode, relocates the circular radar + badge to top-left below telemetry (scaled 0.72)
## so bottom-left stays 100% clear for the virtual MOVE thumbstick; restores bottom-left when false.
func set_mobile_mode(is_mobile: bool) -> void:
	_mobile_mode = is_mobile
	_apply_mobile_layout()


func is_mobile_mode() -> bool:
	return _mobile_mode


func _apply_mobile_layout() -> void:
	# V15: AAA Studio HUD — radar lives TOP-RIGHT, tool/hydrant badge TOP-LEFT.
	# Mobile mode scales the radar 0.78× and nudges the tool card so touch thumbsticks
	# never overlap the radar card; desktop uses 1:1 spec positions.
	if _bottom_left_row != null:
		_bottom_left_row.pivot_offset = Vector2.ZERO
		_bottom_left_row.anchor_left = 1.0
		_bottom_left_row.anchor_right = 1.0
		_bottom_left_row.anchor_top = 0.0
		_bottom_left_row.anchor_bottom = 0.0
		_bottom_left_row.grow_horizontal = Control.GROW_DIRECTION_BEGIN
		_bottom_left_row.grow_vertical = Control.GROW_DIRECTION_END
		_bottom_left_row.offset_left = -238.0
		_bottom_left_row.offset_right = -14.0
		_bottom_left_row.offset_top = 14.0
		_bottom_left_row.offset_bottom = 238.0
		_bottom_left_row.scale = Vector2(0.78, 0.78) if _mobile_mode else Vector2.ONE
	if _radar_align != null:
		_radar_align.alignment = BoxContainer.ALIGNMENT_BEGIN
	if _badge_align != null:
		_badge_align.alignment = BoxContainer.ALIGNMENT_BEGIN
		_badge_align.anchor_left = 0.0
		_badge_align.anchor_right = 0.0
		_badge_align.anchor_top = 0.0
		_badge_align.anchor_bottom = 0.0
		_badge_align.offset_left = 14.0
		_badge_align.offset_right = 14.0 + 314.0
		_badge_align.offset_top = 118.0
		_badge_align.scale = Vector2(0.88, 0.88) if _mobile_mode else Vector2.ONE
	if _gps_panel != null:
		_gps_panel.pivot_offset = Vector2.ZERO
		_gps_panel.anchor_left = 1.0
		_gps_panel.anchor_right = 1.0
		_gps_panel.anchor_top = 0.0
		_gps_panel.anchor_bottom = 0.0
		_gps_panel.grow_horizontal = Control.GROW_DIRECTION_BEGIN
		_gps_panel.grow_vertical = Control.GROW_DIRECTION_END
		_gps_panel.offset_left = -238.0
		_gps_panel.offset_right = -14.0
		_gps_panel.offset_top = 242.0
		_gps_panel.scale = Vector2(0.80, 0.80) if _mobile_mode else Vector2.ONE
	_on_viewport_resized()


func cycle_zoom() -> void:
	if is_equal_approx(zoom_radius_m, 220.0):
		zoom_radius_m = 140.0
	elif is_equal_approx(zoom_radius_m, 140.0):
		zoom_radius_m = 360.0
	else:
		zoom_radius_m = 220.0
	if _radar_canvas:
		_radar_canvas.queue_redraw()


func _sync_visibility() -> void:
	# V15: radar container (_bottom_left_row) and tool-card container (_badge_align) are now
	# independent. toggle_radar() / [F3] cleanly collapses the top-right radar + GPS strip
	# while the top-left tool/hydrant/fire card stays visible with its own hide rules.
	if _root:
		_root.visible = hud_visible
	if _bottom_left_row:
		_bottom_left_row.visible = hud_visible and radar_enabled
	if _badge_align:
		_badge_align.visible = hud_visible
	if _gps_panel:
		_gps_panel.visible = hud_visible and radar_enabled and bool(_gps.get("active", false))
	if _prompt_panel:
		_prompt_panel.visible = hud_visible and (not _modal_open) and (not _context_prompt.is_empty())
	_sync_badge_visibility()


## The card under a modal, or an empty one while flying, is only clutter.
func _sync_badge_visibility() -> void:
	var show_tools := not _aerial_mode
	for c: Control in [_tool_row, _tool_divider, _hydrant_label]:
		if c != null:
			c.visible = show_tools
	if _badge_panel != null:
		_badge_panel.visible = (not _modal_open) and (show_tools or _is_fire_active(_fire_status))


## Name of the victim over the player's shoulder ("" = hands free).
func set_carried_victim(victim_name: String) -> void:
	if victim_name == _carried_victim_name:
		return
	_carried_victim_name = victim_name
	_update_tool_and_fire_badge()


## Pump panel, station menu or orders wheel open: the tool card and world prompt step aside.
func set_modal_open(open: bool) -> void:
	if open == _modal_open:
		return
	_modal_open = open
	_sync_visibility()


## High-altitude flight: no tool and no hydrant to talk about up there.
func set_aerial_mode(on: bool) -> void:
	if on == _aerial_mode:
		return
	_aerial_mode = on
	_sync_visibility()


func _process(delta: float) -> void:
	_pulse_t += delta
	# The only caller: everything else just changes state that the next tick picks up
	_gps_3d_accum += delta
	if _gps_3d_accum >= GPS_3D_TICK_S:
		_gps_3d_accum = 0.0
		_update_3d_gps_chevrons()
	if not hud_visible:
		return
	# Keep pulsing beacons, hydrant ring & attic fire warning smoothly animated (~30 Hz redraw)
	_sibling_poll_accum += delta
	if _sibling_poll_accum >= 0.20:
		_sibling_poll_accum = 0.0
		_sync_live_command_board_siblings()
	_redraw_accum += delta
	if _redraw_accum >= 0.033:
		_redraw_accum = 0.0
		if radar_enabled and _radar_canvas:
			_radar_canvas.queue_redraw()
		if _attic_badge and _attic_badge.visible:
			var flash := 0.55 + 0.45 * sin(_pulse_t * 8.5)
			_attic_badge.modulate = Color(1.0, lerpf(0.76, 1.0, flash), lerpf(0.76, 1.0, flash), lerpf(0.78, 1.0, flash))


## Update all live tactical radar, hydrant drill, tool badge, fire telemetry & interaction prompt state.
## heading_rad uses Godot Y-yaw convention (act_cam.global_rotation.y: 0=North/-Z, +PI/2=West/-X, -PI/2=East/+X).
func update_radar(
	actor_pos: Vector3,
	heading_rad: float,
	engine9_pos: Vector3,
	active_call: Dictionary,
	fire_status: Dictionary,
	traffic_positions: PackedVector3Array,
	equipped_tool_name: String,
	context_prompt: String
) -> void:
	_actor_pos = actor_pos
	_heading_rad = heading_rad
	_engine9_pos = engine9_pos
	_active_call = active_call if active_call != null else {}
	_fire_status = fire_status if fire_status != null else {}
	_traffic_positions = traffic_positions
	_equipped_tool_name = equipped_tool_name.strip_edges()
	_context_prompt = context_prompt.strip_edges()

	if _active_call.is_empty() and not _gps.is_empty():
		update_gps_guidance({})

	_refresh_nearest_hydrant()
	_update_tool_and_fire_badge()
	_update_context_prompt()
	if radar_enabled and _radar_canvas:
		_radar_canvas.queue_redraw()


## Turn-by-turn state from DispatchManager.get_gps_guidance(). Pass {} (or active = false) to hide the strip.
func update_gps_guidance(gps: Dictionary) -> void:
	_gps = gps if bool(gps.get("active", false)) else {}
	_gps_path = PackedVector2Array(_gps.get("remaining_path", PackedVector2Array()))
	_sync_visibility()
	if radar_enabled and _radar_canvas:
		_radar_canvas.queue_redraw()
	if _gps.is_empty() or _gps_panel == null:
		return

	var address := str(_gps.get("address", ""))
	if bool(_gps.get("arrived", false)):
		_gps_main_label.text = "[color=#4df29c][b]ON SCENE[/b][/color]  [b]%s[/b]" % _bb(address)
	else:
		var verb: String = {"LEFT": "TURN LEFT onto", "RIGHT": "TURN RIGHT onto", "SLIGHT_LEFT": "BEAR LEFT onto",
			"SLIGHT_RIGHT": "BEAR RIGHT onto", "ARRIVE": "ARRIVE at"}.get(str(_gps.get("next_maneuver", "")), "CONTINUE on")
		var where := address if verb == "ARRIVE at" else str(_gps.get("next_street", ""))
		_gps_main_label.text = "[color=#9fefff]%s[/color] [b]%s[/b]  [color=#ffd04d][b]• %s[/b][/color]" % [
			verb, _bb(where), _format_distance(float(_gps.get("dist_to_turn_m", 0.0)))]

	var units := PackedStringArray()
	for a: String in PackedStringArray(_gps.get("agencies", PackedStringArray())):
		units.append("[color=#%s][b]%s[/b][/color]" % [(AGENCY_COLORS.get(a, Color.WHITE) as Color).to_html(false), a])
	var eta := maxi(0, roundi(float(_gps.get("eta_sec", 0.0))))
	_gps_sub_label.text = "%s   %s   [color=#ffd04d][b]ETA %d:%02d[/b][/color]" % [
		_bb(address), " • ".join(units), eta / 60, eta % 60]
	_gps_arrow_canvas.queue_redraw()


## Responding units to show on the radar: [{"id": "C4" | "B4" | "T19" | "AMR" | "PPB", "pos": Vector3}, ...].
## An optional "label" replaces the id text, and an optional "color" the agency colour. Pass [] to clear.
func update_unit_markers(units: Array) -> void:
	_unit_markers = units
	_unit_markers_explicit = not units.is_empty()
	if radar_enabled and _radar_canvas:
		_radar_canvas.queue_redraw()


## V13-B5 Tactical incident markers rendered cleanly on the rotating GTA radar (0 extra 3D draw calls):
## [{"pos": Vector3, "kind": "victim" | "triage" | "ppv" | "backup", "label": optional String}]
func set_tactical_markers(markers: Array) -> void:
	var cleaned: Array[Dictionary] = []
	for item in markers:
		if not (item is Dictionary):
			continue
		var d := item as Dictionary
		var pos_v: Vector3 = Vector3.ZERO
		var has_pos := false
		var raw_pos: Variant = d.get("pos", null)
		if raw_pos is Vector3:
			pos_v = raw_pos as Vector3
			has_pos = true
		elif raw_pos is Vector2:
			var p2 := raw_pos as Vector2
			pos_v = Vector3(p2.x, 0.0, p2.y)
			has_pos = true
		elif d.has("x") and d.has("z"):
			pos_v = Vector3(float(d["x"]), 0.0, float(d["z"]))
			has_pos = true
		if not has_pos:
			continue
		var kind := str(d.get("kind", "")).strip_edges().to_lower()
		if kind == "2nd_alarm" or kind == "second_alarm" or kind == "alarm2":
			kind = "backup"
		if kind not in ["victim", "triage", "ppv", "backup"]:
			continue
		cleaned.append({
			"pos": pos_v,
			"kind": kind,
			"label": str(d.get("label", "")).strip_edges(),
		})
	_tactical_markers = cleaned
	if radar_enabled and _radar_canvas:
		_radar_canvas.queue_redraw()


func clear_tactical_markers() -> void:
	_tactical_markers.clear()
	if radar_enabled and _radar_canvas:
		_radar_canvas.queue_redraw()


func get_tactical_markers() -> Array[Dictionary]:
	return _tactical_markers.duplicate()


## V17 Battalion Chief Command-Board: Optional 1.5x Structural Collapse Zone Perimeter.
## Pass radius_m <= 0.0 or severity == "" to clear and hide the safety circle cleanly.
func set_collapse_zone(center: Vector3, radius_m: float, severity: String = "amber") -> void:
	var sev := severity.strip_edges().to_lower()
	_collapse_zone_explicit = true
	if radius_m <= 0.0 or sev.is_empty():
		_collapse_zone_active = false
		_collapse_zone_radius_m = 0.0
		_collapse_zone_severity = ""
		if radar_enabled and _radar_canvas:
			_radar_canvas.queue_redraw()
		return
	_collapse_zone_active = true
	_collapse_zone_center = center
	_collapse_zone_radius_m = maxf(2.0, radius_m)
	_collapse_zone_severity = sev
	if radar_enabled and _radar_canvas:
		_radar_canvas.queue_redraw()


func clear_collapse_zone() -> void:
	_collapse_zone_explicit = false
	if not _collapse_zone_active and _collapse_zone_radius_m == 0.0 and _collapse_zone_severity.is_empty():
		return
	_collapse_zone_active = false
	_collapse_zone_radius_m = 0.0
	_collapse_zone_severity = ""
	if radar_enabled and _radar_canvas:
		_radar_canvas.queue_redraw()


func get_collapse_zone() -> Dictionary:
	return {
		"active": _collapse_zone_active,
		"center": _collapse_zone_center,
		"radius_m": _collapse_zone_radius_m,
		"severity": _collapse_zone_severity,
	}


## Sets live wind direction (meteorological FROM degrees: 0=N, 90=E, 180=S, 270=W) and speed (mph)
## for the radar corner wind arrow and downwind smoke-drift exposure cone.
func set_wind_state(wind_dir_deg: float, wind_speed_mph: float) -> void:
	_wind_override_active = true
	_wind_dir_deg = fposmod(wind_dir_deg, 360.0)
	_wind_speed_mph = maxf(0.0, wind_speed_mph)
	if radar_enabled and _radar_canvas:
		_radar_canvas.queue_redraw()


func clear_wind_override() -> void:
	_wind_override_active = false


## Highlights an active connected hydrant in glowing cyan (-1 = none, -2 = auto-detect from hose system).
func set_connected_hydrant(hydrant_idx: int) -> void:
	_connected_hyd_override = hydrant_idx
	if hydrant_idx >= -1:
		_connected_hyd_idx = hydrant_idx
	if radar_enabled and _radar_canvas:
		_radar_canvas.queue_redraw()


## Sets explicit active attack / supply hose runs to render on the tactical radar.
## Each item: {"pts": PackedVector3Array | PackedVector2Array | Array, "kind": "attack" | "supply", "flowing": bool}.
## Pass [] to clear explicit override and return to live auto-sensing from ModularHoseSystem.
func set_hose_runs(runs: Array) -> void:
	if runs.is_empty():
		_hose_runs_override = false
		_explicit_hose_runs.clear()
		if radar_enabled and _radar_canvas:
			_radar_canvas.queue_redraw()
		return
	var parsed: Array[Dictionary] = []
	for item in runs:
		if not (item is Dictionary):
			continue
		var d := item as Dictionary
		var pts2 := _parse_pts_to_xz(d.get("pts", PackedVector2Array()))
		if pts2.size() < 2:
			continue
		var k := str(d.get("kind", "attack")).strip_edges().to_lower()
		parsed.append({
			"pts": pts2,
			"kind": "supply" if k == "supply" else "attack",
			"flowing": bool(d.get("flowing", false)),
		})
	_hose_runs_override = true
	_explicit_hose_runs = parsed
	if radar_enabled and _radar_canvas:
		_radar_canvas.queue_redraw()


func get_hydrant_flow_gpm(hydrant_idx: int) -> float:
	if hydrant_idx < 0 or hydrant_idx >= _hydrants_gpm.size():
		return 0.0
	return _hydrants_gpm[hydrant_idx]


func get_hydrant_nfpa_class(hydrant_idx: int) -> String:
	if hydrant_idx < 0 or hydrant_idx >= _hydrants_nfpa_tier.size():
		return "UNKNOWN"
	return _nfpa_name_for_tier(_hydrants_nfpa_tier[hydrant_idx])


func _parse_pts_to_xz(raw: Variant) -> PackedVector2Array:
	var out := PackedVector2Array()
	if raw is PackedVector2Array:
		return raw as PackedVector2Array
	if raw is PackedVector3Array:
		var p3 := raw as PackedVector3Array
		out.resize(p3.size())
		for i in range(p3.size()):
			out[i] = Vector2(p3[i].x, p3[i].z)
		return out
	if raw is Array:
		for item in (raw as Array):
			if item is Vector2:
				out.append(item as Vector2)
			elif item is Vector3:
				var v3 := item as Vector3
				out.append(Vector2(v3.x, v3.z))
			elif item is Array and (item as Array).size() >= 2:
				var a := item as Array
				out.append(Vector2(float(a[0]), float(a[1])))
	return out


func _resolve_command_board_siblings() -> void:
	if _siblings_checked:
		return
	var par := get_parent()
	if par == null:
		return
	_siblings_checked = true
	var wx: Variant = par.get("weather_ctrl")
	if wx is Node and is_instance_valid(wx):
		_sib_weather_ctrl = wx as Node
	var mh: Variant = par.get("hose_system")
	if not (mh is Node and is_instance_valid(mh)):
		mh = par.get("modular_hose")
	if mh is Node and is_instance_valid(mh):
		_sib_modular_hose = mh as Node
	var rs: Variant = par.get("roof_sounding")
	if rs is Node and is_instance_valid(rs):
		_sib_roof_sounding = rs as Node
	var ico: Variant = par.get("cmd_orders")
	if not (ico is Node and is_instance_valid(ico)):
		ico = par.get("ic_orders")
	if ico is Node and is_instance_valid(ico):
		_sib_ic_orders = ico as Node
	var fe: Variant = par.get("fire_engine")
	if fe is Node and is_instance_valid(fe):
		_sib_fire_engine = fe as Node
	var flt: Variant = par.get("c4_fleet")
	if flt is Node and is_instance_valid(flt):
		_sib_c4_fleet = flt as Node
	if _sib_roof_sounding == null or _sib_ic_orders == null or _sib_modular_hose == null or _sib_fire_engine == null:
		for ch in par.get_children():
			if _sib_roof_sounding == null and ch.has_method("get_structural_integrity_state"):
				_sib_roof_sounding = ch
			elif _sib_ic_orders == null and ch.has_method("get_collapse_zone_info"):
				_sib_ic_orders = ch
			elif _sib_modular_hose == null and ch.has_method("get_nozzle_telemetry_data"):
				_sib_modular_hose = ch
			elif _sib_fire_engine == null and ch.has_method("get_active_compartment_info"):
				_sib_fire_engine = ch


func _sync_live_command_board_siblings() -> void:
	_resolve_command_board_siblings()
	if not _wind_override_active and is_instance_valid(_sib_weather_ctrl):
		var wd: Variant = _sib_weather_ctrl.get("wind_dir_deg")
		var ws: Variant = _sib_weather_ctrl.get("wind_speed_mph")
		if wd != null:
			_wind_dir_deg = fposmod(float(wd), 360.0)
		if ws != null:
			_wind_speed_mph = maxf(0.0, float(ws))

	var detected_hyd := -1
	var detected_runs: Array[Dictionary] = []
	if is_instance_valid(_sib_modular_hose):
		var hstates: Variant = _sib_modular_hose.get("hydrant_states")
		if hstates is Dictionary:
			for h_idx_v in (hstates as Dictionary).keys():
				var h_obj: Variant = (hstates as Dictionary)[h_idx_v]
				if h_obj is Object:
					var h_line: Variant = (h_obj as Object).get("line")
					var h_open := bool((h_obj as Object).get("valve_open"))
					if h_line != null or h_open:
						detected_hyd = int(h_idx_v)
						if h_open:
							break
		if not _hose_runs_override:
			var lines_v: Variant = _sib_modular_hose.get("lines")
			if lines_v is Array:
				for ln_v in (lines_v as Array):
					if not (ln_v is Object):
						continue
					var ln := ln_v as Object
					var raw_cp: Variant = ln.get("cp")
					var pts2 := _parse_pts_to_xz(raw_cp)
					if pts2.size() < 2:
						pts2 = _parse_pts_to_xz(ln.get("pts"))
					if pts2.size() < 2:
						continue
					var kind := str(ln.get("kind")).to_lower()
					var psi_v: Variant = ln.get("psi")
					var psi := float(psi_v) if psi_v != null else 0.0
					if detected_hyd < 0:
						var ea: Variant = ln.get("a")
						var eb: Variant = ln.get("b")
						if ea is Object and str((ea as Object).get("state")) == "hydrant":
							var ha_v: Variant = (ea as Object).get("hydrant")
							if ha_v != null:
								detected_hyd = int(ha_v)
						elif eb is Object and str((eb as Object).get("state")) == "hydrant":
							var hb_v: Variant = (eb as Object).get("hydrant")
							if hb_v != null:
								detected_hyd = int(hb_v)
					detected_runs.append({
						"pts": pts2,
						"kind": "supply" if kind == "supply" else "attack",
						"flowing": psi >= 20.0,
					})

	if _connected_hyd_override == -2:
		if detected_hyd >= 0:
			_connected_hyd_idx = detected_hyd
		elif bool(_fire_status.get("hydrant_connected", false)) and _nearest_hyd_idx >= 0:
			_connected_hyd_idx = _nearest_hyd_idx
		else:
			_connected_hyd_idx = -1
	else:
		_connected_hyd_idx = _connected_hyd_override

	if not _hose_runs_override:
		_live_hose_runs = detected_runs

	# Auto-sync active burning building footprint from FirePropagationEngine
	_fire_bldg_active = false
	if is_instance_valid(_sib_fire_engine) and _sib_fire_engine.has_method("get_active_compartment_info"):
		var cinfo: Dictionary = _sib_fire_engine.call("get_active_compartment_info")
		if bool(cinfo.get("active", false)) and cinfo.has("frame"):
			var frm: Transform3D = cinfo["frame"]
			var outer_v: Variant = cinfo.get("outer", Rect2())
			var half_v: Vector2 = cinfo.get("half", Vector2(5.0, 4.0))
			var bx0 := -half_v.x
			var bx1 := half_v.x
			var bz0 := -half_v.y
			var bz1 := half_v.y
			if outer_v is Rect2:
				var r_out := outer_v as Rect2
				if r_out.size.x > 2.5 and r_out.size.y > 2.5:
					bx0 = r_out.position.x
					bx1 = r_out.end.x
					bz0 = r_out.position.y
					bz1 = r_out.end.y
			if _fire_bldg_xz.size() < 4:
				_fire_bldg_xz.resize(4)
			var c0 := frm * Vector3(bx0, 0.0, bz0)
			var c1 := frm * Vector3(bx1, 0.0, bz0)
			var c2 := frm * Vector3(bx1, 0.0, bz1)
			var c3 := frm * Vector3(bx0, 0.0, bz1)
			_fire_bldg_xz[0] = Vector2(c0.x, c0.z)
			_fire_bldg_xz[1] = Vector2(c1.x, c1.z)
			_fire_bldg_xz[2] = Vector2(c2.x, c2.z)
			_fire_bldg_xz[3] = Vector2(c3.x, c3.z)
			_fire_bldg_center = (c0 + c2) * 0.5
			_fire_bldg_half_max = maxf((bx1 - bx0) * 0.5, (bz1 - bz0) * 0.5)
			var floor_y := float(cinfo.get("floor_y", 0.0))
			var ceil_y := float(cinfo.get("ceiling_y", floor_y + 2.8))
			_fire_bldg_height_m = clampf((ceil_y - floor_y) + 4.2, 5.5, 14.0)
			_fire_bldg_flashover = bool(cinfo.get("flashover", false))
			_fire_bldg_active = true

	# Auto-sync live mutual-aid units (Truck 19, Battalion 4 / C4, AMR, PPB, Engine 2) from Station9C4AndFleet
	if not _unit_markers_explicit:
		_auto_unit_markers.clear()
		if is_instance_valid(_sib_c4_fleet):
			_collect_fleet_unit_markers(_sib_c4_fleet)

	# Auto-sync live 1.5x Structural Collapse Zone from RoofSoundingAndCollapse / IncidentCommandOrders /
	# compromised FirePropagationEngine structure (unless explicitly controlled via set_collapse_zone()).
	if not _collapse_zone_explicit:
		var auto_active := false
		var auto_center := Vector3.ZERO
		var auto_radius := 0.0
		var auto_sev := ""
		if is_instance_valid(_sib_ic_orders) and _sib_ic_orders.has_method("get_collapse_zone_info"):
			var czi: Dictionary = _sib_ic_orders.call("get_collapse_zone_info")
			if bool(czi.get("evacuation_active", false)) and float(czi.get("collapse_zone_m", 0.0)) > 0.5:
				var c_raw: Variant = czi.get("center", Vector3.ZERO)
				auto_center = (c_raw as Vector3) if (c_raw is Vector3) else Vector3.ZERO
				if auto_center == Vector3.ZERO:
					var inc_fb := _get_incident_world_xz()
					if inc_fb.x < 1e8:
						auto_center = Vector3(inc_fb.x, _actor_pos.y, inc_fb.y)
				if auto_center != Vector3.ZERO:
					auto_active = true
					auto_radius = float(czi.get("collapse_zone_m", 0.0))
					auto_sev = "critical"
		if not auto_active and is_instance_valid(_sib_roof_sounding) and _sib_roof_sounding.has_method("get_structural_integrity_state"):
			var rst: Dictionary = _sib_roof_sounding.call("get_structural_integrity_state")
			if bool(rst.get("active", false)):
				var min_res := float(rst.get("min_reserve_ratio", 1.0))
				var stage := int(rst.get("collapse_stage", 1))
				var ev_ord := bool(rst.get("evacuate_ordered", false))
				var cz_m := float(rst.get("collapse_zone_m", 0.0))
				if (ev_ord or stage >= 2 or min_res < 0.50) and cz_m > 0.5:
					var inc_xz := _get_incident_world_xz()
					if inc_xz.x < 1e8:
						auto_active = true
						auto_center = Vector3(inc_xz.x, _actor_pos.y, inc_xz.y)
						auto_radius = cz_m
						auto_sev = "critical" if (ev_ord or stage >= 3 or min_res < 0.28) else "amber"
		if not auto_active and _is_fire_active(_fire_status):
			var is_flash := bool(_fire_status.get("flashover", false)) or _fire_bldg_flashover
			var is_bd := bool(_fire_status.get("backdraft_primed", false))
			var attic_c := int(_fire_status.get("attic_cells", 0))
			var temp_u := float(_fire_status.get("temp_upper_c", 20.0))
			if is_flash or is_bd or attic_c >= 3 or temp_u >= 580.0:
				var inc_xz := _get_incident_world_xz()
				if _fire_bldg_active:
					auto_center = _fire_bldg_center
				elif inc_xz.x < 1e8:
					auto_center = Vector3(inc_xz.x, _actor_pos.y, inc_xz.y)
				if auto_center != Vector3.ZERO:
					auto_active = true
					auto_radius = clampf(_fire_bldg_half_max + 1.5 * _fire_bldg_height_m, 12.0, 32.0)
					auto_sev = "critical" if (is_flash or is_bd) else "amber"
		_collapse_zone_active = auto_active
		_collapse_zone_center = auto_center
		_collapse_zone_radius_m = auto_radius
		_collapse_zone_severity = auto_sev


func _collect_fleet_unit_markers(fleet_node: Node) -> void:
	for ch in fleet_node.get_children():
		if not (ch is Node3D) or not (ch as Node3D).visible:
			continue
		var n3 := ch as Node3D
		var meta_k := str(n3.get_meta("unit_kind", "")).strip_edges().to_lower()
		var nm_lo := n3.name.to_lower()
		var uid := ""
		var lbl := ""
		if meta_k == "c4" or meta_k == "b4" or meta_k == "bc4" or "chief" in nm_lo or "battalion" in nm_lo or nm_lo.begins_with("c4"):
			uid = "B4"
			lbl = "B4/C4"
		elif meta_k in ["t19", "truck", "truck19", "ladder", "t1", "t9", "t25"] or "truck" in nm_lo or "ladder" in nm_lo or "t19" in nm_lo:
			uid = "T19"
			lbl = "T19" if ("19" in meta_k or "19" in nm_lo or meta_k == "truck") else meta_k.to_upper()
		elif meta_k in ["amr", "medic", "m309"] or "amr" in nm_lo or "medic" in nm_lo or "ambulance" in nm_lo:
			uid = "AMR"
			lbl = "AMR"
		elif meta_k == "ppb" or "ppb" in nm_lo or "cruiser" in nm_lo:
			if "officer" in nm_lo:
				continue
			uid = "PPB"
			lbl = "PPB"
		elif meta_k == "e2" or "engine2" in nm_lo:
			uid = "E2"
			lbl = "E2"
		if uid.is_empty():
			continue
		var pos := n3.global_position if n3.is_inside_tree() else n3.position
		_auto_unit_markers.append({"id": uid, "label": lbl, "pos": pos})


static func _bb(txt: String) -> String:
	return txt.replace("[", "[lb]")


static func _format_distance(m: float) -> String:
	if m >= 1000.0:
		return "%.1fkm" % (m / 1000.0)
	return "%dm" % (roundi(m / 10.0) * 10 if m >= 50.0 else roundi(m))


# =============================================================================
# UI CONSTRUCTION (Matches SimHUD dark glass + Portland Fire red/gold theme!)
# =============================================================================

## V15F — Apple HDR/EDR 2D Glass Readability helper.
## project.godot has viewport/hdr_2d = true on macOS Metal Forward+, which blends 2D CanvasLayer
## alpha in linear space, making dark-glass StyleBoxFlat backgrounds (alpha ~0.60..0.70) look
## noticeably more translucent over bright streets or blazing HDR fire. Boost dark-glass alpha
## so the minimap frame, equipped-tool badge, hydrant strip, GPS nav strip, fire telemetry card,
## attic warning badge and floating interaction prompt pill stay crisp on HDR and unchanged on
## SDR/WebGL2 (where hdr_2d is false).
func _glass_alpha(sdr_alpha: float) -> float:
	var vp := get_viewport()
	if vp != null and vp.use_hdr_2d:
		return clampf(pow(sdr_alpha, 0.48), 0.78, 0.94)
	return sdr_alpha


func _panel_style(bg := Color(0.045, 0.055, 0.072, 0.78), border := Color(1.0, 1.0, 1.0, 0.14), radius: int = 10, pad: int = 8) -> StyleBoxFlat:
	var sb := StyleBoxFlat.new()
	sb.bg_color = Color(bg.r, bg.g, bg.b, _glass_alpha(bg.a))
	sb.border_color = border
	sb.set_border_width_all(1)
	sb.set_corner_radius_all(radius)
	sb.set_content_margin_all(pad)
	return sb


func _build_ui() -> void:
	_root = Control.new()
	_root.name = "TacticalMinimapRoot"
	_root.set_anchors_preset(Control.PRESET_FULL_RECT)
	_root.mouse_filter = Control.MOUSE_FILTER_IGNORE
	add_child(_root)

	# V15 AAA HUD redesign — TOP-RIGHT Radar Container
	# The minimap lives TOP-RIGHT at offset_left=-238, offset_right=-14, offset_top=14
	# (crisp 224 × 224 rounded architectural matte-charcoal radar card — GTA V / BF style).
	# NOTE: _bottom_left_row var name is kept intentionally for backward compatibility so
	# that toggle_radar()/_sync_visibility and set_mobile_mode() call-sites stay identical.
	_bottom_left_row = HBoxContainer.new()
	_bottom_left_row.name = "TopRightRadarContainer"
	_bottom_left_row.anchor_left = 1.0
	_bottom_left_row.anchor_right = 1.0
	_bottom_left_row.anchor_top = 0.0
	_bottom_left_row.anchor_bottom = 0.0
	_bottom_left_row.grow_horizontal = Control.GROW_DIRECTION_BEGIN
	_bottom_left_row.grow_vertical = Control.GROW_DIRECTION_END
	_bottom_left_row.offset_left = -238.0
	_bottom_left_row.offset_right = -14.0
	_bottom_left_row.offset_top = 14.0
	_bottom_left_row.offset_bottom = 238.0
	_bottom_left_row.alignment = BoxContainer.ALIGNMENT_BEGIN
	_bottom_left_row.add_theme_constant_override("separation", 0)
	_bottom_left_row.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_root.add_child(_bottom_left_row)

	_build_gps_strip()

	# 1. 224×224 Circular Tactical Radar Frame (matte-charcoal + 1px slate hairline border)
	_radar_align = VBoxContainer.new()
	_radar_align.alignment = BoxContainer.ALIGNMENT_BEGIN
	_radar_align.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_bottom_left_row.add_child(_radar_align)

	_radar_frame = PanelContainer.new()
	_radar_frame.add_theme_stylebox_override("panel", _panel_style(Color(0.045, 0.055, 0.072, 0.76), Color(1.0, 1.0, 1.0, 0.14), 14, 7))
	_radar_frame.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_radar_align.add_child(_radar_frame)

	_radar_canvas = _RadarCanvas.new()
	_radar_canvas.owner_hud = self
	_radar_canvas.custom_minimum_size = Vector2(RADAR_SIZE, RADAR_SIZE)
	_radar_canvas.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_radar_frame.add_child(_radar_canvas)

	# 2. TOP-LEFT Equipped Tool / Hydrant Drill / Structure Fire Telemetry Badge
	# Pinned x=[14..328], y=[118..~208] cleanly under SimHUD's top-left Player Stats card.
	_badge_align = VBoxContainer.new()
	_badge_align.name = "TopLeftToolCardContainer"
	_badge_align.anchor_left = 0.0
	_badge_align.anchor_right = 0.0
	_badge_align.anchor_top = 0.0
	_badge_align.anchor_bottom = 0.0
	_badge_align.offset_left = 14.0
	_badge_align.offset_right = 14.0 + 314.0
	_badge_align.offset_top = 118.0
	_badge_align.alignment = BoxContainer.ALIGNMENT_BEGIN
	_badge_align.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_root.add_child(_badge_align)

	_badge_panel = PanelContainer.new()
	var badge_style := _panel_style(Color(0.045, 0.055, 0.072, 0.78), Color(1.0, 1.0, 1.0, 0.14), 8, 8)
	badge_style.border_width_left = 2
	badge_style.border_width_right = 0
	badge_style.border_width_top = 0
	badge_style.border_width_bottom = 0
	badge_style.border_color = Color(1.0, 0.78, 0.34, 0.75)
	_badge_panel.add_theme_stylebox_override("panel", badge_style)
	_badge_panel.custom_minimum_size = Vector2(314.0, 0.0)
	_badge_panel.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_badge_align.add_child(_badge_panel)

	var badge_vb := VBoxContainer.new()
	badge_vb.add_theme_constant_override("separation", 6)
	badge_vb.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_badge_panel.add_child(badge_vb)

	# 2A. Equipped Tool Row
	var tool_row := HBoxContainer.new()
	_tool_row = tool_row
	tool_row.add_theme_constant_override("separation", 9)
	tool_row.mouse_filter = Control.MOUSE_FILTER_IGNORE
	badge_vb.add_child(tool_row)

	var icon_box := PanelContainer.new()
	icon_box.add_theme_stylebox_override("panel", _panel_style(Color(0.09, 0.13, 0.19, 0.92), Color(1.0, 0.78, 0.30, 0.45), 6, 3))
	icon_box.mouse_filter = Control.MOUSE_FILTER_IGNORE
	tool_row.add_child(icon_box)

	_tool_icon_canvas = _ToolIconCanvas.new()
	_tool_icon_canvas.owner_hud = self
	_tool_icon_canvas.custom_minimum_size = Vector2(30.0, 30.0)
	_tool_icon_canvas.mouse_filter = Control.MOUSE_FILTER_IGNORE
	icon_box.add_child(_tool_icon_canvas)

	var tool_txt_vb := VBoxContainer.new()
	tool_txt_vb.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	tool_txt_vb.add_theme_constant_override("separation", 1)
	tool_txt_vb.mouse_filter = Control.MOUSE_FILTER_IGNORE
	tool_row.add_child(tool_txt_vb)

	var tool_hdr := Label.new()
	_tool_hdr_label = tool_hdr
	tool_hdr.text = TOOL_HEADER_TEXT
	tool_hdr.add_theme_font_size_override("font_size", 10)
	tool_hdr.add_theme_color_override("font_color", Color(1.0, 0.78, 0.34, 0.92))
	tool_hdr.mouse_filter = Control.MOUSE_FILTER_IGNORE
	tool_txt_vb.add_child(tool_hdr)

	_tool_name_label = Label.new()
	_tool_name_label.text = "TOOL: HANDS FREE"
	_tool_name_label.add_theme_font_size_override("font_size", 13)
	_tool_name_label.add_theme_color_override("font_color", Color(0.95, 0.97, 1.0))
	_tool_name_label.mouse_filter = Control.MOUSE_FILTER_IGNORE
	tool_txt_vb.add_child(_tool_name_label)

	# Subtle divider
	var sep1 := ColorRect.new()
	_tool_divider = sep1
	sep1.color = Color(1.0, 1.0, 1.0, 0.10)
	sep1.custom_minimum_size = Vector2(0.0, 1.0)
	sep1.mouse_filter = Control.MOUSE_FILTER_IGNORE
	badge_vb.add_child(sep1)

	# 2B. Nearest Hydrant Drill Strip
	_hydrant_label = RichTextLabel.new()
	_hydrant_label.bbcode_enabled = true
	_hydrant_label.fit_content = true
	_hydrant_label.scroll_active = false
	_hydrant_label.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_hydrant_label.add_theme_font_size_override("normal_font_size", 11)
	_hydrant_label.text = "[color=#33efff][b]HYDRANT:[/b][/color] Scanning FMA 09..."
	badge_vb.add_child(_hydrant_label)

	# 2C. Structure Fire Knockdown & Attic Extension Warning (hidden when no active fire)
	_fire_box = VBoxContainer.new()
	_fire_box.add_theme_constant_override("separation", 5)
	_fire_box.visible = false
	_fire_box.mouse_filter = Control.MOUSE_FILTER_IGNORE
	badge_vb.add_child(_fire_box)

	var sep2 := ColorRect.new()
	sep2.color = Color(1.0, 0.34, 0.22, 0.28)
	sep2.custom_minimum_size = Vector2(0.0, 1.0)
	sep2.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_fire_box.add_child(sep2)

	var fire_hdr_row := HBoxContainer.new()
	fire_hdr_row.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_fire_box.add_child(fire_hdr_row)

	var f_lbl := Label.new()
	f_lbl.text = "FIRE KNOCKDOWN"
	f_lbl.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	f_lbl.add_theme_font_size_override("font_size", 10)
	f_lbl.add_theme_color_override("font_color", Color(1.0, 0.48, 0.28))
	f_lbl.mouse_filter = Control.MOUSE_FILTER_IGNORE
	fire_hdr_row.add_child(f_lbl)

	_fire_pct_label = Label.new()
	_fire_pct_label.text = "0%"
	_fire_pct_label.add_theme_font_size_override("font_size", 12)
	_fire_pct_label.add_theme_color_override("font_color", Color(1.0, 0.85, 0.38))
	_fire_pct_label.mouse_filter = Control.MOUSE_FILTER_IGNORE
	fire_hdr_row.add_child(_fire_pct_label)

	# Knockdown progress bar
	var bar_frame := PanelContainer.new()
	bar_frame.add_theme_stylebox_override("panel", _panel_style(Color(0.03, 0.05, 0.08, 0.95), Color(1.0, 1.0, 1.0, 0.14), 4, 2))
	bar_frame.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_fire_box.add_child(bar_frame)

	_fire_bar_bg = Control.new()
	_fire_bar_bg.custom_minimum_size = Vector2(216.0, 10.0)
	_fire_bar_bg.clip_contents = true
	_fire_bar_bg.mouse_filter = Control.MOUSE_FILTER_IGNORE
	bar_frame.add_child(_fire_bar_bg)

	_fire_bar_fill = ColorRect.new()
	_fire_bar_fill.color = Color(1.0, 0.38, 0.14)
	_fire_bar_fill.anchor_left = 0.0
	_fire_bar_fill.anchor_top = 0.0
	_fire_bar_fill.anchor_bottom = 1.0
	_fire_bar_fill.anchor_right = 0.0
	_fire_bar_fill.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_fire_bar_bg.add_child(_fire_bar_fill)

	_fire_detail_label = Label.new()
	_fire_detail_label.text = ""
	_fire_detail_label.visible = false
	_fire_detail_label.add_theme_font_size_override("font_size", 10)
	_fire_detail_label.add_theme_color_override("font_color", Color(0.80, 0.86, 0.94))
	_fire_detail_label.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_fire_box.add_child(_fire_detail_label)

	_attic_badge = PanelContainer.new()
	_attic_badge.add_theme_stylebox_override("panel", _panel_style(Color(0.42, 0.05, 0.04, 0.94), Color(1.0, 0.54, 0.18, 0.92), 5, 5))
	_attic_badge.visible = false
	_attic_badge.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_fire_box.add_child(_attic_badge)

	_attic_label = Label.new()
	_attic_label.text = "! ATTIC FIRE EXTENSION — PULL CEILING !"
	_attic_label.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	_attic_label.add_theme_font_size_override("font_size", 10)
	_attic_label.add_theme_color_override("font_color", Color(1.0, 0.92, 0.62))
	_attic_label.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_attic_badge.add_child(_attic_label)

	# 3. Crisp Floating Centered Interaction Prompt (raised cleanly above SimHUD bar & clear of fire telemetry card!)
	_prompt_anchor = CenterContainer.new()
	_prompt_anchor.name = "FloatingContextPromptAnchor"
	_prompt_anchor.anchor_left = 0.0
	_prompt_anchor.anchor_right = 1.0
	_prompt_anchor.anchor_top = 1.0
	_prompt_anchor.anchor_bottom = 1.0
	_prompt_anchor.grow_vertical = Control.GROW_DIRECTION_BEGIN
	_prompt_anchor.offset_top = -134.0
	_prompt_anchor.offset_bottom = -90.0
	_prompt_anchor.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_root.add_child(_prompt_anchor)

	var prompt_style := StyleBoxFlat.new()
	prompt_style.bg_color = Color(0.05, 0.08, 0.13, _glass_alpha(0.90))
	prompt_style.border_color = Color(1.0, 0.78, 0.28, 0.78)
	prompt_style.border_width_left = 4
	prompt_style.border_width_top = 1
	prompt_style.border_width_right = 1
	prompt_style.border_width_bottom = 1
	prompt_style.set_corner_radius_all(8)
	prompt_style.content_margin_left = 14
	prompt_style.content_margin_right = 16
	prompt_style.content_margin_top = 7
	prompt_style.content_margin_bottom = 7

	_prompt_panel = PanelContainer.new()
	_prompt_panel.add_theme_stylebox_override("panel", prompt_style)
	_prompt_panel.visible = false
	_prompt_panel.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_prompt_anchor.add_child(_prompt_panel)

	_prompt_label = RichTextLabel.new()
	_prompt_label.bbcode_enabled = true
	_prompt_label.fit_content = true
	_prompt_label.autowrap_mode = TextServer.AUTOWRAP_OFF
	_prompt_label.scroll_active = false
	_prompt_label.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_prompt_label.add_theme_font_size_override("normal_font_size", 14)
	_prompt_label.add_theme_font_size_override("bold_font_size", 14)
	_prompt_panel.add_child(_prompt_label)


## V15 AAA HUD: two-line GPS nav strip pinned TOP-RIGHT directly below the radar (y=[242..282]).
func _build_gps_strip() -> void:
	_gps_panel = PanelContainer.new()
	_gps_panel.name = "GpsNavigationStrip"
	_gps_panel.add_theme_stylebox_override("panel", _panel_style(Color(0.045, 0.055, 0.072, 0.82), Color(0.24, 0.92, 1.0, 0.55), 8, 6))
	_gps_panel.anchor_left = 1.0
	_gps_panel.anchor_right = 1.0
	_gps_panel.anchor_top = 0.0
	_gps_panel.anchor_bottom = 0.0
	_gps_panel.grow_horizontal = Control.GROW_DIRECTION_BEGIN
	_gps_panel.grow_vertical = Control.GROW_DIRECTION_END
	_gps_panel.offset_left = -238.0
	_gps_panel.offset_right = -14.0
	_gps_panel.offset_top = 242.0
	_gps_panel.custom_minimum_size = Vector2(224.0, 40.0)
	_gps_panel.visible = false
	_gps_panel.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_root.add_child(_gps_panel)

	var row := HBoxContainer.new()
	row.add_theme_constant_override("separation", 10)
	row.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_gps_panel.add_child(row)

	_gps_arrow_canvas = _GpsArrowCanvas.new()
	_gps_arrow_canvas.owner_hud = self
	_gps_arrow_canvas.custom_minimum_size = Vector2(34.0, 34.0)
	_gps_arrow_canvas.size_flags_vertical = Control.SIZE_SHRINK_CENTER
	_gps_arrow_canvas.mouse_filter = Control.MOUSE_FILTER_IGNORE
	row.add_child(_gps_arrow_canvas)

	var vb := VBoxContainer.new()
	vb.add_theme_constant_override("separation", 1)
	vb.mouse_filter = Control.MOUSE_FILTER_IGNORE
	row.add_child(vb)
	_gps_main_label = _gps_line(vb, 14)
	_gps_sub_label = _gps_line(vb, 11)


func _gps_line(parent: Control, font_px: int) -> RichTextLabel:
	var l := RichTextLabel.new()
	l.bbcode_enabled = true
	l.fit_content = true
	l.scroll_active = false
	l.autowrap_mode = TextServer.AUTOWRAP_OFF
	l.mouse_filter = Control.MOUSE_FILTER_IGNORE
	l.add_theme_font_size_override("normal_font_size", font_px)
	l.add_theme_font_size_override("bold_font_size", font_px)
	parent.add_child(l)
	return l


## Maneuver icon, drawn rather than typed so it does not depend on the font having arrow glyphs.
func _draw_gps_arrow(c: Control) -> void:
	var mid := c.size * 0.5
	var m := str(_gps.get("next_maneuver", "STRAIGHT"))
	if m == "ARRIVE":
		var green := Color(0.30, 0.95, 0.61)
		c.draw_line(mid + Vector2(-8.0, -14.0), mid + Vector2(-8.0, 14.0), green, 3.0, true)
		c.draw_colored_polygon(PackedVector2Array([mid + Vector2(-7.0, -14.0), mid + Vector2(12.0, -7.5), mid + Vector2(-7.0, -1.0)]), green)
		return
	var deg: float = {"LEFT": -90.0, "RIGHT": 90.0, "SLIGHT_LEFT": -45.0, "SLIGHT_RIGHT": 45.0}.get(m, 0.0)
	var col := Color(0.24, 0.95, 1.0)
	var dir := Vector2.UP.rotated(deg_to_rad(deg))
	var elbow := mid + Vector2(-dir.x * 5.0, 1.0)
	var tip := elbow + dir * (15.0 if deg == 0.0 else 17.0)
	var neck := tip - dir * 8.0
	var side := dir.orthogonal() * 7.5
	c.draw_line(Vector2(elbow.x, mid.y + 14.0), elbow, col, 4.5, true)
	c.draw_line(elbow, neck, col, 4.5, true)
	c.draw_circle(elbow, 2.25, col)
	c.draw_colored_polygon(PackedVector2Array([tip, neck + side, neck - side]), col)


# =============================================================================
# GEOMETRY PRE-BAKE FROM WorldData
# =============================================================================

func _bake_world_geometry() -> void:
	_streets.clear()
	_fire_block_lines.clear()
	_hydrants_xz = PackedVector2Array()

	# 1. Real OSM street polylines from world_data.traffic_lanes
	if world_data != null:
		for lane in world_data.traffic_lanes:
			var raw_pts: Array = lane.get("pts", [])
			if raw_pts.size() < 2:
				continue
			var nm_low := str(lane.get("name", "")).to_lower()
			var hw := str(lane.get("hw", "tertiary")).to_lower()
			var tier := 1
			if ("chávez" in nm_low) or ("chavez" in nm_low) or ("39th" in nm_low):
				tier = 3
			elif hw == "primary" or hw == "secondary":
				tier = 2
			_append_street_poly(raw_pts, tier)

		# 2. BOEC Fire Block boundary grid lines (subtle neighborhood street context)
		for fb in world_data.fire_blocks:
			var poly: Array = fb.get("poly", [])
			if poly.size() < 3:
				continue
			var pts := PackedVector2Array()
			pts.resize(poly.size() + 1)
			var xmin := 1e9; var xmax := -1e9
			var zmin := 1e9; var zmax := -1e9
			for i in range(poly.size()):
				var px := float(poly[i][0])
				var pz := float(poly[i][1])
				pts[i] = Vector2(px, pz)
				xmin = minf(xmin, px); xmax = maxf(xmax, px)
				zmin = minf(zmin, pz); zmax = maxf(zmax, pz)
			pts[poly.size()] = pts[0]
			_fire_block_lines.append({
				"pts": pts,
				"rect": Rect2(xmin, zmin, maxf(xmax - xmin, 1.0), maxf(zmax - zmin, 1.0)),
			})

		# 3. Portland Water Bureau Fire Hydrants
		_hydrants_xz.resize(world_data.hydrants.size())
		for i in range(world_data.hydrants.size()):
			var h = world_data.hydrants[i]
			_hydrants_xz[i] = Vector2(float(h[0]), float(h[1]))

	# 4. Seamless FMA 09 arterial corridors (ensures continuous Chavez/Hawthorne/Belmont through Station 9)
	for cor in ARTERIAL_CORRIDORS:
		_append_street_poly(cor["pts"] as Array, int(cor["tier"]))

	# Sort by tier so tertiary draws first, secondary second, and Chavez Blvd crisp on top!
	_streets.sort_custom(func(a: Dictionary, b: Dictionary) -> bool: return int(a["tier"]) < int(b["tier"]))

	# 5. Pre-bake authentic NFPA 291 Portland Water Bureau hydrant flow capacities
	_classify_hydrants_nfpa291()


static func _point_to_seg_dist2(px: float, pz: float, ax: float, az: float, bx: float, bz: float) -> float:
	var dx := bx - ax
	var dz := bz - az
	var l2 := dx * dx + dz * dz
	if l2 < 1e-6:
		var ox := px - ax
		var oz := pz - az
		return ox * ox + oz * oz
	var t := clampf(((px - ax) * dx + (pz - az) * dz) / l2, 0.0, 1.0)
	var qx := ax + t * dx
	var qz := az + t * dz
	var rx := px - qx
	var rz := pz - qz
	return rx * rx + rz * rz


static func _nfpa_tier_from_gpm(gpm: float) -> int:
	if gpm >= 1500.0:
		return 3
	if gpm >= 1000.0:
		return 2
	if gpm >= 500.0:
		return 1
	return 0


static func _nfpa_color_for_tier(tier: int) -> Color:
	match tier:
		3:
			return NFPA_HYD_BLUE
		2:
			return NFPA_HYD_GREEN
		1:
			return NFPA_HYD_ORANGE
		_:
			return NFPA_HYD_RED


static func _nfpa_hex_for_tier(tier: int) -> String:
	match tier:
		3:
			return "#4da6ff"
		2:
			return "#3de678"
		1:
			return "#ff9626"
		_:
			return "#f53d38"


static func _nfpa_name_for_tier(tier: int) -> String:
	match tier:
		3:
			return "BLUE"
		2:
			return "GREEN"
		1:
			return "ORANGE"
		_:
			return "RED"


func _classify_hydrants_nfpa291() -> void:
	var n := _hydrants_xz.size()
	_hydrants_gpm.resize(n)
	_hydrants_nfpa_tier.resize(n)
	if n == 0:
		return
	var raw_hyds: Array = world_data.hydrants if world_data != null else []
	for i in range(n):
		var h_xz := _hydrants_xz[i]
		var explicit_gpm := -1.0
		var hyd_y := 48.6
		if i < raw_hyds.size() and raw_hyds[i] is Array:
			var rh: Array = raw_hyds[i]
			if rh.size() >= 3:
				hyd_y = float(rh[2])
			if rh.size() >= 4 and float(rh[3]) > 0.0:
				explicit_gpm = float(rh[3])
		if explicit_gpm > 0.0:
			_hydrants_gpm[i] = explicit_gpm
			_hydrants_nfpa_tier[i] = _nfpa_tier_from_gpm(explicit_gpm)
			continue

		var d_chavez2 := 1e18
		var d_art2 := 1e18
		var d_col2 := 1e18
		for st: Dictionary in _streets:
			var r: Rect2 = st["rect"]
			# Fast AABB rejection (> 240 m away cannot influence arterial/collector tier)
			if h_xz.x < r.position.x - 240.0 or h_xz.x > r.end.x + 240.0 \
					or h_xz.y < r.position.y - 240.0 or h_xz.y > r.end.y + 240.0:
				continue
			var pts: PackedVector2Array = st["pts"]
			var tier := int(st["tier"])
			for k in range(pts.size() - 1):
				var d2 := _point_to_seg_dist2(h_xz.x, h_xz.y, pts[k].x, pts[k].y, pts[k + 1].x, pts[k + 1].y)
				if tier >= 3:
					d_chavez2 = minf(d_chavez2, d2)
					d_art2 = minf(d_art2, d2)
				elif tier == 2:
					d_art2 = minf(d_art2, d2)
				else:
					d_col2 = minf(d_col2, d2)

		var d_art := sqrt(d_art2)
		var d_col := sqrt(d_col2)
		var gpm := 425.0
		if d_art <= 38.0:
			gpm = 1950.0 if d_chavez2 <= 36.0 * 36.0 else 1650.0
		elif d_art <= 125.0 or d_col <= 38.0:
			gpm = 1200.0
		elif d_art <= 235.0 and hyd_y < 95.0:
			gpm = 750.0
		else:
			gpm = 425.0
		_hydrants_gpm[i] = gpm
		_hydrants_nfpa_tier[i] = _nfpa_tier_from_gpm(gpm)


func _append_street_poly(raw_pts: Array, tier: int) -> void:
	if raw_pts.size() < 2:
		return
	var pts := PackedVector2Array()
	pts.resize(raw_pts.size())
	var xmin := 1e9; var xmax := -1e9
	var zmin := 1e9; var zmax := -1e9
	for i in range(raw_pts.size()):
		var px := float(raw_pts[i][0])
		var pz := float(raw_pts[i][1])
		pts[i] = Vector2(px, pz)
		xmin = minf(xmin, px); xmax = maxf(xmax, px)
		zmin = minf(zmin, pz); zmax = maxf(zmax, pz)
	_streets.append({
		"pts": pts,
		"rect": Rect2(xmin, zmin, maxf(xmax - xmin, 1.0), maxf(zmax - zmin, 1.0)),
		"tier": tier,
	})


func _refresh_nearest_hydrant() -> void:
	_nearest_hyd_idx = -1
	_nearest_hyd_dist_m = 9999.0
	if _hydrants_xz.is_empty():
		return
	var ax := _actor_pos.x
	var az := _actor_pos.z
	var best_d2 := 1e18
	for i in range(_hydrants_xz.size()):
		var h := _hydrants_xz[i]
		var dx := h.x - ax
		var dz := h.y - az
		var d2 := dx * dx + dz * dz
		if d2 < best_d2:
			best_d2 = d2
			_nearest_hyd_idx = i
			_nearest_hyd_xz = h
	_nearest_hyd_dist_m = sqrt(best_d2)


# =============================================================================
# BADGE & INTERACTION PROMPT UPDATES
# =============================================================================

func _update_tool_and_fire_badge() -> void:
	if _tool_name_label:
		var carrying := not _carried_victim_name.is_empty()
		if _tool_hdr_label:
			_tool_hdr_label.text = "VICTIM CARRY-OUT" if carrying else TOOL_HEADER_TEXT
			_tool_hdr_label.add_theme_color_override("font_color", CARRY_ACCENT if carrying else Color(1.0, 0.78, 0.34, 0.92))
		if carrying:
			_tool_name_label.text = "CARRYING: " + _carried_victim_name.to_upper()
			_tool_name_label.add_theme_color_override("font_color", CARRY_ACCENT)
		elif _equipped_tool_name.is_empty():
			_tool_name_label.text = "TOOL: HANDS FREE"
			_tool_name_label.add_theme_color_override("font_color", Color(0.76, 0.83, 0.91))
		else:
			var disp := _equipped_tool_name.to_upper()
			_tool_name_label.text = disp if disp.begins_with("TOOL:") else ("TOOL: " + disp)
			_tool_name_label.add_theme_color_override("font_color", Color(0.98, 0.99, 1.0))
	if _tool_icon_canvas:
		_tool_icon_canvas.queue_redraw()

	if _hydrant_label:
		if _nearest_hyd_idx >= 0:
			var hyd_ft := _nearest_hyd_dist_m * 3.28084
			var dx := _nearest_hyd_xz.x - _actor_pos.x
			var dz := _nearest_hyd_xz.y - _actor_pos.z
			var card := _vec_to_cardinal(dx, dz)
			var h_tier := _hydrants_nfpa_tier[_nearest_hyd_idx] if _nearest_hyd_idx < _hydrants_nfpa_tier.size() else 2
			var h_gpm := int(round(_hydrants_gpm[_nearest_hyd_idx])) if _nearest_hyd_idx < _hydrants_gpm.size() else 1200
			var nfpa_hex := _nfpa_hex_for_tier(h_tier)
			if _connected_hyd_idx >= 0 and _connected_hyd_idx == _nearest_hyd_idx:
				_hydrant_label.text = "[color=#29f5ff][b]HYDRANT CONNECTED:[/b][/color] [color=#29f5ff][b]%d GPM[/b][/color] (%.0f ft %s)" % [
					h_gpm, hyd_ft, card
				]
			else:
				var dist_col := "#4df29c" if _nearest_hyd_dist_m <= 60.0 else ("#ffd04d" if _nearest_hyd_dist_m <= 140.0 else "#82e8ff")
				_hydrant_label.text = "[color=#38efff][b]HYDRANT:[/b][/color] [color=%s][b]%.0f ft[/b][/color] (%s · [color=%s][b]%d GPM[/b][/color])" % [
					dist_col, hyd_ft, card, nfpa_hex, h_gpm
				]
		else:
			_hydrant_label.text = "[color=#38efff][b]HYDRANT:[/b][/color] N/A"

	if _fire_box == null:
		return
	var fire_active := _is_fire_active(_fire_status)
	_fire_box.visible = fire_active
	_sync_badge_visibility()
	if not fire_active:
		return

	var kd_pct := _extract_knockdown_pct(_fire_status)
	var kd_frac := clampf(kd_pct / 100.0, 0.0, 1.0)
	_fire_pct_label.text = "%d%%" % int(round(kd_pct))
	_fire_bar_fill.anchor_right = kd_frac
	var bar_col := Color(1.0, 0.28, 0.12).lerp(Color(1.0, 0.78, 0.20), clampf(kd_frac * 1.4, 0.0, 1.0))
	if kd_frac > 0.65:
		bar_col = bar_col.lerp(Color(0.28, 0.94, 0.56), (kd_frac - 0.65) / 0.35)
	_fire_bar_fill.color = bar_col

	var details: PackedStringArray = PackedStringArray()
	if _fire_status.has("gpm") or _fire_status.has("flow_gpm"):
		var gpm := float(_fire_status.get("gpm", _fire_status.get("flow_gpm", 0.0)))
		if gpm > 0.5:
			details.append("FLOW %.0f GPM" % gpm)
	if _fire_status.has("temp_f") or _fire_status.has("heat_f"):
		var tf := float(_fire_status.get("temp_f", _fire_status.get("heat_f", 0.0)))
		if tf > 100.0:
			details.append("CORE %.0f°F" % tf)
	elif _fire_status.has("max_temp_c"):
		var tc := float(_fire_status.get("max_temp_c", 0.0))
		if tc > 45.0:
			details.append("CORE %.0f°F" % (tc * 1.8 + 32.0))
	if bool(_fire_status.get("flashover", false)):
		details.append("FLASHOVER!")
	if _fire_status.has("stage"):
		details.append(str(_fire_status["stage"]).to_upper())
	elif _fire_status.has("location"):
		details.append(str(_fire_status["location"]))
	elif _fire_status.has("address") and not str(_fire_status["address"]).is_empty():
		details.append(str(_fire_status["address"]))

	if details.is_empty():
		_fire_detail_label.visible = false
	else:
		_fire_detail_label.visible = true
		_fire_detail_label.text = "  |  ".join(details)

	var attic_cells := int(_fire_status.get("attic_cells", 0))
	var attic_hidden := int(_fire_status.get("attic_concealed_cells", 0))
	var attic_on := (
		bool(_fire_status.get("attic_fire", false))
		or bool(_fire_status.get("attic_active", false))
		or bool(_fire_status.get("attic_extension", false))
		or bool(_fire_status.get("has_attic_fire", false))
		or float(_fire_status.get("attic_intensity", 0.0)) > 0.05
		or attic_cells > 0
		or attic_hidden > 0
	)
	_attic_badge.visible = attic_on
	if attic_on and _attic_label:
		if attic_hidden > 0:
			_attic_label.text = "! CONCEALED ATTIC FIRE (%d) — PULL CEILING !" % attic_hidden
		else:
			_attic_label.text = "! ATTIC FIRE EXTENSION — PULL CEILING !"


func _update_prompt_layout() -> void:
	# V15 AAA HUD: bottom-left + bottom-center are clean cinema viewport, so the floating
	# interaction prompt is truly centered. Minor clearance reserves the very edges only.
	if _prompt_anchor == null or _prompt_panel == null or _prompt_label == null:
		return
	var vp := get_viewport()
	var vp_w := 1600.0
	if vp != null:
		var vs := vp.get_visible_rect().size
		if vs.x >= 200.0:
			vp_w = vs.x

	var edge_clear := 24.0
	_prompt_anchor.offset_left = edge_clear
	_prompt_anchor.offset_right = -edge_clear
	var max_panel_w := minf(520.0, vp_w - 2.0 * edge_clear)

	var max_label_w := maxf(180.0, max_panel_w - 38.0)
	var font := ThemeDB.fallback_font
	var est_w := float(_context_prompt.length()) * 8.4
	if font != null and not _context_prompt.is_empty():
		est_w = font.get_string_size(_context_prompt, HORIZONTAL_ALIGNMENT_LEFT, -1, 14).x + 24.0
	if est_w > max_label_w:
		_prompt_label.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
		_prompt_label.custom_minimum_size = Vector2(max_label_w, 0.0)
	else:
		_prompt_label.autowrap_mode = TextServer.AUTOWRAP_OFF
		_prompt_label.custom_minimum_size = Vector2.ZERO


func _update_context_prompt() -> void:
	if _prompt_panel == null or _prompt_label == null:
		return
	if _context_prompt.is_empty() or not hud_visible or _modal_open:
		_prompt_panel.visible = false
		return
	_prompt_panel.visible = true
	_update_prompt_layout()
	var wrapped := _prompt_label.autowrap_mode != TextServer.AUTOWRAP_OFF
	var body := ""
	# Highlight leading [KEY] tag in crisp Portland Fire gold!
	if _context_prompt.begins_with("["):
		var close_i := _context_prompt.find("]")
		if close_i > 1 and close_i < 16:
			var key_txt := _context_prompt.substr(0, close_i + 1)
			var rest := _context_prompt.substr(close_i + 1).strip_edges()
			body = "[color=#ffd04d][b]%s[/b][/color]  [color=#f4f8ff][b]%s[/b][/color]" % [key_txt, rest]
	if body.is_empty():
		body = "[color=#f4f8ff][b]%s[/b][/color]" % _context_prompt
	_prompt_label.text = ("[center]%s[/center]" % body) if wrapped else body


func _is_fire_active(st: Dictionary) -> bool:
	if st.is_empty():
		return false
	if st.has("active"):
		return bool(st["active"])
	if float(st.get("intensity", 0.0)) > 0.01:
		return true
	if st.has("knockdown_pct") or st.has("knockdown"):
		return true
	return false


func _extract_knockdown_pct(st: Dictionary) -> float:
	if st.has("knockdown_pct"):
		return clampf(float(st["knockdown_pct"]), 0.0, 100.0)
	if st.has("knockdown"):
		var raw := float(st["knockdown"])
		return clampf(raw * 100.0 if raw <= 1.0 else raw, 0.0, 100.0)
	if st.has("intensity"):
		return clampf((1.0 - float(st["intensity"])) * 100.0, 0.0, 100.0)
	return 0.0


func _vec_to_cardinal(dx: float, dz: float) -> String:
	var deg := fposmod(rad_to_deg(atan2(dx, -dz)), 360.0)
	var dirs := ["N", "NE", "E", "SE", "S", "SW", "W", "NW"]
	return dirs[int(round(deg / 45.0)) % 8]


# =============================================================================
# CUSTOM HIGH-DPI 210x210 ROTATING TACTICAL RADAR RENDERER
# =============================================================================

func _world_to_radar(wx: float, wz: float, cos_h: float, sin_h: float, px_per_m: float) -> Vector2:
	# Heading-up transform for Godot Y-yaw (0=North/-Z, +PI/2=West/-X, -PI/2=East/+X):
	#   right   = (cos_h, -sin_h)
	#   forward = (-sin_h, -cos_h)
	#   screen_x =  dot(d, right)   =  dx * cos_h - dz * sin_h
	#   screen_y = -dot(d, forward) =  dx * sin_h + dz * cos_h
	var dx := wx - _actor_pos.x
	var dz := wz - _actor_pos.z
	return Vector2(
		(dx * cos_h - dz * sin_h) * px_per_m,
		(dx * sin_h + dz * cos_h) * px_per_m
	)


func _clip_segment_to_circle(a: Vector2, b: Vector2, r: float) -> PackedVector2Array:
	var r2 := r * r
	var a_in := a.length_squared() <= r2
	var b_in := b.length_squared() <= r2
	if a_in and b_in:
		return PackedVector2Array([a, b])
	var d := b - a
	var aa := d.length_squared()
	if aa < 1e-6:
		return PackedVector2Array()
	var bb := 2.0 * a.dot(d)
	var cc := a.length_squared() - r2
	var disc := bb * bb - 4.0 * aa * cc
	if disc < 0.0:
		return PackedVector2Array()
	var sq := sqrt(disc)
	var t0 := (-bb - sq) / (2.0 * aa)
	var t1 := (-bb + sq) / (2.0 * aa)
	var lo := maxf(0.0, t0)
	var hi := minf(1.0, t1)
	if lo >= hi:
		return PackedVector2Array()
	return PackedVector2Array([a + d * lo, a + d * hi])


## The parts of a polygon inside a disc of radius r around the origin. Every piece is safe to draw: slivers that
## canvas_item_add_polygon could not triangulate are dropped. Uses pre-baked disc polygons to avoid per-frame allocs.
func _clip_polygon_to_disc(poly: PackedVector2Array, r: float) -> Array[PackedVector2Array]:
	var disc := _disc_poly_2
	if is_equal_approx(r, RADAR_DISC_R - 1.0) and _disc_poly_1.size() == 24:
		disc = _disc_poly_1
	elif not is_equal_approx(r, RADAR_DISC_R - 2.0) or _disc_poly_2.size() != 24:
		disc = PackedVector2Array()
		disc.resize(24)
		for i in range(24):
			disc[i] = Vector2.from_angle(TAU * float(i) / 24.0) * r
	var out: Array[PackedVector2Array] = []
	for p: PackedVector2Array in Geometry2D.intersect_polygons(poly, disc):
		if p.size() >= 3 and Geometry2D.triangulate_polygon(p).size() >= 3:
			out.append(p)
	return out


## Zero-allocation circle-clipped segment draw (replaces per-segment PackedVector2Array allocation in hot loop!).
func _draw_clipped_segment(c: Control, center: Vector2, a: Vector2, b: Vector2, r: float, col: Color, width: float) -> void:
	var r2 := r * r
	var a_sq := a.length_squared()
	var b_sq := b.length_squared()
	if a_sq <= r2 and b_sq <= r2:
		c.draw_line(center + a, center + b, col, width, true)
		return
	var dx := b.x - a.x
	var dy := b.y - a.y
	var aa := dx * dx + dy * dy
	if aa < 1e-6:
		return
	var bb := 2.0 * (a.x * dx + a.y * dy)
	var cc := a_sq - r2
	var disc := bb * bb - 4.0 * aa * cc
	if disc < 0.0:
		return
	var sq := sqrt(disc)
	var inv_2a := 0.5 / aa
	var lo := maxf(0.0, (-bb - sq) * inv_2a)
	var hi := minf(1.0, (-bb + sq) * inv_2a)
	if lo >= hi:
		return
	c.draw_line(
		Vector2(center.x + a.x + dx * lo, center.y + a.y + dy * lo),
		Vector2(center.x + a.x + dx * hi, center.y + a.y + dy * hi),
		col, width, true
	)


func _draw_clipped_polyline(c: Control, center: Vector2, pts: PackedVector2Array, cos_h: float, sin_h: float, px_per_m: float, col: Color, width: float, clip_r: float) -> void:
	if pts.size() < 2:
		return
	var prev := _world_to_radar(pts[0].x, pts[0].y, cos_h, sin_h, px_per_m)
	for i in range(1, pts.size()):
		var cur := _world_to_radar(pts[i].x, pts[i].y, cos_h, sin_h, px_per_m)
		_draw_clipped_segment(c, center, prev, cur, clip_r, col, width)
		prev = cur


func _draw_radar_canvas(c: Control) -> void:
	var center := Vector2(RADAR_HALF, RADAR_HALF)
	var disc_r := RADAR_DISC_R
	var px_per_m := disc_r / zoom_radius_m
	var cos_h := cos(_heading_rad)
	var sin_h := sin(_heading_rad)
	var font := ThemeDB.fallback_font
	var query_rect := Rect2(
		_actor_pos.x - zoom_radius_m - 25.0,
		_actor_pos.z - zoom_radius_m - 25.0,
		(zoom_radius_m + 25.0) * 2.0,
		(zoom_radius_m + 25.0) * 2.0
	)

	# 1. Deep Tactical Backdrop Disc + Subtle Concentric Range Rings
	c.draw_circle(center, disc_r + 2.0, Color(0.02, 0.035, 0.06, 0.96))
	c.draw_circle(center, disc_r, Color(0.045, 0.075, 0.115, 0.96))

	# Subtle emerald park zone tints (Laurelhurst & Mt. Tabor when within range)
	for pz: Rect2 in PARK_ZONES:
		if not pz.intersects(query_rect):
			continue
		_bldg_radar_poly[0] = _world_to_radar(pz.position.x, pz.position.y, cos_h, sin_h, px_per_m)
		_bldg_radar_poly[1] = _world_to_radar(pz.end.x, pz.position.y, cos_h, sin_h, px_per_m)
		_bldg_radar_poly[2] = _world_to_radar(pz.end.x, pz.end.y, cos_h, sin_h, px_per_m)
		_bldg_radar_poly[3] = _world_to_radar(pz.position.x, pz.end.y, cos_h, sin_h, px_per_m)
		for piece: PackedVector2Array in _clip_polygon_to_disc(_bldg_radar_poly, disc_r - 1.0):
			c.draw_colored_polygon(Transform2D(0.0, center) * piece, Color(0.09, 0.25, 0.16, 0.42))

	# Range rings (1/3 & 2/3 zoom) + subtle crosshairs
	c.draw_arc(center, disc_r * 0.333, 0.0, TAU, 48, Color(0.45, 0.65, 0.85, 0.12), 1.0, true)
	c.draw_arc(center, disc_r * 0.666, 0.0, TAU, 64, Color(0.45, 0.65, 0.85, 0.14), 1.0, true)
	c.draw_line(center + Vector2(-disc_r + 4.0, 0.0), center + Vector2(disc_r - 4.0, 0.0), Color(0.55, 0.72, 0.90, 0.08), 1.0)
	c.draw_line(center + Vector2(0.0, -disc_r + 4.0), center + Vector2(0.0, disc_r - 4.0), Color(0.55, 0.72, 0.90, 0.08), 1.0)

	# 2. Subtle BOEC Fire Block Outlines
	for fb: Dictionary in _fire_block_lines:
		if not (fb["rect"] as Rect2).intersects(query_rect):
			continue
		_draw_clipped_polyline(c, center, fb["pts"] as PackedVector2Array, cos_h, sin_h, px_per_m, Color(0.24, 0.42, 0.58, 0.22), 1.0, disc_r - 2.0)

	# 3. Real OSM Street Polylines (tertiary -> secondary arterial -> Chavez Blvd highlighted!)
	for st: Dictionary in _streets:
		if not (st["rect"] as Rect2).intersects(query_rect):
			continue
		var tier := int(st["tier"])
		var pts := st["pts"] as PackedVector2Array
		if tier == 1:
			_draw_clipped_polyline(c, center, pts, cos_h, sin_h, px_per_m, Color(0.42, 0.50, 0.60, 0.72), 2.3, disc_r - 2.0)
		elif tier == 2:
			_draw_clipped_polyline(c, center, pts, cos_h, sin_h, px_per_m, Color(0.02, 0.04, 0.07, 0.80), 6.2, disc_r - 2.0)
			_draw_clipped_polyline(c, center, pts, cos_h, sin_h, px_per_m, Color(0.70, 0.77, 0.86, 0.92), 4.2, disc_r - 2.0)
		else:
			# SE Cesar E. Chavez Blvd — highlighted FMA 09 spine!
			_draw_clipped_polyline(c, center, pts, cos_h, sin_h, px_per_m, Color(0.16, 0.10, 0.03, 0.90), 7.6, disc_r - 2.0)
			_draw_clipped_polyline(c, center, pts, cos_h, sin_h, px_per_m, Color(0.96, 0.77, 0.34, 0.96), 5.0, disc_r - 2.0)

	# 4. Active Dispatch Cyan GPS Route: the live remaining route, explicit route, or call's full path
	if (not _active_call.is_empty()) or (_explicit_gps_route.size() >= 2):
		var rpts := _gps_path
		if rpts.size() < 2 and _explicit_gps_route.size() >= 2:
			rpts = _explicit_gps_route
		if rpts.size() < 2 and not _active_call.is_empty():
			rpts = PackedVector2Array()
			for p: Array in _active_call.get("path", []):
				rpts.append(Vector2(float(p[0]), float(p[1])))
		if rpts.size() >= 2:
			_draw_clipped_polyline(c, center, rpts, cos_h, sin_h, px_per_m, Color(0.10, 0.90, 1.0, 0.28), 6.6, disc_r - 2.0)
			_draw_clipped_polyline(c, center, rpts, cos_h, sin_h, px_per_m, Color(0.24, 0.95, 1.0, 0.94), 2.8, disc_r - 2.0)
			_draw_route_chevrons(c, center, rpts, cos_h, sin_h, px_per_m, disc_r - 6.0)

	# 4A. Active Fire Building Footprint Polygon (crisp structural outline on radar!)
	if _fire_bldg_active and _fire_bldg_xz.size() == 4:
		_draw_fire_building_footprint(c, center, cos_h, sin_h, px_per_m, disc_r - 2.0)

	# 4B. Live 1.5x Structural Collapse Zone Perimeter (when structure is compromised / evacuated)
	if _collapse_zone_active and _collapse_zone_radius_m > 0.0:
		_draw_collapse_zone_perimeter(c, center, cos_h, sin_h, px_per_m, disc_r, font)

	# 4C. Downwind Smoke Drift & Exposure Cone around active structure fire
	var inc_xz_drift := _get_incident_world_xz()
	if inc_xz_drift.x < 1e8 and _is_fire_active(_fire_status) and _wind_speed_mph >= 1.5:
		_draw_downwind_exposure_cone(c, center, inc_xz_drift, cos_h, sin_h, px_per_m, disc_r)

	# 4D. Active Attack & Supply Hose Runs (explicit or live from ModularHoseSystem)
	var hose_runs := _explicit_hose_runs if _hose_runs_override else _live_hose_runs
	if not hose_runs.is_empty():
		_draw_hose_runs(c, center, hose_runs, cos_h, sin_h, px_per_m, disc_r - 2.0)

	# 5. NFPA 291 Color-Coded Portland Water Bureau Fire Hydrants + Glowing Cyan Connected Hydrant / Nearest Intake
	var r2_max := (zoom_radius_m - 3.0) * (zoom_radius_m - 3.0)
	for i in range(_hydrants_xz.size()):
		var h := _hydrants_xz[i]
		var dx := h.x - _actor_pos.x
		var dz := h.y - _actor_pos.z
		if dx * dx + dz * dz > r2_max:
			continue
		var sp := center + _world_to_radar(h.x, h.y, cos_h, sin_h, px_per_m)
		var tier := _hydrants_nfpa_tier[i] if i < _hydrants_nfpa_tier.size() else 2
		var nfpa_col := _nfpa_color_for_tier(tier)
		var is_conn := (_connected_hyd_idx >= 0 and i == _connected_hyd_idx)
		if is_conn:
			var cp_phase := fmod(_pulse_t * 1.8, 1.0)
			var cp_phase2 := fmod(_pulse_t * 1.8 + 0.5, 1.0)
			c.draw_arc(sp, lerpf(5.0, 16.5, cp_phase), 0.0, TAU, 24, Color(NFPA_HYD_CONNECTED_CYAN.r, NFPA_HYD_CONNECTED_CYAN.g, NFPA_HYD_CONNECTED_CYAN.b, (1.0 - cp_phase) * 0.92), 2.0, true)
			c.draw_arc(sp, lerpf(5.0, 16.5, cp_phase2), 0.0, TAU, 24, Color(NFPA_HYD_CONNECTED_CYAN.r, NFPA_HYD_CONNECTED_CYAN.g, NFPA_HYD_CONNECTED_CYAN.b, (1.0 - cp_phase2) * 0.55), 1.4, true)
			c.draw_circle(sp, 5.4, Color(0.10, 0.96, 1.0, 0.42))
			c.draw_circle(sp, 3.8, NFPA_HYD_CONNECTED_CYAN)
			c.draw_circle(sp, 1.7, Color(0.95, 1.0, 1.0, 1.0))
			if font:
				c.draw_string(font, sp + Vector2(6.0, -5.0), "HYD", HORIZONTAL_ALIGNMENT_LEFT, -1, 8, NFPA_HYD_CONNECTED_CYAN)
		elif i == _nearest_hyd_idx:
			# Subtle guide tether line if within 115m for hydrant drill / nearest intake orientation
			if _nearest_hyd_dist_m < 115.0:
				c.draw_line(center, sp, Color(nfpa_col.r, nfpa_col.g, nfpa_col.b, 0.30), 1.2, true)
			var p_phase := fmod(_pulse_t * 1.45, 1.0)
			var ring_r := lerpf(4.2, 13.0, p_phase)
			var ring_a := (1.0 - p_phase) * 0.80
			c.draw_arc(sp, ring_r, 0.0, TAU, 22, Color(nfpa_col.r, nfpa_col.g, nfpa_col.b, ring_a), 1.6, true)
			c.draw_circle(sp, 4.3, Color(0.03, 0.05, 0.08, 0.90))
			c.draw_circle(sp, 3.2, nfpa_col)
			c.draw_circle(sp, 1.2, Color(0.98, 0.99, 1.0, 0.95))
		else:
			c.draw_circle(sp, 3.4, Color(0.03, 0.05, 0.08, 0.82))
			c.draw_circle(sp, 2.35, nfpa_col)
			c.draw_circle(sp, 0.85, Color(1.0, 1.0, 1.0, 0.42))

	# 6. Live AI Traffic Blips
	for tp: Vector3 in _traffic_positions:
		var dx := tp.x - _actor_pos.x
		var dz := tp.z - _actor_pos.z
		if dx * dx + dz * dz > r2_max:
			continue
		var sp := center + _world_to_radar(tp.x, tp.z, cos_h, sin_h, px_per_m)
		c.draw_circle(sp, 3.0, Color(0.03, 0.04, 0.06, 0.80))
		c.draw_circle(sp, 2.1, Color(0.95, 0.86, 0.64, 0.88))

	# 7. Portland Fire Station 9 Maltese Cross / Star Icon at (-10, 0)
	var st9_loc := _world_to_radar(STATION9_POS_XZ.x, STATION9_POS_XZ.y, cos_h, sin_h, px_per_m)
	if st9_loc.length() <= disc_r - 8.0:
		var st9_sp := center + st9_loc
		_draw_station9_maltese_star(c, st9_sp, 8.2)
		if font:
			c.draw_string(font, st9_sp + Vector2(8.0, 11.0), "ST9", HORIZONTAL_ALIGNMENT_LEFT, -1, 9, Color(1.0, 0.86, 0.42, 0.96))
	else:
		var dir_st9 := st9_loc.normalized()
		var rim_p := center + dir_st9 * (disc_r - 5.0)
		c.draw_circle(rim_p, 4.2, Color(0.92, 0.20, 0.16, 0.85))
		c.draw_circle(rim_p, 2.0, Color(1.0, 0.86, 0.36, 0.95))

	# 8. Engine 9 Crimson Apparatus Marker (distinct engine hull + red/white strobe pips)
	var e9_loc := _world_to_radar(_engine9_pos.x, _engine9_pos.z, cos_h, sin_h, px_per_m)
	if e9_loc.length() <= disc_r - 5.0:
		var e9_sp := center + e9_loc
		var e9_box := Rect2(e9_sp.x - 5.6, e9_sp.y - 4.4, 11.2, 8.8)
		c.draw_rect(e9_box.grow(1.2), Color(0.04, 0.05, 0.08, 0.92), true)
		c.draw_rect(e9_box, Color(0.96, 0.16, 0.14, 1.0), true)
		c.draw_rect(e9_box, Color(1.0, 0.82, 0.36, 0.85), false, 1.0)
		# Alternating red/white strobe glint on Engine 9 lightbar
		var strobe_side := 1.0 if sin(_pulse_t * 14.0) >= 0.0 else -1.0
		c.draw_circle(e9_sp + Vector2(strobe_side * 2.6, -1.6), 1.5, Color(1.0, 0.98, 0.94, 0.98))
		if font:
			c.draw_string(font, e9_sp + Vector2(-14.0, -7.0), "E9", HORIZONTAL_ALIGNMENT_LEFT, -1, 9, Color(1.0, 0.54, 0.48, 0.98))
	else:
		var e9_rim := center + e9_loc.normalized() * (disc_r - 5.0)
		c.draw_circle(e9_rim, 4.2, Color(0.98, 0.18, 0.16, 0.92))

	# 8B. Multi-Agency Mutual-Aid Icons: Truck 19 (amber), Battalion 4 / C4 (white), AMR Medic 309 (blue/white), PPB, E2
	var active_units: Array = _unit_markers if _unit_markers_explicit else _auto_unit_markers
	for u: Dictionary in active_units:
		if not (u.get("pos") is Vector3):
			continue
		_draw_agency_unit_marker(c, center, u, cos_h, sin_h, px_per_m, disc_r, font)

	# 9. Active BOEC Fire / MVC Incident Pulsing Beacon (or Rim Arrow + Distance if > 220m!)
	var inc_xz := _get_incident_world_xz()
	if inc_xz.x < 1e8:
		var inc_loc := _world_to_radar(inc_xz.x, inc_xz.y, cos_h, sin_h, px_per_m)
		var inc_dist_m := Vector2(inc_xz.x - _actor_pos.x, inc_xz.y - _actor_pos.z).length()
		var pulse_wave := fmod(_pulse_t * 1.9, 1.0)
		var pulse_glow := 0.65 + 0.35 * sin(_pulse_t * 7.5)
		if inc_loc.length() <= disc_r - 7.0:
			var isp := center + inc_loc
			c.draw_arc(isp, lerpf(6.0, 18.0, pulse_wave), 0.0, TAU, 26, Color(1.0, 0.34, 0.10, (1.0 - pulse_wave) * 0.92), 2.2, true)
			c.draw_circle(isp, 7.2, Color(1.0, 0.24, 0.08, 0.42 * pulse_glow))
			c.draw_circle(isp, 4.8, Color(1.0, 0.26, 0.06, 1.0))
			c.draw_circle(isp, 2.2, Color(1.0, 0.88, 0.35, 1.0))
		else:
			# Pinned pulsing orange-red directional arrow at the radar rim + distance label!
			var dir := inc_loc.normalized()
			var perp := Vector2(-dir.y, dir.x)
			var tip := center + dir * (disc_r - 1.5)
			var base_c := center + dir * (disc_r - 13.5)
			_tri_buf[0] = tip + dir * 1.4
			_tri_buf[1] = base_c + perp * 7.8 - dir * 1.0
			_tri_buf[2] = base_c - perp * 7.8 - dir * 1.0
			c.draw_colored_polygon(_tri_buf, Color(0.05, 0.02, 0.02, 0.90))
			_tri_buf[0] = tip
			_tri_buf[1] = base_c + perp * 6.5
			_tri_buf[2] = base_c - perp * 6.5
			c.draw_colored_polygon(_tri_buf, Color(1.0, lerpf(0.24, 0.48, pulse_glow), 0.08, 1.0))
			c.draw_arc(tip - dir * 5.0, lerpf(5.0, 13.0, pulse_wave), 0.0, TAU, 18, Color(1.0, 0.36, 0.10, (1.0 - pulse_wave) * 0.85), 1.6, true)

			var dist_s := ("%.1fkm" % (inc_dist_m / 1000.0)) if inc_dist_m >= 1000.0 else ("%dm" % int(round(inc_dist_m)))
			var lbl_p := center + dir * (disc_r - 27.0)
			if font:
				var tw := font.get_string_size(dist_s, HORIZONTAL_ALIGNMENT_LEFT, -1, 10).x
				var pill := Rect2(lbl_p.x - tw * 0.5 - 4.0, lbl_p.y - 7.0, tw + 8.0, 14.0)
				c.draw_rect(pill, Color(0.16, 0.04, 0.03, 0.90), true)
				c.draw_rect(pill, Color(1.0, 0.38, 0.16, 0.80), false, 1.0)
				c.draw_string(font, Vector2(lbl_p.x - tw * 0.5, lbl_p.y + 3.5), dist_s, HORIZONTAL_ALIGNMENT_LEFT, -1, 10, Color(1.0, 0.90, 0.55, 1.0))

	# 9B. V13-B5 Tactical Markers (Located Victims, EMS Triage Zone, PPV Fan, 2nd-Alarm Backup Units)
	if not _tactical_markers.is_empty():
		_draw_tactical_markers(c, center, cos_h, sin_h, px_per_m, disc_r, font)

	# 10. Player Forward FOV Wedge + Center Arrow Chevron (pre-allocated zero-alloc polygons!)
	c.draw_colored_polygon(_fov_poly, Color(0.75, 0.92, 1.0, 0.11))
	c.draw_colored_polygon(_chev_out_poly, Color(0.03, 0.05, 0.08, 0.95))
	c.draw_colored_polygon(_chev_in_poly, Color(0.96, 0.99, 1.0, 1.0))

	# 11. Outer Tactical Bezel Rings + Rotating North Badge
	c.draw_arc(center, disc_r + 1.0, 0.0, TAU, 96, Color(0.16, 0.22, 0.30, 0.95), 3.0, true)
	c.draw_arc(center, disc_r + 3.0, 0.0, TAU, 96, Color(0.95, 0.28, 0.22, 0.58), 1.4, true)
	# Top heading notch
	c.draw_line(center + Vector2(0.0, -disc_r - 4.0), center + Vector2(0.0, -disc_r + 3.0), Color(1.0, 0.84, 0.34, 0.95), 2.2, true)

	# Rotating N/E/S/W compass pips (North = world (0, -1) -> radar (sin_h, -cos_h), zero alloc)
	var north_dir := Vector2(sin_h, -cos_h)
	var pos_n := center + north_dir * (disc_r + 1.0)
	c.draw_circle(pos_n, 8.2, Color(0.86, 0.16, 0.14, 0.98))
	c.draw_arc(pos_n, 8.2, 0.0, TAU, 20, Color(1.0, 0.86, 0.38, 0.92), 1.2, true)
	if font:
		c.draw_string(font, pos_n + Vector2(-3.8, 3.8), "N", HORIZONTAL_ALIGNMENT_LEFT, -1, 10, Color(1.0, 1.0, 1.0, 1.0))
	var pos_e := center + Vector2(-north_dir.y, north_dir.x) * (disc_r + 1.0)
	var pos_s := center - north_dir * (disc_r + 1.0)
	var pos_w := center + Vector2(north_dir.y, -north_dir.x) * (disc_r + 1.0)
	c.draw_circle(pos_e, 5.5, Color(0.06, 0.10, 0.15, 0.92))
	c.draw_circle(pos_s, 5.5, Color(0.06, 0.10, 0.15, 0.92))
	c.draw_circle(pos_w, 5.5, Color(0.06, 0.10, 0.15, 0.92))
	if font:
		var ccol := Color(0.75, 0.84, 0.94, 0.88)
		c.draw_string(font, pos_e + Vector2(-3.2, 3.2), "E", HORIZONTAL_ALIGNMENT_LEFT, -1, 8, ccol)
		c.draw_string(font, pos_s + Vector2(-3.2, 3.2), "S", HORIZONTAL_ALIGNMENT_LEFT, -1, 8, ccol)
		c.draw_string(font, pos_w + Vector2(-3.2, 3.2), "W", HORIZONTAL_ALIGNMENT_LEFT, -1, 8, ccol)

	# Corner micro-tags: "FMA 09", zoom scale "220m" & Live Wind Direction Arrow (smoke drift)
	if font:
		c.draw_string(font, Vector2(4.0, 12.0), "FMA 09", HORIZONTAL_ALIGNMENT_LEFT, -1, 9, Color(1.0, 0.45, 0.36, 0.92))
		c.draw_string(font, Vector2(RADAR_SIZE - 33.0, RADAR_SIZE - 3.0), "%dm" % int(round(zoom_radius_m)), HORIZONTAL_ALIGNMENT_LEFT, -1, 9, Color(0.68, 0.80, 0.92, 0.85))
	_draw_wind_corner_indicator(c, cos_h, sin_h, font)


func _draw_fire_building_footprint(c: Control, center: Vector2, cos_h: float, sin_h: float, px_per_m: float, clip_r: float) -> void:
	for i in range(4):
		_bldg_radar_poly[i] = _world_to_radar(_fire_bldg_xz[i].x, _fire_bldg_xz[i].y, cos_h, sin_h, px_per_m)
	var pulse := 0.72 + 0.28 * sin(_pulse_t * 6.5)
	var fill_col := Color(1.0, 0.22, 0.08, 0.36 * pulse) if _fire_bldg_flashover else Color(1.0, 0.40, 0.12, 0.28 * pulse)
	var edge_col := Color(1.0, 0.30, 0.14, 0.96) if _fire_bldg_flashover else Color(1.0, 0.72, 0.22, 0.92)
	for piece: PackedVector2Array in _clip_polygon_to_disc(_bldg_radar_poly, clip_r):
		c.draw_colored_polygon(Transform2D(0.0, center) * piece, fill_col)
	for i in range(4):
		_draw_clipped_segment(c, center, _bldg_radar_poly[i], _bldg_radar_poly[(i + 1) % 4], clip_r, edge_col, 1.8)


func _wind_drift_radar_dir(cos_h: float, sin_h: float) -> Vector2:
	# Meteorological wind_dir_deg = direction wind blows FROM (0=N, 90=E, 180=S, 270=W).
	# Smoke drifts downwind toward wind_dir_deg + 180° in Godot XZ (+X=East, -Z=North).
	var blow_rad := deg_to_rad(_wind_dir_deg + 180.0)
	var wx := sin(blow_rad)
	var wz := -cos(blow_rad)
	var rv := Vector2(wx * cos_h - wz * sin_h, wx * sin_h + wz * cos_h)
	return rv.normalized() if rv.length_squared() > 1e-6 else Vector2.UP


func _draw_wind_corner_indicator(c: Control, cos_h: float, sin_h: float, font: Font) -> void:
	var w_center := Vector2(16.0, RADAR_SIZE - 16.0)
	var r := 12.0
	var drift_dir := _wind_drift_radar_dir(cos_h, sin_h)
	c.draw_circle(w_center, r + 1.0, Color(0.03, 0.05, 0.08, 0.92))
	c.draw_arc(w_center, r, 0.0, TAU, 24, Color(0.32, 0.88, 1.0, 0.45), 1.1, true)
	var tail := w_center - drift_dir * 7.0
	var tip := w_center + drift_dir * 7.5
	var neck := tip - drift_dir * 4.4
	var side := drift_dir.orthogonal() * 3.4
	var arrow_col := Color(0.42, 0.94, 1.0, 0.96) if _wind_speed_mph < 12.0 else Color(1.0, 0.76, 0.30, 0.98)
	c.draw_line(tail, neck, arrow_col, 1.9, true)
	# Crisp wind tail barb
	c.draw_line(tail, tail + side * 0.75 + drift_dir * 2.0, arrow_col, 1.2, true)
	_tri_buf[0] = tip
	_tri_buf[1] = neck + side
	_tri_buf[2] = neck - side
	c.draw_colored_polygon(_tri_buf, arrow_col)
	if font:
		var spd_i := int(round(_wind_speed_mph))
		c.draw_string(font, Vector2(31.0, RADAR_SIZE - 3.0), "W %dmph" % spd_i, HORIZONTAL_ALIGNMENT_LEFT, -1, 8, Color(0.68, 0.88, 0.96, 0.88))


func _draw_downwind_exposure_cone(c: Control, center: Vector2, fire_xz: Vector2, cos_h: float, sin_h: float, px_per_m: float, disc_r: float) -> void:
	var floc := _world_to_radar(fire_xz.x, fire_xz.y, cos_h, sin_h, px_per_m)
	if floc.length() > disc_r + 24.0:
		return
	var drift_dir := _wind_drift_radar_dir(cos_h, sin_h)
	var cone_len_m := clampf(22.0 + _wind_speed_mph * 2.8, 22.0, 72.0)
	var cone_len_px := cone_len_m * px_per_m
	var half_spread := deg_to_rad(22.0)
	var base_ang := drift_dir.angle()
	_cone_poly[0] = floc
	for k in range(7):
		var a := base_ang - half_spread + (2.0 * half_spread) * (float(k) / 6.0)
		_cone_poly[k + 1] = floc + Vector2(cos(a), sin(a)) * cone_len_px
	for piece: PackedVector2Array in _clip_polygon_to_disc(_cone_poly, disc_r - 2.0):
		c.draw_colored_polygon(Transform2D(0.0, center) * piece, Color(0.86, 0.60, 0.28, 0.14))
	# Two subtle downwind exposure warning arcs showing smoke drift path
	for frac: float in [0.55, 0.92]:
		var arc_r := cone_len_px * frac
		var segs := 6
		var prev := floc + Vector2(cos(base_ang - half_spread), sin(base_ang - half_spread)) * arc_r
		for k in range(1, segs + 1):
			var a := base_ang - half_spread + (2.0 * half_spread) * (float(k) / float(segs))
			var cur := floc + Vector2(cos(a), sin(a)) * arc_r
			_draw_clipped_segment(c, center, prev, cur, disc_r - 2.0, Color(1.0, 0.72, 0.28, 0.34), 1.1)
			prev = cur


func _draw_collapse_zone_perimeter(c: Control, center: Vector2, cos_h: float, sin_h: float, px_per_m: float, disc_r: float, font: Font) -> void:
	var cloc := _world_to_radar(_collapse_zone_center.x, _collapse_zone_center.z, cos_h, sin_h, px_per_m)
	var rad_px := _collapse_zone_radius_m * px_per_m
	if cloc.length() - rad_px > disc_r:
		return
	var is_crit := (_collapse_zone_severity in ["critical", "crimson", "evacuate", "collapse", "imminent", "high"])
	var pulse := 0.68 + 0.32 * sin(_pulse_t * (8.5 if is_crit else 4.0))
	var base_col := COLLAPSE_CRIMSON if is_crit else COLLAPSE_AMBER

	# Subtle hazard wash clipped cleanly inside the radar disc (reuses pre-allocated _collapse_poly!)
	var n_poly := 28
	for i in range(n_poly):
		var a := TAU * float(i) / float(n_poly)
		_collapse_poly[i] = cloc + Vector2(cos(a), sin(a)) * rad_px
	var fill_a := (0.16 * pulse) if is_crit else 0.11
	for piece: PackedVector2Array in _clip_polygon_to_disc(_collapse_poly, disc_r - 2.0):
		c.draw_colored_polygon(Transform2D(0.0, center) * piece, Color(base_col.r, base_col.g, base_col.b, fill_a))

	# Crisp dashed perimeter ring clipped cleanly to the radar disc (zero allocation!)
	var dash_count := clampi(int(round(rad_px * 0.65)), 12, 32)
	var spin_off := _pulse_t * (0.45 if is_crit else 0.20)
	var ring_col := Color(base_col.r, base_col.g, base_col.b, lerpf(0.72, 1.0, pulse))
	var dash_w := 2.2 if is_crit else 1.8
	for i in range(dash_count):
		var a0 := spin_off + TAU * float(i) / float(dash_count)
		var a1 := a0 + (TAU / float(dash_count)) * 0.56
		var p0 := cloc + Vector2(cos(a0), sin(a0)) * rad_px
		var p1 := cloc + Vector2(cos(a1), sin(a1)) * rad_px
		_draw_clipped_segment(c, center, p0, p1, disc_r - 2.0, ring_col, dash_w)

	# Compact "1.5× COLLAPSE ZONE" safety badge clamped cleanly inside the disc
	if font:
		var tag := "1.5× COLLAPSE ZONE"
		var tw := font.get_string_size(tag, HORIZONTAL_ALIGNMENT_LEFT, -1, 8).x
		var badge_loc := cloc + Vector2(0.0, -rad_px - 7.0)
		var max_r := maxf(10.0, disc_r - tw * 0.5 - 8.0)
		if badge_loc.length() > max_r:
			badge_loc = badge_loc.normalized() * max_r
		var bp := center + badge_loc
		var pill := Rect2(bp.x - tw * 0.5 - 4.0, bp.y - 6.0, tw + 8.0, 12.0)
		c.draw_rect(pill, Color(0.14, 0.03, 0.03, 0.90) if is_crit else Color(0.14, 0.09, 0.02, 0.88), true)
		c.draw_rect(pill, ring_col, false, 1.0)
		c.draw_string(font, Vector2(bp.x - tw * 0.5, bp.y + 3.0), tag, HORIZONTAL_ALIGNMENT_LEFT, -1, 8, Color(1.0, 0.92, 0.72, 1.0))


func _draw_hose_runs(c: Control, center: Vector2, runs: Array[Dictionary], cos_h: float, sin_h: float, px_per_m: float, clip_r: float) -> void:
	for run in runs:
		var pts: PackedVector2Array = run["pts"]
		if pts.size() < 2:
			continue
		var is_supply := str(run.get("kind", "attack")) == "supply"
		var flowing := bool(run.get("flowing", false))
		var col := (HOSE_SUPPLY_FLOW_COL if flowing else HOSE_SUPPLY_COL) if is_supply else HOSE_ATTACK_COL
		var width := 2.6 if is_supply else 2.0
		_draw_clipped_polyline(c, center, pts, cos_h, sin_h, px_per_m, Color(0.02, 0.03, 0.05, 0.82), width + 1.8, clip_r)
		_draw_clipped_polyline(c, center, pts, cos_h, sin_h, px_per_m, col, width, clip_r)
		if flowing:
			var pulse_a := 0.45 + 0.45 * sin(_pulse_t * 10.0)
			_draw_clipped_polyline(c, center, pts, cos_h, sin_h, px_per_m, Color(0.85, 1.0, 1.0, pulse_a), 1.0, clip_r)


func _draw_agency_unit_marker(c: Control, center: Vector2, u: Dictionary, cos_h: float, sin_h: float, px_per_m: float, disc_r: float, font: Font) -> void:
	var upos: Vector3 = u["pos"]
	var uid := str(u.get("id", "")).strip_edges().to_upper()
	var lbl := str(u.get("label", uid))
	var kind := _classify_agency_unit(uid, lbl)
	var default_col: Color = AGENCY_COLORS.get(uid, AGENCY_COLORS.get(kind, Color.WHITE))
	var ucol: Color = u.get("color", default_col)
	var uloc := _world_to_radar(upos.x, upos.z, cos_h, sin_h, px_per_m)
	if uloc.length() > disc_r - 5.0:
		var rim_p := center + uloc.normalized() * (disc_r - 5.0)
		c.draw_circle(rim_p, 4.4, Color(0.04, 0.05, 0.08, 0.90))
		c.draw_circle(rim_p, 3.2, ucol)
		return
	var usp := center + uloc
	var strobe_on := sin(_pulse_t * 14.0 + usp.x * 0.25) >= 0.0

	match kind:
		"C4":
			# Battalion Chief 4 / C4: crisp white command diamond/star with gold command rim
			var r_out := 6.6
			var r_in := 5.0
			_quad_buf[0] = usp + Vector2(0.0, -r_out)
			_quad_buf[1] = usp + Vector2(r_out, 0.0)
			_quad_buf[2] = usp + Vector2(0.0, r_out)
			_quad_buf[3] = usp + Vector2(-r_out, 0.0)
			c.draw_colored_polygon(_quad_buf, Color(0.04, 0.05, 0.08, 0.94))
			_quad_buf[0] = usp + Vector2(0.0, -r_in)
			_quad_buf[1] = usp + Vector2(r_in, 0.0)
			_quad_buf[2] = usp + Vector2(0.0, r_in)
			_quad_buf[3] = usp + Vector2(-r_in, 0.0)
			c.draw_colored_polygon(_quad_buf, Color(0.97, 0.98, 1.00, 1.0))
			_poly5_buf[0] = _quad_buf[0]
			_poly5_buf[1] = _quad_buf[1]
			_poly5_buf[2] = _quad_buf[2]
			_poly5_buf[3] = _quad_buf[3]
			_poly5_buf[4] = _quad_buf[0]
			c.draw_polyline(_poly5_buf, Color(1.0, 0.82, 0.32, 0.95), 1.1, true)
			if strobe_on:
				c.draw_circle(usp, 1.5, Color(1.0, 0.26, 0.22, 0.95))
			if font:
				c.draw_string(font, usp + Vector2(7.5, 3.5), lbl if not lbl.is_empty() else "B4", HORIZONTAL_ALIGNMENT_LEFT, -1, 9, Color(0.98, 0.99, 1.0, 0.98))

		"TRUCK":
			# Aerial Ladder Truck (Truck 19 / T19): crisp amber elongated apparatus hull with white ladder rungs
			var tbox := Rect2(usp.x - 6.0, usp.y - 3.8, 12.0, 7.6)
			c.draw_rect(tbox.grow(1.1), Color(0.04, 0.05, 0.08, 0.92), true)
			c.draw_rect(tbox, Color(1.0, 0.72, 0.18, 1.0), true)
			c.draw_line(usp + Vector2(-3.8, -1.3), usp + Vector2(3.8, -1.3), Color(1.0, 0.97, 0.88, 0.90), 1.0)
			c.draw_line(usp + Vector2(-3.8, 1.3), usp + Vector2(3.8, 1.3), Color(1.0, 0.97, 0.88, 0.90), 1.0)
			for rx: float in [-2.0, 0.0, 2.0]:
				c.draw_line(usp + Vector2(rx, -1.3), usp + Vector2(rx, 1.3), Color(1.0, 0.97, 0.88, 0.90), 1.0)
			if font:
				c.draw_string(font, usp + Vector2(7.5, 3.5), lbl if not lbl.is_empty() else "T19", HORIZONTAL_ALIGNMENT_LEFT, -1, 9, Color(1.0, 0.82, 0.36, 0.98))

		"AMR":
			# AMR Medic 309: crisp blue & white ambulance box with medical cross
			var abox := Rect2(usp.x - 5.2, usp.y - 4.4, 10.4, 8.8)
			c.draw_rect(abox.grow(1.1), Color(0.04, 0.05, 0.08, 0.92), true)
			c.draw_rect(abox, Color(0.95, 0.97, 1.0, 1.0), true)
			c.draw_rect(abox, Color(0.22, 0.58, 1.0, 0.98), false, 1.4)
			c.draw_rect(Rect2(usp.x - 1.0, usp.y - 2.8, 2.0, 5.6), Color(0.18, 0.52, 0.98, 1.0), true)
			c.draw_rect(Rect2(usp.x - 2.8, usp.y - 1.0, 5.6, 2.0), Color(0.18, 0.52, 0.98, 1.0), true)
			if font:
				c.draw_string(font, usp + Vector2(7.2, 3.5), lbl if not lbl.is_empty() else "AMR", HORIZONTAL_ALIGNMENT_LEFT, -1, 9, Color(0.72, 0.88, 1.0, 0.98))

		_:
			# PPB / Backup Engines / Generic Units
			c.draw_circle(usp, 5.6, Color(0.04, 0.05, 0.08, 0.90))
			c.draw_circle(usp, 4.2, ucol)
			if strobe_on:
				c.draw_circle(usp, 1.7, Color.WHITE)
			if font:
				c.draw_string(font, usp + Vector2(7.0, 3.5), lbl, HORIZONTAL_ALIGNMENT_LEFT, -1, 9, ucol.lightened(0.25))


static func _classify_agency_unit(uid: String, lbl: String) -> String:
	var s := (uid + " " + lbl).to_upper()
	if uid in ["C4", "B4", "BC4"] or "CHIEF" in s or "BATT" in s or "BC4" in s or "B4" in s:
		return "C4"
	if "TRUCK" in s or "LADDER" in s or "TRK" in s or uid in ["T19", "L19", "T1", "T9", "T25", "L1", "L9"]:
		return "TRUCK"
	if "AMR" in s or "MEDIC" in s or "M309" in s or "AMB" in s:
		return "AMR"
	if "PPB" in s or "POLICE" in s:
		return "PPB"
	return uid


## Small direction ticks that travel along the route toward the incident.
func _draw_route_chevrons(c: Control, center: Vector2, pts: PackedVector2Array, cos_h: float, sin_h: float, px_per_m: float, clip_r: float) -> void:
	const SPACING := 17.0
	var next_at := 9.0 + fmod(_pulse_t * 14.0, SPACING)
	var travelled := 0.0
	var prev := _world_to_radar(pts[0].x, pts[0].y, cos_h, sin_h, px_per_m)
	for i in range(1, pts.size()):
		var cur := _world_to_radar(pts[i].x, pts[i].y, cos_h, sin_h, px_per_m)
		var seg := prev.distance_to(cur)
		if seg > 0.01:
			var dir := (cur - prev) / seg
			while next_at <= travelled + seg:
				var at := prev + dir * (next_at - travelled)
				if at.length() < clip_r:
					var tail := -dir * 3.6
					var side := dir.orthogonal() * 3.4
					_tri_buf[0] = center + at + tail + side
					_tri_buf[1] = center + at
					_tri_buf[2] = center + at + tail - side
					c.draw_polyline(_tri_buf, Color(0.94, 1.0, 1.0, 0.95), 1.7, true)
				next_at += SPACING
			travelled += seg
		prev = cur


func _draw_station9_maltese_star(c: Control, pos: Vector2, rad: float) -> void:
	# Crisp dark backing + 8-point Portland Fire red/gold Maltese Cross star (reuses pre-allocated _star_pts!)
	c.draw_circle(pos, rad + 1.8, Color(0.04, 0.05, 0.08, 0.92))
	if _star_pts.size() != 16:
		_star_pts.resize(16)
	for i in range(16):
		var a := float(i) * TAU / 16.0 - PI * 0.5
		var rr := rad if (i % 2 == 0) else (rad * 0.46)
		_star_pts[i] = pos + Vector2(cos(a), sin(a)) * rr
	c.draw_colored_polygon(_star_pts, Color(0.95, 0.20, 0.16, 1.0))
	c.draw_circle(pos, rad * 0.34, Color(1.0, 0.84, 0.30, 1.0))


func _draw_tactical_markers(c: Control, center: Vector2, cos_h: float, sin_h: float, px_per_m: float, disc_r: float, font: Font) -> void:
	for m in _tactical_markers:
		var mpos: Vector3 = m["pos"]
		var kind: String = m["kind"]
		var lbl: String = m.get("label", "")
		var mloc := _world_to_radar(mpos.x, mpos.z, cos_h, sin_h, px_per_m)
		var in_disc := mloc.length() <= disc_r - 6.0
		var sp := center + (mloc if in_disc else mloc.normalized() * (disc_r - 5.5))

		match kind:
			"victim":
				# Pulsing amber diamond for located victims
				var p_wave := fmod(_pulse_t * 1.65 + (mpos.x + mpos.z) * 0.02, 1.0)
				var glow := 0.72 + 0.28 * sin(_pulse_t * 7.0)
				if in_disc:
					c.draw_arc(sp, lerpf(5.0, 13.5, p_wave), 0.0, TAU, 22, Color(1.0, 0.76, 0.20, (1.0 - p_wave) * 0.88), 1.7, true)
				var r_out := 6.6 if in_disc else 4.8
				var r_in := 5.0 if in_disc else 3.5
				_quad_buf[0] = sp + Vector2(0.0, -r_out)
				_quad_buf[1] = sp + Vector2(r_out, 0.0)
				_quad_buf[2] = sp + Vector2(0.0, r_out)
				_quad_buf[3] = sp + Vector2(-r_out, 0.0)
				c.draw_colored_polygon(_quad_buf, Color(0.04, 0.04, 0.06, 0.92))
				_quad_buf[0] = sp + Vector2(0.0, -r_in)
				_quad_buf[1] = sp + Vector2(r_in, 0.0)
				_quad_buf[2] = sp + Vector2(0.0, r_in)
				_quad_buf[3] = sp + Vector2(-r_in, 0.0)
				c.draw_colored_polygon(_quad_buf, Color(1.0, lerpf(0.68, 0.86, glow), 0.16, 1.0))
				c.draw_circle(sp, 1.6 if in_disc else 1.1, Color(1.0, 0.97, 0.78, 1.0))
				if in_disc and font != null:
					var tag := lbl if not lbl.is_empty() else "VIC"
					c.draw_string(font, sp + Vector2(7.0, 3.2), tag, HORIZONTAL_ALIGNMENT_LEFT, -1, 8, Color(1.0, 0.84, 0.36, 0.96))

			"triage":
				# Emerald cross for EMS Triage Zone
				var r_bg := 6.6 if in_disc else 4.8
				c.draw_circle(sp, r_bg, Color(0.03, 0.07, 0.05, 0.92))
				c.draw_arc(sp, r_bg - 0.5, 0.0, TAU, 20, Color(0.26, 0.95, 0.58, 0.72), 1.2, true)
				var arm := 4.0 if in_disc else 2.8
				var half_w := 1.45 if in_disc else 1.05
				var em_col := Color(0.28, 0.96, 0.60, 1.0)
				c.draw_rect(Rect2(sp.x - half_w, sp.y - arm, half_w * 2.0, arm * 2.0), em_col, true)
				c.draw_rect(Rect2(sp.x - arm, sp.y - half_w, arm * 2.0, half_w * 2.0), em_col, true)
				if in_disc and font != null:
					var tag := lbl if not lbl.is_empty() else "EMS"
					c.draw_string(font, sp + Vector2(7.5, 3.2), tag, HORIZONTAL_ALIGNMENT_LEFT, -1, 8, Color(0.42, 0.98, 0.68, 0.96))

			"ppv":
				# Cyan fan dot + subtle spinning airflow arcs for PPV blower
				var spin := _pulse_t * 5.2
				if in_disc:
					c.draw_arc(sp, 6.8, spin, spin + 1.2, 10, Color(0.22, 0.94, 1.0, 0.65), 1.4, true)
					c.draw_arc(sp, 6.8, spin + PI, spin + PI + 1.2, 10, Color(0.22, 0.94, 1.0, 0.65), 1.4, true)
				c.draw_circle(sp, 4.8 if in_disc else 3.8, Color(0.03, 0.06, 0.09, 0.92))
				c.draw_circle(sp, 3.4 if in_disc else 2.6, Color(0.20, 0.94, 1.0, 1.0))
				if in_disc:
					for k in range(3):
						var ba := spin + float(k) * (TAU / 3.0)
						c.draw_line(sp, sp + Vector2(cos(ba), sin(ba)) * 3.0, Color(0.90, 1.0, 1.0, 0.92), 1.1, true)
					if font != null:
						var tag := lbl if not lbl.is_empty() else "PPV"
						c.draw_string(font, sp + Vector2(7.5, 3.2), tag, HORIZONTAL_ALIGNMENT_LEFT, -1, 8, Color(0.44, 0.96, 1.0, 0.96))

			"backup":
				# Blue/red alternating strobe triangle for 2nd-Alarm units
				var red_phase := sin(_pulse_t * 11.0 + (mpos.x + mpos.z) * 0.04) >= 0.0
				var main_col := Color(0.98, 0.22, 0.20, 1.0) if red_phase else Color(0.22, 0.58, 1.0, 1.0)
				var pip_col := Color(0.26, 0.68, 1.0, 1.0) if red_phase else Color(1.0, 0.30, 0.24, 1.0)
				var sz := 6.6 if in_disc else 4.8
				_tri_buf[0] = sp + Vector2(0.0, -sz - 1.4)
				_tri_buf[1] = sp + Vector2(sz + 1.1, sz * 0.85 + 1.0)
				_tri_buf[2] = sp + Vector2(-sz - 1.1, sz * 0.85 + 1.0)
				c.draw_colored_polygon(_tri_buf, Color(0.04, 0.05, 0.08, 0.94))
				_tri_buf[0] = sp + Vector2(0.0, -sz)
				_tri_buf[1] = sp + Vector2(sz * 0.88, sz * 0.78)
				_tri_buf[2] = sp + Vector2(-sz * 0.88, sz * 0.78)
				c.draw_colored_polygon(_tri_buf, main_col)
				c.draw_circle(sp + Vector2(0.0, -sz * 0.35), 1.7 if in_disc else 1.2, pip_col)
				if in_disc and font != null:
					var tag := lbl if not lbl.is_empty() else "2ND"
					c.draw_string(font, sp + Vector2(7.5, 3.2), tag, HORIZONTAL_ALIGNMENT_LEFT, -1, 8, Color(0.86, 0.92, 1.0, 0.96))


func _get_incident_world_xz() -> Vector2:
	if not _active_call.is_empty():
		if _active_call.has("x") and _active_call.has("z"):
			return Vector2(float(_active_call["x"]), float(_active_call["z"]))
		if _active_call.has("pos") and _active_call["pos"] is Vector3:
			var p: Vector3 = _active_call["pos"]
			return Vector2(p.x, p.z)
	if _is_fire_active(_fire_status):
		if _fire_status.has("pos") and _fire_status["pos"] is Vector3:
			var fp: Vector3 = _fire_status["pos"]
			return Vector2(fp.x, fp.z)
		if _fire_status.has("x") and _fire_status.has("z"):
			return Vector2(float(_fire_status["x"]), float(_fire_status["z"]))
	return Vector2(1e9, 1e9)


func _draw_tool_icon(c: Control) -> void:
	var nm := _equipped_tool_name.to_lower()
	var s := c.size
	var mid := s * 0.5
	if "pike" in nm or "hook" in nm:
		# 6-ft Fiberglass Pike Pole (yellow shaft + steel pike hook!)
		c.draw_line(Vector2(5, s.y - 5), Vector2(s.x - 7, 7), Color(1.0, 0.82, 0.22), 3.0, true)
		c.draw_line(Vector2(s.x - 9, 9), Vector2(s.x - 4, 4), Color(0.88, 0.92, 0.98), 2.8, true)
		c.draw_line(Vector2(s.x - 8, 8), Vector2(s.x - 4, 13), Color(0.88, 0.92, 0.98), 2.5, true)
	elif "hose" in nm or "nozzle" in nm or "line" in nm:
		# 1.75" Attack Hose + Brass Fog Nozzle
		c.draw_arc(Vector2(11, 19), 7.0, 0.2, PI * 1.45, 20, Color(0.96, 0.28, 0.22), 3.2, true)
		c.draw_line(Vector2(14, 13), Vector2(24, 9), Color(0.98, 0.80, 0.26), 4.0, true)
		c.draw_line(Vector2(24, 9), Vector2(28, 7), Color(0.32, 0.92, 1.0, 0.9), 2.2, true)
		c.draw_line(Vector2(24, 9), Vector2(28, 12), Color(0.32, 0.92, 1.0, 0.7), 1.8, true)
	elif "axe" in nm or "hal" in nm or "iron" in nm:
		# Fire Axe / Halligan Irons
		c.draw_line(Vector2(6, s.y - 5), Vector2(s.x - 8, 8), Color(0.92, 0.72, 0.36), 3.0, true)
		var head := PackedVector2Array([Vector2(16, 6), Vector2(26, 4), Vector2(25, 14), Vector2(18, 12)])
		c.draw_colored_polygon(head, Color(0.94, 0.22, 0.18))
		c.draw_line(Vector2(25, 4), Vector2(25, 14), Color(0.92, 0.96, 1.0), 1.8, true)
	elif "tic" in nm or "thermal" in nm or "cam" in nm:
		# Thermal Imaging Camera
		c.draw_rect(Rect2(5, 8, 20, 14), Color(0.96, 0.72, 0.14), true)
		c.draw_rect(Rect2(8, 10, 14, 10), Color(0.14, 0.85, 0.95), true)
		c.draw_circle(Vector2(15, 15), 3.2, Color(1.0, 0.34, 0.12))
	elif "extinguish" in nm:
		# Fire Extinguisher
		c.draw_rect(Rect2(10, 9, 10, 17), Color(0.95, 0.18, 0.16), true)
		c.draw_line(Vector2(15, 9), Vector2(15, 5), Color(0.85, 0.90, 0.95), 2.5, true)
		c.draw_line(Vector2(15, 7), Vector2(24, 11), Color(0.15, 0.18, 0.22), 2.6, true)
	elif "wrench" in nm or "hydrant" in nm:
		# Hydrant Spanner Wrench
		c.draw_line(Vector2(7, 23), Vector2(22, 8), Color(0.84, 0.90, 0.96), 3.4, true)
		c.draw_arc(Vector2(22, 8), 4.5, -0.6, PI * 1.15, 14, Color(0.32, 0.94, 1.0), 2.4, true)
	else:
		# Default PF&R Maltese emblem
		_draw_station9_maltese_star(c, mid, 10.5)


# =============================================================================
# V12 3D HOLOGRAPHIC ROAD-SURFACE GPS CHEVRONS (1 Single MultiMeshInstance3D)
# =============================================================================

func _build_gps_chevron_mesh() -> ArrayMesh:
	## Slim neon road-surface chevron, 1.15 m wide, in XZ plane pointing toward -Z (4 triangles, 1 surface).
	var verts := PackedVector3Array([
		Vector3(0.0, 0.0, -0.66),   # 0: front apex
		Vector3(-0.575, 0.0, 0.12),  # 1: left outer wing tip
		Vector3(-0.47, 0.0, 0.36),  # 2: left inner wing heel
		Vector3(0.0, 0.0, -0.30),   # 3: center inner notch
		Vector3(0.47, 0.0, 0.36),   # 4: right inner wing heel
		Vector3(0.575, 0.0, 0.12),   # 5: right outer wing tip
	])
	var norms := PackedVector3Array([
		Vector3.UP, Vector3.UP, Vector3.UP, Vector3.UP, Vector3.UP, Vector3.UP,
	])
	var cols := PackedColorArray([
		Color(1.0, 1.0, 1.0, 1.0),
		Color(0.82, 0.96, 1.0, 0.85),
		Color(0.60, 0.90, 1.0, 0.55),
		Color(0.85, 1.0, 0.95, 0.78),
		Color(0.60, 0.90, 1.0, 0.55),
		Color(0.82, 0.96, 1.0, 0.85),
	])
	var indices := PackedInt32Array([
		0, 3, 1,
		1, 3, 2,
		0, 5, 3,
		3, 5, 4,
	])
	var arrays := []
	arrays.resize(Mesh.ARRAY_MAX)
	arrays[Mesh.ARRAY_VERTEX] = verts
	arrays[Mesh.ARRAY_NORMAL] = norms
	arrays[Mesh.ARRAY_COLOR] = cols
	arrays[Mesh.ARRAY_INDEX] = indices
	var mesh := ArrayMesh.new()
	mesh.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arrays)
	return mesh


func _resolve_active_3d_route() -> PackedVector2Array:
	if _gps_path.size() >= 2:
		return _gps_path
	if _explicit_gps_route.size() >= 2:
		return _explicit_gps_route
	if not _active_call.is_empty():
		var raw: Array = _active_call.get("path", [])
		if raw.size() >= 2:
			var out := PackedVector2Array()
			out.resize(raw.size())
			for i in range(raw.size()):
				out[i] = Vector2(float(raw[i][0]), float(raw[i][1]))
			return out
	return PackedVector2Array()


func _update_3d_gps_chevrons() -> void:
	if not is_instance_valid(_gps_3d_mm_inst) or _gps_3d_mm == null:
		_gps_3d_active_count = 0
		return

	var arrived := bool(_gps.get("arrived", false)) or bool(_active_call.get("arrived", false))
	var has_call_or_route := (not _active_call.is_empty()) or bool(_gps.get("active", false)) or (_explicit_gps_route.size() >= 2)
	var route := _resolve_active_3d_route()
	if (not _gps_3d_enabled) or (not hud_visible) or arrived or (not has_call_or_route) or route.size() < 2:
		_gps_3d_mm.visible_instance_count = 0
		_gps_3d_mm_inst.visible = false
		_gps_3d_active_count = 0
		return

	# Find the closest point on the route polyline to the actor/Engine 9 so chevrons always stream ahead
	var actor_xz := Vector2(_actor_pos.x, _actor_pos.z)
	var cum_len := PackedFloat32Array()
	cum_len.resize(route.size())
	cum_len[0] = 0.0
	var best_d2 := 1e18
	var best_along := 0.0
	for i in range(route.size() - 1):
		var a := route[i]
		var b := route[i + 1]
		var ab := b - a
		var seg_len := ab.length()
		cum_len[i + 1] = cum_len[i] + seg_len
		if seg_len > 0.01:
			var t := clampf((actor_xz - a).dot(ab) / (seg_len * seg_len), 0.0, 1.0)
			var proj := a + ab * t
			var d2 := actor_xz.distance_squared_to(proj)
			if d2 < best_d2:
				best_d2 = d2
				best_along = cum_len[i] + seg_len * t

	var total_len := cum_len[route.size() - 1]
	# If the player is far off the route start (> 140m), still start cleanly from nearest projected distance
	var end_limit := total_len - 3.5
	var scroll_shift := fmod(_pulse_t * 3.8, GPS_3D_CHEVRON_SPACING_M)
	var sample_dist := best_along + 4.5 + scroll_shift
	if sample_dist >= end_limit:
		_gps_3d_mm.visible_instance_count = 0
		_gps_3d_mm_inst.visible = false
		_gps_3d_active_count = 0
		return

	var placed := 0
	if _gps_3d_positions.size() < GPS_3D_MAX_CHEVRONS:
		_gps_3d_positions.resize(GPS_3D_MAX_CHEVRONS)
	var seg_idx := 0
	var col_cyan := Color(0.06, 0.90, 1.0, 1.0)
	var col_emerald := Color(0.16, 1.0, 0.66, 1.0)
	var col_crest := Color(0.75, 1.0, 0.98, 1.0)

	while placed < GPS_3D_MAX_CHEVRONS and sample_dist < end_limit:
		while seg_idx < route.size() - 2 and cum_len[seg_idx + 1] < sample_dist:
			seg_idx += 1
		var s0 := cum_len[seg_idx]
		var s1 := cum_len[seg_idx + 1]
		var slen := maxf(s1 - s0, 0.001)
		var u := clampf((sample_dist - s0) / slen, 0.0, 1.0)
		var p_xz := route[seg_idx].lerp(route[seg_idx + 1], u)
		var dir_2d := (route[seg_idx + 1] - route[seg_idx]).normalized()
		if dir_2d.length_squared() < 0.01:
			sample_dist += GPS_3D_CHEVRON_SPACING_M
			continue

		var y_surf := world_data.sample_height(p_xz.x, p_xz.y) if world_data != null else _actor_pos.y
		var up_n := world_data.sample_normal(p_xz.x, p_xz.y) if world_data != null else Vector3.UP
		var fwd_raw := Vector3(dir_2d.x, 0.0, dir_2d.y)
		var fwd_n := (fwd_raw - up_n * fwd_raw.dot(up_n))
		if fwd_n.length_squared() < 0.0001:
			fwd_n = fwd_raw
		fwd_n = fwd_n.normalized()
		var right_n := fwd_n.cross(up_n).normalized()
		up_n = right_n.cross(fwd_n).normalized()

		# Animated scrolling cyan->emerald pulse wave traveling ahead along the street
		var rel_d := sample_dist - best_along
		var wave := 0.5 + 0.5 * sin(rel_d * 0.22 - _pulse_t * 6.5)
		var crest := pow(wave, 3.0)
		var near_fade := smoothstep(4.5, 16.0, rel_d)
		var far_fade := 1.0 - smoothstep(0.45, 1.0, (rel_d - 4.5) / (float(GPS_3D_MAX_CHEVRONS) * GPS_3D_CHEVRON_SPACING_M))
		var dest_fade := smoothstep(0.0, 20.0, end_limit - sample_dist)
		var alpha := near_fade * far_fade * dest_fade * lerpf(0.65, 1.0, wave) * GPS_3D_ALPHA

		var sc := lerpf(0.97, 1.03, crest)
		var pos_3d := Vector3(p_xz.x, y_surf + GPS_3D_HEIGHT_OFFSET_M, p_xz.y)
		var xform := Transform3D(
			Basis(right_n * sc, up_n, -fwd_n * sc),
			pos_3d
		)
		var c := col_cyan.lerp(col_emerald, clampf(wave * 0.78 + float(placed) * 0.012, 0.0, 1.0))
		c = c.lerp(col_crest, crest * 0.22)
		# BLEND_MODE_ADD already multiplies RGB by alpha
		var out_c := Color(c.r, c.g, c.b, alpha)

		_gps_3d_mm.set_instance_transform(placed, xform)
		_gps_3d_mm.set_instance_color(placed, out_c)
		_gps_3d_positions[placed] = pos_3d
		placed += 1
		sample_dist += GPS_3D_CHEVRON_SPACING_M

	_gps_3d_mm.visible_instance_count = placed
	_gps_3d_mm_inst.visible = (placed > 0)
	_gps_3d_active_count = placed
