class_name DestructibleStructureManager
extends Node3D
## V10-C DESTRUCTIBLE STRUCTURE: pull ceilings, open walls, force doors, break glass, burn joists down.
##
## activate_building_near() turns one real building into a layered assembly fitted to its footprint:
##   ceiling  4 x 4 ft drywall sheets > 2x8 joists, pink batts, Romex > attic void with rafters and roof deck
##   walls    4 x 4 ft drywall sheets both faces > 2x4 studs, plates, batts, copper, Romex (0.12 m overall)
##   openings a forceable entry door, one interior door, breakable window panes
##
## Walk-in houses keep their rooms and furniture: the partitions drawn by DetailedBuildingInteriors are
## swapped for breakable ones in the same place, and the real window panes are swapped for breakable panes.
## Every other building is a solid block in the base world, so a fire compartment is opened behind the
## facade nearest to the incident.
##
## V11: outside walls break too. Tools knock walk-through holes in them, punch_vehicle_breach() opens a crater, and a
## swing at any building that is not active yet activates it on contact.
##
## V12: boards, framing and doors share charred_surface_v12.gdshader. Fire heat chars them and lights the cracks;
## cool_surface_at() puts the embers out and leaves wet, steaming char that is slow to burn again.
##
## V15: nothing behind a wall is invented when it breaks. Activation draws up a blueprint of every wall: 2x4 studs 16 inches
## on centre, plates, king and jack studs, headers, and what each stud bay holds, seeded by the building alone. Breaking in
## takes three steps: a blow strips the sheet it lands on, further blows cut the studs behind it, and two neighbouring studs
## down open a way through. Framing comes from v15_framing_kit.glb and is not drawn before a sheet comes off.
## get_skeleton_stats() and get_blueprint() report it.
##
## Static pieces are MultiMesh instances (framing: at most 10 draws per building). Each breakable piece also owns a
## StaticBody3D on layer 2 with the metadata "destructible_kind", "destructible_id" and "building_id".

signal ceiling_pulled(world_pos: Vector3, building_id: String)
signal wall_breached(world_pos: Vector3, building_id: String)
signal door_forced(world_pos: Vector3, building_id: String)
signal window_shattered(world_pos: Vector3, building_id: String)
signal structure_collapsed(world_pos: Vector3, building_id: String)
signal roof_bay_collapsed(world_pos: Vector3, building_id: String, bay_index: int, vent_area_m2: float)
signal building_collapse_started(world_pos: Vector3, building_id: String, collapse_mode: String, collapse_zone_m: float)

## V17 Portland FMA 09 NIST / UL FSRI / NDS TR-10 / Eurocode 5 & 3 Construction Types
enum ConstructionType {
	LEGACY_TIMBER,      # Type V-B Heavy Solid-Sawn Timber (pre-1965 Portland Craftsman / Bungalow)
	LIGHTWEIGHT_TRUSS,  # Type V-B Modern Engineered Wood Truss / TJI I-Joist (1975+ Infill / Apartment)
	URM_BRICK,          # Type III Unreinforced Masonry (1905-1935 Hawthorne / Belmont / Division Commercial)
	UNPROTECTED_STEEL,  # Type II Unprotected Steel Bar-Joist / Girder (Commercial / Grocery)
}

const CONSTRUCTION_NAMES: Array[String] = [
	"LEGACY_TIMBER", "LIGHTWEIGHT_TRUSS", "URM_BRICK", "UNPROTECTED_STEEL",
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
const STRUCT_WOOD_PYROLYSIS_C: float = 300.0
const STRUCT_WATER_ARREST_C: float = 290.0
const STRUCT_LEGACY_BETA0_MM_MIN: float = 0.65
const STRUCT_LEGACY_B_MM: float = 38.0
const STRUCT_LEGACY_D_MM: float = 235.0
const STRUCT_ZERO_STRENGTH_MM: float = 7.0
const STRUCT_ZERO_RAMP_MM: float = 5.5
const STRUCT_TRUSS_WEB_MM: float = 9.5
const STRUCT_TRUSS_DEPTH_MM: float = 241.0
const STRUCT_TRUSS_OSB_BETA0: float = 0.72
const STRUCT_TRUSS_GUSSET_C: float = 380.0
const STRUCT_STEEL_ALPHA: float = 12.0e-6
const STRUCT_COLLAPSE_ZONE_MULT: float = 1.5
const STRUCT_TIME_SCALE: float = 7.5
const STRUCT_Q_REF_KWM2: float = 36.798

const MAX_DEBRIS: int = 64
const DEBRIS_LIFE: float = 25.0
const DEBRIS_FADE: float = 2.0
const DEBRIS_SOFT_CAP: int = 54          # above this the oldest pieces start fading early
const MAX_BUILDINGS: int = 4             # training house + current incident + two the crew is breaking into
const MAX_ACTIVATION_DIST: float = 60.0
const TRAINING_HOUSE := Vector3(-57.5, 48.8, 6.3)   # 1713 SE 39th Ave, across Chavez from Station 9

const LAYER_FLOOR: int = 1
const LAYER_WALL: int = 2
const LAYER_DEBRIS: int = 32             # not in the player's mask, so rubble never traps the player
const RENDER_LAYER: int = 8              # drawn by the player, cab and chase cameras; skipped by mirrors

const CEILING_HEIGHT: float = 2.65
const TILE: float = 1.2                   # size of the lookup grid
const SHEET: float = 1.2192              # 4 ft: board edges land on every third stud
const TILE_T: float = 0.04
const JOIST_W: float = 0.038
const JOIST_D: float = 0.184
const JOIST_OC: float = 0.4064
const STUD_OC: float = 0.4064            # 16 in
const PLATE_T: float = 0.038
const ATTIC_VOID: float = 1.1
const SHELL_T: float = 0.24
const WALL_T: float = 0.122
const BOARD_T: float = 0.016
const STUD_D: float = 0.089
const MIN_PASSAGE: float = 0.85          # clear width that lets a firefighter in full gear through
const DOOR_H: float = 2.08
const OPEN_AT: float = 0.35              # a board lets go once its integrity is this low

const HEAT_TICK: float = 0.2
const CHAR_CELL: float = 0.3              # resolution of the scorch map painted on boards and trim
const HEAT_RADIUS: float = 2.6
const CHAR_RATE: float = 0.05            # per second at intensity 1 right at the flame
const BURN_RATE: float = 0.05
const SAG_TIME: float = 1.5
const FRAMING_HEAT_RADIUS: float = 4.5   # compartment fire thermal reach onto 16"-OC Douglas fir studs & joists
const FRAMING_PYROLYSIS_TEMP_C: float = 180.0
const FRAMING_CHAR_TEMP_C: float = 260.0
const FRAMING_CHAR_RATE: float = 0.095
const FRAMING_WEAKEN_RATE: float = 0.072
const FRAMING_EMBER_RATE: float = 0.28
const FRAMING_EMBER_FADE: float = 0.035

const CHAR_SHADER := "res://shaders/charred_surface_v12.gdshader"
const EMBER_RATE: float = 0.22           # per second at intensity 1 right at the flame
const EMBER_FADE: float = 0.030          # share lost per second once the fire has moved on
const DRY_RATE: float = 0.012            # wetness lost per second
const WET_RADIUS: float = 1.5            # what one hose impact soaks
const WET_GAIN: float = 1.3              # per unit of water_power at the impact point
const EMBER_QUENCH: float = 1.9
const WET_SHIELD: float = 0.85           # share of the heat that soaked material shrugs off
const SURFACE_TICK: float = 0.25

const HOOK_TOOLS: Array[String] = ["pike_pole", "ny_hook"]     # raised into ceilings, pass between studs
const MIN_BOX: float = 0.05              # no collision box is ever thinner than this on any axis
const BREACH_TOOLS: Array[String] = ["ny_hook", "pike_pole", "fire_axe", "flathead_axe", "halligan", "vent_saw"]
const NY_HOOK_EXTRA_REACH: float = 0.35
const AUTO_ACTIVATE_DIST: float = 12.0   # operator to building
const STRIKE_GAP: float = 1.5            # the blow itself must land this close to the footprint
const SHELL_TOUGHNESS: float = 0.95      # siding and sheathing against bare drywall
const VEHICLE_ACTIVATION_DIST: float = 28.0
const VEHICLE_BREACH_MIN_MPS: float = 8.0
const LEAK_TIME: float = 6.0             # a cut riser sprays until the pressure in the branch is gone

const KIT_GLB := "res://assets_v4/v15_framing_kit.glb"
## Framing batches: mesh name in the kit and its size in metres. Origins sit at the bottom centre.
const KIT: Dictionary = {
	"stud": ["Stud_2x4", Vector3(0.038, 1.0, 0.089)], "stub": ["Stud_Fractured_Stub", Vector3(0.038, 0.276, 0.089)],
	"plate": ["Plate_2x4", Vector3(1.0, 0.038, 0.089)], "header": ["Header_2x8", Vector3(1.0, 0.184, 0.089)],
	"batt": ["Batt_Insulation", Vector3(0.368, 1.0, 0.085)], "pipe": ["Copper_Pipe_Run", Vector3(0.03, 1.0, 0.03)],
	"wirebox": ["Romex_Wire_Box", Vector3(0.06, 1.0, 0.07)], "joist": ["Joist_2x8", Vector3(0.038, 0.184, 1.0)],
	"sheet": ["Drywall_Sheet_Chunk", Vector3(0.60, 0.08, 0.016)],
}

enum Kind { CEILING, WALL, STUD, DOOR, WINDOW }
const KIND_NAMES: Array[String] = ["ceiling", "wall", "stud", "door", "window"]

## Damage range per tool and kind, in Kind order.
const TOOLS: Dictionary = {
	"pike_pole":    [Vector2(0.65, 1.0), Vector2(0.40, 0.60), Vector2(0.0, 0.05), Vector2(0.04, 0.08), Vector2(1.0, 1.0)],
	"ny_hook":      [Vector2(0.85, 1.30), Vector2(0.72, 1.00), Vector2(0.50, 0.65), Vector2(0.45, 0.75), Vector2(1.0, 1.0)],
	"fire_axe":     [Vector2(0.65, 0.90), Vector2(0.75, 1.00), Vector2(0.96, 1.20), Vector2(0.38, 0.55), Vector2(1.0, 1.0)],
	"flathead_axe": [Vector2(0.65, 0.85), Vector2(0.75, 1.00), Vector2(0.96, 1.20), Vector2(0.38, 0.55), Vector2(1.0, 1.0)],
	"halligan":     [Vector2(0.65, 0.90), Vector2(0.72, 1.00), Vector2(0.96, 1.10), Vector2(0.60, 1.0), Vector2(1.0, 1.0)],
	"vent_saw":     [Vector2(0.70, 1.00), Vector2(0.80, 1.00), Vector2(1.00, 1.30), Vector2(0.50, 0.70), Vector2(1.0, 1.0)],
}
const OTHER_TOOL: Array = [Vector2(0.10, 0.20), Vector2(0.10, 0.20), Vector2(0.0, 0.0), Vector2(0.05, 0.10), Vector2(0.5, 1.0)]

const DEBRIS_GLB: Dictionary = {
	"drywall": "res://assets_v4/debris_drywall_chunk.glb",
	"joist": "res://assets_v4/debris_charred_joist.glb",
	"batt": "res://assets_v4/debris_insulation_batt.glb",
	"glass": "res://assets_v4/debris_glass_shard.glb",
}
## Collision box and mass per debris kind.
const DEBRIS_BODY: Dictionary = {
	"drywall": [Vector3(0.50, 0.035, 0.36), 3.0], "drywall_burnt": [Vector3(0.50, 0.035, 0.36), 2.2],
	"joist": [Vector3(0.88, 0.040, 0.13), 2.8], "batt": [Vector3(0.48, 0.13, 0.34), 0.5],
	"glass": [Vector3(0.20, 0.012, 0.11), 0.4], "splinter": [Vector3(0.34, 0.022, 0.04), 0.3],
	"masonry": [Vector3(0.26, 0.17, 0.20), 9.0], "timber": [Vector3(0.95, 0.04, 0.09), 3.2],
}

const SAMPLE_RATE: float = 22050.0
const SOUND_BUFFER: float = 3.0


## One breakable piece.
class Part:
	extends RefCounted
	var kind: int = 0
	var id: int = 0
	var asm: Assembly = null
	var pos: Vector3 = Vector3.ZERO          # centre, assembly space
	var basis: Basis = Basis.IDENTITY        # Z = outward face for walls, doors and windows
	var size: Vector3 = Vector3.ONE
	var integrity: float = 1.0
	var char_level: float = 0.0
	var ember_level: float = 0.0             # V16-1B: per-member glowing ember edge/fissure intensity (0..1)
	var surface_temp_c: float = 20.0         # V16-1B: framing member surface temperature in Celsius
	var burned_through: bool = false         # V16-1B: snapped/collapsed from structural fire burn-through
	var opened: bool = false
	var collapsed: bool = false
	var frame_integrity: float = 1.0         # ceiling only: joists once they are exposed
	var sag: float = -1.0                    # >= 0 while coming down
	var level: int = 0
	var body: StaticBody3D = null
	var seed_f: float = 0.0
	var main: Array = []                     # [Batch, index] hidden when this piece opens
	var rim: Array = []                      # [Batch, index, Transform3D] shown when it opens
	var joists: Array = []                   # [Batch, index]
	var fill: Array = []                     # batts
	var wires: Array = []
	var joist_char: float = 0.0              # ceiling only: burned from the attic side
	var wall: WallPlan = null                # sheets and studs: the wall they belong to
	var s: float = 0.0                       # studs: distance along it
	var exposed: bool = false                # framing that a sheet no longer covers
	var stubs: Array = []                    # studs: [Batch, index] of the stump and the hanging end
	var cell_key: Vector3i = Vector3i.ZERO   # sheets: side, column, row
	var rects: Array[Rect2] = []             # sheets: what is left of it, in wall coordinates
	var more: Array = []                     # sheets: [Batch, index] of the rectangles after the first
	var hinge: Node3D = null
	var cell: int = -1                       # its place in the assembly's scorch map
	var mat: ShaderMaterial = null

	func world_pos() -> Vector3:
		return asm.global_transform * pos

	func world_normal() -> Vector3:
		return (asm.global_transform.basis * basis.z).normalized()

	## Distance from an assembly-space point to this box.
	func distance(p: Vector3) -> float:
		var q := basis.inverse() * (p - pos)
		var h := size * 0.5
		return (q - q.clamp(-h, h)).length()


## The space between two studs and what it holds.
class StudBay:
	extends RefCounted
	var s0: float = 0.0                      # clear space between two studs
	var s1: float = 0.0
	var y0: float = 0.0
	var y1: float = 0.0
	var batt: Array = []                     # lists of [Batch, index] or [Batch, index, Transform3D]
	var torn: Array = []                     # what is left of the batt after a breach
	var pipe: Array = []
	var bent: Array = []
	var wire: Array = []
	var pipe_s: float = 0.0
	var wire_s: float = 0.0
	var shown: bool = false
	var ripped: bool = false
	var leaked: bool = false
	var arced: bool = false

	func mid() -> float:
		return 0.5 * (s0 + s1)


## Blueprint of one wall on one storey. Wall coordinates: X along it, Y up from grade, Z out of the +1 side.
class WallPlan:
	extends RefCounted
	var index: int = 0
	var band: int = 0
	var level: int = 0
	var exterior: bool = false               # a solid shell until struck; partitions are sheets and studs from the start
	var hull: bool = false                   # street side of the building
	var header: bool = false                 # the piece over a partition doorway
	var doubled: Array[bool] = [false, false]
	var frame: Transform3D = Transform3D.IDENTITY
	var length: float = 0.0
	var y0: float = 0.0
	var y1: float = 0.0
	var depth: float = 0.0                   # street face to room face, outside walls only
	var zc: float = 0.0                      # middle of the studs
	var face_z: Dictionary = {}              # side -> middle of its sheets
	var openings: Array[Rect2] = []
	var studs: Array[Part] = []              # everything that stands on the sole plate, in order
	var upper: Array[Part] = []              # cripple studs over headers
	var bays: Array[StudBay] = []
	var members: Array = []                  # [Batch, index, from, to, tag] plates, headers and sills
	var cols: int = 1
	var rows: Array[Vector2] = []
	var sheets: Dictionary = {}              # Vector3i(side, column, row) -> Part
	var built: Dictionary = {}               # cells of an outside wall that are sheets by now
	var open: Dictionary = {1: [], -1: []}   # side -> Array of Rect2
	var edges: Dictionary = {1: [], -1: []}  # side -> [Batch, index] of the torn board around the holes
	var gaps: Array[Rect2] = []              # ways through

	func at(along: float, y: float) -> Vector3:
		return frame * Vector3(along, y, zc)


## MultiMesh under construction, then a handle for editing single instances. Only what is shown takes up a slot, so
## framing that waits behind a wall costs nothing.
class Batch:
	extends RefCounted
	var xfs: Array[Transform3D] = []         # where each piece belongs
	var custom: Array[Color] = []
	var now: Array[Transform3D] = []         # where it is drawn at the moment
	var slot: PackedInt32Array = PackedInt32Array()   # place in the MultiMesh, -1 while not drawn
	var live: PackedInt32Array = PackedInt32Array()   # slot -> piece
	var spare: Array[int] = []
	var mm: MultiMesh = null
	var node: MultiMeshInstance3D = null

	func add(xf: Transform3D, c: Color, shown: bool = true) -> int:
		var i := xfs.size()
		xfs.append(xf)
		custom.append(c)
		now.append(xf)
		slot.append(-1)
		if shown:
			move(i, xf)
		return i

	## Like add(), but takes over the number of a dropped piece if there is one.
	func put(xf: Transform3D, c: Color) -> int:
		if spare.is_empty():
			return add(xf, c)
		var i: int = spare.pop_back()
		xfs[i] = xf
		custom[i] = c
		move(i, xf)
		return i

	func build(nm: String, mesh: Mesh, mat: Material, parent: Node3D, bounds: AABB, shadows: bool) -> void:
		mm = MultiMesh.new()
		mm.transform_format = MultiMesh.TRANSFORM_3D
		mm.use_custom_data = true
		mm.mesh = mesh
		node = MultiMeshInstance3D.new()
		node.name = nm
		node.multimesh = mm
		node.material_override = mat
		node.layers = RENDER_LAYER
		node.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_ON if shadows else GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		node.custom_aabb = bounds
		node.visibility_range_end = 110.0
		_resize(maxi(live.size(), 8))
		parent.add_child(node)

	func _resize(count: int) -> void:
		mm.instance_count = count                # clears the buffer
		for k in range(live.size()):
			_write(k)
		_trim()

	func _write(k: int) -> void:
		var i := live[k]
		mm.set_instance_transform(k, now[i])
		mm.set_instance_custom_data(k, custom[i])
		if not node.custom_aabb.has_point(now[i].origin):
			node.custom_aabb = node.custom_aabb.expand(now[i].origin).grow(1.5)

	func _trim() -> void:
		mm.visible_instance_count = live.size()
		node.visible = not live.is_empty()       # an empty batch costs no draw call

	func move(i: int, xf: Transform3D) -> void:
		now[i] = xf
		if slot[i] < 0:
			slot[i] = live.size()
			live.append(i)
			if mm != null:
				if live.size() > mm.instance_count:
					_resize(live.size() * 2)
					return
				_write(slot[i])
				_trim()
		elif mm != null:
			_write(slot[i])

	func hide(i: int) -> void:
		var k := slot[i]
		if k < 0:
			return
		var last := live[live.size() - 1]
		live[k] = last
		slot[last] = k
		live.remove_at(live.size() - 1)
		slot[i] = -1
		if mm != null:
			if last != i:
				_write(k)
			_trim()

	func drop(i: int) -> void:
		hide(i)
		spare.append(i)

	func set_burn(i: int, char_level: float, damage: float) -> void:
		var c := custom[i]
		c.r = char_level
		c.g = damage
		custom[i] = c
		if mm != null and slot[i] >= 0:
			mm.set_instance_custom_data(slot[i], c)


## One procedurally generated 3D structural member (rafter, W-truss chord/web, gusset, heavy joist,
## URM brick parapet segment, steel bar-joist/girder, or roof deck sheathing panel) spawned on demand
## ONLY for activated burning buildings (zero cost on the other 27,540 non-burning buildings).
class StructMember:
	extends RefCounted
	var bay_index: int = -1
	var kind: String = "rafter"
	var batch_key: String = "joist"
	var batch_idx: int = -1
	var base_xf: Transform3D = Transform3D.IDENTITY
	var local_pos: Vector3 = Vector3.ZERO
	var span_frac: float = 0.5               # 0 at eave/bearing -> 0.5 at midspan/ridge -> 1 at opposite bearing
	var side_sign: float = 1.0               # -1 or +1 roof slope / facade wall side
	var out_dir: Vector3 = Vector3.BACK      # outward wall normal for URM parapet tipping
	var hinge_local: Vector3 = Vector3.ZERO  # base/eave pivot for lean, V-collapse, or outward tip-over
	var variant_f: float = 0.0               # shader variant (0 = structural steel, 1 = galvanized gusset/Q-deck)
	var char_depth_mm: float = 0.0
	var member_temp_c: float = 20.0
	var peak_temp_c: float = 20.0
	var reserve_ratio: float = 1.0
	var sag_m: float = 0.0
	var wetness: float = 0.0
	var broken: bool = false


## One roof/structural bay grouping multiple procedural 3D members with NIST/UL-FSRI thermal state.
class StructBay:
	extends RefCounted
	var index: int = 0
	var u: int = 0
	var v: int = 0
	var center_local: Vector3 = Vector3.ZERO
	var size: Vector2 = Vector2(3.0, 3.0)
	var roof_y: float = 3.2
	var char_depth_mm: float = 0.0
	var member_temp_c: float = 20.0
	var peak_temp_c: float = 20.0
	var gusset_reserve: float = 1.0
	var section_ratio: float = 1.0
	var reserve_ratio: float = 1.0
	var sag_m: float = 0.0
	var wetness: float = 0.0
	var collapsed: bool = false
	var member_indices: Array[int] = []


## One activated building. Local space: origin at grade in the footprint centre, +Z = front.
class Assembly:
	extends Node3D
	var building_id: String = ""
	var label: String = ""
	var source: String = ""                  # "walkin" or "obb"
	var record: Array = []
	var plan_meta: Dictionary = {}
	var half: Vector2 = Vector2.ONE          # half footprint (walk-in) or half compartment (obb)
	var walls: Array = []                    # [Vector2 a, Vector2 b] outline of the protected space
	var levels: Array[Dictionary] = []       # {"base", "floor", "ceil", "top"}
	var parts: Array[Part] = []
	var tiles: Array[Part] = []
	var windows: Array[Part] = []
	var doors: Array[Part] = []
	var grid: Dictionary = {}                # Vector2i -> Array[Part]
	var batches: Dictionary = {}
	var statics: StaticBody3D = null
	var floors: StaticBody3D = null
	var interior: RefCounted = null
	var saved_buffers: Dictionary = {}
	var saved_solids: Array[Dictionary] = []
	var scorch: PackedFloat32Array = PackedFloat32Array()   # char level at the ceiling, storeys stacked
	var scorch_size: Vector2i = Vector2i.ONE                # cells per storey
	var scorch_tex: ImageTexture = null                     # R char, G ember, B wet, each relative to its peak
	var ember: PackedFloat32Array = PackedFloat32Array()    # same layout as scorch
	var wet: PackedFloat32Array = PackedFloat32Array()
	var aged_at: float = 0.0                                # _clock when embers and wetness were last aged
	var surface_live: bool = false                          # something still glows, is wet or waits for upload
	var attic_dirty: bool = false
	var attic: Array = []                    # [Batch, index, scorch cell] rafters and roof deck
	var attic_scorch: PackedFloat32Array = PackedFloat32Array()
	var meshes: Array = []                   # MeshInstance3Ds with geometry removed for this building
	var outline: Array = []                  # outside walls of the whole building; `walls` may be one compartment
	var openings: Array[Dictionary] = []     # doors and windows in the outside walls
	var edges: Array[Dictionary] = []        # {"a", "b", "inward", "hull"} every wall that can be broken from outside or in
	var bands: Array[Vector2] = []           # floor and ceiling of each storey that has wall plans
	var plans: Array[WallPlan] = []
	var outside: Dictionary = {}             # Vector2i(edge, band) -> WallPlan
	var rafters: Array = []                  # [Batch, index]
	var rafters_shown: bool = false
	var energized: bool = true
	var shell_hp: Dictionary = {}            # Vector4i(plan, side, column, row) -> integrity while it is still solid
	var breaches: Array[Dictionary] = []     # {"edge", "s", "w", "y0", "y1", "frame"} holes already in the outside walls
	var mats: Dictionary = {}                # this building's own copies of the scorched board materials
	var bounds: AABB = AABB()
	var used_at: int = 0
	# V17 On-Demand NIST / UL FSRI Structural Charring & Collapse State
	var construction_type: int = ConstructionType.LEGACY_TIMBER
	var wall_height_m: float = 3.8
	var roof_span_m: float = 8.0
	var roof_eave_y: float = 3.2
	var roof_peak_y: float = 4.6
	var roof_pitched: bool = true
	var collapse_zone_m: float = 5.7
	var collapse_mode: String = "V_SHAPE_ROOF"
	var collapse_stage: int = 1
	var full_collapsed: bool = false
	var wall_lean_deg: float = 0.0
	var parapet_tie_reserve: float = 1.0
	var steel_expansion_m: float = 0.0
	var steel_yield_ky: float = 1.0
	var max_char_mm: float = 0.0
	var avg_char_mm: float = 0.0
	var max_member_temp_c: float = 20.0
	var min_section_ratio: float = 1.0
	var min_reserve_ratio: float = 1.0
	var max_sag_m: float = 0.0
	var reserve_decay_rate: float = 0.0
	var est_collapse_sec: float = -1.0
	var water_arrested: bool = false
	var vent_open_m2: float = 0.0
	var collapsed_bays: int = 0
	var struct_bays: Array[StructBay] = []
	var struct_members: Array[StructMember] = []
	var struct_last_sync_clock: float = -999.0
	var struct_creak_t: float = 0.0
	var struct_collapse_anim_t: float = -1.0
	var struct_visual_dirty: bool = false
	var struct_framing_shown: bool = false
	var struct_roof_shown: bool = false
	var struct_vent_cut: bool = false
	var struct_rubble_placed: bool = false


## Optional links. Left null, siblings of the right type are found automatically.
var world_root: Node = null
var streamer: CollisionStreamer = null
var detailed_interiors: DetailedBuildingInteriors = null
var dispatch_mgr: DispatchManager = null
var fire_engine: Node = null
var roof_sounding: Node = null
var structural_time_scale: float = STRUCT_TIME_SCALE
var auto_activate_training_house: bool = true
var auto_activate_on_hit: bool = true        # a tool striking any other building opens it up
var sound_enabled: bool = true

var assemblies: Array[Assembly] = []
var active: Assembly = null

var _wd: WorldData = null
var _walkins: Array = []
var _obbs: Array = []
var _plans: Array = []
var _rng := RandomNumberGenerator.new()
var _blue := RandomNumberGenerator.new()     # blueprints only: always reseeded from the building, never by what the player does
var _next_id: int = 1
var _clock: float = 0.0
var _poll: float = 0.0
var _last_call: String = ""

var _mats: Dictionary = {}
var _meshes: Dictionary = {}
var _debris_mesh: Dictionary = {}            # kind -> [Mesh, scale-free local offset]
var _debris_mat: Dictionary = {}
var _debris_free: Array[RigidBody3D] = []
var _debris_live: Array[Dictionary] = []     # oldest first: {"body", "age"}
var _sagging: Array[Part] = []
var _heat: Dictionary = {}                   # Vector3i -> [position, dose], filling up
var _heat_queue: Array = []                  # the previous pool, worked off a few cells per frame
var _heat_step: int = 1
var _painted: Dictionary = {}
var _heat_t: float = 0.0
var _mesh_edits: Dictionary = {}             # instance id -> {"node", "original", "cuts": {building_id: Array}}
var _clouds: Array[GPUParticles3D] = []
var _embers: Array[GPUParticles3D] = []
var _cloud_i: int = 0
var _ember_i: int = 0
var _mists: Array[GPUParticles3D] = []       # cut water pipes
var _mist_i: int = 0
var _furnished: bool = false                 # real interiors were there when the houses were drawn up
var _leaks: Array[Dictionary] = []           # {"emitter", "until", "asm"}
var _arcs: GPUParticles3D = null
var _flash: OmniLight3D = null
var _flash_until: float = 0.0
var _voices: Array[Dictionary] = []          # {"player", "until"}
var _voice_i: int = 0
var _sounds: Dictionary = {}                 # name -> PackedVector2Array
var _sound_task: int = -1


# ============================================================================== setup

func setup(wd: WorldData, instances_dict: Dictionary) -> void:
	name = "DestructibleStructureManager"
	_wd = wd
	_rng.seed = 909
	_walkins = instances_dict.get("walkin_colliders", [])
	_obbs = instances_dict.get("building_obbs", [])
	_find_links()
	_furnished = detailed_interiors != null
	_load_plans()
	_make_materials()
	_make_meshes()
	_load_debris()
	_make_particles()
	_make_voices()
	_sound_task = WorkerThreadPool.add_task(_bake_sounds)
	if auto_activate_training_house:
		activate_building_near(TRAINING_HOUSE, "1713 SE 39TH AVE")


func _exit_tree() -> void:
	_wait_for_sounds()


func _find_links() -> void:
	var host := get_parent()
	if host == null:
		return
	for n in host.get_children():
		if n is CollisionStreamer and streamer == null:
			streamer = n
		elif n is DetailedBuildingInteriors and detailed_interiors == null:
			detailed_interiors = n
		elif n is DispatchManager and dispatch_mgr == null:
			dispatch_mgr = n
		elif n != self and fire_engine == null and n.has_method("get_fire_status") and n.has_method("get_vvdc_state"):
			fire_engine = n
		elif n != self and roof_sounding == null and n.has_method("get_sounding_status") and n.has_method("sound_deck_now"):
			roof_sounding = n
	if world_root == null:
		world_root = host.get_node_or_null("Portland_FMA9_V5_World")


func _load_plans() -> void:
	for p: String in ["res://data/interior_floorplans.json",
			ProjectSettings.globalize_path("res://").path_join("../data/interior_floorplans.json").simplify_path()]:
		if not FileAccess.file_exists(p):
			continue
		var parsed: Variant = JSON.parse_string(FileAccess.get_file_as_string(p))
		if typeof(parsed) == TYPE_DICTIONARY:
			_plans = (parsed as Dictionary).get("buildings", [])
			return


# ============================================================================== activation

## Builds the destructible assembly for the nearest real building. Calling it again for a building that is
## already active keeps its damage and just makes it the current one.
func activate_building_near(world_pos: Vector3, label: String = "") -> Dictionary:
	var near := _nearest_record(world_pos)
	var best: Array = near["record"]
	var best_dist: float = near["distance"]
	var is_walkin: bool = near["walkin"]
	if best.is_empty() or best_dist > MAX_ACTIVATION_DIST:
		return {"active": false, "reason": "no building within %d m" % int(MAX_ACTIVATION_DIST)}

	for a in assemblies:
		if is_same(a.record, best):
			_make_current(a)
			return _describe(a, best_dist, true)

	while assemblies.size() >= MAX_BUILDINGS:
		_release(_least_needed())

	var asm := Assembly.new()
	asm.record = best
	asm.label = label
	asm.source = "walkin" if is_walkin else "obb"
	var plan := _plan_for(best) if is_walkin else {}
	asm.plan_meta = plan
	asm.building_id = str(plan.get("id", ""))
	if asm.building_id.is_empty():
		asm.building_id = "B_%d_%d" % [roundi(float(best[0])), roundi(float(best[1]))]
	if label.is_empty():
		asm.label = str(plan.get("address", asm.building_id))
	asm.name = "Destructible_" + asm.building_id.validate_node_name()
	add_child(asm)
	asm.statics = _body(asm, LAYER_WALL, "Shell")
	asm.floors = _body(asm, LAYER_FLOOR, "Floors")

	var partitions: Array = []
	if is_walkin:
		partitions = _fit_walkin(asm, plan)
	else:
		partitions = _fit_solid_building(asm, world_pos)
	for lv in range(asm.levels.size()):
		_seed_blueprint(asm, "ceiling", 0, lv)
		_build_ceiling(asm, lv)
	for w: Dictionary in partitions:
		_build_wall(asm, w, partitions)
	_plan_outside_walls(asm)
	_build_procedural_structural_frame(asm)
	_detach_streamed_collider(asm)
	_finish(asm)
	_arm_colliders(asm)
	assemblies.append(asm)
	_make_current(asm)
	return _describe(asm, best_dist, false)


## Nearest footprint to a point, without activating it. "record" is empty when nothing is close.
func _nearest_record(world_pos: Vector3, walkins_only: bool = false) -> Dictionary:
	var best: Array = []
	var best_score := INF
	var best_dist := INF
	var is_walkin := false
	for pass_i in range(1 if walkins_only else 2):
		for b: Array in (_walkins if pass_i == 0 else _obbs):
			var dx := world_pos.x - float(b[0])
			var dz := world_pos.z - float(b[1])
			if absf(dx) + absf(dz) > 400.0:
				continue
			var c := cos(float(b[4]))
			var s := sin(float(b[4]))
			var ex := maxf(absf(dx * c - dz * s) - float(b[2]) * 0.5, 0.0)
			var ez := maxf(absf(dx * s + dz * c) - float(b[3]) * 0.5, 0.0)
			var d := sqrt(ex * ex + ez * ez)
			var score := d + 0.001 * sqrt(dx * dx + dz * dz)     # inside two boxes: take the nearer centre
			if score < best_score and float(b[2]) >= 4.0 and float(b[3]) >= 4.0:
				best_score = score
				best_dist = d
				best = b
				is_walkin = pass_i == 0
	return {"record": best, "distance": best_dist, "walkin": is_walkin}


## For other systems: {"found", "distance_m", "center", "walkin"} of the nearest building. Activates nothing.
func nearest_building(world_pos: Vector3) -> Dictionary:
	var near := _nearest_record(world_pos)
	var r: Array = near["record"]
	if r.is_empty():
		return {"found": false, "distance_m": INF, "center": world_pos, "walkin": false}
	return {"found": true, "distance_m": near["distance"], "center": Vector3(float(r[0]), float(r[5]), float(r[1])), "walkin": near["walkin"]}


## Least recently used building, but never the one the viewer is standing at if another will do.
func _least_needed() -> Assembly:
	var cam := get_viewport().get_camera_3d() if is_inside_tree() else null
	var best: Assembly = null
	var best_rank := INF
	for a in assemblies:
		var rank := float(a.used_at)
		if cam != null and a.global_position.distance_to(cam.global_position) < a.half.length() + 15.0:
			rank += 1e15
		if rank < best_rank:
			best_rank = rank
			best = a
	return best


## Storefronts opened up by the furnished-shop scripts have no streamed collider left: they already have an interior.
func _is_furnished_shop(rec: Array, walkin: bool) -> bool:
	if not is_instance_valid(streamer):
		return false
	var table := streamer._cell_walkins if walkin else streamer._cell_obbs
	var key := Vector2i(floori(float(rec[0]) / CollisionStreamer.CELL_SIZE), floori(float(rec[1]) / CollisionStreamer.CELL_SIZE))
	for r: Array in table.get(key, []):
		if is_same(r, rec):
			return false
	return true


func deactivate_building(building_id: String) -> void:
	for a in assemblies:
		if a.building_id == building_id:
			_release(a)
			return


## Back to an undamaged world: every building gets its original walls, interior and colliders back, and all debris
## returns to the pool. Nothing still burning or sagging can emit a signal afterwards.
func reset_all() -> void:
	_heat.clear()
	_heat_queue.clear()
	_painted.clear()
	_sagging.clear()
	_heat_t = 0.0
	while not assemblies.is_empty():
		_release(assemblies.back())
	active = null
	for d in _debris_live:
		var b: RigidBody3D = d["body"]
		b.linear_velocity = Vector3.ZERO
		b.angular_velocity = Vector3.ZERO
		b.freeze = true
		_park_debris(b)
	_debris_live.clear()
	for e: GPUParticles3D in _clouds + _embers + _mists:
		e.emitting = false
	_leaks.clear()
	if _arcs != null:
		_arcs.emitting = false
		_flash.visible = false
	for v in _voices:
		v["until"] = 0.0
		(v["player"] as AudioStreamPlayer3D).stop()
	_last_call = ""                              # the same address may be dispatched again


func _make_current(asm: Assembly) -> void:
	active = asm
	asm.used_at = Time.get_ticks_usec()


func _describe(asm: Assembly, dist: float, again: bool) -> Dictionary:
	var panels := 0
	for p in asm.parts:
		if p.kind == Kind.WALL:
			panels += 1
	return {
		"active": true, "already_active": again, "building_id": asm.building_id, "label": asm.label,
		"source": asm.source, "distance_m": dist, "center": asm.global_position, "yaw": asm.rotation.y,
		"ceiling_panels": asm.tiles.size(), "wall_panels": panels, "windows": asm.windows.size(),
		"doors": asm.doors.size(), "levels": asm.levels.size(),
		"entry_door": asm.doors[0].world_pos() if not asm.doors.is_empty() else asm.global_position,
		"construction_type": CONSTRUCTION_NAMES[asm.construction_type],
		"construction_label": CONSTRUCTION_LABELS[asm.construction_type],
		"collapse_zone_m": asm.collapse_zone_m,
		"structural_members_count": asm.struct_members.size(),
	}


func _plan_for(rec: Array) -> Dictionary:
	for r: Dictionary in _plans:
		if absf(float(r["gx"]) - float(rec[0])) + absf(float(r["gz"]) - float(rec[1])) < 0.5:
			return r
	return {}


func _release(asm: Assembly) -> void:
	assemblies.erase(asm)
	if active == asm:
		active = assemblies.back() if not assemblies.is_empty() else null
	_sagging = _sagging.filter(func(p: Part) -> bool: return p.asm != asm)
	for mi: Variant in asm.meshes:
		if is_instance_valid(mi):
			var e: Dictionary = _mesh_edits.get((mi as Node).get_instance_id(), {})
			if e.is_empty() or not (e["cuts"] as Dictionary).has(asm.building_id) or not is_same(e["result"], (mi as MeshInstance3D).mesh):
				continue
			(e["cuts"] as Dictionary).erase(asm.building_id)
			_rebuild_mesh(e)
	if asm.interior != null:
		var it := asm.interior as DetailedBuildingInteriors.Interior
		for k: String in asm.saved_buffers:
			it.buffers[k] = asm.saved_buffers[k]
		it.solids = asm.saved_solids
		_refresh_interior(it)
	if is_instance_valid(streamer):
		var table := streamer._cell_walkins if asm.source == "walkin" else streamer._cell_obbs
		streamer._put(table, float(asm.record[0]), float(asm.record[1]), asm.record)
		_rebuild_streamed_cell(asm)
	for l in _leaks:
		if l["asm"] == asm:
			(l["emitter"] as GPUParticles3D).emitting = false
	_leaks = _leaks.filter(func(l: Dictionary) -> bool: return l["asm"] != asm)
	for wall in asm.plans:         # parts and walls point at each other
		for p in wall.studs + wall.upper:
			p.wall = null
			p.asm = null
		wall.studs.clear()
		wall.upper.clear()
		wall.sheets.clear()
	_silence_colliders(asm)
	asm.plans.clear()
	asm.outside.clear()
	asm.struct_bays.clear()
	asm.struct_members.clear()
	for p in asm.parts:
		p.wall = null
		p.asm = null
	asm.queue_free()


# ------------------------------------------------------------------------------ walk-in houses

func _fit_walkin(asm: Assembly, plan: Dictionary) -> Array:
	var r := asm.record
	var base := float(r[5])
	var eave := float(r[6]) - base
	var peak := float(r[7]) - base
	asm.transform = Transform3D(Basis(Vector3.UP, float(r[4])), Vector3(float(r[0]), base, float(r[1])))
	asm.half = Vector2(float(r[2]), float(r[3])) * 0.5
	var obb := AABB(Vector3(-asm.half.x, -4.0, -asm.half.y), Vector3(asm.half.x * 2.0, eave + 8.0, asm.half.y * 2.0))

	var scan := _scan_shell(asm, obb, ["InnerWall"])
	asm.walls = _join_corners(_own_loop(scan["walls"], asm.half)[0], 0.04)      # the plinth stands 40 mm proud
	if not _encloses(asm.walls):
		asm.walls = _rect_outline(asm.half)
	asm.outline = asm.walls

	# Same storey spacing as the world builder
	var stories := int(plan.get("stories", clampi(roundi(eave / 3.1), 1, 5)))
	stories = clampi(stories, 1, 5)
	var storey := maxf(2.6, eave / float(stories))
	var roof := {"eave": eave - 0.14, "peak": peak, "pitched": peak - eave > 0.3,
		"rect": asm.walls.size() <= 8 and _outline_area(asm.walls) > asm.half.x * asm.half.y * 4.0 * 0.70}
	for i in range(stories):
		var b := float(i) * storey
		var top := i == stories - 1
		var ceil_y := b + CEILING_HEIGHT
		if top:
			var at_wall := _roof_y(roof, asm.half, Vector2(0.0, asm.half.y - SHELL_T))
			ceil_y = minf(ceil_y, at_wall - 0.30)
		else:
			ceil_y = minf(ceil_y, b + storey + 0.08 - 0.02 - 0.018 - JOIST_D - TILE_T)
		asm.levels.append({"base": b, "floor": b + 0.08, "ceil": maxf(ceil_y, b + 2.16), "top": top, "roof": roof, "holes": []})

	# Real window panes: take over from the static glass mesh
	var openings: Array[Dictionary] = []
	for w: Dictionary in scan["windows"]:
		openings.append(w)
		_add_window(asm, w)
	if not openings.is_empty():
		_cut(asm, "InnerGlass", "drop", [obb.grow(0.2)])

	# Entry door, in the opening the world builder left in the wall
	var door := _entry_opening(asm, plan, storey)
	if not door.is_empty():
		openings.append(door)
		_add_entry_door(asm, door)
	_build_shell_colliders(asm, asm.walls, 0.0, eave, openings, SHELL_T, 0.012)
	_cover_tall_windows(asm, openings)
	asm.openings = openings

	# Floor and roof the streamer used to provide
	_box_shape(asm.floors, Vector3(0.0, -0.04, 0.0), Vector3(asm.half.x * 2.0, 0.24, asm.half.y * 2.0))
	var thick := maxf(0.45, (peak - eave) * 0.55)
	var slab := _box_shape(asm.statics, Vector3(0.0, eave + thick * 0.42, 0.0), Vector3(asm.half.x * 2.0 + 0.6, thick, asm.half.y * 2.0 + 0.6))
	if is_instance_valid(streamer):
		slab.disabled = not streamer._roofs_solid
		streamer._roof_shapes.append(slab)

	var partitions := _take_partitions(asm)
	if partitions.is_empty():
		partitions = _default_partitions(asm, Rect2(-asm.half * 0.86, asm.half * 1.72))
	_add_interior_door(asm, partitions, door)
	return partitions


## Hands the partition walls of DetailedBuildingInteriors over to this assembly.
func _take_partitions(asm: Assembly) -> Array:
	var out: Array = []
	if not is_instance_valid(detailed_interiors):
		return out
	for cand in detailed_interiors.interiors:
		if Vector2(cand.frame.origin.x - asm.position.x, cand.frame.origin.z - asm.position.z).length() < 0.6:
			asm.interior = cand
			break
	if asm.interior == null:
		return out
	var it := asm.interior as DetailedBuildingInteriors.Interior
	var inv := asm.transform.affine_inverse()
	var kept: Array[Dictionary] = []
	for s in it.solids:
		var size: Vector3 = s["size"]
		var c: Vector3 = inv * (s["xf"] as Transform3D).origin
		var thin := minf(size.x, size.z)
		var lv := _level_at(asm, c.y)
		var bottom := c.y - size.y * 0.5 - float(asm.levels[lv]["floor"])
		if int(s["layer"]) == 2 and thin > 0.09 and thin < 0.15 and (size.y > 1.5 or bottom > 1.8):
			var along_x := size.x >= size.z
			var h := 0.5 * maxf(size.x, size.z)
			var d := Vector2(h, 0.0) if along_x else Vector2(0.0, h)
			var mid := Vector2(c.x, c.z)
			out.append({"a": mid - d, "b": mid + d, "level": lv, "y0": maxf(bottom, 0.0) if bottom > 0.5 else 0.0})
			continue
		if int(s["layer"]) == 1 and absf((s["xf"] as Transform3D).basis.y.y) < 0.98:
			# Stair ramp: leave the stairwell out of the ceiling below the next floor
			var ext := Vector2(size.x * 0.5 + 0.1, size.z * 0.5 * absf((s["xf"] as Transform3D).basis.z.y) + size.z * 0.36)
			(asm.levels[_level_at(asm, c.y)]["holes"] as Array).append(Rect2(Vector2(c.x, c.z) - ext, ext * 2.0))
		kept.append(s)
	if out.is_empty():
		asm.interior = null
		return out

	asm.saved_solids = it.solids
	it.solids = kept
	for part: String in ["DrywallWalls", "WoodTrim"]:
		if it.buffers.has(part):
			asm.saved_buffers[part] = it.buffers[part]
	it.buffers["DrywallWalls"] = PackedFloat32Array()
	# Baseboards and door casings would be buried in the thicker walls: this assembly draws its own
	if asm.saved_buffers.has("WoodTrim"):
		var src: PackedFloat32Array = asm.saved_buffers["WoodTrim"]
		var keep := PackedFloat32Array()
		for i in range(0, src.size(), 16):
			var p := inv * Vector3(src[i + 3], src[i + 7], src[i + 11])
			var on_wall := false
			for w: Dictionary in out:
				var r := Rect2(w["a"], Vector2.ZERO).expand(w["b"]).grow(0.13)
				if r.has_point(Vector2(p.x, p.z)) and _level_at(asm, p.y) == int(w["level"]):
					on_wall = true
					break
			if not on_wall:
				keep.append_array(src.slice(i, i + 16))
		it.buffers["WoodTrim"] = keep
	_refresh_interior(it)
	return out


func _refresh_interior(it: DetailedBuildingInteriors.Interior) -> void:
	if not is_instance_valid(detailed_interiors):
		return
	if is_instance_valid(it.body):
		it.body.queue_free()
		it.body = null
		detailed_interiors._spawn_solids(it)
	detailed_interiors._upload()


func _level_at(asm: Assembly, y: float) -> int:
	for i in range(asm.levels.size() - 1, 0, -1):
		if y > float(asm.levels[i]["base"]) + 0.06:
			return i
	return 0


func _entry_opening(asm: Assembly, plan: Dictionary, storey: float) -> Dictionary:
	# The builder opens the first window bay of the longest wall
	var hint := Vector2(0.0, asm.half.y)
	var doors: Array = plan.get("doors", [])
	if doors.size() > 1:
		hint = Vector2(float(doors[1][0]), float(doors[1][1]))
	var best: Array = []
	var best_score := INF
	for w: Array in asm.walls:
		var a: Vector2 = w[0]
		var b: Vector2 = w[1]
		var score := Geometry2D.get_closest_point_to_segment(hint, a, b).distance_to(hint) - 0.02 * a.distance_to(b)
		if a.distance_to(b) >= 3.0 and score < best_score:
			best_score = score
			best = w
	if best.is_empty():
		return {}
	var a: Vector2 = best[0]
	var b: Vector2 = best[1]
	var inward := _inward(asm.walls, best)
	var d := (b - a).normalized()
	if Vector2(d.y, -d.x).dot(inward) < 0.0:        # run the edge the way the builder did
		var t := a
		a = b
		b = t
		d = -d
	var length := a.distance_to(b)
	var bays := clampi(int(length / 4.2), 1, 4)
	var mid := 0.5 / float(bays)
	var hw := minf(0.297 / float(bays), 0.68 / length)
	var t0 := maxf(0.05, mid - hw)
	var t1 := minf(0.95, mid + hw)
	var at := a + d * (0.5 * (t0 + t1) * length)
	return {"pos": at, "dir": d, "width": (t1 - t0) * length, "y0": 0.0, "y1": storey * 0.78, "out": -inward, "inset": SHELL_T * 0.5}


## White panels behind the part of a window that rises above the ceiling line, so the attic stays hidden.
func _cover_tall_windows(asm: Assembly, openings: Array[Dictionary]) -> void:
	for o in openings:
		var lv := asm.levels[_level_at(asm, 0.5 * (float(o["y0"]) + float(o["y1"])))]
		var y := float(lv["ceil"]) - 0.03
		if float(o["y1"]) > y + 0.02:
			var out: Vector2 = o["out"]
			var at: Vector2 = (o["pos"] as Vector2) - out * (SHELL_T + 0.015)
			_add_box(asm, "trim", Vector3(at.x, 0.5 * (y + float(o["y1"]) + 0.1), at.y), _facing(out),
				Vector3(float(o["width"]) + 0.16, float(o["y1"]) + 0.1 - y, 0.03))


# ------------------------------------------------------------------------------ solid buildings

## Opens a compartment behind the facade nearest to the incident.
func _fit_solid_building(asm: Assembly, target: Vector3) -> Array:
	var r := asm.record
	var base := float(r[5]) + 0.5
	asm.transform = Transform3D(Basis(Vector3.UP, float(r[4])), Vector3(float(r[0]), base, float(r[1])))
	var hb := Vector2(float(r[2]), float(r[3])) * 0.5
	var obb := AABB(Vector3(-hb.x, -5.0, -hb.y), Vector3(hb.x * 2.0, float(r[6]) - base + 8.0, hb.y * 2.0))
	var scan := _scan_shell(asm, obb, ["ChunkWall", "InnerWall"])
	var split := _own_loop(scan["walls"], hb)
	var outline := _join_corners(split[0], 0.0)
	var eave := float(scan["top"])
	if not _encloses(outline):
		outline = _rect_outline(hb)
		eave = float(r[6]) - base - 0.6
	eave = maxf(eave, 2.9)

	var want := asm.transform.affine_inverse() * Vector3(target.x, base, target.z)
	var zone := _best_zone(asm, outline, split[1], Vector2(want.x, want.z))
	var out: Vector2 = zone["out"]
	var old := asm.transform
	var centre: Vector2 = zone["centre"]

	# Re-centre the assembly on the compartment, +Z facing out of the facade
	asm.transform = old * Transform3D(_facing(out), Vector3(centre.x, 0.0, centre.y))
	asm.half = zone["half"]
	var to_new := asm.transform.affine_inverse() * old
	var moved: Array = []
	for w: Array in outline:
		var a := to_new * Vector3(w[0].x, 0.0, w[0].y)
		var b := to_new * Vector3(w[1].x, 0.0, w[1].y)
		moved.append([Vector2(a.x, a.z), Vector2(b.x, b.z)])
	asm.walls = _rect_outline(asm.half)
	asm.outline = moved

	# The ground mesh runs through the building: put the floor above it
	var floor_y := 0.08
	if _wd != null:
		for fx: float in [-1.0, 0.0, 1.0]:
			for fz: float in [-1.0, 0.0, 1.0]:
				var g := asm.transform * Vector3(asm.half.x * fx, 0.0, asm.half.y * fz)
				floor_y = maxf(floor_y, _wd.sample_height(g.x, g.z) + 0.06 - base)
	floor_y = clampf(floor_y, 0.08, maxf(0.08, eave - 2.75))
	var ceil_y := minf(floor_y - 0.08 + CEILING_HEIGHT, eave - 0.45)
	var roof := {"eave": eave, "peak": eave, "pitched": false, "rect": true}
	asm.levels.append({"base": floor_y - 0.08, "floor": floor_y, "ceil": ceil_y, "top": true, "roof": roof, "holes": []})

	# Door and windows cut through the facade
	var openings: Array[Dictionary] = []
	var w2 := asm.half.x - 0.2
	var bays: Array[float] = []
	for x: float in zone["bays"]:
		if absf(x) < w2 - 0.72:
			bays.append(x)
	# Door on the blank wall between two bays, or in place of a window when the room is too narrow
	var door_x := INF
	var bay_w: float = zone["bay_width"]
	for x: float in zone["bays"]:
		for c: float in [x - bay_w * 0.5, x + bay_w * 0.5]:
			if absf(c) < w2 - 0.75 and bay_w > 2.6 and absf(c + w2 * 0.45) < absf(door_x + w2 * 0.45):
				door_x = c
	var door_top := floor_y + DOOR_H + 0.09
	if door_x == INF:
		door_x = bays[0] if not bays.is_empty() else 0.0
		bays.erase(door_x)
		door_top = ceil_y - 0.10
	openings.append({"pos": Vector2(door_x, asm.half.y), "dir": Vector2.RIGHT, "width": 1.16, "y0": floor_y - 0.08,
		"y1": door_top, "out": Vector2(0.0, 1.0), "inset": 0.10})
	# Painted-on windows fill about 27-87 % of each storey of the facade texture
	var storey := eave / float(maxi(1, roundi(eave / 3.2)))
	var sill_y := clampf(storey * 0.33, floor_y + 0.30, floor_y + 1.0)
	var head_y := minf(maxf(storey * 0.82, sill_y + 0.9), ceil_y - 0.10)
	for x in bays.slice(0, 4):
		openings.append({"pos": Vector2(x, asm.half.y), "dir": Vector2.RIGHT, "width": minf(1.30, bay_w - 1.3) if bay_w > 2.6 else 0.9,
			"y0": sill_y, "y1": head_y, "out": Vector2(0.0, 1.0), "inset": 0.10})
	var holes: Array = []
	for o in openings:
		var hw := float(o["width"]) * 0.5
		holes.append(AABB(Vector3((o["pos"] as Vector2).x - hw, float(o["y0"]), asm.half.y - 0.45),
			Vector3(hw * 2.0, float(o["y1"]) - float(o["y0"]), 0.9)))
	_cut(asm, "ChunkWall", "vertical", holes)
	_cut(asm, "InnerWall", "vertical", holes)
	asm.openings = openings
	_add_entry_door(asm, openings[0])
	_outside_casing(asm, openings[0], Vector2(INF, 0.0))
	for i in range(1, openings.size()):
		_outside_casing(asm, openings[i], Vector2(storey * 0.26, storey * 0.88))
		_add_window(asm, openings[i])
		_window_frame(asm, openings[i])

	# Painted lining around the compartment, then the whole building as hollow walls with the same openings
	var top := minf(ceil_y + TILE_T + JOIST_D + ATTIC_VOID + 0.25, eave - 0.03)
	_build_shell_colliders(asm, asm.walls, floor_y - 0.3, top, openings, 0.20, 0.20)
	_build_shell_colliders(asm, moved, -0.5, float(r[6]) - base, openings, SHELL_T)
	_box_shape(asm.statics, to_new * Vector3(0.0, float(r[6]) - base - 0.15, 0.0), Vector3(hb.x * 2.0, 0.3, hb.y * 2.0), to_new.basis)
	_box_shape(asm.floors, Vector3(0.0, floor_y - 0.12, 0.0), Vector3(asm.half.x * 2.0 + 0.3, 0.24, asm.half.y * 2.0 + 0.3))
	var floor_mesh := MeshInstance3D.new()
	var fb := BoxMesh.new()
	fb.size = Vector3(asm.half.x * 2.0, 0.05, asm.half.y * 2.0)
	floor_mesh.mesh = fb
	floor_mesh.position = Vector3(0.0, floor_y - 0.025, 0.0)
	floor_mesh.material_override = _mats["floor"]
	floor_mesh.layers = RENDER_LAYER
	asm.add_child(floor_mesh)
	_add_stoop(asm, door_x, floor_y)

	var partitions := _default_partitions(asm, Rect2(-asm.half + Vector2(0.2, 0.2), asm.half * 2.0 - Vector2(0.4, 0.4)))
	_add_interior_door(asm, partitions, openings[0])
	return partitions


## Best rectangle behind one facade: roomy, close to the target and with a free doorstep.
func _best_zone(asm: Assembly, outline: Array, others: Array, target: Vector2) -> Dictionary:
	var best: Dictionary = {}
	for w: Array in outline:
		var a: Vector2 = w[0]
		var b: Vector2 = w[1]
		var length := a.distance_to(b)
		if length < 4.0:
			continue
		var n := _inward(outline, w)
		var d := (b - a) / length
		var near := clampf((target - a).dot(d), 0.0, length)
		for along: float in [near, length * 0.5, length * 0.25, length * 0.75]:
			for width: float in [14.4, 12.0, 9.6, 7.2, 4.8, 3.6]:
				if width > length - 0.3:
					continue
				var s := clampf(along, width * 0.5 + 0.15, length - width * 0.5 - 0.15)
				var depth := 10.8
				while depth >= 3.0:
					if _rect_inside(outline, others, a + d * s + n * (depth * 0.5 + 0.08), d * width * 0.5, n * depth * 0.5):
						break
					depth -= 0.6
				if depth < 3.0:
					continue
				var score := minf(width * depth, 110.0) * 0.4 - (a + d * s).distance_to(target)
				if score <= float(best.get("score", -INF)) + 0.01:
					continue
				var step := asm.transform * Vector3(a.x + d.x * s - n.x * 1.6, 0.0, a.y + d.y * s - n.y * 1.6)
				if _inside(outline, a + d * s - n * 1.2) or _inside_other_building(step, asm.record):
					score -= 80.0                       # the door would open into another wall
					if score <= float(best.get("score", -INF)):
						continue
				# Painted-on windows sit in the middle of bays about 3.2 m wide: real openings go in the same spots
				var bays := maxi(1, roundi(length / 3.2))
				var flip := 1.0 if d.dot(Vector2(-n.y, n.x)) > 0.0 else -1.0
				var bay_x: Array[float] = []
				for k in range(bays):
					bay_x.append(((float(k) + 0.5) * length / float(bays) - s) * flip)
				bay_x.sort()
				best = {"score": score, "centre": a + d * s + n * (depth * 0.5 + 0.02), "half": Vector2(width, depth) * 0.5,
					"out": -n, "bays": bay_x, "bay_width": length / float(bays)}
	if best.is_empty():
		# Odd footprint: use the middle of the block
		best = {"centre": Vector2.ZERO, "out": Vector2(0.0, 1.0), "bays": [] as Array[float], "bay_width": 3.2,
			"half": Vector2(maxf(float(asm.record[2]) * 0.5 - 0.3, 1.8), maxf(float(asm.record[3]) * 0.5 - 0.3, 1.8))}
	return best


func _rect_inside(outline: Array, others: Array, c: Vector2, hx: Vector2, hy: Vector2) -> bool:
	if not _inside(outline, c):
		return false
	var ring: Array[Vector2] = [c - hx - hy, c + hx - hy, c + hx + hy, c - hx + hy]
	for list: Array in [outline, others]:
		for w: Array in list:
			if Geometry2D.is_point_in_polygon(((w[0] as Vector2) + w[1]) * 0.5, ring):
				return false
			for i in range(4):
				if Geometry2D.segment_intersects_segment(w[0], w[1], ring[i], ring[(i + 1) % 4]) != null:
					return false
	return true


## Puts the edges of one loop in order, moves them inward and makes neighbours meet in exact corners.
func _join_corners(loop: Array, inset: float) -> Array:
	var left := loop.duplicate()
	if left.size() < 3:
		return loop
	var chain: Array = [left.pop_back()]
	while not left.is_empty():
		var end: Vector2 = chain[-1][1]
		var next := 0
		for i in range(left.size()):
			if (left[i][0] as Vector2).distance_to(end) < (left[next][0] as Vector2).distance_to(end):
				next = i
		if (left[next][0] as Vector2).distance_to(end) > 0.2:
			return loop
		chain.append(left[next])
		left.remove_at(next)
	var area := 0.0
	for e: Array in chain:
		area += (e[0] as Vector2).cross(e[1])
	var turn := 1.0 if area > 0.0 else -1.0
	var lines: Array = []                    # [point, direction]
	for e: Array in chain:
		var d := ((e[1] as Vector2) - (e[0] as Vector2)).normalized()
		lines.append([(e[0] as Vector2) + Vector2(-d.y, d.x) * turn * inset, d, (e[1] as Vector2) + Vector2(-d.y, d.x) * turn * inset])
	var corners: Array[Vector2] = []
	for i in range(lines.size()):
		var p: Array = lines[i]
		var q: Array = lines[(i + 1) % lines.size()]
		var hit: Variant = Geometry2D.line_intersects_line(p[0], p[1], q[0], q[1]) if absf((p[1] as Vector2).cross(q[1])) > 0.2 else null
		corners.append(hit if hit != null else ((p[2] as Vector2) + (q[0] as Vector2)) * 0.5)
	var out: Array = []
	for i in range(corners.size()):
		out.append([corners[i - 1], corners[i]])
	return out


## Splits scanned edges into closed loops. Returns [the loop that fills this footprint box, all other edges]:
## a large box can also contain sheds and neighbouring buildings.
func _own_loop(edges: Array, half: Vector2) -> Array:
	var left := edges.duplicate()
	var loops: Array = []
	while not left.is_empty():
		var run: Array = [left.pop_back()]
		var grew := true
		while grew:
			grew = false
			for i in range(left.size() - 1, -1, -1):
				for e: Array in run:
					if minf((left[i][0] as Vector2).distance_to(e[1]), (left[i][1] as Vector2).distance_to(e[0])) < 0.12:
						run.append(left[i])
						left.remove_at(i)
						grew = true
						break
		loops.append(run)
	var best := -1
	var best_miss := INF
	for i in range(loops.size()):
		var r := Rect2(loops[i][0][0], Vector2.ZERO)
		for e: Array in loops[i]:
			r = r.expand(e[0]).expand(e[1])
		var miss := absf(r.size.x - half.x * 2.0) + absf(r.size.y - half.y * 2.0)
		if miss < best_miss:
			best_miss = miss
			best = i
	if best < 0:
		return [[], []]
	var rest: Array = []
	for i in range(loops.size()):
		if i != best:
			rest.append_array(loops[i])
	return [loops[best], rest]


func _inside_other_building(p: Vector3, own: Array) -> bool:
	for list: Array in [_walkins, _obbs]:
		for b: Array in list:
			var dx := p.x - float(b[0])
			if absf(dx) > 200.0 or is_same(b, own):
				continue
			var dz := p.z - float(b[1])
			var c := cos(float(b[4]))
			var s := sin(float(b[4]))
			if absf(dx * c - dz * s) < float(b[2]) * 0.5 and absf(dx * s + dz * c) < float(b[3]) * 0.5:
				return true
	return false


func _add_stoop(asm: Assembly, x: float, floor_y: float) -> void:
	if _wd == null:
		return
	var run := 1.4
	var front := asm.transform * Vector3(x, 0.0, asm.half.y + run)
	var drop := floor_y - (_wd.sample_height(front.x, front.z) - asm.position.y)
	if drop < 0.16:
		return
	run = maxf(run, drop * 1.7)
	var tilt := atan2(drop, run)
	var b := Basis(Vector3.RIGHT, tilt)
	var size := Vector3(1.5, 0.16, Vector2(run, drop).length())
	var at := Vector3(x, floor_y - drop * 0.5, asm.half.y + run * 0.5) - b.y * 0.08
	_box_shape(asm.floors, at, size, b)
	_add_box(asm, "concrete", at, b, size)


## A cross wall with an open doorway and a second room behind it.
func _default_partitions(asm: Assembly, r: Rect2) -> Array:
	var out: Array = []
	if r.size.x < 4.2 or r.size.y < 2.6:
		return out
	var x := r.position.x + r.size.x * 0.58
	var y_open := r.position.y + r.size.y * 0.34
	_split_wall(out, Vector2(x, r.position.y), Vector2(x, r.end.y), y_open - r.position.y)
	if r.size.y > 6.0 and r.end.x - x > 2.4:
		var z := r.position.y + r.size.y * 0.56
		_split_wall(out, Vector2(x + WALL_T * 0.5, z), Vector2(r.end.x, z), (r.end.x - x) * 0.62)
	return out


func _split_wall(out: Array, a: Vector2, b: Vector2, door_at: float) -> void:
	var d := (b - a).normalized()
	var length := a.distance_to(b)
	var g0 := clampf(door_at - 0.47, 0.25, length - 1.2)
	out.append({"a": a, "b": a + d * g0, "level": 0, "y0": 0.0})
	out.append({"a": a + d * g0, "b": a + d * (g0 + 0.94), "level": 0, "y0": 2.10})
	out.append({"a": a + d * (g0 + 0.94), "b": b, "level": 0, "y0": 0.0})


# ------------------------------------------------------------------------------ outline helpers

func _rect_outline(h: Vector2) -> Array:
	return [[Vector2(-h.x, -h.y), Vector2(h.x, -h.y)], [Vector2(h.x, -h.y), Vector2(h.x, h.y)],
		[Vector2(h.x, h.y), Vector2(-h.x, h.y)], [Vector2(-h.x, h.y), Vector2(-h.x, -h.y)]]


## Even-odd test; the segments need no particular order.
func _inside(walls: Array, p: Vector2) -> bool:
	var odd := false
	for w: Array in walls:
		var a: Vector2 = w[0]
		var b: Vector2 = w[1]
		if (a.y > p.y) != (b.y > p.y) and p.x < (b.x - a.x) * (p.y - a.y) / (b.y - a.y) + a.x:
			odd = not odd
	return odd


func _wall_distance(walls: Array, p: Vector2) -> float:
	var best := INF
	for w: Array in walls:
		best = minf(best, Geometry2D.get_closest_point_to_segment(p, w[0], w[1]).distance_squared_to(p))
	return sqrt(best)


func _inward(walls: Array, w: Array) -> Vector2:
	var a: Vector2 = w[0]
	var b: Vector2 = w[1]
	var n := (b - a).normalized().orthogonal()
	return n if _inside(walls, (a + b) * 0.5 + n * 0.12) else -n


func _outline_area(walls: Array) -> float:
	# Edges from _scan_shell share the builder's direction, so the shoelace sum closes
	var s := 0.0
	for w: Array in walls:
		s += (w[0] as Vector2).cross(w[1])
	return absf(s) * 0.5


## True when the scanned edges form closed loops.
func _encloses(walls: Array) -> bool:
	if walls.size() < 3:
		return false
	for w: Array in walls:
		for i in range(2):
			var joined := false
			for v: Array in walls:
				if not is_same(v, w) and minf((v[0] as Vector2).distance_to(w[i]), (v[1] as Vector2).distance_to(w[i])) < 0.15:
					joined = true
					break
			if not joined:
				return false
	return true


## Half-length along local X of the horizontal roof ridge (0 for pyramidal/non-rect, h.x - 0.08 for pure gable,
## hip-inset ridge for rectangular hipped roofs matching add_realistic_roof in the world builder).
static func _struct_ridge_half_x(roof: Dictionary, half: Vector2) -> float:
	if not bool(roof.get("pitched", false)):
		return half.x
	var h := half + Vector2(0.42, 0.42)
	if roof.has("ridge"):
		return clampf(float(roof["ridge"]), 0.0, h.x)
	if bool(roof.get("gabled", false)):
		return maxf(0.25, h.x - 0.08)
	if bool(roof.get("rect", true)):
		return maxf(0.25, h.x - minf(h.x * 0.45, h.y * 0.72))
	return 0.0


## Height of the underside of the rendered roof, matching add_realistic_roof in the world builder.
func _roof_y(roof: Dictionary, half: Vector2, p: Vector2) -> float:
	var ye := float(roof["eave"])
	if not bool(roof.get("pitched", false)):
		return ye
	var h := half + Vector2(0.42, 0.42)
	var t := absf(p.y) / maxf(h.y, 0.05)
	if bool(roof.get("rect", true)):
		var ridge := _struct_ridge_half_x(roof, half)
		if h.x - ridge > 0.05:
			t = maxf(t, maxf(0.0, absf(p.x) - ridge) / (h.x - ridge))
	else:
		t = maxf(t, absf(p.x) / maxf(h.x, 0.05))
	return lerpf(float(roof["peak"]), ye, clampf(t, 0.0, 1.0))


## Basis with +Z along `n` (a plan direction) and +Y up.
func _facing(n: Vector2) -> Basis:
	var z := Vector3(n.x, 0.0, n.y).normalized()
	return Basis(Vector3.UP.cross(z), Vector3.UP, z)


# ============================================================================== assembly builders

func _batch(asm: Assembly, key: String) -> Batch:
	if not asm.batches.has(key):
		asm.batches[key] = Batch.new()
	return asm.batches[key]


func _seed_color(occlusion: float = 1.0) -> Color:
	return Color(0.0, 0.0, _rng.randf(), occlusion)


func _add_box(asm: Assembly, key: String, at: Vector3, b: Basis, size: Vector3, occlusion: float = 1.0) -> Array:
	var bt := _batch(asm, key)
	return [bt, bt.add(Transform3D(b * Basis.from_scale(size), at), _seed_color(occlusion))]


func _body(parent: Node3D, layer: int, nm: String) -> StaticBody3D:
	var sb := StaticBody3D.new()
	sb.name = nm
	sb.collision_layer = layer
	sb.collision_mask = 0
	parent.add_child(sb)
	return sb


## Every collision box goes through here: a narrow bay or a door head just under the ceiling can work out to nothing or less.
static func _solid_size(size: Vector3) -> Vector3:
	return Vector3(maxf(MIN_BOX, size.x), maxf(MIN_BOX, size.y), maxf(MIN_BOX, size.z))


func _box_shape(body: PhysicsBody3D, at: Vector3, size: Vector3, b: Basis = Basis.IDENTITY) -> CollisionShape3D:
	var cs := CollisionShape3D.new()
	var bx := BoxShape3D.new()
	bx.size = _solid_size(size)
	cs.shape = bx
	cs.transform = Transform3D(b.orthonormalized(), at)
	body.add_child(cs)
	return cs


func _add_part(asm: Assembly, kind: int, at: Vector3, b: Basis, size: Vector3, level: int, solid: Vector3 = Vector3.ZERO) -> Part:
	var p := _make_part(asm, kind, at, b, size, level)
	_register(asm, p, solid if solid != Vector3.ZERO else size)
	return p


func _make_part(asm: Assembly, kind: int, at: Vector3, b: Basis, size: Vector3, level: int) -> Part:
	var p := Part.new()
	p.kind = kind
	p.id = _next_id
	_next_id += 1
	p.asm = asm
	p.pos = at
	p.basis = b
	p.size = size
	p.level = level
	p.seed_f = _rng.randf()
	return p


## Gives a part its body and files it where swings and fire can find it. Zero `solid`: shapes are added later.
func _register(asm: Assembly, p: Part, solid: Vector3) -> void:
	p.body = StaticBody3D.new()
	p.body.name = "%s_%d" % [KIND_NAMES[p.kind], p.id]
	p.body.collision_layer = LAYER_WALL
	p.body.collision_mask = 0
	p.body.transform = Transform3D(p.basis, p.pos)
	p.body.set_meta("destructible_kind", KIND_NAMES[p.kind])
	p.body.set_meta("destructible_id", p.id)
	p.body.set_meta("building_id", asm.building_id)
	p.body.set_meta("destructible_part", p)
	if solid != Vector3.ZERO:
		_box_shape(p.body, Vector3.ZERO, solid)
	asm.add_child(p.body)
	asm.parts.append(p)
	var key := Vector2i(floori(p.pos.x / TILE), floori(p.pos.z / TILE))
	if not asm.grid.has(key):
		asm.grid[key] = []
	(asm.grid[key] as Array).append(p)


# ------------------------------------------------------------------------------ ceiling and attic

func _build_ceiling(asm: Assembly, lv: int) -> void:
	var level := asm.levels[lv]
	var y := float(level["ceil"])
	var joist_y := y + TILE_T + JOIST_D * 0.5
	var joist_top := y + TILE_T + JOIST_D
	var inset := SHELL_T if asm.source == "walkin" else 0.20
	var xs := _tile_lines(asm, true, inset)
	var zs := _tile_lines(asm, false, inset)
	level["joist_x"] = xs[0].x                  # joists line up with the sheet edges
	var columns: Array = []                 # [x0, x1, z min, z max] of the covered ceiling
	var holes: Array = level["holes"]
	var cell: Dictionary = {}               # Vector2i -> 1 tile, 2 stairwell

	for i in range(xs.size()):
		var x0: float = xs[i].x
		var x1: float = xs[i].y
		var z_min := INF
		var z_max := -INF
		for k in range(zs.size()):
			var z0: float = zs[k].x
			var z1: float = zs[k].y
			if not _tile_fits(asm.walls, x0, x1, z0, z1, inset):
				continue
			z_min = minf(z_min, z0)
			z_max = maxf(z_max, z1)
			var rect := Rect2(x0, z0, x1 - x0, z1 - z0)
			var in_hole := false
			for h: Rect2 in holes:
				in_hole = in_hole or h.has_point(rect.get_center()) or h.intersection(rect).get_area() > rect.get_area() * 0.3
			cell[Vector2i(i, k)] = 2 if in_hole else 1
			if in_hole:
				continue
			_build_tile(asm, lv, rect, y, joist_y, joist_top, k)
		if z_max > z_min:
			columns.append([x0, x1, z_min, z_max])
	# Finish the cut edges around a stairwell
	var depth := TILE_T + JOIST_D + 0.02
	for c: Vector2i in cell:
		if cell[c] != 2:
			continue
		var r := Rect2(xs[c.x].x, zs[c.y].x, xs[c.x].y - xs[c.x].x, zs[c.y].y - zs[c.y].x)
		for side: Vector2i in [Vector2i(1, 0), Vector2i(-1, 0), Vector2i(0, 1), Vector2i(0, -1)]:
			if int(cell.get(c + side, 0)) == 1:
				var at := r.get_center() + Vector2(side) * (r.size * 0.5 - Vector2(0.033, 0.033))
				var size := Vector3(0.024, depth, r.size.y) if side.x != 0 else Vector3(r.size.x, depth, 0.024)
				_add_box(asm, "trim", Vector3(at.x, y + depth * 0.5 - 0.004, at.y), Basis.IDENTITY, size)
	if bool(level["top"]) and not columns.is_empty():
		_build_attic(asm, level, columns, joist_top)


## Cell intervals along one axis: 4 ft sheets, broken at every wall line of the outline. The last sheet is ripped to fit, and
## the one before it too rather than leave a sliver.
func _tile_lines(asm: Assembly, along_x: bool, inset: float) -> Array[Vector2]:
	var marks: Array[float] = []
	var h := asm.half.x if along_x else asm.half.y
	marks.append(-h + inset)
	marks.append(h - inset)
	for w: Array in asm.walls:
		var a: Vector2 = w[0]
		var b: Vector2 = w[1]
		var c0 := a.x if along_x else a.y
		var c1 := b.x if along_x else b.y
		if absf(c0 - c1) < 0.12 and a.distance_to(b) > 0.5:
			for m: float in [c0 - inset, c0 + inset]:
				if m > -h + inset + 0.05 and m < h - inset - 0.05:
					marks.append(m)
	marks.sort()
	# Two wall ends on the same line differ by a few centimetres: keep one mark for both
	for i in range(marks.size() - 2, 0, -1):
		if marks[i] - marks[i - 1] < 0.15 or marks[-1] - marks[i] < 0.15:
			marks.remove_at(i)
	var out: Array[Vector2] = []
	for i in range(marks.size() - 1):
		var span := marks[i + 1] - marks[i]
		var from := marks[i]
		while marks[i + 1] - from > SHEET + 0.02:
			var w := SHEET if marks[i + 1] - from - SHEET > JOIST_OC - 0.02 else JOIST_OC * 2.0
			out.append(Vector2(from, from + w))
			from += w
		out.append(Vector2(from, marks[i + 1]))
	return out


func _tile_fits(walls: Array, x0: float, x1: float, z0: float, z1: float, inset: float) -> bool:
	for p: Vector2 in [Vector2((x0 + x1) * 0.5, (z0 + z1) * 0.5), Vector2(x0 + 0.03, z0 + 0.03), Vector2(x1 - 0.03, z0 + 0.03),
			Vector2(x0 + 0.03, z1 - 0.03), Vector2(x1 - 0.03, z1 - 0.03)]:
		if not _inside(walls, p) or _wall_distance(walls, p) < inset - 0.06:
			return false
	return true


func _build_tile(asm: Assembly, lv: int, r: Rect2, y: float, joist_y: float, joist_top: float, row: int) -> void:
	var c := r.get_center()
	var p := _add_part(asm, Kind.CEILING, Vector3(c.x, y + TILE_T * 0.5, c.y), Basis.IDENTITY, Vector3(r.size.x, TILE_T, r.size.y), lv)
	asm.tiles.append(p)
	p.main = _add_box(asm, "tile", p.pos, Basis.IDENTITY, p.size)
	# Ragged edge left on the neighbours once the tile is down. Quarter turns keep it from repeating.
	var flip := Basis(Vector3.UP, PI) if p.seed_f > 0.5 else Basis.IDENTITY
	var rim_xf := Transform3D(flip * Basis.from_scale(p.size), p.pos)
	var rb := _batch(asm, "tile_rim")
	p.rim = [rb, rb.add(rim_xf, _seed_color(), false), rim_xf]

	# The framing above is fixed now and drawn once a sheet near it comes down
	var x0: float = asm.levels[lv]["joist_x"]
	var k0 := ceili((r.position.x - x0) / JOIST_OC - 0.001)
	var k1 := ceili((r.end.x - x0) / JOIST_OC - 0.001)
	for k in range(k0, k1):
		p.joists.append(_add_member(asm, "joist", _fit("joist", Vector3(x0 + float(k) * JOIST_OC, joist_y, c.y), Basis.IDENTITY, Vector3(JOIST_W, JOIST_D, r.size.y + 0.002)), 0.55))
	var lying := Basis(Vector3.RIGHT, Vector3.BACK, Vector3.DOWN)       # unfaced side down, as seen from the room
	for k in range(k0 - 1, k1):
		var b0 := maxf(x0 + float(k) * JOIST_OC + 0.021, r.position.x)
		var b1 := minf(x0 + float(k + 1) * JOIST_OC - 0.021, r.end.x)
		if b1 - b0 > 0.10:
			p.fill.append(_add_member(asm, "batt", _fit("batt", Vector3((b0 + b1) * 0.5, y + TILE_T + 0.078, c.y), lying,
				Vector3(b1 - b0, r.size.y * 0.985, 0.14)), 0.65))
	if lv == 0 and asm.source == "walkin":
		# The rendered floor stops short of the walls: carry it to the edge, just below its surface
		_add_box(asm, "floor", Vector3(c.x, float(asm.levels[0]["floor"]) - 0.029, c.y), Basis.IDENTITY, Vector3(r.size.x, 0.05, r.size.y))
	if row % 2 == 0:
		for cable: Vector2 in [Vector2(0.16, 0.02), Vector2(0.24, 0.04)]:
			p.wires.append(_add_member(asm, "cable", Transform3D(Basis.from_scale(Vector3(r.size.x + 0.004, 1.0, 1.0)),
				Vector3(c.x, joist_y + cable.y, c.y + cable.x * r.size.y)), 0.6))
	if not bool(asm.levels[lv]["top"]):
		_add_box(asm, "deck", Vector3(c.x, joist_top + 0.009, c.y), Basis.IDENTITY, Vector3(r.size.x + 0.002, 0.018, r.size.y + 0.002), 0.35)


func _build_attic(asm: Assembly, level: Dictionary, columns: Array, joist_top: float) -> void:
	var roof: Dictionary = level["roof"]
	var x_lo: float = columns[0][0]
	var x_hi: float = columns[-1][1]
	var highest := 0.0
	var n := maxi(1, roundi((x_hi - x_lo) / JOIST_OC))
	var step := (x_hi - x_lo) / float(n)
	var ridge_prev := Vector3.INF
	for i in range(n + 1):
		var x := x_lo + step * float(i)
		var span := Vector2(INF, -INF)
		for c: Array in columns:
			if x >= float(c[0]) - 0.01 and x <= float(c[1]) + 0.01:
				span = Vector2(minf(span.x, float(c[2])), maxf(span.y, float(c[3])))
		if span.y <= span.x:
			continue
		var ridge_z := clampf(0.0, span.x + 0.5, span.y - 0.5)
		var ridge_y := minf(joist_top + ATTIC_VOID + 0.16, _roof_y(roof, asm.half, Vector2(x, ridge_z)) - 0.06)
		highest = maxf(highest, ridge_y)
		for side: float in [span.x, span.y]:
			var wall_y := minf(joist_top + 0.34, _roof_y(roof, asm.half, Vector2(x, side)) - 0.05)
			wall_y = minf(wall_y, ridge_y - 0.02)
			var a := Vector3(x, wall_y, side)
			var b := Vector3(x, ridge_y, ridge_z)
			# In short lengths, so a fire below chars only the part it reaches
			var n_len := maxi(1, roundi(a.distance_to(b) / 1.2))
			for k in range(n_len):
				_add_rafter(asm, a.lerp(b, float(k) / float(n_len)) + Vector3(0.0, -0.09, 0.0),
					a.lerp(b, float(k + 1) / float(n_len)) + Vector3(0.0, -0.09, 0.0), Vector2(JOIST_W, 0.14), 0.32)
			if i < n:
				var o := Vector3(step * 0.5, -0.008, 0.0)
				for k in range(n_len):
					asm.attic.append(_add_beam(asm, "deck", a.lerp(b, float(k) / float(n_len)) + o, a.lerp(b, float(k + 1) / float(n_len)) + o,
						Vector2(step + 0.004, 0.016), 0.2))
				# Knee wall: closes the eave between the ceiling and the rafter feet
				var foot := float(level["ceil"]) + BOARD_T
				if wall_y > foot + 0.02:
					asm.attic.append(_add_box(asm, "deck", Vector3(x + step * 0.5, 0.5 * (foot + wall_y), side + (0.035 if side == span.x else -0.035)), Basis.IDENTITY,
						Vector3(step + 0.004, wall_y - foot, 0.016), 0.2))
		var rp := Vector3(x, ridge_y - 0.11, ridge_z)
		if ridge_prev != Vector3.INF and absf(ridge_prev.z - ridge_z) < 0.3:
			_add_rafter(asm, ridge_prev, rp, Vector2(JOIST_W, JOIST_D), 0.2)
		ridge_prev = rp
	level["attic_y"] = highest
	_close_gables(asm, level, columns, joist_top)

	# Low eaves: the rendered soffit and ceiling slab sit inside this attic, so take them out
	if asm.source == "walkin" and highest > float(roof["eave"]) - 0.20:
		var boxes: Array = []
		for c: Array in columns:
			var last: AABB = boxes[-1] if not boxes.is_empty() else AABB()
			if not boxes.is_empty() and absf(last.position.z - float(c[2])) < 0.01 and absf(last.end.z - float(c[3])) < 0.01:
				last.size.x = float(c[1]) - last.position.x
				boxes[-1] = last
			else:
				boxes.append(AABB(Vector3(c[0], float(level["ceil"]) - 0.5, c[2]), Vector3(float(c[1]) - float(c[0]), 2.0, float(c[3]) - float(c[2]))))
		_cut(asm, "InnerRoof", "horizontal", boxes)
		_cut(asm, "InnerWall", "horizontal", boxes)


## Sheathing across the attic wherever the plan ends or steps, so there is no view out past the rafters.
func _close_gables(asm: Assembly, level: Dictionary, columns: Array, joist_top: float) -> void:
	var roof: Dictionary = level["roof"]
	var foot := float(level["ceil"]) + BOARD_T
	var marks: Array[float] = []
	for c: Array in columns:
		for x: float in [float(c[0]), float(c[1])]:
			if not marks.any(func(m: float) -> bool: return absf(m - x) < 0.02):
				marks.append(x)
	for x in marks:
		var spans: Array[Vector2] = []           # just before and just after x
		for probe: float in [x - 0.05, x + 0.05]:
			var span := Vector2(INF, -INF)
			for c: Array in columns:
				if probe > float(c[0]) and probe < float(c[1]):
					span = Vector2(minf(span.x, float(c[2])), maxf(span.y, float(c[3])))
			spans.append(span)
		var whole := Vector2(minf(spans[0].x, spans[1].x), maxf(spans[0].y, spans[1].y))
		if whole.y <= whole.x:
			continue
		var ridge_z := clampf(0.0, whole.x + 0.5, whole.y - 0.5)
		var ridge_y := minf(joist_top + ATTIC_VOID + 0.16, _roof_y(roof, asm.half, Vector2(x, ridge_z)) - 0.06)
		var n := maxi(1, ceili((whole.y - whole.x) / 0.3))
		var dz := (whole.y - whole.x) / float(n)
		for i in range(n):
			var z := whole.x + dz * (float(i) + 0.5)
			if z > spans[0].x and z < spans[0].y and z > spans[1].x and z < spans[1].y:
				continue                         # attic carries on at both sides
			# A little inside the plan, clear of the plastered wall that runs on up the gable
			var inward := -0.035 if z > spans[0].x and z < spans[0].y else 0.035
			var side := whole.x if z < ridge_z else whole.y
			var wall_y := minf(minf(joist_top + 0.34, _roof_y(roof, asm.half, Vector2(x, side)) - 0.05), ridge_y - 0.02)
			var top := lerpf(wall_y, ridge_y, clampf((z - side) / (ridge_z - side), 0.0, 1.0)) + 0.045     # into the deck
			if top > foot + 0.02:
				asm.attic.append(_add_box(asm, "deck", Vector3(x + inward, 0.5 * (foot + top), z), Basis.IDENTITY, Vector3(0.016, top - foot, dz + 0.004), 0.2))


## Box member from a to b. `section` is width across and depth.
func _add_beam(asm: Assembly, key: String, a: Vector3, b: Vector3, section: Vector2, occlusion: float) -> Array:
	var z := (b - a).normalized()
	var x := Vector3.UP.cross(z).normalized()
	if absf(z.y) > 0.99:
		x = Vector3.RIGHT
	return _add_box(asm, key, (a + b) * 0.5, Basis(x, z.cross(x), z), Vector3(section.x, section.y, a.distance_to(b)), occlusion)


func _add_rafter(asm: Assembly, a: Vector3, b: Vector3, section: Vector2, occlusion: float) -> void:
	var z := (b - a).normalized()
	var x := Vector3.UP.cross(z).normalized()
	var e := _add_member(asm, "joist", _fit("joist", (a + b) * 0.5, Basis(x, z.cross(x), z), Vector3(section.x, section.y, a.distance_to(b))), occlusion)
	asm.attic.append(e)
	asm.rafters.append(e)


## Uncovers joists, batts and cables around a spot in a ceiling, and the rafters over the top storey.
func _expose_ceiling(asm: Assembly, lp: Vector3, level: int) -> void:
	for q in _parts_near(asm, lp, 2.6):
		if q.kind != Kind.CEILING or q.level != level or q.exposed:
			continue
		q.exposed = true
		for e: Array in q.joists + q.fill + q.wires:
			_reveal([e[0], e[1]])
		_show_burn(q)
	if bool(asm.levels[level]["top"]) and not asm.rafters_shown:
		asm.rafters_shown = true
		for e: Array in asm.rafters:
			_reveal([e[0], e[1]])
		_reveal_structural_framing(asm)


# ============================================================================== wall blueprints

## Places a kit member. `at` is its middle and `size` its real size; kit origins sit at the bottom centre.
func _fit(key: String, at: Vector3, b: Basis, size: Vector3) -> Transform3D:
	return Transform3D(b * Basis.from_scale(size / (KIT[key][1] as Vector3)), at - b.y * size.y * 0.5)


## Framing is stored with the building but not drawn until something uncovers it.
func _add_member(asm: Assembly, key: String, xf: Transform3D, occlusion: float = 0.8) -> Array:
	var bt := _batch(asm, key)
	return [bt, bt.add(xf, Color(0.0, 0.0, _blue.randf(), occlusion), false)]


func _reveal(e: Array) -> void:
	(e[0] as Batch).move(int(e[1]), e[2] if e.size() > 2 else (e[0] as Batch).xfs[int(e[1])])


func _conceal(e: Array) -> void:
	(e[0] as Batch).hide(int(e[1]))


func _seed_blueprint(asm: Assembly, what: String, index: int, level: int) -> void:
	_blue.seed = hash("%s|%s|%d|%d" % [asm.building_id, what, index, level])


## Partition. w: {"a", "b": plan points, "level", "y0": 0 for a full wall, door-head height for a header}
func _build_wall(asm: Assembly, w: Dictionary, all: Array) -> void:
	var level := asm.levels[int(w["level"])]
	var a: Vector2 = w["a"]
	var b: Vector2 = w["b"]
	var length := a.distance_to(b)
	var base := float(level["floor"]) + float(w["y0"])
	var top := float(level["ceil"])
	var height := top - base
	if length < 0.06 or height < 0.06:
		return
	var header := float(w["y0"]) > 0.5
	var d := (b - a) / length
	var front := _facing(-d.orthogonal())                   # X runs from a to b
	var wall := WallPlan.new()
	wall.index = asm.plans.size()
	wall.frame = Transform3D(front, Vector3(a.x, 0.0, a.y))
	wall.length = length
	wall.y0 = base
	wall.y1 = top
	wall.level = int(w["level"])
	wall.header = header
	wall.face_z = {1: (WALL_T - BOARD_T) * 0.5, -1: -(WALL_T - BOARD_T) * 0.5}
	for q: Dictionary in all:                               # a doorway next to this end: jack and king stud
		if float(q["y0"]) > 0.5 and int(q["level"]) == wall.level and not header:
			for e: Vector2 in [q["a"], q["b"]]:
				wall.doubled[0] = wall.doubled[0] or e.distance_to(a) < 0.06
				wall.doubled[1] = wall.doubled[1] or e.distance_to(b) < 0.06
	_build_wall_blueprint(asm, wall)
	for p: Part in wall.studs + wall.upper:
		_register(asm, p, Vector3(JOIST_W, p.size.y, STUD_D))
	for c in range(wall.cols):
		for r in range(wall.rows.size()):
			for side: int in [1, -1]:
				_add_sheet(asm, wall, side, c, r)

	# Painted end caps double as door jambs; headers get a head jamb
	var at := func(s: float, y: float, off: float) -> Vector3:
		return wall.frame * Vector3(s, y, off)
	if header:
		_add_box(asm, "trim", at.call(length * 0.5, base - 0.009, 0.0), front, Vector3(length, 0.018, WALL_T + 0.03))
		for side: float in [1.0, -1.0]:
			_add_box(asm, "trim", at.call(length * 0.5, base + 0.045, side * (WALL_T * 0.5 + 0.008)), front, Vector3(length + 0.16, 0.09, 0.016))
	else:
		if int(w["level"]) > 0:                  # seen from below where a wall runs beside the stairwell
			_add_box(asm, "trim", at.call(length * 0.5, base - 0.006, 0.0), front, Vector3(length, 0.012, WALL_T + 0.012))
		for s: float in [-0.007, length + 0.007]:
			_add_box(asm, "trim", at.call(s, base + height * 0.5, 0.0), front, Vector3(0.014, height - 0.002, WALL_T + 0.012))


## Outside walls, and the walls of a compartment that do not stand on one. Each gets a plan per storey.
func _plan_outside_walls(asm: Assembly) -> void:
	for w: Array in asm.outline:
		asm.edges.append({"a": w[0], "b": w[1], "inward": _inward(asm.outline, w), "hull": true})
	if asm.source == "obb":
		for w: Array in asm.walls:
			var mid: Vector2 = ((w[0] as Vector2) + w[1]) * 0.5
			var d: Vector2 = ((w[1] as Vector2) - (w[0] as Vector2)).normalized()
			var on_hull := false
			for e: Array in asm.outline:
				if absf(d.dot(((e[1] as Vector2) - e[0]).normalized())) > 0.95 and Geometry2D.get_closest_point_to_segment(mid, e[0], e[1]).distance_to(mid) < 0.5:
					on_hull = true
			if not on_hull:
				asm.edges.append({"a": w[0], "b": w[1], "inward": _inward(asm.walls, w), "hull": false})
	for lv in asm.levels:
		asm.bands.append(Vector2(float(lv["floor"]), float(lv["ceil"])))
	if asm.source == "obb":
		var y := asm.bands[0].y + 0.35
		var top := float((asm.levels[0]["roof"] as Dictionary)["eave"]) - 0.1
		while y + 2.2 < top:
			asm.bands.append(Vector2(y, minf(y + 2.57, top)))
			y += 2.95
	for i in range(asm.edges.size()):
		for band in range(asm.levels.size()):
			_outside_plan(asm, i, band)


## The plan of one outside wall on one storey, or null for a stub of a wall. Storeys above an opened compartment are
## drawn up when first needed: the seed is the same, so the outcome is too.
func _outside_plan(asm: Assembly, edge: int, band: int) -> WallPlan:
	var key := Vector2i(edge, band)
	if asm.outside.has(key):
		return asm.outside[key]
	var e := asm.edges[edge]
	var out: Vector2 = -(e["inward"] as Vector2)
	var b := _facing(out)
	var along := Vector2(b.x.x, b.x.z)
	var from: Vector2 = e["a"] if ((e["b"] as Vector2) - e["a"]).dot(along) > 0.0 else e["b"]
	var wall := WallPlan.new()
	wall.exterior = true
	wall.hull = e["hull"]
	wall.index = edge
	wall.band = band
	wall.length = (e["a"] as Vector2).distance_to(e["b"])
	if wall.length < 0.3:
		asm.outside[key] = null
		return null
	wall.frame = Transform3D(b, Vector3(from.x, 0.0, from.y))
	wall.y0 = asm.bands[band].x
	wall.y1 = asm.bands[band].y
	wall.level = mini(band, asm.levels.size() - 1)
	wall.depth = (SHELL_T + 0.012) if asm.source == "walkin" else (0.22 if wall.hull else 0.20)
	wall.zc = -wall.depth * 0.5
	wall.face_z = {1: -0.010, -1: -wall.depth + BOARD_T * 0.5}
	if wall.hull:
		for o in asm.openings:
			var rel := (o["pos"] as Vector2) - from
			var s := rel.dot(along)
			if absf(rel.dot(out)) < 0.40 and absf(along.dot(o["dir"])) > 0.9 and s > 0.0 and s < wall.length \
					and float(o["y1"]) > wall.y0 + 0.05 and float(o["y0"]) < wall.y1 - 0.05:
				var hw := float(o["width"]) * 0.5
				var lo := Vector2(maxf(s - hw, 0.0), float(o["y0"]))
				wall.openings.append(Rect2(lo, Vector2(minf(s + hw, wall.length), float(o["y1"])) - lo))
		wall.openings.sort_custom(func(p: Rect2, q: Rect2) -> bool: return p.position.x < q.position.x)
	asm.outside[key] = wall
	_build_wall_blueprint(asm, wall)
	return wall


## Draws up the whole skeleton of a wall before anything touches it: plates, studs 16 inches on centre, king and jack
## studs, sill and header around each opening, and what is inside each stud bay. Seeded by building and wall alone, so the
## same wall always holds the same things in the same places. Nothing here is visible until a sheet comes off.
func _build_wall_blueprint(asm: Assembly, wall: WallPlan) -> void:
	_seed_blueprint(asm, "outside" if wall.exterior else "partition", wall.index, wall.band if wall.exterior else wall.level)
	asm.plans.append(wall)
	var b := wall.frame.basis
	var n := wall.length
	wall.cols = maxi(1, ceili((n - 0.05) / SHEET))
	var y := wall.y0
	while wall.y1 - y > SHEET + 0.04 and not wall.header:
		wall.rows.append(Vector2(y, y + SHEET))
		y += SHEET
	wall.rows.append(Vector2(y, wall.y1))

	# Plates, left out where a door or a tall window runs through them
	var lo := wall.y0 + PLATE_T
	var hi := wall.y1 - PLATE_T * 2.0
	_add_plates(asm, wall, wall.y0, PLATE_T)
	_add_plates(asm, wall, hi, PLATE_T * 2.0)
	if hi - lo < MIN_BOX:
		return                                              # a header under a low ceiling is all plates

	# Where the studs stand: [centre, foot, head]
	var marks: Array = [[0.019, lo, hi]]
	var k := 1
	while STUD_OC * float(k) < n - 0.06:
		marks.append([STUD_OC * float(k), lo, hi])
		k += 1
	if n > 0.08:
		marks.append([n - 0.019, lo, hi])
	if wall.doubled[0] and n > 0.2:
		marks.append([0.057, lo, hi])
	if wall.doubled[1] and n > 0.2:
		marks.append([n - 0.057, lo, hi])
	var upper: Array = []
	for o in wall.openings:
		var left := o.position.x
		var right := o.end.x
		var head_h := minf(0.184, hi - o.end.y)
		var kept: Array = []
		for m: Array in marks:
			var s := float(m[0])
			if s < left - 0.095 or s > right + 0.095:
				kept.append(m)
			elif s > left + 0.03 and s < right - 0.03:      # cripple studs keep the 16-inch layout
				if o.position.y - PLATE_T - lo > 0.10:
					kept.append([s, lo, o.position.y - PLATE_T])
				if hi - (o.end.y + head_h) > MIN_BOX:
					upper.append([s, o.end.y + head_h, hi])
		for j: Array in [[left - 0.019, minf(o.end.y, hi)], [right + 0.019, minf(o.end.y, hi)], [left - 0.057, hi], [right + 0.057, hi]]:
			if float(j[0]) > 0.0 and float(j[0]) < n:
				kept.append([j[0], lo, j[1]])
		marks = kept
		if head_h > 0.03:
			wall.members.append(_add_member(asm, "header", _fit("header", wall.at(0.5 * (left + right), o.end.y + head_h * 0.5), b,
				Vector3(right - left + 0.076, head_h, STUD_D))) + [left, right, "header"])
		if o.position.y - lo > 0.10:
			wall.members.append(_add_member(asm, "plate", _fit("plate", wall.at(0.5 * (left + right), o.position.y - PLATE_T * 0.5), b,
				Vector3(right - left, PLATE_T, STUD_D))) + [left, right, "sill"])
	if wall.header:                                         # partition over a doorway: the header is the wall
		var h := minf(0.184, hi - lo)
		wall.members.append(_add_member(asm, "header", _fit("header", wall.at(n * 0.5, lo + h * 0.5), b, Vector3(n, h, STUD_D))) + [0.0, n, "header"])
		marks = []
		if hi - lo - h > MIN_BOX:
			for s in range(1, ceili(n / STUD_OC)):
				upper.append([STUD_OC * float(s), lo + h, hi])
	marks.sort_custom(func(p: Array, q: Array) -> bool: return p[0] < q[0])
	var last := -1.0
	for m: Array in marks:
		if float(m[0]) - last > 0.03:
			last = m[0]
			wall.studs.append(_plan_stud(asm, wall, m))
	for m: Array in upper:
		wall.upper.append(_plan_stud(asm, wall, m))
	_fill_bays(asm, wall, lo, hi)


func _add_plates(asm: Assembly, wall: WallPlan, y: float, t: float) -> void:
	var from := 0.0
	for o: Rect2 in wall.openings + [Rect2(wall.length, -1e3, 1.0, 2e3)]:
		if o.position.y > y + t * 0.5 or o.end.y < y + t * 0.5:
			continue
		if o.position.x - from > 0.02:
			wall.members.append(_add_member(asm, "plate", _fit("plate", wall.at(0.5 * (from + o.position.x), y + t * 0.5), wall.frame.basis,
				Vector3(o.position.x - from, t, STUD_D))) + [from, o.position.x, "plate"])
		from = maxf(from, o.end.x)


## One stud with both of its fractured ends already decided: a low stump and what stays hanging from the top plate.
func _plan_stud(asm: Assembly, wall: WallPlan, m: Array) -> Part:
	var s := float(m[0])
	var h := float(m[2]) - float(m[1])
	var b := wall.frame.basis
	var p := _make_part(asm, Kind.STUD, wall.at(s, float(m[1]) + h * 0.5), b, Vector3(JOIST_W, h, STUD_D), wall.level)
	p.wall = wall
	p.s = s
	p.main = _add_member(asm, "stud", _fit("stud", p.pos, b, p.size))
	var low := minf(_blue.randf_range(0.10, 0.22), h * 0.4)
	var high := minf(_blue.randf_range(0.24, 0.40), h * 0.4)
	for e: Array in [[float(m[1]), low, 0.0], [float(m[2]), high, PI]]:
		var turn := Basis(Vector3.BACK, float(e[2]) + _blue.randf_range(-0.05, 0.05)) * Basis(Vector3.UP, PI if _blue.randf() < 0.5 else 0.0)
		p.stubs.append(_add_member(asm, "stub", Transform3D(b * turn * Basis.from_scale(Vector3(1.0, float(e[1]) / (KIT["stub"][1] as Vector3).y, 1.0)),
			wall.at(s, float(e[0])))))
	return p


## Decides what every stud bay holds: insulation in about 70 %, a cable and outlet box in every fourth, and a copper riser
## in the plumbing bays.
func _fill_bays(asm: Assembly, wall: WallPlan, lo: float, hi: float) -> void:
	var full: Array[StudBay] = []
	for i in range(wall.studs.size() - 1):
		var bay := StudBay.new()
		bay.s0 = wall.studs[i].s + 0.019
		bay.s1 = wall.studs[i + 1].s - 0.019
		bay.y0 = lo
		bay.y1 = hi
		var mid := bay.mid()
		for o in wall.openings:
			if mid > o.position.x and mid < o.end.x:
				bay.y1 = o.position.y - PLATE_T
		if bay.s1 - bay.s0 < 0.10 or bay.y1 - bay.y0 < 0.25:
			continue
		wall.bays.append(bay)
		if bay.y1 == hi and bay.s1 - bay.s0 > 0.25:
			full.append(bay)
	var wired := _blue.randi() % maxi(1, mini(4, full.size()))
	var plumbed := _blue.randi() % maxi(1, full.size())
	if plumbed % 4 == wired:
		plumbed += 1
	var has_riser := wall.index == 0 or _blue.randf() < 0.4
	for bay in wall.bays:
		var i := full.find(bay)
		var h := bay.y1 - bay.y0
		var w := bay.s1 - bay.s0
		var b := wall.frame.basis
		var insulated := _blue.randf() < 0.70
		if has_riser and i >= 0 and i == plumbed:
			insulated = false
			bay.pipe_s = bay.s0 + 0.13
			var count := maxi(1, roundi(h))
			var step := h / float(count)
			for k in range(count):
				bay.pipe.append(_add_member(asm, "pipe", Transform3D(b * Basis.from_scale(Vector3(1.0, step, 1.0)), wall.at(bay.pipe_s, bay.y0 + step * float(k)))))
			# After a breach: a bent stump, and the rest of the riser hanging out of the top plate
			var bend := _blue.randf_range(0.30, 0.55) * (1.0 if _blue.randf() < 0.5 else -1.0)
			bay.bent.append(bay.pipe[0].slice(0, 2) + [Transform3D(b * Basis(Vector3.BACK, bend) * Basis(Vector3.RIGHT, 0.35) * Basis.from_scale(Vector3(1.0, 0.42, 1.0)),
				wall.at(bay.pipe_s, bay.y0))])
			if count > 1:
				bay.bent.append(bay.pipe[-1].slice(0, 2) + [Transform3D(b * Basis(Vector3.BACK, PI - bend * 0.7) * Basis(Vector3.RIGHT, -0.3) * Basis.from_scale(Vector3(1.0, 0.45, 1.0)),
					wall.at(bay.pipe_s, bay.y1))])
		var is_wired := i >= 0 and i % 4 == wired and bay.pipe.is_empty()
		if insulated:
			var turned := Basis(Vector3.UP, PI) if not wall.exterior and _blue.randf() < 0.5 else Basis.IDENTITY       # kraft faces the room
			bay.batt.append(_add_member(asm, "batt", _fit("batt", wall.at(bay.mid(), bay.y0 + h * 0.5), b * turned, Vector3(w, h, 0.085))))
			if is_wired:                                    # split around the cable: the box stays in front of the wool
				var behind := (0.022 if wall.exterior else -0.022) * b.z
				(bay.batt[0][0] as Batch).xfs[int(bay.batt[0][1])] = _fit("batt", wall.at(bay.mid(), bay.y0 + h * 0.5) + behind, b * turned, Vector3(w, h, 0.042))
			var left := minf(_blue.randf_range(0.28, 0.55), h * 0.5)
			var hang := b * turned * Basis(Vector3.BACK, _blue.randf_range(-0.16, 0.16)) * Basis(Vector3.RIGHT, _blue.randf_range(-0.22, 0.22))
			bay.torn.append(_add_member(asm, "batt", _fit("batt", wall.at(bay.mid(), bay.y1 - left * 0.5), hang, Vector3(w * 0.9, left, 0.08))))
		if is_wired:
			# Nailed to a stud with the open front towards the room
			var flip := wall.exterior
			var s := bay.s1 if flip else bay.s0
			var foot := wall.y0 + 0.42 - 0.0475
			bay.wire_s = s + (-0.03 if flip else 0.03)
			bay.wire.append(_add_member(asm, "wirebox", Transform3D(b * (Basis(Vector3.UP, PI) if flip else Basis.IDENTITY), wall.at(s, foot))))
			var rest := bay.y1 - foot - 1.0
			if rest > 0.05:
				bay.wire.append(_add_member(asm, "cable", Transform3D(b * Basis(Vector3.UP * rest, Vector3.LEFT, Vector3.BACK),
					wall.at(s + (-0.005 if flip else 0.005), foot + 1.0 + rest * 0.5))))


# ------------------------------------------------------------------------------ sheets

func _sheet_cell(wall: WallPlan, c: int, r: int) -> Rect2:
	var s0 := SHEET * float(c)
	var s1 := wall.length if c == wall.cols - 1 else SHEET * float(c + 1)
	return Rect2(s0, wall.rows[r].x, s1 - s0, wall.rows[r].y - wall.rows[r].x)


static func _rect_minus(r: Rect2, hole: Rect2) -> Array[Rect2]:
	var h := r.intersection(hole)
	if h.size.x < 0.004 or h.size.y < 0.004:
		return [r]
	var out: Array[Rect2] = []
	for q: Rect2 in [Rect2(r.position, Vector2(h.position.x - r.position.x, r.size.y)), Rect2(h.end.x, r.position.y, r.end.x - h.end.x, r.size.y),
			Rect2(h.position.x, r.position.y, h.size.x, h.position.y - r.position.y), Rect2(h.position.x, h.end.y, h.size.x, r.end.y - h.end.y)]:
		if q.size.x > 0.02 and q.size.y > 0.02:
			out.append(q)
	return out


## The parts of a 4 x 4 ft cell that are wall and not window or door.
func _sheet_rects(wall: WallPlan, c: int, r: int) -> Array[Rect2]:
	var left: Array[Rect2] = [_sheet_cell(wall, c, r)]
	for o in wall.openings:
		var next: Array[Rect2] = []
		for q in left:
			next.append_array(_rect_minus(q, o))
		left = next
	return left


func _add_sheet(asm: Assembly, wall: WallPlan, side: int, c: int, r: int) -> void:
	var rects := _sheet_rects(wall, c, r)
	if rects.is_empty():
		return
	var box := rects[0]
	for q in rects:
		box = box.merge(q)
	var turn := Basis.IDENTITY if side > 0 else Basis(Vector3.UP, PI)
	var mid := box.get_center()
	var p := _make_part(asm, Kind.WALL, wall.frame * Vector3(mid.x, mid.y, float(wall.face_z[side])), wall.frame.basis * turn,
		Vector3(box.size.x, box.size.y, BOARD_T), wall.level)
	p.wall = wall
	p.cell_key = Vector3i(side, c, r)
	p.rects = rects
	wall.sheets[p.cell_key] = p
	_register(asm, p, Vector3.ZERO)
	_hang_sheet(asm, p)


## Draws the rectangles of a sheet and gives each a collider.
func _hang_sheet(asm: Assembly, p: Part) -> void:
	var wall := p.wall
	for e: Array in [p.main] + p.more:
		if not e.is_empty():
			(e[0] as Batch).drop(int(e[1]))
	p.main = []
	p.more = []
	for n in p.body.get_children():
		(n as CollisionShape3D).disabled = true
		n.queue_free()
	var inv := Transform3D(p.basis, p.pos).affine_inverse()
	for q in p.rects:
		var at := wall.frame * Vector3(q.get_center().x, q.get_center().y, float(wall.face_z[p.cell_key.x]))
		# The collider reaches into the cavity: 16 mm alone is easy to tunnel through
		_box_shape(p.body, inv * at + Vector3(0.0, 0.0, -0.015), Vector3(q.size.x, q.size.y, 0.05))
		var key := "panel"
		var t := BOARD_T
		if wall.exterior:
			key = "lining" if p.cell_key.x < 0 else "deck"  # the siding itself belongs to the rendered shell
			t = BOARD_T if p.cell_key.x < 0 else 0.012
		elif p.cell_key.z == 0 and not wall.header and absf(q.size.y - SHEET) < 0.01:
			key = "panel_base"
		var bt := _batch(asm, key)
		var e := [bt, bt.put(Transform3D(p.basis * Basis.from_scale(Vector3(q.size.x, q.size.y, t)), at), _seed_color())]
		if p.main.is_empty():
			p.main = e
		else:
			p.more.append(e)
	_show_burn(p)


## Outside walls are one solid shell until they are struck. This turns the given cells into sheets over real studs.
func _open_cells(asm: Assembly, wall: WallPlan, area: Rect2) -> void:
	var fresh := false
	for c in range(wall.cols):
		for r in range(wall.rows.size()):
			var key := Vector2i(c, r)
			if wall.built.has(key) or not _sheet_cell(wall, c, r).grow(-0.01).intersects(area):
				continue
			wall.built[key] = true
			fresh = true
			for q in _sheet_rects(wall, c, r):
				var hole := AABB(Vector3(q.position.x, q.position.y, -SHELL_T - 0.06), Vector3(q.size.x, q.size.y, SHELL_T + 0.14))
				_carve_colliders(asm.statics, wall.frame, hole)
				_carve_boxes(asm, "lining", wall.frame, hole)
			for side: int in [1, -1]:
				_add_sheet(asm, wall, side, c, r)
			var cell := _sheet_cell(wall, c, r).grow(0.03)
			for p in wall.studs:
				if p.body == null and not p.opened and p.s > cell.position.x and p.s < cell.end.x:
					_register(asm, p, Vector3(JOIST_W, p.size.y, STUD_D))
	if fresh:
		for key: Vector3i in wall.sheets:
			var p: Part = wall.sheets[key]
			p.cell = _scorch_index(asm, p.pos)
		for p in wall.studs:
			p.cell = _scorch_index(asm, p.pos)


## Cuts the rendered shell. cuts: [side, Rect2], side 1 street face, -1 room face, 0 both. One call, one mesh rebuild.
func _cut_faces(asm: Assembly, wall: WallPlan, cuts: Array) -> void:
	if not wall.hull:
		return
	var boxes: Array = []
	var outside := false
	for c: Array in cuts:
		var side: int = c[0]
		var q: Rect2 = c[1]
		var z0 := wall.zc if side > 0 else -wall.depth - 0.24
		var z1 := wall.zc if side < 0 else 0.36
		outside = outside or side >= 0
		boxes.append(AABB(Vector3(q.position.x, q.position.y, z0), Vector3(q.size.x, q.size.y, z1 - z0)))
	if outside:
		for shell_name: String in ["InnerWall", "ChunkWall", "InnerGlass", "AIChunk", "AIHero"]:
			_cut(asm, shell_name, "all", boxes, wall.frame)
	elif asm.source == "walkin" and not boxes.is_empty():
		_cut(asm, "InnerWall", "all", boxes, wall.frame)


## Shows the framing behind a stretch of wall.
func _expose(wall: WallPlan, s0: float, s1: float) -> void:
	for p: Part in wall.studs + wall.upper:
		if not p.exposed and p.s > s0 - 0.03 and p.s < s1 + 0.03:
			p.exposed = true
			if not p.opened:
				_reveal(p.main)
				_show_burn(p)
	for e: Array in wall.members:
		if float(e[3]) > s0 and float(e[2]) < s1 and not e[4] in ["", "shown"]:
			_reveal([e[0], e[1]])
			e[4] = "shown" if e[4] != "sill" else "sill"
	for bay in wall.bays:
		if not bay.shown and bay.mid() > s0 and bay.mid() < s1:
			bay.shown = true
			if not bay.ripped:
				for e: Array in bay.batt + bay.pipe + bay.wire:
					_reveal(e)


## Ragged board around everything that is open on one face, worked out afresh from the open area.
func _tear_edges(asm: Assembly, wall: WallPlan, side: int) -> void:
	for e: Array in wall.edges[side]:
		(e[0] as Batch).drop(int(e[1]))
	(wall.edges[side] as Array).clear()
	var holes: Array = wall.open[side]
	if holes.is_empty():
		return
	var xs: Array[float] = []
	var ys: Array[float] = []
	for h: Rect2 in holes + wall.openings:
		for v: Array in [[xs, h.position.x], [xs, h.end.x], [ys, h.position.y], [ys, h.end.y]]:
			var list: Array[float] = v[0]
			var at := float(v[1])
			if not list.any(func(q: float) -> bool: return absf(q - at) < 0.004):
				list.append(at)
	xs.sort()
	ys.sort()
	var covers := func(list: Array, x: float, y: float) -> bool:
		for h: Rect2 in list:
			if x > h.position.x and x < h.end.x and y > h.position.y and y < h.end.y:
				return true
		return false
	# 1 = open, 2 = window or door, 0 = board, 3 = the shell carries on past floor or ceiling, hollow
	var state := func(x: float, y: float) -> int:
		if covers.call(wall.openings, x, y):
			return 2
		return 1 if covers.call(holes, x, y) else (2 if x < 0.0 or x > wall.length else (0 if y > wall.y0 and y < wall.y1 else (3 if wall.exterior else 2)))
	for upright: bool in [true, false]:
		var across: Array[float] = xs if upright else ys
		var along: Array[float] = ys if upright else xs
		for line in across:
			for dir: float in [1.0, -1.0]:                      # which way the open side lies
				var from := INF
				var bare := false
				for i in range(along.size()):
					var hit := false
					if i + 1 < along.size():
						var m := 0.5 * (along[i] + along[i + 1])
						var inner := Vector2(line + dir * 0.005, m) if upright else Vector2(m, line + dir * 0.005)
						var outer := Vector2(line - dir * 0.005, m) if upright else Vector2(m, line - dir * 0.005)
						var beyond: int = state.call(outer.x, outer.y)
						hit = state.call(inner.x, inner.y) == 1 and (beyond == 0 or beyond == 3)
						bare = beyond == 3 if hit else bare
					if hit and from == INF:
						from = along[i]
					elif not hit and from != INF:
						_add_torn_run(asm, wall, side, upright, line, dir, from, along[i], bare)
						from = INF


func _add_torn_run(asm: Assembly, wall: WallPlan, side: int, upright: bool, line: float, dir: float, from: float, to: float, bare: bool) -> void:
	var into := Vector3(dir, 0.0, 0.0) if upright else Vector3(0.0, dir, 0.0)
	var face := Vector3(0.0, 0.0, float(side))
	var b := wall.frame.basis * Basis(into.cross(face), into, face)
	var spot := func(t: float, back: float, z: float) -> Vector3:
		return wall.frame * (Vector3(line - dir * back, t, z) if upright else Vector3(t, line - dir * back, z))
	var n := maxi(1, roundi((to - from) / 0.6))
	var bt := _batch(asm, "sheet")
	for i in range(0 if bare else n):
		var t := lerpf(from, to, (float(i) + 0.5) / float(n))
		var deep := 0.75 + 0.5 * absf(fposmod(t * 7.31 + line * 3.77, 1.0))
		(wall.edges[side] as Array).append([bt, bt.put(Transform3D(b * Basis.from_scale(Vector3((to - from) / float(n) / 0.6, deep, 1.0)),
			spot.call(t, 0.003, float(wall.face_z[side]))), Color(0.0, 0.0, fposmod(t * 3.1, 1.0), 1.0))])
	if wall.exterior:
		# Sheathing, siding and plaster make up the rest of the thickness outside the studs
		var t0 := 0.0 if side > 0 else -wall.depth
		var t1 := wall.zc + float(side) * STUD_D * 0.5
		var pb := _batch(asm, "plate")
		(wall.edges[side] as Array).append([pb, pb.put(_fit("plate", spot.call(0.5 * (from + to), 0.006, 0.5 * (t0 + t1)), b,
			Vector3(to - from, 0.012, absf(t1 - t0) - 0.004)), Color(0.0, 0.0, 0.4, 0.8))])


# ------------------------------------------------------------------------------ breaching

## Called when a stud goes. Two neighbours down with at least 0.85 m between what still stands: a way through.
func _check_passage(asm: Assembly, wall: WallPlan, p: Part, dir: Vector3) -> void:
	var i := wall.studs.find(p)
	if i < 0:
		return
	var a := i
	var b := i
	while a > 0 and wall.studs[a - 1].opened and not _doorway_after(wall, a - 1):
		a -= 1
	while b < wall.studs.size() - 1 and wall.studs[b + 1].opened and not _doorway_after(wall, b):
		b += 1
	if b == a:
		return
	var s0 := 0.04 if a == 0 else (wall.studs[a].s - 0.019 if _doorway_after(wall, a - 1) else wall.studs[a - 1].s + 0.019)
	var s1 := wall.length - 0.04 if b == wall.studs.size() - 1 else (wall.studs[b].s + 0.019 if _doorway_after(wall, b) else wall.studs[b + 1].s - 0.019)
	if s1 - s0 >= MIN_PASSAGE:
		_open_gap(asm, wall, s0, s1, minf(wall.y0 + 2.08, wall.y1 - 0.12), dir)


func _doorway_after(wall: WallPlan, i: int) -> bool:
	if i < 0 or i + 1 >= wall.studs.size():
		return false
	var mid := 0.5 * (wall.studs[i].s + wall.studs[i + 1].s)
	for o in wall.openings:
		if mid > o.position.x and mid < o.end.x and o.position.y < wall.y0 + 0.15:
			return true
	return false


func _gap_at(wall: WallPlan, s: float) -> bool:
	for g in wall.gaps:
		if s > g.position.x - 0.05 and s < g.end.x + 0.05:
			return true
	return false


## Opens a hole right through a wall between two standing studs. Returns its middle in world space.
func _open_gap(asm: Assembly, wall: WallPlan, s0: float, s1: float, y1: float, dir: Vector3) -> Vector3:
	var hole := Rect2(s0, wall.y0, s1 - s0, y1 - wall.y0)
	var mid := asm.global_transform * wall.at(hole.get_center().x, hole.get_center().y)
	var widened := false
	for g in wall.gaps:
		if g.grow(0.02).encloses(hole):
			return mid
		widened = widened or g.intersects(hole)
	wall.gaps.append(hole)
	if wall.exterior:
		_open_cells(asm, wall, hole)
		var deep := AABB(Vector3(hole.position.x, hole.position.y, -SHELL_T - 0.24), Vector3(hole.size.x, hole.size.y, SHELL_T + 0.60))
		_carve_colliders(asm.statics, wall.frame, deep)
		_carve_boxes(asm, "trim", wall.frame, deep)
		var inv := wall.frame.affine_inverse()
		for p in asm.windows + asm.doors:                       # openings that were in the way
			if not deep.grow(0.12).has_point(inv * p.pos) or not wall.hull:
				continue
			if p.kind == Kind.WINDOW:
				_shatter(p, Vector3.ZERO, 0.0)
				_conceal(p.rim)
			else:
				_force_door(p, dir)
				p.hinge.visible = false
				_disable_body(p)
		if not widened:
			_back_gap(asm, wall, hole)
		asm.breaches.append({"edge": wall.index, "s": hole.get_center().x, "w": hole.size.x, "y0": hole.position.y, "y1": hole.end.y,
			"frame": Transform3D(wall.frame.basis, wall.at(hole.get_center().x, hole.position.y) - wall.frame.basis.z * wall.zc)})
	var cuts: Array = [[0, hole]]
	for key: Vector3i in wall.sheets:
		for q in _clip_sheet(asm, wall.sheets[key], hole):
			cuts.append([key.x, q])
	_cut_faces(asm, wall, cuts)
	for side: int in [1, -1]:
		(wall.open[side] as Array).append(hole)
	_expose(wall, s0, s1)
	for e: Array in wall.members:
		if e[4] == "sill" and float(e[2]) < s1 - 0.1 and float(e[3]) > s0 + 0.1:
			_conceal(e)
			e[4] = ""
			for p in wall.studs:                                # cripples no longer have anything to hang from
				if p.opened and p.s > float(e[2]) and p.s < float(e[3]):
					_conceal(p.stubs[1])
	for bay in wall.bays:
		if bay.mid() > s0 and bay.mid() < s1:
			_rip_bay(asm, wall, bay)
	for side: int in [1, -1]:
		_tear_edges(asm, wall, side)
	return mid


## A building with no interior behind this wall gets a bare room, so the hole does not look into nothing.
func _back_gap(asm: Assembly, wall: WallPlan, hole: Rect2) -> void:
	if asm.source != "obb":
		return
	var x := hole.get_center().x
	var frame := Transform3D(wall.frame.basis, wall.frame * Vector3(x, hole.position.y, 0.0))
	if wall.hull:
		var q := frame * Vector3(0.0, 0.5, -1.0)
		if not _inside(asm.walls, Vector2(q.x, q.z)):
			_add_bare_room(asm, frame, hole.size.x, hole.size.y)
	else:
		var q := frame * Vector3(0.0, 0.5, 1.0)
		if _inside(asm.outline, Vector2(q.x, q.z)):
			_add_bare_room(asm, Transform3D(frame.basis * Basis(Vector3.UP, PI), frame * Vector3(0.0, 0.0, -wall.depth)), hole.size.x, hole.size.y)


## Takes a hole out of a sheet. Returns the slivers that came down with it.
func _clip_sheet(asm: Assembly, p: Part, hole: Rect2) -> Array[Rect2]:
	if p.opened:
		return []
	var left: Array[Rect2] = []
	var area := 0.0
	var cut := false
	for q in p.rects:
		var rest := _rect_minus(q, hole)
		cut = cut or rest.size() != 1 or rest[0] != q
		left.append_array(rest)
	if not cut:
		return []
	for q in left:
		area += q.get_area()
	if area < 0.12:                                             # a sliver would not stay up
		(p.wall.open[p.cell_key.x] as Array).append_array(p.rects)
		_open_part(p)
		return left
	p.rects = left
	_hang_sheet(asm, p)
	return []


## Torn open: the insulation is mostly gone, the riser is bent over and the cable is down.
func _rip_bay(asm: Assembly, wall: WallPlan, bay: StudBay) -> void:
	if bay.ripped:
		return
	bay.ripped = true
	for e: Array in bay.batt + bay.pipe + bay.wire:
		_conceal(e)
	for e: Array in bay.torn + bay.bent:
		_reveal(e)
	if not bay.batt.is_empty():
		_spawn_debris("batt", asm.global_transform * wall.at(bay.mid(), bay.y0 + 0.9), Vector3(_rng.randf_range(-0.5, 0.5), 0.3, _rng.randf_range(-0.5, 0.5)), 0.85)
	if not bay.pipe.is_empty():
		_burst_pipe(asm, wall, bay, 0.40, wall.frame.basis.z)
	if not bay.wire.is_empty():
		_arc_wire(asm, wall, bay, 0.9)


## A blade that lands on a riser or a cable inside an open bay. Returns "pipe", "wire" or "".
func _strike_services(asm: Assembly, wall: WallPlan, s: float, y: float, out: Vector3) -> String:
	for bay in wall.bays:
		if s < bay.s0 - 0.02 or s > bay.s1 + 0.02 or y > bay.y1 or not bay.shown or bay.ripped:
			continue
		if not bay.pipe.is_empty() and absf(s - bay.pipe_s) < 0.10:
			_burst_pipe(asm, wall, bay, y - wall.y0, out)
			return "pipe"
		if not bay.wire.is_empty() and absf(s - bay.wire_s) < 0.10 and y > wall.y0 + 0.30:
			return "wire" if _arc_wire(asm, wall, bay, y - wall.y0) else ""
	return ""


func _burst_pipe(asm: Assembly, wall: WallPlan, bay: StudBay, up: float, out: Vector3) -> void:
	if bay.leaked:
		return
	bay.leaked = true
	var at := asm.global_transform * (wall.at(bay.pipe_s, wall.y0 + up) + out * 0.03)
	var e := _mists[_mist_i]
	_mist_i = (_mist_i + 1) % _mists.size()
	_leaks = _leaks.filter(func(l: Dictionary) -> bool: return l["emitter"] != e)
	(e.process_material as ParticleProcessMaterial).direction = (asm.global_transform.basis * out + Vector3.UP * 0.25).normalized()
	e.global_position = at
	e.restart()
	e.emitting = true
	_leaks.append({"emitter": e, "until": _clock + LEAK_TIME, "asm": asm})
	_play("hiss", at, 0.0, _rng.randf_range(0.95, 1.05))


## False when this circuit is already dead.
func _arc_wire(asm: Assembly, wall: WallPlan, bay: StudBay, up: float) -> bool:
	if bay.arced or not asm.energized:
		return false
	bay.arced = true                                            # the breaker trips
	var at := asm.global_transform * wall.at(bay.wire_s, wall.y0 + up)
	_arcs.global_position = at
	_arcs.restart()
	_flash.global_position = at
	_flash_until = _clock + 0.38
	_play("arc", at, 2.0, _rng.randf_range(0.95, 1.1))
	return true


## Utilities cut or restored: a dead building throws no sparks when a cable is hit.
func set_building_energized(building_id: String, on: bool) -> void:
	for a in assemblies:
		if a.building_id == building_id:
			a.energized = on


## The swing traced into walls that have already lost a sheet on this side. Finds the stud it lands on, or the back of the
## far sheet. `limit` is how far along the swing something solid was met.
func _cavity_target(start: Vector3, dir: Vector3, reach: float, limit: float, tool_id: String) -> Dictionary:
	var best: Dictionary = {}
	var best_t := minf(reach, limit + 0.12)
	for asm in assemblies:
		var inv := asm.global_transform.affine_inverse()
		for wall in asm.plans:
			if (wall.open[1] as Array).is_empty() and (wall.open[-1] as Array).is_empty():
				continue
			var to_wall := wall.frame.affine_inverse() * inv
			var o := to_wall * start
			var d := to_wall.basis * dir
			if absf(d.z) < 0.08:
				continue
			var side := 1 if d.z < 0.0 else -1
			var t := (wall.zc + float(side) * STUD_D * 0.5 - o.z) / d.z
			if t < -0.05 or t > best_t:
				continue
			var q := o + d * t
			if not (wall.open[side] as Array).any(func(h: Rect2) -> bool: return h.has_point(Vector2(q.x, q.y))):
				continue
			var hit: Part = null
			if tool_id != "pike_pole":                          # a pike pole passes between studs
				var near := 0.25 if _gap_at(wall, q.x) else 0.47
				for p in wall.studs:
					if p.opened or not p.exposed or absf(p.pos.y - q.y) > p.size.y * 0.5 + 0.25:
						continue
					var ds := absf(p.s - q.x)
					if ds > 0.06 and not _sheet_open(wall, side, p.s, q.y):
						ds += 0.22                              # half of it is still behind the next sheet
					if ds < near:
						near = ds
						hit = p
			if hit == null:
				for key: Vector3i in wall.sheets:
					var p: Part = wall.sheets[key]
					if key.x == -side and not p.opened and p.rects.any(func(h: Rect2) -> bool: return h.has_point(Vector2(q.x, q.y))):
						hit = p
			if hit != null:
				best_t = t
				best = {"part": hit, "at": start + dir * t, "wall": wall, "s": q.x, "y": q.y, "side": side}
	return best


## Is the whole width of this stud uncovered on one side?
func _sheet_open(wall: WallPlan, side: int, s: float, y: float) -> bool:
	for x: float in [s - 0.03, s + 0.03]:
		if not (wall.open[side] as Array).any(func(h: Rect2) -> bool: return h.has_point(Vector2(x, clampf(y, h.position.y, h.end.y - 0.001)))):
			return false
	return true


# ------------------------------------------------------------------------------ shell, doors, windows

## Boxes along every outline edge with holes for the openings.
func _build_shell_colliders(asm: Assembly, walls: Array, y0: float, y1: float, openings: Array[Dictionary], thick: float, lining: float = 0.0) -> void:
	var paint_top := 0.0                     # board stops at the top ceiling; above it is bare attic
	for lv in asm.levels:
		paint_top = maxf(paint_top, float(lv["ceil"]) + BOARD_T)
	for w: Array in walls:
		var a: Vector2 = w[0]
		var b: Vector2 = w[1]
		var length := a.distance_to(b)
		if length < 0.15:
			continue
		var d := (b - a) / length
		var n := _inward(walls, w)
		var cuts: Array = []
		for o in openings:
			var rel: Vector2 = (o["pos"] as Vector2) - a
			var s := rel.dot(d)
			if absf(rel.dot(n)) < 0.40 and absf(d.dot(o["dir"])) > 0.9 and s > 0.0 and s < length:
				cuts.append([s - float(o["width"]) * 0.5, s + float(o["width"]) * 0.5, float(o["y0"]), float(o["y1"])])
		cuts.sort_custom(func(p: Array, q: Array) -> bool: return p[0] < q[0])
		var pieces: Array = []
		# Openings on different storeys overlap in plan, so split the wall at every opening edge
		var marks: Array[float] = [0.0, length]
		for c: Array in cuts:
			marks.append(clampf(c[0], 0.0, length))
			marks.append(clampf(c[1], 0.0, length))
		marks.sort()
		for i in range(marks.size() - 1):
			if marks[i + 1] - marks[i] < 0.01:
				continue
			var mid := 0.5 * (marks[i] + marks[i + 1])
			var y := y0
			var here := cuts.filter(func(c: Array) -> bool: return mid > float(c[0]) and mid < float(c[1]))
			here.sort_custom(func(p: Array, q: Array) -> bool: return p[2] < q[2])
			for c: Array in here:
				if float(c[2]) - y > 0.02:
					pieces.append([marks[i], marks[i + 1], y, float(c[2])])
				y = maxf(y, float(c[3]))
			if y1 - y > 0.02:
				pieces.append([marks[i], marks[i + 1], y, y1])
		for p: Array in pieces:
			var q := a + d * (0.5 * (float(p[0]) + float(p[1]))) + n * (thick * 0.5)
			var at := Vector3(q.x, 0.5 * (float(p[2]) + float(p[3])), q.y)
			var size := Vector3(float(p[1]) - float(p[0]), float(p[3]) - float(p[2]), thick)
			_box_shape(asm.statics, at, size, _facing(n))
			var painted := minf(float(p[3]), paint_top) - float(p[2])
			if lining > 0.0 and painted > 0.01:
				# Flush with the inner face, or the whole thickness when there is no rendered wall behind it
				var off := n * (thick * 0.5 if lining >= thick else thick * 0.5 + lining * 0.5)
				if lining >= thick:
					off = Vector2.ZERO
				_add_box(asm, "lining", Vector3(at.x + off.x, float(p[2]) + painted * 0.5, at.z + off.y), _facing(n), Vector3(size.x, painted, lining))


func _add_window(asm: Assembly, o: Dictionary) -> void:
	var out: Vector2 = o["out"]
	var q: Vector2 = (o["pos"] as Vector2) - out * float(o["inset"])
	var size := Vector3(float(o["width"]), float(o["y1"]) - float(o["y0"]), 0.008)
	var at := Vector3(q.x, 0.5 * (float(o["y0"]) + float(o["y1"])), q.y)
	var p := _add_part(asm, Kind.WINDOW, at, _facing(out), size, _level_at(asm, at.y), Vector3(size.x, size.y, 0.05))
	p.main = _add_box(asm, "glass", at, p.basis, size)
	var xf := Transform3D(p.basis * Basis.from_scale(size), at)
	var rb := _batch(asm, "glass_rim")
	p.rim = [rb, rb.add(xf, _seed_color(), false), xf]
	asm.windows.append(p)


## Trim on the street side. Head and apron boards reach over `cover` (low, high) to hide what is left of a
## painted-on window around the new opening. Doors pass INF as the low end: no apron.
func _outside_casing(asm: Assembly, o: Dictionary, cover: Vector2) -> void:
	var b := _facing(o["out"])
	var w := float(o["width"])
	var y0 := float(o["y0"])
	var y1 := float(o["y1"])
	var c: Vector2 = (o["pos"] as Vector2) + (o["out"] as Vector2) * 0.045
	for s: float in [-1.0, 1.0]:
		_add_box(asm, "trim", Vector3(c.x, 0.5 * (y0 + y1), c.y) + b.x * (s * (w * 0.5 + 0.06)), b, Vector3(0.14, y1 - y0 + 0.02, 0.05))
	var head := maxf(0.17, cover.y - y1)
	_add_box(asm, "trim", Vector3(c.x, y1 + head * 0.5 - 0.005, c.y), b, Vector3(w + 0.30, head, 0.06))
	if cover.x != INF:
		var apron := maxf(0.10, y0 - cover.x)
		_add_box(asm, "trim", Vector3(c.x, y0 - apron * 0.5, c.y), b, Vector3(w + 0.26, apron, 0.05))
		_add_box(asm, "trim", Vector3(c.x, y0 - 0.01, c.y), b, Vector3(w + 0.36, 0.05, 0.12))


func _window_frame(asm: Assembly, o: Dictionary) -> void:
	var out: Vector2 = o["out"]
	var b := _facing(out)
	var w := float(o["width"])
	var y0 := float(o["y0"])
	var y1 := float(o["y1"])
	var c: Vector2 = (o["pos"] as Vector2) - out * 0.08
	var mid := Vector3(c.x, 0.5 * (y0 + y1), c.y)
	for s: float in [-1.0, 1.0]:
		_add_box(asm, "trim", mid + b.x * (s * (w * 0.5 - 0.02)), b, Vector3(0.05, y1 - y0, 0.28))
		_add_box(asm, "trim", mid + Vector3.UP * (s * ((y1 - y0) * 0.5 - 0.02)), b, Vector3(w + 0.06, 0.05, 0.30))
	_add_box(asm, "trim", mid, b, Vector3(w, 0.035, 0.05))


func _add_entry_door(asm: Assembly, o: Dictionary) -> void:
	var out: Vector2 = o["out"]
	var q: Vector2 = (o["pos"] as Vector2) - out * float(o["inset"])
	var b := _facing(out)
	var floor_y := float(asm.levels[0]["floor"])
	var width := float(o["width"])
	var y1 := float(o["y1"])
	var dw := minf(clampf(width - 0.10, 0.76, 1.06), width)
	var at := Vector3(q.x, floor_y, q.y)
	# Fill whatever the door does not: sidelights become panels, and a panel closes the space above
	var side := (width - dw) * 0.5
	for s: float in [-1.0, 1.0]:
		if side < 0.005:
			break                                # the door fills a narrow opening by itself
		var c := at + b.x * (s * (dw * 0.5 + side * 0.5)) + Vector3.UP * (y1 - floor_y) * 0.5
		_add_box(asm, "trim", c, b, Vector3(side, y1 - floor_y, 0.16))
		_box_shape(asm.statics, c, Vector3(side, y1 - floor_y, 0.16), b)
	var head := y1 - (floor_y + DOOR_H)
	if head > 0.02:
		var c := at + Vector3.UP * (DOOR_H + head * 0.5)
		_add_box(asm, "trim", c, b, Vector3(dw, head, 0.14))
		_box_shape(asm.statics, c, Vector3(dw, head, 0.14), b)
	_add_box(asm, "deck", at + Vector3.DOWN * 0.03, b, Vector3(width, 0.062, 0.34))     # sill across the wall thickness
	_add_door(asm, at, b, dw, 0, Color(0.36, 0.10, 0.07))


## Closes the partition doorway farthest from the entry.
func _add_interior_door(asm: Assembly, partitions: Array, entry: Dictionary) -> void:
	var best: Dictionary = {}
	var far := -1.0
	var from: Vector2 = entry.get("pos", Vector2.ZERO)
	for w: Dictionary in partitions:
		var width: float = (w["a"] as Vector2).distance_to(w["b"])
		if int(w["level"]) != 0 or float(w["y0"]) < 1.9 or width < 0.7 or width > 1.25:
			continue
		var d := ((w["a"] as Vector2) + (w["b"] as Vector2)).distance_to(from * 2.0)
		if d > far:
			far = d
			best = w
	if best.is_empty():
		return
	var a: Vector2 = best["a"]
	var b: Vector2 = best["b"]
	var mid := (a + b) * 0.5
	_add_door(asm, Vector3(mid.x, float(asm.levels[0]["floor"]), mid.y), _facing((b - a).orthogonal().normalized()),
		a.distance_to(b) - 0.045, 0, Color(0.86, 0.84, 0.78))


func _add_door(asm: Assembly, foot: Vector3, b: Basis, width: float, level: int, tint: Color) -> void:
	var size := Vector3(width, DOOR_H - 0.02, 0.045)
	var p := _add_part(asm, Kind.DOOR, foot + Vector3.UP * (DOOR_H * 0.5), b, size, level, Vector3(width, size.y, 0.07))
	# Re-hang the body on a hinge at the door edge
	p.hinge = Node3D.new()
	p.hinge.name = "Hinge_%d" % p.id
	p.hinge.transform = Transform3D(b, p.pos - b.x * width * 0.5)
	asm.remove_child(p.body)
	asm.add_child(p.hinge)
	p.hinge.add_child(p.body)
	p.body.transform = Transform3D(Basis.IDENTITY, Vector3(width * 0.5, 0.0, 0.0))
	p.mat = (_mats["door"] as ShaderMaterial).duplicate() as ShaderMaterial
	p.mat.set_shader_parameter("base_color", tint)
	var mi := MeshInstance3D.new()
	mi.mesh = _door_mesh(size)
	mi.set_surface_override_material(0, p.mat)
	mi.set_surface_override_material(1, _mats["brass"])
	mi.layers = RENDER_LAYER
	mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF     # thin panels shadow themselves in stripes
	p.body.add_child(mi)
	asm.doors.append(p)


func _finish(asm: Assembly) -> void:
	var top := 0.0
	for lv in asm.levels:
		top = maxf(top, float(lv.get("attic_y", lv["ceil"])))
	var box := AABB(Vector3(-asm.half.x - 3.0, -2.0, -asm.half.y - 3.0), Vector3(asm.half.x * 2.0 + 6.0, top + 4.0, asm.half.y * 2.0 + 6.0))
	var setup_for: Dictionary = {
		"tile": ["tile", "board"], "tile_rim": ["tile_rim", "board_2s"], "panel": ["panel", "board"], "panel_base": ["panel_base", "board"],
		"deck": ["box", "deck"], "cable": ["romex", "romex_yellow"], "trim": ["box", "trim"],
		"lining": ["box", "lining"], "glass": ["box", "glass"], "glass_rim": ["glass_rim", "glass"], "concrete": ["box", "concrete"], "floor": ["box", "floor"],
		"struct_steel": ["box", "steel_struct"], "struct_gusset": ["box", "gusset_plate"],
		"struct_brick": ["box", "urm_brick"], "struct_deck": ["box", "struct_deck_mat"],
	}
	for key: String in KIT:
		setup_for[key] = [key, "frame"]
	for key: String in KIT.keys() + ["cable", "lining", "deck", "trim", "struct_steel", "struct_gusset", "struct_brick", "struct_deck"]:
		_batch(asm, key)                     # breaking in adds to these later
	asm.scorch_size = Vector2i((asm.half * 2.0 / CHAR_CELL).ceil())
	asm.scorch.resize(asm.scorch_size.x * asm.scorch_size.y * asm.levels.size())
	asm.attic_scorch.resize(asm.scorch_size.x * asm.scorch_size.y)
	for e: Array in asm.attic:
		var o := (e[0] as Batch).xfs[int(e[1])].origin
		var cx := clampi(int((o.x + asm.half.x) / CHAR_CELL), 0, asm.scorch_size.x - 1)
		e.append(clampi(int((o.z + asm.half.y) / CHAR_CELL), 0, asm.scorch_size.y - 1) * asm.scorch_size.x + cx)
	asm.ember.resize(asm.scorch.size())
	asm.wet.resize(asm.scorch.size())
	asm.aged_at = _clock
	for p in asm.parts:
		p.cell = _scorch_index(asm, p.pos)
	_upload_scorch(asm)
	var storey := 100.0 if asm.levels.size() < 2 else float(asm.levels[1]["base"]) - float(asm.levels[0]["base"])
	var own: Dictionary = {}
	for key: String in ["board", "board_2s", "trim", "lining", "deck", "frame"]:
		var m := (_mats[key] as ShaderMaterial).duplicate() as ShaderMaterial
		m.set_shader_parameter("state_map", asm.scorch_tex)
		m.set_shader_parameter("to_assembly", Projection(asm.global_transform.affine_inverse()))
		m.set_shader_parameter("state_area", Vector4(asm.half.x, asm.half.y, float(asm.scorch_size.x) * CHAR_CELL, float(asm.scorch_size.y) * CHAR_CELL))
		m.set_shader_parameter("state_levels", Vector3(float(asm.levels.size()), storey, float(asm.levels[0]["base"])))
		own[key] = m
	asm.mats = own
	asm.bounds = AABB(Vector3(-90.0, -4.0, -90.0), Vector3(180.0, top + 10.0, 180.0))     # breaches can be anywhere on a big building
	for key: String in asm.batches:
		var s: Array = setup_for[key]
		(asm.batches[key] as Batch).build("MM_" + key, _meshes[s[0]], own.get(s[1], _mats[s[1]]), asm, box,
			asm.source == "obb" and key in ["lining", "deck"])     # outer buildings cast no shadow, so sun would leak in


# ------------------------------------------------------------------------------ streamed colliders

func _detach_streamed_collider(asm: Assembly) -> void:
	if not is_instance_valid(streamer):
		return
	var table := streamer._cell_walkins if asm.source == "walkin" else streamer._cell_obbs
	var key := _stream_cell(asm)
	if table.has(key):
		(table[key] as Array).erase(asm.record)
		_rebuild_streamed_cell(asm)


func _stream_cell(asm: Assembly) -> Vector2i:
	return Vector2i(floori(float(asm.record[0]) / CollisionStreamer.CELL_SIZE), floori(float(asm.record[1]) / CollisionStreamer.CELL_SIZE))


func _rebuild_streamed_cell(asm: Assembly) -> void:
	var key := _stream_cell(asm)
	if streamer._loaded_cells.has(key):
		var old: Node = streamer._loaded_cells[key]
		if is_instance_valid(old):
			_silence_colliders(old)
			old.queue_free()
		streamer._loaded_cells[key] = streamer._build_cell(key)   # same frame, so nobody falls through


## The assembly is moved onto its building after these bodies were made, and Godot passes such moves on to the physics
## server at the end of the frame. Passing them on now makes the new shell solid where it stands within this frame.
func _arm_colliders(asm: Assembly) -> void:
	if asm.is_inside_tree():
		asm.statics.force_update_transform()
		asm.floors.force_update_transform()


## queue_free() only acts at the end of the frame. Until then the old walls would still stop rays and tools, so they leave
## the physics space right now, all shapes at once.
func _silence_colliders(root: Node) -> void:
	var bodies := root.find_children("*", "CollisionObject3D", true, false)
	if root is CollisionObject3D:
		bodies.append(root)
	for n: CollisionObject3D in bodies:
		n.collision_layer = 0
		n.collision_mask = 0
		if n is PhysicsBody3D:
			PhysicsServer3D.body_set_space(n.get_rid(), RID())
		elif n is Area3D:
			PhysicsServer3D.area_set_space(n.get_rid(), RID())


# ------------------------------------------------------------------------------ editing the rendered shell

func _shell_meshes(name_part: String) -> Array[MeshInstance3D]:
	var out: Array[MeshInstance3D] = []
	if not is_instance_valid(world_root):
		return out
	for n in world_root.find_children("*%s*" % name_part, "MeshInstance3D", true, false):
		if (n as MeshInstance3D).mesh != null:
			out.append(n)
	return out


## Reads the real outline, eave height and window panes of one building from the rendered meshes.
func _scan_shell(asm: Assembly, obb: AABB, wall_names: Array) -> Dictionary:
	var out := {"walls": [], "windows": [], "top": -INF}
	var grown := obb.grow(0.3)
	for wall_name: String in wall_names:
		for mi in _shell_meshes(wall_name):
			var to_local := asm.global_transform.affine_inverse() * mi.global_transform
			var near := to_local.affine_inverse() * grown
			if not near.intersects(mi.get_aabb()):
				continue
			for s in range(mi.mesh.get_surface_count()):
				var arr := mi.mesh.surface_get_arrays(s)
				var v: PackedVector3Array = arr[Mesh.ARRAY_VERTEX]
				var idx: PackedInt32Array = arr[Mesh.ARRAY_INDEX]
				for i in range(0, idx.size(), 3):
					if not near.has_point(v[idx[i]]):
						continue
					var t: Array[Vector3] = [to_local * v[idx[i]], to_local * v[idx[i + 1]], to_local * v[idx[i + 2]]]
					if not (grown.has_point(t[0]) and grown.has_point(t[1]) and grown.has_point(t[2])):
						continue
					# Only the foundation reaches a metre below grade: its bottom edges are the footprint
					for k in range(3):
						var a := t[k]
						var b := t[(k + 1) % 3]
						var c := t[(k + 2) % 3]
						if a.y < -1.0 and absf(a.y - b.y) < 0.04 and c.y > a.y + 0.5 and Vector2(a.x - b.x, a.z - b.z).length() > 0.15:
							out["walls"].append([Vector2(a.x, a.z), Vector2(b.x, b.z)])
							out["top"] = maxf(out["top"], c.y)
		if not (out["walls"] as Array).is_empty():
			break
	if asm.source != "walkin":
		return out

	var seen: Dictionary = {}
	for mi in _shell_meshes("InnerGlass"):
		var to_local := asm.global_transform.affine_inverse() * mi.global_transform
		var near := to_local.affine_inverse() * grown
		if not near.intersects(mi.get_aabb()):
			continue
		var original := _original_mesh(mi)
		for s in range(original.get_surface_count()):
			var arr := original.surface_get_arrays(s)
			var v: PackedVector3Array = arr[Mesh.ARRAY_VERTEX]
			var idx: PackedInt32Array = arr[Mesh.ARRAY_INDEX]
			for i in range(0, idx.size(), 3):
				if not near.has_point(v[idx[i]]):
					continue
				var a := to_local * v[idx[i]]
				var b := to_local * v[idx[i + 1]]
				var c := to_local * v[idx[i + 2]]
				if not (grown.has_point(a) and grown.has_point(b) and grown.has_point(c)):
					continue
				# Half of a rectangular pane: its two far corners span the whole pane
				var pair: Array[Vector3] = [a, b]
				for q: Array in [[b, c], [c, a]]:
					if (q[0] as Vector3).distance_to(q[1]) > pair[0].distance_to(pair[1]):
						pair = [q[0], q[1]]
				var mid := (pair[0] + pair[1]) * 0.5
				var key := Vector3i((mid * 10.0).round())
				var d := Vector2(pair[1].x - pair[0].x, pair[1].z - pair[0].z)
				if seen.has(key) or d.length() < 0.2:
					continue
				seen[key] = true
				out["windows"].append({"pos": Vector2(mid.x, mid.z), "dir": d.normalized(), "width": d.length(),
					"y0": minf(pair[0].y, pair[1].y), "y1": maxf(pair[0].y, pair[1].y)})
	# Move panes from mid-wall to the outline, which is how openings are described here
	var walls: Array = out["walls"]
	var on_wall: Array = []
	for w: Dictionary in out["windows"]:
		for e: Array in walls:
			var q := Geometry2D.get_closest_point_to_segment(w["pos"], e[0], e[1])
			var along := ((e[1] as Vector2) - (e[0] as Vector2)).normalized()
			if q.distance_to(w["pos"]) < 0.3 and absf(along.dot(w["dir"])) > 0.95:
				w["inset"] = q.distance_to(w["pos"])
				w["out"] = -_inward(walls, e)
				w["pos"] = q
				on_wall.append(w)
				break
	out["windows"] = on_wall
	return out


func _original_mesh(mi: MeshInstance3D) -> Mesh:
	var id := mi.get_instance_id()
	return _mesh_edits[id]["original"] if _mesh_edits.has(id) else mi.mesh


## mode: "drop" removes whole triangles inside a box; "vertical" and "horizontal" clip only faces of that kind.
## "all" clips everything. `frame` places the boxes when they do not line up with the assembly.
func _cut(asm: Assembly, name_part: String, mode: String, boxes: Array, frame: Transform3D = Transform3D.IDENTITY) -> void:
	for mi in _shell_meshes(name_part):
		var to_local := (asm.global_transform * frame).affine_inverse() * mi.global_transform
		var cuts: Array = []
		for b: AABB in boxes:
			var near := to_local.affine_inverse() * b
			if near.intersects(mi.get_aabb()):
				cuts.append({"to_local": to_local, "box": b, "near": near, "mode": mode})
		if cuts.is_empty():
			continue
		var id := mi.get_instance_id()
		if _mesh_edits.has(id) and not is_same(_mesh_edits[id]["result"], mi.mesh):
			# Another script cut stairwells or storefronts into it since: build on that mesh, not on a stale copy
			_mesh_edits.erase(id)
		if not _mesh_edits.has(id):
			_mesh_edits[id] = {"node": mi, "original": mi.mesh, "result": mi.mesh, "cuts": {}}
		var e: Dictionary = _mesh_edits[id]
		if not (e["cuts"] as Dictionary).has(asm.building_id):
			e["cuts"][asm.building_id] = []
		(e["cuts"][asm.building_id] as Array).append_array(cuts)
		if not asm.meshes.has(mi):
			asm.meshes.append(mi)
		_rebuild_mesh(e)


func _rebuild_mesh(e: Dictionary) -> void:
	var mi: MeshInstance3D = e["node"]
	var all: Array = []
	for k: String in e["cuts"]:
		all.append_array(e["cuts"][k])
	mi.mesh = e["original"] if all.is_empty() else _clip_mesh(e, all)
	e["result"] = mi.mesh


## These meshes span whole districts. The first cut sorts out the triangles of the neighbourhood, later ones only look there.
func _clip_mesh(e: Dictionary, cuts: Array) -> ArrayMesh:
	var src: Mesh = e["original"]
	var out := ArrayMesh.new()
	var reach: AABB = cuts[0]["near"]
	for c: Dictionary in cuts:
		reach = reach.merge(c["near"])
	if not e.has("area") or not (e["area"] as AABB).encloses(reach):
		e["area"] = reach.grow(14.0)
		e["split"] = []
		for s in range(src.get_surface_count()):
			var arr := src.surface_get_arrays(s)
			(e["split"] as Array).append([arr] + _split_triangles(arr, e["area"]))
	for s in range(src.get_surface_count()):
		var arr: Array = (e["split"][s][0] as Array).duplicate()      # the packed arrays inside copy themselves when changed
		var v: PackedVector3Array = arr[Mesh.ARRAY_VERTEX]
		var idx: PackedInt32Array = e["split"][s][2]
		var keep: PackedInt32Array = (e["split"][s][1] as PackedInt32Array).duplicate()
		var pieces: Array = []
		for i in range(0, idx.size(), 3):
			var a := v[idx[i]]
			var b := v[idx[i + 1]]
			var c := v[idx[i + 2]]
			var polys: Array = []
			var box := AABB(a, Vector3.ZERO).expand(b).expand(c)
			if box.grow(0.001).intersects(reach):
				polys = [[[a, Vector3(1, 0, 0)], [b, Vector3(0, 1, 0)], [c, Vector3(0, 0, 1)]]]
				var ny := absf((b - a).cross(c - a).normalized().y)
				for cut: Dictionary in cuts:
					if not box.grow(0.001).intersects(cut["near"]):
						continue
					var mode: String = cut["mode"]
					if (mode == "vertical" and ny > 0.5) or (mode == "horizontal" and ny < 0.99):
						continue
					if mode == "drop":
						var tl: Transform3D = cut["to_local"]
						var bx: AABB = cut["box"]
						if bx.has_point(tl * a) and bx.has_point(tl * b) and bx.has_point(tl * c):
							polys = []
						continue
					var next: Array = []
					for poly: Array in polys:
						next.append_array(_outside_box(poly, cut["to_local"], cut["box"]))
					polys = next
				if polys.size() != 1 or (polys[0] as Array).size() != 3 or not (polys[0][0][1] as Vector3).is_equal_approx(Vector3(1, 0, 0)):
					for poly: Array in polys:
						pieces.append([idx[i], idx[i + 1], idx[i + 2], poly])
					continue
			keep.append(idx[i])
			keep.append(idx[i + 1])
			keep.append(idx[i + 2])
		_append_pieces(arr, keep, pieces)
		if keep.is_empty():
			keep = PackedInt32Array([0, 0, 0])        # keeps surface numbers and material overrides aligned
		arr[Mesh.ARRAY_INDEX] = keep
		out.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arr)
		out.surface_set_material(s, src.surface_get_material(s))
	return out


## Index lists [out of reach, in reach] of `area`.
func _split_triangles(arr: Array, area: AABB) -> Array:
	var v: PackedVector3Array = arr[Mesh.ARRAY_VERTEX]
	var idx: PackedInt32Array = arr[Mesh.ARRAY_INDEX]
	var far := PackedInt32Array()
	var near := PackedInt32Array()
	var lo := area.position
	var hi := area.end
	for i in range(0, idx.size(), 3):
		var a := v[idx[i]]
		var b := v[idx[i + 1]]
		var c := v[idx[i + 2]]
		if (a.x < lo.x and b.x < lo.x and c.x < lo.x) or (a.x > hi.x and b.x > hi.x and c.x > hi.x) \
				or (a.z < lo.z and b.z < lo.z and c.z < lo.z) or (a.z > hi.z and b.z > hi.z and c.z > hi.z):
			far.append(idx[i])
			far.append(idx[i + 1])
			far.append(idx[i + 2])
		else:
			near.append(idx[i])
			near.append(idx[i + 1])
			near.append(idx[i + 2])
	return [far, near]


## Parts of a convex polygon outside an axis-aligned box. Corners are [position, source vertex weights].
func _outside_box(poly: Array, to_local: Transform3D, box: AABB) -> Array:
	var outside: Array = []
	var rest := poly
	for axis in range(3):
		for side: float in [-1.0, 1.0]:
			var lim := box.end[axis] if side > 0.0 else box.position[axis]
			var far: Array = []
			var near: Array = []
			for i in range(rest.size()):
				var p: Array = rest[i]
				var q: Array = rest[(i + 1) % rest.size()]
				var dp := ((to_local * (p[0] as Vector3))[axis] - lim) * side
				var dq := ((to_local * (q[0] as Vector3))[axis] - lim) * side
				(far if dp > 0.0 else near).append(p)
				if (dp > 0.0) != (dq > 0.0):
					var t := dp / (dp - dq)
					var m: Array = [(p[0] as Vector3).lerp(q[0], t), (p[1] as Vector3).lerp(q[1], t)]
					far.append(m)
					near.append(m)
			if near.size() < 3:
				return [poly]                         # no overlap with the box
			if far.size() >= 3:
				outside.append(far)
			rest = near
	return outside


func _append_pieces(arr: Array, keep: PackedInt32Array, pieces: Array) -> void:
	if pieces.is_empty():
		return
	var count := (arr[Mesh.ARRAY_VERTEX] as PackedVector3Array).size()
	for ch in range(Mesh.ARRAY_MAX):
		if ch == Mesh.ARRAY_INDEX or arr[ch] == null:
			continue
		var data: Variant = arr[ch]
		var stride := 0
		if data is PackedFloat32Array or data is PackedInt32Array or data is PackedByteArray:
			stride = int(data.size() / count)
		for pc: Array in pieces:
			for corner: Array in pc[3]:
				var w: Vector3 = corner[1]
				if stride == 0:
					data.append(data[pc[0]] * w.x + data[pc[1]] * w.y + data[pc[2]] * w.z)
				else:
					for k in range(stride):
						data.append(data[pc[0] * stride + k] * w.x + data[pc[1] * stride + k] * w.y + data[pc[2] * stride + k] * w.z)
		arr[ch] = data
	var at := count
	for pc: Array in pieces:
		var n: int = (pc[3] as Array).size()
		for k in range(1, n - 1):
			keep.append(at)
			keep.append(at + k)
			keep.append(at + k + 1)
		at += n


# ============================================================================== tools

## hit_pos may be the tool tip or the operator's eye: the swing is traced from there along hit_dir.
## Striking a building that is not active yet activates it. A blow on an outside wall reports "exterior": true.
func apply_tool_hit(hit_pos: Vector3, hit_dir: Vector3, tool_id: String, reach_m: float = 3.2) -> Dictionary:
	var miss := {"hit": false, "opened": false, "kind": "", "tool": tool_id}
	if hit_dir.length_squared() < 1e-6:
		return miss
	var dir := hit_dir.normalized()
	var reach := reach_m + (NY_HOOK_EXTRA_REACH if tool_id == "ny_hook" else 0.0)
	var fresh: Dictionary = {}
	if auto_activate_on_hit and tool_id in BREACH_TOOLS:
		fresh = _activate_struck(hit_pos, dir, reach)
	if assemblies.is_empty():
		return miss
	var found := _find_target(hit_pos, dir, tool_id, reach, fresh)
	var struck := ""                         # a pipe or cable in the way of the blade
	if found.has("wall") and not tool_id in ["pike_pole"]:
		struck = _strike_services(found["part"].asm, found["wall"], found["s"], found["y"], (found["wall"] as WallPlan).frame.basis.z * float(found["side"]))
	if found.is_empty():
		return miss
	if found.has("shell"):
		return _hit_shell(found["shell"], found["at"], dir, tool_id)
	var p: Part = found["part"]
	var at: Vector3 = found["at"]
	var range_v: Vector2 = (TOOLS.get(tool_id, OTHER_TOOL) as Array)[p.kind]
	var damage := _rng.randf_range(range_v.x, range_v.y)
	_make_current(p.asm)
	_damage(p, damage, at, dir)
	var opened := 1 if p.opened else 0
	if p.kind == Kind.CEILING and tool_id in HOOK_TOOLS and p.opened and _rng.randf() < (0.60 if tool_id == "ny_hook" else 0.45):
		# The hook often brings the next sheet down with it, on the operator's side
		var next := _neighbour_tile(p, hit_pos)
		if next != null:
			_open_ceiling(next, -dir)
			opened += 1
	elif p.kind == Kind.WALL and p.opened and p.wall != null:
		for q: Part in p.wall.sheets.values():
			if not q.opened and q.cell_key.x == p.cell_key.x and q.cell_key.y == p.cell_key.y:
				_set_integrity(q, q.integrity - 0.30)       # the sheet above or below cracks too
	return {
		"hit": true, "opened": p.opened, "panels_opened": opened, "kind": KIND_NAMES[p.kind], "tool": tool_id,
		"damage": damage, "integrity": p.integrity, "char_level": p.char_level, "position": at,
		"part_id": p.id, "building_id": p.asm.building_id,
		"passable": p.wall != null and _gap_at(p.wall, (p.wall.frame.affine_inverse() * (p.asm.global_transform.affine_inverse() * at)).x),
		"exterior": p.wall != null and p.wall.hull, "struck": struck,
	}


## `fresh` is what _activate_struck() returned: bodies added this frame are not in the physics space yet, so the
## blow that opened the building up is resolved from the geometry alone.
func _find_target(from: Vector3, dir: Vector3, tool_id: String, reach: float, fresh: Dictionary = {}) -> Dictionary:
	var stop := from + dir * reach
	var start := from - dir * 0.15
	var hit: Dictionary = {}
	var shell: Assembly = null               # the swing ended on this building's outside wall
	var from_outside := false
	var limit := INF                         # how far the swing gets before it meets something solid
	if not fresh.is_empty():
		if fresh.has("at"):
			hit = {"position": fresh["at"], "normal": -dir}
			stop = fresh["at"]
			shell = fresh["asm"]
			var lf := shell.global_transform.affine_inverse() * start
			from_outside = not _inside(shell.outline, Vector2(lf.x, lf.z))
	elif is_inside_tree():
		var q := PhysicsRayQueryParameters3D.create(start, stop, LAYER_WALL)
		q.hit_from_inside = true
		hit = get_world_3d().direct_space_state.intersect_ray(q)
		if not hit.is_empty():
			limit = start.distance_to(hit["position"])
		if not (tool_id in HOOK_TOOLS and dir.y > 0.6):
			var inside := _cavity_target(start, dir, reach + 0.15, limit, tool_id)
			if not inside.is_empty():
				return inside
		if not hit.is_empty():
			var body := hit["collider"] as Node
			if body.has_meta("destructible_part"):
				var p: Part = body.get_meta("destructible_part")
				if not p.opened and not (tool_id == "pike_pole" and p.kind == Kind.STUD):
					return {"part": p, "at": hit["position"]}
			elif body.get_parent() is Assembly and body == (body.get_parent() as Assembly).statics:
				shell = body.get_parent()
				var lf := shell.global_transform.affine_inverse() * start
				from_outside = not _inside(shell.outline, Vector2(lf.x, lf.z))
			stop = hit["position"]

	# The hook is raised until it meets the ceiling, so a roughly upward swing is enough
	if tool_id in HOOK_TOOLS and dir.y > 0.25:
		var tile := _tile_hit(start, dir, reach + 0.6)
		if not tile.is_empty():
			return tile

	# Glancing blow: nearest intact piece around the end of the swing, then around the start
	for probe: Vector3 in ([stop, from] if shell == null else [stop]):
		var best: Part = null
		var best_d := 0.55
		if shell != null:                                       # it landed on solid wall: the window beside it is not hit
			best_d = 0.30 if not fresh.is_empty() else 0.12
		for a in assemblies:
			var lp := a.global_transform.affine_inverse() * probe
			for p in _parts_near(a, lp, 1.6):
				if p.opened or (p.kind == Kind.STUD and (tool_id == "pike_pole" or not p.exposed)):
					continue
				if from_outside and a == shell and p.kind != Kind.DOOR and p.kind != Kind.WINDOW:
					continue                                    # a partition on the far side of this wall
				var d := p.distance(lp)
				if d < best_d:
					best_d = d
					best = p
		if best != null:
			return {"part": best, "at": probe if best_d < 0.05 else best.world_pos().lerp(probe, 0.5)}
	# A zero normal means the ray began inside the wall: the tool tip was already buried in it
	if shell != null and absf((hit["normal"] as Vector3).y) < 0.5:
		return {"shell": shell, "at": hit["position"]}
	return {}


## Opens up the building this swing lands on, if it is not active yet. Swings at thin air never activate anything.
## Returns {"asm", "at"} for a struck wall, {"asm"} from inside a house, {} when there was nothing to activate.
func _activate_struck(from: Vector3, dir: Vector3, reach: float) -> Dictionary:
	var at := from
	var near: Dictionary = {}
	var on_wall := false
	if is_inside_tree():
		var q := PhysicsRayQueryParameters3D.create(from - dir * 0.15, from + dir * reach, LAYER_WALL)
		q.hit_from_inside = true
		var hit := get_world_3d().direct_space_state.intersect_ray(q)
		if not hit.is_empty():
			var body := hit["collider"] as Node
			if body.has_meta("destructible_part") or body.get_parent() is Assembly:
				return {}
			at = hit["position"]
			on_wall = true
			near = _nearest_record(at)
	if near.is_empty():
		# Inside a walk-in house the ceiling has no collider until the house is active
		near = _nearest_record(from, true)
		if float(near["distance"]) > 0.0:
			return {}
	var rec: Array = near["record"]
	if rec.is_empty() or float(near["distance"]) > STRIKE_GAP or at.distance_to(from) > AUTO_ACTIVATE_DIST:
		return {}
	if at.y > float(rec[7] if near["walkin"] else rec[6]) + 1.0 or _is_furnished_shop(rec, near["walkin"]):
		return {}
	for a in assemblies:
		if is_same(a.record, rec):
			return {}
	activate_building_near(at)
	return {"asm": active, "at": at} if on_wall else {"asm": active}


# ============================================================================== outside walls

func _hit_shell(asm: Assembly, at: Vector3, dir: Vector3, tool_id: String) -> Dictionary:
	var inv := asm.global_transform.affine_inverse()
	var lp := inv * at
	var ld := inv.basis * dir
	var spot := _wall_spot(asm, Vector2(lp.x, lp.z), Vector2(ld.x, ld.z), 0.0, false)
	var wall: WallPlan = null
	if not spot.is_empty():
		wall = _outside_plan(asm, int(spot["edge"]), _band_at(asm, lp.y))
	if wall == null:
		return {"hit": false, "opened": false, "kind": "", "tool": tool_id}
	var q := wall.frame.affine_inverse() * lp
	var side := 1 if (wall.frame.basis.inverse() * ld).z < 0.0 else -1
	var cell := _nearest_cell(wall, side, q.x, clampf(q.y, wall.y0 + 0.02, wall.y1 - 0.02))
	if cell.x < 0:
		return {"hit": false, "opened": false, "kind": "", "tool": tool_id}
	var range_v: Vector2 = (TOOLS.get(tool_id, OTHER_TOOL) as Array)[Kind.WALL]
	var damage := _rng.randf_range(range_v.x, range_v.y) * SHELL_TOUGHNESS
	var key := Vector4i(asm.plans.find(wall), side, cell.x, cell.y)
	var left := maxf(0.0, float(asm.shell_hp.get(key, 1.0)) - damage)
	asm.shell_hp[key] = left
	_make_current(asm)
	var opened := left <= OPEN_AT
	var part_id := 0
	if opened:
		_open_cells(asm, wall, _sheet_cell(wall, cell.x, cell.y).grow(-0.05))
		var p: Part = wall.sheets[Vector3i(side, cell.x, cell.y)]
		part_id = p.id
		if side > 0:
			for i in range(3):
				_spawn_debris("masonry" if i < 2 else "timber", at - dir * 0.2 + Vector3(0.0, _rng.randf_range(-0.5, 0.4), 0.0),
					-dir * _rng.randf_range(0.6, 2.0) + Vector3(_rng.randf_range(-0.5, 0.5), 0.4, _rng.randf_range(-0.5, 0.5)), 0.6)
			_splinters(at, -dir, 2)
		_open_wall(p, dir, true)
	else:
		_splinters(at, -dir, 2)
		_spawn_debris("masonry", at - dir * 0.12, -dir * 1.4, 0.35)
		_puff(at, Vector3(0.12, 0.12, 0.12), Color(0.78, 0.72, 0.66, 0.5), 12, 0.6)
		_play("chop", at, 0.0, 0.82)
	return {
		"hit": true, "opened": opened, "panels_opened": 1 if opened else 0, "kind": "wall", "tool": tool_id, "exterior": true,
		"damage": damage, "integrity": left, "char_level": 0.0, "position": at, "part_id": part_id,
		"building_id": asm.building_id, "passable": _gap_at(wall, q.x), "struck": "",
	}


func _band_at(asm: Assembly, y: float) -> int:
	var best := 0
	for i in range(asm.bands.size()):
		if y > asm.bands[i].x - 0.15:
			best = i
	return best


## The cell with solid wall nearest to a spot, (-1, -1) if there is none.
func _nearest_cell(wall: WallPlan, side: int, s: float, y: float) -> Vector2i:
	var best := Vector2i(-1, -1)
	var best_d := INF
	for c in range(wall.cols):
		for r in range(wall.rows.size()):
			var p: Part = wall.sheets.get(Vector3i(side, c, r))
			if p != null and p.opened:
				continue
			for q in _sheet_rects(wall, c, r):
				var d := Vector2(s, y).distance_to(Vector2(clampf(s, q.position.x, q.end.x), clampf(y, q.position.y, q.end.y)))
				if d < best_d and d < 1.5:
					best_d = d
					best = Vector2i(c, r)
	return best


## Wall nearest to `p`: {"edge", "length"}. Walls facing the blow win over nearer ones it would only graze. For a vehicle
## (`hull_only`) short jogs lose out to walls that fit `want_w`.
func _wall_spot(asm: Assembly, p: Vector2, heading: Vector2, want_w: float, hull_only: bool = true) -> Dictionary:
	var best: Dictionary = {}
	var best_score := INF
	for i in range(asm.edges.size()):
		var e := asm.edges[i]
		var a: Vector2 = e["a"]
		var b: Vector2 = e["b"]
		var length := a.distance_to(b)
		if length < 0.3 or (hull_only and not e["hull"]):
			continue
		var inward: Vector2 = e["inward"]
		var score := Geometry2D.get_closest_point_to_segment(p, a, b).distance_to(p)
		if hull_only:
			score += 2.5 * clampf(0.35 - heading.dot(inward), 0.0, 1.0)
			score += maxf(0.0, want_w - length)
		else:
			score += 0.6 * clampf(0.35 - absf(heading.dot(inward)), 0.0, 1.0)      # from either side
		if score < best_score:
			best_score = score
			best = {"edge": i, "length": length}
	return best


func _add_bare_room(asm: Assembly, frame: Transform3D, w: float, h: float) -> void:
	var rw := w + 1.4
	var depth := 3.4
	var top := h + 0.25
	var z := -SHELL_T - depth * 0.5
	var walls := _batch(asm, "lining")
	for b: Array in [[Vector3(0.0, top * 0.5, -SHELL_T - depth), Vector3(rw, top, 0.06)], [Vector3(-rw * 0.5, top * 0.5, z), Vector3(0.06, top, depth)],
			[Vector3(rw * 0.5, top * 0.5, z), Vector3(0.06, top, depth)], [Vector3(0.0, top, z), Vector3(rw, 0.06, depth)]]:
		var at: Vector3 = frame * (b[0] as Vector3)
		walls.put(Transform3D(frame.basis * Basis.from_scale(b[1]), at), _seed_color(0.55))
		_box_shape(asm.statics, at, b[1], frame.basis)
	var floor_at := frame * Vector3(0.0, -0.03, z)
	_batch(asm, "deck").put(Transform3D(frame.basis * Basis.from_scale(Vector3(rw, 0.06, depth)), floor_at), _seed_color(0.7))
	_box_shape(asm.floors, floor_at - Vector3(0.0, 0.06, 0.0), Vector3(rw, 0.18, depth), frame.basis)


## What is left of a box after taking `hole` out of it, as [centre, size] in the box's own axes.
## Null when they do not overlap.
func _box_minus(box_xf: Transform3D, size: Vector3, frame: Transform3D, hole: AABB) -> Variant:
	var cut := (box_xf.affine_inverse() * frame) * hole
	var lo := -size * 0.5
	var hi := size * 0.5
	for k in range(3):
		if cut.position[k] >= hi[k] - 0.004 or cut.end[k] <= lo[k] + 0.004:
			return null
	var out: Array = []
	for k in range(3):
		if cut.position[k] > lo[k] + 0.01:
			var top := hi
			top[k] = cut.position[k]
			out.append([(lo + top) * 0.5, top - lo])
			lo[k] = cut.position[k]
		if cut.end[k] < hi[k] - 0.01:
			var low := lo
			low[k] = cut.end[k]
			out.append([(low + hi) * 0.5, hi - low])
			hi[k] = cut.end[k]
	return out


func _carve_colliders(body: StaticBody3D, frame: Transform3D, hole: AABB) -> void:
	for n in body.get_children():
		var cs := n as CollisionShape3D
		if cs == null or not cs.shape is BoxShape3D or cs.is_queued_for_deletion():
			continue
		var left: Variant = _box_minus(cs.transform, (cs.shape as BoxShape3D).size, frame, hole)
		if left == null:
			continue
		for piece: Array in left:
			_box_shape(body, cs.transform * (piece[0] as Vector3), piece[1], cs.transform.basis)
		cs.disabled = true
		cs.queue_free()


## Same for the rendered boxes of one batch.
func _carve_boxes(asm: Assembly, key: String, frame: Transform3D, hole: AABB) -> void:
	var bt := _batch(asm, key)
	for i in range(bt.xfs.size()):
		if bt.slot[i] < 0:
			continue
		var xf := bt.xfs[i]
		var turn := Transform3D(xf.basis.orthonormalized(), xf.origin)
		var left: Variant = _box_minus(turn, xf.basis.get_scale().abs(), frame, hole)
		if left == null:
			continue
		var c := bt.custom[i]
		bt.drop(i)
		for piece: Array in left:
			bt.put(Transform3D(turn.basis * Basis.from_scale(piece[1]), turn * (piece[0] as Vector3)), c)


## A vehicle hits a building: snaps 5 to 7 neighbouring studs, which opens the nearest outside wall between the two that
## still stand (2.4 - 3.2 m), blows out the windows around it
## and throws rubble. Activates the building first if it has to (within 28 m). Slower than 8 m/s only dents.
## impact_dir is the vehicle's heading. Returns {"ok", "building_id", "debris_spawned", "breach_pos", ...}.
func punch_vehicle_breach(world_pos: Vector3, impact_dir: Vector3, impact_speed_mps: float) -> Dictionary:
	var out := {"ok": false, "building_id": "", "debris_spawned": 0, "breach_pos": world_pos, "breach_width_m": 0.0, "studs_snapped": 0, "reason": ""}
	if impact_speed_mps < VEHICLE_BREACH_MIN_MPS:
		out["reason"] = "too slow"
		_puff(world_pos, Vector3(0.3, 0.3, 0.3), Color(0.78, 0.72, 0.66, 0.5), 14, 0.7)
		_play("chop", world_pos, 2.0, 0.6)
		return out
	var near := _nearest_record(world_pos)
	var rec: Array = near["record"]
	if rec.is_empty() or float(near["distance"]) > VEHICLE_ACTIVATION_DIST:
		out["reason"] = "no building within %d m" % int(VEHICLE_ACTIVATION_DIST)
		return out
	var flat := Vector3(impact_dir.x, 0.0, impact_dir.z)
	if flat.length_squared() < 1e-4:
		flat = Vector3(float(rec[0]) - world_pos.x, 0.0, float(rec[1]) - world_pos.z)
	flat = flat.normalized()
	var count_studs := clampi(roundi(remap(impact_speed_mps, VEHICLE_BREACH_MIN_MPS, 20.0, 5.0, 7.0)), 5, 7)
	var width := STUD_OC * float(count_studs + 1) - JOIST_W
	var at := world_pos
	var is_active := assemblies.any(func(a: Assembly) -> bool: return is_same(a.record, rec))
	if not is_active and _is_furnished_shop(rec, near["walkin"]):
		# The shop front is already open glass and its room belongs to another script: rubble only
		out["building_id"] = "B_%d_%d" % [roundi(float(rec[0])), roundi(float(rec[1]))]
		at.y += 1.0
	else:
		var info := activate_building_near(world_pos)
		if not bool(info["active"]):
			out["reason"] = str(info.get("reason", ""))
			return out
		var asm := active
		out["building_id"] = asm.building_id
		var inv := asm.global_transform.affine_inverse()
		var lp := inv * world_pos
		var ld := inv.basis * flat
		var spot := _wall_spot(asm, Vector2(lp.x, lp.z), Vector2(ld.x, ld.z), width)
		var wall := _outside_plan(asm, int(spot["edge"]), 0)
		var hole := _snap_studs(asm, wall, (wall.frame.affine_inverse() * lp).x, count_studs, flat)
		at = _open_gap(asm, wall, hole.position.x, hole.end.x, minf(wall.y0 + 2.35, wall.y1 - 0.06), flat)
		out["breach_width_m"] = hole.size.x
		out["studs_snapped"] = int(hole.size.y)
		width = hole.size.x
		_wreck_around(asm, at, flat)
	out["breach_pos"] = at

	var count := clampi(roundi(remap(impact_speed_mps, VEHICLE_BREACH_MIN_MPS, 25.0, 18.0, 32.0)), 18, 32)
	var side := Vector3.UP.cross(flat)
	var kinds: Array[String] = ["masonry", "masonry", "masonry", "drywall", "drywall", "timber", "timber", "batt"]
	for i in range(count):
		var from := at + side * _rng.randf_range(-0.42, 0.42) * width + Vector3.UP * _rng.randf_range(-0.9, 1.0) + flat * _rng.randf_range(-0.35, 0.35)
		# Most of it is carried in with the vehicle, the rest falls back into the street
		var push := flat * impact_speed_mps * (_rng.randf_range(0.12, 0.42) if _rng.randf() < 0.65 else -_rng.randf_range(0.06, 0.2))
		_spawn_debris(kinds[i % kinds.size()], from, push + side * _rng.randf_range(-1.8, 1.8) + Vector3.UP * _rng.randf_range(0.3, 3.2), _rng.randf_range(0.75, 1.35))
	out["debris_spawned"] = count
	_puff(at, Vector3(width * 0.45, 1.0, 0.5), Color(0.66, 0.50, 0.42, 0.75), 90, 2.4)
	_puff(at + flat * 0.9, Vector3(width * 0.45, 0.9, 0.8), Color(0.95, 0.94, 0.91, 0.7), 70, 1.8)
	_play("crash", at, 9.0, 0.85)
	_play("crunch", at, 5.0, 0.75)
	out["ok"] = true
	wall_breached.emit(at, str(out["building_id"]))
	return out


## Breaks `count` studs of the 16-inch layout around `s`. Returns the space between the two that hold as position.x and
## size.x; size.y is how many went, which is more than `count` where a window had its own studs.
func _snap_studs(asm: Assembly, wall: WallPlan, s: float, count: int, dir: Vector3) -> Rect2:
	var bays := floori((wall.length - 0.01) / STUD_OC)
	count = mini(count, maxi(bays - 1, 0))
	var k := clampi(roundi(s / STUD_OC - 0.5 * float(count + 1)), 0, maxi(bays - count - 1, 0))
	var s0 := maxf(STUD_OC * float(k) + 0.019, 0.04)
	var s1 := minf(STUD_OC * float(k + count + 1) - 0.019, wall.length - 0.04)
	if count == 0:
		s0 = 0.04
		s1 = maxf(wall.length - 0.04, 0.08)
	var broken := 0
	for p in wall.studs:
		if p.s > s0 + 0.01 and p.s < s1 - 0.01:
			broken += 1
			p.exposed = true
			_break_stud(p, dir, false)
	return Rect2(s0, 0.0, s1 - s0, float(broken))


## The shock takes out nearby glass, and the first partition behind the wall.
func _wreck_around(asm: Assembly, at: Vector3, heading: Vector3) -> void:
	var near: Array = []
	for p in asm.windows:
		var d := p.world_pos().distance_to(at)
		if not p.opened and d < 6.0:
			near.append([d, p])
	near.sort_custom(func(a: Array, b: Array) -> bool: return a[0] < b[0])
	for e: Array in near.slice(0, 3):                         # the rest of the debris pool is for the rubble
		_shatter(e[1], heading, 3.0)
	var opened := 0
	for probe: Vector3 in [at + heading * 0.6, at + heading * 1.3]:
		var lp := asm.global_transform.affine_inverse() * probe
		for p in _parts_near(asm, lp, 1.2):
			if opened < 4 and p.kind == Kind.WALL and not p.opened and p.wall != null and not p.wall.exterior and p.distance(lp) < 1.1:
				_open_wall(p, heading, false, true)
				opened += 1
		for p in _parts_near(asm, lp, 1.2):
			if p.kind == Kind.STUD and p.exposed and not p.opened and not p.wall.exterior and p.distance(lp) < 0.7:
				_break_stud(p, heading)


func _tile_hit(from: Vector3, dir: Vector3, reach: float) -> Dictionary:
	for a in assemblies:
		var inv := a.global_transform.affine_inverse()
		var lp := inv * from
		var ld := inv.basis * dir
		for lv in a.levels:
			var t := (float(lv["ceil"]) - lp.y) / ld.y
			if t < 0.0 or t > reach:
				continue
			var at := lp + ld * t
			var p := _tile_at(a, at, a.levels.find(lv))
			if p != null and not p.opened:
				return {"part": p, "at": a.global_transform * at}
	return {}


func _tile_at(a: Assembly, lp: Vector3, level: int) -> Part:
	for p in _parts_near(a, lp, 1.0):
		if p.kind == Kind.CEILING and p.level == level \
				and absf(lp.x - p.pos.x) <= p.size.x * 0.5 + 0.001 and absf(lp.z - p.pos.z) <= p.size.z * 0.5 + 0.001:
			return p
	return null


func _neighbour_tile(p: Part, operator: Vector3) -> Part:
	var lp := p.asm.global_transform.affine_inverse() * operator
	var best: Part = null
	var best_d := INF
	for q in _parts_near(p.asm, p.pos, 1.5):
		if q.kind != Kind.CEILING or q.opened or q.level != p.level or q == p:
			continue
		var gap := (q.pos - p.pos).abs() - (q.size + p.size) * 0.5
		if maxf(gap.x, gap.z) > 0.05 or minf(gap.x, gap.z) > -0.1:
			continue                                        # diagonal or not touching
		var d := Vector2(q.pos.x - lp.x, q.pos.z - lp.z).length()
		if d < best_d:
			best_d = d
			best = q
	return best


func _parts_near(a: Assembly, lp: Vector3, r: float) -> Array[Part]:
	var out: Array[Part] = []
	for gx in range(floori((lp.x - r) / TILE), floori((lp.x + r) / TILE) + 1):
		for gz in range(floori((lp.z - r) / TILE), floori((lp.z + r) / TILE) + 1):
			for p: Part in a.grid.get(Vector2i(gx, gz), []):
				out.append(p)
	return out


func _set_integrity(p: Part, v: float) -> void:
	p.integrity = clampf(v, 0.0, 1.0)
	_show_burn(p)


func _damage(p: Part, amount: float, at: Vector3, dir: Vector3) -> void:
	_set_integrity(p, p.integrity - amount)
	match p.kind:
		Kind.CEILING:
			if p.integrity <= OPEN_AT:
				_open_ceiling(p, dir)
			else:
				_puff(at, Vector3(0.15, 0.05, 0.15), Color(0.95, 0.94, 0.91, 0.5), 10, 0.5)
				_play("chop", at, -6.0, 0.85)
		Kind.WALL:
			if p.integrity <= OPEN_AT:
				_open_wall(p, dir, true)
			else:
				_puff(at, Vector3(0.12, 0.12, 0.12), Color(0.95, 0.94, 0.91, 0.5), 10, 0.5)
				_spawn_debris("drywall", at - dir * 0.15, -dir * 1.2 + Vector3.DOWN * 0.3, 0.45)
				_play("chop", at, -2.0, 1.0)
		Kind.STUD:
			_splinters(at, -dir, 2)
			_play("chop", at, 0.0, 0.8)
			if p.integrity <= 0.05:
				_break_stud(p, -dir)
		Kind.DOOR:
			_splinters(at, -dir, 3)
			if p.integrity <= OPEN_AT:
				_force_door(p, dir)
			else:
				_play("chop", at, 1.0, 0.72)
				_rattle(p)
		Kind.WINDOW:
			if p.integrity <= 0.5:
				_shatter(p, dir, 1.6)


func _open_ceiling(p: Part, dir: Vector3) -> void:
	if p.opened:
		return
	_expose_ceiling(p.asm, p.pos, p.level)
	_open_part(p)
	var xf := p.asm.global_transform
	var burnt := p.char_level > 0.35
	var toward := Vector3(-dir.x, 0.0, -dir.z)
	for i in range(_rng.randi_range(4, 7)):
		var at := xf * (p.pos + Vector3(_rng.randf_range(-0.38, 0.38) * p.size.x, -0.07 - 0.05 * float(i % 3), _rng.randf_range(-0.38, 0.38) * p.size.z))
		_spawn_debris("drywall_burnt" if burnt else "drywall", at,
			toward * _rng.randf_range(0.2, 1.1) + Vector3(_rng.randf_range(-0.6, 0.6), _rng.randf_range(-2.4, -0.8), _rng.randf_range(-0.6, 0.6)))
	# Most batts come down with the board; now and then one stays, hanging out of the joist bay
	var dropped := 0
	for f: Array in p.fill:
		var b: Batch = f[0]
		if dropped > 0 and _rng.randf() < 0.22:
			var t := b.xfs[int(f[1])]
			b.move(int(f[1]), Transform3D(Basis(Vector3.RIGHT, _rng.randf_range(0.22, 0.42)) * t.basis, t.origin + Vector3.DOWN * 0.13))
			continue
		b.hide(int(f[1]))
		if dropped < 2:
			_spawn_debris("batt", xf * (p.pos + Vector3(_rng.randf_range(-0.3, 0.3), -0.16, _rng.randf_range(-0.3, 0.3))),
				toward * 0.4 + Vector3.DOWN * 0.5)
		dropped += 1
	_puff(xf * (p.pos + Vector3.DOWN * 0.25), Vector3(0.5, 0.12, 0.5),
		Color(0.34, 0.32, 0.30, 0.6) if burnt else Color(0.96, 0.95, 0.92, 0.6), 44, 1.25)
	if burnt:
		_sparks(xf * p.pos, 24)
	_play("crunch", p.world_pos(), 2.0, _rng.randf_range(0.92, 1.08))
	ceiling_pulled.emit(p.world_pos(), p.asm.building_id)


## Strips one sheet. The studs behind it still block the way.
func _open_wall(p: Part, dir: Vector3, by_tool: bool, quiet: bool = false) -> void:
	if p.opened:
		return
	var wall := p.wall
	var side := p.cell_key.x
	var n := p.world_normal()
	var burnt := p.char_level > 0.35
	for i in range(_rng.randi_range(4, 6)):
		var q := p.rects[i % p.rects.size()]
		var at := p.asm.global_transform * (wall.frame * Vector3(q.position.x + q.size.x * _rng.randf_range(0.15, 0.85), q.position.y + q.size.y * _rng.randf_range(0.15, 0.85),
			float(wall.face_z[side]) + float(side) * (0.09 + 0.05 * float(i % 3))))
		_spawn_debris("drywall_burnt" if burnt else "drywall", at, n * _rng.randf_range(0.7, 2.0) + Vector3(0.0, _rng.randf_range(-0.4, 0.8), 0.0), 0.85)
	if wall.exterior:
		_cut_faces(p.asm, wall, p.rects.map(func(q: Rect2) -> Array: return [side, q]))
	(wall.open[side] as Array).append_array(p.rects)
	_open_part(p)
	var s0 := INF
	var s1 := -INF
	for q in p.rects:
		s0 = minf(s0, q.position.x)
		s1 = maxf(s1, q.end.x)
	_expose(wall, s0, s1)                    # the framing was there all along
	_tear_edges(p.asm, wall, side)
	_puff(p.world_pos() + n * 0.15, Vector3(0.4, 0.45, 0.4), Color(0.30, 0.28, 0.27, 0.55) if burnt else Color(0.96, 0.95, 0.92, 0.55), 34, 1.0)
	_play("crunch", p.world_pos(), 0.0, _rng.randf_range(1.05, 1.2))
	if by_tool:
		_play("chop", p.world_pos() - dir * 0.05, 0.0, 1.0)
	if not quiet:
		wall_breached.emit(p.world_pos(), p.asm.building_id)


## Swaps a stud for its two fractured ends. `may_pass`: see whether that leaves a way through.
## `by_fire`: true when burned through structurally by compartment fire heat (spawns charred falling timbers + ember sparks).
func _break_stud(p: Part, dir: Vector3, may_pass: bool = true, by_fire: bool = false) -> void:
	if p.opened:
		return
	var at := p.world_pos()
	var n := dir.normalized() if dir.length_squared() > 1e-4 else p.world_normal()
	if by_fire:
		p.collapsed = true
		p.burned_through = true
		p.char_level = maxf(p.char_level, 0.92)
		p.ember_level = maxf(p.ember_level, 0.85)
		p.exposed = true
	_open_part(p)
	for e: Array in p.stubs:
		_reveal(e)
		if by_fire:
			(e[0] as Batch).set_burn(int(e[1]), p.char_level, p.ember_level)
	_splinters(at, n, 6 if (may_pass or by_fire) else 2)
	if by_fire:
		# Snap & collapse into multiple charred falling timbers with glowing ember sparks!
		var xf := p.asm.global_transform
		for k_y: float in [-0.28, 0.16, 0.34]:
			var drop_at := xf * (p.pos + Vector3(0.0, k_y * p.size.y, 0.0)) + n * _rng.randf_range(0.06, 0.22)
			var vel := n * _rng.randf_range(0.6, 1.8) + Vector3(_rng.randf_range(-0.5, 0.5), _rng.randf_range(-1.4, 0.35), _rng.randf_range(-0.5, 0.5))
			var timber := _spawn_debris("joist", drop_at, vel, _rng.randf_range(0.75, 1.05))
			if timber != null:
				timber.angular_velocity = Vector3(_rng.randf_range(-4.5, 4.5), _rng.randf_range(-3.0, 3.0), _rng.randf_range(-4.5, 4.5))
		_sparks(at, 48)
		_puff(at, Vector3(0.28, 0.65, 0.28), Color(0.14, 0.12, 0.11, 0.68), 28, 1.4)
		_play("snap", at, 2.5, _rng.randf_range(0.76, 0.92))
		_play("groan", at, 0.0, _rng.randf_range(0.95, 1.10))
	else:
		_spawn_debris("joist" if p.char_level > 0.3 else "timber", at + n * 0.1, n * 0.8, 0.9)
		_play("snap", at, -2.0, 1.1)
	if may_pass and p.wall != null:
		_check_passage(p.asm, p.wall, p, n)
	if by_fire:
		structure_collapsed.emit(at, p.asm.building_id)


func _force_door(p: Part, dir: Vector3) -> void:
	if p.opened:
		return
	p.opened = true
	p.integrity = 0.0
	# Swing away from the crew
	var push := 1.0 if p.world_normal().dot(dir) > 0.0 else -1.0
	var open_y := -push * deg_to_rad(_rng.randf_range(98.0, 112.0))
	var rest := p.hinge.basis
	var tw := p.hinge.create_tween()         # dies with the building
	var swing := func(t: float) -> void:
		p.hinge.basis = rest * Basis(Vector3.UP, open_y * t) * Basis(Vector3.BACK, -0.035 * t)
	tw.tween_method(swing, 0.0, 1.0, 0.42).set_trans(Tween.TRANS_BACK).set_ease(Tween.EASE_OUT)
	var latch := p.hinge.global_transform * Vector3(p.size.x - 0.05, 0.0, 0.0)
	_splinters(latch, dir, 6)
	_puff(latch, Vector3(0.1, 0.5, 0.1), Color(0.62, 0.50, 0.36, 0.35), 12, 0.6)
	_play("snap", latch, 4.0, 1.0)
	door_forced.emit(p.world_pos(), p.asm.building_id)


func _rattle(p: Part) -> void:
	var rest := p.hinge.basis
	var tw := p.hinge.create_tween()         # dies with the building
	var shake := func(t: float) -> void:
		if not p.opened:
			p.hinge.basis = rest * Basis(Vector3.UP, 0.035 * sin(t * 19.0) * (1.0 - t))
	tw.tween_method(shake, 0.0, 1.0, 0.3)


func _shatter(p: Part, dir: Vector3, speed: float) -> void:
	if p.opened:
		return
	_open_part(p)
	var xf := p.asm.global_transform
	for i in range(_rng.randi_range(7, 10)):
		var at := xf * (p.pos + p.basis * Vector3(_rng.randf_range(-0.42, 0.42) * p.size.x, _rng.randf_range(-0.42, 0.42) * p.size.y, 0.0)) + dir * 0.08
		_spawn_debris("glass", at, dir * speed * _rng.randf_range(0.5, 1.3) + Vector3(_rng.randf_range(-0.6, 0.6), _rng.randf_range(-0.2, 0.9), _rng.randf_range(-0.6, 0.6)),
			_rng.randf_range(0.6, 1.3))
	_play("glass", p.world_pos(), 2.0, _rng.randf_range(0.94, 1.06))
	window_shattered.emit(p.world_pos(), p.asm.building_id)


func _open_part(p: Part) -> void:
	p.opened = true
	p.integrity = 0.0
	if not p.main.is_empty():
		(p.main[0] as Batch).hide(int(p.main[1]))
	for e: Array in p.more:
		(e[0] as Batch).hide(int(e[1]))
	if not p.rim.is_empty():
		(p.rim[0] as Batch).move(int(p.rim[1]), p.rim[2])
	_disable_body(p)
	_show_burn(p)


func _disable_body(p: Part) -> void:
	if p.body == null:
		return
	for n in p.body.get_children():
		if n is CollisionShape3D:
			n.set_deferred("disabled", true)


func _show_burn(p: Part) -> void:
	var cracks := 1.0 - p.integrity
	if p.mat != null:
		p.mat.set_shader_parameter("char_amount", p.char_level)
		return
	if not p.main.is_empty():
		(p.main[0] as Batch).set_burn(int(p.main[1]), p.char_level, p.ember_level if p.kind == Kind.STUD else cracks)
	for e: Array in p.more:
		(e[0] as Batch).set_burn(int(e[1]), p.char_level, cracks)
	for e: Array in p.stubs:
		(e[0] as Batch).set_burn(int(e[1]), p.char_level, p.ember_level)
	if not p.rim.is_empty():
		(p.rim[0] as Batch).set_burn(int(e_idx_or_rim(p.rim)), p.char_level, 0.0)
	# A closed ceiling shields its joists; once it is down they char with it
	var behind := maxf(p.char_level * (1.0 if p.opened else 0.55), p.joist_char)
	for e: Array in p.joists:
		(e[0] as Batch).set_burn(int(e[1]), behind, p.ember_level)
	for e: Array in p.fill:
		(e[0] as Batch).set_burn(int(e[1]), behind * 0.8, 0.0)


static func e_idx_or_rim(rim: Array) -> int:
	return int(rim[1])


# ============================================================================== fire

## Call every frame for each burning cell. Doses are pooled and applied five times a second.
func apply_fire_heat(world_pos: Vector3, intensity: float, dt: float) -> void:
	if intensity <= 0.0 or dt <= 0.0 or assemblies.is_empty():
		return
	var key := Vector3i((world_pos / 0.8).round())
	if _heat.has(key):
		_heat[key][1] += intensity * dt
	else:
		_heat[key] = [world_pos, intensity * dt]


## V16-1B: Real thermal charring & structural weakening of 16"-OC Douglas fir wall studs, plates/headers, sheathing,
## and ceiling joists exposed to compartment fire heat (`temp_c` in Celsius at `fire_pos`).
## Progressively chars lumber -> dark scorched brown -> matte charcoal black with glowing ember edge, degrades
## structural integrity (1.0 -> 0.0), and snaps/collapses burned-through studs into charred falling timbers + ember sparks.
func apply_fire_heat_to_framing(fire_pos: Vector3, temp_c: float, delta: float) -> Dictionary:
	var summary := {
		"affected_studs": 0, "affected_joists": 0, "snapped_studs": 0, "collapsed_joists": 0,
		"max_char": 0.0, "min_integrity": 1.0,
	}
	if delta <= 0.0 or assemblies.is_empty() or temp_c < FRAMING_PYROLYSIS_TEMP_C:
		return summary
	var heat_norm := clampf((temp_c - FRAMING_PYROLYSIS_TEMP_C) / 520.0, 0.0, 1.85)
	for a in assemblies:
		var axf := a.global_transform if a.is_inside_tree() else a.transform
		var lp := axf.affine_inverse() * fire_pos
		if absf(lp.x) > a.half.x + FRAMING_HEAT_RADIUS or absf(lp.z) > a.half.y + FRAMING_HEAT_RADIUS:
			continue
		if lp.y < -1.5 or lp.y > a.bounds.end.y + FRAMING_HEAT_RADIUS:
			continue
		a.used_at = Time.get_ticks_usec()
		_paint_scorch(a, lp, heat_norm * delta * 0.85)
		a.attic_dirty = true
		a.surface_live = true
		var dirty := false

		for wall in a.plans:
			# Quick reject against the wall's segment & vertical span
			if lp.y < wall.y0 - FRAMING_HEAT_RADIUS or lp.y > wall.y1 + FRAMING_HEAT_RADIUS:
				continue
			var w_a := wall.at(0.0, clampf(lp.y, wall.y0, wall.y1))
			var w_b := wall.at(wall.length, clampf(lp.y, wall.y0, wall.y1))
			var w_near := Geometry3D.get_closest_point_to_segment(lp, w_a, w_b)
			if w_near.distance_to(lp) > FRAMING_HEAT_RADIUS + 0.5:
				continue

			# Compartment fire also chars & burns through adjacent sheathing/drywall so studs become exposed
			if temp_c >= 340.0:
				for sheet_p: Part in wall.sheets.values():
					if sheet_p.opened or sheet_p.collapsed:
						continue
					var sd := sheet_p.distance(lp)
					if sd >= FRAMING_HEAT_RADIUS * 0.85:
						continue
					var sf := pow(1.0 - sd / (FRAMING_HEAT_RADIUS * 0.85), 1.35)
					var sdamp := a.wet[sheet_p.cell] if sheet_p.cell >= 0 else 0.0
					var sdose := heat_norm * delta * sf * (1.0 - sdamp * WET_SHIELD) * 0.75
					if sdose > 0.0:
						_heat_part(sheet_p, sdose)
						dirty = true

			# 16"-OC Douglas fir studs (full height + cripple studs over headers)
			for p in wall.studs + wall.upper:
				if p.opened or p.collapsed:
					continue
				var d := p.distance(lp)
				if d >= FRAMING_HEAT_RADIUS:
					continue
				var falloff := pow(1.0 - d / FRAMING_HEAT_RADIUS, 1.35)
				var height_boost := 1.28 if p.pos.y > lp.y + 0.2 else 0.92
				var damp := a.wet[p.cell] if p.cell >= 0 else 0.0
				var shield := 1.0 if p.exposed else 0.42          # intact drywall slows heat until calcination/breach
				var local_temp := lerpf(20.0, temp_c, clampf(falloff * height_boost, 0.0, 1.0))
				var wet_mult := 1.0 - damp * WET_SHIELD
				p.surface_temp_c = lerpf(p.surface_temp_c, local_temp, clampf(delta * 0.55 * shield * wet_mult, 0.0, 1.0))
				if local_temp < FRAMING_PYROLYSIS_TEMP_C:
					continue
				var t_factor := clampf((local_temp - FRAMING_PYROLYSIS_TEMP_C) / 480.0, 0.0, 1.85) * wet_mult
				if t_factor <= 0.001:
					continue
				p.char_level = minf(1.0, p.char_level + delta * t_factor * FRAMING_CHAR_RATE * shield)
				if p.char_level > 0.16 and local_temp >= FRAMING_CHAR_TEMP_C:
					p.ember_level = minf(1.0, p.ember_level + delta * t_factor * FRAMING_EMBER_RATE * shield) * (1.0 - damp * 0.85)
				if p.char_level > 0.20 and local_temp >= FRAMING_CHAR_TEMP_C:
					var weaken := delta * t_factor * FRAMING_WEAKEN_RATE * shield * (0.55 + 0.90 * p.char_level)
					p.integrity = maxf(0.0, p.integrity - weaken)
				_show_burn(p)
				dirty = true
				summary["affected_studs"] = int(summary["affected_studs"]) + 1
				summary["max_char"] = maxf(float(summary["max_char"]), p.char_level)
				summary["min_integrity"] = minf(float(summary["min_integrity"]), p.integrity)
				if p.integrity <= 0.0:
					var away := (p.world_pos() - fire_pos)
					away.y = 0.0
					var dir := away.normalized() if away.length_squared() > 1e-4 else p.world_normal()
					_break_stud(p, dir, true, true)
					summary["snapped_studs"] = int(summary["snapped_studs"]) + 1

			# Top plates, sole plates, headers & sills char and glow cohesively with the studs
			for m: Array in wall.members:
				var bt: Batch = m[0]
				var idx := int(m[1])
				if bt.slot[idx] < 0:
					continue
				var mpos := bt.xfs[idx].origin
				var md := mpos.distance_to(lp)
				if md >= FRAMING_HEAT_RADIUS:
					continue
				var mf := pow(1.0 - md / FRAMING_HEAT_RADIUS, 1.35)
				var m_temp := lerpf(20.0, temp_c, mf)
				if m_temp < FRAMING_PYROLYSIS_TEMP_C:
					continue
				var mt := clampf((m_temp - FRAMING_PYROLYSIS_TEMP_C) / 480.0, 0.0, 1.85)
				var prev := bt.custom[idx]
				var next_char := minf(1.0, prev.r + delta * mt * FRAMING_CHAR_RATE * 0.85)
				var next_ember := minf(1.0, prev.g + delta * mt * FRAMING_EMBER_RATE * 0.85) if next_char > 0.18 else prev.g
				bt.set_burn(idx, next_char, next_ember)

		# Ceiling joists (2x8 Douglas fir) exposed to upper-layer compartment fire heat
		for p in a.tiles:
			if p.collapsed or p.sag >= 0.0:
				continue
			var d := p.distance(lp)
			if d >= FRAMING_HEAT_RADIUS:
				continue
			var falloff := pow(1.0 - d / FRAMING_HEAT_RADIUS, 1.35)
			var boost := 1.35 if p.pos.y >= lp.y else 0.75
			var local_temp := lerpf(20.0, temp_c, clampf(falloff * boost, 0.0, 1.0))
			if local_temp < FRAMING_PYROLYSIS_TEMP_C:
				continue
			var damp := a.wet[p.cell] if p.cell >= 0 else 0.0
			var wet_mult := 1.0 - damp * WET_SHIELD
			var t_factor := clampf((local_temp - FRAMING_PYROLYSIS_TEMP_C) / 480.0, 0.0, 1.85) * wet_mult
			var joist_shield := 1.0 if p.opened else 0.50
			p.surface_temp_c = lerpf(p.surface_temp_c, local_temp, clampf(delta * 0.5 * joist_shield, 0.0, 1.0))
			p.char_level = minf(1.0, p.char_level + delta * t_factor * FRAMING_CHAR_RATE * 0.85)
			p.joist_char = minf(1.0, p.joist_char + delta * t_factor * FRAMING_CHAR_RATE * joist_shield)
			if p.joist_char > 0.18 and local_temp >= FRAMING_CHAR_TEMP_C:
				p.ember_level = minf(1.0, p.ember_level + delta * t_factor * FRAMING_EMBER_RATE * joist_shield) * (1.0 - damp * 0.85)
			if p.joist_char > 0.22 and local_temp >= FRAMING_CHAR_TEMP_C:
				var weaken := delta * t_factor * FRAMING_WEAKEN_RATE * joist_shield * (0.55 + 0.85 * p.joist_char)
				p.frame_integrity = maxf(0.0, p.frame_integrity - weaken)
				if not p.opened:
					p.integrity = maxf(0.0, p.integrity - weaken * 0.9)
			_show_burn(p)
			dirty = true
			summary["affected_joists"] = int(summary["affected_joists"]) + 1
			summary["max_char"] = maxf(float(summary["max_char"]), p.joist_char)
			summary["min_integrity"] = minf(float(summary["min_integrity"]), p.frame_integrity)
			if p.frame_integrity <= 0.0 or (p.integrity <= 0.0 and not p.opened):
				_start_sag(p)
				summary["collapsed_joists"] = int(summary["collapsed_joists"]) + 1

		if dirty and (_clock - a.aged_at >= SURFACE_TICK or delta >= SURFACE_TICK):
			_upload_scorch(a)
	return summary


## The boards take their colour from this map, so scorching spreads smoothly across panel joints.
func _paint_scorch(a: Assembly, lp: Vector3, dose: float) -> void:
	var lv := _level_at(a, lp.y)
	var rise := absf(float(a.levels[lv]["ceil"]) - lp.y)
	var in_attic := lp.y > float(a.levels[lv]["ceil"]) + 0.05
	var reach := HEAT_RADIUS * HEAT_RADIUS - rise * rise
	if reach <= 0.0:
		return
	var w := a.scorch_size.x
	var h := a.scorch_size.y
	var cx := (lp.x + a.half.x) / CHAR_CELL - 0.5
	var cz := (lp.z + a.half.y) / CHAR_CELL - 0.5
	var r := sqrt(reach) / CHAR_CELL
	for iz in range(maxi(0, ceili(cz - r)), mini(h - 1, floori(cz + r)) + 1):
		for ix in range(maxi(0, ceili(cx - r)), mini(w - 1, floori(cx + r)) + 1):
			var flat := Vector2(float(ix) - cx, float(iz) - cz).length_squared() * CHAR_CELL * CHAR_CELL
			var f := 1.0 - sqrt(flat + rise * rise) / HEAT_RADIUS
			if f > 0.0:
				var i := (lv * h + iz) * w + ix
				var near := dose * pow(f, 1.4)
				var damp := a.wet[i]
				if damp > 0.0:
					a.wet[i] = maxf(0.0, damp - near * 0.03)      # the fire dries it out again
					near *= 1.0 - damp * WET_SHIELD
				var gain := near * CHAR_RATE * 1.35
				a.scorch[i] = minf(1.0, a.scorch[i] + gain)
				a.ember[i] = minf(1.0, a.ember[i] + near * EMBER_RATE)
				if in_attic:
					a.attic_scorch[iz * w + ix] = minf(1.0, a.attic_scorch[iz * w + ix] + gain * 1.2)


## Ages embers and wetness, then sends all three levels to the building's materials.
func _upload_scorch(a: Assembly) -> void:
	var dt := maxf(_clock - a.aged_at, 0.0)
	a.aged_at = _clock
	var n := a.scorch.size()
	var keep := exp(-EMBER_FADE * dt)
	var lost := 0.004 * dt
	var dried := DRY_RATE * dt
	var chars := a.scorch
	var embers := a.ember
	var wets := a.wet
	a.ember = PackedFloat32Array()           # sole owner while writing, so nothing is copied
	a.wet = PackedFloat32Array()
	var peak := Vector3.ZERO
	for i in range(n):
		peak.x = maxf(peak.x, chars[i])
		if embers[i] > 0.0:
			embers[i] = maxf(embers[i] * keep - lost, 0.0)
			peak.y = maxf(peak.y, embers[i])
		if wets[i] > 0.0:
			wets[i] = maxf(wets[i] - dried, 0.0)
			peak.z = maxf(peak.z, wets[i])
	a.ember = embers
	a.wet = wets
	# The map holds shares of the peak and the uniforms hold the peak
	var scale_c := 255.0 / maxf(peak.x, 0.001)
	var scale_e := 255.0 / maxf(peak.y, 0.001)
	var scale_w := 255.0 / maxf(peak.z, 0.001)
	var bytes := PackedByteArray()
	bytes.resize(n * 3)
	if peak != Vector3.ZERO:
		for i in range(n):
			bytes[i * 3] = int(chars[i] * scale_c)
			bytes[i * 3 + 1] = int(embers[i] * scale_e)
			bytes[i * 3 + 2] = int(wets[i] * scale_w)
	var img := Image.create_from_data(a.scorch_size.x, a.scorch_size.y * a.levels.size(), false, Image.FORMAT_RGB8, bytes)
	if a.scorch_tex == null:
		a.scorch_tex = ImageTexture.create_from_image(img)
	else:
		a.scorch_tex.update(img)
	for key: String in a.mats:
		var m := a.mats[key] as ShaderMaterial
		if key != "deck":                    # has its char level per board
			m.set_shader_parameter("char_amount", peak.x)
		m.set_shader_parameter("ember_heat", peak.y)
		m.set_shader_parameter("wetness", peak.z)
	for d in a.doors:
		d.mat.set_shader_parameter("ember_heat", embers[d.cell] if d.cell >= 0 else 0.0)
		d.mat.set_shader_parameter("wetness", wets[d.cell] if d.cell >= 0 else 0.0)
	a.surface_live = peak.y > 0.0 or peak.z > 0.0
	if a.attic_dirty:
		a.attic_dirty = false
		for e: Array in a.attic:
			var burnt := a.attic_scorch[e[2]]
			if absf(burnt - (e[0] as Batch).custom[int(e[1])].r) > 0.02:
				(e[0] as Batch).set_burn(int(e[1]), burnt, 0.0)


## Map cell under an assembly-space point, -1 outside the mapped area.
func _scorch_index(a: Assembly, lp: Vector3) -> int:
	var ix := floori((lp.x + a.half.x) / CHAR_CELL)
	var iz := floori((lp.z + a.half.y) / CHAR_CELL)
	if ix < 0 or iz < 0 or ix >= a.scorch_size.x or iz >= a.scorch_size.y:
		return -1
	return (_level_at(a, lp.y) * a.scorch_size.y + iz) * a.scorch_size.x + ix


## Hose water landing on a surface: quenches the embers, soaks the char and slows further burning.
## water_power is a dose: 1.0 is about one second of a 100 PSI line. Returns how hot (0..1) the spot was before.
func cool_surface_at(world_pos: Vector3, water_power: float) -> float:
	if water_power <= 0.0:
		return 0.0
	var was_hot := 0.0
	for a in assemblies:
		var lp := a.global_transform.affine_inverse() * world_pos
		if absf(lp.x) > a.half.x + WET_RADIUS or absf(lp.z) > a.half.y + WET_RADIUS or lp.y < -1.0 or lp.y > a.bounds.end.y:
			continue
		var base := _level_at(a, lp.y) * a.scorch_size.y
		var cx := (lp.x + a.half.x) / CHAR_CELL - 0.5
		var cz := (lp.z + a.half.y) / CHAR_CELL - 0.5
		var r := WET_RADIUS / CHAR_CELL
		for iz in range(maxi(0, ceili(cz - r)), mini(a.scorch_size.y - 1, floori(cz + r)) + 1):
			for ix in range(maxi(0, ceili(cx - r)), mini(a.scorch_size.x - 1, floori(cx + r)) + 1):
				var f := 1.0 - Vector2(float(ix) - cx, float(iz) - cz).length() / r
				if f <= 0.0:
					continue
				var i := (base + iz) * a.scorch_size.x + ix
				was_hot = maxf(was_hot, a.ember[i] * minf(f * 1.5, 1.0))
				var soak := water_power * minf(f * 1.6, 1.0)
				a.ember[i] = maxf(0.0, a.ember[i] - soak * EMBER_QUENCH)
				a.wet[i] = minf(1.0, a.wet[i] + soak * WET_GAIN)
				a.surface_live = true
		# Also quench glowing charred Douglas fir studs & joists within hose impact radius
		for wall in a.plans:
			for p in wall.studs + wall.upper:
				if p.ember_level > 0.0 and p.distance(lp) <= WET_RADIUS:
					was_hot = maxf(was_hot, p.ember_level)
					p.ember_level = maxf(0.0, p.ember_level - water_power * EMBER_QUENCH)
					p.surface_temp_c = maxf(70.0, p.surface_temp_c - water_power * 240.0)
					_show_burn(p)
		for p in a.tiles:
			if p.ember_level > 0.0 and p.distance(lp) <= WET_RADIUS:
				was_hot = maxf(was_hot, p.ember_level)
				p.ember_level = maxf(0.0, p.ember_level - water_power * EMBER_QUENCH)
				p.surface_temp_c = maxf(70.0, p.surface_temp_c - water_power * 240.0)
				_show_burn(p)
		# V17: Water suppression cools structural roof bays & framing members below 290 C to arrest charring!
		var bay_cool_r := WET_RADIUS + 2.6
		for bay in a.struct_bays:
			var flat_d := Vector2(bay.center_local.x - lp.x, bay.center_local.z - lp.z).length()
			if flat_d <= bay_cool_r:
				var bf := clampf(1.0 - flat_d / bay_cool_r, 0.2, 1.0)
				if bay.member_temp_c > 240.0:
					was_hot = maxf(was_hot, clampf((bay.member_temp_c - 240.0) / 400.0, 0.0, 1.0))
				bay.wetness = minf(1.0, bay.wetness + water_power * 0.75 * bf)
				bay.member_temp_c = maxf(85.0, bay.member_temp_c - water_power * 280.0 * bf)
				# Unyielded steel partially recovers stiffness when cooled below critical temp
				if a.construction_type == ConstructionType.UNPROTECTED_STEEL and bay.peak_temp_c < 628.0 and not bay.collapsed:
					var ky := _struct_steel_ky(bay.member_temp_c)
					var raw_res := clampf((ky - 0.32) / 0.68, 0.0, 1.0)
					var perm_loss := clampf((bay.peak_temp_c - 500.0) / 160.0, 0.0, 0.32) if bay.peak_temp_c > 500.0 else 0.0
					bay.reserve_ratio = clampf(minf(raw_res, 1.0 - perm_loss), 0.0, 1.0)
				a.water_arrested = true
				a.struct_visual_dirty = true
		for m in a.struct_members:
			if m.broken:
				continue
			if Vector2(m.local_pos.x - lp.x, m.local_pos.z - lp.z).length() <= bay_cool_r:
				m.wetness = minf(1.0, m.wetness + water_power * 0.75)
				m.member_temp_c = maxf(85.0, m.member_temp_c - water_power * 280.0)
				a.struct_visual_dirty = true
	return was_hot


## Gradually fades glowing ember edges on Douglas fir studs, stubs & joists once active fire moves on.
func _cool_framing_embers(a: Assembly, dt: float) -> void:
	var any_hot := false
	var decay := FRAMING_EMBER_FADE * dt
	for wall in a.plans:
		for p in wall.studs + wall.upper:
			if p.ember_level > 0.0:
				p.ember_level = maxf(0.0, p.ember_level - decay)
				p.surface_temp_c = maxf(20.0, lerpf(p.surface_temp_c, 20.0, clampf(dt * 0.04, 0.0, 1.0)))
				_show_burn(p)
				if p.ember_level > 0.0:
					any_hot = true
	for p in a.tiles:
		if p.ember_level > 0.0:
			p.ember_level = maxf(0.0, p.ember_level - decay)
			p.surface_temp_c = maxf(20.0, lerpf(p.surface_temp_c, 20.0, clampf(dt * 0.04, 0.0, 1.0)))
			_show_burn(p)
			if p.ember_level > 0.0:
				any_hot = true
	if any_hot:
		a.surface_live = true


## Char, ember and wet levels (0..1) of the surfaces at a point, as Vector3(char, ember, wet).
func get_surface_state_at(world_pos: Vector3) -> Vector3:
	for a in assemblies:
		var i := _scorch_index(a, a.global_transform.affine_inverse() * world_pos)
		if i >= 0:
			return Vector3(a.scorch[i], a.ember[i], a.wet[i])
	return Vector3.ZERO


## Applies everything received so far at once.
func _flush_heat() -> void:
	_work_heat(_heat_queue.size())
	_heat_queue = _heat.values()
	_heat = {}
	_work_heat(_heat_queue.size())


func _work_heat(count: int) -> void:
	if _heat_queue.is_empty():
		return
	var touched: Dictionary = {}
	for i in range(mini(count, _heat_queue.size())):
		var cell: Array = _heat_queue.pop_back()
		var dose: float = cell[1]
		for a in assemblies:
			var lp := a.global_transform.affine_inverse() * (cell[0] as Vector3)
			if absf(lp.x) > a.half.x + HEAT_RADIUS or absf(lp.z) > a.half.y + HEAT_RADIUS:
				continue
			_paint_scorch(a, lp, dose)
			a.attic_dirty = true
			_painted[a] = true
			a.used_at = Time.get_ticks_usec()                 # never drop the building that is on fire
			for p in _parts_near(a, lp, HEAT_RADIUS):
				if p.collapsed or p.sag >= 0.0:
					continue
				var d := p.distance(lp)
				if d >= HEAT_RADIUS:
					continue
				# Heat rises: pieces above the flame take the most
				var f := pow(1.0 - d / HEAT_RADIUS, 1.4) * (1.35 if p.pos.y > lp.y + 0.3 else 0.8)
				if p.cell >= 0:
					f *= 1.0 - a.wet[p.cell] * WET_SHIELD
				touched[p] = float(touched.get(p, 0.0)) + dose * f
				if p.kind == Kind.CEILING and lp.y > p.pos.y + 0.05:
					p.joist_char = minf(1.0, p.joist_char + dose * f * CHAR_RATE * 1.7)
	for p: Part in touched:
		_heat_part(p, touched[p])
	if _heat_queue.is_empty():
		for a: Variant in _painted:
			if is_instance_valid(a):
				_upload_scorch(a)
		_painted.clear()


func _heat_part(p: Part, dose: float) -> void:
	p.char_level = minf(1.0, p.char_level + dose * CHAR_RATE)
	if p.kind in [Kind.STUD, Kind.CEILING] and p.char_level > 0.16:
		p.ember_level = minf(1.0, p.ember_level + dose * EMBER_RATE * 1.15)
		p.surface_temp_c = minf(900.0, p.surface_temp_c + dose * 140.0)
	if p.char_level > 0.4:
		var burn := dose * BURN_RATE
		if p.kind == Kind.CEILING and p.opened:
			p.frame_integrity -= burn                   # joists burn faster without the board below them
		elif p.kind == Kind.STUD:
			p.integrity = maxf(0.0, p.integrity - burn * (0.65 if p.exposed else 0.20))     # board shields the studs
		else:
			p.integrity = maxf(0.0, p.integrity - burn)
	_show_burn(p)
	match p.kind:
		Kind.CEILING:
			if p.integrity <= 0.0 and not p.opened or p.frame_integrity <= 0.0:
				_start_sag(p)
		Kind.WALL:
			if p.integrity <= 0.0:
				_open_wall(p, -p.world_normal(), false)
		Kind.STUD:
			if p.integrity <= 0.0:
				_break_stud(p, p.world_normal(), true, true)
		Kind.DOOR:
			if p.integrity <= 0.0 and not p.opened:
				_force_door(p, -p.world_normal())
		Kind.WINDOW:
			if p.char_level > 0.45 and not p.opened:
				_shatter(p, p.world_normal(), 4.5)


func _start_sag(p: Part) -> void:
	if p.sag >= 0.0 or p.collapsed:
		return
	_expose_ceiling(p.asm, p.pos, p.level)
	p.sag = 0.0
	_sagging.append(p)
	_play("groan", p.world_pos(), 4.0, _rng.randf_range(0.9, 1.05))


func _update_sag(delta: float) -> void:
	for i in range(_sagging.size() - 1, -1, -1):
		var p := _sagging[i]
		p.sag += delta / SAG_TIME
		if p.sag >= 1.0:
			_sagging.remove_at(i)
			_collapse(p)
			continue
		# Hinge down from one end, slowly at first, with a shudder
		var t := p.sag * p.sag
		var side := 1.0 if p.seed_f > 0.5 else -1.0
		var turn := Basis(Vector3.RIGHT, side * 0.30 * t + 0.006 * sin(p.sag * 60.0) * t)
		var pivot := p.pos + Vector3(0.0, 0.1, -side * p.size.z * 0.5)
		var move := Transform3D(turn, pivot + Vector3.DOWN * 0.10 * t) * Transform3D(Basis.IDENTITY, -pivot)
		var sets: Array = p.joists.duplicate()
		if p.opened:
			sets.append(p.rim)
		else:
			sets.append(p.main)
			sets.append_array(p.fill)
		for e: Array in sets:
			var xf: Transform3D = e[2] if e.size() > 2 else (e[0] as Batch).xfs[int(e[1])]
			(e[0] as Batch).move(int(e[1]), move * xf)


func _collapse(p: Part) -> void:
	p.collapsed = true
	p.frame_integrity = 0.0
	var was_open := p.opened
	if not was_open:
		_open_part(p)
	(p.rim[0] as Batch).hide(int(p.rim[1]))
	for e: Array in p.joists + p.fill + p.wires:
		(e[0] as Batch).hide(int(e[1]))
	var xf := p.asm.global_transform
	for e: Array in p.joists:
		var o := (e[0] as Batch).xfs[int(e[1])].origin
		for k: float in [-0.25, 0.25]:
			var b := _spawn_debris("joist", xf * Vector3(o.x, p.pos.y - 0.22, o.z + k * p.size.z), Vector3(_rng.randf_range(-0.5, 0.5), -1.6, _rng.randf_range(-0.5, 0.5)))
			b.global_basis = xf.basis * Basis(Vector3.UP, PI * 0.5 + _rng.randf_range(-0.3, 0.3))   # still lying along the joist line
	if not was_open:
		for i in range(_rng.randi_range(4, 6)):
			_spawn_debris("drywall_burnt", xf * (p.pos + Vector3(_rng.randf_range(-0.4, 0.4), -0.35 - 0.06 * float(i % 3), _rng.randf_range(-0.4, 0.4))),
				Vector3(_rng.randf_range(-0.7, 0.7), _rng.randf_range(-2.4, -1.0), _rng.randf_range(-0.7, 0.7)))
		_spawn_debris("batt", xf * (p.pos + Vector3.DOWN * 0.3), Vector3.DOWN, 0.9)
	_puff(xf * (p.pos + Vector3.DOWN * 0.3), Vector3(0.55, 0.2, 0.55), Color(0.20, 0.19, 0.18, 0.7), 44, 1.5)
	_sparks(xf * (p.pos + Vector3.DOWN * 0.2), 70)
	_play("crash", p.world_pos(), 6.0, _rng.randf_range(0.9, 1.05))
	structure_collapsed.emit(p.world_pos(), p.asm.building_id)
	if not was_open:
		ceiling_pulled.emit(p.world_pos(), p.asm.building_id)     # the bay is open to the attic either way


# ============================================================================== queries

## True where the ceiling has been pulled or has burned through. For a cell above a ceiling this looks at the
## ceiling below it; for a point in a room, at the ceiling overhead.
func is_ceiling_open_at(world_pos: Vector3) -> bool:
	for a in assemblies:
		var lp := a.global_transform.affine_inverse() * world_pos
		if absf(lp.x) > a.half.x or absf(lp.z) > a.half.y or lp.y < -0.5:
			continue
		var level := a.levels.size() - 1
		for i in range(a.levels.size()):
			# Up to the next floor, a point belongs to this storey's ceiling
			if i + 1 == a.levels.size() or lp.y < float(a.levels[i + 1]["floor"]) - 0.02:
				level = i
				break
		var p := _tile_at(a, lp, level)
		if p != null:
			return p.opened
	return false


## True when a ceiling tile, wall panel, stud or outside wall within `radius` of the point has been opened up, by tools, fire
## or a vehicle. Doors and windows do not count: they expose no cavity.
func is_breached_near(world_pos: Vector3, radius: float = 2.0) -> bool:
	for a in assemblies:
		var lp := a.global_transform.affine_inverse() * world_pos
		for p in _parts_near(a, lp, radius + TILE):         # pieces are filed by their centre
			if p.opened and p.kind in [Kind.CEILING, Kind.WALL, Kind.STUD] and p.distance(lp) <= radius:
				return true
		for h in a.breaches:
			var q := (h["frame"] as Transform3D).affine_inverse() * lp
			var hw := float(h["w"]) * 0.5
			if q.distance_to(q.clamp(Vector3(-hw, 0.0, -SHELL_T), Vector3(hw, float(h["y1"]) - float(h["y0"]), 0.0))) <= radius:
				return true
	return false


## Entry door of the active building nearest to the point: {"found", "pos": middle of the door, "out": street side}.
func get_entry_door_near(world_pos: Vector3, radius: float = 40.0) -> Dictionary:
	var best := {"found": false, "pos": Vector3.ZERO, "out": Vector3.ZERO}
	for a in assemblies:
		if a.doors.is_empty():
			continue
		var d := a.doors[0].world_pos().distance_to(world_pos)
		if d < radius:
			radius = d
			best = {"found": true, "pos": a.doors[0].world_pos(), "out": a.doors[0].world_normal()}
	return best


## Geometry of the current building. floor_y, ceiling_y and attic_y are world heights of the ground-floor room;
## "levels" lists every storey.
func get_active_building_bounds() -> Dictionary:
	if active == null:
		return {"active": false, "center": Vector3.ZERO, "extents": Vector3.ZERO, "yaw": 0.0,
			"floor_y": 0.0, "ceiling_y": 0.0, "attic_y": 0.0, "open_vents": 0}
	var base := active.global_position.y
	var lv: Array = []
	for l in active.levels:
		lv.append({"floor_y": base + float(l["floor"]), "ceiling_y": base + float(l["ceil"]),
			"attic_y": base + float(l.get("attic_y", float(l["ceil"]) + TILE_T + JOIST_D))})
	var vents := 0
	for p in active.windows + active.doors:
		if p.opened:
			vents += 1
	var top: float = lv[-1]["attic_y"]
	var floor_y: float = lv[0]["floor_y"]
	return {
		"active": true, "building_id": active.building_id, "label": active.label,
		"center": Vector3(active.global_position.x, 0.5 * (floor_y + top), active.global_position.z),
		"extents": Vector3(active.half.x, 0.5 * (top - floor_y), active.half.y), "yaw": active.rotation.y,
		"floor_y": floor_y, "ceiling_y": lv[0]["ceiling_y"], "attic_y": lv[0]["attic_y"],
		"open_vents": vents, "levels": lv,
	}


## Blows out the nearest intact window, glass flying outward.
func trigger_window_blowout(world_pos: Vector3) -> void:
	var best: Part = null
	var best_d := 12.0
	for a in assemblies:
		for p in a.windows:
			var d := p.world_pos().distance_to(world_pos)
			if d < 1.0 and p.opened:
				return                                      # that one is already out
			if not p.opened and d < best_d:
				best_d = d
				best = p
	if best != null:
		var out := best.world_normal()
		_shatter(best, out, 5.5)
		_puff(best.world_pos() + out * 0.3, Vector3(0.4, 0.4, 0.4), Color(0.10, 0.10, 0.10, 0.6), 30, 1.3)
		_sparks(best.world_pos() + out * 0.2, 30)


## Counts over all active buildings. "studs", "pipes" and "wires" are what the blueprints hold; "exposed_*" is what open
## walls show, "severed_studs" what has been cut, broken or burned through.
func get_skeleton_stats() -> Dictionary:
	var out := {"active_blueprints": 0, "wall_blueprints": 0, "predetermined_studs": 0, "exposed_studs": 0, "severed_studs": 0,
		"charred_studs": 0, "burned_through_studs": 0, "avg_stud_integrity": 1.0,
		"predetermined_pipes": 0, "exposed_pipes": 0, "leaking_pipes": 0, "predetermined_wires": 0, "exposed_wires": 0, "arced_wires": 0,
		"predetermined_batts": 0, "exposed_batts": 0, "stud_bays": 0, "predetermined_joists": 0, "exposed_joists": 0,
		"open_sheets": 0, "passages": 0, "stub_instances": 0, "framing_draw_calls": 0, "max_framing_draw_calls": 0}
	var stud_integrity_sum := 0.0
	for a in assemblies:
		out["active_blueprints"] += 1
		for wall in a.plans:
			out["wall_blueprints"] += 1
			out["passages"] += wall.gaps.size()
			for p in wall.studs + wall.upper:
				out["predetermined_studs"] += 1
				out["exposed_studs"] += 1 if p.exposed else 0
				out["severed_studs"] += 1 if p.opened else 0
				out["charred_studs"] += 1 if p.char_level >= 0.25 else 0
				out["burned_through_studs"] += 1 if p.burned_through else 0
				stud_integrity_sum += p.integrity
			for bay in wall.bays:
				out["stud_bays"] += 1
				for e: Array in [["pipes", bay.pipe], ["wires", bay.wire], ["batts", bay.batt]]:
					if not (e[1] as Array).is_empty():
						out["predetermined_" + str(e[0])] += 1
						out["exposed_" + str(e[0])] += 1 if bay.shown else 0
				out["leaking_pipes"] += 1 if bay.leaked else 0
				out["arced_wires"] += 1 if bay.arced else 0
			for p: Part in wall.sheets.values():
				out["open_sheets"] += 1 if p.opened else 0
		for p in a.tiles:
			out["predetermined_joists"] += p.joists.size()
			out["exposed_joists"] += p.joists.size() if p.exposed else 0
			out["open_sheets"] += 1 if p.opened else 0
		out["stub_instances"] += (a.batches["stub"] as Batch).live.size()
		var draws := 0
		for key: String in KIT.keys() + ["cable"]:
			draws += 1 if (a.batches[key] as Batch).node.visible else 0
		out["framing_draw_calls"] += draws
		out["max_framing_draw_calls"] = maxi(out["max_framing_draw_calls"], draws)
	if int(out["predetermined_studs"]) > 0:
		out["avg_stud_integrity"] = stud_integrity_sum / float(out["predetermined_studs"])
	return out


## V16-1B: Inspectable charring & integrity state for heated/damaged framing members.
func get_framing_states(building_id: String = "") -> Array[Dictionary]:
	var out: Array[Dictionary] = []
	for a in assemblies:
		if not building_id.is_empty() and a.building_id != building_id:
			continue
		for wall in a.plans:
			for p in wall.studs + wall.upper:
				if p.char_level <= 0.001 and p.integrity >= 0.999 and not p.burned_through:
					continue
				out.append({
					"building_id": a.building_id, "part_id": p.id, "kind": "stud",
					"pos": p.world_pos(), "char_level": p.char_level, "ember_level": p.ember_level,
					"integrity": p.integrity, "surface_temp_c": p.surface_temp_c,
					"exposed": p.exposed, "opened": p.opened, "burned_through": p.burned_through,
				})
	return out


## The framing plan of an active building, one entry per wall: world position of its start, direction, stud positions along
## it in metres, and the bays that hold insulation, water pipes and cables.
func get_blueprint(building_id: String) -> Array[Dictionary]:
	var out: Array[Dictionary] = []
	for a in assemblies:
		if a.building_id != building_id:
			continue
		for wall in a.plans:
			var studs: Array[float] = []
			for p in wall.studs:
				studs.append(snappedf(p.s, 0.001))
			var held := {"batts": [], "pipes": [], "wires": []}
			for bay in wall.bays:
				for e: Array in [["batts", bay.batt, bay.mid()], ["pipes", bay.pipe, bay.pipe_s], ["wires", bay.wire, bay.wire_s]]:
					if not (e[1] as Array).is_empty():
						(held[e[0]] as Array).append(snappedf(e[2], 0.001))
			var xf := a.global_transform * wall.frame
			var entry := {"start": (xf * Vector3(0.0, wall.y0, 0.0)).snapped(Vector3.ONE * 0.01), "along": xf.basis.x.snapped(Vector3.ONE * 0.001),
				"out": xf.basis.z.snapped(Vector3.ONE * 0.001), "length": snappedf(wall.length, 0.001), "height": snappedf(wall.y1 - wall.y0, 0.001),
				"exterior": wall.exterior, "hull": wall.hull, "header": wall.header, "storey": wall.band if wall.exterior else wall.level, "openings": wall.openings.size(), "studs": studs}
			entry.merge(held)
			out.append(entry)
	return out


func get_debris_count() -> int:
	return _debris_live.size()


# ============================================================================== per-frame

func _process(delta: float) -> void:
	_clock += delta
	_poll += delta
	if _poll > 0.5:
		_poll = 0.0
		_follow_dispatch()
		if not _furnished:
			_adopt_interiors()
	_heat_t += delta
	if not _heat_queue.is_empty():
		_work_heat(_heat_step)
	elif _heat_t >= HEAT_TICK and not _heat.is_empty():
		_heat_t = 0.0
		_heat_queue = _heat.values()
		_heat = {}
		_heat_step = ceili(_heat_queue.size() / 8.0)
	for a in assemblies:
		if a.surface_live and _clock - a.aged_at >= SURFACE_TICK:
			_upload_scorch(a)
			_cool_framing_embers(a, SURFACE_TICK)
			break                                # one building per frame
	if not _sagging.is_empty():
		_update_sag(delta)
	_update_structural_assemblies(delta)
	_update_debris(delta)
	for i in range(_leaks.size() - 1, -1, -1):
		if _clock > float(_leaks[i]["until"]):
			(_leaks[i]["emitter"] as GPUParticles3D).emitting = false
			_leaks.remove_at(i)
	if _flash_until > 0.0:
		_flash.visible = _clock < _flash_until
		_flash.light_energy = _rng.randf_range(0.5, 7.0)
		if not _flash.visible:
			_flash_until = 0.0
	for v in _voices:
		if float(v["until"]) > 0.0 and _clock > float(v["until"]):
			v["until"] = 0.0
			(v["player"] as AudioStreamPlayer3D).stop()


## Houses activated before their interiors were furnished got stand-in partitions. Once the real ones are there, untouched
## houses are drawn up again around them, so a house has the same framing now and after a restart.
func _adopt_interiors() -> void:
	_find_links()
	if detailed_interiors == null or detailed_interiors.interiors.is_empty():
		return
	_furnished = true
	var was := active
	for a in assemblies.duplicate():
		if a.source != "walkin" or a.interior != null or not a.shell_hp.is_empty() or a.parts.any(func(p: Part) -> bool: return p.opened or p.integrity < 1.0):
			continue
		var at := Vector3(float(a.record[0]), float(a.record[5]), float(a.record[1]))
		var label: String = a.label
		var current: bool = a == was
		_release(a)
		activate_building_near(at, label)
		if current:
			was = active
	if was != null:
		_make_current(was)


## Every new BOEC callout opens up its incident building.
func _follow_dispatch() -> void:
	if not is_instance_valid(dispatch_mgr):
		_find_links()
		if not is_instance_valid(dispatch_mgr):
			return
	var call_d := dispatch_mgr.active_call
	var key := "" if call_d.is_empty() else "%s|%s|%s" % [call_d.get("name", ""), call_d.get("x", 0), call_d.get("z", 0)]
	if key == _last_call:
		return
	_last_call = key
	if not key.is_empty():
		activate_building_near(Vector3(float(call_d["x"]), float(call_d["y"]), float(call_d["z"])), str(call_d.get("name", "")))


# ============================================================================== debris

func _spawn_debris(kind: String, at: Vector3, velocity: Vector3, scale_f: float = 1.0) -> RigidBody3D:
	var b: RigidBody3D
	if not _debris_free.is_empty():
		b = _debris_free.pop_back()
	elif _debris_live.size() < MAX_DEBRIS:
		b = _new_debris_body()
	else:
		b = _debris_live.pop_front()["body"]               # pool exhausted: recycle the oldest
	var spec: Array = DEBRIS_BODY[kind]
	var s := scale_f * _rng.randf_range(0.82, 1.15)
	var cs := b.get_child(0) as CollisionShape3D
	var mi := b.get_child(1) as MeshInstance3D
	var size := (spec[0] as Vector3) * s
	(cs.shape as BoxShape3D).size = _solid_size(size)
	cs.disabled = false
	mi.mesh = _debris_mesh[kind]
	mi.material_override = _debris_mat.get(kind)
	mi.scale = Vector3.ONE * s
	mi.transparency = 0.0
	b.mass = float(spec[1]) * s * s
	b.linear_damp = 1.6 if kind == "batt" else 0.12
	b.visible = true
	b.freeze = false
	b.sleeping = false
	b.set_meta("debris_kind", kind)
	# Flat-ish start so sheets land like sheets
	var turn := Basis.from_euler(Vector3(_rng.randf_range(-0.7, 0.7), _rng.randf_range(-PI, PI), _rng.randf_range(-0.7, 0.7)))
	b.global_transform = Transform3D(turn, at)
	b.linear_velocity = velocity
	b.angular_velocity = Vector3(_rng.randf_range(-4, 4), _rng.randf_range(-3, 3), _rng.randf_range(-4, 4)) * (0.4 if kind == "batt" else 1.0)
	b.reset_physics_interpolation()
	_debris_live.append({"body": b, "age": 0.0})
	return b


func _new_debris_body() -> RigidBody3D:
	var b := RigidBody3D.new()
	b.name = "Debris_%d" % (_debris_live.size() + _debris_free.size())
	b.collision_layer = LAYER_DEBRIS
	b.collision_mask = LAYER_FLOOR | LAYER_WALL | 16 | LAYER_DEBRIS
	b.continuous_cd = true
	b.can_sleep = true
	b.angular_damp = 0.6
	var pm := PhysicsMaterial.new()
	pm.friction = 0.85
	pm.bounce = 0.06
	b.physics_material_override = pm
	var cs := CollisionShape3D.new()
	cs.shape = BoxShape3D.new()
	b.add_child(cs)
	var mi := MeshInstance3D.new()
	mi.layers = RENDER_LAYER
	b.add_child(mi)
	add_child(b)
	return b


func _update_debris(delta: float) -> void:
	var crowded := _debris_live.size() - DEBRIS_SOFT_CAP
	for i in range(_debris_live.size()):
		var d := _debris_live[i]
		d["age"] += delta
		if i < crowded and float(d["age"]) < DEBRIS_LIFE and float(d["age"]) > 3.0:
			d["age"] = DEBRIS_LIFE
		var over := float(d["age"]) - DEBRIS_LIFE
		if over >= 0.0:
			var b: RigidBody3D = d["body"]
			b.freeze = true
			(b.get_child(1) as MeshInstance3D).transparency = clampf(over / DEBRIS_FADE, 0.0, 1.0)
	for i in range(_debris_live.size() - 1, -1, -1):
		if float(_debris_live[i]["age"]) >= DEBRIS_LIFE + DEBRIS_FADE:
			var b: RigidBody3D = _debris_live[i]["body"]
			_debris_live.remove_at(i)
			_park_debris(b)


func _park_debris(b: RigidBody3D) -> void:
	b.visible = false
	(b.get_child(0) as CollisionShape3D).disabled = true
	_debris_free.append(b)


func _splinters(at: Vector3, dir: Vector3, count: int) -> void:
	for i in range(count):
		_spawn_debris("splinter", at + Vector3(_rng.randf_range(-0.08, 0.08), _rng.randf_range(-0.2, 0.2), _rng.randf_range(-0.08, 0.08)),
			dir * _rng.randf_range(0.8, 2.8) + Vector3(_rng.randf_range(-1, 1), _rng.randf_range(0.2, 1.8), _rng.randf_range(-1, 1)), _rng.randf_range(0.5, 1.2))


func _load_debris() -> void:
	for kind: String in DEBRIS_GLB:
		var mesh := _mesh_from_glb(DEBRIS_GLB[kind])
		if mesh == null:
			push_warning("DestructibleStructureManager: missing %s, using a box" % DEBRIS_GLB[kind])
			var bm := BoxMesh.new()
			bm.size = (DEBRIS_BODY[kind] as Array)[0]
			mesh = bm
		else:
			for s in range(mesh.get_surface_count()):
				var m := mesh.surface_get_material(s) as StandardMaterial3D
				if m != null:
					m.vertex_color_use_as_albedo = true
		_debris_mesh[kind] = mesh
	_debris_mesh["drywall_burnt"] = _debris_mesh["drywall"]
	var burnt := StandardMaterial3D.new()
	burnt.vertex_color_use_as_albedo = true
	burnt.albedo_color = Color(0.20, 0.17, 0.15)
	burnt.roughness = 0.96
	burnt.cull_mode = BaseMaterial3D.CULL_DISABLED
	_debris_mat["drywall_burnt"] = burnt
	_debris_mesh["splinter"] = _splinter_mesh()
	var fir := StandardMaterial3D.new()
	fir.albedo_color = Color(0.80, 0.60, 0.38)
	fir.roughness = 0.85
	_debris_mat["splinter"] = fir
	var stick := BoxMesh.new()
	stick.size = (DEBRIS_BODY["timber"] as Array)[0]
	_debris_mesh["timber"] = stick
	_debris_mat["timber"] = fir
	_debris_mesh["masonry"] = _rubble_mesh((DEBRIS_BODY["masonry"] as Array)[0])
	var brick := StandardMaterial3D.new()
	brick.albedo_color = Color(0.47, 0.25, 0.18)
	brick.roughness = 0.95
	_debris_mat["masonry"] = brick


func _scene_from_glb(path: String) -> Node:
	var root: Node = null
	if ResourceLoader.exists(path):
		var sc := load(path) as PackedScene
		if sc != null:
			root = sc.instantiate()
	elif FileAccess.file_exists(path):
		# Built but not imported by the editor yet
		var doc := GLTFDocument.new()
		var state := GLTFState.new()
		if doc.append_from_file(path, state) == OK:
			root = doc.generate_scene(state)
	return root


func _mesh_from_glb(path: String) -> Mesh:
	var root := _scene_from_glb(path)
	if root == null:
		return null
	var out: Mesh = null
	var todo: Array[Node] = [root]
	while not todo.is_empty() and out == null:
		var n: Node = todo.pop_back()
		if n is MeshInstance3D:
			out = (n as MeshInstance3D).mesh
		todo.append_array(n.get_children())
	root.free()
	return out


# ============================================================================== dust and embers

func _make_particles() -> void:
	# Soft round puff with some break-up
	var noise := FastNoiseLite.new()
	noise.frequency = 0.035
	var img := Image.create(64, 64, false, Image.FORMAT_RGBA8)
	for y in range(64):
		for x in range(64):
			var d := Vector2(float(x) - 31.5, float(y) - 31.5).length() / 31.5
			var a := clampf(1.0 - d, 0.0, 1.0)
			a = a * a * (3.0 - 2.0 * a) * clampf(0.62 + 0.55 * noise.get_noise_2d(x, y), 0.0, 1.0)
			img.set_pixel(x, y, Color(1.0, 1.0, 1.0, a))
	var tex := ImageTexture.create_from_image(img)

	var dust := StandardMaterial3D.new()
	dust.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	dust.billboard_mode = BaseMaterial3D.BILLBOARD_PARTICLES
	dust.billboard_keep_scale = true
	dust.vertex_color_use_as_albedo = true
	dust.albedo_texture = tex
	dust.roughness = 1.0
	dust.specular_mode = BaseMaterial3D.SPECULAR_DISABLED
	dust.proximity_fade_enabled = true
	dust.proximity_fade_distance = 0.35
	dust.distance_fade_mode = BaseMaterial3D.DISTANCE_FADE_PIXEL_ALPHA
	dust.distance_fade_min_distance = 0.25
	dust.distance_fade_max_distance = 1.1
	for i in range(5):
		var pm := ParticleProcessMaterial.new()
		pm.emission_shape = ParticleProcessMaterial.EMISSION_SHAPE_BOX
		pm.direction = Vector3.DOWN
		pm.spread = 120.0
		pm.initial_velocity_min = 0.3
		pm.initial_velocity_max = 1.5
		pm.damping_min = 0.9
		pm.damping_max = 1.8
		pm.gravity = Vector3(0.0, -0.22, 0.0)
		pm.angle_min = -180.0
		pm.angle_max = 180.0
		pm.scale_min = 0.45
		pm.scale_max = 1.1
		pm.scale_curve = _curve([Vector2(0.0, 0.55), Vector2(0.2, 1.0), Vector2(1.0, 1.7)])
		pm.color_ramp = _ramp([Color(1, 1, 1, 0.0), Color(1, 1, 1, 1.0), Color(1, 1, 1, 0.4), Color(1, 1, 1, 0.0)], [0.0, 0.10, 0.45, 1.0])
		_clouds.append(_emitter("Dust_%d" % i, pm, dust, Vector2(0.72, 0.72), 2.8))

	var glow := StandardMaterial3D.new()
	glow.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	glow.billboard_mode = BaseMaterial3D.BILLBOARD_PARTICLES
	glow.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	glow.blend_mode = BaseMaterial3D.BLEND_MODE_ADD
	glow.vertex_color_use_as_albedo = true
	glow.albedo_texture = tex
	glow.albedo_color = Color(3.2, 1.25, 0.28)
	for i in range(3):
		var pm := ParticleProcessMaterial.new()
		pm.emission_shape = ParticleProcessMaterial.EMISSION_SHAPE_BOX
		pm.emission_box_extents = Vector3(0.5, 0.15, 0.5)
		pm.direction = Vector3.DOWN
		pm.spread = 110.0
		pm.initial_velocity_min = 0.5
		pm.initial_velocity_max = 3.0
		pm.gravity = Vector3(0.0, -2.6, 0.0)
		pm.turbulence_enabled = true
		pm.turbulence_noise_strength = 1.4
		pm.turbulence_noise_scale = 2.5
		pm.scale_min = 0.5
		pm.scale_max = 1.4
		pm.color_ramp = _ramp([Color(1, 1, 0.8, 1), Color(1, 0.6, 0.3, 1), Color(0.6, 0.1, 0.0, 0)], [0.0, 0.5, 1.0])
		_embers.append(_emitter("Embers_%d" % i, pm, glow, Vector2(0.028, 0.028), 2.2))

	# Water under mains pressure: a fan of fine spray
	var spray := dust.duplicate() as StandardMaterial3D
	spray.shading_mode = BaseMaterial3D.SHADING_MODE_PER_PIXEL
	spray.roughness = 0.2
	for i in range(2):
		var pm := ParticleProcessMaterial.new()
		pm.direction = Vector3.BACK
		pm.spread = 16.0
		pm.initial_velocity_min = 2.6
		pm.initial_velocity_max = 5.2
		pm.gravity = Vector3(0.0, -7.5, 0.0)
		pm.damping_min = 0.6
		pm.damping_max = 1.6
		pm.scale_min = 0.5
		pm.scale_max = 1.5
		pm.scale_curve = _curve([Vector2(0.0, 0.35), Vector2(0.4, 1.0), Vector2(1.0, 1.9)])
		pm.color_ramp = _ramp([Color(0.86, 0.93, 1.0, 0.75), Color(0.88, 0.94, 1.0, 0.35), Color(0.9, 0.95, 1.0, 0.0)], [0.0, 0.45, 1.0])
		var e := _emitter("PipeLeak_%d" % i, pm, spray, Vector2(0.07, 0.07), 0.75)
		e.one_shot = false
		e.explosiveness = 0.0
		e.amount = 160
		_mists.append(e)

	var arc := glow.duplicate() as StandardMaterial3D
	arc.albedo_color = Color(2.2, 3.4, 6.0)
	var am := ParticleProcessMaterial.new()
	am.direction = Vector3.UP
	am.spread = 180.0
	am.initial_velocity_min = 1.0
	am.initial_velocity_max = 5.0
	am.gravity = Vector3(0.0, -9.0, 0.0)
	am.scale_min = 0.4
	am.scale_max = 1.3
	am.color_ramp = _ramp([Color(1, 1, 1, 1), Color(1, 0.85, 0.5, 1), Color(0.8, 0.3, 0.1, 0)], [0.0, 0.4, 1.0])
	_arcs = _emitter("WireArc", am, arc, Vector2(0.022, 0.022), 0.6)
	_arcs.amount = 70
	_flash = OmniLight3D.new()
	_flash.name = "WireArcFlash"
	_flash.light_color = Color(0.62, 0.78, 1.0)
	_flash.omni_range = 5.0
	_flash.shadow_enabled = false
	_flash.visible = false
	add_child(_flash)


func _emitter(nm: String, pm: ParticleProcessMaterial, mat: Material, size: Vector2, life: float) -> GPUParticles3D:
	var e := GPUParticles3D.new()
	e.name = nm
	e.emitting = false
	e.one_shot = true
	e.explosiveness = 0.92
	e.lifetime = life
	e.process_material = pm
	var q := QuadMesh.new()
	q.size = size
	q.material = mat
	e.draw_pass_1 = q
	e.visibility_aabb = AABB(Vector3(-4, -4, -4), Vector3(8, 8, 8))
	e.layers = RENDER_LAYER
	e.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	add_child(e)
	return e


func _curve(pts: Array) -> CurveTexture:
	var c := Curve.new()
	c.max_value = 2.0
	for p: Vector2 in pts:
		c.add_point(p)
	var t := CurveTexture.new()
	t.curve = c
	return t


func _ramp(colors: Array, offsets: Array) -> GradientTexture1D:
	var g := Gradient.new()
	g.colors = PackedColorArray(colors)
	g.offsets = PackedFloat32Array(offsets)
	var t := GradientTexture1D.new()
	t.gradient = g
	return t


func _puff(at: Vector3, extents: Vector3, color: Color, amount: int, speed: float) -> void:
	var e := _clouds[_cloud_i]
	_cloud_i = (_cloud_i + 1) % _clouds.size()
	var pm := e.process_material as ParticleProcessMaterial
	pm.emission_box_extents = extents
	pm.color = color
	pm.initial_velocity_max = 1.5 * speed
	if e.amount != amount:
		e.amount = amount
	e.global_position = at
	e.restart()


func _sparks(at: Vector3, amount: int) -> void:
	var e := _embers[_ember_i]
	_ember_i = (_ember_i + 1) % _embers.size()
	if e.amount != amount:
		e.amount = amount
	e.global_position = at
	e.restart()


# ============================================================================== sound

func _make_voices() -> void:
	if not sound_enabled:
		return
	for i in range(6):
		var gen := AudioStreamGenerator.new()
		gen.mix_rate = SAMPLE_RATE
		gen.buffer_length = SOUND_BUFFER
		var pl := AudioStreamPlayer3D.new()
		pl.name = "StructureVoice_%d" % i
		pl.stream = gen
		pl.unit_size = 7.0
		pl.max_distance = 90.0
		add_child(pl)
		_voices.append({"player": pl, "until": 0.0})


func _play(sound: String, at: Vector3, volume_db: float, pitch: float) -> void:
	if _voices.is_empty() or not is_inside_tree():
		return
	_wait_for_sounds()
	var v := _voices[_voice_i]
	_voice_i = (_voice_i + 1) % _voices.size()
	var pl: AudioStreamPlayer3D = v["player"]
	pl.stop()
	pl.global_position = at
	pl.volume_db = volume_db
	pl.pitch_scale = pitch
	pl.play()
	var pb := pl.get_stream_playback() as AudioStreamGeneratorPlayback
	var buf: PackedVector2Array = _sounds[sound]
	if pb != null:
		pb.push_buffer(buf.slice(0, mini(buf.size(), pb.get_frames_available())))
	v["until"] = _clock + float(buf.size()) / SAMPLE_RATE / pitch + 0.15


func _wait_for_sounds() -> void:
	if _sound_task >= 0:
		WorkerThreadPool.wait_for_task_completion(_sound_task)
		_sound_task = -1


## Runs on a worker thread. Every sound is filtered noise bursts plus a few decaying tones.
func _bake_sounds() -> void:
	var rng := RandomNumberGenerator.new()
	rng.seed = 77
	# Dry tearing: many short cracks over a papery hiss, then pieces landing
	var bursts: Array = []
	for i in range(26):
		bursts.append([rng.randf_range(0.0, 0.34), rng.randf_range(0.006, 0.030), rng.randf_range(0.25, 0.9), rng.randf_range(0.30, 0.85)])
	for i in range(7):
		bursts.append([rng.randf_range(0.48, 0.95), rng.randf_range(0.03, 0.07), rng.randf_range(0.2, 0.5), rng.randf_range(0.08, 0.2)])
	_sounds["crunch"] = _render(rng, 1.15, bursts, [[92.0, 9.0, 0.35, 0.0]], 0.10, 0.5)
	# Axe: hard click, board resonance, short debris tail
	_sounds["chop"] = _render(rng, 0.42, [[0.0, 0.006, 1.0, 0.95], [0.004, 0.035, 0.8, 0.35], [0.09, 0.02, 0.2, 0.5], [0.15, 0.03, 0.15, 0.4]],
		[[165.0, 22.0, 0.7, 0.0], [310.0, 34.0, 0.35, 0.0], [72.0, 15.0, 0.5, 0.0]], 0.0, 1.0)
	# Latch and frame letting go
	_sounds["snap"] = _render(rng, 0.9, [[0.0, 0.004, 1.0, 1.0], [0.018, 0.012, 0.9, 0.8], [0.05, 0.02, 0.7, 0.6], [0.11, 0.03, 0.4, 0.45], [0.38, 0.05, 0.8, 0.12]],
		[[2350.0, 24.0, 0.28, 0.0], [3900.0, 30.0, 0.16, 0.0], [120.0, 12.0, 0.6, 0.0], [84.0, 9.0, 0.7, 0.38]], 0.0, 1.0)
	# Glass: bright burst and a shower of short rings
	var rings: Array = []
	for i in range(34):
		rings.append([rng.randf_range(2300.0, 7800.0), rng.randf_range(14.0, 42.0), rng.randf_range(0.05, 0.20), absf(rng.randfn(0.0, 0.32))])
	_sounds["glass"] = _render(rng, 1.3, [[0.0, 0.02, 0.9, 1.0], [0.02, 0.07, 0.4, 0.9]], rings, 0.0, 1.0)
	_sounds["groan"] = _groan(rng)
	_sounds["hiss"] = _render(rng, 2.4, [[0.0, 0.02, 0.9, 0.9], [0.0, 0.9, 0.45, 0.85]], [[1900.0, 3.0, 0.06, 0.0]], 0.5, 2.4)
	var zaps: Array = []
	for i in range(16):
		zaps.append([float(i) / 60.0 + rng.randf_range(0.0, 0.004), 0.004, rng.randf_range(0.4, 1.0), 1.0])
	_sounds["arc"] = _render(rng, 0.45, zaps, [[120.0, 7.0, 0.8, 0.0], [240.0, 9.0, 0.4, 0.0]], 0.0, 1.0)
	var falls: Array = [[0.0, 0.05, 1.0, 0.25]]
	for i in range(18):
		falls.append([rng.randf_range(0.0, 0.9), rng.randf_range(0.02, 0.09), rng.randf_range(0.3, 0.9), rng.randf_range(0.05, 0.45)])
	_sounds["crash"] = _render(rng, 1.8, falls, [[46.0, 4.0, 1.0, 0.0], [71.0, 6.0, 0.7, 0.02], [58.0, 5.0, 0.6, 0.34]], 0.06, 0.8)


## bursts: [start, decay time, gain, brightness 0..1]; tones: [hz, decay per second, gain, start]
func _render(rng: RandomNumberGenerator, length: float, bursts: Array, tones: Array, hiss: float, hiss_len: float) -> PackedVector2Array:
	var n := int(length * SAMPLE_RATE)
	var mix := PackedFloat32Array()
	mix.resize(n)
	for b: Array in bursts:
		var i0 := int(float(b[0]) * SAMPLE_RATE)
		var decay := exp(-1.0 / (float(b[1]) * SAMPLE_RATE))
		var env := float(b[2])
		var lp := 0.0
		for i in range(i0, mini(n, i0 + int(float(b[1]) * SAMPLE_RATE * 6.0))):
			lp += (rng.randf_range(-1.0, 1.0) - lp) * float(b[3])
			mix[i] += lp * env
			env *= decay
	for t: Array in tones:
		var i0 := int(float(t[3]) * SAMPLE_RATE)
		var decay := exp(-float(t[1]) / SAMPLE_RATE)
		var env := float(t[2])
		var w := TAU * float(t[0]) / SAMPLE_RATE
		for i in range(i0, n):
			mix[i] += sin(w * float(i - i0)) * env
			env *= decay
			if env < 0.0008:
				break
	if hiss > 0.0:
		var m := int(hiss_len * SAMPLE_RATE)
		for i in range(mini(m, n)):
			mix[i] += rng.randf_range(-1.0, 1.0) * hiss * sin(PI * float(i) / float(m))
	return _to_frames(mix)


## Timber under load: slow stick-slip creaks whose rate climbs until the member gives way.
func _groan(rng: RandomNumberGenerator) -> PackedVector2Array:
	var n := int(1.7 * SAMPLE_RATE)
	var mix := PackedFloat32Array()
	mix.resize(n)
	var phase := 0.0
	var slip := 0.0
	var ring := 0.0
	for i in range(n):
		var t := float(i) / float(n)
		var hz := 26.0 + 46.0 * t * t + 7.0 * sin(t * 19.0)
		phase += hz / SAMPLE_RATE
		if phase >= 1.0:
			phase -= 1.0
			slip = rng.randf_range(0.5, 1.0)
		slip *= 0.9965
		ring += TAU * (168.0 + 60.0 * sin(t * 5.0)) / SAMPLE_RATE
		mix[i] = (sin(ring) * 0.6 + sin(ring * 2.7) * 0.25 + sin(ring * 0.5) * 0.5) * slip * minf(1.0, t * 5.0) * (0.45 + 0.55 * t)
	return _to_frames(mix)


func _to_frames(mix: PackedFloat32Array) -> PackedVector2Array:
	var peak := 0.001
	for s in mix:
		peak = maxf(peak, absf(s))
	var out := PackedVector2Array()
	out.resize(mix.size())
	var fade := mini(400, mix.size())
	for i in range(mix.size()):
		var g := minf(1.0, float(mix.size() - i) / float(fade))
		var s := tanh(mix[i] / peak * 1.5) * 0.8 * g
		out[i] = Vector2(s, s)
	return out


# ============================================================================== meshes

## Triangle soup with flat normals. Colour red = material zone: 0 paint, 0.5 gypsum, 1 kraft paper. Green = white trim.
class Soup:
	extends RefCounted
	var v := PackedVector3Array()
	var n := PackedVector3Array()
	var c := PackedColorArray()

	## Any corner order: winding follows the given normal (Godot front faces are clockwise).
	func tri(a: Vector3, b: Vector3, d: Vector3, nrm: Vector3, col: Color) -> void:
		if (b - a).cross(d - a).dot(nrm) > 0.0:
			v.append_array([a, d, b])
		else:
			v.append_array([a, b, d])
		for i in range(3):
			n.append(nrm)
			c.append(col)

	func quad(p: Array[Vector3], nrm: Vector3, col: Color) -> void:
		tri(p[0], p[1], p[2], nrm, col)
		tri(p[0], p[2], p[3], nrm, col)

	## cols: colour per face in the order +X -X +Y -Y +Z -Z, or a single colour for all.
	func box(lo: Vector3, hi: Vector3, cols: Array) -> void:
		for axis in range(3):
			for side in range(2):
				var nrm := Vector3.ZERO
				nrm[axis] = 1.0 if side == 0 else -1.0
				var u := (axis + 1) % 3
				var w := (axis + 2) % 3
				var pts: Array[Vector3] = []
				for k: Array in [[0, 0], [1, 0], [1, 1], [0, 1]]:
					var p := Vector3.ZERO
					p[axis] = hi[axis] if side == 0 else lo[axis]
					p[u] = hi[u] if k[0] == 1 else lo[u]
					p[w] = hi[w] if k[1] == 1 else lo[w]
					pts.append(p)
				quad(pts, nrm, cols[(axis * 2 + side) % cols.size()])

	func commit(into: ArrayMesh = null) -> ArrayMesh:
		var m := into if into != null else ArrayMesh.new()
		var arr: Array = []
		arr.resize(Mesh.ARRAY_MAX)
		arr[Mesh.ARRAY_VERTEX] = v
		arr[Mesh.ARRAY_NORMAL] = n
		arr[Mesh.ARRAY_COLOR] = c
		m.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arr)
		return m


const PAINT := Color(0.0, 0.0, 0.0)
const CORE := Color(0.5, 0.0, 0.0)
const KRAFT := Color(1.0, 0.0, 0.0)
const TRIM := Color(0.0, 1.0, 0.0)


## The framing kit: nine meshes sharing one set of textures.
func _load_kit() -> void:
	var found: Dictionary = {}
	var root := _scene_from_glb(KIT_GLB)
	if root != null:
		for n in root.find_children("*", "MeshInstance3D", true, false):
			found[String(n.name)] = (n as MeshInstance3D).mesh
		root.free()
	var skin: BaseMaterial3D = null
	for key: String in KIT:
		var mesh: Mesh = found.get(KIT[key][0])
		if mesh == null:
			push_warning("DestructibleStructureManager: no %s in %s, using a box" % [KIT[key][0], KIT_GLB])
			var size: Vector3 = KIT[key][1]
			var s := Soup.new()
			s.box(Vector3(-size.x * 0.5, 0.0, -size.z * 0.5), Vector3(size.x * 0.5, size.y, size.z * 0.5), [PAINT])
			mesh = s.commit()
		elif skin == null:
			skin = mesh.surface_get_material(0) as BaseMaterial3D
		_meshes[key] = mesh
	var shader := Shader.new()
	shader.code = FRAME_SHADER
	var m := ShaderMaterial.new()
	m.shader = shader
	if skin != null:
		m.set_shader_parameter("kit_albedo", skin.albedo_texture)
		m.set_shader_parameter("kit_normal", skin.normal_texture)
		m.set_shader_parameter("kit_orm", skin.roughness_texture)
		m.set_shader_parameter("textured", true)
	_mats["frame"] = m


func _make_meshes() -> void:
	_load_kit()
	var h := Vector3.ONE * 0.5
	var s := Soup.new()
	s.box(-h, h, [PAINT])
	_meshes["box"] = s.commit()
	s = Soup.new()
	s.box(-h, h, [CORE, CORE, KRAFT, PAINT, CORE, CORE])
	_meshes["tile"] = s.commit()
	s = Soup.new()
	s.box(-h, h, [CORE, CORE, CORE, CORE, PAINT, KRAFT])
	_meshes["panel"] = s.commit()
	# Lower panel carries the 140 x 14 mm baseboard (unit space: 1.22 m tall, 16 mm thick)
	s.box(Vector3(-0.5, -0.5, 0.5), Vector3(0.5, -0.5 + 0.14 / SHEET, 0.5 + 0.014 / BOARD_T), [TRIM])
	_meshes["panel_base"] = s.commit()
	_meshes["tile_rim"] = _torn_ring(false, 0.022, 0.062, 23)
	_meshes["glass_rim"] = _torn_ring(true, 0.01, 0.26, 7)
	_meshes["romex"] = _romex_mesh()


## What is left around the edge of a broken sheet. Unit size; upright rings face +Z, flat ones face -Y.
func _torn_ring(upright: bool, bite_min: float, bite_max: float, per_side: int) -> ArrayMesh:
	var rng := RandomNumberGenerator.new()
	rng.seed = per_side * 31
	var edge: Array[Vector2] = []
	var corners: Array[Vector2] = [Vector2(-0.5, -0.5), Vector2(0.5, -0.5), Vector2(0.5, 0.5), Vector2(-0.5, 0.5)]
	for k in range(4):
		for i in range(per_side):
			edge.append(corners[k].lerp(corners[(k + 1) % 4], float(i) / float(per_side)))
	var inner: Array[Vector2] = []
	var paper: Array[Vector2] = []
	for i in range(edge.size()):
		var bite := rng.randf_range(bite_min, bite_max) * (1.0 if i % 2 == 0 else 0.55)
		inner.append(edge[i] * (1.0 - 2.0 * bite))
		paper.append(edge[i] * (1.0 - 2.0 * (bite + rng.randf_range(0.0, 0.03))))      # backing paper tears past the core
	var place := func(p: Vector2, depth: float) -> Vector3:
		return Vector3(p.x, p.y, -depth) if upright else Vector3(p.x, depth, p.y)
	var face := Vector3.BACK if upright else Vector3.DOWN
	var s := Soup.new()
	for i in range(edge.size()):
		var j := (i + 1) % edge.size()
		var front: Array[Vector3] = [place.call(edge[i], -0.5), place.call(edge[j], -0.5), place.call(inner[j], -0.5), place.call(inner[i], -0.5)]
		var back: Array[Vector3] = [place.call(edge[i], 0.5), place.call(edge[j], 0.5), place.call(paper[j], 0.5), place.call(paper[i], 0.5)]
		var lip: Array[Vector3] = [front[3], front[2], back[2], back[3]]
		s.quad(front, face, PAINT)
		s.quad(back, -face, KRAFT)
		var mid := (inner[i] + inner[j]) * 0.5
		s.quad(lip, (place.call(-mid, 0.0) as Vector3).normalized(), CORE)
	return s.commit()


## Flat 12 x 6 mm cable along X with a little slack. Y and Z are in metres, only X is stretched.
func _romex_mesh() -> ArrayMesh:
	var s := Soup.new()
	var rings := 16
	var sides := 6
	var at := func(i: int, k: int) -> Vector3:
		var x := float(i) / float(rings) - 0.5
		var ang := TAU * float(k) / float(sides)
		return Vector3(x, 0.0035 * sin(ang) - 0.014 * absf(sin(x * TAU)), 0.0065 * cos(ang) + 0.006 * sin(x * TAU))
	for i in range(rings):
		for k in range(sides):
			var ang := TAU * (float(k) + 0.5) / float(sides)
			s.quad([at.call(i, k), at.call(i + 1, k), at.call(i + 1, k + 1), at.call(i, k + 1)] as Array[Vector3], Vector3(0.0, sin(ang), cos(ang)), PAINT)
	return s.commit()


## A box with its corners knocked about.
func _rubble_mesh(size: Vector3) -> ArrayMesh:
	var rng := RandomNumberGenerator.new()
	rng.seed = 5
	var c: Array[Vector3] = []
	for i in range(8):
		var k := Vector3(1.0 if i & 1 else -1.0, 1.0 if i & 2 else -1.0, 1.0 if i & 4 else -1.0) * 0.5
		c.append(k * size * Vector3(rng.randf_range(0.6, 1.0), rng.randf_range(0.6, 1.0), rng.randf_range(0.6, 1.0)))
	var s := Soup.new()
	for f: Array in [[0, 1, 3, 2], [4, 5, 7, 6], [0, 1, 5, 4], [2, 3, 7, 6], [0, 2, 6, 4], [1, 3, 7, 5]]:
		for t: Array in [[f[0], f[1], f[2]], [f[0], f[2], f[3]]]:
			var n := (c[t[1]] - c[t[0]]).cross(c[t[2]] - c[t[0]]).normalized()
			s.tri(c[t[0]], c[t[1]], c[t[2]], n if n.dot(c[t[0]] + c[t[1]] + c[t[2]]) > 0.0 else -n, PAINT)
	return s.commit()


func _splinter_mesh() -> ArrayMesh:
	var s := Soup.new()
	var a := Vector3(-0.17, 0.0, 0.0)
	var b := Vector3(0.17, 0.004, 0.003)
	var ring: Array[Vector3] = [Vector3(-0.03, 0.008, 0.0), Vector3(0.01, -0.004, 0.018), Vector3(-0.01, -0.006, -0.016)]
	for i in range(3):
		var p := ring[i]
		var q := ring[(i + 1) % 3]
		s.tri(a, p, q, (p + q).normalized(), PAINT)
		s.tri(b, p, q, (p + q).normalized(), PAINT)
	return s.commit()


## Six-panel slab (surface 0) with brass knob and deadbolt (surface 1).
func _door_mesh(size: Vector3) -> ArrayMesh:
	var s := Soup.new()
	var h := size * 0.5
	s.box(Vector3(-h.x, -h.y, -0.012), Vector3(h.x, h.y, 0.012), [PAINT])
	var stile := 0.115
	for x: float in [-h.x, -stile * 0.5, h.x - stile]:
		s.box(Vector3(x, -h.y, -h.z), Vector3(x + stile, h.y, h.z), [PAINT])
	for y: Vector2 in [Vector2(-h.y, -h.y + 0.22), Vector2(-h.y + 0.86, -h.y + 1.02), Vector2(h.y - 0.50, h.y - 0.38), Vector2(h.y - 0.12, h.y)]:
		s.box(Vector3(-h.x, y.x, -h.z + 0.001), Vector3(h.x, y.y, h.z - 0.001), [PAINT])
	var m := s.commit()
	var k := Soup.new()
	for side: float in [-1.0, 1.0]:
		for part: Array in [[-0.10, 0.030, 0.055], [0.06, 0.022, 0.012]]:
			var c := Vector3(h.x - 0.06, float(part[0]), side * h.z)
			var r := float(part[1])
			var tip := side * float(part[2])
			for i in range(10):
				var a0 := TAU * float(i) / 10.0
				var a1 := TAU * float(i + 1) / 10.0
				var p0 := c + Vector3(cos(a0), sin(a0), 0.0) * r
				var p1 := c + Vector3(cos(a1), sin(a1), 0.0) * r
				var o := Vector3(0.0, 0.0, tip)
				var mid := ((p0 + p1) * 0.5 - c).normalized()
				k.quad([p0, p1, p1 + o, p0 + o] as Array[Vector3], mid, PAINT)
				k.tri(c + o, p0 + o, p1 + o, Vector3(0.0, 0.0, side), PAINT)
	return k.commit(m)


# ============================================================================== materials

## Framing kit: its own textures, and char, embers and water from the building's scorch map like charred_surface_v12.
## INSTANCE_CUSTOM = char, unused, seed, occlusion. Members are stretched to length, so V is multiplied by the stretch.
const FRAME_SHADER := """
shader_type spatial;
render_mode blend_mix, cull_back;

uniform sampler2D kit_albedo : source_color, repeat_enable, filter_linear_mipmap_anisotropic, hint_default_white;
uniform sampler2D kit_normal : hint_normal, repeat_enable, filter_linear_mipmap_anisotropic;
uniform sampler2D kit_orm : repeat_enable, filter_linear_mipmap_anisotropic, hint_default_white;
uniform bool textured = false;
uniform float char_amount : hint_range(0.0, 1.0) = 0.0;
uniform float ember_heat : hint_range(0.0, 1.0) = 0.0;
uniform float wetness : hint_range(0.0, 1.0) = 0.0;
uniform sampler2D state_map : filter_linear, repeat_disable, hint_default_white;
uniform mat4 to_assembly = mat4(1.0);
uniform vec4 state_area = vec4(1e6, 1e6, 2e6, 2e6);
uniform vec3 state_levels = vec3(1.0, 100.0, 0.0);

varying vec3 v_world;
varying flat vec4 v_state;

float hash(vec2 p) { return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453); }
float vnoise(vec2 p) {
	vec2 i = floor(p); vec2 f = fract(p); f = f * f * (3.0 - 2.0 * f);
	return mix(mix(hash(i), hash(i + vec2(1.0, 0.0)), f.x), mix(hash(i + vec2(0.0, 1.0)), hash(i + vec2(1.0, 1.0)), f.x), f.y);
}
float fbm(vec2 p) { return 0.5 * vnoise(p) + 0.3 * vnoise(p * 2.1 + 7.3) + 0.2 * vnoise(p * 4.3 + 1.7); }

vec3 surface_state(vec3 world) {
	vec3 p = (to_assembly * vec4(world, 1.0)).xyz;
	float lv = clamp(floor((p.y - state_levels.z - 0.06) / state_levels.y), 0.0, state_levels.x - 1.0);
	float up = clamp((p.y - state_levels.z - lv * state_levels.y) / 2.6, 0.0, 1.0);
	vec2 uv = (p.xz + state_area.xy) / state_area.zw;
	float half_row = 0.5 / float(textureSize(state_map, 0).y);
	uv.y = clamp((lv + clamp(uv.y, 0.0, 1.0)) / state_levels.x, lv / state_levels.x + half_row, (lv + 1.0) / state_levels.x - half_row);
	vec3 s = textureLod(state_map, uv, 0.0).rgb * vec3(char_amount, ember_heat, wetness);
	vec2 past = abs(p.xz) - state_area.xy;
	s *= 1.0 - smoothstep(0.5, 1.2, max(past.x, past.y));
	s.xy *= mix(0.30, 1.0, smoothstep(0.0, 0.85, up));
	return s;
}

void vertex() {
	v_world = (MODEL_MATRIX * vec4(VERTEX, 1.0)).xyz;
	v_state = INSTANCE_CUSTOM;
	// Strips left of 0.734 run along a member and repeat; end grain sits between 0.281 and 0.375
	bool sawn_end = UV.x > 0.281 && UV.x < 0.375;
	if (UV.x < 0.734 && !sawn_end) {
		float stretch = length(mat3(MODEL_MATRIX) * BINORMAL) / max(length(BINORMAL), 1e-4);
		UV.y = UV.y * stretch + INSTANCE_CUSTOM.z * 3.0;
	}
}

void fragment() {
	vec3 col = textured ? texture(kit_albedo, UV).rgb : vec3(0.32, 0.22, 0.14);
	vec3 orm = textured ? texture(kit_orm, UV).rgb : vec3(1.0, 0.86, 0.0);
	bool wood = UV.x < 0.375;
	if (wood) {
		col *= mix(vec3(0.86, 0.78, 0.70), vec3(0.74, 0.68, 0.62), v_state.z);        // weathered Douglas fir variation
	}
	vec3 state = surface_state(v_world);
	float level = clamp(max(v_state.x, state.x * 0.6), 0.0, 1.0);                    // the board in front took the worst of it
	float ember = clamp(max(v_state.y, state.y * 0.65), 0.0, 1.0);                   // localized deep char ember fissures
	float wet = clamp(state.z, 0.0, 1.0);
	float charred = 0.0;
	vec3 emit = vec3(0.0);
	if (level > 0.004) {
		vec2 p = UV * vec2(5.0, 1.0);
		float n = fbm(p * vec2(34.0, 22.0));
		float heat = clamp(level * 1.45 + (n - 0.5) * 0.55 * smoothstep(0.0, 0.22, level), 0.0, 1.35);
		charred = smoothstep(0.34, 0.82, heat) * (1.0 - 0.45 * orm.b);               // metal only soots over
		float crack = 1.0 - smoothstep(0.0, 0.048, abs(fbm(p * vec2(60.0, 46.0) + 3.0) - 0.5));
		// Dark weathered Douglas fir -> scorched umber -> deep charcoal-black alligatoring char
		col = mix(col, col * vec3(0.38, 0.24, 0.14), smoothstep(0.05, 0.42, heat));
		col = mix(col, vec3(0.06, 0.05, 0.045) * (0.72 + 0.48 * n) * (1.0 - 0.62 * crack), charred);
		float deep_char = smoothstep(0.55, 0.92, level);
		float hot = ember * deep_char * (1.0 - orm.b);
		float pulse = 0.72 + 0.28 * sin(TIME * 2.4 + 9.0 * n);
		vec3 fissure_col = mix(vec3(0.58, 0.055, 0.008), vec3(1.10, 0.22, 0.022), hot) * charred * crack * 1.05;
		emit = fissure_col * hot * pulse;
	}
	float rough = mix(orm.g, 0.94, charred);
	SPECULAR = 0.28;
	if (wet > 0.004) {
		float soaked = smoothstep(0.0, 0.55, wet);
		col *= mix(1.0, 0.60, soaked);
		rough = mix(rough, 0.24, soaked);
		emit *= 1.0 - 0.85 * soaked;
		SPECULAR = mix(0.3, 0.55, soaked);
	}
	if (textured) {
		NORMAL_MAP = texture(kit_normal, UV).rgb;
	}
	ALBEDO = col;
	METALLIC = orm.b * (1.0 - charred);
	ROUGHNESS = rough;
	EMISSION = emit;
	AO = orm.r * v_state.w;
	AO_LIGHT_AFFECT = 0.5;
}
"""

## V17 Unprotected Steel Bar-Joist / Girder & Galvanized Gusset Plate thermal blackbody incandescence shader.
## INSTANCE_CUSTOM: r = thermal glow (0..1 from 300 C to 850 C), g = wetness (0..1), b = variant (0 red-oxide, 1 galv), a = AO.
const STEEL_SHADER := """
shader_type spatial;
render_mode blend_mix, cull_back;

uniform vec4 base_color : source_color = vec4(0.32, 0.18, 0.15, 1.0);
uniform float base_metallic : hint_range(0.0, 1.0) = 0.72;
varying flat vec4 v_state;
varying vec3 v_world;

void vertex() {
	v_state = INSTANCE_CUSTOM;
	v_world = (MODEL_MATRIX * vec4(VERTEX, 1.0)).xyz;
}

void fragment() {
	float heat = clamp(v_state.x, 0.0, 1.0);
	float wet = clamp(v_state.y, 0.0, 1.0);
	vec3 col = mix(base_color.rgb, vec3(0.58, 0.61, 0.64), v_state.z);
	// Heat-blued & blackened mill scale above 400 C
	col = mix(col, vec3(0.09, 0.085, 0.095), smoothstep(0.15, 0.55, heat));
	// Planck-like blackbody incandescence: dull cherry-red 520 C -> vivid cherry 650 C -> orange-red 800 C
	float g_dull = smoothstep(0.36, 0.62, heat);
	float g_bright = smoothstep(0.60, 0.96, heat);
	float pulse = 0.90 + 0.10 * sin(TIME * 3.1 + v_world.x * 1.7 + v_world.z * 1.3);
	vec3 emit = (vec3(0.95, 0.07, 0.01) * g_dull * 1.55 + vec3(2.4, 0.52, 0.06) * g_bright * 1.45) * pulse;
	float rough = mix(0.42, 0.72, smoothstep(0.15, 0.6, heat));
	if (wet > 0.01) {
		col *= mix(1.0, 0.55, wet);
		rough = mix(rough, 0.18, wet);
		emit *= 1.0 - 0.88 * wet;
	}
	ALBEDO = col;
	METALLIC = base_metallic * (1.0 - 0.45 * smoothstep(0.2, 0.7, heat));
	ROUGHNESS = rough;
	EMISSION = emit;
	AO = v_state.w > 0.0 ? v_state.w : 1.0;
}
"""

## V17 Portland Type III Unreinforced Masonry (URM) Brick Parapet shader with mortar joints, smoke staining & cracks.
## INSTANCE_CUSTOM: r = soot/char (0..1), g = ember/mortar crack glow (0..1), b = wetness (0..1), a = AO.
const URM_BRICK_SHADER := """
shader_type spatial;
render_mode blend_mix, cull_back;

varying flat vec4 v_state;
varying vec3 v_world;

float hash21(vec2 p) { return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453); }

void vertex() {
	v_state = INSTANCE_CUSTOM;
	v_world = (MODEL_MATRIX * vec4(VERTEX, 1.0)).xyz;
}

void fragment() {
	vec2 uv = vec2(v_world.x + v_world.z, v_world.y) * vec2(4.5, 13.0);
	float row = floor(uv.y);
	uv.x += mod(row, 2.0) * 0.5;
	vec2 f = fract(uv);
	float mortar = step(f.x, 0.07) + step(0.93, f.x) + step(f.y, 0.11) + step(0.89, f.y);
	mortar = clamp(mortar, 0.0, 1.0);
	float tone = hash21(floor(uv));
	vec3 brick = mix(vec3(0.42, 0.17, 0.12), vec3(0.56, 0.24, 0.16), tone);
	vec3 mort_col = vec3(0.62, 0.59, 0.54);
	vec3 col = mix(brick, mort_col, mortar);
	float soot = clamp(v_state.x, 0.0, 1.0);
	float ember = clamp(v_state.y, 0.0, 1.0);
	float wet = clamp(v_state.z, 0.0, 1.0);
	col = mix(col, vec3(0.05, 0.045, 0.04), soot * 0.85);
	float rough = mix(0.92, 0.28, wet);
	col *= mix(1.0, 0.62, wet);
	vec3 emit = vec3(1.1, 0.22, 0.03) * mortar * ember * (1.0 - 0.85 * wet);
	ALBEDO = col;
	ROUGHNESS = rough;
	EMISSION = emit;
	AO = v_state.w > 0.0 ? v_state.w : 1.0;
}
"""


## V17 Photorealistic Structural Roof Decking / Douglas Fir Plank Sheathing Shader.
## Dark weathered Douglas fir -> deep charcoal-black alligatoring char (roughness 0.94) with subtle
## localized deep-red/amber ember fissures ONLY at high char depth (> 12 mm).
## INSTANCE_CUSTOM: r = char_01 (0..1), g = deep-char fissure ember (0..1, 0 below 12 mm), b = wetness (0..1), a = AO.
const STRUCT_DECK_SHADER := """
shader_type spatial;
render_mode blend_mix, cull_disabled;

varying flat vec4 v_state;
varying vec3 v_world;

float hash21(vec2 p) { return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453); }
vec2 hash22(vec2 p) { return fract(sin(vec2(dot(p, vec2(127.1, 311.7)), dot(p, vec2(269.5, 183.3)))) * 43758.5453); }
float vnoise(vec2 p) {
	vec2 i = floor(p); vec2 f = fract(p); f = f * f * (3.0 - 2.0 * f);
	return mix(mix(hash21(i), hash21(i + vec2(1.0, 0.0)), f.x), mix(hash21(i + vec2(0.0, 1.0)), hash21(i + vec2(1.0, 1.0)), f.x), f.y);
}
float fbm(vec2 p) { return 0.5 * vnoise(p) + 0.3 * vnoise(p * 2.1 + 7.3) + 0.2 * vnoise(p * 4.3 + 1.7); }
float voronoi_edge(vec2 p) {
	vec2 i = floor(p); vec2 f = fract(p);
	float a = 8.0; float b = 8.0;
	for (int y = -1; y <= 1; y++) {
		for (int x = -1; x <= 1; x++) {
			vec2 g = vec2(float(x), float(y));
			float d = length(g + hash22(i + g) - f);
			if (d < a) { b = a; a = d; } else if (d < b) { b = d; }
		}
	}
	return b - a;
}

void vertex() {
	v_state = INSTANCE_CUSTOM;
	v_world = (MODEL_MATRIX * vec4(VERTEX, 1.0)).xyz;
}

void fragment() {
	vec2 uv = v_world.xz;
	float char_lvl = clamp(v_state.x, 0.0, 1.0);
	float ember = clamp(v_state.y, 0.0, 1.0);
	float wet = clamp(v_state.z, 0.0, 1.0);
	// Weathered dark Douglas fir 1x6 roof sheathing planks
	float plank_id = hash21(vec2(floor(uv.y * 6.5), 1.7));
	float edge_d = min(fract(uv.y * 6.5), 1.0 - fract(uv.y * 6.5));
	float seam_dark = 1.0 - smoothstep(0.0, 0.045, edge_d);
	float grain = fbm(vec2(uv.x * 1.8, uv.y * 28.0) + plank_id * 5.0);
	vec3 fir = vec3(0.32, 0.22, 0.14) * mix(0.76, 1.12, grain) * mix(0.88, 1.06, plank_id);
	fir *= 1.0 - 0.35 * seam_dark;
	// Progressive charring -> scorched umber -> deep charcoal-black alligatoring char
	float n = fbm(uv * 3.8);
	float heat = clamp(char_lvl * 1.35 + (n - 0.5) * 0.35 * smoothstep(0.0, 0.25, char_lvl), 0.0, 1.25);
	float charred = smoothstep(0.28, 0.82, heat);
	vec2 warp = (vec2(fbm(uv * 5.0), fbm(uv * 5.0 + vec2(4.7, 2.3))) - vec2(0.5)) * 1.1;
	float cell_e = voronoi_edge(uv * vec2(18.0, 26.0) + warp);
	float fissure = 1.0 - smoothstep(0.0, 0.062, cell_e);
	vec3 col = mix(fir, fir * vec3(0.36, 0.22, 0.14), smoothstep(0.05, 0.40, heat));
	vec3 charcoal = vec3(0.06, 0.05, 0.045) * (0.82 + 0.30 * smoothstep(0.04, 0.24, cell_e)) * (1.0 - 0.55 * fissure);
	col = mix(col, charcoal, charred);
	// Localized deep-red/amber ember glow strictly inside narrow alligatoring fissures at high char (> 12 mm)
	float pocket = smoothstep(0.35, 0.72, fbm(uv * 2.1 + vec2(1.4, 3.8)));
	float pulse = 0.72 + 0.28 * sin(TIME * 2.2 + 7.5 * n);
	vec3 emit = mix(vec3(0.56, 0.052, 0.008), vec3(1.08, 0.21, 0.020), ember) * fissure * charred * ember * pocket * pulse * 0.72;
	float rough = mix(0.86, 0.94, charred);
	if (wet > 0.01) {
		float soaked = smoothstep(0.0, 0.55, wet);
		col *= mix(1.0, 0.52, soaked);
		rough = mix(rough, 0.24, soaked);
		emit *= 1.0 - 0.92 * soaked;
	}
	ALBEDO = col;
	ROUGHNESS = rough;
	SPECULAR = mix(0.24, 0.52, wet);
	EMISSION = emit;
	AO = v_state.w > 0.0 ? v_state.w : 1.0;
	AO_LIGHT_AFFECT = 0.55;
}
"""


func _char_mat(shader: Shader, color: Color, params: Dictionary = {}) -> ShaderMaterial:
	var m := ShaderMaterial.new()
	m.shader = shader
	m.set_shader_parameter("base_color", color)
	for k: String in params:
		m.set_shader_parameter(k, params[k])
	return m


func _make_materials() -> void:
	var surface := load(CHAR_SHADER) as Shader
	var two_sided := Shader.new()
	two_sided.code = surface.code.replace("blend_mix, cull_back;", "blend_mix, cull_disabled;")
	var ivory := Color(0.93, 0.91, 0.86)
	var faded := {"height_fade": 1.0}
	_mats["board"] = _char_mat(surface, ivory, faded)
	_mats["board_2s"] = _char_mat(two_sided, ivory, faded)
	_mats["lining"] = _char_mat(surface, Color(0.90, 0.89, 0.84), faded)
	_mats["trim"] = _char_mat(surface, Color(0.94, 0.93, 0.90), faded)
	_mats["concrete"] = _char_mat(surface, Color(0.58, 0.57, 0.55))
	_mats["deck"] = _char_mat(surface, Color(0.46, 0.34, 0.22), {"is_wood": true, "base_roughness": 0.8})
	_mats["door"] = _char_mat(surface, Color.WHITE, {"is_wood": true, "painted_wood": true, "base_roughness": 0.42})
	var cable := StandardMaterial3D.new()
	cable.albedo_color = Color(0.92, 0.76, 0.16)
	cable.roughness = 0.45
	_mats["romex_yellow"] = cable
	var brass := StandardMaterial3D.new()
	brass.albedo_color = Color(0.78, 0.60, 0.30)
	brass.metallic = 0.9
	brass.roughness = 0.3
	_mats["brass"] = brass
	var glass := StandardMaterial3D.new()
	glass.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	glass.albedo_color = Color(0.62, 0.74, 0.76, 0.22)
	glass.metallic = 0.1
	glass.metallic_specular = 0.9
	glass.roughness = 0.04
	glass.cull_mode = BaseMaterial3D.CULL_DISABLED
	_mats["glass"] = glass
	var oak := StandardMaterial3D.new()
	oak.uv1_triplanar = true
	oak.uv1_world_triplanar = true
	oak.uv1_scale = Vector3.ONE * 0.5
	oak.roughness = 0.55
	if ResourceLoader.exists("res://textures/oak_floor/albedo.jpg"):
		oak.albedo_texture = load("res://textures/oak_floor/albedo.jpg")
	else:
		oak.albedo_color = Color(0.50, 0.35, 0.22)
	_mats["floor"] = oak
	# V17 On-demand structural framing materials (pooled across all active fire buildings)
	var steel_sh := Shader.new()
	steel_sh.code = STEEL_SHADER
	var steel_m := ShaderMaterial.new()
	steel_m.shader = steel_sh
	steel_m.set_shader_parameter("base_color", Color(0.34, 0.16, 0.13))
	steel_m.set_shader_parameter("base_metallic", 0.72)
	_mats["steel_struct"] = steel_m
	var gusset_m := ShaderMaterial.new()
	gusset_m.shader = steel_sh
	gusset_m.set_shader_parameter("base_color", Color(0.62, 0.65, 0.68))
	gusset_m.set_shader_parameter("base_metallic", 0.88)
	_mats["gusset_plate"] = gusset_m
	var brick_sh := Shader.new()
	brick_sh.code = URM_BRICK_SHADER
	var brick_m := ShaderMaterial.new()
	brick_m.shader = brick_sh
	_mats["urm_brick"] = brick_m
	var sdeck_sh := Shader.new()
	sdeck_sh.code = STRUCT_DECK_SHADER
	var sdeck_m := ShaderMaterial.new()
	sdeck_m.shader = sdeck_sh
	_mats["struct_deck_mat"] = sdeck_m


# ============================================================================== V17 on-demand procedural 3D structural framing & NIST collapse

static func _struct_classify(meta: Dictionary) -> int:
	if meta.has("construction_type"):
		var raw: Variant = meta["construction_type"]
		if typeof(raw) == TYPE_INT:
			return clampi(int(raw), 0, CONSTRUCTION_NAMES.size() - 1)
		var idx := CONSTRUCTION_NAMES.find(str(raw).to_upper())
		if idx >= 0:
			return idx
	var year := int(meta.get("year", 0))
	var use_s := str(meta.get("use", "")).to_lower()
	var tmpl := str(meta.get("template", "")).to_lower()
	var addr := str(meta.get("address", meta.get("label", ""))).to_lower()
	var stories := maxi(1, int(meta.get("stories", 1)))
	var area := float(meta.get("lu", 12.0)) * float(meta.get("lv", 10.0))
	var pitched := bool(meta.get("pitched", true))
	var is_multi := "multi" in use_s or "apartment" in tmpl or "adu" in tmpl
	var is_res := "residential" in use_s or is_multi or "craftsman" in tmpl or "foursquare" in tmpl or "ranch" in tmpl or "bungalow" in tmpl
	var is_comm := (
		not is_res and (
			"commercial" in use_s or "storefront" in tmpl or "firehouse" in tmpl
			or "grocery" in addr or "market" in addr or "warehouse" in addr
			or "fred meyer" in addr or "safeway" in addr or "new seasons" in addr
			or "hawthorne" in addr or "belmont" in addr or "division" in addr or "stark" in addr
			or (not pitched and area >= 220.0)
		)
	)
	if is_comm:
		if "grocery" in addr or "market" in addr or "warehouse" in addr or "fred meyer" in addr or "safeway" in addr or "new seasons" in addr or "auto" in addr or (year >= 1950) or (year == 0 and area >= 450.0):
			return ConstructionType.UNPROTECTED_STEEL
		return ConstructionType.URM_BRICK
	if year >= 1975 or "multifamily" in tmpl or "cesar_apartments" in tmpl or (is_multi and (year == 0 or year >= 1970)):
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


static func _struct_collapse_mode(ctype: int, stories: int, pitched: bool) -> String:
	match ctype:
		ConstructionType.URM_BRICK:
			return "OUTWARD_URM_WALL"
		ConstructionType.UNPROTECTED_STEEL:
			return "MIDSPAN_STEEL_ROOF"
		ConstructionType.LIGHTWEIGHT_TRUSS:
			return "LEAN_TO_PANCAKE" if stories >= 2 else "V_SHAPE_ROOF"
		_:
			return "V_SHAPE_ROOF" if pitched else "INVERTED_V_ROOF"


static func _struct_q_flux(gas_temp_c: float, surf_temp_c: float = STRUCT_WOOD_PYROLYSIS_C) -> float:
	if gas_temp_c <= surf_temp_c:
		return 0.0
	var gk := gas_temp_c + 273.15
	var sk := surf_temp_c + 273.15
	return 0.80 * 5.67e-11 * maxf(0.0, gk * gk * gk * gk - sk * sk * sk * sk) + 0.025 * (gas_temp_c - surf_temp_c)


static func _struct_char_rate(gas_temp_c: float, beta_0: float, wetness: float) -> float:
	if gas_temp_c < STRUCT_WATER_ARREST_C or gas_temp_c <= STRUCT_WOOD_PYROLYSIS_C:
		return 0.0
	var theta := clampf((gas_temp_c - STRUCT_WOOD_PYROLYSIS_C) / 350.0, 0.0, 2.5)
	var q := _struct_q_flux(gas_temp_c, STRUCT_WOOD_PYROLYSIS_C)
	var f_th := pow(theta, 0.55) * pow(maxf(q / STRUCT_Q_REF_KWM2, 0.0), 0.45)
	return beta_0 * f_th * (1.0 - clampf(wetness, 0.0, 1.0) * 0.85)


static func _struct_s_ratio(b_mm: float, d_mm: float, char_mm: float, d_zero_max: float = STRUCT_ZERO_STRENGTH_MM, ramp_mm: float = STRUCT_ZERO_RAMP_MM) -> float:
	if char_mm <= 0.0 or b_mm <= 0.0 or d_mm <= 0.0:
		return 1.0
	var k_0 := minf(1.0, char_mm / maxf(ramp_mm, 0.1))
	var loss := char_mm + d_zero_max * k_0
	var b_eff := maxf(0.0, b_mm - 2.0 * loss)
	var d_eff := maxf(0.0, d_mm - loss)
	return clampf((b_eff * d_eff * d_eff) / (b_mm * d_mm * d_mm), 0.0, 1.0)


static func _struct_steel_ky(t_c: float) -> float:
	if t_c <= 400.0:
		return 1.0
	if t_c <= 500.0:
		return lerpf(1.00, 0.78, (t_c - 400.0) / 100.0)
	if t_c <= 600.0:
		return lerpf(0.78, 0.47, (t_c - 500.0) / 100.0)
	if t_c <= 700.0:
		return lerpf(0.47, 0.23, (t_c - 600.0) / 100.0)
	if t_c <= 800.0:
		return lerpf(0.23, 0.11, (t_c - 700.0) / 100.0)
	if t_c <= 900.0:
		return lerpf(0.11, 0.06, (t_c - 800.0) / 100.0)
	if t_c < 1200.0:
		return lerpf(0.06, 0.00, (t_c - 900.0) / 300.0)
	return 0.0


static func _struct_sag_m(ctype: int, reserve: float, span_m: float) -> float:
	var loss := clampf(1.0 - reserve, 0.0, 1.0)
	if loss <= 0.10:
		return 0.0
	var sc := clampf(span_m / 8.0, 0.7, 1.8)
	if ctype == ConstructionType.LIGHTWEIGHT_TRUSS:
		var u := smoothstep(0.25, 0.90, loss)
		return (0.015 + 0.085 * u * u) * sc
	if ctype == ConstructionType.UNPROTECTED_STEEL:
		var u := smoothstep(0.15, 0.92, loss)
		return (0.04 + 0.34 * u * u) * sc
	var u := smoothstep(0.20, 0.88, loss)
	return (0.03 + 0.25 * u * u) * sc


const STRUCT_DECK_INSET_M: float = 0.18
const STRUCT_FRAME_INSET_M: float = 0.24
const STRUCT_PANEL_THICK_M: float = 0.045
const STRUCT_PANEL_MIN_CLEAR_M: float = 0.12
const STRUCT_FRAME_MIN_CLEAR_M: float = 0.16


## Exact right-handed orthonormal basis oriented along `a -> b`:
##   +Z points along `b - a` (for roof panels/rafters: ridge -> eave, strictly downward when pitched),
##   +X is horizontal perpendicular (`UP x Z`, along the ridge),
##   +Y is the upward-facing surface normal (`Z x X`, strictly `y > 0` for non-vertical members).
static func _struct_member_basis(a: Vector3, b: Vector3) -> Basis:
	var delta := b - a
	var length := maxf(delta.length(), 0.05)
	var z := delta / length
	var up := Vector3.UP if absf(z.y) < 0.96 else Vector3.RIGHT
	var x := up.cross(z).normalized()
	var y := z.cross(x).normalized()
	if y.y < 0.0 and absf(z.y) < 0.96:
		x = -x
		y = -y
	return Basis(x, y, z)


## Returns the maximum protrusion (in metres) of ANY of the 8 corners of an oriented box
## (centered at `at`, orthonormal basis `b`, full extents `size`) above `_roof_y(roof, half, corner_xz) - min_clear`.
func _roof_box_excess(roof: Dictionary, half: Vector2, at: Vector3, b: Basis, size: Vector3, min_clear: float) -> float:
	var excess := 0.0
	for sx: float in [-0.5, 0.5]:
		for sy: float in [-0.5, 0.5]:
			for sz: float in [-0.5, 0.5]:
				var c := at + b.x * (sx * size.x) + b.y * (sy * size.y) + b.z * (sz * size.z)
				var lim := _roof_y(roof, half, Vector2(c.x, c.z)) - min_clear
				excess = maxf(excess, c.y - lim)
	return excess


## Spawns on-demand procedural 3D structural members tailored to this building's exact footprint & Portland ConstructionType.
## Only executed for activated burning/target buildings (ZERO cost on the other 27,540 buildings!).
func _build_procedural_structural_frame(asm: Assembly) -> void:
	if asm.levels.is_empty():
		return
	var top_lv: Dictionary = asm.levels[-1]
	var raw_roof: Dictionary = top_lv.get("roof", {})
	var eave_y: float = float(raw_roof.get("eave", float(top_lv["ceil"]) + 0.55))
	var raw_peak_y: float = float(raw_roof.get("peak", eave_y))
	var pitched: bool = bool(raw_roof.get("pitched", raw_peak_y - eave_y > 0.3)) and (raw_peak_y - eave_y > 0.15)
	var is_rect: bool = bool(raw_roof.get("rect", true))
	var peak_y: float = raw_peak_y if pitched else eave_y
	var roof: Dictionary = {"eave": eave_y, "peak": peak_y, "pitched": pitched, "rect": is_rect}
	if raw_roof.has("gabled"):
		roof["gabled"] = bool(raw_roof["gabled"])
	if raw_roof.has("ridge"):
		roof["ridge"] = float(raw_roof["ridge"])

	var stories: int = maxi(1, asm.levels.size())
	var meta := asm.plan_meta.duplicate()
	meta["label"] = asm.label
	meta["address"] = meta.get("address", asm.label)
	meta["stories"] = stories
	meta["lu"] = asm.half.x * 2.0
	meta["lv"] = asm.half.y * 2.0
	meta["pitched"] = pitched
	asm.construction_type = _struct_classify(meta)
	asm.roof_pitched = pitched
	asm.roof_eave_y = eave_y
	asm.roof_peak_y = peak_y
	asm.roof_span_m = maxf(minf(asm.half.x, asm.half.y) * 2.0, 4.0)
	var parapet_h := 1.15 if (asm.construction_type == ConstructionType.URM_BRICK and not pitched) else 0.0
	asm.wall_height_m = maxf(3.4, eave_y + parapet_h)
	asm.collapse_zone_m = asm.wall_height_m * STRUCT_COLLAPSE_ZONE_MULT
	asm.collapse_mode = _struct_collapse_mode(asm.construction_type, stories, pitched)

	# Subdivide roof footprint into structural bays (ALWAYS even nv on pitched roofs so no bay straddles z=0 ridge!)
	var hx := maxf(asm.half.x - 0.25, 1.5)
	var hz := maxf(asm.half.y - 0.25, 1.5)
	var nu := clampi(roundi((hx * 2.0) / 3.2), 2, 4)
	var nv := (2 if (hz * 2.0) < 9.0 else 4) if pitched else clampi(roundi((hz * 2.0) / 3.2), 2, 4)
	var bw := (hx * 2.0) / float(nu)
	var bd := (hz * 2.0) / float(nv)
	var ceil_top := float(top_lv["ceil"]) + TILE_T + JOIST_D
	var panel_key := "struct_steel" if asm.construction_type == ConstructionType.UNPROTECTED_STEEL else "struct_deck"

	for iv in range(nv):
		var z0 := -hz + float(iv) * bd
		var z1 := z0 + bd
		for iu in range(nu):
			var x0 := -hx + float(iu) * bw
			var x1 := x0 + bw
			var bay := StructBay.new()
			bay.index = asm.struct_bays.size()
			bay.u = iu
			bay.v = iv
			var bx := 0.5 * (x0 + x1)
			var bz := 0.5 * (z0 + z1)
			bay.roof_y = _roof_y(roof, asm.half, Vector2(bx, bz)) - STRUCT_DECK_INSET_M
			bay.center_local = Vector3(bx, bay.roof_y, bz)
			bay.size = Vector2(bw, bd)
			asm.struct_bays.append(bay)
			# Spawn roof deck sheathing panel strictly buried inside `_roof_y` (hidden until Stage 3+ burn-through/collapse/vent)
			_add_roof_panel_for_bay(asm, roof, bay, x0, x1, z0, z1, hx, hz, panel_key)

	# Construction-specific procedural 3D framing members, strictly conforming to `_roof_y`
	match asm.construction_type:
		ConstructionType.LEGACY_TIMBER:
			_build_legacy_timber_frame(asm, roof, hx, hz, ceil_top)
		ConstructionType.LIGHTWEIGHT_TRUSS:
			_build_lightweight_truss_frame(asm, roof, hx, hz, ceil_top)
		ConstructionType.URM_BRICK:
			_build_urm_brick_frame(asm, roof, hx, hz, ceil_top)
		ConstructionType.UNPROTECTED_STEEL:
			_build_unprotected_steel_frame(asm, roof, hx, hz, ceil_top)


## Computes an exact roof deck panel strictly inside `_roof_y(roof, half, p) - STRUCT_DECK_INSET_M`
## oriented from exact 3D ridge-ward -> eave-ward endpoints (slopes DOWNWARD toward the eave on pitched/hipped roofs,
## perfectly horizontal on flat roofs, and trimmed cleanly inside hipped roof diagonals so ZERO corners protrude).
func _add_roof_panel_for_bay(asm: Assembly, roof: Dictionary, bay: StructBay,
		x0: float, x1: float, z0: float, z1: float, hx: float, hz: float, panel_key: String) -> void:
	var pitched := bool(roof.get("pitched", false))
	var eave_y := float(roof["eave"])
	var bx := 0.5 * (x0 + x1)
	var bz := 0.5 * (z0 + z1)
	var bw := x1 - x0
	var bd := z1 - z0

	if not pitched:
		var panel_y := eave_y - STRUCT_DECK_INSET_M
		var p_center := Vector3(bx, panel_y, bz)
		var p_size := Vector3(maxf(bw * 0.94, 0.25), STRUCT_PANEL_THICK_M, maxf(bd * 0.94, 0.25))
		var excess := _roof_box_excess(roof, asm.half, p_center, Basis.IDENTITY, p_size, STRUCT_PANEL_MIN_CLEAR_M)
		if excess > 0.0:
			p_center.y -= excess
		bay.roof_y = p_center.y
		bay.center_local = p_center
		var side_s := -1.0 if bz < 0.0 else 1.0
		var xf := Transform3D(Basis.from_scale(p_size), p_center)
		var hinge := Vector3(bx, panel_y, side_s * hz)
		_add_struct_member(asm, bay.index, "roof_panel", panel_key, xf, p_center,
			1.0 - clampf(absf(bz) / maxf(hz, 0.5), 0.0, 1.0) * 0.5, side_s, Vector3(0.0, 0.0, side_s), hinge, false, 1.0)
		return

	var h := asm.half + Vector2(0.42, 0.42)
	var ridge_x := _struct_ridge_half_x(roof, asm.half)
	var hip_run := maxf(h.x - ridge_x, 0.05)
	var tz_mid := absf(bz) / maxf(h.y, 0.05)
	var tx_mid := maxf(0.0, absf(bx) - ridge_x) / hip_run
	var side_z := -1.0 if bz < 0.0 else 1.0
	var side_x := -1.0 if bx < 0.0 else 1.0
	var z_ridge_edge := z0 if side_z > 0.0 else z1
	var z_eave_edge := z1 if side_z > 0.0 else z0

	var use_main_z := (tz_mid >= tx_mid) or (tx_mid <= 0.001)
	var p_high := Vector3.ZERO
	var p_low := Vector3.ZERO
	var p_width := 0.0
	var out_dir := Vector3(0.0, 0.0, side_z)
	var hinge := Vector3(bx, eave_y - STRUCT_DECK_INSET_M, side_z * hz)
	var span_frac := 0.5
	var s_sign := side_z
	var valid := false

	if use_main_z:
		var z_in := lerpf(z_ridge_edge, z_eave_edge, 0.03)
		var z_out := lerpf(z_ridge_edge, z_eave_edge, 0.97)
		var x_max_main := ridge_x + hip_run * (absf(z_in) / maxf(h.y, 0.05)) - 0.06
		var px0 := clampf(x0 + 0.05, -x_max_main, x_max_main)
		var px1 := clampf(x1 - 0.05, -x_max_main, x_max_main)
		if px1 - px0 < 0.35:
			z_in = lerpf(z_ridge_edge, z_eave_edge, 0.38)
			x_max_main = ridge_x + hip_run * (absf(z_in) / maxf(h.y, 0.05)) - 0.06
			px0 = clampf(x0 + 0.05, -x_max_main, x_max_main)
			px1 = clampf(x1 - 0.05, -x_max_main, x_max_main)
		if px1 - px0 >= 0.35 and absf(z_out - z_in) >= 0.25:
			var cx := 0.5 * (px0 + px1)
			p_width = px1 - px0
			p_high = Vector3(cx, _roof_y(roof, asm.half, Vector2(cx, z_in)) - STRUCT_DECK_INSET_M, z_in)
			p_low = Vector3(cx, _roof_y(roof, asm.half, Vector2(cx, z_out)) - STRUCT_DECK_INSET_M, z_out)
			out_dir = Vector3(0.0, 0.0, side_z)
			hinge = Vector3(cx, _roof_y(roof, asm.half, Vector2(cx, side_z * hz)) - STRUCT_DECK_INSET_M, side_z * hz)
			span_frac = 1.0 - clampf(absf(0.5 * (z_in + z_out)) / maxf(hz, 0.5), 0.0, 1.0) * 0.5
			s_sign = side_z
			valid = true

	if not valid:
		# Hip end facet (+/-X slope): panel slopes strictly DOWNWARD along +/-X toward the hip eave
		var x_abs_lo := minf(absf(x0), absf(x1))
		var x_abs_hi := maxf(absf(x0), absf(x1))
		var z_abs_lo := minf(absf(z0), absf(z1))
		var z_abs_hi := maxf(absf(z0), absf(z1))
		var z_want := minf(z_abs_hi - 0.05, z_abs_lo + maxf(0.45, (z_abs_hi - z_abs_lo) * 0.55))
		var x_for_z := ridge_x + hip_run * ((z_want + 0.06) / maxf(h.y, 0.05))
		var x_in_abs := clampf(maxf(x_abs_lo + 0.05, x_for_z), ridge_x + 0.08, maxf(ridge_x + 0.08, x_abs_hi - 0.35))
		var x_out_abs := x_abs_hi - 0.05
		var z_max_hip := maxf(0.0, h.y * ((x_in_abs - ridge_x) / hip_run) - 0.06)
		var pz0 := clampf(z0 + 0.05, -z_max_hip, z_max_hip)
		var pz1 := clampf(z1 - 0.05, -z_max_hip, z_max_hip)
		if x_out_abs - x_in_abs >= 0.25 and pz1 - pz0 >= 0.25:
			var cz := 0.5 * (pz0 + pz1)
			p_width = pz1 - pz0
			var x_in := side_x * x_in_abs
			var x_out := side_x * x_out_abs
			p_high = Vector3(x_in, _roof_y(roof, asm.half, Vector2(x_in, cz)) - STRUCT_DECK_INSET_M, cz)
			p_low = Vector3(x_out, _roof_y(roof, asm.half, Vector2(x_out, cz)) - STRUCT_DECK_INSET_M, cz)
			out_dir = Vector3(side_x, 0.0, 0.0)
			hinge = Vector3(side_x * hx, _roof_y(roof, asm.half, Vector2(side_x * hx, cz)) - STRUCT_DECK_INSET_M, cz)
			span_frac = 1.0 - clampf(absf(0.5 * (x_in + x_out)) / maxf(hx, 0.5), 0.0, 1.0) * 0.5
			s_sign = side_x
			valid = true

	if not valid:
		return

	var p_len := maxf(p_high.distance_to(p_low), 0.15)
	var p_basis := _struct_member_basis(p_high, p_low)
	var p_center := (p_high + p_low) * 0.5
	var p_size := Vector3(p_width, STRUCT_PANEL_THICK_M, p_len)
	var excess := _roof_box_excess(roof, asm.half, p_center, p_basis, p_size, STRUCT_PANEL_MIN_CLEAR_M)
	if excess > 0.0:
		p_center.y -= excess
	bay.roof_y = p_center.y
	bay.center_local = p_center
	var xf := Transform3D(p_basis * Basis.from_scale(p_size), p_center)
	_add_struct_member(asm, bay.index, "roof_panel", panel_key, xf, p_center, span_frac, s_sign, out_dir, hinge, false, 1.0)


func _nearest_struct_bay(asm: Assembly, lp: Vector3) -> int:
	var best := 0
	var best_d := INF
	for bay in asm.struct_bays:
		var d := Vector2(bay.center_local.x - lp.x, bay.center_local.z - lp.z).length_squared()
		if d < best_d:
			best_d = d
			best = bay.index
	return best


func _add_struct_member(asm: Assembly, bay_idx: int, kind: String, batch_key: String, xf: Transform3D,
		local_pos: Vector3, span_frac: float, side_sign: float, out_dir: Vector3, hinge_local: Vector3,
		shown: bool = false, variant_f: float = 0.0) -> StructMember:
	var bt := _batch(asm, batch_key)
	var col_b := variant_f if batch_key in ["struct_steel", "struct_gusset"] else (0.0 if batch_key == "struct_deck" else _blue.randf())
	var col := Color(0.0, 0.0, col_b, 0.85)
	var b_idx := bt.add(xf, col, shown)
	var m := StructMember.new()
	m.bay_index = bay_idx if bay_idx >= 0 else _nearest_struct_bay(asm, local_pos)
	m.kind = kind
	m.batch_key = batch_key
	m.batch_idx = b_idx
	m.base_xf = xf
	m.local_pos = local_pos
	m.span_frac = span_frac
	m.side_sign = side_sign
	m.out_dir = out_dir.normalized() if out_dir.length_squared() > 1e-4 else Vector3.BACK
	m.hinge_local = hinge_local
	m.variant_f = variant_f
	var m_idx := asm.struct_members.size()
	asm.struct_members.append(m)
	if m.bay_index >= 0 and m.bay_index < asm.struct_bays.size():
		asm.struct_bays[m.bay_index].member_indices.append(m_idx)
	return m


func _beam_xf(a: Vector3, b: Vector3, section: Vector2, kit_key: String = "") -> Transform3D:
	var length := maxf(a.distance_to(b), 0.05)
	var bas := _struct_member_basis(a, b)
	var mid := (a + b) * 0.5
	if not kit_key.is_empty() and KIT.has(kit_key):
		return _fit(kit_key, mid, bas, Vector3(section.x, section.y, length))
	return Transform3D(bas * Basis.from_scale(Vector3(section.x, section.y, length)), mid)


## Adds an oriented structural beam from `a` to `b` whose 8 corners are mathematically guaranteed to sit
## strictly below `_roof_y(roof, asm.half, corner_xz) - min_clear`.
func _add_buried_beam(asm: Assembly, roof: Dictionary, bay_idx: int, kind: String, batch_key: String,
		a: Vector3, b: Vector3, section: Vector2, kit_key: String, min_clear: float,
		span_frac: float, side_sign: float, out_dir: Vector3, hinge_local: Vector3,
		shown: bool = false, variant_f: float = 0.0) -> StructMember:
	var length := maxf(a.distance_to(b), 0.05)
	var bas := _struct_member_basis(a, b)
	var mid := (a + b) * 0.5
	var size := Vector3(section.x, section.y, length)
	var excess := _roof_box_excess(roof, asm.half, mid, bas, size, min_clear)
	if excess > 0.0:
		mid.y -= excess
	var xf: Transform3D
	if not kit_key.is_empty() and KIT.has(kit_key):
		xf = _fit(kit_key, mid, bas, size)
	else:
		xf = Transform3D(bas * Basis.from_scale(size), mid)
	return _add_struct_member(asm, bay_idx, kind, batch_key, xf, mid, span_frac, side_sign, out_dir, hinge_local, shown, variant_f)


func _build_legacy_timber_frame(asm: Assembly, roof: Dictionary, hx: float, hz: float, _ceil_top: float) -> void:
	var pitched := bool(roof.get("pitched", false))
	var eave_y := float(roof["eave"])
	var peak_y := float(roof["peak"])

	if not pitched:
		# Flat / parapet roof: strictly horizontal 2x10 Douglas fir roof joists buried below `eave_y - 0.24`
		var joist_d := 0.210
		var joist_y := eave_y - STRUCT_FRAME_INSET_M - joist_d * 0.5
		var n_j := clampi(roundi((hx * 2.0) / 0.61), 4, 24)
		for i in range(n_j + 1):
			var x := lerpf(-hx + 0.14, hx - 0.14, float(i) / float(n_j))
			var ja := Vector3(x, joist_y, -hz + 0.06)
			var jb := Vector3(x, joist_y, hz - 0.06)
			_add_buried_beam(asm, roof, -1, "rafter", "joist", ja, jb, Vector2(0.038, joist_d), "joist",
				STRUCT_FRAME_MIN_CLEAR_M, 0.5, 0.0, Vector3.DOWN, ja, false)
		var plate_y := joist_y - joist_d * 0.5 - 0.042
		for side: float in [-1.0, 1.0]:
			var pa := Vector3(-hx + 0.10, plate_y, side * (hz - 0.06))
			var pb := Vector3(hx - 0.10, plate_y, side * (hz - 0.06))
			_add_buried_beam(asm, roof, -1, "top_plate", "joist", pa, pb, Vector2(0.089, 0.076), "joist",
				STRUCT_FRAME_MIN_CLEAR_M, 0.1, side, Vector3(0.0, 0.0, side), pa, false)
		return

	var h := asm.half + Vector2(0.42, 0.42)
	var ridge_x := _struct_ridge_half_x(roof, asm.half)
	var hip_run := maxf(h.x - ridge_x, 0.05)
	var raf_d := 0.210
	var main_cos := maxf(h.y / maxf(Vector2(h.y, peak_y - eave_y).length(), 0.05), 0.5)
	var drop_main := STRUCT_FRAME_INSET_M + (raf_d * 0.5) / main_cos

	# 1. Heavy Douglas fir ridge beam (runs ONLY along the real horizontal ridge [-r_end, +r_end]!)
	var r_end := minf(hx - 0.14, maxf(0.0, ridge_x - 0.12))
	if r_end >= 0.25:
		var ridge_c_y := _roof_y(roof, asm.half, Vector2(0.0, 0.0)) - STRUCT_FRAME_INSET_M - raf_d * 0.5
		var n_ridge := maxi(2, roundi((r_end * 2.0) / 2.4))
		for i in range(n_ridge):
			var x0 := lerpf(-r_end, r_end, float(i) / float(n_ridge))
			var x1 := lerpf(-r_end, r_end, float(i + 1) / float(n_ridge))
			var a := Vector3(x0, ridge_c_y, 0.0)
			var b := Vector3(x1, ridge_c_y, 0.0)
			_add_buried_beam(asm, roof, -1, "ridge", "joist", a, b, Vector2(0.045, raf_d), "joist",
				STRUCT_FRAME_MIN_CLEAR_M, 0.5, 0.0, Vector3.DOWN, (a + b) * 0.5, false)

	# 2. Paired 2x10 Douglas fir common & hip-jack rafters (24" / 0.61 m OC), oriented strictly ridge -> eave!
	var n_raf := clampi(roundi((hx * 2.0) / 0.61), 4, 24)
	var z_foot_abs := hz - 0.08
	for i in range(n_raf + 1):
		var x := lerpf(-hx + 0.16, hx - 0.16, float(i) / float(n_raf))
		var z_top_abs := 0.04
		if absf(x) > ridge_x - 0.06:
			# Past ridge end on a hipped/pyramidal roof: jack rafter starts at the hip diagonal line!
			z_top_abs = h.y * ((absf(x) - ridge_x) / hip_run) + 0.08
		if z_top_abs < z_foot_abs - 0.35:
			for side: float in [-1.0, 1.0]:
				var top_pt := Vector3(x, _roof_y(roof, asm.half, Vector2(x, side * z_top_abs)) - drop_main, side * z_top_abs)
				var foot_pt := Vector3(x, _roof_y(roof, asm.half, Vector2(x, side * z_foot_abs)) - drop_main, side * z_foot_abs)
				_add_buried_beam(asm, roof, -1, "rafter", "joist", top_pt, foot_pt, Vector2(0.038, raf_d), "joist",
					STRUCT_FRAME_MIN_CLEAR_M, 0.35, side, Vector3(0.0, 0.0, side), foot_pt, false)
		# Collar ties ONLY inside the true ridge span, clamped safely below `_roof_y`
		if i % 2 == 0 and absf(x) <= ridge_x - 0.25 and peak_y - eave_y > 0.65:
			var col_y := lerpf(eave_y, peak_y, 0.46) - 0.30
			var y_lim := col_y + 0.07 + 0.20
			var z_roof := h.y * clampf((peak_y - y_lim) / maxf(peak_y - eave_y, 0.1), 0.0, 1.0)
			var col_hz := minf(hz * 0.46, maxf(0.0, z_roof - 0.14))
			if col_hz >= 0.40:
				var ca := Vector3(x, col_y, -col_hz)
				var cb := Vector3(x, col_y, col_hz)
				_add_buried_beam(asm, roof, -1, "collar_tie", "joist", ca, cb, Vector2(0.038, 0.140), "joist",
					STRUCT_FRAME_MIN_CLEAR_M, 0.5, 0.0, Vector3.DOWN, Vector3(x, col_y, 0.0), false)

	# 3. Hipped roof diagonal hip rafters + +/-X hip-end jack rafters (when hx extends past ridge_x)
	if hx > ridge_x + 0.35:
		var hip_cos := maxf(hip_run / maxf(Vector2(hip_run, peak_y - eave_y).length(), 0.05), 0.5)
		var drop_hip := STRUCT_FRAME_INSET_M + (raf_d * 0.5) / hip_cos
		var t_hip := minf((hx - 0.12 - ridge_x) / hip_run, z_foot_abs / maxf(h.y, 0.05))
		var x_hip_eave := ridge_x + hip_run * t_hip
		var z_hip_eave := h.y * t_hip
		for sx: float in [-1.0, 1.0]:
			var x_eave := sx * (hx - 0.12)
			if t_hip > 0.10:
				for sz: float in [-1.0, 1.0]:
					var h_top := Vector3(sx * ridge_x, _roof_y(roof, asm.half, Vector2(sx * ridge_x, 0.0)) - drop_hip, 0.0)
					var h_foot := Vector3(sx * x_hip_eave, _roof_y(roof, asm.half, Vector2(sx * x_hip_eave, sz * z_hip_eave)) - drop_hip, sz * z_hip_eave)
					_add_buried_beam(asm, roof, -1, "rafter", "joist", h_top, h_foot, Vector2(0.045, raf_d), "joist",
						STRUCT_FRAME_MIN_CLEAR_M, 0.35, sx, Vector3(sx, 0.0, 0.0), h_foot, false)
			# Hip-end jack rafters sloping cleanly down along +/-X
			for z_frac: float in [-0.55, -0.22, 0.22, 0.55]:
				var z_j := z_frac * z_foot_abs
				var x_top_abs := ridge_x + hip_run * (absf(z_j) / maxf(h.y, 0.05)) + 0.10
				if x_top_abs < hx - 0.45:
					var jt := Vector3(sx * x_top_abs, _roof_y(roof, asm.half, Vector2(sx * x_top_abs, z_j)) - drop_hip, z_j)
					var jf := Vector3(x_eave, _roof_y(roof, asm.half, Vector2(x_eave, z_j)) - drop_hip, z_j)
					_add_buried_beam(asm, roof, -1, "rafter", "joist", jt, jf, Vector2(0.038, raf_d), "joist",
						STRUCT_FRAME_MIN_CLEAR_M, 0.35, sx, Vector3(sx, 0.0, 0.0), jf, false)

	# 4. Wall double top plates strictly under the lowest corner eave height
	var corner_roof_y := minf(_roof_y(roof, asm.half, Vector2(hx - 0.10, z_foot_abs)), eave_y)
	var plate_y := corner_roof_y - STRUCT_FRAME_INSET_M - 0.06
	for side: float in [-1.0, 1.0]:
		var pa := Vector3(-hx + 0.10, plate_y, side * z_foot_abs)
		var pb := Vector3(hx - 0.10, plate_y, side * z_foot_abs)
		_add_buried_beam(asm, roof, -1, "top_plate", "joist", pa, pb, Vector2(0.089, 0.076), "joist",
			STRUCT_FRAME_MIN_CLEAR_M, 0.1, side, Vector3(0.0, 0.0, side), pa, false)


func _build_lightweight_truss_frame(asm: Assembly, roof: Dictionary, hx: float, hz: float, ceil_top: float) -> void:
	# Engineered lumber assemblies @ 24" (0.61 m) OC + metallic steel gusset connector plates!
	var pitched := bool(roof.get("pitched", false))
	var eave_y := float(roof["eave"])
	var peak_y := float(roof["peak"])
	var n_truss := clampi(roundi((hx * 2.0) / 0.61), 4, 20)
	var chord_d := 0.089
	var z_heel := hz - 0.08

	if not pitched:
		# Flat-roof parallel-chord wood trusses / engineered joists (NEVER invent a pitched gable on a flat roof!)
		var top_y := eave_y - STRUCT_FRAME_INSET_M - chord_d * 0.5
		var bot_y := minf(ceil_top + 0.06, top_y - 0.22)
		var gus_h := minf(0.11, maxf(0.06, (top_y - bot_y) * 0.55))
		for i in range(n_truss + 1):
			var x := lerpf(-hx + 0.16, hx - 0.16, float(i) / float(n_truss))
			var tl := Vector3(x, top_y, -z_heel)
			var tr := Vector3(x, top_y, z_heel)
			var bl := Vector3(x, bot_y, -z_heel)
			var br := Vector3(x, bot_y, z_heel)
			_add_buried_beam(asm, roof, -1, "truss_chord", "joist", tl, tr, Vector2(0.038, chord_d), "joist",
				STRUCT_FRAME_MIN_CLEAR_M, 0.5, 0.0, Vector3.DOWN, tl, false)
			_add_buried_beam(asm, roof, -1, "truss_chord", "joist", bl, br, Vector2(0.038, chord_d), "joist",
				STRUCT_FRAME_MIN_CLEAR_M, 0.5, 0.0, Vector3.DOWN, bl, false)
			var n_web := 6
			for k in range(n_web):
				var z0 := lerpf(-z_heel, z_heel, float(k) / float(n_web))
				var z1 := lerpf(-z_heel, z_heel, float(k + 1) / float(n_web))
				var wa := Vector3(x, bot_y if k % 2 == 0 else top_y, z0)
				var wb := Vector3(x, top_y if k % 2 == 0 else bot_y, z1)
				_add_buried_beam(asm, roof, -1, "truss_web", "joist", wa, wb, Vector2(0.028, 0.064), "joist",
					STRUCT_FRAME_MIN_CLEAR_M, 0.45, 0.0, Vector3.DOWN, wa, false)
			for gz_frac: float in [-0.66, 0.0, 0.66]:
				var gp := Vector3(x, 0.5 * (bot_y + top_y), gz_frac * z_heel)
				var g_sz := Vector3(0.048, gus_h, 0.18)
				gp.y -= _roof_box_excess(roof, asm.half, gp, Basis.IDENTITY, g_sz, STRUCT_FRAME_MIN_CLEAR_M)
				_add_struct_member(asm, -1, "gusset", "struct_gusset", Transform3D(Basis.from_scale(g_sz), gp), gp,
					0.5 if absf(gz_frac) < 0.1 else 0.3, 0.0, Vector3.DOWN, gp, false, 1.0)
		return

	# Pitched Fink W-trusses inside the ridge span + Step-Down Hip Trusses in hipped ends!
	var h := asm.half + Vector2(0.42, 0.42)
	var ridge_x := _struct_ridge_half_x(roof, asm.half)
	var hip_run := maxf(h.x - ridge_x, 0.05)
	var main_cos := maxf(h.y / maxf(Vector2(h.y, peak_y - eave_y).length(), 0.05), 0.5)
	var drop_c := STRUCT_FRAME_INSET_M + (chord_d * 0.5) / main_cos

	for i in range(n_truss + 1):
		var x := lerpf(-hx + 0.16, hx - 0.16, float(i) / float(n_truss))
		var y_top_center := _roof_y(roof, asm.half, Vector2(x, 0.0)) - drop_c
		var y_heel := _roof_y(roof, asm.half, Vector2(x, z_heel)) - drop_c
		var bot_y := minf(ceil_top + 0.06, y_heel)
		var left_heel := Vector3(x, y_heel, -z_heel)
		var right_heel := Vector3(x, y_heel, z_heel)
		var left_bot := Vector3(x, bot_y, -z_heel)
		var right_bot := Vector3(x, bot_y, z_heel)

		var is_hip_end := absf(x) > ridge_x + 0.01
		var z_hip_abs := minf(z_heel - 0.05, h.y * ((absf(x) - ridge_x) / hip_run)) if is_hip_end else 0.0

		if not is_hip_end:
			# Full Fink W-truss with peak at z = 0
			var peak := Vector3(x, y_top_center, 0.0)
			var bot_l := Vector3(x, bot_y, -z_heel * 0.34)
			var bot_r := Vector3(x, bot_y, z_heel * 0.34)
			var top_l := peak.lerp(left_heel, 0.5)
			var top_r := peak.lerp(right_heel, 0.5)
			_add_buried_beam(asm, roof, -1, "truss_chord", "joist", peak, left_heel, Vector2(0.038, chord_d), "joist",
				STRUCT_FRAME_MIN_CLEAR_M, 0.35, -1.0, Vector3.FORWARD, left_heel, false)
			_add_buried_beam(asm, roof, -1, "truss_chord", "joist", peak, right_heel, Vector2(0.038, chord_d), "joist",
				STRUCT_FRAME_MIN_CLEAR_M, 0.35, 1.0, Vector3.BACK, right_heel, false)
			_add_buried_beam(asm, roof, -1, "truss_chord", "joist", left_bot, right_bot, Vector2(0.038, chord_d), "joist",
				STRUCT_FRAME_MIN_CLEAR_M, 0.5, 0.0, Vector3.DOWN, left_bot, false)
			for seg: Array in [[bot_l, top_l, -1.0], [bot_l, peak, -1.0], [bot_r, peak, 1.0], [bot_r, top_r, 1.0]]:
				var sa: Vector3 = seg[0]
				var sb: Vector3 = seg[1]
				_add_buried_beam(asm, roof, -1, "truss_web", "joist", sa, sb, Vector2(0.028, 0.072), "joist",
					STRUCT_FRAME_MIN_CLEAR_M, 0.45, float(seg[2]), Vector3.DOWN, sa, false)
			for gp_raw: Vector3 in [peak, left_heel, right_heel, bot_l, bot_r]:
				var g_sz := Vector3(0.048, 0.12, 0.18)
				var gp := gp_raw
				gp.y -= _roof_box_excess(roof, asm.half, gp, Basis.IDENTITY, g_sz, STRUCT_FRAME_MIN_CLEAR_M)
				_add_struct_member(asm, -1, "gusset", "struct_gusset", Transform3D(Basis.from_scale(g_sz), gp), gp,
					0.5 if gp_raw == peak else 0.3, 0.0, Vector3.DOWN, gp, false, 1.0)
		else:
			# Authentic Step-Down Hip Truss (flat truncated top chord + sloped side chords strictly under hip envelope!)
			var y_hip_knee := _roof_y(roof, asm.half, Vector2(x, z_hip_abs)) - drop_c
			var hip_l := Vector3(x, y_hip_knee, -z_hip_abs)
			var hip_r := Vector3(x, y_hip_knee, z_hip_abs)
			if z_hip_abs >= 0.05:
				_add_buried_beam(asm, roof, -1, "truss_chord", "joist", hip_l, hip_r, Vector2(0.038, chord_d), "joist",
					STRUCT_FRAME_MIN_CLEAR_M, 0.5, 0.0, Vector3.DOWN, hip_l, false)
			if z_heel - z_hip_abs > 0.30 and y_hip_knee > y_heel + 0.02:
				_add_buried_beam(asm, roof, -1, "truss_chord", "joist", hip_l, left_heel, Vector2(0.038, chord_d), "joist",
					STRUCT_FRAME_MIN_CLEAR_M, 0.35, -1.0, Vector3.FORWARD, left_heel, false)
				_add_buried_beam(asm, roof, -1, "truss_chord", "joist", hip_r, right_heel, Vector2(0.038, chord_d), "joist",
					STRUCT_FRAME_MIN_CLEAR_M, 0.35, 1.0, Vector3.BACK, right_heel, false)
			_add_buried_beam(asm, roof, -1, "truss_chord", "joist", left_bot, right_bot, Vector2(0.038, chord_d), "joist",
				STRUCT_FRAME_MIN_CLEAR_M, 0.5, 0.0, Vector3.DOWN, left_bot, false)
			var mid_bot := Vector3(x, bot_y, 0.0)
			if y_hip_knee > bot_y + 0.10:
				_add_buried_beam(asm, roof, -1, "truss_web", "joist", mid_bot, hip_l, Vector2(0.028, 0.068), "joist",
					STRUCT_FRAME_MIN_CLEAR_M, 0.45, -1.0, Vector3.DOWN, mid_bot, false)
				_add_buried_beam(asm, roof, -1, "truss_web", "joist", mid_bot, hip_r, Vector2(0.028, 0.068), "joist",
					STRUCT_FRAME_MIN_CLEAR_M, 0.45, 1.0, Vector3.DOWN, mid_bot, false)
			for gp_raw: Vector3 in [hip_l, hip_r, mid_bot]:
				var g_sz := Vector3(0.048, 0.11, 0.16)
				var gp := gp_raw
				gp.y -= _roof_box_excess(roof, asm.half, gp, Basis.IDENTITY, g_sz, STRUCT_FRAME_MIN_CLEAR_M)
				_add_struct_member(asm, -1, "gusset", "struct_gusset", Transform3D(Basis.from_scale(g_sz), gp), gp,
					0.4, 0.0, Vector3.DOWN, gp, false, 1.0)


func _build_urm_brick_frame(asm: Assembly, roof: Dictionary, hx: float, hz: float, _ceil_top: float) -> void:
	var pitched := bool(roof.get("pitched", false))
	var eave_y := float(roof["eave"])
	# 1. Heavy timber / bowstring roof joists pocketed into perimeter brick bearing walls (strictly below eave_y - 0.24)
	var n_j := clampi(roundi((hx * 2.0) / 0.80), 4, 18)
	var joist_d := 0.240
	var joist_y := eave_y - STRUCT_FRAME_INSET_M - joist_d * 0.5
	for i in range(n_j + 1):
		var x := lerpf(-hx + 0.2, hx - 0.2, float(i) / float(n_j))
		var ja := Vector3(x, joist_y, -hz + 0.06)
		var jb := Vector3(x, joist_y, hz - 0.06)
		_add_buried_beam(asm, roof, -1, "heavy_joist", "joist", ja, jb, Vector2(0.048, joist_d), "joist",
			STRUCT_FRAME_MIN_CLEAR_M, 0.5, 0.0, Vector3.DOWN, ja, false)
		if i % 3 == 1:
			# Iron tie-rod + star-washer anchor tie spanning across the brick bearing walls
			var ta := Vector3(x, joist_y - joist_d * 0.5 - 0.05, -hz + 0.04)
			var tb := Vector3(x, joist_y - joist_d * 0.5 - 0.05, hz - 0.04)
			_add_buried_beam(asm, roof, -1, "tie_rod", "struct_steel", ta, tb, Vector2(0.024, 0.024), "",
				STRUCT_FRAME_MIN_CLEAR_M, 0.5, 0.0, Vector3.DOWN, ta, false, 0.0)
	# 2. Detachable URM brick parapet & upper facade wall segments — flat-roof commercial URM buildings ONLY!
	if pitched:
		return
	var para_h := 1.15
	var para_t := 0.30
	var base_y := eave_y - 0.05
	var n_front := clampi(roundi((hx * 2.0) / 2.8), 2, 6)
	var seg_w := (hx * 2.0) / float(n_front)
	for side_z: float in [1.0, -1.0]:
		var out_v := Vector3(0.0, 0.0, side_z)
		for i in range(n_front):
			var cx := -hx + (float(i) + 0.5) * seg_w
			var hinge := Vector3(cx, base_y, side_z * (hz + 0.05))
			var center := hinge + Vector3(0.0, para_h * 0.5, 0.0)
			var xf := Transform3D(Basis.from_scale(Vector3(seg_w * 0.98, para_h, para_t)), center)
			_add_struct_member(asm, -1, "parapet", "struct_brick", xf, center, 0.0, side_z, out_v, hinge, true)
	var n_side := clampi(roundi((hz * 2.0) / 2.8), 2, 5)
	var seg_d := (hz * 2.0) / float(n_side)
	for side_x: float in [1.0, -1.0]:
		var out_v := Vector3(side_x, 0.0, 0.0)
		for i in range(n_side):
			var cz := -hz + (float(i) + 0.5) * seg_d
			var hinge := Vector3(side_x * (hx + 0.05), base_y, cz)
			var center := hinge + Vector3(0.0, para_h * 0.5, 0.0)
			var xf := Transform3D(Basis.from_scale(Vector3(para_t, para_h, seg_d * 0.98)), center)
			_add_struct_member(asm, -1, "parapet", "struct_brick", xf, center, 0.0, side_x, out_v, hinge, true)


func _build_unprotected_steel_frame(asm: Assembly, roof: Dictionary, hx: float, hz: float, _ceil_top: float) -> void:
	var eave_y := float(roof["eave"])
	# Anchored downward from `eave_y - 0.24` so steel bar-joists & girders NEVER protrude through the roof deck!
	var bj_top_y := eave_y - STRUCT_FRAME_INSET_M - 0.02
	var bj_bot_y := bj_top_y - 0.22
	var girder_y := bj_bot_y - 0.18
	# 1. Main steel I-beam girders spanning X (top flange, web, bottom flange)
	var n_gird := clampi(roundi((hz * 2.0) / 4.2), 2, 4)
	for ig in range(n_gird):
		var gz := lerpf(-hz * 0.72, hz * 0.72, float(ig) / float(maxi(n_gird - 1, 1)))
		var ga := Vector3(-hx + 0.08, girder_y, gz)
		var gb := Vector3(hx - 0.08, girder_y, gz)
		_add_buried_beam(asm, roof, -1, "steel_girder", "struct_steel", ga, gb, Vector2(0.022, 0.30), "",
			STRUCT_FRAME_MIN_CLEAR_M, 0.5, 0.0, Vector3.DOWN, ga, false, 0.0)
		for fy: float in [-0.14, 0.14]:
			_add_buried_beam(asm, roof, -1, "steel_girder", "struct_steel", ga + Vector3(0, fy, 0), gb + Vector3(0, fy, 0), Vector2(0.16, 0.024), "",
				STRUCT_FRAME_MIN_CLEAR_M, 0.5, 0.0, Vector3.DOWN, ga, false, 0.0)
	# 2. Open-web steel bar-joists @ 1.2 m OC spanning Z (top/bottom chords + Warren web diagonals)
	var n_bj := clampi(roundi((hx * 2.0) / 1.2), 4, 16)
	for i in range(n_bj + 1):
		var x := lerpf(-hx + 0.2, hx - 0.2, float(i) / float(n_bj))
		var ta := Vector3(x, bj_top_y, -hz + 0.08)
		var tb := Vector3(x, bj_top_y, hz - 0.08)
		var ba := Vector3(x, bj_bot_y, -hz + 0.08)
		var bb := Vector3(x, bj_bot_y, hz - 0.08)
		_add_buried_beam(asm, roof, -1, "steel_joist", "struct_steel", ta, tb, Vector2(0.042, 0.028), "",
			STRUCT_FRAME_MIN_CLEAR_M, 0.5, 0.0, Vector3.DOWN, ta, false, 0.0)
		_add_buried_beam(asm, roof, -1, "steel_joist", "struct_steel", ba, bb, Vector2(0.042, 0.028), "",
			STRUCT_FRAME_MIN_CLEAR_M, 0.5, 0.0, Vector3.DOWN, ba, false, 0.0)
		var n_diag := 6
		for k in range(n_diag):
			var z0 := lerpf(-hz + 0.08, hz - 0.08, float(k) / float(n_diag))
			var z1 := lerpf(-hz + 0.08, hz - 0.08, float(k + 1) / float(n_diag))
			var p0 := Vector3(x, bj_bot_y if k % 2 == 0 else bj_top_y, z0)
			var p1 := Vector3(x, bj_top_y if k % 2 == 0 else bj_bot_y, z1)
			var sf := sin(PI * (float(k) + 0.5) / float(n_diag))
			_add_buried_beam(asm, roof, -1, "steel_joist", "struct_steel", p0, p1, Vector2(0.018, 0.018), "",
				STRUCT_FRAME_MIN_CLEAR_M, sf * 0.5, 0.0, Vector3.DOWN, p0, false, 0.0)


## Called when a chainsaw ventilation hole is cut in an active building's roof so interior framing & roof deck
## become visible strictly around/under the opened roof.
func notify_roof_vent_cut(world_pos: Vector3, area_m2: float = 1.5) -> void:
	for a in assemblies:
		var lp := a.global_transform.affine_inverse() * world_pos if a.is_inside_tree() else world_pos - a.position
		if absf(lp.x) <= a.half.x + 1.5 and absf(lp.z) <= a.half.y + 1.5:
			a.struct_vent_cut = true
			a.vent_open_m2 += maxf(area_m2, 0.5)
			a.struct_visual_dirty = true
			return


static func _should_reveal_structural_roof_panels(collapse_stage: int, collapsed_bays: int, full_collapsed: bool,
		vent_open_m2: float, struct_vent_cut: bool) -> bool:
	return collapse_stage >= 3 or collapsed_bays > 0 or full_collapsed or vent_open_m2 > 0.05 or struct_vent_cut


func _reveal_structural_framing(asm: Assembly) -> void:
	if asm.struct_framing_shown:
		return
	asm.struct_framing_shown = true
	for m in asm.struct_members:
		if m.broken or m.kind in ["roof_panel", "parapet"]:
			continue
		var bt := asm.batches.get(m.batch_key) as Batch
		if bt != null:
			bt.move(m.batch_idx, m.base_xf)


func _reveal_structural_roof_panels(asm: Assembly) -> void:
	if asm.struct_roof_shown:
		return
	if not _should_reveal_structural_roof_panels(asm.collapse_stage, asm.collapsed_bays, asm.full_collapsed, asm.vent_open_m2, asm.struct_vent_cut):
		return
	asm.struct_roof_shown = true
	for m in asm.struct_members:
		if m.broken or m.kind != "roof_panel":
			continue
		var bt := asm.batches.get(m.batch_key) as Batch
		if bt != null:
			bt.move(m.batch_idx, m.base_xf)


func _find_assembly_by_id(building_id: String) -> Assembly:
	if building_id.is_empty():
		return active
	for a in assemblies:
		if a.building_id == building_id or a.label == building_id:
			return a
	return active


## Exposes active building's real construction class & dimensions for RoofSoundingAndCollapse & size-up HUD.
func get_active_construction_metadata(world_pos: Vector3 = Vector3.ZERO) -> Dictionary:
	var asm: Assembly = active
	if world_pos != Vector3.ZERO and not assemblies.is_empty():
		var best_d := INF
		for a in assemblies:
			var d := Vector2(a.global_position.x - world_pos.x, a.global_position.z - world_pos.z).length()
			if d < best_d and d < 35.0:
				best_d = d
				asm = a
	if asm == null:
		return {"found": false}
	return {
		"found": true,
		"building_id": asm.building_id,
		"address": asm.label,
		"construction_type": asm.construction_type,
		"construction_name": CONSTRUCTION_NAMES[asm.construction_type],
		"construction_label": CONSTRUCTION_LABELS[asm.construction_type],
		"stories": maxi(1, asm.levels.size()),
		"pitched": asm.roof_pitched,
		"wall_height_m": asm.wall_height_m,
		"collapse_zone_m": asm.collapse_zone_m,
		"span_m": asm.roof_span_m,
		"roof_y": asm.global_position.y + asm.roof_eave_y,
		"peak_y": asm.global_position.y + asm.roof_peak_y,
		"half": asm.half,
		"center": asm.global_position,
		"yaw": asm.rotation.y,
		"year": int(asm.plan_meta.get("year", 0)),
		"use": str(asm.plan_meta.get("use", "")),
		"template": str(asm.plan_meta.get("template", "")),
	}


## Live NIST / UL FSRI structural integrity telemetry (identical schema to RoofSoundingAndCollapse).
func get_structural_integrity_state(building_id: String = "") -> Dictionary:
	var asm := _find_assembly_by_id(building_id)
	if asm == null:
		return {
			"active": false, "building_id": "", "address": "",
			"construction_type": "LEGACY_TIMBER", "construction_type_id": 0,
			"construction_label": CONSTRUCTION_LABELS[0],
			"max_char_mm": 0.0, "avg_char_mm": 0.0, "max_member_temp_c": 20.0,
			"min_section_modulus_ratio": 1.0, "steel_yield_ky": 1.0, "steel_expansion_mm": 0.0,
			"min_reserve_ratio": 1.0, "roof_sag_m": 0.0, "roof_sag_cm": 0.0,
			"wall_lean_deg": 0.0, "collapse_stage": 1, "collapse_stage_name": COLLAPSE_STAGE_NAMES[0],
			"collapse_mode": "V_SHAPE_ROOF", "wall_height_m": 3.8, "collapse_zone_m": 5.7,
			"collapsed_bays": 0, "total_bays": 0, "vent_open_m2": 0.0,
			"est_collapse_sec": -1.0, "water_arrested": false, "evacuate_ordered": false,
			"strategy_recommendation": "OFFENSIVE", "warning_cues": [] as Array[String],
			"warning_text": "", "structural_members_count": 0,
		}
	var ev_ord := asm.min_reserve_ratio < 0.30 or asm.collapse_stage >= 3
	var strat := "OFFENSIVE"
	if ev_ord:
		strat = "DEFENSIVE — EVACUATE COLLAPSE ZONE"
	elif asm.min_reserve_ratio < 0.50 or asm.collapse_stage >= 2:
		strat = "TRANSITIONAL"
	var cues: Array[String] = []
	if asm.water_arrested:
		cues.append("Water cooling arrested charring (<290 C)")
	if asm.max_sag_m >= 0.04:
		cues.append("Roof ridge/deck catenary sag %.0f cm" % (asm.max_sag_m * 100.0))
	if asm.construction_type == ConstructionType.URM_BRICK and asm.wall_lean_deg >= 0.8:
		cues.append("URM brick parapet outward lean %.1f deg" % asm.wall_lean_deg)
	if asm.construction_type == ConstructionType.UNPROTECTED_STEEL and asm.max_member_temp_c >= 480.0:
		cues.append("Steel bar-joists %.0f C (k_y=%.2f, +%.0f mm thrust)" % [asm.max_member_temp_c, asm.steel_yield_ky, asm.steel_expansion_m * 1000.0])
	if asm.max_char_mm >= 2.0 and asm.construction_type != ConstructionType.UNPROTECTED_STEEL:
		cues.append("Structural rafter char depth %.1f mm" % asm.max_char_mm)
	if ev_ord:
		cues.append("Collapse Zone %.1f m (1.5x wall height) — EVACUATE" % asm.collapse_zone_m)
	var warn := "%s — %s (%.0f%% RESERVE)" % [CONSTRUCTION_LABELS[asm.construction_type], COLLAPSE_STAGE_NAMES[clampi(asm.collapse_stage - 1, 0, 3)], asm.min_reserve_ratio * 100.0]
	return {
		"active": true, "building_id": asm.building_id, "address": asm.label,
		"construction_type": CONSTRUCTION_NAMES[asm.construction_type],
		"construction_type_id": asm.construction_type,
		"construction_label": CONSTRUCTION_LABELS[asm.construction_type],
		"max_char_mm": asm.max_char_mm, "avg_char_mm": asm.avg_char_mm,
		"max_member_temp_c": asm.max_member_temp_c,
		"min_section_modulus_ratio": asm.min_section_ratio,
		"steel_yield_ky": asm.steel_yield_ky, "steel_expansion_mm": asm.steel_expansion_m * 1000.0,
		"min_reserve_ratio": asm.min_reserve_ratio, "roof_sag_m": asm.max_sag_m, "roof_sag_cm": asm.max_sag_m * 100.0,
		"wall_lean_deg": asm.wall_lean_deg, "collapse_stage": asm.collapse_stage,
		"collapse_stage_name": COLLAPSE_STAGE_NAMES[clampi(asm.collapse_stage - 1, 0, 3)],
		"collapse_mode": asm.collapse_mode, "wall_height_m": asm.wall_height_m,
		"collapse_zone_m": asm.collapse_zone_m, "collapsed_bays": asm.collapsed_bays,
		"total_bays": asm.struct_bays.size(), "vent_open_m2": asm.vent_open_m2,
		"est_collapse_sec": asm.est_collapse_sec, "water_arrested": asm.water_arrested,
		"evacuate_ordered": ev_ord, "strategy_recommendation": strat,
		"warning_cues": cues, "warning_text": warn,
		"structural_members_count": asm.struct_members.size(),
	}


## Syncs live per-bay NIST physics from RoofSoundingAndCollapse into the 3D procedural framing visuals.
func sync_structural_state_from_roof_grid(building_id: String, state: Dictionary) -> void:
	var asm := _find_assembly_by_id(building_id)
	if asm == null:
		return
	asm.struct_last_sync_clock = _clock
	asm.max_char_mm = float(state.get("max_char_mm", asm.max_char_mm))
	asm.avg_char_mm = float(state.get("avg_char_mm", asm.avg_char_mm))
	asm.max_member_temp_c = float(state.get("max_member_temp_c", asm.max_member_temp_c))
	asm.min_section_ratio = float(state.get("min_section_modulus_ratio", asm.min_section_ratio))
	asm.min_reserve_ratio = float(state.get("min_reserve_ratio", asm.min_reserve_ratio))
	asm.max_sag_m = float(state.get("roof_sag_m", asm.max_sag_m))
	asm.wall_lean_deg = float(state.get("wall_lean_deg", asm.wall_lean_deg))
	asm.steel_yield_ky = float(state.get("steel_yield_ky", asm.steel_yield_ky))
	asm.steel_expansion_m = float(state.get("steel_expansion_mm", asm.steel_expansion_m * 1000.0)) * 0.001
	asm.collapse_stage = int(state.get("collapse_stage", asm.collapse_stage))
	asm.vent_open_m2 = maxf(asm.vent_open_m2, float(state.get("vent_open_m2", 0.0)))
	asm.est_collapse_sec = float(state.get("est_collapse_sec", asm.est_collapse_sec))
	asm.water_arrested = bool(state.get("water_arrested", asm.water_arrested))

	# Map 1.5 m roof grid cells onto each 3D StructBay
	if state.has("grid_integrity") and state.has("grid_nu") and state.has("grid_nv"):
		var nu: int = int(state["grid_nu"])
		var nv: int = int(state["grid_nv"])
		var g_int: PackedFloat32Array = state["grid_integrity"]
		var g_char: PackedFloat32Array = state["grid_char_mm"]
		var g_temp: PackedFloat32Array = state["grid_temp_c"]
		var g_sag: PackedFloat32Array = state["grid_sag_m"]
		var g_wet: PackedFloat32Array = state["grid_wetness"]
		var lu: float = maxf(float(state.get("lu", asm.half.x * 2.0)), 1.0)
		var lv: float = maxf(float(state.get("lv", asm.half.y * 2.0)), 1.0)
		for bay in asm.struct_bays:
			var gu := clampi(int(floor((bay.center_local.x + lu * 0.5) / (lu / float(maxi(nu, 1))))), 0, nu - 1)
			var gv := clampi(int(floor((bay.center_local.z + lv * 0.5) / (lv / float(maxi(nv, 1))))), 0, nv - 1)
			var idx := gv * nu + gu
			if idx >= 0 and idx < g_int.size():
				bay.reserve_ratio = float(g_int[idx])
				bay.char_depth_mm = float(g_char[idx])
				bay.member_temp_c = float(g_temp[idx])
				bay.peak_temp_c = maxf(bay.peak_temp_c, bay.member_temp_c)
				bay.sag_m = float(g_sag[idx])
				bay.wetness = maxf(bay.wetness, float(g_wet[idx]))
	asm.struct_visual_dirty = true


## Standalone NIST structural thermal stepper (runs if RoofSoundingAndCollapse is not syncing this building).
func apply_structural_thermal_step(building_id: String, upper_temp_c: float, attic_temp_c: float,
		fire_center: Vector3, delta: float, water_active: bool = false) -> Dictionary:
	var asm := _find_assembly_by_id(building_id)
	if asm == null or delta <= 0.0:
		return get_structural_integrity_state(building_id)
	var peak_c := maxf(upper_temp_c, attic_temp_c)
	var dt_eff := delta * maxf(structural_time_scale, 0.01)
	var water_arrest := peak_c < STRUCT_WATER_ARREST_C
	var lp_fire := asm.global_transform.affine_inverse() * fire_center if asm.is_inside_tree() else fire_center - asm.position
	var prev_min := asm.min_reserve_ratio
	var min_res := 1.0
	var max_char := 0.0
	var sum_char := 0.0
	var max_temp := 20.0
	var max_sag := 0.0

	for bay in asm.struct_bays:
		if bay.collapsed:
			bay.reserve_ratio = 0.0
			min_res = 0.0
			max_char = maxf(max_char, bay.char_depth_mm)
			sum_char += bay.char_depth_mm
			continue
		var d2 := Vector2(bay.center_local.x - lp_fire.x, bay.center_local.z - lp_fire.z).length_squared()
		var falloff := exp(-d2 / 42.25)
		var loc_gas := lerpf(20.0, peak_c, clampf(0.25 + 0.75 * falloff, 0.0, 1.0)) if peak_c > 20.0 else peak_c
		if water_active:
			bay.wetness = minf(1.0, bay.wetness + dt_eff * 0.04)
		if asm.construction_type == ConstructionType.UNPROTECTED_STEEL:
			var gk := loc_gas + 273.15
			var sk := bay.member_temp_c + 273.15
			var q_w := 25.0 * (loc_gas - bay.member_temp_c) + 0.70 * 5.67e-8 * (gk * gk * gk * gk - sk * sk * sk * sk)
			if water_active and loc_gas < STRUCT_WATER_ARREST_C:
				q_w = minf(q_w, -180.0 * maxf(0.0, bay.member_temp_c - 85.0))
			var dT_s := (240.0 / (7850.0 * 600.0)) * q_w * dt_eff
			if dT_s >= 0.0:
				bay.member_temp_c = minf(bay.member_temp_c + dT_s, maxf(loc_gas, bay.member_temp_c))
			else:
				var floor_c := 20.0 if water_active else minf(loc_gas, bay.member_temp_c)
				bay.member_temp_c = maxf(20.0, maxf(floor_c, bay.member_temp_c + dT_s))
			bay.peak_temp_c = maxf(bay.peak_temp_c, bay.member_temp_c)
			var ky := _struct_steel_ky(bay.member_temp_c)
			var raw_r := clampf((ky - 0.32) / 0.68, 0.0, 1.0)
			var perm := clampf((bay.peak_temp_c - 500.0) / 160.0, 0.0, 0.32) if bay.peak_temp_c > 500.0 else 0.0
			bay.reserve_ratio = minf(bay.reserve_ratio, raw_r) if bay.peak_temp_c >= 628.0 else clampf(minf(raw_r, 1.0 - perm), 0.0, 1.0)
			bay.section_ratio = ky
		elif loc_gas < STRUCT_WATER_ARREST_C:
			bay.member_temp_c = lerpf(bay.member_temp_c, minf(loc_gas, 95.0 if water_active else loc_gas), clampf(dt_eff * 0.03, 0.0, 1.0))
		else:
			bay.member_temp_c = lerpf(bay.member_temp_c, loc_gas * (1.0 - bay.wetness * 0.55), clampf(dt_eff * 0.025, 0.0, 1.0))
			bay.peak_temp_c = maxf(bay.peak_temp_c, bay.member_temp_c)
			match asm.construction_type:
				ConstructionType.LEGACY_TIMBER:
					bay.char_depth_mm += _struct_char_rate(loc_gas, STRUCT_LEGACY_BETA0_MM_MIN, bay.wetness) * (dt_eff / 60.0)
					bay.section_ratio = _struct_s_ratio(STRUCT_LEGACY_B_MM, STRUCT_LEGACY_D_MM, bay.char_depth_mm)
					bay.reserve_ratio = clampf((bay.section_ratio - 0.16) / 0.84, 0.0, 1.0)
				ConstructionType.LIGHTWEIGHT_TRUSS:
					bay.char_depth_mm += _struct_char_rate(loc_gas, STRUCT_TRUSS_OSB_BETA0, bay.wetness) * (dt_eff / 60.0)
					var sw := _struct_s_ratio(STRUCT_TRUSS_WEB_MM, STRUCT_TRUSS_DEPTH_MM, bay.char_depth_mm, 0.70, 1.5)
					var sc := _struct_s_ratio(38.0, 89.0, bay.char_depth_mm, 5.0, 5.0)
					bay.section_ratio = 0.78 * sw + 0.22 * sc
					var rw := clampf((bay.section_ratio - 0.22) / 0.78, 0.0, 1.0)
					if loc_gas > STRUCT_TRUSS_GUSSET_C:
						var gf := pow(clampf((loc_gas - STRUCT_TRUSS_GUSSET_C) / 270.0, 0.0, 2.5), 1.35)
						bay.gusset_reserve = maxf(0.0, bay.gusset_reserve - 0.00335 * gf * (1.0 - bay.wetness * 0.85) * dt_eff)
					bay.reserve_ratio = minf(rw, bay.gusset_reserve)
				ConstructionType.URM_BRICK:
					bay.char_depth_mm += _struct_char_rate(loc_gas, STRUCT_LEGACY_BETA0_MM_MIN, bay.wetness) * (dt_eff / 60.0)
					bay.section_ratio = _struct_s_ratio(48.0, 285.0, bay.char_depth_mm)
					bay.reserve_ratio = minf(clampf((bay.section_ratio - 0.18) / 0.82, 0.0, 1.0), asm.parapet_tie_reserve)
		bay.sag_m = maxf(bay.sag_m, _struct_sag_m(asm.construction_type, bay.reserve_ratio, asm.roof_span_m))
		min_res = minf(min_res, bay.reserve_ratio)
		max_char = maxf(max_char, bay.char_depth_mm)
		sum_char += bay.char_depth_mm
		max_temp = maxf(max_temp, bay.member_temp_c)
		max_sag = maxf(max_sag, bay.sag_m)

	if asm.construction_type == ConstructionType.URM_BRICK and not water_arrest:
		var sag_lev := clampf(max_sag / 0.22, 0.0, 1.5)
		var tf := clampf((peak_c - 320.0) / 330.0, 0.0, 2.0)
		asm.parapet_tie_reserve = maxf(0.0, asm.parapet_tie_reserve - (0.00085 * tf + 0.0014 * sag_lev) * dt_eff)
		asm.wall_lean_deg = maxf(asm.wall_lean_deg, 6.5 * pow(1.0 - asm.parapet_tie_reserve, 1.55) * 1.15)
		min_res = minf(min_res, asm.parapet_tie_reserve)
	elif asm.construction_type == ConstructionType.UNPROTECTED_STEEL:
		asm.steel_yield_ky = _struct_steel_ky(max_temp)
		asm.steel_expansion_m = STRUCT_STEEL_ALPHA * maxf(0.0, max_temp - 20.0) * asm.roof_span_m
		asm.wall_lean_deg = rad_to_deg(atan((0.5 * asm.steel_expansion_m) / maxf(asm.wall_height_m, 3.0)))

	asm.max_char_mm = max_char
	asm.avg_char_mm = sum_char / float(maxi(asm.struct_bays.size(), 1))
	asm.max_member_temp_c = max_temp
	asm.max_sag_m = max_sag
	asm.min_reserve_ratio = min_res
	asm.water_arrested = water_arrest and (max_char > 0.05 or max_temp > 80.0)
	asm.collapse_stage = 4 if asm.full_collapsed else (1 if min_res > 0.65 else (2 if min_res > 0.30 else (3 if min_res > 0.12 else 4)))
	var inst_r := maxf(0.0, (prev_min - min_res) / delta)
	asm.reserve_decay_rate = 0.0 if water_arrest else (inst_r if asm.reserve_decay_rate <= 0.00001 else lerpf(asm.reserve_decay_rate, inst_r, clampf(delta * 1.5, 0.05, 0.5)))
	asm.est_collapse_sec = 0.0 if asm.collapse_stage >= 4 else (-1.0 if (water_arrest or asm.reserve_decay_rate <= 0.00005) else maxf(0.0, (min_res - 0.12) / asm.reserve_decay_rate))
	asm.struct_visual_dirty = true

	# Auto-trigger Stage 3 bay burn-through and Stage 4 full collapse when running standalone
	if asm.collapse_stage == 3 and not asm.full_collapsed:
		for bay in asm.struct_bays:
			if not bay.collapsed and bay.reserve_ratio <= 0.30:
				trigger_structural_bay_collapse(asm.building_id, asm.global_transform * bay.center_local, bay.index)
				break
	elif asm.collapse_stage >= 4 and not asm.full_collapsed:
		trigger_full_structural_collapse(asm.building_id, asm.collapse_mode)
	return get_structural_integrity_state(asm.building_id)


## Stage 3: Local Roof Burn-Through / Bay Cave-In — breaks bay's charred sheathing & rafters/trusses/bar-joists
## into tumbling Jolt RigidBody3D debris + ember/ash cloud + ceiling drop + vertical vent hole!
func trigger_structural_bay_collapse(building_id: String, bay_pos_world: Vector3, bay_index: int = -1) -> Dictionary:
	var asm := _find_assembly_by_id(building_id)
	if asm == null or asm.struct_bays.is_empty():
		return {"ok": false}
	var lp := asm.global_transform.affine_inverse() * bay_pos_world if asm.is_inside_tree() else bay_pos_world - asm.position
	var b_idx := bay_index if (bay_index >= 0 and bay_index < asm.struct_bays.size()) else _nearest_struct_bay(asm, lp)
	var bay := asm.struct_bays[b_idx]
	if bay.collapsed:
		return {"ok": true, "already_collapsed": true, "bay_index": b_idx}
	bay.collapsed = true
	bay.reserve_ratio = 0.0
	asm.collapsed_bays += 1
	var vent_area := clampf(bay.size.x * bay.size.y * 0.45, 1.5, 4.5)
	asm.vent_open_m2 += vent_area
	_reveal_structural_framing(asm)
	_reveal_structural_roof_panels(asm)

	var xf := asm.global_transform if asm.is_inside_tree() else asm.transform
	var wp := xf * bay.center_local
	var debris_spawned := 0
	for m_idx in bay.member_indices:
		var m := asm.struct_members[m_idx]
		if m.broken or m.kind == "parapet":
			continue
		m.broken = true
		var bt := asm.batches.get(m.batch_key) as Batch
		if bt != null:
			bt.hide(m.batch_idx)
		if debris_spawned < 6:
			var kind := "masonry" if m.kind == "parapet" else ("drywall_burnt" if m.kind == "roof_panel" else "joist")
			var dp := xf * m.local_pos
			var vel := Vector3(_rng.randf_range(-1.2, 1.2), _rng.randf_range(-2.8, -1.0), _rng.randf_range(-1.2, 1.2))
			_spawn_debris(kind, dp, vel, _rng.randf_range(0.8, 1.25))
			debris_spawned += 1

	# Collapse top-storey ceiling tiles directly underneath the failed roof bay so interior crews see it cave in!
	var top_lv := asm.levels.size() - 1
	for p in asm.tiles:
		if p.level == top_lv and not p.collapsed and Vector2(p.pos.x - bay.center_local.x, p.pos.z - bay.center_local.z).length() <= maxf(bay.size.x, bay.size.y) * 0.65:
			_start_sag(p)

	# Cut opening in base world roof mesh (if present) so sky/flames visibly break through!
	var cut_box := AABB(bay.center_local - Vector3(bay.size.x * 0.42, 1.5, bay.size.y * 0.42), Vector3(bay.size.x * 0.84, 3.0, bay.size.y * 0.84))
	_cut(asm, "InnerRoof", "drop", [cut_box])
	_cut(asm, "ChunkRoof", "drop", [cut_box])

	_puff(wp, Vector3(bay.size.x * 0.45, 0.35, bay.size.y * 0.45), Color(0.14, 0.12, 0.11, 0.78), 54, 1.8)
	_sparks(wp, 64)
	_play("snap", wp, 4.0, _rng.randf_range(0.75, 0.92))
	_play("crash", wp, 6.0, _rng.randf_range(0.88, 1.04))
	if fire_engine != null and is_instance_valid(fire_engine) and fire_engine.has_method("register_roof_ventilation"):
		fire_engine.call("register_roof_ventilation", wp, vent_area)
	roof_bay_collapsed.emit(wp, asm.building_id, b_idx, vent_area)
	structure_collapsed.emit(wp, asm.building_id)
	return {"ok": true, "bay_index": b_idx, "vent_area_m2": vent_area, "pos": wp}


## Stage 4: Full Structural / Roof Collapse in the building's authentic PF&R collapse mode:
##   - V_SHAPE_ROOF / INVERTED_V_ROOF (residential heavy timber / gable roofs folding inward)
##   - LEAN_TO_PANCAKE (multi-story lightweight truss floors & roof dropping with tilted slabs)
##   - OUTWARD_URM_WALL (Hawthorne/Belmont brick parapet & upper facade tipping OUTWARD into 1.5x Collapse Zone!)
##   - MIDSPAN_STEEL_ROOF (cherry-red steel bar-joists & girders buckling deeply at mid-span)
func trigger_full_structural_collapse(building_id: String, collapse_mode: String = "") -> Dictionary:
	var asm := _find_assembly_by_id(building_id)
	if asm == null:
		return {"ok": false}
	if asm.full_collapsed:
		return {"ok": true, "already_collapsed": true, "collapse_mode": asm.collapse_mode, "collapse_zone_m": asm.collapse_zone_m}
	asm.full_collapsed = true
	asm.collapse_stage = 4
	asm.est_collapse_sec = 0.0
	if not collapse_mode.is_empty():
		asm.collapse_mode = collapse_mode
	asm.struct_collapse_anim_t = 0.0
	_reveal_structural_framing(asm)
	_reveal_structural_roof_panels(asm)

	var xf := asm.global_transform if asm.is_inside_tree() else asm.transform
	var center_w := xf * Vector3(0.0, asm.roof_eave_y, 0.0)
	for bay in asm.struct_bays:
		if not bay.collapsed:
			bay.collapsed = true
			bay.reserve_ratio = 0.0
			asm.collapsed_bays += 1
	asm.vent_open_m2 += 6.0

	# Drop remaining top-storey ceiling tiles
	var top_lv := asm.levels.size() - 1
	var sag_budget := 6
	for p in asm.tiles:
		if p.level == top_lv and not p.collapsed and sag_budget > 0:
			_start_sag(p)
			sag_budget -= 1

	# Cut roof center opening in static base world mesh so collapsed V-roof / steel truss interior is visible!
	var big_cut := AABB(Vector3(-asm.half.x * 0.78, asm.roof_eave_y - 1.0, -asm.half.y * 0.78),
		Vector3(asm.half.x * 1.56, asm.roof_peak_y - asm.roof_eave_y + 3.0, asm.half.y * 1.56))
	_cut(asm, "InnerRoof", "drop", [big_cut])
	_cut(asm, "ChunkRoof", "drop", [big_cut])

	# Mode-specific initial debris burst, dust shockwave, and ember cloud (capped cleanly inside MAX_DEBRIS!)
	if asm.collapse_mode == "OUTWARD_URM_WALL":
		_spawn_urm_outward_collapse_wave(asm)
	else:
		var count := 14
		for i in range(count):
			var off := Vector3(_rng.randf_range(-asm.half.x * 0.7, asm.half.x * 0.7), _rng.randf_range(-0.3, 0.6), _rng.randf_range(-asm.half.y * 0.7, asm.half.y * 0.7))
			var kind := "joist" if i % 2 == 0 else ("drywall_burnt" if i % 3 == 0 else "timber")
			_spawn_debris(kind, xf * (Vector3(0.0, asm.roof_eave_y, 0.0) + off),
				Vector3(_rng.randf_range(-1.8, 1.8), _rng.randf_range(-3.6, -1.2), _rng.randf_range(-1.8, 1.8)), _rng.randf_range(0.85, 1.35))
		_puff(center_w, Vector3(asm.half.x * 0.85, 0.7, asm.half.y * 0.85), Color(0.16, 0.14, 0.13, 0.82), 95, 2.6)
		_sparks(center_w, 110)

	_play("groan", center_w, 6.0, 0.82)
	_play("crash", center_w, 10.0, 0.78)
	if fire_engine != null and is_instance_valid(fire_engine) and fire_engine.has_method("register_roof_ventilation"):
		fire_engine.call("register_roof_ventilation", center_w, 6.0)
	building_collapse_started.emit(center_w, asm.building_id, asm.collapse_mode, asm.collapse_zone_m)
	structure_collapsed.emit(center_w, asm.building_id)
	return {"ok": true, "collapse_mode": asm.collapse_mode, "collapse_zone_m": asm.collapse_zone_m, "pos": center_w}


## Outward URM Brick Parapet / Wall Collapse into the 1.5x wall-height sidewalk Collapse Zone!
func _spawn_urm_outward_collapse_wave(asm: Assembly) -> void:
	var xf := asm.global_transform if asm.is_inside_tree() else asm.transform
	var cz := asm.collapse_zone_m
	# Launch tumbling masonry blocks outward into 0.25x..1.45x wall height sidewalk zone
	var spawned := 0
	for m in asm.struct_members:
		if m.kind != "parapet" or spawned >= 18:
			continue
		var wp := xf * m.local_pos
		var out_w := (xf.basis * m.out_dir).normalized()
		for k in range(2):
			if spawned >= 18:
				break
			var throw_speed := _rng.randf_range(2.2, clampf(cz * 0.75, 3.0, 8.5))
			var vel := out_w * throw_speed + Vector3(_rng.randf_range(-1.2, 1.2), _rng.randf_range(-0.6, 1.6), _rng.randf_range(-1.2, 1.2))
			_spawn_debris("masonry", wp + out_w * 0.35, vel, _rng.randf_range(0.95, 1.55))
			spawned += 1
		if spawned <= 6:
			_puff(wp + out_w * (cz * 0.35), Vector3(1.6, 1.0, 1.6), Color(0.55, 0.36, 0.28, 0.80), 85, 2.8)
	# Persistent static masonry rubble piles along the street Collapse Zone so the fallout remains visible!
	if not asm.struct_rubble_placed:
		asm.struct_rubble_placed = true
		var bt := _batch(asm, "struct_brick")
		var front_z := asm.half.y
		for i in range(10):
			var rx := _rng.randf_range(-asm.half.x * 0.9, asm.half.x * 0.9)
			var rz := front_z + _rng.randf_range(0.6, cz * 0.92)
			var sz := Vector3(_rng.randf_range(0.55, 1.25), _rng.randf_range(0.22, 0.58), _rng.randf_range(0.50, 1.15))
			var r_xf := Transform3D(Basis(Vector3.UP, _rng.randf_range(-PI, PI)) * Basis.from_scale(sz), Vector3(rx, sz.y * 0.45, rz))
			bt.put(r_xf, Color(0.35, 0.0, 0.0, 0.9))


## Per-frame zero-allocation update for active structural assemblies (charring visuals, sag, lean, collapse animation).
func _update_structural_assemblies(delta: float) -> void:
	if assemblies.is_empty():
		return
	var fire_active := false
	var fire_upper_c := 20.0
	var fire_attic_c := 20.0
	var fire_water := false
	var fire_pos := Vector3.ZERO
	if fire_engine != null and is_instance_valid(fire_engine) and fire_engine.has_method("get_fire_status"):
		var fs: Dictionary = fire_engine.call("get_fire_status")
		fire_active = bool(fs.get("active", false))
		fire_water = bool(fs.get("water_on", false)) or bool(fs.get("extinguished", false))
		if fire_active or fire_water:
			fire_upper_c = float(fs.get("temp_upper_c", float(fs.get("room_avg_temp_c", 20.0))))
			fire_attic_c = maxf(fire_upper_c, float(fs.get("max_temp_c", 20.0)))
			if fire_engine.has_method("get_vvdc_state"):
				var vv: Dictionary = fire_engine.call("get_vvdc_state")
				fire_attic_c = maxf(fire_attic_c, float(vv.get("attic_temp_c", fire_attic_c)))
				fire_upper_c = maxf(fire_upper_c, float(vv.get("temp_upper_c", fire_upper_c)))
			if fire_engine.has_method("get_fire_center"):
				fire_pos = fire_engine.call("get_fire_center")

	for a in assemblies:
		if a.struct_members.is_empty():
			continue
		# Standalone thermal step ONLY when RoofSoundingAndCollapse isn't already syncing this building
		if (fire_active or fire_water) and (_clock - a.struct_last_sync_clock > 0.5):
			var d_fire := Vector2(a.global_position.x - fire_pos.x, a.global_position.z - fire_pos.z).length()
			if d_fire < maxf(a.half.x, a.half.y) + 12.0:
				apply_structural_thermal_step(a.building_id, fire_upper_c, fire_attic_c, fire_pos, delta, fire_water)
		if a.struct_collapse_anim_t >= 0.0:
			_step_collapse_animation(a, delta)
		if a.struct_visual_dirty:
			a.struct_visual_dirty = false
			_flush_structural_visuals(a)


## Flushes live char_depth_mm, member_temp_c, glowing embers, steel incandescence, catenary sag & URM parapet lean to MultiMesh!
func _flush_structural_visuals(asm: Assembly) -> void:
	# Strictly gate visibility: intact roofs NEVER flash roof panels or protruding framing during Stage 1/2 or backdraft!
	# Interior rafters show only after ceiling drywall is pulled/breached (`asm.rafters_shown`) OR after Stage 3+ roof breach.
	# Exterior roof deck panels show ONLY after genuine Stage 3+ burn-through / bay collapse / full collapse / vent saw cut.
	var roof_breached := _should_reveal_structural_roof_panels(
		asm.collapse_stage, asm.collapsed_bays, asm.full_collapsed, asm.vent_open_m2, asm.struct_vent_cut)
	if asm.rafters_shown or roof_breached:
		_reveal_structural_framing(asm)
	if roof_breached:
		_reveal_structural_roof_panels(asm)
	var is_steel := asm.construction_type == ConstructionType.UNPROTECTED_STEEL
	var is_urm := asm.construction_type == ConstructionType.URM_BRICK
	var lean_rad := deg_to_rad(asm.wall_lean_deg)
	var exp_half := asm.steel_expansion_m * 0.5

	for m in asm.struct_members:
		if m.broken:
			continue
		var bt := asm.batches.get(m.batch_key) as Batch
		if bt == null or bt.slot[m.batch_idx] < 0:
			continue
		var bay := asm.struct_bays[m.bay_index] if (m.bay_index >= 0 and m.bay_index < asm.struct_bays.size()) else null
		if bay != null:
			m.char_depth_mm = bay.char_depth_mm
			m.member_temp_c = bay.member_temp_c
			m.reserve_ratio = bay.reserve_ratio
			m.sag_m = bay.sag_m
			m.wetness = bay.wetness
		# 1. Material char / deep-fissure ember / blackbody steel incandescence progression
		if m.batch_key in ["struct_steel", "struct_gusset"]:
			var heat_01 := clampf((m.member_temp_c - 300.0) / 550.0, 0.0, 1.0)
			bt.custom[m.batch_idx] = Color(heat_01, m.wetness, m.variant_f, 0.9)
		elif m.batch_key == "struct_brick":
			var soot := clampf(asm.max_char_mm / 12.0, 0.0, 1.0)
			var ember := smoothstep(12.0, 20.0, asm.max_char_mm) * clampf((asm.max_member_temp_c - 380.0) / 360.0, 0.0, 1.0) * (1.0 - m.wetness * 0.90)
			bt.custom[m.batch_idx] = Color(soot, ember, m.wetness, 0.95)
		elif m.batch_key == "struct_deck":
			var char_01 := clampf(m.char_depth_mm / 12.0, 0.0, 1.0)
			var ember_01 := smoothstep(12.0, 20.0, m.char_depth_mm) * clampf((m.member_temp_c - 360.0) / 360.0, 0.0, 1.0) * (1.0 - m.wetness * 0.90)
			bt.custom[m.batch_idx] = Color(char_01, ember_01, m.wetness, 0.92)
		else:
			var char_01 := clampf(m.char_depth_mm / 12.0, 0.0, 1.0)
			var ember_01 := smoothstep(12.0, 20.0, m.char_depth_mm) * clampf((m.member_temp_c - 360.0) / 360.0, 0.0, 1.0) * (1.0 - m.wetness * 0.90)
			bt.custom[m.batch_idx] = Color(char_01, ember_01, bt.custom[m.batch_idx].b, bt.custom[m.batch_idx].a)
		if bt.mm != null:
			bt.mm.set_instance_custom_data(bt.slot[m.batch_idx], bt.custom[m.batch_idx])

		# 2. Live geometric deformation: catenary mid-span sag, URM outward parapet lean, steel thermal expansion
		if asm.struct_collapse_anim_t >= 0.0:
			continue
		var xf := m.base_xf
		if m.kind == "parapet" and is_urm and lean_rad > 0.001:
			# Right-hand rule: axis = UP x out_dir, +lean_rad rotates +Y strictly OUTWARD along out_dir!
			var axis := Vector3.UP.cross(m.out_dir).normalized()
			if axis.length_squared() > 0.01:
				var rot := Basis(axis, lean_rad)
				xf = Transform3D(rot, m.hinge_local) * Transform3D(Basis.IDENTITY, -m.hinge_local) * m.base_xf
		elif m.sag_m > 0.002:
			var drop := m.sag_m * sin(PI * clampf(m.span_frac, 0.08, 0.92))
			xf.origin.y -= drop
			if is_steel and exp_half > 0.001:
				xf.origin.x += signf(xf.origin.x) * exp_half * 0.5
		bt.move(m.batch_idx, xf)
	# Sync roof-deck char & deep-char ember glow into the top storey's state_map
	if not asm.scorch.is_empty() and not asm.levels.is_empty():
		var top_y := float(asm.levels[-1]["ceil"]) + 0.05
		var touched_map := false
		for bay in asm.struct_bays:
			if bay.char_depth_mm <= 0.1 and bay.member_temp_c < 360.0:
				continue
			var ci := _scorch_index(asm, Vector3(bay.center_local.x, top_y, bay.center_local.z))
			if ci >= 0 and ci < asm.scorch.size():
				var c01 := clampf(bay.char_depth_mm / 12.0, 0.0, 1.0)
				var e01 := smoothstep(12.0, 20.0, bay.char_depth_mm) * clampf((bay.member_temp_c - 360.0) / 360.0, 0.0, 1.0) * (1.0 - bay.wetness * 0.90)
				asm.scorch[ci] = maxf(asm.scorch[ci], c01)
				asm.ember[ci] = maxf(asm.ember[ci], e01) if bay.member_temp_c >= STRUCT_WATER_ARREST_C else minf(asm.ember[ci], 0.05)
				asm.wet[ci] = maxf(asm.wet[ci], bay.wetness)
				touched_map = true
		if touched_map:
			asm.surface_live = true


## Animates Stage 4 full structural collapse over 1.15 s (gravity acceleration u = t^2).
func _step_collapse_animation(asm: Assembly, delta: float) -> void:
	asm.struct_collapse_anim_t = minf(1.0, asm.struct_collapse_anim_t + delta / 1.15)
	var u := asm.struct_collapse_anim_t * asm.struct_collapse_anim_t
	var mode := asm.collapse_mode
	for m in asm.struct_members:
		if m.broken:
			continue
		var bt := asm.batches.get(m.batch_key) as Batch
		if bt == null or bt.slot[m.batch_idx] < 0:
			continue
		var xf := m.base_xf
		match mode:
			"OUTWARD_URM_WALL":
				if m.kind == "parapet":
					# Tip brick parapet OUTWARD 84 deg (+angle around UP x out_dir) & crash into 1.5x Collapse Zone!
					var axis := Vector3.UP.cross(m.out_dir).normalized()
					var angle := lerpf(deg_to_rad(asm.wall_lean_deg), deg_to_rad(84.0), u)
					var rot := Basis(axis, angle)
					var fall_out := m.out_dir * (asm.collapse_zone_m * 0.55 * u) + Vector3.DOWN * (asm.roof_eave_y * 0.88 * u)
					xf = Transform3D(rot, m.hinge_local + fall_out) * Transform3D(Basis.IDENTITY, -m.hinge_local) * m.base_xf
				else:
					# Interior roof joists drop cleanly inward into the brick shell
					xf.origin.y -= 2.2 * u
					xf.basis = Basis(Vector3.RIGHT, 0.35 * u) * xf.basis
			"LEAN_TO_PANCAKE":
				# Multi-story / truss lean-to pancake drop tilted 22 deg toward front bearing wall
				var tilt := Basis(Vector3.RIGHT, deg_to_rad(22.0) * u)
				var pivot := Vector3(0.0, asm.roof_eave_y, asm.half.y)
				xf = Transform3D(tilt, pivot + Vector3.DOWN * (2.35 * u)) * Transform3D(Basis.IDENTITY, -pivot) * m.base_xf
			"MIDSPAN_STEEL_ROOF":
				# Glowing steel girders & bar-joists fold sharply inward at mid-span plastic hinge!
				var center_w := 1.0 - clampf(absf(m.local_pos.z) / maxf(asm.half.y, 1.0), 0.0, 1.0)
				var drop := (0.65 + 2.15 * center_w) * u
				var fold := deg_to_rad(38.0) * u * (-signf(m.local_pos.z) if absf(m.local_pos.z) > 0.2 else 1.0)
				xf.origin.y -= drop
				xf.basis = Basis(Vector3.RIGHT, fold) * xf.basis
			_:
				# V_SHAPE_ROOF: ridge/hip apex drops inward into attic (-angle around UP x out_dir about eave hinge)
				# INVERTED_V_ROOF: center bearing holds while outer eaves drop downward (+angle around UP x out_dir about ridge)
				var horiz_out := Vector3(m.out_dir.x, 0.0, m.out_dir.z)
				if horiz_out.length_squared() < 0.01:
					var s_fb := m.side_sign if absf(m.side_sign) > 0.1 else (1.0 if m.local_pos.z >= 0.0 else -1.0)
					horiz_out = Vector3(0.0, 0.0, s_fb)
				horiz_out = horiz_out.normalized()
				var rot_axis := Vector3.UP.cross(horiz_out).normalized()
				if mode == "INVERTED_V_ROOF":
					var ridge_piv := Vector3(m.local_pos.x, asm.roof_peak_y, 0.0)
					var rot_inv := Basis(rot_axis, deg_to_rad(34.0) * u)
					xf = Transform3D(rot_inv, ridge_piv + Vector3.DOWN * (0.45 * u)) * Transform3D(Basis.IDENTITY, -ridge_piv) * m.base_xf
				else:
					var rot_v := Basis(rot_axis, -deg_to_rad(42.0) * u)
					var drop := (2.05 if m.kind in ["ridge", "collar_tie"] else 1.35) * u
					xf = Transform3D(rot_v, m.hinge_local + Vector3.DOWN * (drop * 0.45)) * Transform3D(Basis.IDENTITY, -m.hinge_local) * m.base_xf
					if m.kind in ["ridge", "collar_tie"]:
						xf.origin.y = m.base_xf.origin.y - 2.15 * u
		bt.move(m.batch_idx, xf)
	if asm.struct_collapse_anim_t >= 1.0:
		asm.struct_collapse_anim_t = -2.0    # finished; collapsed rubble stays visibly resting in place!
