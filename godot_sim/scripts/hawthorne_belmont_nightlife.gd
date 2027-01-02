class_name HawthorneBelmontNightlife
extends Node3D
## Night-city commercial corridors around Station 9: storefront neon + awnings, the Bagdad
## Theater marquee, sidewalk-patio Edison strings, painted PBOT cabinets, A-frame boards and the
## Station 9 address marquee.
##
## Usage:  var n := HawthorneBelmontNightlife.new(); add_child(n); n.setup(world_data, weather_ctrl)
##         (optionally pass the already-parsed sim_v4_instances.json dictionary to skip a re-read)
##
## Street positions come from wd.traffic_lanes, NOT from hand-typed numbers: SE Hawthorne is at
## Godot z ≈ -157 (north of the station), SE Belmont at z ≈ -645, SE Stark at z ≈ -960.
## Storefronts are mounted on the street-facing side of the real building footprints.
## All static geometry is batched into CHUNK_SIZE cells (one surface per material per cell).

const INSTANCES_PATH: String = "res://data/sim_v4_instances.json"
const CHUNK_SIZE: float = 80.0
# Render tiers: [node name suffix, visibility_range_end]. Ranges are measured to the middle of an 80 m cell.
const TIER_DETAIL: int = 0               # patio posts & wires, A-frame boards
const TIER_STREET: int = 1               # awnings, storefront signs, painted cabinets
const TIER_LANDMARK: int = 2             # Bagdad marquee, Station 9 address marquee & beacons
const TIERS: Array = [["_Detail", 115.0], ["", 190.0], ["_Landmark", 360.0]]
const EDISON_CULL: float = 115.0
const EDISON_NIGHT_MIN: float = 0.05     # below this night_factor the Edison bulbs are not drawn at all
const HERO_PAD_M: float = 1.5            # keeps plazas and stairs in front of the hero landmarks clear
const HERO_CELL_M: float = 64.0
const ENERGY_DAY: float = 0.65
const ENERGY_NIGHT: float = 4.2
const RAMP_INTERVAL: float = 0.5
const CHAVEZ_KEEPOUT: float = 14.0
const CURB_HALF: float = 6.15            # Hawthorne / Belmont curb offset from centerline
const CHAVEZ_CAB_OFFSET: float = 9.0     # Chavez half-width is 7.35
const SIDEWALK_LIFT: float = 0.18
const BULB_SPACING: float = 0.55
const PATIO_ZONES_PER_STREET: int = 7
const BAGDAD_X: float = -245.0           # South side of Hawthorne, just east of SE 37th Ave

# Footprints whose rotated bounding box overshoots the real street wall (L-shapes, recesses),
# measured against buildings_*_v4.glb: [face x, face z, inset metres]; a negative inset drops it.
const FACADE_FIXES: Array = [
	[-326.2, -167.5, 5.3], [-63.6, -144.0, 1.1], [59.6, -649.8, 3.2], [90.4, -671.9, 1.3],
	[178.3, -649.8, 3.6], [-69.0, -635.6, -1.0], [198.2, -166.3, -1.0],
]

const CORRIDORS: Array = [
	# [match, fallback centerline z, x min, x max]
	["Hawthorne", -156.5, -380.0, 220.0],
	["Belmont", -647.0, -400.0, 180.0],
]

# True centerlines (from data/osm_fma9.json) where wd.traffic_lanes is sparse or has holes.
# SE Chavez is NOT straight: it drifts from x = -36 at the station to -55 at Stark. [x, z] pairs.
const CHAVEZ_LINE: Array[Vector2] = [
	Vector2(-55.1, -991.5), Vector2(-55.0, -961.6), Vector2(-53.3, -882.0), Vector2(-49.0, -655.0),
	Vector2(-48.0, -608.0), Vector2(-45.6, -486.0), Vector2(-46.1, -357.0), Vector2(-45.9, -289.0),
	Vector2(-41.8, -217.0), Vector2(-38.7, -156.0), Vector2(-37.0, -120.0),
]
const BELMONT_GAP: Array[Vector2] = [
	Vector2(-123.2, -644.3), Vector2(-91.7, -644.2), Vector2(-76.2, -645.8), Vector2(-68.3, -648.2),
	Vector2(-57.2, -651.8), Vector2(-49.0, -654.6), Vector2(-37.4, -658.0), Vector2(-23.6, -659.2),
]

const NEON: Dictionary = {
	"amber":   Color(1.0, 0.62, 0.12),
	"ruby":    Color(1.0, 0.07, 0.12),
	"teal":    Color(0.05, 0.85, 0.90),
	"emerald": Color(0.08, 0.95, 0.42),
	"rose":    Color(1.0, 0.14, 0.55),
	"warm":    Color(1.0, 0.80, 0.45),
}

# Verified SE Belmont St businesses: name and address are in data/osm_parking_and_pois.json and in at least one
# independent web source (audited 2027-01-01). Facades without a match get no storefront, so never add a
# placeholder name. Hawthorne names come from HawthorneRealBusinesses.SHOPS (see _hawthorne_rows).
# [fascia sign, window sign ("" = none), neon color, window color, awning color, world x, side (-1 north, +1 south)]
const BELMONT_SHOPS: Array = [
	["WOLFSBANE TATTOO COLLECTIVE", "TATTOO", "ruby", "teal", Color(0.14, 0.14, 0.18), -308.0, 1.0],      # 3640
	["TRIPLE NICKEL PUB", "PUB", "amber", "ruby", Color(0.36, 0.20, 0.08), -290.0, 1.0],                  # 3646
	["NORTHWEST BATTERY SUPPLY", "BATTERIES", "amber", "warm", Color(0.10, 0.20, 0.40), -184.0, 1.0],     # 3750
	["NORAH", "VEGAN", "emerald", "warm", Color(0.10, 0.34, 0.24), -151.0, -1.0],                         # 3801
	["SILK & STONE", "SPA", "rose", "warm", Color(0.40, 0.16, 0.30), -142.0, -1.0],                       # 3807
]
const SHOP_X_SLACK: float = 2.5          # OSM points may sit this far outside their building's frontage
const MIN_BAY: float = 3.6

var stats: Dictionary = {}
var prop_points: PackedVector3Array = PackedVector3Array()   # cabinet, A-frame & patio-post bases
var include_hawthorne_storefronts: bool = false              # false: HawthorneRealBusinesses owns real Hawthorne shops (Bagdad marquee stays!)

var _wd: WorldData
var _wx: WeatherLightingController

var _lane_pts: Dictionary = {}            # street match -> Array[Vector2] sorted by x
var _rects: Array = []                    # building footprints: {c, u, v, hu, hv, top}
var _facades: Array = []                  # street-facing building fronts
var _bays: Array = []                     # one per verified shop: a copy of its facade with own pos/width + "shop"

# Batching: chunk key -> {"origin": Vector3, "surf": {tier: {Material: SurfaceTool}}, "bulbs": [], "chase": []}
var _chunks: Dictionary = {}
var _tier: int = TIER_STREET              # render tier that _surface() currently adds to
var _edison_nodes: Array[MultiMeshInstance3D] = []
var _text_cache: Dictionary = {}
var _paint_mat: StandardMaterial3D
var _chalk_mat: StandardMaterial3D
var _glow_mats: Array[StandardMaterial3D] = []
var _mat_cache: Dictionary = {}
var _chase_mat: ShaderMaterial
var _lights: Array[OmniLight3D] = []
var _light_peaks: Array[float] = []

var _tick: float = 0.0
var _last_ramp: float = -1.0

static var _hero_cells: Dictionary = {}   # Vector2i (HERO_CELL_M) -> Array[Rect2], padded; see hero_blocks()


func setup(wd: WorldData, wx: WeatherLightingController, instances_dict: Dictionary = {}) -> void:
	if wd == null or wx == null:
		push_warning("HawthorneBelmontNightlife: WorldData / WeatherLightingController missing")
		return
	if _wd != null:
		return   # Already built
	_wd = wd
	_wx = wx

	var inst := instances_dict
	if inst.is_empty():
		inst = _load_instances()

	_build_materials()
	_collect_lanes()
	_collect_footprints(inst)
	for key: String in ["facades", "awnings", "fascia_signs", "window_signs", "blade_signs",
			"patio_zones", "edison_bulbs", "marquee_bulbs", "cabinets", "aframes", "hero_skipped",
			"hawthorne_facades", "belmont_facades"]:
		stats[key] = 0

	_pick_facades()
	_assign_shops("Belmont", BELMONT_SHOPS)
	if include_hawthorne_storefronts:
		_assign_shops("Hawthorne", _hawthorne_rows())
	_tier = TIER_STREET
	_build_storefronts()
	_build_cabinets()
	_tier = TIER_DETAIL
	_build_patios()
	_build_aframes()
	_tier = TIER_LANDMARK
	_build_bagdad()
	_build_station9_marquee()
	_commit_chunks()
	_apply_ramp(true)

	print("  HawthorneBelmontNightlife: %d storefronts (%d Hawthorne, %d Belmont) | %d awnings, %d fascia + %d window + %d blade signs | %d patios, %d Edison bulbs, %d marquee bulbs | %d cabinets, %d A-frames | %d props kept off hero landmarks | %d chunks" % [
		stats["facades"], stats["hawthorne_facades"], stats["belmont_facades"], stats["awnings"],
		stats["fascia_signs"], stats["window_signs"], stats["blade_signs"], stats["patio_zones"],
		stats["edison_bulbs"], stats["marquee_bulbs"], stats["cabinets"], stats["aframes"],
		stats["hero_skipped"], _chunks.size()])


func _process(delta: float) -> void:
	_tick += delta
	if _tick < RAMP_INTERVAL:
		return
	_tick = 0.0
	_apply_ramp(false)


func _apply_ramp(force: bool) -> void:
	if not is_instance_valid(_wx):
		return
	var k := clampf(_wx.night_factor, 0.0, 1.0)
	if not force and absf(k - _last_ramp) < 0.005:
		return
	_last_ramp = k
	var energy := lerpf(ENERGY_DAY, ENERGY_NIGHT, k)
	for m in _glow_mats:
		m.emission_energy_multiplier = energy
	if _chase_mat:
		_chase_mat.set_shader_parameter("energy", energy)
	for i in range(_lights.size()):
		_lights[i].light_energy = _light_peaks[i] * k
		_lights[i].visible = k > 0.02
	for node in _edison_nodes:
		node.visible = k >= EDISON_NIGHT_MIN


# =============================================================================
# HERO LANDMARK KEEP-OUT (also used by BelmontDivisionLife & PortlandBinsAndDumpsters)
# =============================================================================

## True when `area` (world XZ) reaches into the footprint of any V16 hero landmark, grown by HERO_PAD_M.
## A zero-size Rect2 tests a point.
static func hero_blocks(area: Rect2) -> bool:
	if _hero_cells.is_empty():
		_index_heroes()
	for cx in range(floori(area.position.x / HERO_CELL_M), floori(area.end.x / HERO_CELL_M) + 1):
		for cz in range(floori(area.position.y / HERO_CELL_M), floori(area.end.y / HERO_CELL_M) + 1):
			for rect: Rect2 in _hero_cells.get(Vector2i(cx, cz), []):
				if rect.intersects(area):
					return true
	return false


## Square footprint of the given half size around `p`, for hero_blocks().
static func footprint(p: Vector2, half: float) -> Rect2:
	return Rect2(p, Vector2.ZERO).grow(half)


## Hashes every shell_cut / shell_cuts rect of the heroes whose GLB is on disk (the others keep their old building).
static func _index_heroes() -> void:
	for spec: Dictionary in PortlandV16HeroLandmarks.HERO_SPECS:
		if not ResourceLoader.exists(String(spec.get("glb", ""))):
			continue
		var cuts: Array = []
		cuts.append_array(spec.get("shell_cuts", []))
		if spec.has("shell_cut") and not cuts.has(spec["shell_cut"]):
			cuts.append(spec["shell_cut"])
		for cut: Rect2 in cuts:
			if cut.size.x <= 0.0 or cut.size.y <= 0.0:
				continue
			var rect := cut.grow(HERO_PAD_M)
			for cx in range(floori(rect.position.x / HERO_CELL_M), floori(rect.end.x / HERO_CELL_M) + 1):
				for cz in range(floori(rect.position.y / HERO_CELL_M), floori(rect.end.y / HERO_CELL_M) + 1):
					var key := Vector2i(cx, cz)
					if not _hero_cells.has(key):
						_hero_cells[key] = []
					(_hero_cells[key] as Array).append(rect)


# =============================================================================
# DATA
# =============================================================================

func _load_instances() -> Dictionary:
	var f := FileAccess.open(INSTANCES_PATH, FileAccess.READ)
	if f == null:
		push_warning("HawthorneBelmontNightlife: cannot open " + INSTANCES_PATH)
		return {}
	var parsed: Variant = JSON.parse_string(f.get_as_text())
	f.close()
	if parsed is Dictionary:
		return parsed
	return {}


func _collect_lanes() -> void:
	for spec: Array in CORRIDORS:
		var key: String = spec[0]
		var pts: Array[Vector2] = []
		for lane: Dictionary in _wd.traffic_lanes:
			if String(lane.get("name", "")).contains(key):
				for p: Array in lane.get("pts", []):
					pts.append(Vector2(float(p[0]), float(p[1])))
		if key == "Belmont":
			pts.append_array(BELMONT_GAP)
		pts.sort_custom(func(a: Vector2, b: Vector2) -> bool: return a.x < b.x)
		_lane_pts[key] = pts


func _center_z(street: String, x: float) -> float:
	var pts: Array = _lane_pts.get(street, [])
	if pts.is_empty():
		for spec: Array in CORRIDORS:
			if spec[0] == street:
				return spec[1]
		return 0.0
	var prev: Vector2 = pts[0]
	if x <= prev.x:
		return prev.y
	for i in range(1, pts.size()):
		var cur: Vector2 = pts[i]
		if x <= cur.x:
			return lerpf(prev.y, cur.y, (x - prev.x) / maxf(cur.x - prev.x, 0.001))
		prev = cur
	return prev.y


func _chavez_x_at(z: float) -> float:
	var prev := CHAVEZ_LINE[0]
	if z <= prev.y:
		return prev.x
	for i in range(1, CHAVEZ_LINE.size()):
		var cur := CHAVEZ_LINE[i]
		if z <= cur.y:
			return lerpf(prev.x, cur.x, (z - prev.y) / maxf(cur.y - prev.y, 0.001))
		prev = cur
	return _wd.chavez_x


func _collect_footprints(inst: Dictionary) -> void:
	# building_obbs: [gx, gz, lu, lv, yaw, y0, y1]; walkin_colliders: [..., y0, y_eave, y_peak]
	for key: String in ["building_obbs", "walkin_colliders"]:
		for b: Array in inst.get(key, []):
			var c := Vector2(float(b[0]), float(b[1]))
			if c.x < -480.0 or c.x > 320.0 or c.y < -1020.0 or c.y > -90.0:
				continue
			var yaw := float(b[4])
			_rects.append({
				"c": c,
				"u": Vector2(cos(yaw), -sin(yaw)),
				"v": Vector2(sin(yaw), cos(yaw)),
				"hu": float(b[2]) * 0.5,
				"hv": float(b[3]) * 0.5,
				"top": float(b[6]) - (0.9 if key == "building_obbs" else 0.0),   # OBB y1 includes roof rise
			})


func _inside_building(p: Vector2, margin: float = 0.0) -> bool:
	for r: Dictionary in _rects:
		var c: Vector2 = r["c"]
		var d := p - c
		if d.length_squared() > 3600.0:
			continue
		var u: Vector2 = r["u"]
		var v: Vector2 = r["v"]
		if absf(d.dot(u)) < float(r["hu"]) + margin and absf(d.dot(v)) < float(r["hv"]) + margin:
			return true
	return false


func _pick_facades() -> void:
	for spec: Array in CORRIDORS:
		var street: String = spec[0]
		var x_min: float = spec[2]
		var x_max: float = spec[3]
		for side: float in [-1.0, 1.0]:      # -1 = north side, +1 = south side
			var cands: Array = []
			for r: Dictionary in _rects:
				var c: Vector2 = r["c"]
				if c.x < x_min - 25.0 or c.x > x_max + 25.0:
					continue
				var toward := Vector2(0.0, -side)
				var u: Vector2 = r["u"]
				var v: Vector2 = r["v"]
				var n := Vector2.ZERO
				var half := 0.0
				var width := 0.0
				for face: Array in [[u, r["hu"], r["hv"]], [-u, r["hu"], r["hv"]], [v, r["hv"], r["hu"]], [-v, r["hv"], r["hu"]]]:
					var fn: Vector2 = face[0]
					if fn.dot(toward) > 0.92:
						n = fn
						half = float(face[1])
						width = float(face[2]) * 2.0
				if n == Vector2.ZERO or width < 4.5:
					continue
				var fc := c + n * half
				if fc.x < x_min or fc.x > x_max:
					continue
				var gap := (fc.y - _center_z(street, fc.x)) * side
				if gap < 6.8 or gap > 20.0:
					continue
				var half_w := minf(width, 10.0) * 0.5
				if absf(fc.x - _chavez_x_at(fc.y)) < CHAVEZ_KEEPOUT + half_w:
					continue
				if _inside_building(fc + n * 1.3):
					continue
				cands.append({"street": street, "side": side, "pos": fc, "n": n,
						"width": width, "gap": gap, "top": float(r["top"])})
			# Front-most building wins where frontages overlap along x
			cands.sort_custom(func(a: Dictionary, b: Dictionary) -> bool: return a["gap"] < b["gap"])
			var taken: Array = []
			for f: Dictionary in cands:
				var fp: Vector2 = f["pos"]
				var hw := minf(float(f["width"]), 10.0) * 0.5
				var lo := fp.x - hw
				var hi := fp.x + hw
				var clash := false
				for iv: Vector2 in taken:
					if minf(hi, iv.y) - maxf(lo, iv.x) > 0.6:
						clash = true
						break
				if clash:
					continue
				var g := _wd.sample_height(fp.x, fp.y)
				if float(f["top"]) - g < 2.3:
					continue
				taken.append(Vector2(lo, hi))
				var inset := _facade_inset(fp)
				if inset < 0.0:
					continue
				var fn2: Vector2 = f["n"]
				f["pos"] = fp - fn2 * inset
				f["gap"] = float(f["gap"]) + inset
				f["ground"] = g
				_facades.append(f)
	_facades.sort_custom(func(a: Dictionary, b: Dictionary) -> bool:
		var pa: Vector2 = a["pos"]
		var pb: Vector2 = b["pos"]
		return pa.x < pb.x)


func _facade_inset(face: Vector2) -> float:
	for fix: Array in FACADE_FIXES:
		if face.distance_to(Vector2(fix[0], fix[1])) < 0.6:
			return fix[2]
	return 0.0


func _bagdad_facade() -> Dictionary:
	if ResourceLoader.exists("res://assets_v4/v16_hero_bagdad_theater.glb"):
		return {}
	var best: Dictionary = {}
	var best_d := 40.0
	for f: Dictionary in _facades:
		if f["street"] != "Hawthorne" or float(f["side"]) < 0.0:
			continue
		var p: Vector2 = f["pos"]
		var d := absf(p.x - BAGDAD_X)
		if d < best_d:
			best_d = d
			best = f
	return best


# =============================================================================
# MATERIALS & BATCHING
# =============================================================================

func _build_materials() -> void:
	_paint_mat = StandardMaterial3D.new()
	_paint_mat.vertex_color_use_as_albedo = true
	_paint_mat.vertex_color_is_srgb = true
	_paint_mat.roughness = 0.78
	_paint_mat.cull_mode = BaseMaterial3D.CULL_DISABLED

	_chalk_mat = StandardMaterial3D.new()
	_chalk_mat.albedo_color = Color(0.92, 0.93, 0.88)
	_chalk_mat.roughness = 0.95

	var shader := Shader.new()
	shader.code = """
shader_type spatial;
render_mode cull_back;
uniform vec4 glow_color : source_color = vec4(1.0, 0.78, 0.36, 1.0);
uniform float energy = 0.65;
varying float v_index;
void vertex() {
	v_index = INSTANCE_CUSTOM.r;
}
void fragment() {
	float lit = step(fract((v_index - floor(TIME * 7.0)) / 3.0), 0.4);
	ALBEDO = glow_color.rgb * 0.45;
	EMISSION = glow_color.rgb * energy * mix(0.28, 1.0, lit);
	ROUGHNESS = 0.3;
}
"""
	_chase_mat = ShaderMaterial.new()
	_chase_mat.shader = shader


## Cached emissive material. `strength` darkens the emitter so large panels do not blow out.
func _glow(color_name: String, strength: float = 1.0) -> StandardMaterial3D:
	var key := "%s_%.2f" % [color_name, strength]
	if _mat_cache.has(key):
		return _mat_cache[key]
	var col: Color = NEON[color_name]
	var m := StandardMaterial3D.new()
	m.albedo_color = Color(col.r * 0.4 * strength, col.g * 0.4 * strength, col.b * 0.4 * strength)
	m.roughness = 0.35
	m.emission_enabled = true
	m.emission = Color(col.r * strength, col.g * strength, col.b * strength)
	m.emission_energy_multiplier = ENERGY_DAY
	_mat_cache[key] = m
	_glow_mats.append(m)
	return m


func _chunk(p: Vector3) -> Dictionary:
	var key := Vector2i(int(floor(p.x / CHUNK_SIZE)), int(floor(p.z / CHUNK_SIZE)))
	if not _chunks.has(key):
		_chunks[key] = {
			"origin": Vector3((key.x + 0.5) * CHUNK_SIZE, _wd.st9_z0, (key.y + 0.5) * CHUNK_SIZE),
			"surf": {},
			"bulbs": [],
			"chase": [],
		}
	return _chunks[key]


func _surface(chunk: Dictionary, mat: Material) -> SurfaceTool:
	var tiers: Dictionary = chunk["surf"]
	if not tiers.has(_tier):
		tiers[_tier] = {}
	var surf: Dictionary = tiers[_tier]
	if not surf.has(mat):
		var st := SurfaceTool.new()
		st.begin(Mesh.PRIMITIVE_TRIANGLES)
		surf[mat] = st
	return surf[mat]


## Painted quad; corners in viewer order top-left, top-right, bottom-right, bottom-left.
func _quad(tl: Vector3, tr: Vector3, br: Vector3, bl: Vector3, col: Color) -> void:
	var chunk := _chunk(tl)
	var origin: Vector3 = chunk["origin"]
	var st := _surface(chunk, _paint_mat)
	var n := (br - tl).cross(tr - bl).normalized()   # diagonals: survives tl == tr
	for v: Vector3 in [tl, tr, br, tl, br, bl]:
		st.set_color(col)
		st.set_normal(n)
		st.add_vertex(v - origin)


func _box(xf: Transform3D, size: Vector3, col: Color) -> void:
	var h := size * 0.5
	var faces: Array = [
		[Vector3(-h.x, h.y, h.z), Vector3(h.x, h.y, h.z), Vector3(h.x, -h.y, h.z), Vector3(-h.x, -h.y, h.z)],
		[Vector3(h.x, h.y, -h.z), Vector3(-h.x, h.y, -h.z), Vector3(-h.x, -h.y, -h.z), Vector3(h.x, -h.y, -h.z)],
		[Vector3(h.x, h.y, h.z), Vector3(h.x, h.y, -h.z), Vector3(h.x, -h.y, -h.z), Vector3(h.x, -h.y, h.z)],
		[Vector3(-h.x, h.y, -h.z), Vector3(-h.x, h.y, h.z), Vector3(-h.x, -h.y, h.z), Vector3(-h.x, -h.y, -h.z)],
		[Vector3(-h.x, h.y, -h.z), Vector3(h.x, h.y, -h.z), Vector3(h.x, h.y, h.z), Vector3(-h.x, h.y, h.z)],
		[Vector3(-h.x, -h.y, h.z), Vector3(h.x, -h.y, h.z), Vector3(h.x, -h.y, -h.z), Vector3(-h.x, -h.y, -h.z)],
	]
	for f: Array in faces:
		_quad(xf * (f[0] as Vector3), xf * (f[1] as Vector3), xf * (f[2] as Vector3), xf * (f[3] as Vector3), col)


func _glow_box(xf: Transform3D, size: Vector3, mat: StandardMaterial3D) -> void:
	var bm := BoxMesh.new()
	bm.size = size
	_append(bm, xf, mat)


func _append(mesh: Mesh, xf: Transform3D, mat: Material) -> void:
	var chunk := _chunk(xf.origin)
	var origin: Vector3 = chunk["origin"]
	var local := xf
	local.origin -= origin
	_surface(chunk, mat).append_from(mesh, 0, local)


## 3D lettering facing local +Z of `xf`, uniformly shrunk to fit max_w.
func _text(text: String, height: float, max_w: float, xf: Transform3D, mat: Material) -> void:
	var key := "%s|%.3f" % [text, height]
	if not _text_cache.has(key):
		var tm := TextMesh.new()
		tm.text = text
		tm.font_size = 48
		tm.pixel_size = height / 48.0
		tm.depth = 0.0   # front faces only: a quarter of the vertices
		tm.curve_step = 2.5
		tm.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
		tm.vertical_alignment = VERTICAL_ALIGNMENT_CENTER
		_text_cache[key] = tm
	var mesh: TextMesh = _text_cache[key]
	var w := mesh.get_aabb().size.x
	var s := minf(1.0, max_w / w) if w > 0.001 else 1.0
	_append(mesh, Transform3D(xf.basis * Basis.from_scale(Vector3(s, s, 1.0)), xf.origin), mat)


## Thin neon tube rectangle in the local XY plane of `xf`.
func _neon_frame(xf: Transform3D, w: float, h: float, mat: StandardMaterial3D) -> void:
	for dy: float in [-h * 0.5, h * 0.5]:
		_glow_box(xf * Transform3D(Basis(), Vector3(0.0, dy, 0.0)), Vector3(w, 0.028, 0.028), mat)
	for dx: float in [-w * 0.5, w * 0.5]:
		_glow_box(xf * Transform3D(Basis(), Vector3(dx, 0.0, 0.0)), Vector3(0.028, h, 0.028), mat)


func _chase_bulb(p: Vector3, index: int) -> void:
	(_chunk(p)["chase"] as Array).append([p, index])
	stats["marquee_bulbs"] += 1


func _chase_line(a: Vector3, b: Vector3, start: int, spacing: float = 0.24) -> int:
	var count := maxi(1, int(round(a.distance_to(b) / spacing)))
	for i in range(count):
		_chase_bulb(a.lerp(b, float(i) / float(count)), start + i)
	return start + count


func _commit_chunks() -> void:
	var edison := SphereMesh.new()
	edison.radius = 0.055
	edison.height = 0.13
	edison.radial_segments = 8
	edison.rings = 4
	edison.material = _edison_material()
	var marquee := SphereMesh.new()
	marquee.radius = 0.06
	marquee.height = 0.12
	marquee.radial_segments = 8
	marquee.rings = 4
	marquee.material = _chase_mat

	for key: Vector2i in _chunks:
		var chunk: Dictionary = _chunks[key]
		var origin: Vector3 = chunk["origin"]
		var tiers: Dictionary = chunk["surf"]
		for tier: int in tiers:
			var surf: Dictionary = tiers[tier]
			var mesh := ArrayMesh.new()
			for mat: Material in surf:
				var st: SurfaceTool = surf[mat]
				st.set_material(mat)
				st.commit(mesh)
			var mi := MeshInstance3D.new()
			mi.name = "Corridor_%d_%d%s" % [key.x, key.y, TIERS[tier][0]]
			mi.mesh = mesh
			mi.position = origin
			_configure(mi, TIERS[tier][1])
			add_child(mi)
		var bulbs := _add_multimesh("Edison_%d_%d" % [key.x, key.y], edison, origin, chunk["bulbs"], false, EDISON_CULL)
		if bulbs != null:
			_edison_nodes.append(bulbs)
		_add_multimesh("Chase_%d_%d" % [key.x, key.y], marquee, origin, chunk["chase"], true, TIERS[TIER_LANDMARK][1])
		tiers.clear()
	_text_cache.clear()


func _edison_material() -> StandardMaterial3D:
	var m := StandardMaterial3D.new()
	var col := Color(1.0, 0.78, 0.36)
	m.albedo_color = col
	m.roughness = 0.2
	m.emission_enabled = true
	m.emission = col
	m.emission_energy_multiplier = ENERGY_DAY
	_glow_mats.append(m)
	return m


func _add_multimesh(node_name: String, mesh: Mesh, origin: Vector3, items: Array, custom: bool, cull: float) -> MultiMeshInstance3D:
	if items.is_empty():
		return null
	var mm := MultiMesh.new()
	mm.transform_format = MultiMesh.TRANSFORM_3D
	mm.use_custom_data = custom
	mm.mesh = mesh
	mm.instance_count = items.size()
	for i in range(items.size()):
		var p: Vector3 = items[i][0] if custom else items[i]
		mm.set_instance_transform(i, Transform3D(Basis(), p - origin))
		if custom:
			mm.set_instance_custom_data(i, Color(float(items[i][1]), 0.0, 0.0, 0.0))
	var mmi := MultiMeshInstance3D.new()
	mmi.name = node_name
	mmi.multimesh = mm
	mmi.position = origin
	_configure(mmi, cull)
	add_child(mmi)
	return mmi


func _configure(gi: GeometryInstance3D, cull: float) -> void:
	gi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	gi.visibility_range_end = cull
	gi.visibility_range_end_margin = 12.0


func _add_light(pos: Vector3, col: Color, peak: float, radius: float) -> void:
	var l := OmniLight3D.new()
	l.position = pos
	l.light_color = col
	l.light_energy = 0.0
	l.omni_range = radius
	l.shadow_enabled = false
	l.distance_fade_enabled = true
	l.distance_fade_begin = 90.0
	l.distance_fade_length = 30.0
	add_child(l)
	_lights.append(l)
	_light_peaks.append(peak)


# =============================================================================
# STOREFRONTS
# =============================================================================

## Local frame on a facade: +X right (seen from the street), +Y up, +Z out of the wall.
func _facade_frame(f: Dictionary) -> Transform3D:
	var p: Vector2 = f["pos"]
	var n2: Vector2 = f["n"]
	var n := Vector3(n2.x, 0.0, n2.y).normalized()
	return Transform3D(Basis(Vector3.UP.cross(n), Vector3.UP, n), Vector3(p.x, float(f["ground"]), p.y))


## SHOPS-style rows for Hawthorne, taken from the verified list so the names live in one place.
func _hawthorne_rows() -> Array:
	var rows: Array = []
	var neons: Array = NEON.keys()
	for shop: Dictionary in HawthorneRealBusinesses.SHOPS:
		var n: Vector3 = shop["n"]
		var i := rows.size()
		rows.append([String(shop["name"]).replace("\n", " "), shop["neon"], neons[i % neons.size()],
				neons[(i + 2) % neons.size()], shop["board"], float(shop["x"]), -n.z])
	return rows


## Adds one bay per shop on the front it stands at. Fronts without a shop stay plain.
func _assign_shops(street: String, rows: Array) -> void:
	var by_front: Dictionary = {}            # _facades index -> Array of rows
	for shop: Array in rows:
		var best := -1
		var best_d := SHOP_X_SLACK
		for i in range(_facades.size()):
			var f: Dictionary = _facades[i]
			if f["street"] != street or float(f["side"]) != float(shop[6]):
				continue
			var d := maxf(0.0, absf((f["pos"] as Vector2).x - float(shop[5])) - float(f["width"]) * 0.5)
			if d < best_d:
				best_d = d
				best = i
		if best >= 0:
			if not by_front.has(best):
				by_front[best] = []
			by_front[best].append(shop)
	for i: int in by_front:
		var f: Dictionary = _facades[i]
		var fp: Vector2 = f["pos"]
		var n: Vector2 = f["n"]
		var t := Vector2(absf(n.y), -n.x * signf(n.y))      # along the wall, pointing east
		var half := float(f["width"]) * 0.5
		var shops: Array = by_front[i]
		shops.sort_custom(func(a: Array, b: Array) -> bool: return float(a[5]) < float(b[5]))
		var at: Array[float] = []
		for shop: Array in shops:
			at.append(clampf((float(shop[5]) - fp.x) / maxf(t.x, 0.1), -half, half))
		for k in range(shops.size()):
			var lo := -half if k == 0 else (at[k - 1] + at[k]) * 0.5
			var hi := half if k == shops.size() - 1 else (at[k] + at[k + 1]) * 0.5
			var w := minf(hi - lo, 9.0)
			if w < MIN_BAY:
				continue
			var bay := f.duplicate()
			bay["pos"] = fp + t * clampf(at[k], lo + w * 0.5, hi - w * 0.5)
			bay["width"] = w
			bay["shop"] = shops[k]
			bay["facade"] = i
			_bays.append(bay)


func _build_storefronts() -> void:
	var bagdad := _bagdad_facade()
	var shop_i := 0
	for f: Dictionary in _bays:
		if not bagdad.is_empty() and _facades[f["facade"]] == bagdad:
			continue      # the marquee is its sign
		if hero_blocks(footprint(f["pos"], 0.0)):
			stats["hero_skipped"] += 1
			continue      # the landmark brings its own storefront
		stats["facades"] += 1
		if f["street"] == "Hawthorne":
			stats["hawthorne_facades"] += 1
		else:
			stats["belmont_facades"] += 1
		var shop: Array = f["shop"]
		shop_i += 1
		var frame := _facade_frame(f)
		var w := clampf(float(f["width"]) - 0.6, 3.0, 8.5)
		var headroom: float = float(f["top"]) - float(f["ground"])

		var aw := minf(w, 6.2) * 0.5
		var wall := frame * Vector3(-aw, 0.0, 0.0)
		var awning := Rect2(wall.x, wall.z, 0.0, 0.0)
		for corner: Vector3 in [Vector3(aw, 0.0, 0.0), Vector3(-aw, 0.0, 1.15), Vector3(aw, 0.0, 1.15)]:
			var at := frame * corner
			awning = awning.expand(Vector2(at.x, at.z))
		if hero_blocks(awning):
			stats["hero_skipped"] += 1
		else:
			_build_awning(frame, aw * 2.0, shop[4])
		if shop[1] != "":
			_build_window_sign(frame * Transform3D(Basis(), Vector3(-w * 0.22, 1.78, 0.07)), shop[1], shop[3])
		if headroom >= 3.75:
			_build_fascia_sign(frame * Transform3D(Basis(), Vector3(0.0, minf(3.48, headroom - 0.3), 0.08)), shop[0], shop[2], minf(w - 0.4, 4.6))
		if shop[1] != "" and shop_i % 2 == 0 and w >= 4.5:
			_build_blade_sign(frame * Transform3D(Basis(), Vector3(w * 0.5 - 0.15, 3.55, 0.0)), shop[1], shop[2])


func _build_awning(frame: Transform3D, w: float, col: Color) -> void:
	var cream := Color(0.93, 0.88, 0.74)
	var stripes := maxi(5, int(round(w / 0.42)) | 1)
	var sw := w / float(stripes)
	for i in range(stripes):
		var x0 := -w * 0.5 + sw * i
		var x1 := x0 + sw
		var c := col if i % 2 == 0 else cream
		_quad(frame * Vector3(x0, 3.08, 0.04), frame * Vector3(x1, 3.08, 0.04),
				frame * Vector3(x1, 2.56, 1.15), frame * Vector3(x0, 2.56, 1.15), c)
		var drop := 2.34 if i % 2 == 0 else 2.40
		_quad(frame * Vector3(x0, 2.56, 1.15), frame * Vector3(x1, 2.56, 1.15),
				frame * Vector3(x1, drop, 1.15), frame * Vector3(x0, drop, 1.15), c)
	for sx: float in [-w * 0.5, w * 0.5]:
		_quad(frame * Vector3(sx, 3.08, 0.04), frame * Vector3(sx, 2.56, 1.15),
				frame * Vector3(sx, 2.50, 1.15), frame * Vector3(sx, 2.50, 0.04), col.darkened(0.2))
	stats["awnings"] += 1


func _build_fascia_sign(xf: Transform3D, label: String, color_name: String, w: float) -> void:
	_box(xf * Transform3D(Basis(), Vector3(0.0, 0.0, -0.03)), Vector3(w, 0.62, 0.06), Color(0.07, 0.06, 0.08))
	_text(label, 0.36, w - 0.34, xf * Transform3D(Basis(), Vector3(0.0, 0.0, 0.03)), _glow(color_name))
	_neon_frame(xf * Transform3D(Basis(), Vector3(0.0, 0.0, 0.02)), w - 0.12, 0.52, _glow(color_name, 0.6))
	stats["fascia_signs"] += 1


func _build_window_sign(xf: Transform3D, label: String, color_name: String) -> void:
	_box(xf * Transform3D(Basis(), Vector3(0.0, 0.0, -0.04)), Vector3(1.45, 0.56, 0.05), Color(0.05, 0.05, 0.07))
	_text(label, 0.27, 1.22, xf, _glow(color_name))
	_neon_frame(xf, 1.36, 0.47, _glow(color_name, 0.6))
	stats["window_signs"] += 1


func _build_blade_sign(xf: Transform3D, label: String, color_name: String) -> void:
	var dark := Color(0.06, 0.05, 0.07)
	_box(xf * Transform3D(Basis(), Vector3(0.0, 0.34, 0.55)), Vector3(0.05, 0.05, 1.1), dark)
	_box(xf * Transform3D(Basis(), Vector3(0.0, -0.04, 0.68)), Vector3(0.09, 0.66, 0.92), dark)
	for s: float in [-1.0, 1.0]:
		var face := xf * Transform3D(Basis(Vector3.UP, s * PI * 0.5), Vector3(s * 0.06, -0.04, 0.68))
		_text(label, 0.24, 0.76, face, _glow(color_name))
		_neon_frame(face, 0.86, 0.58, _glow(color_name, 0.6))
	stats["blade_signs"] += 1


func _build_bagdad() -> void:
	if ResourceLoader.exists("res://assets_v4/v16_hero_bagdad_theater.glb"):
		return
	var f := _bagdad_facade()
	if f.is_empty():
		push_warning("HawthorneBelmontNightlife: no facade found for the Bagdad marquee")
		return
	var frame := _facade_frame(f)
	var red := Color(0.40, 0.04, 0.06)
	var w := minf(float(f["width"]) - 1.0, 9.0)
	var d := 1.9
	var y0 := 3.15
	var y1 := 4.35

	# Canopy box, glowing cream reader boards on the front and both ends
	_box(frame * Transform3D(Basis(), Vector3(0.0, (y0 + y1) * 0.5, d * 0.5)), Vector3(w, y1 - y0, d), red)
	var front := frame * Transform3D(Basis(), Vector3(0.0, (y0 + y1) * 0.5, d + 0.02))
	_glow_box(front, Vector3(w - 0.35, y1 - y0 - 0.3, 0.02), _glow("warm", 0.14))
	_text("BAGDAD THEATER", 0.64, w - 0.8, front * Transform3D(Basis(), Vector3(0.0, 0.0, 0.035)), _glow("ruby"))
	for s: float in [-1.0, 1.0]:
		var end := frame * Transform3D(Basis(Vector3.UP, s * PI * 0.5), Vector3(s * (w * 0.5 + 0.02), (y0 + y1) * 0.5, d * 0.5))
		_glow_box(end, Vector3(d - 0.3, y1 - y0 - 0.3, 0.02), _glow("warm", 0.14))
		_text("BAGDAD", 0.42, d - 0.45, end * Transform3D(Basis(), Vector3(0.0, 0.0, 0.035)), _glow("ruby"))

	# Chase-border bulbs around top & bottom edges of the three faces
	var idx := 0
	for y: float in [y0 + 0.06, y1 - 0.06]:
		idx = _chase_line(frame * Vector3(-w * 0.5 - 0.05, y, 0.1), frame * Vector3(-w * 0.5 - 0.05, y, d + 0.07), idx)
		idx = _chase_line(frame * Vector3(-w * 0.5 - 0.05, y, d + 0.07), frame * Vector3(w * 0.5 + 0.05, y, d + 0.07), idx)
		idx = _chase_line(frame * Vector3(w * 0.5 + 0.05, y, d + 0.07), frame * Vector3(w * 0.5 + 0.05, y, 0.1), idx)
	# Under-canopy bulb rows
	for z: float in [0.6, 1.35]:
		idx = _chase_line(frame * Vector3(-w * 0.5 + 0.4, y0 - 0.05, z), frame * Vector3(w * 0.5 - 0.4, y0 - 0.05, z), idx, 0.5)

	# Vertical blade with stacked letters, readable up and down Hawthorne
	var blade_h := 4.6
	var by := y1 + 0.25 + blade_h * 0.5
	_box(frame * Transform3D(Basis(), Vector3(0.0, by, 0.95)), Vector3(0.24, blade_h, 1.15), red)
	_box(frame * Transform3D(Basis(), Vector3(0.0, y1 + 0.13, 0.95)), Vector3(0.1, 0.27, 0.1), Color(0.05, 0.05, 0.05))
	for s: float in [-1.0, 1.0]:
		var face := frame * Transform3D(Basis(Vector3.UP, s * PI * 0.5), Vector3(s * 0.14, by, 0.95))
		_text("B\nA\nG\nD\nA\nD", 0.50, 0.9, face, _glow("amber"))
		_neon_frame(face, 1.02, blade_h - 0.14, _glow("teal"))
		var bx := s * 0.16
		for z: float in [0.39, 1.51]:
			idx = _chase_line(frame * Vector3(bx, by - blade_h * 0.5, z), frame * Vector3(bx, by + blade_h * 0.5, z), idx)

	_add_light(frame * Vector3(0.0, y0 - 0.35, d * 0.7), Color(1.0, 0.76, 0.42), 2.6, 11.0)
	stats["bagdad_pos"] = frame.origin


# =============================================================================
# PATIO EDISON STRINGS
# =============================================================================

func _build_patios() -> void:
	var bagdad := _bagdad_facade()
	for spec: Array in CORRIDORS:
		var street: String = spec[0]
		var chosen: Array = []
		var pool: Array = _facades.filter(func(f: Dictionary) -> bool:
			return f["street"] == street and f != bagdad and float(f["gap"]) >= 8.2)
		var all_fronts := pool.size()
		pool = pool.filter(func(f: Dictionary) -> bool: return not hero_blocks(_patio_layout(f)["area"]))
		stats["hero_skipped"] += all_fronts - pool.size()
		# Spread patios out first, then relax the spacing until the quota is met
		for spacing: float in [55.0, 32.0, 16.0]:
			for f: Dictionary in pool:
				if chosen.size() >= PATIO_ZONES_PER_STREET:
					break
				if chosen.has(f):
					continue
				var p: Vector2 = f["pos"]
				var ok := true
				for o: Dictionary in chosen:
					var q: Vector2 = o["pos"]
					var min_dx := spacing if float(o["side"]) == float(f["side"]) else spacing * 0.35
					if absf(p.x - q.x) < min_dx:
						ok = false
						break
				if ok:
					chosen.append(f)
		for f: Dictionary in chosen:
			_build_patio(f)


## Where the patio in front of facade `f` stands: curb row, wall row (also as an offset from the centerline), XZ area.
func _patio_layout(f: Dictionary) -> Dictionary:
	var side: float = f["side"]
	var p: Vector2 = f["pos"]
	var length := clampf(float(f["width"]), 8.0, 13.0)
	var cz := _center_z(f["street"], p.x)
	var outer_z := cz + side * (CURB_HALF + 0.9)
	var inner_off := clampf(float(f["gap"]) - 0.12, CURB_HALF + 2.1, CURB_HALF + 4.8)
	var inner_z := cz + side * inner_off
	return {"length": length, "outer_z": outer_z, "inner_off": inner_off, "inner_z": inner_z,
			"area": Rect2(p.x - length * 0.5, minf(outer_z, inner_z), length, absf(inner_z - outer_z))}


func _build_patio(f: Dictionary) -> void:
	var p: Vector2 = f["pos"]
	var plan := _patio_layout(f)
	var length: float = plan["length"]
	var half := length * 0.5
	if absf(p.x - _chavez_x_at(p.y)) < CHAVEZ_KEEPOUT + half:
		return
	var outer_z: float = plan["outer_z"]
	var inner_off: float = plan["inner_off"]
	var inner_z: float = plan["inner_z"]
	var wire := Color(0.06, 0.055, 0.05)
	var bays := maxi(3, int(round(length / 2.6)))
	var step := length / float(bays)

	var zig: Array[Vector3] = []
	var outer_pts: Array[Vector3] = []
	var inner_pts: Array[Vector3] = []
	for i in range(bays + 1):
		var x := p.x - half + step * i
		var gi := _wd.sample_height(x, inner_z)
		var go := _wd.sample_height(x, outer_z)
		var a := Vector3(x, go + 3.25, outer_z)
		var b := Vector3(x, gi + 3.5, inner_z)
		zig.append(a if i % 2 == 0 else b)
		if i % 2 == 0:
			outer_pts.append(a)
		else:
			inner_pts.append(b)
	# Both rows of anchors need both ends (the zig-zag only reaches one of them per end)
	if bays % 2 == 1:
		outer_pts.append(Vector3(p.x + half, _wd.sample_height(p.x + half, outer_z) + 3.25, outer_z))
	else:
		inner_pts.append(Vector3(p.x + half, _wd.sample_height(p.x + half, inner_z) + 3.5, inner_z))
	inner_pts.push_front(Vector3(p.x - half, _wd.sample_height(p.x - half, inner_z) + 3.5, inner_z))

	for i in range(zig.size() - 1):
		_string_span(zig[i], zig[i + 1], wire)
	_string_span(outer_pts[0], outer_pts[outer_pts.size() - 1], wire)
	_string_span(inner_pts[0], inner_pts[inner_pts.size() - 1], wire)

	var posts: Array[Vector3] = outer_pts.duplicate()
	# Wall-side anchors need their own posts when the facade is set back behind the patio
	if float(f["gap"]) - inner_off > 0.5:
		posts.append_array(inner_pts)
	for q in posts:
		var g := _wd.sample_height(q.x, q.z)
		var h := q.y - g + 0.3
		prop_points.append(Vector3(q.x, g, q.z))
		_box(Transform3D(Basis(), Vector3(q.x, q.y - h * 0.5, q.z)), Vector3(0.06, h, 0.06), wire)
	stats["patio_zones"] += 1


func _string_span(a: Vector3, b: Vector3, col: Color) -> void:
	var length := a.distance_to(b)
	var sag := minf(0.32, length * 0.06)
	var segs := maxi(2, int(ceil(length / 0.6)))
	var side := (b - a).cross(Vector3.UP).normalized() * 0.006
	var up := Vector3(0.0, 0.006, 0.0)
	var prev := a
	for i in range(1, segs + 1):
		var t := float(i) / float(segs)
		var cur := a.lerp(b, t)
		cur.y -= 4.0 * sag * t * (1.0 - t)
		_quad(prev + up, cur + up, cur - up, prev - up, col)
		_quad(prev + side, cur + side, cur - side, prev - side, col)
		prev = cur
	var bulbs := maxi(1, int(floor(length / BULB_SPACING)))
	for i in range(bulbs):
		var t := (float(i) + 0.5) / float(bulbs)
		var p := a.lerp(b, t)
		p.y -= 4.0 * sag * t * (1.0 - t) + 0.085
		(_chunk(p)["bulbs"] as Array).append(p)
		_box(Transform3D(Basis(), p + Vector3(0.0, 0.068, 0.0)), Vector3(0.04, 0.05, 0.04), col)
		stats["edison_bulbs"] += 1


# =============================================================================
# PAINTED PBOT CABINETS & A-FRAME BOARDS
# =============================================================================

func _build_cabinets() -> void:
	var spots: Array = []   # [position xz, facing normal xz]
	# 12 on Chavez: four sidewalk corners at Hawthorne, Belmont and Stark
	for cross: float in [_center_z("Hawthorne", -39.0), _center_z("Belmont", -49.0), -960.5]:
		for sx: float in [-1.0, 1.0]:
			for sz: float in [-1.0, 1.0]:
				var z := cross + sz * 11.0
				spots.append([Vector2(_chavez_x_at(z) + sx * CHAVEZ_CAB_OFFSET, z), Vector2(-sx, 0.0)])
	# 6 each on Hawthorne and Belmont near residential cross streets
	var rows: Array = [
		["Hawthorne", [-404.0, -343.0, -259.0, -117.0, 71.0, 157.0]],
		["Belmont", [-446.0, -340.0, -270.0, -155.0, 74.0, 160.0]],
	]
	for row: Array in rows:
		var street: String = row[0]
		var xs: Array = row[1]
		for i in range(xs.size()):
			var x: float = xs[i]
			var side := -1.0 if i % 2 == 0 else 1.0
			spots.append([Vector2(x, _center_z(street, x) + side * (CURB_HALF + 0.85)), Vector2(0.0, -side)])

	for i in range(spots.size()):
		var p: Vector2 = spots[i][0]
		var n: Vector2 = spots[i][1]
		if hero_blocks(footprint(p, 0.5)):
			stats["hero_skipped"] += 1
			continue
		_build_cabinet(p, Vector3(n.x, 0.0, n.y), i)


func _build_cabinet(p: Vector2, n: Vector3, variant: int) -> void:
	var g := _wd.sample_height(p.x, p.y) + SIDEWALK_LIFT
	var frame := Transform3D(Basis(Vector3.UP.cross(n), Vector3.UP, n), Vector3(p.x, g, p.y))
	var skies: Array[Color] = [Color(0.10, 0.55, 0.78), Color(0.93, 0.45, 0.20), Color(0.36, 0.18, 0.55),
			Color(0.05, 0.50, 0.45), Color(0.80, 0.16, 0.36), Color(0.96, 0.72, 0.16)]
	var sky := skies[variant % skies.size()]
	var hill := skies[(variant + 3) % skies.size()].darkened(0.45)
	var sun := Color(1.0, 0.88, 0.30) if variant % 2 == 0 else Color(0.96, 0.30, 0.42)

	_box(frame * Transform3D(Basis(), Vector3(0.0, -0.08, 0.0)), Vector3(0.92, 0.28, 0.66), Color(0.56, 0.55, 0.52))
	_box(frame * Transform3D(Basis(), Vector3(0.0, 0.74, 0.0)), Vector3(0.76, 1.36, 0.50), sky)
	_box(frame * Transform3D(Basis(), Vector3(0.0, 1.45, 0.0)), Vector3(0.82, 0.07, 0.56), sky.darkened(0.4))

	# Mural on both broad faces: sun, Mt. Hood with snow cap, river bands, rose blooms
	for turn: float in [0.0, PI]:
		var face := frame * Transform3D(Basis(Vector3.UP, turn), Vector3.ZERO)
		var z := 0.253
		var sc := Vector3(-0.14 + 0.07 * (variant % 4), 1.14, z)
		for k in range(10):
			var a0 := TAU * k / 10.0
			var a1 := TAU * (k + 1) / 10.0
			_quad(face * sc, face * (sc + Vector3(cos(a1), sin(a1), 0.0) * 0.13),
					face * (sc + Vector3(cos(a0), sin(a0), 0.0) * 0.13), face * sc, sun)
		var peak := Vector3(0.10 - 0.06 * (variant % 3), 1.02, z + 0.002)
		_quad(face * peak, face * peak, face * Vector3(0.38, 0.44, z + 0.002), face * Vector3(-0.38, 0.44, z + 0.002), hill)
		var cap_l := peak.lerp(Vector3(-0.38, 0.44, z), 0.3) + Vector3(0.0, 0.0, 0.004)
		var cap_r := peak.lerp(Vector3(0.38, 0.44, z), 0.3) + Vector3(0.0, 0.0, 0.004)
		var tip := peak + Vector3(0.0, 0.0, 0.004)
		_quad(face * tip, face * tip, face * cap_r, face * cap_l, Color(0.95, 0.96, 0.98))
		for band in range(3):
			var y := 0.40 - 0.11 * band
			var c := Color(0.08, 0.32, 0.62).lightened(0.18 * band)
			_quad(face * Vector3(-0.38, y, z), face * Vector3(0.38, y + 0.04, z),
					face * Vector3(0.38, y - 0.05, z), face * Vector3(-0.38, y - 0.09, z), c)
		for rose in range(3):
			var rc := Vector3(-0.24 + 0.24 * rose, 0.15 + 0.03 * ((rose + variant) % 2), z + 0.006)
			for k in range(2):
				var r := 0.075 - 0.038 * k
				var lift := Vector3(0.0, 0.0, 0.002 * k)
				_quad(face * (rc + lift + Vector3(0.0, r, 0.0)), face * (rc + lift + Vector3(r, 0.0, 0.0)),
						face * (rc + lift + Vector3(0.0, -r, 0.0)), face * (rc + lift + Vector3(-r, 0.0, 0.0)),
						Color(0.86, 0.10, 0.26) if k == 0 else Color(1.0, 0.55, 0.66))
	prop_points.append(frame.origin)
	stats["cabinets"] += 1


## One sidewalk board per shop, carrying that shop's own name.
func _build_aframes() -> void:
	for i in range(_bays.size()):
		var f: Dictionary = _bays[i]
		var x := (f["pos"] as Vector2).x + (1.7 if i % 2 == 0 else -1.7)
		var z := _center_z(f["street"], x) + float(f["side"]) * (CURB_HALF + 1.75)
		if hero_blocks(footprint(Vector2(x, z), 0.45)):
			stats["hero_skipped"] += 1
			continue
		_build_aframe(Vector2(x, z), i, String(f["shop"][0]).replace(" ", "\n"))


func _build_aframe(p: Vector2, variant: int, label: String) -> void:
	var g := _wd.sample_height(p.x, p.y) + SIDEWALK_LIFT
	var wood := Color(0.55, 0.36, 0.19)
	var slate := Color(0.09, 0.12, 0.11)
	# Boards face up & down the sidewalk (±X) with a slight per-sign yaw wobble
	var yaw := PI * 0.5 + 0.22 * sin(float(variant) * 2.3)
	var base := Transform3D(Basis(Vector3.UP, yaw), Vector3(p.x, g, p.y))
	var lean := 0.24
	for turn: float in [0.0, PI]:
		var board := base * Transform3D(Basis(Vector3.UP, turn), Vector3.ZERO) \
				* Transform3D(Basis(Vector3.RIGHT, -lean), Vector3(0.0, 0.47, 0.125))
		_box(board, Vector3(0.62, 0.95, 0.035), wood)
		_box(board * Transform3D(Basis(), Vector3(0.0, 0.03, 0.022)), Vector3(0.50, 0.72, 0.008), slate)
		_text(label, 0.10, 0.46,
				board * Transform3D(Basis(), Vector3(0.0, 0.06, 0.042)), _chalk_mat)
	prop_points.append(base.origin)
	stats["aframes"] += 1


# =============================================================================
# STATION 9 ADDRESS MARQUEE & EMERGENCY BEACONS
# =============================================================================

func _build_station9_marquee() -> void:
	var z0 := _wd.st9_z0
	# Office-wing west facade is x = -25.48; faces SE Chavez (-X). Sits between window heads and belly band.
	var face := Transform3D(Basis(Vector3.UP, -PI * 0.5), Vector3(-25.56, z0 + 3.69, 4.2))
	_box(face * Transform3D(Basis(), Vector3(0.0, 0.0, -0.03)), Vector3(4.3, 0.46, 0.06), Color(0.16, 0.11, 0.05))
	_neon_frame(face * Transform3D(Basis(), Vector3(0.0, 0.0, 0.012)), 4.2, 0.40, _glow("amber", 0.6))
	_text("STATION 9 — ENGINE 9", 0.27, 3.95, face * Transform3D(Basis(), Vector3(0.0, 0.0, 0.02)), _glow("warm", 0.6))

	# Red-over-white beacons at both ends of the Chavez frontage
	for bz: float in [8.15, -0.82]:
		var at := Vector3(-25.62, z0 + 3.62, bz)
		_box(Transform3D(Basis(), at), Vector3(0.14, 0.06, 0.22), Color(0.1, 0.1, 0.1))
		_glow_box(Transform3D(Basis(), at + Vector3(-0.02, 0.13, 0.0)), Vector3(0.14, 0.18, 0.18), _glow("ruby"))
		_glow_box(Transform3D(Basis(), at + Vector3(-0.02, -0.12, 0.0)), Vector3(0.12, 0.14, 0.16), _glow("warm", 0.6))
		_add_light(at + Vector3(-0.45, 0.1, 0.0), Color(1.0, 0.18, 0.14), 0.6, 6.0)
