class_name WorldData
extends RefCounted
## Runtime GIS, USGS 3DEP DEM Height Sampler, BOEC Fire Block Lookup, Hydrant Finder & Dispatch Data!
##   sample_height()       : ground level (bare DEM; the built surface on the Station 9 pad and its street)
##   sample_drive_height() : the asphalt a tyre rests on. The road meshes ride above the bare DEM.
##   sample_walk_height()  : the same under a boot, which also crosses ground with no road on it

## Station 9's own street mesh: dead flat at st9_z0 + 0.06 from kerb to kerb, [min, max] in Godot metres.
const STREET_RISE := 0.06
const STREET_X := Vector2(-46.0, -26.0)
const STREET_Z := Vector2(-45.5, 40.5)
const STREET_END_BLEND := 3.0        # north & south, back onto the city road mesh
const STREET_EAST_BLEND := 2.5       # the site mesh meets the DEM again at x = -22
const STREET_WEST_BLEND := 1.5
## Flat concrete pad & apron at st9_z0 + 0.08
const PAD_RISE := 0.08
const PAD_X := Vector2(-46.0, 16.0)
const PAD_Z := Vector2(-18.0, 15.0)
const PAD_LIP := 1.0                 # the 2 cm from pad to street is ramped over this length

const ROADS_GLB := "res://assets_v4/roads_v7_seamless.glb"
const ROAD_CLEARANCE_M := 0.11       # asphalt above the bare DEM where the road mesh cannot be read
const ROAD_SEARCH_M := 0.9
const ROAD_CORE_M := 300.0           # road chunks this close to Station 9 are made ready at boot

## OSM-verified Portland FMA 09 local E-W street grid: [gz_center, gx_min, gx_max, pbot_name]
const _FMA9_EW_GRID: Array[Array] = [
	[-963.5, -1050.0, 1050.0, "SE STARK ST"],
	[-883.3, -1050.0, 1050.0, "SE WASHINGTON ST"],
	[-804.3, -1050.0, 1050.0, "SE ALDER ST"],
	[-725.7, -1050.0, 1050.0, "SE MORRISON ST"],
	[-654.0, -1050.0, 1050.0, "SE BELMONT ST"],
	[-566.3, -1050.0, 1050.0, "SE YAMHILL ST"],
	[-486.7, -1050.0, 1050.0, "SE TAYLOR ST"],
	[-407.9, -1050.0, 1050.0, "SE SALMON ST"],
	[-326.9, -1050.0, 1050.0, "SE MAIN ST"],
	[-247.4, -1050.0, 1050.0, "SE MADISON ST"],
	[-156.2, -1050.0, 1050.0, "SE HAWTHORNE BLVD"],
	[ -76.3,  -300.0, 1050.0, "SE CLAY ST"],
	[ -17.1, -1050.0, 1050.0, "SE MARKET ST"],
	[  64.0,  -300.0, 1050.0, "SE MILL ST"],
	[ 127.5, -1050.0, 1050.0, "SE STEPHENS ST"],
	[ 205.0, -1050.0, 1050.0, "SE HARRISON ST"],
	[ 288.0, -1050.0, 1050.0, "SE LINCOLN ST"],
	[ 364.0, -1050.0, 1050.0, "SE GRANT ST"],
	[ 423.0,  -600.0,  180.0, "SE GRANT CT"],
	[ 480.0, -1050.0, 1050.0, "SE SHERMAN ST"],
	[ 570.0, -1050.0, 1050.0, "SE CARUTHERS ST"],
	[ 649.6, -1050.0, 1050.0, "SE DIVISION ST"],
	[ 732.0,  -200.0, 1050.0, "SE IVON ST"],
	[ 806.0, -1050.0, 1050.0, "SE CLINTON ST"],
	[ 890.0, -1050.0, 1050.0, "SE TAGGART ST"],
	[ 972.0, -1050.0, 1050.0, "SE WOODWARD ST"],
]

## OSM-verified Portland FMA 09 local N-S avenue grid: [gx_center, gz_min, gz_max, pbot_name]
const _FMA9_NS_GRID: Array[Array] = [
	[-963.6, -1050.0, 1050.0, "SE 30TH AVE"],
	[-884.0, -1050.0, 1050.0, "SE 31ST AVE"],
	[-798.0, -1050.0, 1050.0, "SE 32ND AVE"],
	[-726.0,  -430.0,  510.0, "SE 32ND PL"],
	[-673.0, -1050.0, 1050.0, "SE 33RD AVE"],
	[-638.0,   630.0,  820.0, "SE 33RD PL"],
	[-562.0, -1050.0, 1050.0, "SE 34TH AVE"],
	[-462.0, -1050.0, 1050.0, "SE 35TH AVE"],
	[-408.0,  -175.0,  830.0, "SE 35TH PL"],
	[-348.0,  -585.0,  830.0, "SE 36TH AVE"],
	[-270.0, -1050.0, 1050.0, "SE 37TH AVE"],
	[-153.0, -1050.0, 1050.0, "SE 38TH AVE"],
	[  45.5,  -910.0, -645.0, "SE PEACOCK LN"],
	[  82.0,  -675.0,  670.0, "SE 40TH AVE"],
	[ 156.0, -1050.0, 1050.0, "SE 41ST AVE"],
	[ 231.0, -1050.0, 1050.0, "SE 42ND AVE"],
	[ 338.0, -1050.0, 1050.0, "SE 43RD AVE"],
	[ 407.0, -1050.0, 1050.0, "SE 44TH AVE"],
	[ 481.0, -1050.0, 1050.0, "SE 45TH AVE"],
	[ 562.5, -1050.0, 1050.0, "SE 46TH AVE"],
	[ 638.0, -1050.0, 1050.0, "SE 47TH AVE"],
	[ 711.5, -1050.0, 1050.0, "SE 48TH AVE"],
	[ 771.0, -1050.0, 1050.0, "SE 49TH AVE"],
	[ 865.0, -1050.0, 1050.0, "SE 50TH AVE"],
	[ 945.0, -1050.0, 1050.0, "SE 51ST AVE"],
	[ 985.0, -1050.0, 1050.0, "SE 52ND AVE"],
]

var st9_z0: float = 48.60
var chavez_x: float = -36.03

var dem_xmin: float = -2200.0
var dem_xmax: float = 2200.0
var dem_ymin: float = -2200.0
var dem_ymax: float = 2200.0
var dem_nx: int = 200
var dem_ny: int = 200
var dem_heights: PackedFloat32Array = PackedFloat32Array()

var hydrants: Array = []          # [[x, z, y], ...]
var fire_blocks: Array = []       # [{"code": str, "poly": [[x, z], ...]}, ...]
var traffic_lanes: Array = []     # [{"name": str, "hw": str, "pts": [[x, z], ...]}, ...]
var street_names: Array = []      # [[x, z, name], ...]
var dispatch_targets: Array = []  # [{"name", "category", "x", "z", "y", "eta_min", "dist_km", "path"}, ...]
var summary: Dictionary = {}

var _road_meshes: Array[Mesh] = []
var _road_boxes: Array[AABB] = []
var _road_xf: Array[Transform3D] = []
var _road_tris: Array[TriangleMesh] = []   # null until a wheel first comes near the chunk
var _roads_read: bool = false
var _sheared_hydrants: Dictionary = {}     # hydrant index (or fallback Vector3 key) -> Vector3 world pos


func load_runtime(json_path: String = "res://data/sim_runtime.json") -> bool:
	var f := FileAccess.open(json_path, FileAccess.READ)
	if f == null:
		push_error("WorldData: could not open " + json_path)
		return false
	var text := f.get_as_text()
	f.close()
	var parsed = JSON.parse_string(text)
	if typeof(parsed) != TYPE_DICTIONARY:
		push_error("WorldData: invalid JSON in " + json_path)
		return false

	st9_z0 = float(parsed.get("st9_z0", 48.60))
	chavez_x = float(parsed.get("chavez_x", -36.03))
	var d: Dictionary = parsed.get("dem", {})
	dem_xmin = float(d.get("xmin", -2200.0))
	dem_xmax = float(d.get("xmax", 2200.0))
	dem_ymin = float(d.get("ymin", -2200.0))
	dem_ymax = float(d.get("ymax", 2200.0))
	dem_nx = int(d.get("nx", 200))
	dem_ny = int(d.get("ny", 200))
	var raw_h: Array = d.get("heights", [])
	dem_heights.resize(raw_h.size())
	for i in range(raw_h.size()):
		dem_heights[i] = float(raw_h[i])

	hydrants = parsed.get("hydrants", [])
	_sheared_hydrants.clear()
	fire_blocks = parsed.get("fire_blocks", [])
	traffic_lanes = parsed.get("traffic_lanes", [])
	street_names = parsed.get("street_names", [])
	dispatch_targets = parsed.get("dispatch_targets", [])
	summary = parsed.get("summary", {})
	return true


func sample_height(gx: float, gz: float) -> float:
	## Exact bilinear interpolation of USGS 3DEP DEM at Godot world (gx, gz), and the built surface around Station 9.
	if dem_heights.is_empty():
		return st9_z0
	# On Station 9 hero apron & immediate Chavez Blvd stretch, match flat concrete pad cleanly
	if _on_pad(gx, gz):
		return st9_z0 + PAD_RISE
	var street := _street_weight(gx, gz)
	if street <= 0.0:
		return _sample_dem(gx, gz)
	var off_pad := maxf(PAD_Z.x - gz, gz - PAD_Z.y)
	var flat := st9_z0 + lerpf(PAD_RISE, STREET_RISE, clampf(off_pad / PAD_LIP, 0.0, 1.0))
	return flat if street >= 1.0 else lerpf(_sample_dem(gx, gz), flat, street)


func sample_drive_height(gx: float, gz: float) -> float:
	## Height of the visible asphalt under a tyre: the real road mesh, the flat Station 9 street and pad, or the usual
	## road clearance over the DEM where no road is drawn.
	return _surface_height(gx, gz, ROAD_CLEARANCE_M)


func sample_walk_height(gx: float, gz: float) -> float:
	return _surface_height(gx, gz, 0.0)


func _surface_height(gx: float, gz: float, off_road_lift: float) -> float:
	var ground := sample_height(gx, gz)
	var flat := 1.0 if _on_pad(gx, gz) else _street_weight(gx, gz)
	if flat >= 1.0:
		return ground
	# Only the last of the blend is still Station 9's own street; past its edge the city road mesh is what shows
	return lerpf(_road_surface(gx, gz, ground, ground + off_road_lift), ground, smoothstep(0.6, 1.0, flat))


static func _on_pad(gx: float, gz: float) -> bool:
	return gx >= PAD_X.x and gx <= PAD_X.y and gz >= PAD_Z.x and gz <= PAD_Z.y


static func _street_weight(gx: float, gz: float) -> float:
	## 1 on the flat Station 9 street, easing to 0 over the blends around it.
	var ends := maxf(STREET_Z.x - gz, gz - STREET_Z.y) / STREET_END_BLEND
	var sides := maxf((STREET_X.x - gx) / STREET_WEST_BLEND, (gx - STREET_X.y) / STREET_EAST_BLEND)
	if ends >= 1.0 or sides >= 1.0:
		return 0.0
	return (1.0 - smoothstep(0.0, 1.0, ends)) * (1.0 - smoothstep(0.0, 1.0, sides))


func _sample_dem(gx: float, gz: float) -> float:
	## Note: Blender Y_north = -Godot Z!
	var by := -gz
	var fx := clampf((gx - dem_xmin) / maxf(dem_xmax - dem_xmin, 1.0) * float(dem_nx - 1), 0.0, float(dem_nx - 1.001))
	var fy := clampf((by - dem_ymin) / maxf(dem_ymax - dem_ymin, 1.0) * float(dem_ny - 1), 0.0, float(dem_ny - 1.001))
	var ix := int(floor(fx))
	var iy := int(floor(fy))
	var tx := fx - float(ix)
	var ty := fy - float(iy)
	var i00 := iy * dem_nx + ix
	var i10 := i00 + 1
	var i01 := i00 + dem_nx
	var i11 := i01 + 1
	var h00 := dem_heights[i00]
	var h10 := dem_heights[i10]
	var h01 := dem_heights[i01]
	var h11 := dem_heights[i11]
	var h0 := lerpf(h00, h10, tx)
	var h1 := lerpf(h01, h11, tx)
	return lerpf(h0, h1, ty)


func prepare_road_surface() -> void:
	## Reads the road mesh around Station 9 ahead of time, so the first drive out never waits for it.
	_read_roads()
	var core := AABB(Vector3(-ROAD_CORE_M, -1000.0, -ROAD_CORE_M), Vector3(ROAD_CORE_M * 2.0, 2000.0, ROAD_CORE_M * 2.0))
	for i in range(_road_meshes.size()):
		if _road_boxes[i].intersects(core):
			_road_chunk(i)


func _read_roads() -> void:
	if _roads_read:
		return
	_roads_read = true
	if OS.has_feature("web") or not ResourceLoader.exists(ROADS_GLB):    # no memory to spare in a browser tab
		return
	var ps := load(ROADS_GLB) as PackedScene
	if ps == null:
		return
	var root := ps.instantiate()
	for n in root.find_children("*", "MeshInstance3D", true, false):
		var mi := n as MeshInstance3D
		if mi.mesh == null:
			continue
		var xf := Transform3D.IDENTITY
		var at: Node = mi
		while at is Node3D:
			xf = (at as Node3D).transform * xf
			at = at.get_parent()
		_road_meshes.append(mi.mesh)
		_road_boxes.append(xf * mi.mesh.get_aabb())
		_road_xf.append(xf)
		_road_tris.append(null)
	root.free()


func _road_chunk(i: int) -> TriangleMesh:
	if _road_tris[i] == null:
		_road_tris[i] = _road_meshes[i].generate_triangle_mesh()
	return _road_tris[i]


func _road_surface(gx: float, gz: float, ground: float, fallback: float) -> float:
	## Topmost road triangle near ground level, or `fallback` where no road is drawn (always so in a browser).
	_read_roads()
	var best := -INF
	for i in range(_road_meshes.size()):
		var b := _road_boxes[i]
		if gx < b.position.x or gx > b.end.x or gz < b.position.z or gz > b.end.z:
			continue
		var tm := _road_chunk(i)
		if tm == null:
			continue
		var inv := _road_xf[i].affine_inverse()
		var hit := tm.intersect_ray(inv * Vector3(gx, ground + ROAD_SEARCH_M, gz), inv.basis * Vector3.DOWN)
		if hit.is_empty():
			continue
		var y := (_road_xf[i] * (hit["position"] as Vector3)).y
		if y > ground - ROAD_SEARCH_M:
			best = maxf(best, y)
	return best if best > -INF else fallback


func sample_normal(gx: float, gz: float, step: float = 2.0) -> Vector3:
	var hL := sample_height(gx - step, gz)
	var hR := sample_height(gx + step, gz)
	var hD := sample_height(gx, gz - step)
	var hU := sample_height(gx, gz + step)
	return Vector3(hL - hR, 2.0 * step, hD - hU).normalized()


func mark_hydrant_sheared(pos: Vector3, radius: float = 3.0) -> void:
	var best_idx := -1
	var best_d2 := radius * radius
	for i in range(hydrants.size()):
		var h: Array = hydrants[i]
		var dx := float(h[0]) - pos.x
		var dz := float(h[1]) - pos.z
		var d2 := dx * dx + dz * dz
		if d2 <= best_d2:
			best_d2 = d2
			best_idx = i
	if best_idx >= 0:
		var bh: Array = hydrants[best_idx]
		_sheared_hydrants[best_idx] = Vector3(float(bh[0]), float(bh[2]), float(bh[1]))
	else:
		_sheared_hydrants[pos] = pos


func is_hydrant_sheared(pos: Vector3, radius: float = 2.5) -> bool:
	if _sheared_hydrants.is_empty():
		return false
	var r2 := radius * radius
	for val in _sheared_hydrants.values():
		var sp := val as Vector3
		var dx := sp.x - pos.x
		var dz := sp.z - pos.z
		if dx * dx + dz * dz <= r2:
			return true
	return false


func restore_all_hydrants() -> void:
	_sheared_hydrants.clear()


func find_nearest_hydrant(gx: float, gz: float, include_sheared: bool = false) -> Dictionary:
	var best_d2 := 1e18
	var best_pos := Vector3(gx, st9_z0, gz)
	var skip_sheared := not include_sheared and not _sheared_hydrants.is_empty()
	for i in range(hydrants.size()):
		if skip_sheared and _sheared_hydrants.has(i):
			continue
		var h: Array = hydrants[i]
		var dx: float = float(h[0]) - gx
		var dz: float = float(h[1]) - gz
		var d2 := dx * dx + dz * dz
		if d2 < best_d2:
			best_d2 = d2
			best_pos = Vector3(float(h[0]), float(h[2]), float(h[1]))
	return {"dist_m": sqrt(best_d2), "pos": best_pos}


func find_nearest_street(gx: float, gz: float) -> String:
	if absf(gx - chavez_x) < 28.0 and absf(gz) < 90.0:
		return "SE Cesar E Chavez Blvd (Station 9)"
	var best_d2 := 1e18
	var best_name := "Portland FMA 09"
	for s in street_names:
		var dx: float = float(s[0]) - gx
		var dz: float = float(s[1]) - gz
		var d2 := dx * dx + dz * dz
		if d2 < best_d2:
			best_d2 = d2
			best_name = str(s[2])
	return best_name


## Format any OSM street name into authentic uppercase Portland PBOT D3-1 street-blade format
## (e.g. "Southeast César E. Chávez Boulevard" -> "SE CESAR E CHAVEZ BLVD").
static func format_pbot_street_name(raw: String) -> String:
	var s := raw.strip_edges()
	if s.is_empty():
		return ""
	# Strip common diacritics so FHWA uppercase lettering renders cleanly everywhere
	for pair: Array in [
		["é", "e"], ["É", "E"], ["á", "a"], ["Á", "A"], ["í", "i"], ["Í", "I"],
		["ó", "o"], ["Ó", "O"], ["ú", "u"], ["Ú", "U"], ["ñ", "n"], ["Ñ", "N"],
	]:
		s = s.replace(String(pair[0]), String(pair[1]))
	s = s.replace(".", "").to_upper()
	while "  " in s:
		s = s.replace("  ", " ")
	for pref: Array in [
		["SOUTHEAST ", "SE "], ["NORTHEAST ", "NE "], ["SOUTHWEST ", "SW "], ["NORTHWEST ", "NW "],
		["EAST ", "E "], ["WEST ", "W "], ["NORTH ", "N "], ["SOUTH ", "S "],
	]:
		var p_from := String(pref[0])
		if s.begins_with(p_from):
			s = String(pref[1]) + s.substr(p_from.length())
			break
	for suf: Array in [
		[" BOULEVARD FRONTAGE ROAD", " BLVD"],
		[" BOULEVARD", " BLVD"], [" AVENUE", " AVE"], [" STREET", " ST"],
		[" ROAD", " RD"], [" DRIVE", " DR"], [" PLACE", " PL"],
		[" COURT", " CT"], [" LANE", " LN"], [" CIRCLE", " CIR"], [" TERRACE", " TER"],
	]:
		var s_from := String(suf[0])
		if s.ends_with(s_from):
			s = s.substr(0, s.length() - s_from.length()) + String(suf[1])
			break
	return s


static func _is_ns_street_name(pbot_name: String) -> bool:
	if "CHAVEZ" in pbot_name or "PEACOCK" in pbot_name or "LAURELHURST" in pbot_name:
		return true
	var parts := pbot_name.split(" ", false)
	if parts.size() >= 2:
		var tok := parts[1]
		if tok.length() > 0:
			var c := tok.unicode_at(0)
			if c >= 48 and c <= 57:
				return true
	return false


## Resolve authentic Portland PBOT [ew_street, ns_street] uppercase blade pair for any world (x, z).
## Combines OSM arterial polylines (`traffic_lanes`), `street_names`, and the verified FMA 09 residential grid.
func get_intersection_street_pair(x: float, z: float) -> Array[String]:
	var best_ew_d := 1e18
	var best_ew := ""
	var best_ns_d := 1e18
	var best_ns := ""

	# 1. Exact OSM arterial/collector polylines from sim_runtime.json (covers full 4 km x 4 km FMA 09)
	for lane in traffic_lanes:
		if not (lane is Dictionary):
			continue
		var raw_nm := str(lane.get("name", ""))
		if raw_nm.is_empty():
			continue
		var nm := format_pbot_street_name(raw_nm)
		if nm.is_empty():
			continue
		var pts: Array = lane.get("pts", [])
		if pts.size() < 2:
			continue
		var ns := _is_ns_street_name(nm)
		for i in range(pts.size() - 1):
			var p0: Array = pts[i]
			var p1: Array = pts[i + 1]
			var ax := float(p0[0])
			var az := float(p0[1])
			var dx := float(p1[0]) - ax
			var dz := float(p1[1]) - az
			var l2 := dx * dx + dz * dz
			var t := 0.0 if l2 < 1e-9 else clampf(((x - ax) * dx + (z - az) * dz) / l2, 0.0, 1.0)
			var px := ax + dx * t
			var pz := az + dz * t
			var d := sqrt((x - px) * (x - px) + (z - pz) * (z - pz))
			if ns:
				if d < best_ns_d:
					best_ns_d = d
					best_ns = nm
			else:
				if d < best_ew_d:
					best_ew_d = d
					best_ew = nm

	# 2. Verified Portland FMA 09 residential + arterial local street grid (within +/-1050 m core)
	if absf(x) <= 1050.0 and absf(z) <= 1050.0:
		# Curved SE Cesar E Chavez Blvd centerline (bridges gap near Station 9 hero pad)
		var chavez_x_at_z := chavez_x + 0.019 * z
		var d_ch := absf(x - chavez_x_at_z)
		if d_ch < best_ns_d:
			best_ns_d = d_ch
			best_ns = "SE CESAR E CHAVEZ BLVD"
		for row: Array in _FMA9_EW_GRID:
			if x < float(row[1]) - 20.0 or x > float(row[2]) + 20.0:
				continue
			var d := absf(z - float(row[0]))
			if d < best_ew_d:
				best_ew_d = d
				best_ew = String(row[3])
		for row: Array in _FMA9_NS_GRID:
			if z < float(row[1]) - 20.0 or z > float(row[2]) + 20.0:
				continue
			var d := absf(x - float(row[0]))
			if d < best_ns_d:
				best_ns_d = d
				best_ns = String(row[3])

	# 3. Fallback / reinforcement from sim_runtime.json `street_names` for outer corridors
	if best_ew_d > 80.0 or best_ns_d > 80.0 or best_ew.is_empty() or best_ns.is_empty():
		for s in street_names:
			var nm := format_pbot_street_name(str(s[2]))
			if nm.is_empty():
				continue
			var dx := float(s[0]) - x
			var dz := float(s[1]) - z
			var d := sqrt(dx * dx + dz * dz)
			if _is_ns_street_name(nm):
				if d < best_ns_d:
					best_ns_d = d
					best_ns = nm
			else:
				if d < best_ew_d:
					best_ew_d = d
					best_ew = nm

	if best_ew.is_empty():
		best_ew = "SE HAWTHORNE BLVD"
	if best_ns.is_empty() or best_ns == best_ew:
		best_ns = "SE CESAR E CHAVEZ BLVD" if best_ew != "SE CESAR E CHAVEZ BLVD" else "SE HAWTHORNE BLVD"
	return [best_ew, best_ns]


func find_fire_block(gx: float, gz: float) -> String:
	for fb in fire_blocks:
		if _point_in_poly(gx, gz, fb["poly"]):
			return str(fb["code"])
	return "09XX"


func _point_in_poly(px: float, pz: float, poly: Array) -> bool:
	var n := poly.size()
	if n < 3:
		return false
	var inside := false
	var j := n - 1
	for i in range(n):
		var xi: float = float(poly[i][0])
		var zi: float = float(poly[i][1])
		var xj: float = float(poly[j][0])
		var zj: float = float(poly[j][1])
		if ((zi > pz) != (zj > pz)) and (px < (xj - xi) * (pz - zi) / ((zj - zi) + 1e-9) + xi):
			inside = not inside
		j = i
	return inside
