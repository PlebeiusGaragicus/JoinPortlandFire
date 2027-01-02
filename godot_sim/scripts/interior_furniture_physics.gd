class_name InteriorFurniturePhysics
extends Node3D
## V15I interior furniture collision + breakable destruction physics.
## Mirrors every bed, couch, dining table, kitchen counter, TV, lamp and chair
## drawn by DetailedBuildingInteriors and wraps the closest ones around the
## player with real solid Jolt StaticBody3D obstacles (layer 5 props) so the
## firefighter can no longer walk through living rooms, and so axe / Halligan
## swings and backdraft blasts splinter the matching piece with pooled
## RigidBody3D debris plus procedural shatter audio.
##
## Zero-cost automatic extraction: the layout is read straight from the live
## MultiMesh buffers that DetailedBuildingInteriors already built, so there is
## no second source of furniture data to keep in sync.

signal furniture_pyrolysis_started(item_part: String, material_class: String, world_pos: Vector3)
signal furniture_ignited(item_part: String, material_class: String, world_pos: Vector3, peak_hrr_kw: float)
signal furniture_pushed_by_hose(item_part: String, from_pos: Vector3, to_pos: Vector3, force_n: float)

const CELL_M: float = 24.0                # 24 m spatial hash cell
const STREAM_IN_R: float = 22.0           # spawn colliders within this bubble
const STREAM_OUT_R: float = 28.0          # release colliders past this bubble
const MAX_BODIES: int = 90                # hard cap on live collider bodies
const MAX_DEBRIS: int = 24                # hard cap on pooled debris RigidBodies
const SPARK_POOL_SIZE: int = 4            # pooled blue-white TV flash lights
const SFX_POOL_SIZE: int = 6              # pooled 3D audio voices
const PROP_LAYER: int = 16                # Layer 5: player + tactile probes feel it
const WALL_LAYER: int = 2                 # Layer 2: interior/exterior building walls
const VFX_RENDER_LAYER: int = 8           # Visual Layer 4: main cameras only, excluded from mirrors
const FLOATS_PER_INSTANCE: int = 16       # 3x4 transform + colour (matches DetailedBuildingInteriors)
const MATCH_EPS: float = 0.06             # origin tolerance when zeroing live MM instances
const SPARK_DURATION: float = 0.18
const SAMPLE_RATE: int = 22050
const DEBRIS_LIFE: float = 4.6            # seconds before pooled debris is resleeved
const BLAST_IMPULSE: float = 5.2          # base impulse scale for blast/collapse throws

## Interior fuel-load pyrolysis & radiant ignition constants (SFPE / NIST compartment physics)
const AMBIENT_TEMP_C: float = 20.0
const RADIANT_IGNITION_FLUX_KWM2: float = 20.0   # High ceiling-layer heat flux threshold (> 20 kW/m2)
const STEFAN_BOLTZMANN_KW: float = 5.67e-11
const MAX_FIRE_FX_SLOTS: int = 24                # Pooled unshaded burning-furniture flame/pyrolysis cards
const FIRE_FX_VIS_END_M: float = 45.0

## 150 GPM straight-stream hydraulic push & room-bounds clamping constants
const HOSE_DEFAULT_GPM: float = 150.0
const HOSE_DEFAULT_PSI: float = 100.0
const GPM_TO_KGS: float = 0.06309
const HOSE_STREAM_REACH_M: float = 14.5
const HOSE_STREAM_CORE_R: float = 0.58
const FLOOR_FRICTION_MU: float = 0.44
const MAX_SLIDE_SPEED_MPS: float = 5.2
const WALL_CLAMP_MARGIN_M: float = 0.14
const FLOOR_CLAMP_EPS_M: float = 0.005

## NIST / SFPE material class per furniture archetype
const FUEL_CLASS_BY_PART: Dictionary = {
	"Sofas": "pu_foam", "Loveseats": "pu_foam", "Armchairs": "pu_foam", "Beds": "pu_foam",
	"Chairs": "pu_chair", "Stools": "pu_chair",
	"FloorLamps": "light_combo", "TableLamps": "light_combo", "TVs": "light_combo", "Bookshelves": "light_combo",
	"DiningTables": "solid_wood", "CafeTables": "solid_wood", "CoffeeTables": "solid_wood",
	"Desks": "solid_wood", "VintageDesks": "solid_wood", "ClassroomTables": "solid_wood",
	"ConsoleTables": "solid_wood", "Nightstands": "solid_wood",
	"KitchenCounters": "solid_wood", "KitchenIslands": "solid_wood", "UpperCabinets": "solid_wood",
	"UtilityShelves": "solid_wood", "Dressers": "solid_wood",
	"Fridges": "noncombustible", "Stoves": "noncombustible", "Microwaves": "noncombustible",
	"CoffeeMakers": "noncombustible", "KettleToasters": "noncombustible", "StoveKettles": "noncombustible",
	"KitchenSinks": "noncombustible", "ExhibitCases": "noncombustible", "HoseRacks": "noncombustible",
	"Vanities": "noncombustible", "Bathtubs": "noncombustible", "Toilets": "noncombustible",
	"WasherDryers": "noncombustible",
}

## Physical pyrolysis & radiant ignition parameters by fuel class:
## PU foam sofas/chairs have low thermal inertia (k*rho*c) and ignite rapidly above 20 kW/m2;
## solid wood tables have ~6x higher thermal inertia and require sustained heat flux before flaming.
const FUEL_PROFILES: Dictionary = {
	"pu_foam": {
		"crit_flux_kwm2": 16.0, "pyro_onset_c": 230.0, "ignition_c": 305.0,
		"thermal_inertia": 0.045, "peak_hrr_kw": 1350.0, "burn_duration_s": 78.0, "flammable": true,
	},
	"pu_chair": {
		"crit_flux_kwm2": 17.5, "pyro_onset_c": 245.0, "ignition_c": 320.0,
		"thermal_inertia": 0.068, "peak_hrr_kw": 520.0, "burn_duration_s": 54.0, "flammable": true,
	},
	"light_combo": {
		"crit_flux_kwm2": 19.0, "pyro_onset_c": 260.0, "ignition_c": 340.0,
		"thermal_inertia": 0.110, "peak_hrr_kw": 420.0, "burn_duration_s": 60.0, "flammable": true,
	},
	"solid_wood": {
		"crit_flux_kwm2": 20.5, "pyro_onset_c": 290.0, "ignition_c": 385.0,
		"thermal_inertia": 0.280, "peak_hrr_kw": 680.0, "burn_duration_s": 135.0, "flammable": true,
	},
	"noncombustible": {
		"crit_flux_kwm2": 999.0, "pyro_onset_c": 999.0, "ignition_c": 999.0,
		"thermal_inertia": 1.0, "peak_hrr_kw": 0.0, "burn_duration_s": 0.0, "flammable": false,
	},
}

## Loose interior furniture & tabletop boxes pushable by a 150 GPM straight stream (mass in kg).
## Heavy / anchored pieces (counters, fridges, beds, full sofas) are omitted and stay grounded.
const PUSHABLE_MASS_KG: Dictionary = {
	"Chairs": 6.5, "Stools": 4.8,
	"FloorLamps": 6.8, "TableLamps": 2.6,
	"CoffeeMakers": 3.8, "KettleToasters": 2.8, "StoveKettles": 2.4, "Microwaves": 11.5,
	"TVs": 13.0, "CafeTables": 14.0, "CoffeeTables": 16.5, "Nightstands": 15.5,
	"Armchairs": 24.0,
}

const PYRO_FX_SHADER_CODE := """shader_type spatial;
render_mode blend_mix, cull_disabled, depth_draw_never, shadows_disabled, unshaded;

uniform float clock = 0.0;
varying vec4 v_custom;

void vertex() {
	v_custom = INSTANCE_CUSTOM;
	// Orthonormal Y-axis camera-facing billboard (valid across Metal/Vulkan/GLES3)
	vec3 sx = vec3(length(MODEL_MATRIX[0].xyz), length(MODEL_MATRIX[1].xyz), length(MODEL_MATRIX[2].xyz));
	vec2 rxz = INV_VIEW_MATRIX[0].xz;
	float rlen = max(length(rxz), 0.0001);
	vec3 right = vec3(rxz.x / rlen, 0.0, rxz.y / rlen);
	vec3 up = vec3(0.0, 1.0, 0.0);
	vec3 fwd = cross(right, up);
	MODELVIEW_MATRIX = VIEW_MATRIX * mat4(
		vec4(right * sx.x, 0.0),
		vec4(up * sx.y, 0.0),
		vec4(fwd * sx.z, 0.0),
		MODEL_MATRIX[3]
	);
}

void fragment() {
	// v_custom: r = intensity (0..1), g = pyro_only (0..1), b = seed
	float inten = clamp(v_custom.r, 0.0, 1.0);
	float pyro = clamp(v_custom.g, 0.0, 1.0);
	float seed = v_custom.b * 13.7;
	vec2 uv = UV;
	float x = (uv.x - 0.5) * 2.0;
	float y = 1.0 - uv.y; // 0 at base, 1 at tip
	float sway = sin(clock * 6.5 + y * 5.2 + seed) * 0.16 * y;
	float nx = x + sway;
	float flicker = 0.82 + 0.18 * sin(clock * 11.4 + seed * 2.1 + y * 8.0);
	float cone = 1.0 - smoothstep(0.18, max(0.22, 0.96 - y * 0.72), abs(nx));
	float vmask = smoothstep(0.0, 0.15, y) * (1.0 - smoothstep(0.45, 1.0, y));
	float shape = cone * vmask * flicker;

	// Pyrolyzate white-tan off-gas wisps vs bright polyurethane/wood flame tongue
	vec3 smoke_col = vec3(0.76, 0.70, 0.58);
	vec3 flame_core = mix(vec3(1.0, 0.34, 0.04), vec3(1.0, 0.88, 0.38), smoothstep(0.35, 0.0, y) * (1.0 - abs(nx)));
	vec3 col = mix(smoke_col, flame_core * 1.65, smoothstep(0.05, 0.35, inten));
	float a = shape * max(inten * 0.88, pyro * 0.46);
	if (a < 0.03) {
		discard;
	}
	ALBEDO = col;
	ALPHA = clamp(a, 0.0, 0.92);
}
"""

## MultiMesh suffix -> behavioural kind. The key is the `MM_Int_<part>` suffix
## used by DetailedBuildingInteriors._build_multimeshes() at line 1708.
const KIND_BY_PART: Dictionary = {
	"TVs": "tv",
	"Microwaves": "appliance", "CoffeeMakers": "appliance",
	"KettleToasters": "appliance", "StoveKettles": "appliance",
	"Fridges": "appliance", "Stoves": "appliance",
	"FloorLamps": "lamp", "TableLamps": "lamp",
	"Sofas": "seat", "Loveseats": "seat", "Armchairs": "seat",
	"Chairs": "seat", "Stools": "seat",
	"DiningTables": "table", "CafeTables": "table", "CoffeeTables": "table",
	"Desks": "table", "VintageDesks": "table", "ClassroomTables": "table",
	"ConsoleTables": "table", "Nightstands": "table",
	"Beds": "bed",
	"KitchenCounters": "cabinet", "KitchenIslands": "cabinet",
	"UpperCabinets": "cabinet", "Bookshelves": "cabinet",
	"UtilityShelves": "cabinet", "Dressers": "cabinet",
	"KitchenSinks": "cabinet", "ExhibitCases": "cabinet",
	"HoseRacks": "cabinet", "Vanities": "cabinet",
	"Bathtubs": "cabinet", "Toilets": "appliance",
	"WasherDryers": "appliance",
}

const NOUN_BY_PART: Dictionary = {
	"TVs": "TV", "Microwaves": "MICROWAVE",
	"CoffeeMakers": "COFFEE MAKER", "KettleToasters": "TOASTER",
	"StoveKettles": "KETTLE", "Fridges": "FRIDGE", "Stoves": "STOVE",
	"FloorLamps": "FLOOR LAMP", "TableLamps": "BEDSIDE LAMP",
	"Sofas": "COUCH", "Loveseats": "LOVESEAT", "Armchairs": "ARMCHAIR",
	"Chairs": "CHAIR", "Stools": "STOOL",
	"DiningTables": "DINING TABLE", "CafeTables": "CAFE TABLE",
	"CoffeeTables": "COFFEE TABLE", "Desks": "DESK",
	"VintageDesks": "DESK", "ClassroomTables": "CLASSROOM TABLE",
	"ConsoleTables": "CONSOLE TABLE", "Nightstands": "NIGHTSTAND",
	"Beds": "BED",
	"KitchenCounters": "KITCHEN COUNTER", "KitchenIslands": "KITCHEN ISLAND",
	"UpperCabinets": "UPPER CABINET", "Bookshelves": "BOOKSHELF",
	"UtilityShelves": "UTILITY SHELF", "Dressers": "DRESSER",
	"KitchenSinks": "KITCHEN SINK", "ExhibitCases": "EXHIBIT CASE",
	"HoseRacks": "HOSE RACK", "Vanities": "VANITY",
	"Bathtubs": "BATHTUB", "Toilets": "TOILET",
	"WasherDryers": "WASHER",
}

const VERB_BY_KIND: Dictionary = {
	"tv": "SMASHED", "appliance": "KNOCKED OUT",
	"lamp": "SHATTERED", "seat": "SPLINTERED",
	"table": "SPLINTERED", "bed": "FLIPPED",
	"cabinet": "BROKE INTO",
}

## How many hits the piece absorbs before it breaks (large soft / boxed pieces take 2).
const HIT_LIMIT: Dictionary = {
	"tv": 1, "appliance": 1, "lamp": 1, "seat": 1,
	"table": 1, "bed": 2, "cabinet": 2,
}

## Extra parts hidden together with the primary piece (they share the same
## instance transform origin, placed by DetailedBuildingInteriors._dress_piece).
const PAIRED_PARTS: Dictionary = {
	"TVs": ["TVScreens"],
	"Beds": ["Mattresses", "Blankets"],
	"FloorLamps": ["LampShades"],
	"TableLamps": ["LampShades"],
	"Vanities": ["VanityTops"],
	"KitchenCounters": ["CoffeeMakers", "Microwaves", "KettleToasters"],
	"KitchenSinks": ["SinkFixtures"],
	"Stoves": ["StoveKettles"],
	"Nightstands": ["TableLamps", "LampShades"],
}

## Number and colour of pooled debris shards spawned per kind.
const DEBRIS_COUNT: Dictionary = {
	"tv": 7, "appliance": 4, "lamp": 5, "seat": 5,
	"table": 6, "bed": 4, "cabinet": 6,
}

const DEBRIS_COLOR: Dictionary = {
	"tv": Color(0.07, 0.08, 0.10),
	"appliance": Color(0.78, 0.80, 0.84),
	"lamp": Color(0.94, 0.90, 0.78),
	"seat": Color(0.58, 0.38, 0.22),
	"table": Color(0.50, 0.34, 0.21),
	"bed": Color(0.90, 0.88, 0.82),
	"cabinet": Color(0.50, 0.40, 0.28),
}

const SFX_BY_KIND: Dictionary = {
	"tv": "tv_shatter",
	"appliance": "metal_clatter",
	"lamp": "glass_ceramic",
	"seat": "wood_splinter",
	"table": "wood_splinter",
	"bed": "thud_soft",
	"cabinet": "wood_splinter",
}


class FurnitureItem:
	extends RefCounted
	var kind: String = ""
	var part: String = ""
	var interior_ref: Object = null      # DetailedBuildingInteriors.Interior
	var interior_index: int = 0
	var inst_index: int = 0              # instance index inside interior.buffers[part]
	var original_xf: Transform3D = Transform3D.IDENTITY
	var mesh_aabb: AABB = AABB()
	var world_center: Vector3 = Vector3.ZERO
	var obb_size: Vector3 = Vector3.ONE
	var tint_color: Color = Color.WHITE
	var hits: int = 0
	var broken: bool = false
	var body: StaticBody3D = null
	var active: bool = false
	var paired: PackedStringArray = PackedStringArray()
	# Thermal fuel-load pyrolysis & radiant ignition state
	var fuel_class: String = "solid_wood"
	var surface_temp_c: float = AMBIENT_TEMP_C
	var pyrolysis_01: float = 0.0
	var pyro_emitted: bool = false
	var ignited: bool = false
	var burnt_out: bool = false
	var fire_intensity: float = 0.0
	var fuel_remaining: float = 1.0
	var char_ratio: float = 0.0
	var wetness: float = 0.0
	var last_flux_kwm2: float = 0.0
	var last_tint_char: float = -1.0
	# 150 GPM hose-stream hydraulic push & room-bounds clamping state
	var current_xf: Transform3D = Transform3D.IDENTITY
	var floor_y: float = 0.0
	var base_offset_y: float = 0.0
	var horiz_radius: float = 0.35
	var slide_vel: Vector3 = Vector3.ZERO
	var slide_yaw_vel: float = 0.0
	var tilt_rad: float = 0.0
	var tilt_axis: Vector3 = Vector3.RIGHT
	var moved_by_hose: bool = false
	var paired_entries: Array = []        # [[part_name, inst_idx, local_offset_xf, orig_xf]]
	var paired_resolved: bool = false
	var mm_slot_cache: int = -1
	var last_scrape_at: float = -10.0


var _items: Array[FurnitureItem] = []                    # FurnitureItem list
var _cells: Dictionary = {}               # Vector2i -> PackedInt32Array
var _active_set: Dictionary = {}          # item_idx -> true (live StaticBody3D)
var _interiors_root: Node3D = null
var _mm_nodes: Dictionary = {}            # "Sofas" -> MultiMeshInstance3D
var _audio_mgr: Node = null

var _debris_holder: Node3D = null
var _pool: Array = []                     # RigidBody3D pool
var _pool_until: PackedFloat32Array       # resleep time per pooled debris body
var _next_pool_i: int = 0

var _spark_holder: Node3D = null
var _spark_pool: Array = []               # OmniLight3D pool
var _spark_expiry: PackedFloat32Array
var _next_spark_i: int = 0

var _sfx_holder: Node3D = null
var _sfx_pool: Array = []                 # AudioStreamPlayer3D pool
var _sfx_streams: Dictionary = {}         # name -> AudioStreamWAV
var _next_sfx_i: int = 0

var _clock: float = 0.0
var _last_actor: Vector3 = Vector3(INF, INF, INF)

var _rng: RandomNumberGenerator = RandomNumberGenerator.new()

# Auto-discovered siblings for live compartment heat flux & 150 GPM hose stream knockback
var _fire_engine: Node = null
var _player_ref: Node3D = null
var _pump_panel: Node = null
var _hose_system: Node = null
var _links_scanned: bool = false
var _thermal_tick: float = 0.0
var _thermal_items: Array[FurnitureItem] = []            # FurnitureItems currently heated / pyrolyzing / burning
var _sliding_items: Array[FurnitureItem] = []            # Loose FurnitureItems sliding from 150 GPM hydraulic push
var _total_hose_pushes: int = 0
var _total_ignitions: int = 0
var _fire_fx_mmi: MultiMeshInstance3D = null
var _fire_fx_mat: ShaderMaterial = null


# ------------------------------------------------------------------ setup

func setup(interiors_root: Node3D, audio_mgr: Node = null) -> void:
	name = "InteriorFurniturePhysics"
	_interiors_root = interiors_root
	_audio_mgr = audio_mgr
	_rng.randomize()
	_items.clear()
	_cells.clear()
	_active_set.clear()
	_mm_nodes.clear()
	if interiors_root == null:
		push_warning("InteriorFurniturePhysics: no interiors_root supplied")
		return

	for child in interiors_root.get_children():
		var mmi := child as MultiMeshInstance3D
		if mmi == null:
			continue
		var nm := String(mmi.name)
		if nm.begins_with("MM_Int_"):
			_mm_nodes[nm.substr(7)] = mmi

	var interiors_list: Variant = interiors_root.get("interiors")
	if typeof(interiors_list) != TYPE_ARRAY:
		push_warning("InteriorFurniturePhysics: interiors_root has no .interiors list")
		return
	var arr := interiors_list as Array
	for i in range(arr.size()):
		var it: Object = arr[i]
		if it == null:
			continue
		var buffers_var: Variant = it.get("buffers")
		if typeof(buffers_var) != TYPE_DICTIONARY:
			continue
		var buffers := buffers_var as Dictionary
		for part_var in buffers:
			var part := String(part_var)
			if not KIND_BY_PART.has(part):
				continue
			var mmi: MultiMeshInstance3D = _mm_nodes.get(part, null) as MultiMeshInstance3D
			if mmi == null or mmi.multimesh == null or mmi.multimesh.mesh == null:
				continue
			var mesh_aabb: AABB = _mesh_bounds(mmi.multimesh.mesh)
			if mesh_aabb.size.length_squared() < 0.0001:
				continue
			var raw_buf: Variant = buffers[part]
			if typeof(raw_buf) != TYPE_PACKED_FLOAT32_ARRAY:
				continue
			var buf: PackedFloat32Array = raw_buf
			@warning_ignore("integer_division")
			var n := buf.size() / FLOATS_PER_INSTANCE
			for inst in range(n):
				_ingest(it, i, part, inst, buf, mesh_aabb)

	_build_grid()
	_build_debris_pool()
	_build_spark_pool()
	_build_sfx_pool()
	_bake_sfx_samples()
	_build_pyro_fire_fx_pool()
	_links_scanned = false
	set_process(true)
	print("  InteriorFurniturePhysics: %d furniture items across %d cells, %d MultiMesh archetypes indexed" % [
		_items.size(), _cells.size(), _mm_nodes.size()
	])


func _mesh_bounds(mesh: Mesh) -> AABB:
	## Exact local AABB extraction compatible with both procedural ArrayMeshes and imported/runtime GLB meshes.
	var bb: AABB = mesh.get_aabb()
	if bb.size.length_squared() >= 0.0001:
		return bb
	var have := false
	for s in range(mesh.get_surface_count()):
		var arr := mesh.surface_get_arrays(s)
		if arr.size() <= Mesh.ARRAY_VERTEX or arr[Mesh.ARRAY_VERTEX] == null:
			continue
		var verts: PackedVector3Array = arr[Mesh.ARRAY_VERTEX]
		for v in verts:
			if not have:
				bb = AABB(v, Vector3.ZERO)
				have = true
			else:
				bb = bb.expand(v)
	return bb


func _ingest(it: Object, it_idx: int, part: String, inst: int, buf: PackedFloat32Array, mesh_aabb: AABB) -> void:
	var base := inst * FLOATS_PER_INSTANCE
	if base + 15 >= buf.size():
		return
	# Row-major 3x4 packed by DetailedBuildingInteriors._emit() at line 1340.
	var b := Basis(
		Vector3(buf[base + 0], buf[base + 4], buf[base + 8]),
		Vector3(buf[base + 1], buf[base + 5], buf[base + 9]),
		Vector3(buf[base + 2], buf[base + 6], buf[base + 10]),
	)
	var origin := Vector3(buf[base + 3], buf[base + 7], buf[base + 11])
	if b.x.length_squared() < 0.0001 and b.y.length_squared() < 0.0001:
		return   # zeroed entry (already smashed in a prior session state)
	var sc := b.get_scale().abs()
	var xf := Transform3D(b, origin)
	var local_center := mesh_aabb.position + mesh_aabb.size * 0.5
	var world_center := xf * local_center
	var item := FurnitureItem.new()
	item.kind = KIND_BY_PART[part]
	item.part = part
	item.interior_ref = it
	item.interior_index = it_idx
	item.inst_index = inst
	item.original_xf = xf
	item.current_xf = xf
	item.mesh_aabb = mesh_aabb
	item.world_center = world_center
	item.obb_size = Vector3(
		maxf(mesh_aabb.size.x * sc.x, 0.12),
		maxf(mesh_aabb.size.y * sc.y, 0.12),
		maxf(mesh_aabb.size.z * sc.z, 0.12),
	)
	item.horiz_radius = maxf(item.obb_size.x, item.obb_size.z) * 0.5
	item.floor_y = _resolve_item_floor_y(it, origin.y)
	item.base_offset_y = maxf(origin.y - item.floor_y, 0.0)
	item.fuel_class = String(FUEL_CLASS_BY_PART.get(part, "solid_wood"))
	item.tint_color = Color(
		clampf(buf[base + 12], 0.05, 1.0),
		clampf(buf[base + 13], 0.05, 1.0),
		clampf(buf[base + 14], 0.05, 1.0),
	)
	item.paired = PAIRED_PARTS.get(part, PackedStringArray()) as PackedStringArray
	_items.append(item)


func _resolve_item_floor_y(it: Object, origin_y: float) -> float:
	if it == null:
		return origin_y
	var fys_var: Variant = it.get("floor_ys")
	if typeof(fys_var) == TYPE_PACKED_FLOAT32_ARRAY:
		var fys: PackedFloat32Array = fys_var
		var best_y := -INF
		for fy in fys:
			if fy <= origin_y + 0.15 and fy > best_y:
				best_y = fy
		if best_y > -1e8:
			return best_y
		if fys.size() > 0:
			return fys[0]
	return origin_y


func _build_grid() -> void:
	_cells.clear()
	for i in range(_items.size()):
		var k := _cell_key(_items[i].world_center)
		var arr: PackedInt32Array = _cells.get(k, PackedInt32Array()) as PackedInt32Array
		arr.append(i)
		_cells[k] = arr


func _cell_key(p: Vector3) -> Vector2i:
	return Vector2i(int(floorf(p.x / CELL_M)), int(floorf(p.z / CELL_M)))


# ------------------------------------------------------------------ streaming

func update_around(actor_pos: Vector3) -> void:
	_last_actor = actor_pos
	if _items.is_empty():
		return

	var to_drop: Array = []
	for idx in _active_set:
		var item = _items[idx]
		if item.broken or actor_pos.distance_to(item.world_center) > STREAM_OUT_R:
			_despawn_body(item)
			to_drop.append(idx)
	for idx in to_drop:
		_active_set.erase(idx)

	var ck := _cell_key(actor_pos)
	var r_cells := int(ceilf(STREAM_OUT_R / CELL_M)) + 1
	var spawn_candidates: Array = []
	for cx in range(-r_cells, r_cells + 1):
		for cz in range(-r_cells, r_cells + 1):
			var k := Vector2i(ck.x + cx, ck.y + cz)
			if not _cells.has(k):
				continue
			var arr: PackedInt32Array = _cells[k] as PackedInt32Array
			for idx in arr:
				if _active_set.has(idx):
					continue
				var item: FurnitureItem = _items[idx]
				if item.broken:
					continue
				var d := actor_pos.distance_to(item.world_center)
				if d > STREAM_IN_R:
					continue
				spawn_candidates.append({"i": idx, "d": d})
	spawn_candidates.sort_custom(func(a: Dictionary, b: Dictionary) -> bool:
		return float(a["d"]) < float(b["d"]))
	for c in spawn_candidates:
		if _active_set.size() >= MAX_BODIES:
			break
		var idx: int = int(c["i"])
		var item = _items[idx]
		_spawn_body(item)
		_active_set[idx] = true


func _spawn_body(item) -> void:
	if item.body != null and is_instance_valid(item.body):
		return
	var sb := StaticBody3D.new()
	sb.name = "FurnBody_" + item.part
	sb.collision_layer = PROP_LAYER
	sb.collision_mask = 0
	var cs := CollisionShape3D.new()
	var bx := BoxShape3D.new()
	bx.size = item.obb_size
	cs.shape = bx
	sb.add_child(cs)
	add_child(sb)
	# Orthonormalized orientation at exact world_center keeps Jolt BoxShape3D 1:1 with sculpted GLB bounds.
	sb.global_transform = Transform3D(item.current_xf.basis.orthonormalized(), item.world_center)
	item.body = sb
	item.active = true


func _despawn_body(item) -> void:
	if item.body != null and is_instance_valid(item.body):
		item.body.queue_free()
	item.body = null
	item.active = false


# ------------------------------------------------------------------ destruction

func apply_tool_hit(hit_pos: Vector3, hit_dir: Vector3, tool_id: String, radius_m: float = 1.65) -> Dictionary:
	var has_dir := hit_dir.length_squared() > 0.001
	var fwd := hit_dir.normalized() if has_dir else Vector3.ZERO
	var best = null
	var best_score := INF
	for idx in _active_set:
		var item = _items[idx]
		if item.broken:
			continue
		var d := hit_pos.distance_to(item.world_center)
		if d > radius_m:
			continue
		var score := d
		if has_dir:
			var v: Vector3 = item.world_center - hit_pos
			var l: float = v.length()
			if l > 0.01:
				var dotv := fwd.dot(v / l)
				if dotv < -0.2:
					continue   # strictly behind the swinger
				score -= 0.4 * dotv
		if score < best_score:
			best_score = score
			best = item
	if best == null:
		return {"hit": false}
	# Axe / Halligan / maul all destroy; pushes (hand, foot) only dent.
	var is_destroyer := tool_id in ["axe", "halligan", "maul", "saw", "pike_pole", "sledge", "chainsaw"]
	best.hits += 1
	var limit := int(HIT_LIMIT.get(best.kind, 1))
	if not is_destroyer and best.kind in ["cabinet", "bed", "seat", "table"]:
		# Bare-hand shoves never break wood / upholstery; they just bump the piece.
		return {
			"hit": true, "kind": best.kind,
			"label": "BUMPED %s" % NOUN_BY_PART.get(best.part, "FURNITURE"),
			"broken": false,
		}
	if best.hits < limit:
		return {
			"hit": true, "kind": best.kind,
			"label": "%s %s" % ["DENTED", NOUN_BY_PART.get(best.part, "FURNITURE")],
			"broken": false,
		}
	return _destroy(best, hit_dir)


func apply_blast_or_collapse(origin: Vector3, radius_m: float = 5.5) -> int:
	var hits := 0
	# Break every active piece inside the blast bubble, then throw some debris.
	var victims: Array = []
	for idx in _active_set:
		var item = _items[idx]
		if item.broken:
			continue
		if origin.distance_to(item.world_center) <= radius_m:
			victims.append(item)
	# Also sweep the spatial grid for nearby intact (non-streamed) pieces so chairs
	# in the next room over still fly when a backdraft blows the wall out.
	var ck := _cell_key(origin)
	var r_cells := int(ceilf(radius_m / CELL_M)) + 1
	var seen: Dictionary = {}
	for v in victims:
		seen[v] = true
	for cx in range(-r_cells, r_cells + 1):
		for cz in range(-r_cells, r_cells + 1):
			var k := Vector2i(ck.x + cx, ck.y + cz)
			if not _cells.has(k):
				continue
			var arr: PackedInt32Array = _cells[k] as PackedInt32Array
			for idx in arr:
				var item: FurnitureItem = _items[idx]
				if item.broken or seen.has(item):
					continue
				if origin.distance_to(item.world_center) <= radius_m:
					victims.append(item)
					seen[item] = true
	for item in victims:
		var v: Vector3 = item.world_center - origin
		var l: float = v.length()
		var dir: Vector3 = v / l if l > 0.001 else Vector3.UP
		# Blast-scaled outward direction so the destroyed piece tumbles the right way.
		_destroy(item, dir * BLAST_IMPULSE)
		hits += 1
	return hits


func _destroy(item, dir: Vector3) -> Dictionary:
	item.broken = true
	_despawn_body(item)
	_hide_visual(item)
	_spawn_debris(item, dir)
	_emit_kind_effect(item, dir)
	if _active_set.has(_item_index(item)):
		_active_set.erase(_item_index(item))
	var label := "%s %s!" % [
		VERB_BY_KIND.get(item.kind, "BROKE"),
		NOUN_BY_PART.get(item.part, "FURNITURE"),
	]
	return {
		"hit": true, "kind": item.kind,
		"label": label, "broken": true,
		"position": item.world_center,
	}


func _item_index(item) -> int:
	# Linear scan: only called on destroy, so cost is trivial.
	for i in range(_items.size()):
		if _items[i] == item:
			return i
	return -1


# ------------------------------------------------------------------ visual hide / restore

func _hide_visual(item) -> void:
	# 1. Permanently zero the transform in the interior buffer so future
	#    _upload() calls from DetailedBuildingInteriors keep the piece hidden.
	_zero_buffer_entry(item.interior_ref, item.part, item.inst_index)
	# 2. Also hide the live MultiMesh instance right now (the camera may not
	#    move again soon, so we don't rely on a reupload).
	_zero_live_mm_matching(item.part, item.current_xf)
	# 3. Paired props (TV screen, mattress, lampshade) share the origin: hide them too.
	for paired in item.paired:
		_zero_paired(item.interior_ref, String(paired), item.current_xf)


func _zero_buffer_entry(it: Object, part: String, inst_index: int) -> void:
	if it == null:
		return
	var buffers_var: Variant = it.get("buffers")
	if typeof(buffers_var) != TYPE_DICTIONARY:
		return
	var buffers := buffers_var as Dictionary
	if not buffers.has(part):
		return
	var buf: PackedFloat32Array = buffers[part] as PackedFloat32Array
	var base := inst_index * FLOATS_PER_INSTANCE
	if base + 11 >= buf.size():
		return
	for k in range(12):
		buf[base + k] = 0.0
	buffers[part] = buf
	it.set("buffers", buffers)


func _zero_live_mm_matching(part: String, xf: Transform3D, eps: float = MATCH_EPS) -> void:
	var mmi: MultiMeshInstance3D = _mm_nodes.get(part, null) as MultiMeshInstance3D
	if mmi == null or mmi.multimesh == null:
		return
	var mm := mmi.multimesh
	var count := mm.instance_count
	var target := xf.origin
	var eps_sq := eps * eps
	for i in range(count):
		var t := mm.get_instance_transform(i)
		if t.origin.distance_squared_to(target) < eps_sq:
			mm.set_instance_transform(i, Transform3D(Basis.IDENTITY.scaled(Vector3.ZERO), Vector3.ZERO))
			return


func _zero_paired(it: Object, part: String, xf: Transform3D) -> void:
	# Paired props (TVScreens, Mattresses, Blankets, LampShades, VanityTops,
	# SinkFixtures, StoveKettles, TableLamps, counter appliances) share the parent's
	# origin (or for bedside LampShades, sit within ~0.18 m of the nightstand origin).
	var eps := 0.24 if part == "LampShades" else MATCH_EPS
	if it == null:
		return
	var buffers_var: Variant = it.get("buffers")
	if typeof(buffers_var) != TYPE_DICTIONARY:
		return
	var buffers := buffers_var as Dictionary
	if not buffers.has(part):
		_zero_live_mm_matching(part, xf, eps)
		return
	var buf: PackedFloat32Array = buffers[part] as PackedFloat32Array
	var target := xf.origin
	var eps_sq := eps * eps
	var n := buf.size() / FLOATS_PER_INSTANCE
	var changed := false
	for inst in range(n):
		var base := inst * FLOATS_PER_INSTANCE
		var o := Vector3(buf[base + 3], buf[base + 7], buf[base + 11])
		if o.distance_squared_to(target) < eps_sq:
			for k in range(12):
				buf[base + k] = 0.0
			changed = true
	if changed:
		buffers[part] = buf
		it.set("buffers", buffers)
	_zero_live_mm_matching(part, xf, eps)


func _restore_visual(item) -> void:
	if item.interior_ref == null:
		return
	var buffers_var: Variant = item.interior_ref.get("buffers")
	if typeof(buffers_var) != TYPE_DICTIONARY:
		return
	var buffers := buffers_var as Dictionary
	_restore_buffer(buffers, item.part, item.inst_index, item.original_xf, item.tint_color)
	for pe in item.paired_entries:
		_restore_buffer(buffers, String(pe[0]), int(pe[1]), pe[3] as Transform3D, Color(-1.0, -1.0, -1.0))
		_update_live_mm_transform(String(pe[0]), pe[4] as Transform3D, pe[3] as Transform3D, -1)
	item.interior_ref.set("buffers", buffers)
	_update_live_mm_transform(item.part, item.current_xf, item.original_xf, item.mm_slot_cache, item.tint_color)


func _restore_buffer(buffers: Dictionary, part: String, inst_index: int, xf: Transform3D, tint: Color = Color(-1.0, -1.0, -1.0)) -> void:
	if not buffers.has(part):
		return
	var buf: PackedFloat32Array = buffers[part] as PackedFloat32Array
	var base := inst_index * FLOATS_PER_INSTANCE
	if base + 15 >= buf.size():
		return
	var b := xf.basis
	var o := xf.origin
	buf[base + 0] = b.x.x; buf[base + 1] = b.y.x; buf[base + 2] = b.z.x; buf[base + 3] = o.x
	buf[base + 4] = b.x.y; buf[base + 5] = b.y.y; buf[base + 6] = b.z.y; buf[base + 7] = o.y
	buf[base + 8] = b.x.z; buf[base + 9] = b.y.z; buf[base + 10] = b.z.z; buf[base + 11] = o.z
	if tint.r >= 0.0:
		buf[base + 12] = tint.r
		buf[base + 13] = tint.g
		buf[base + 14] = tint.b
	buffers[part] = buf


# ------------------------------------------------------------------ debris pool

func _build_debris_pool() -> void:
	if _debris_holder != null and is_instance_valid(_debris_holder):
		_debris_holder.queue_free()
	_debris_holder = Node3D.new()
	_debris_holder.name = "FurnitureDebrisPool"
	add_child(_debris_holder)
	_pool.clear()
	_pool_until = PackedFloat32Array()
	for i in range(MAX_DEBRIS):
		var rb := RigidBody3D.new()
		rb.name = "Debris_%d" % i
		rb.collision_layer = PROP_LAYER
		rb.collision_mask = 1               # world
		rb.gravity_scale = 1.0
		rb.mass = 2.0
		rb.linear_damp = 1.4
		rb.angular_damp = 1.8
		rb.can_sleep = true
		rb.sleeping = true
		rb.freeze = true
		rb.visible = false
		var cs := CollisionShape3D.new()
		var bx := BoxShape3D.new()
		bx.size = Vector3(0.18, 0.12, 0.18)
		cs.shape = bx
		rb.add_child(cs)
		var mi := MeshInstance3D.new()
		mi.name = "DebrisMesh"
		var mesh := BoxMesh.new()
		mesh.size = Vector3(0.18, 0.12, 0.18)
		mi.mesh = mesh
		var mat := StandardMaterial3D.new()
		mat.albedo_color = Color(0.5, 0.4, 0.3)
		mat.roughness = 0.85
		mi.set_surface_override_material(0, mat)
		mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		mi.gi_mode = GeometryInstance3D.GI_MODE_DISABLED
		rb.add_child(mi)
		_debris_holder.add_child(rb)
		_pool.append(rb)
		_pool_until.append(0.0)


func _spawn_debris(item, dir: Vector3) -> void:
	var n := int(DEBRIS_COUNT.get(item.kind, 4))
	var base_col: Color = DEBRIS_COLOR.get(item.kind, Color(0.5, 0.4, 0.3))
	var col: Color = base_col.lerp(item.tint_color, 0.65) if item.tint_color != Color.WHITE else base_col
	var throw := dir
	if throw.length() < 0.001:
		throw = Vector3(_rng.randf_range(-1.0, 1.0), 0.6, _rng.randf_range(-1.0, 1.0))
	else:
		throw = throw.normalized()
	var mid: Vector3 = item.world_center + Vector3.UP * (item.obb_size.y * 0.35)
	for k in range(n):
		var rb: RigidBody3D = _pool[_next_pool_i]
		_pool_until[_next_pool_i] = _clock + DEBRIS_LIFE
		_next_pool_i = (_next_pool_i + 1) % _pool.size()
		# Size varies by kind: TV shards are thinner, wood legs are longer, cushions squarer.
		var shard_size := _shard_size(item.kind, k)
		_set_debris_mesh(rb, shard_size, col)
		rb.freeze = true
		rb.sleeping = true
		rb.visible = true
		var off := Vector3(
			_rng.randf_range(-0.4, 0.4),
			_rng.randf_range(0.02, 0.5),
			_rng.randf_range(-0.4, 0.4),
		) * clampf(item.obb_size.length() * 0.35, 0.2, 1.2)
		rb.global_transform = Transform3D(
			Basis.from_euler(Vector3(
				_rng.randf_range(-PI, PI),
				_rng.randf_range(-PI, PI),
				_rng.randf_range(-PI, PI),
			)),
			mid + off,
		)
		rb.freeze = false
		rb.sleeping = false
		var impulse := (throw + Vector3.UP * 0.4 + Vector3(
			_rng.randf_range(-0.6, 0.6),
			_rng.randf_range(0.0, 0.6),
			_rng.randf_range(-0.6, 0.6),
		)) * _rng.randf_range(1.1, 2.4)
		rb.linear_velocity = impulse
		rb.angular_velocity = Vector3(
			_rng.randf_range(-6.0, 6.0),
			_rng.randf_range(-6.0, 6.0),
			_rng.randf_range(-6.0, 6.0),
		)


func _shard_size(kind: String, k: int) -> Vector3:
	match kind:
		"tv":
			if k < 3:
				# Dark shattered glass shards: thin and wide
				return Vector3(
					_rng.randf_range(0.10, 0.22),
					0.010,
					_rng.randf_range(0.10, 0.22),
				)
			# Cracked plastic / wood casing
			return Vector3(
				_rng.randf_range(0.10, 0.22),
				_rng.randf_range(0.04, 0.10),
				_rng.randf_range(0.03, 0.09),
			)
		"appliance":
			return Vector3(
				_rng.randf_range(0.08, 0.18),
				_rng.randf_range(0.06, 0.12),
				_rng.randf_range(0.08, 0.18),
			)
		"lamp":
			if k < 2:
				# Bulb glass shards
				return Vector3(0.05, 0.010, 0.05)
			return Vector3(
				_rng.randf_range(0.04, 0.10),
				_rng.randf_range(0.06, 0.18),
				_rng.randf_range(0.04, 0.10),
			)
		"table", "cabinet":
			# Wooden planks / legs
			return Vector3(
				_rng.randf_range(0.04, 0.10),
				_rng.randf_range(0.04, 0.10),
				_rng.randf_range(0.18, 0.42),
			)
		"seat":
			if k % 2 == 0:
				# Cushion chunks
				return Vector3(
					_rng.randf_range(0.18, 0.30),
					_rng.randf_range(0.10, 0.18),
					_rng.randf_range(0.18, 0.30),
				)
			# Splintered frame sticks
			return Vector3(
				_rng.randf_range(0.04, 0.08),
				_rng.randf_range(0.04, 0.08),
				_rng.randf_range(0.18, 0.38),
			)
		"bed":
			return Vector3(
				_rng.randf_range(0.26, 0.42),
				_rng.randf_range(0.08, 0.14),
				_rng.randf_range(0.26, 0.42),
			)
		_:
			return Vector3(0.14, 0.10, 0.14)


func _set_debris_mesh(rb: RigidBody3D, size: Vector3, col: Color) -> void:
	var cs := rb.get_child(0) as CollisionShape3D
	var mi := rb.get_child(1) as MeshInstance3D
	if cs != null:
		var bx := cs.shape as BoxShape3D
		if bx != null:
			bx.size = size
	if mi != null:
		var mesh := mi.mesh as BoxMesh
		if mesh != null:
			mesh.size = size
		var mat := mi.get_surface_override_material(0) as StandardMaterial3D
		if mat == null:
			mat = StandardMaterial3D.new()
			mi.set_surface_override_material(0, mat)
		mat.albedo_color = col
		mat.metallic = 0.1 if col.r > 0.7 and col.g > 0.7 else 0.0


func _return_debris(rb: RigidBody3D) -> void:
	rb.freeze = true
	rb.sleeping = true
	rb.linear_velocity = Vector3.ZERO
	rb.angular_velocity = Vector3.ZERO
	rb.visible = false


# ------------------------------------------------------------------ spark pool (TV electric pop)

func _build_spark_pool() -> void:
	if _spark_holder != null and is_instance_valid(_spark_holder):
		_spark_holder.queue_free()
	_spark_holder = Node3D.new()
	_spark_holder.name = "FurnitureSparkPool"
	add_child(_spark_holder)
	_spark_pool.clear()
	_spark_expiry = PackedFloat32Array()
	for i in range(SPARK_POOL_SIZE):
		var l := OmniLight3D.new()
		l.name = "Spark_%d" % i
		l.light_color = Color(0.72, 0.84, 1.0)
		l.light_energy = 0.0
		l.omni_range = 6.5
		l.omni_attenuation = 1.6
		l.shadow_enabled = false
		l.visible = false
		_spark_holder.add_child(l)
		_spark_pool.append(l)
		_spark_expiry.append(0.0)


func _pop_spark(at: Vector3) -> void:
	if _spark_pool.is_empty():
		return
	var l: OmniLight3D = _spark_pool[_next_spark_i]
	_spark_expiry[_next_spark_i] = _clock + SPARK_DURATION
	_next_spark_i = (_next_spark_i + 1) % _spark_pool.size()
	l.global_position = at
	l.light_energy = 4.5
	l.visible = true


# ------------------------------------------------------------------ audio

func _build_sfx_pool() -> void:
	if _sfx_holder != null and is_instance_valid(_sfx_holder):
		_sfx_holder.queue_free()
	_sfx_holder = Node3D.new()
	_sfx_holder.name = "FurnitureSFXPool"
	add_child(_sfx_holder)
	_sfx_pool.clear()
	for i in range(SFX_POOL_SIZE):
		var p := AudioStreamPlayer3D.new()
		p.name = "FSFX_%d" % i
		p.unit_size = 6.0
		p.max_distance = 60.0
		p.attenuation_model = AudioStreamPlayer3D.ATTENUATION_INVERSE_DISTANCE
		_sfx_holder.add_child(p)
		_sfx_pool.append(p)


func _bake_sfx_samples() -> void:
	_sfx_streams.clear()
	_sfx_streams["tv_shatter"] = _bake_wav(_render_tv_shatter())
	_sfx_streams["glass_ceramic"] = _bake_wav(_render_glass_ceramic())
	_sfx_streams["wood_splinter"] = _bake_wav(_render_wood_splinter())
	_sfx_streams["metal_clatter"] = _bake_wav(_render_metal_clatter())
	_sfx_streams["thud_soft"] = _bake_wav(_render_thud_soft())


func _bake_wav(samples: PackedFloat32Array) -> AudioStreamWAV:
	var wav := AudioStreamWAV.new()
	wav.format = AudioStreamWAV.FORMAT_16_BITS
	wav.mix_rate = SAMPLE_RATE
	wav.stereo = false
	wav.loop_mode = AudioStreamWAV.LOOP_DISABLED
	var bytes := PackedByteArray()
	bytes.resize(samples.size() * 2)
	for i in range(samples.size()):
		var s := clampf(samples[i], -1.0, 1.0)
		var v := int(roundf(s * 32767.0))
		bytes[i * 2 + 0] = v & 0xFF
		bytes[i * 2 + 1] = (v >> 8) & 0xFF
	wav.data = bytes
	return wav


func _rng_noise(rng: RandomNumberGenerator) -> float:
	return rng.randf_range(-1.0, 1.0)


func _render_tv_shatter() -> PackedFloat32Array:
	# Short electrical pop + bright glass burst + shower of dry rings.
	var rng := RandomNumberGenerator.new()
	rng.seed = 991
	var dur := 0.82
	var n := int(dur * SAMPLE_RATE)
	var out := PackedFloat32Array()
	out.resize(n)
	# Electrical crack envelope (first 40 ms)
	for i in range(n):
		var t := float(i) / SAMPLE_RATE
		var s := 0.0
		# Initial zap
		if t < 0.04:
			var env := exp(-t * 90.0)
			s += env * (0.7 * sin(TAU * 1800.0 * t) + 0.5 * _rng_noise(rng))
		# Bright shattered-glass burst
		if t < 0.20:
			var env2 := exp(-t * 14.0)
			s += env2 * 0.85 * _rng_noise(rng)
		# Shower of ringing shards falling
		if t > 0.05 and t < 0.78:
			var env3 := exp(-(t - 0.05) * 3.8)
			s += env3 * 0.45 * _rng_noise(rng) * (0.5 + 0.5 * sin(TAU * 3200.0 * t))
		out[i] = clampf(s, -1.0, 1.0)
	return out


func _render_glass_ceramic() -> PackedFloat32Array:
	var rng := RandomNumberGenerator.new()
	rng.seed = 317
	var dur := 0.70
	var n := int(dur * SAMPLE_RATE)
	var out := PackedFloat32Array()
	out.resize(n)
	for i in range(n):
		var t := float(i) / SAMPLE_RATE
		var s := 0.0
		if t < 0.18:
			var env := exp(-t * 12.0)
			s += env * 0.9 * _rng_noise(rng)
		if t < 0.6:
			var env2 := exp(-t * 4.0)
			s += env2 * 0.4 * _rng_noise(rng) * sin(TAU * (2400.0 + 600.0 * sin(t * 20.0)) * t)
		out[i] = clampf(s, -1.0, 1.0)
	return out


func _render_wood_splinter() -> PackedFloat32Array:
	var rng := RandomNumberGenerator.new()
	rng.seed = 131
	var dur := 0.60
	var n := int(dur * SAMPLE_RATE)
	var out := PackedFloat32Array()
	out.resize(n)
	# Hard click + resonant board cracks + short tail
	for i in range(n):
		var t := float(i) / SAMPLE_RATE
		var s := 0.0
		if t < 0.008:
			s += 0.95 * _rng_noise(rng)
		if t < 0.14:
			var env := exp(-t * 20.0)
			s += env * (0.6 * sin(TAU * 220.0 * t) + 0.35 * sin(TAU * 420.0 * t))
		if t < 0.5:
			var env2 := exp(-t * 6.5)
			s += env2 * 0.35 * _rng_noise(rng)
		out[i] = clampf(s, -1.0, 1.0)
	return out


func _render_metal_clatter() -> PackedFloat32Array:
	var rng := RandomNumberGenerator.new()
	rng.seed = 449
	var dur := 0.68
	var n := int(dur * SAMPLE_RATE)
	var out := PackedFloat32Array()
	out.resize(n)
	var hits: PackedFloat32Array = PackedFloat32Array()
	for k in range(7):
		hits.append(rng.randf_range(0.0, 0.55))
	for i in range(n):
		var t := float(i) / SAMPLE_RATE
		var s := 0.0
		for h in hits:
			var dt := t - h
			if dt > 0.0 and dt < 0.14:
				var env := exp(-dt * 36.0)
				s += env * (0.65 * sin(TAU * (1800.0 + 420.0 * sin(dt * 160.0)) * dt) + 0.25 * _rng_noise(rng))
		out[i] = clampf(s, -1.0, 1.0)
	return out


func _render_thud_soft() -> PackedFloat32Array:
	var rng := RandomNumberGenerator.new()
	rng.seed = 73
	var dur := 0.50
	var n := int(dur * SAMPLE_RATE)
	var out := PackedFloat32Array()
	out.resize(n)
	for i in range(n):
		var t := float(i) / SAMPLE_RATE
		var s := 0.0
		if t < 0.20:
			var env := exp(-t * 16.0)
			s += env * (0.9 * sin(TAU * 92.0 * t) + 0.35 * _rng_noise(rng))
		out[i] = clampf(s, -1.0, 1.0)
	return out


func _play_sfx(nm: String, at: Vector3, volume_db: float = -2.0) -> void:
	if not _sfx_streams.has(nm) or _sfx_pool.is_empty():
		return
	var p: AudioStreamPlayer3D = _sfx_pool[_next_sfx_i]
	_next_sfx_i = (_next_sfx_i + 1) % _sfx_pool.size()
	p.stop()
	p.stream = _sfx_streams[nm]
	p.volume_db = volume_db
	p.pitch_scale = 0.9 + _rng.randf_range(0.0, 0.25)
	p.global_position = at
	p.play()


func _emit_kind_effect(item, dir: Vector3) -> void:
	var sfx := String(SFX_BY_KIND.get(item.kind, "wood_splinter"))
	_play_sfx(sfx, item.world_center, -2.0)
	if item.kind == "tv":
		_pop_spark(item.world_center + Vector3(0.0, item.obb_size.y * 0.3, 0.0))
		_play_sfx("glass_ceramic", item.world_center, -6.0)
	elif item.kind == "lamp":
		_pop_spark(item.world_center + Vector3(0.0, item.obb_size.y * 0.5, 0.0))
	# Outbound audio-manager broadcast so main.gd / HUD haptic layer can react.
	if _audio_mgr != null and is_instance_valid(_audio_mgr) and _audio_mgr.has_method("on_furniture_destroyed"):
		_audio_mgr.call("on_furniture_destroyed", item.kind, item.part, item.world_center)


# ------------------------------------------------------------------ interior fuel-load pyrolysis & 150 GPM hose knockback

func _build_pyro_fire_fx_pool() -> void:
	if _fire_fx_mmi != null and is_instance_valid(_fire_fx_mmi):
		_fire_fx_mmi.queue_free()
	var sh := Shader.new()
	sh.code = PYRO_FX_SHADER_CODE
	_fire_fx_mat = ShaderMaterial.new()
	_fire_fx_mat.shader = sh
	_fire_fx_mat.set_shader_parameter("clock", 0.0)
	var quad := QuadMesh.new()
	quad.size = Vector2(1.0, 1.0)
	quad.center_offset = Vector3(0.0, 0.5, 0.0)
	var mm := MultiMesh.new()
	mm.transform_format = MultiMesh.TRANSFORM_3D
	mm.use_custom_data = true
	mm.mesh = quad
	mm.instance_count = MAX_FIRE_FX_SLOTS
	mm.visible_instance_count = 0
	_fire_fx_mmi = MultiMeshInstance3D.new()
	_fire_fx_mmi.name = "FurniturePyroFireFX"
	_fire_fx_mmi.multimesh = mm
	_fire_fx_mmi.material_override = _fire_fx_mat
	_fire_fx_mmi.layers = VFX_RENDER_LAYER
	_fire_fx_mmi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	_fire_fx_mmi.gi_mode = GeometryInstance3D.GI_MODE_DISABLED
	_fire_fx_mmi.visibility_range_end = FIRE_FX_VIS_END_M
	_fire_fx_mmi.visibility_range_end_margin = 5.0
	_fire_fx_mmi.visible = false
	add_child(_fire_fx_mmi)


func _find_sibling_links() -> void:
	_links_scanned = true
	var host := get_parent()
	if host == null:
		return
	for n in host.get_children():
		if _fire_engine == null and n.has_method("get_active_compartment_info") and n.has_method("get_vvdc_state"):
			_fire_engine = n
		elif _player_ref == null and n is PlayerController:
			_player_ref = n as Node3D
		elif _pump_panel == null and n.has_method("get_discharge_psi"):
			_pump_panel = n
		elif _hose_system == null and n.has_method("get_held_line_discharge_id"):
			_hose_system = n


## Models radiant pyrolysis and piloted ignition of interior upholstered polyurethane sofas/chairs
## vs solid wood tables under high ceiling-layer heat flux (> 20 kW/m2).
func apply_ceiling_heat_flux(
	origin: Vector3,
	flux_kwm2: float,
	upper_temp_c: float = 550.0,
	radius_m: float = 8.5,
	dt: float = 0.1
) -> Dictionary:
	var out := {
		"exposed": 0, "pyrolyzing": 0, "ignited_now": 0, "burning": 0,
		"pu_ignited": 0, "wood_ignited": 0, "total_hrr_kw": 0.0,
	}
	if _items.is_empty() or dt <= 0.0 or (flux_kwm2 <= 0.5 and upper_temp_c <= 80.0):
		return out
	var ck := _cell_key(origin)
	var r_cells := int(ceilf(radius_m / CELL_M)) + 1
	var r2 := radius_m * radius_m
	for cx in range(-r_cells, r_cells + 1):
		for cz in range(-r_cells, r_cells + 1):
			var k := Vector2i(ck.x + cx, ck.y + cz)
			if not _cells.has(k):
				continue
			var arr: PackedInt32Array = _cells[k] as PackedInt32Array
			for idx in arr:
				var item: FurnitureItem = _items[idx]
				if item.broken or item.burnt_out:
					continue
				var dv: Vector3 = item.world_center - origin
				if absf(dv.y) > 3.2:
					continue
				var d2 := dv.x * dv.x + dv.z * dv.z
				if d2 > r2:
					continue
				var prof: Dictionary = FUEL_PROFILES.get(item.fuel_class, FUEL_PROFILES["solid_wood"])
				if not bool(prof["flammable"]):
					continue
				var falloff := 1.0 - 0.35 * clampf(sqrt(d2) / maxf(radius_m, 0.5), 0.0, 1.0)
				var local_flux := flux_kwm2 * falloff
				var ignited_this_step := _step_item_pyrolysis(item, prof, local_flux, upper_temp_c, dt)
				out["exposed"] = int(out["exposed"]) + 1
				if item.pyrolysis_01 > 0.05:
					out["pyrolyzing"] = int(out["pyrolyzing"]) + 1
				if ignited_this_step:
					out["ignited_now"] = int(out["ignited_now"]) + 1
				if item.ignited:
					out["burning"] = int(out["burning"]) + 1
					out["total_hrr_kw"] = float(out["total_hrr_kw"]) + float(prof["peak_hrr_kw"]) * item.fire_intensity
					if item.fuel_class in ["pu_foam", "pu_chair"]:
						out["pu_ignited"] = int(out["pu_ignited"]) + 1
					elif item.fuel_class == "solid_wood":
						out["wood_ignited"] = int(out["wood_ignited"]) + 1
	if int(out["exposed"]) > 0:
		_update_pyro_fire_fx()
	return out


func _step_item_pyrolysis(item: FurnitureItem, prof: Dictionary, incident_flux: float, upper_temp_c: float, dt: float) -> bool:
	var was_ignited: bool = item.ignited
	var crit_flux := float(prof["crit_flux_kwm2"])
	var pyro_c := float(prof["pyro_onset_c"])
	var ign_c := float(prof["ignition_c"])
	var krc := float(prof["thermal_inertia"])
	var burn_dur := maxf(float(prof["burn_duration_s"]), 10.0)

	item.last_flux_kwm2 = incident_flux
	item.wetness = maxf(0.0, item.wetness - dt * (0.04 + 0.008 * incident_flux))

	var t_k := item.surface_temp_c + 273.15
	var ta_k := AMBIENT_TEMP_C + 273.15
	var rerad_kw := STEFAN_BOLTZMANN_KW * maxf(t_k * t_k * t_k * t_k - ta_k * ta_k * ta_k * ta_k, 0.0)
	var conv_loss := 0.015 * maxf(item.surface_temp_c - AMBIENT_TEMP_C, 0.0)
	var conv_gain := 0.0045 * maxf(upper_temp_c - item.surface_temp_c, 0.0)
	# Self-flame feedback once ignited
	var self_flux := (24.0 if item.fuel_class in ["pu_foam", "pu_chair"] else 16.0) * item.fire_intensity
	var q_net := incident_flux + conv_gain + self_flux - rerad_kw - conv_loss

	if item.wetness > 0.05:
		# Evaporative cooling pins wet furniture near boiling point until dried
		item.surface_temp_c = move_toward(item.surface_temp_c, 88.0, (120.0 + 180.0 * item.wetness) * dt)
	else:
		var dt_rate := q_net / maxf(krc * 18.0, 0.25)
		item.surface_temp_c = clampf(item.surface_temp_c + dt_rate * dt, AMBIENT_TEMP_C, 920.0)

	# Sub-critical ceiling flux cannot push solid surfaces past piloted ignition threshold
	if not item.ignited and incident_flux < crit_flux and upper_temp_c < ign_c + 80.0:
		item.surface_temp_c = minf(item.surface_temp_c, ign_c - 12.0)

	var prev_pyro: float = item.pyrolysis_01
	item.pyrolysis_01 = clampf((item.surface_temp_c - pyro_c) / maxf(ign_c - pyro_c, 25.0), 0.0, 1.0) * (1.0 - item.wetness)
	if not item.pyro_emitted and item.pyrolysis_01 >= 0.25 and prev_pyro < 0.25:
		item.pyro_emitted = true
		furniture_pyrolysis_started.emit(item.part, item.fuel_class, item.world_center)

	# Radiant ignition gate: requires high ceiling flux (>= crit_flux & > 20 kW/m2 or direct flashover) and T >= T_ign
	var flux_sufficient := (incident_flux >= crit_flux and incident_flux >= RADIANT_IGNITION_FLUX_KWM2 * 0.92) or upper_temp_c >= 580.0
	if not item.ignited and item.wetness < 0.25 and flux_sufficient and item.surface_temp_c >= ign_c:
		item.ignited = true
		item.fire_intensity = 0.28 if item.fuel_class in ["pu_foam", "pu_chair"] else 0.16
		_total_ignitions += 1
		furniture_ignited.emit(item.part, item.fuel_class, item.world_center, float(prof["peak_hrr_kw"]))

	if item.ignited:
		if item.wetness > 0.20:
			item.fire_intensity = maxf(0.0, item.fire_intensity - dt * (0.85 + 1.4 * item.wetness))
			if item.fire_intensity <= 0.02:
				item.ignited = false
				item.fire_intensity = 0.0
		else:
			var grow_rate := 0.24 if item.fuel_class in ["pu_foam", "pu_chair"] else 0.095
			item.fire_intensity = minf(1.0, item.fire_intensity + dt * grow_rate)
			item.fuel_remaining = maxf(0.0, item.fuel_remaining - (dt / burn_dur) * (0.35 + 0.65 * item.fire_intensity))
			item.char_ratio = maxf(item.char_ratio, clampf(1.0 - item.fuel_remaining, 0.0, 1.0))
			if item.fuel_remaining <= 0.02:
				item.ignited = false
				item.burnt_out = true
				item.fire_intensity = 0.0
				item.char_ratio = 1.0
	elif item.pyrolysis_01 > 0.05:
		item.char_ratio = maxf(item.char_ratio, item.pyrolysis_01 * 0.28)

	if item.char_ratio > 0.04 and absf(item.char_ratio - item.last_tint_char) >= 0.06:
		_apply_item_char_tint(item)
	if (item.surface_temp_c > AMBIENT_TEMP_C + 5.0 or item.ignited or item.pyrolysis_01 > 0.02) and not (item in _thermal_items):
		_thermal_items.append(item)
	return (not was_ignited) and item.ignited


## Applies a crisp 150 GPM straight-stream hydraulic push on loose interior chairs, lamps,
## tabletop boxes, and light tables (clamped strictly inside room walls and above the floor)
## while simultaneously cooling/extinguishing heated or burning furniture!
func apply_hose_stream_knockback(
	origin: Vector3,
	dir: Vector3,
	dt: float,
	gpm: float = HOSE_DEFAULT_GPM,
	psi: float = HOSE_DEFAULT_PSI
) -> Dictionary:
	var out := {"hit": false, "pushed": 0, "cooled": 0, "extinguished": 0, "max_force_n": 0.0, "parts": [] as Array[String]}
	if _items.is_empty() or dt <= 0.0 or gpm <= 5.0 or psi < 8.0 or dir.length_squared() < 1e-6:
		return out
	var fwd := dir.normalized()
	var reach := clampf(HOSE_STREAM_REACH_M * sqrt(clampf(psi, 15.0, 220.0) / HOSE_DEFAULT_PSI), 5.0, 18.0)
	var mass_flow_kgs := gpm * GPM_TO_KGS
	var jet_speed_mps := clampf(sqrt(maxf(psi, 10.0)) * 2.95, 10.0, 42.0)
	var base_force_n := mass_flow_kgs * jet_speed_mps

	var mid := origin + fwd * (reach * 0.5)
	var search_r := reach * 0.5 + 1.8
	var ck := _cell_key(mid)
	var r_cells := int(ceilf(search_r / CELL_M)) + 1
	var seg_end := origin + fwd * reach

	for cx in range(-r_cells, r_cells + 1):
		for cz in range(-r_cells, r_cells + 1):
			var k := Vector2i(ck.x + cx, ck.y + cz)
			if not _cells.has(k):
				continue
			var arr: PackedInt32Array = _cells[k] as PackedInt32Array
			for idx in arr:
				var item: FurnitureItem = _items[idx]
				if item.broken:
					continue
				var q := Geometry3D.get_closest_point_to_segment(item.world_center, origin, seg_end)
				var along := (q - origin).dot(fwd)
				if along < 0.25 or along > reach:
					continue
				var rad_eff := HOSE_STREAM_CORE_R + item.horiz_radius * 0.65
				var perp := q.distance_to(item.world_center)
				if perp > rad_eff:
					continue
				var cover := clampf(1.0 - perp / maxf(rad_eff, 0.1), 0.0, 1.0)
				var dist_atten := clampf(1.0 - 0.35 * (along / reach), 0.45, 1.0)

				# 1. Cool & wet any heated or burning furniture struck by the stream
				if item.surface_temp_c > AMBIENT_TEMP_C + 2.0 or item.ignited or item.pyrolysis_01 > 0.01:
					var was_lit: bool = item.ignited
					item.wetness = clampf(item.wetness + dt * 2.2 * cover, 0.0, 1.0)
					item.surface_temp_c = maxf(AMBIENT_TEMP_C, item.surface_temp_c - dt * 360.0 * cover * dist_atten)
					item.pyrolysis_01 = maxf(0.0, item.pyrolysis_01 - dt * 2.5 * cover)
					if item.ignited:
						item.fire_intensity = maxf(0.0, item.fire_intensity - dt * 1.95 * cover)
						if item.fire_intensity <= 0.02:
							item.ignited = false
							item.fire_intensity = 0.0
							if was_lit:
								out["extinguished"] = int(out["extinguished"]) + 1
					out["cooled"] = int(out["cooled"]) + 1
					out["hit"] = true

				# 2. Hydraulic straight-stream knockback on loose chairs/lamps/boxes/light tables
				if not PUSHABLE_MASS_KG.has(item.part):
					continue
				var mass_kg := float(PUSHABLE_MASS_KG[item.part])
				var force_n := base_force_n * cover * dist_atten
				var static_fric_n := FLOOR_FRICTION_MU * 1.12 * mass_kg * 9.81
				if force_n <= static_fric_n:
					continue
				var horiz_push := Vector3(fwd.x, 0.0, fwd.z)
				if horiz_push.length_squared() < 0.0001:
					continue
				horiz_push = horiz_push.normalized()
				var net_accel := (force_n - static_fric_n) / mass_kg
				var dv := horiz_push * (net_accel * dt)
				item.slide_vel += dv
				var spd := Vector2(item.slide_vel.x, item.slide_vel.z).length()
				if spd > MAX_SLIDE_SPEED_MPS:
					var sc_s := MAX_SLIDE_SPEED_MPS / spd
					item.slide_vel.x *= sc_s
					item.slide_vel.z *= sc_s

				# Off-center stream moment spins loose chairs/lamps naturally
				var lever := item.world_center - q
				var torque_y := (horiz_push.x * lever.z - horiz_push.z * lever.x)
				item.slide_yaw_vel = clampf(item.slide_yaw_vel + torque_y * (force_n / maxf(mass_kg * 3.2, 4.0)) * dt, -6.5, 6.5)

				# Slender vertical pieces (lamps, chairs, stools) lean slightly under the jet
				if item.part in ["FloorLamps", "TableLamps", "Chairs", "Stools"]:
					var lean_axis := Vector3.UP.cross(horiz_push)
					if lean_axis.length_squared() > 0.001:
						item.tilt_axis = lean_axis.normalized()
						var max_tilt := 0.42 if item.part in ["FloorLamps", "TableLamps"] else 0.24
						item.tilt_rad = clampf(item.tilt_rad + dt * 1.65 * cover, 0.0, max_tilt)

				var from_pos: Vector3 = item.world_center
				if not (item in _sliding_items):
					_sliding_items.append(item)
				# Apply immediate sub-step displacement so single-frame calls produce crisp verified displacement
				_step_sliding_item(item, minf(dt, 0.05))
				item.moved_by_hose = true
				_total_hose_pushes += 1
				out["hit"] = true
				out["pushed"] = int(out["pushed"]) + 1
				out["max_force_n"] = maxf(float(out["max_force_n"]), force_n)
				(out["parts"] as Array[String]).append(item.part)
				if _clock - item.last_scrape_at > 0.35:
					item.last_scrape_at = _clock
					var sfx_nm := "glass_ceramic" if item.kind == "lamp" else ("metal_clatter" if item.kind == "appliance" else "thud_soft")
					_play_sfx(sfx_nm, item.world_center, -8.0)
				furniture_pushed_by_hose.emit(item.part, from_pos, item.world_center, force_n)
	return out


func cool_furniture_with_water(
	origin: Vector3,
	dir: Vector3,
	dt: float,
	gpm: float = HOSE_DEFAULT_GPM,
	psi: float = HOSE_DEFAULT_PSI
) -> Dictionary:
	return apply_hose_stream_knockback(origin, dir, dt, gpm, psi)


func _step_sliding_item(item: FurnitureItem, dt: float) -> bool:
	if item.broken:
		return false
	if not item.paired_resolved:
		_resolve_paired_entries(item)
	var old_xf: Transform3D = item.current_xf
	var old_origin := old_xf.origin
	var old_center := item.world_center
	var step_xz := Vector3(item.slide_vel.x * dt, 0.0, item.slide_vel.z * dt)
	var cand_origin := old_origin + step_xz

	# Tabletop items pushed off their supporting counter/table drop cleanly onto room floor_y (never below floor!)
	var moved_from_orig := Vector2(cand_origin.x - item.original_xf.origin.x, cand_origin.z - item.original_xf.origin.z).length()
	if item.base_offset_y > 0.18 and moved_from_orig > 0.35:
		item.slide_vel.y = maxf(item.slide_vel.y - 9.81 * dt, -6.5)
		cand_origin.y = maxf(item.floor_y + FLOOR_CLAMP_EPS_M, cand_origin.y + item.slide_vel.y * dt)
		if cand_origin.y <= item.floor_y + FLOOR_CLAMP_EPS_M + 0.005:
			item.slide_vel.y = 0.0
	else:
		cand_origin.y = maxf(item.floor_y + FLOOR_CLAMP_EPS_M, old_origin.y)

	# Clamp strictly inside room exterior walls, interior partitions & Jolt wall colliders!
	var clamped := _clamp_to_room_bounds(item, old_origin, old_center, cand_origin)
	cand_origin = clamped["origin"] as Vector3
	if bool(clamped["hit_wall"]):
		var wn: Vector3 = clamped["wall_normal"] as Vector3
		var vn := item.slide_vel.dot(wn)
		if vn < 0.0:
			item.slide_vel -= wn * (vn * 1.12)
		item.slide_yaw_vel *= 0.45

	# Apply yaw spin & slight tip while keeping lowest mesh AABB corner >= floor_y!
	var cur_basis := old_xf.basis
	if absf(item.slide_yaw_vel) > 0.01:
		cur_basis = Basis(Vector3.UP, item.slide_yaw_vel * dt) * cur_basis
	var target_tilt := move_toward(item.tilt_rad, 0.0, dt * 1.1)
	var d_tilt := target_tilt - item.tilt_rad
	item.tilt_rad = target_tilt
	var visual_basis := cur_basis
	if absf(item.tilt_rad) > 0.005:
		visual_basis = Basis(item.tilt_axis, item.tilt_rad) * cur_basis
		# Lift base slightly so tilted corner never dips below floor_y
		var lift := sin(absf(item.tilt_rad)) * item.horiz_radius * 0.55
		cand_origin.y = maxf(cand_origin.y, item.floor_y + FLOOR_CLAMP_EPS_M + lift)
	elif absf(d_tilt) > 0.001 and item.base_offset_y <= 0.18:
		cand_origin.y = maxf(item.floor_y + FLOOR_CLAMP_EPS_M, item.original_xf.origin.y)

	var new_xf := Transform3D(visual_basis, cand_origin)
	var local_center := item.mesh_aabb.position + item.mesh_aabb.size * 0.5
	var new_center := new_xf * local_center

	# Kinetic floor friction deceleration
	var hvel := Vector2(item.slide_vel.x, item.slide_vel.z)
	var hspd := hvel.length()
	var decel := FLOOR_FRICTION_MU * 9.81 * dt
	if hspd <= decel:
		item.slide_vel.x = 0.0
		item.slide_vel.z = 0.0
	else:
		var keep := (hspd - decel) / hspd
		item.slide_vel.x *= keep
		item.slide_vel.z *= keep
	item.slide_yaw_vel = move_toward(item.slide_yaw_vel, 0.0, 9.0 * dt)

	var moved := cand_origin.distance_squared_to(old_origin) > 1e-6 or absf(item.slide_yaw_vel) > 0.02 or absf(item.tilt_rad) > 0.01
	if moved:
		_commit_item_transform(item, old_xf, new_xf, new_center)

	var still_moving := (
		Vector2(item.slide_vel.x, item.slide_vel.z).length() > 0.04
		or absf(item.slide_vel.y) > 0.04
		or absf(item.slide_yaw_vel) > 0.05
		or absf(item.tilt_rad) > 0.01
	)
	return still_moving


func _clamp_to_room_bounds(item: FurnitureItem, old_origin: Vector3, old_center: Vector3, cand_origin: Vector3) -> Dictionary:
	var out_origin := cand_origin
	var hit_wall := false
	var wall_normal := Vector3.ZERO
	var it: Object = item.interior_ref
	var pad := item.horiz_radius + WALL_CLAMP_MARGIN_M

	# 1. Clamp strictly inside DetailedBuildingInteriors.Interior.walk exterior wall rect
	var has_walk := false
	var frame := Transform3D.IDENTITY
	var inv_frame := Transform3D.IDENTITY
	var walk := Rect2()
	if it != null:
		var frame_v: Variant = it.get("frame")
		var walk_v: Variant = it.get("walk")
		if frame_v is Transform3D and walk_v is Rect2 and (walk_v as Rect2).has_area():
			frame = frame_v as Transform3D
			inv_frame = frame.affine_inverse()
			walk = walk_v as Rect2
			has_walk = true

	if has_walk:
		var loc := inv_frame * out_origin
		var min_x := walk.position.x + pad
		var max_x := walk.end.x - pad
		var min_z := walk.position.y + pad
		var max_z := walk.end.y - pad
		var old_loc := inv_frame * old_origin
		if min_x > max_x:
			loc.x = clampf(old_loc.x, walk.position.x + 0.05, walk.end.x - 0.05)
		else:
			if loc.x < min_x:
				loc.x = min_x
				hit_wall = true
				wall_normal = (frame.basis * Vector3.RIGHT).normalized()
			elif loc.x > max_x:
				loc.x = max_x
				hit_wall = true
				wall_normal = (frame.basis * Vector3.LEFT).normalized()
		if min_z > max_z:
			loc.z = clampf(old_loc.z, walk.position.y + 0.05, walk.end.y - 0.05)
		else:
			if loc.z < min_z:
				loc.z = min_z
				hit_wall = true
				wall_normal = (frame.basis * Vector3.BACK).normalized()
			elif loc.z > max_z:
				loc.z = max_z
				hit_wall = true
				wall_normal = (frame.basis * Vector3.FORWARD).normalized()
		out_origin = frame * loc

	# 2. Clamp against interior partition walls in Interior.solids (layer == 2)
	if it != null:
		var solids_v: Variant = it.get("solids")
		if typeof(solids_v) == TYPE_ARRAY:
			var item_mid_y := out_origin.y + item.obb_size.y * 0.5
			for s_var in (solids_v as Array):
				if typeof(s_var) != TYPE_DICTIONARY:
					continue
				var s: Dictionary = s_var
				if int(s.get("layer", 0)) != WALL_LAYER:
					continue
				var sxf: Transform3D = s.get("xf", Transform3D.IDENTITY) as Transform3D
				var ssz: Vector3 = s.get("size", Vector3.ZERO) as Vector3
				if absf(sxf.origin.y - item_mid_y) > ssz.y * 0.5 + item.obb_size.y * 0.5:
					continue
				var sinv := sxf.affine_inverse()
				var sloc := sinv * out_origin
				var hx := ssz.x * 0.5 + item.horiz_radius + 0.06
				var hz := ssz.z * 0.5 + item.horiz_radius + 0.06
				if absf(sloc.x) < hx and absf(sloc.z) < hz:
					var px := hx - absf(sloc.x)
					var pz := hz - absf(sloc.z)
					var local_n := Vector3.ZERO
					if px < pz:
						var sgn := 1.0 if sloc.x >= 0.0 else -1.0
						sloc.x = sgn * hx
						local_n = Vector3(sgn, 0.0, 0.0)
					else:
						var sgn := 1.0 if sloc.z >= 0.0 else -1.0
						sloc.z = sgn * hz
						local_n = Vector3(0.0, 0.0, sgn)
					var pushed_w := sxf * sloc
					out_origin.x = pushed_w.x
					out_origin.z = pushed_w.z
					hit_wall = true
					wall_normal = (sxf.basis * local_n).normalized()

	# 3. Backup horizontal raycast against live Jolt Layer-2 walls inside SceneTree
	if is_inside_tree():
		var delta_xz := Vector3(out_origin.x - old_origin.x, 0.0, out_origin.z - old_origin.z)
		var dlen := delta_xz.length()
		if dlen > 0.002:
			var mdir := delta_xz / dlen
			var ray_from := Vector3(old_center.x, maxf(old_center.y, item.floor_y + 0.35), old_center.z)
			var ray_to := ray_from + mdir * (dlen + item.horiz_radius + 0.08)
			var q := PhysicsRayQueryParameters3D.create(ray_from, ray_to, WALL_LAYER)
			var hit := get_world_3d().direct_space_state.intersect_ray(q)
			if not hit.is_empty():
				var hp: Vector3 = hit["position"]
				var hn: Vector3 = hit["normal"]
				hn.y = 0.0
				if hn.length_squared() > 0.01:
					hn = hn.normalized()
				else:
					hn = -mdir
				var safe_center := hp + hn * (item.horiz_radius + 0.08)
				out_origin.x = old_origin.x + (safe_center.x - old_center.x)
				out_origin.z = old_origin.z + (safe_center.z - old_center.z)
				hit_wall = true
				wall_normal = hn

	# 4. Final guaranteed floor & exterior-wall clamp
	if has_walk:
		var floc := inv_frame * out_origin
		var fmin_x := walk.position.x + pad
		var fmax_x := walk.end.x - pad
		var fmin_z := walk.position.y + pad
		var fmax_z := walk.end.y - pad
		if fmin_x <= fmax_x:
			floc.x = clampf(floc.x, fmin_x, fmax_x)
		if fmin_z <= fmax_z:
			floc.z = clampf(floc.z, fmin_z, fmax_z)
		out_origin = frame * floc
	out_origin.y = maxf(out_origin.y, item.floor_y + FLOOR_CLAMP_EPS_M)
	return {"origin": out_origin, "hit_wall": hit_wall, "wall_normal": wall_normal}


func _resolve_paired_entries(item: FurnitureItem) -> void:
	item.paired_resolved = true
	item.paired_entries.clear()
	if item.paired.is_empty() or item.interior_ref == null:
		return
	var buffers_var: Variant = item.interior_ref.get("buffers")
	if typeof(buffers_var) != TYPE_DICTIONARY:
		return
	var buffers := buffers_var as Dictionary
	var inv_orig: Transform3D = item.original_xf.affine_inverse()
	for p_str in item.paired:
		var pname := String(p_str)
		if not buffers.has(pname):
			continue
		var eps := 0.24 if pname == "LampShades" else MATCH_EPS
		var eps_sq := eps * eps
		var buf: PackedFloat32Array = buffers[pname] as PackedFloat32Array
		@warning_ignore("integer_division")
		var n := buf.size() / FLOATS_PER_INSTANCE
		for inst in range(n):
			var base := inst * FLOATS_PER_INSTANCE
			var o := Vector3(buf[base + 3], buf[base + 7], buf[base + 11])
			if o.distance_squared_to(item.original_xf.origin) < eps_sq:
				var b := Basis(
					Vector3(buf[base + 0], buf[base + 4], buf[base + 8]),
					Vector3(buf[base + 1], buf[base + 5], buf[base + 9]),
					Vector3(buf[base + 2], buf[base + 6], buf[base + 10]),
				)
				var pxf := Transform3D(b, o)
				# [part_name, inst_idx, rel_xf, orig_xf, cur_xf]
				item.paired_entries.append([pname, inst, inv_orig * pxf, pxf, pxf])


func _commit_item_transform(item: FurnitureItem, old_xf: Transform3D, new_xf: Transform3D, new_center: Vector3) -> void:
	item.current_xf = new_xf
	item.world_center = new_center
	if item.body != null and is_instance_valid(item.body):
		item.body.global_transform = Transform3D(new_xf.basis.orthonormalized(), new_center)
	if item.interior_ref != null:
		var buffers_var: Variant = item.interior_ref.get("buffers")
		if typeof(buffers_var) == TYPE_DICTIONARY:
			var buffers := buffers_var as Dictionary
			_restore_buffer(buffers, item.part, item.inst_index, new_xf)
			for pe in item.paired_entries:
				var p_old: Transform3D = pe[4] as Transform3D
				var p_new: Transform3D = new_xf * (pe[2] as Transform3D)
				_restore_buffer(buffers, String(pe[0]), int(pe[1]), p_new)
				_update_live_mm_transform(String(pe[0]), p_old, p_new, -1)
				pe[4] = p_new
			item.interior_ref.set("buffers", buffers)
	item.mm_slot_cache = _update_live_mm_transform(item.part, old_xf, new_xf, item.mm_slot_cache)


func _update_live_mm_transform(
	part: String,
	old_xf: Transform3D,
	new_xf: Transform3D,
	slot_hint: int = -1,
	tint: Color = Color(-1.0, -1.0, -1.0)
) -> int:
	var mmi: MultiMeshInstance3D = _mm_nodes.get(part, null) as MultiMeshInstance3D
	if mmi == null or mmi.multimesh == null:
		return -1
	var mm := mmi.multimesh
	var count := mm.instance_count
	var target := old_xf.origin
	var eps_sq := 0.08 * 0.08
	if slot_hint >= 0 and slot_hint < count:
		var cur_t := mm.get_instance_transform(slot_hint)
		if cur_t.origin.distance_squared_to(target) < eps_sq:
			mm.set_instance_transform(slot_hint, new_xf)
			if tint.r >= 0.0 and mm.use_colors:
				mm.set_instance_color(slot_hint, tint)
			return slot_hint
	for i in range(count):
		var t := mm.get_instance_transform(i)
		if t.origin.distance_squared_to(target) < eps_sq:
			mm.set_instance_transform(i, new_xf)
			if tint.r >= 0.0 and mm.use_colors:
				mm.set_instance_color(i, tint)
			return i
	return -1


func _apply_item_char_tint(item: FurnitureItem) -> void:
	item.last_tint_char = item.char_ratio
	var scorch := Color(0.26, 0.16, 0.08)
	var charcoal := Color(0.06, 0.055, 0.05)
	var col: Color = item.tint_color.lerp(scorch, clampf(item.char_ratio * 2.0, 0.0, 1.0))
	col = col.lerp(charcoal, clampf((item.char_ratio - 0.35) / 0.65, 0.0, 1.0))
	if item.interior_ref != null:
		var buffers_var: Variant = item.interior_ref.get("buffers")
		if typeof(buffers_var) == TYPE_DICTIONARY:
			var buffers := buffers_var as Dictionary
			_restore_buffer(buffers, item.part, item.inst_index, item.current_xf, col)
			item.interior_ref.set("buffers", buffers)
	item.mm_slot_cache = _update_live_mm_transform(item.part, item.current_xf, item.current_xf, item.mm_slot_cache, col)


func _update_pyro_fire_fx() -> void:
	if _fire_fx_mmi == null or _fire_fx_mmi.multimesh == null:
		return
	var mm := _fire_fx_mmi.multimesh
	var n := 0
	for item in _thermal_items:
		if n >= MAX_FIRE_FX_SLOTS:
			break
		if item.broken or item.burnt_out:
			continue
		if not item.ignited and item.pyrolysis_01 < 0.15:
			continue
		var w := clampf(maxf(item.obb_size.x, item.obb_size.z) * 0.95, 0.42, 1.85)
		var h := (0.65 + 1.25 * item.fire_intensity) if item.ignited else (0.45 + 0.55 * item.pyrolysis_01)
		var base_pos: Vector3 = item.world_center + Vector3.UP * (item.obb_size.y * 0.35)
		mm.set_instance_transform(n, Transform3D(Basis.from_scale(Vector3(w, h, w)), base_pos))
		mm.set_instance_custom_data(n, Color(item.fire_intensity, item.pyrolysis_01, float(item.inst_index % 32) * 0.13, 1.0))
		n += 1
	_fire_fx_mmi.visible = n > 0
	mm.visible_instance_count = n
	if _fire_fx_mat != null and n > 0:
		_fire_fx_mat.set_shader_parameter("clock", _clock)


func _poll_live_fire_and_hose(delta: float) -> void:
	if not _links_scanned:
		_find_sibling_links()
	# 1. Live 150 GPM hose-stream hydraulic knockback whenever player sprays indoors
	if _player_ref != null and is_instance_valid(_player_ref) and bool(_player_ref.get("is_spraying_hose")):
		var line_id := ""
		if _hose_system != null and is_instance_valid(_hose_system) and _hose_system.has_method("get_held_line_discharge_id"):
			line_id = String(_hose_system.call("get_held_line_discharge_id"))
		var psi := 0.0
		if _pump_panel != null and is_instance_valid(_pump_panel) and not line_id.is_empty():
			psi = float(_pump_panel.call("get_discharge_psi", line_id))
		if psi >= 8.0:
			var cam := get_viewport().get_camera_3d() if is_inside_tree() else null
			var aim_dir := -cam.global_transform.basis.z.normalized() if cam != null else -_player_ref.global_transform.basis.z.normalized()
			var nozzle_pos := _player_ref.global_position + Vector3.UP * 1.25 + aim_dir * 0.45
			var gpm := HOSE_DEFAULT_GPM * sqrt(clampf(psi, 10.0, 220.0) / HOSE_DEFAULT_PSI)
			apply_hose_stream_knockback(nozzle_pos, aim_dir, delta, gpm, psi)

	# 2. Live ceiling-layer radiant heat flux coupling (~10 Hz, 0 cost when no structure fire is active!)
	_thermal_tick += delta
	if _thermal_tick < 0.10:
		return
	var step_dt := _thermal_tick
	_thermal_tick = 0.0
	if _fire_engine != null and is_instance_valid(_fire_engine):
		var info: Dictionary = _fire_engine.call("get_active_compartment_info")
		if bool(info.get("active", false)) and not bool(info.get("extinguished", false)):
			var vvdc: Dictionary = _fire_engine.call("get_vvdc_state")
			var floor_flux := float(vvdc.get("floor_flux_kw_m2", 0.0))
			var surf_flux := float(vvdc.get("surface_flux_kwm2", 0.0))
			var flux := maxf(floor_flux, surf_flux * 0.85)
			var upper_c := float(vvdc.get("temp_upper_c", AMBIENT_TEMP_C))
			if flux > 4.0 or upper_c > 160.0:
				var frame: Transform3D = info.get("frame", Transform3D.IDENTITY) as Transform3D
				var half_v: Vector2 = info.get("half", Vector2(4.0, 4.0)) as Vector2
				var comp_origin := Vector3(frame.origin.x, float(info.get("floor_y", frame.origin.y)) + 0.8, frame.origin.z)
				var comp_r := half_v.length() + 1.5
				apply_ceiling_heat_flux(comp_origin, flux, upper_c, comp_r, step_dt)

	# 3. Cool down / advance self-burning items outside active flux calls
	if not _thermal_items.is_empty():
		var kept: Array[FurnitureItem] = []
		for item in _thermal_items:
			if item.broken or item.burnt_out:
				continue
			if item.ignited or item.surface_temp_c > AMBIENT_TEMP_C + 2.0:
				if item.last_flux_kwm2 <= 0.1:
					var prof: Dictionary = FUEL_PROFILES.get(item.fuel_class, FUEL_PROFILES["solid_wood"])
					_step_item_pyrolysis(item, prof, 0.0, AMBIENT_TEMP_C, step_dt)
				item.last_flux_kwm2 = 0.0
				kept.append(item)
		_thermal_items = kept
	_update_pyro_fire_fx()


# ------------------------------------------------------------------ reset + tick

func reset_all() -> void:
	for item in _items:
		if item.broken or item.moved_by_hose or item.char_ratio > 0.0:
			_restore_visual(item)
		item.broken = false
		item.hits = 0
		item.surface_temp_c = AMBIENT_TEMP_C
		item.pyrolysis_01 = 0.0
		item.pyro_emitted = false
		item.ignited = false
		item.burnt_out = false
		item.fire_intensity = 0.0
		item.fuel_remaining = 1.0
		item.char_ratio = 0.0
		item.wetness = 0.0
		item.last_flux_kwm2 = 0.0
		item.last_tint_char = -1.0
		item.current_xf = item.original_xf
		var lc: Vector3 = item.mesh_aabb.position + item.mesh_aabb.size * 0.5
		item.world_center = item.original_xf * lc
		item.slide_vel = Vector3.ZERO
		item.slide_yaw_vel = 0.0
		item.tilt_rad = 0.0
		item.moved_by_hose = false
		item.paired_entries.clear()
		item.paired_resolved = false
		item.mm_slot_cache = -1
		if item.body != null and is_instance_valid(item.body):
			item.body.queue_free()
		item.body = null
		item.active = false
	_active_set.clear()
	_thermal_items.clear()
	_sliding_items.clear()
	_total_hose_pushes = 0
	_total_ignitions = 0
	if _fire_fx_mmi != null and is_instance_valid(_fire_fx_mmi):
		_fire_fx_mmi.visible = false
		if _fire_fx_mmi.multimesh != null:
			_fire_fx_mmi.multimesh.visible_instance_count = 0
	for rb in _pool:
		if is_instance_valid(rb):
			_return_debris(rb)
	for i in range(_spark_pool.size()):
		var l: OmniLight3D = _spark_pool[i]
		if is_instance_valid(l):
			l.visible = false
			l.light_energy = 0.0
		_spark_expiry[i] = 0.0
	if _last_actor.x != INF:
		update_around(_last_actor)


func _process(delta: float) -> void:
	_clock += delta
	# Spark fade
	for i in range(_spark_pool.size()):
		var l: OmniLight3D = _spark_pool[i]
		if not is_instance_valid(l) or not l.visible:
			continue
		var left := _spark_expiry[i] - _clock
		if left <= 0.0:
			l.visible = false
			l.light_energy = 0.0
		else:
			l.light_energy = clampf(left / SPARK_DURATION, 0.0, 1.0) * 4.5
	# Debris resleep once their life expires AND they have settled
	for i in range(_pool.size()):
		if _pool_until[i] <= 0.0:
			continue
		if _clock >= _pool_until[i]:
			var rb: RigidBody3D = _pool[i]
			if is_instance_valid(rb):
				_return_debris(rb)
			_pool_until[i] = 0.0
	# Step loose furniture sliding under 150 GPM hydraulic knockback
	if not _sliding_items.is_empty():
		var still_sliding: Array[FurnitureItem] = []
		for item in _sliding_items:
			if _step_sliding_item(item, minf(delta, 0.05)):
				still_sliding.append(item)
		_sliding_items = still_sliding
	# Live compartment ceiling-layer heat flux & hose-stream polling
	_poll_live_fire_and_hose(delta)


# ------------------------------------------------------------------ introspection (for main.gd HUD / debug)

func active_body_count() -> int:
	return _active_set.size()


func total_item_count() -> int:
	return _items.size()


func broken_count() -> int:
	var n := 0
	for item in _items:
		if item.broken:
			n += 1
	return n


func get_fuel_load_telemetry() -> Dictionary:
	var burning := 0
	var pyrolyzing := 0
	var pu_burning := 0
	var wood_burning := 0
	var total_hrr := 0.0
	for item in _thermal_items:
		if item.broken or item.burnt_out:
			continue
		if item.pyrolysis_01 > 0.05:
			pyrolyzing += 1
		if item.ignited:
			burning += 1
			var prof: Dictionary = FUEL_PROFILES.get(item.fuel_class, FUEL_PROFILES["solid_wood"])
			total_hrr += float(prof["peak_hrr_kw"]) * item.fire_intensity
			if item.fuel_class in ["pu_foam", "pu_chair"]:
				pu_burning += 1
			elif item.fuel_class == "solid_wood":
				wood_burning += 1
	return {
		"burning_count": burning,
		"pyrolyzing_count": pyrolyzing,
		"pu_burning": pu_burning,
		"wood_burning": wood_burning,
		"total_hrr_kw": total_hrr,
		"total_ignitions": _total_ignitions,
		"sliding_count": _sliding_items.size(),
		"total_hose_pushes": _total_hose_pushes,
	}


func get_burning_furniture_states() -> Array[Dictionary]:
	var out: Array[Dictionary] = []
	for item in _thermal_items:
		if item.broken:
			continue
		if not item.ignited and item.pyrolysis_01 < 0.05:
			continue
		out.append({
			"part": item.part,
			"kind": item.kind,
			"fuel_class": item.fuel_class,
			"pos": item.world_center,
			"surface_temp_c": item.surface_temp_c,
			"pyrolysis_01": item.pyrolysis_01,
			"ignited": item.ignited,
			"fire_intensity": item.fire_intensity,
			"fuel_remaining": item.fuel_remaining,
			"char_ratio": item.char_ratio,
		})
	return out
