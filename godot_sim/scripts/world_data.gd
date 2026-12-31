class_name WorldData
extends RefCounted
## Runtime GIS, USGS 3DEP DEM Height Sampler, BOEC Fire Block Lookup, Hydrant Finder & Dispatch Data!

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
	fire_blocks = parsed.get("fire_blocks", [])
	traffic_lanes = parsed.get("traffic_lanes", [])
	street_names = parsed.get("street_names", [])
	dispatch_targets = parsed.get("dispatch_targets", [])
	summary = parsed.get("summary", {})
	return true


func sample_height(gx: float, gz: float) -> float:
	## Exact bilinear interpolation of USGS 3DEP DEM at Godot world (gx, gz).
	## Note: Blender Y_north = -Godot Z!
	if dem_heights.is_empty():
		return st9_z0
	var by := -gz
	# On Station 9 hero apron & immediate Chavez Blvd stretch, match flat concrete pad cleanly
	if gx >= -46.0 and gx <= 16.0 and by >= -15.0 and by <= 18.0:
		return st9_z0 + 0.08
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


func sample_normal(gx: float, gz: float, step: float = 2.0) -> Vector3:
	var hL := sample_height(gx - step, gz)
	var hR := sample_height(gx + step, gz)
	var hD := sample_height(gx, gz - step)
	var hU := sample_height(gx, gz + step)
	return Vector3(hL - hR, 2.0 * step, hD - hU).normalized()


func find_nearest_hydrant(gx: float, gz: float) -> Dictionary:
	var best_d2 := 1e18
	var best_pos := Vector3(gx, st9_z0, gz)
	for h in hydrants:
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
