class_name InteriorAndStreetLife
extends Node3D
## Street-level familiarization layer for FMA 09:
##   1. House-number plaques on Station 9 + 9 Street-View-verified neighbors, and overhead street-name
##      plaques on the Chavez/Hawthorne and Chavez/Belmont signal mast arms.
##   2. GPU-instanced ground-floor furniture inside the nearest 45 walk-in buildings.
##   3. Station 9 flagpole with wind-driven US + Oregon flags, and two dusk/night facade spotlights.
##   4. 14 crows soaring over Station 9, Chavez Blvd and Laurelhurst Park.
##
## Coordinates: gx = east, gz = -north, gy = NAVD88 metres.

const LABEL_PIXEL_SIZE := 0.0045
const PLAQUE_CULL_M := 75.0
const MAST_CULL_M := 140.0          # Overhead signs have to be readable from an approaching rig.
const FURNISHED_BUILDINGS := 45
const FURNISH_RADIUS_M := 190.0
const FURNITURE_CULL_M := 75.0
const FURNITURE_CHUNK_M := 48.0
const FURNITURE_FLOOR_OFFSET := 0.14
## Two L-shaped houses have a footprint notch where the furniture would go: [gx, gz, shift along u, shift along v].
const ROOM_NUDGES: Array[Array] = [[63.7, -31.1, 0.55, 0.0], [27.6, -102.1, -0.22, 0.75]]
const BIRD_COUNT := 14
const DEFAULT_WIND_MPH := 6.0
const DEFAULT_WIND_DIR_DEG := 215.0
const LAYER_NO_MIRRORS := 8         # Same convention as main.gd: seen by every main camera, skipped by the mirrors.

const FLAGPOLE_HEIGHT := 8.5
const US_FLAG_SIZE := Vector2(1.80, 0.95)
const OR_FLAG_SIZE := Vector2(1.40, 0.84)
## The Station 9 roof edge is 0.75 m east of the pole, so flags may only lean this far toward it.
const FLAG_MAX_EAST := 0.28

const FURNITURE_SHADER := """
shader_type spatial;
// COLOR = linear part colour. UV.x masks the per-building upholstery tint, UV.y masks the rug tint.
void vertex() {
	vec3 c = COLOR.rgb;
	c = mix(c, c * INSTANCE_CUSTOM.rgb, UV.x);
	c = mix(c, mix(vec3(0.36, 0.085, 0.045), vec3(0.42, 0.23, 0.07), INSTANCE_CUSTOM.a) * c, UV.y);
	COLOR.rgb = c;
}
void fragment() {
	ALBEDO = COLOR.rgb;
	ROUGHNESS = 0.72;
	SPECULAR = 0.35;
}
"""

const FLAG_SHADER := """
shader_type spatial;
render_mode cull_disabled;
uniform sampler2D flag_tex : source_color, filter_linear_mipmap_anisotropic, repeat_disable;
uniform vec2 flag_size = vec2(1.8, 0.95);
uniform float phase = 0.0;
uniform float ripple = 0.05;
uniform float droop = 0.5;
uniform bool readable_back = false;
void vertex() {
	float s = UV.x * flag_size.x;
	float a = s * 4.2 - phase + UV.y * 0.9;
	float b = s * 8.1 - phase * 2.0 - UV.y * 1.7;
	float env = ripple * smoothstep(0.0, 0.35, UV.x);
	float slope = env * (4.2 * cos(a) + 2.8 * cos(b));
	VERTEX = vec3(s * cos(droop), -UV.y * flag_size.y - s * sin(droop), env * (sin(a) + 0.35 * sin(b)));
	NORMAL = normalize(vec3(-slope, 0.0, cos(droop)));
}
void fragment() {
	vec2 uv = UV;
	if (readable_back && !FRONT_FACING) {
		uv.x = 1.0 - uv.x;
	}
	ALBEDO = texture(flag_tex, uv).rgb;
	ROUGHNESS = 0.85;
	SPECULAR = 0.2;
}
"""

const BIRD_SHADER := """
shader_type spatial;
render_mode cull_disabled, unshaded, shadows_disabled;
// INSTANCE_CUSTOM.x = wing angle in radians (positive = wings raised).
void vertex() {
	float side = sign(VERTEX.x);
	float span = abs(VERTEX.x);
	VERTEX.x = side * span * cos(INSTANCE_CUSTOM.x);
	VERTEX.y += span * sin(INSTANCE_CUSTOM.x);
}
void fragment() {
	ALBEDO = vec3(0.012, 0.012, 0.015);
}
"""

## 5x7 glyph rows (bit 4 = left column) for the lettering on the Oregon flag.
const GLYPHS := {
	"S": [15, 16, 16, 14, 1, 1, 30], "T": [31, 4, 4, 4, 4, 4, 4], "A": [14, 17, 17, 31, 17, 17, 17],
	"E": [31, 16, 16, 30, 16, 16, 31], "O": [14, 17, 17, 17, 17, 17, 14], "F": [31, 16, 16, 30, 16, 16, 16],
	"R": [30, 17, 17, 30, 20, 18, 17], "G": [14, 17, 16, 23, 17, 17, 15], "N": [17, 25, 21, 19, 17, 17, 17],
	"1": [4, 12, 4, 4, 4, 4, 14], "8": [14, 17, 17, 14, 17, 17, 14], "5": [31, 16, 30, 1, 1, 17, 14],
	"9": [14, 17, 17, 15, 1, 1, 14],
}

## Growable triangle soup with per-vertex colour + tint masks; becomes one single-surface ArrayMesh.
class MeshBuf:
	var verts := PackedVector3Array()
	var norms := PackedVector3Array()
	var cols := PackedColorArray()
	var uvs := PackedVector2Array()
	var idx := PackedInt32Array()

	func box(center: Vector3, size: Vector3, color: Color, mask: Vector2 = Vector2.ZERO) -> void:
		var h := size * 0.5
		var lin := color.srgb_to_linear()
		for axis in range(3):
			for sgn: float in [-1.0, 1.0]:
				var n := Vector3.ZERO
				n[axis] = sgn
				var t := Vector3.ZERO
				t[(axis + 1) % 3] = 1.0
				var b := n.cross(t)
				var base := verts.size()
				for c: Vector2 in [Vector2(-1, -1), Vector2(1, -1), Vector2(1, 1), Vector2(-1, 1)]:
					verts.append(center + (n + t * c.x + b * c.y) * h)
					norms.append(n)
					cols.append(lin)
					uvs.append(mask)
				# Corners run counter-clockwise from outside; Godot front faces are clockwise.
				idx.append_array(PackedInt32Array([base, base + 2, base + 1, base, base + 3, base + 2]))

	func to_mesh(mat: Material) -> ArrayMesh:
		var arr: Array = []
		arr.resize(Mesh.ARRAY_MAX)
		arr[Mesh.ARRAY_VERTEX] = verts
		arr[Mesh.ARRAY_NORMAL] = norms
		arr[Mesh.ARRAY_COLOR] = cols
		arr[Mesh.ARRAY_TEX_UV] = uvs
		arr[Mesh.ARRAY_INDEX] = idx
		var m := ArrayMesh.new()
		m.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arr)
		m.surface_set_material(0, mat)
		return m


var address_plaque_count: int = 0
var street_plaque_count: int = 0
var furnished_building_count: int = 0
var furniture_instance_count: int = 0
var furniture_multimesh_count: int = 0

var _wd: WorldData
var _wx: WeatherLightingController
var _z0: float = 48.60
var _ready_to_run: bool = false
var _clock: float = 0.0

var _sign_font: Font
var _bronze_mat: StandardMaterial3D
var _green_mat: StandardMaterial3D
var _steel_mat: StandardMaterial3D

var _flags: Array[MeshInstance3D] = []
var _flag_mats: Array[ShaderMaterial] = []
var _flag_phase: float = 0.0
var _flag_heading: float = 0.0      # 0 = flying due west, +/-PI = due east (never reached)

var _facade_lights: Array[SpotLight3D] = []
var _facade_peak: Array[float] = []
var _sconce_lens_mat: StandardMaterial3D

var _birds_mm: MultiMesh
var _birds_node: MultiMeshInstance3D
var _birds: Array[Dictionary] = []


func setup(wd: WorldData, wx: WeatherLightingController, instances_dict: Dictionary) -> void:
	if _ready_to_run:
		push_warning("InteriorAndStreetLife.setup() called twice; ignoring")
		return
	_wd = wd
	_wx = wx
	if _wd != null:
		_z0 = _wd.st9_z0
	_make_shared_materials()
	_build_address_plaques()
	_build_street_name_plaques(instances_dict.get("signal_gantries", []))
	# Handled by DetailedBuildingInteriors (244 full room-by-room walk-in buildings, 1,601 rooms, 9,096 pieces — zero double furniture!)
	_build_flagpole()
	_build_facade_lights()
	_build_birds()
	_ready_to_run = true
	_process(0.0)
	print("  InteriorAndStreetLife: %d address plaques, %d street-name plaques, %d furnished buildings (%d instances / %d MultiMeshes), %d flags, %d facade spots, %d birds" % [
		address_plaque_count, street_plaque_count, furnished_building_count, furniture_instance_count,
		furniture_multimesh_count, _flags.size(), _facade_lights.size(), _birds.size()
	])


func _process(delta: float) -> void:
	if not _ready_to_run:
		return
	_clock += delta
	var night := clampf(_wx_float("night_factor", 0.0), 0.0, 1.0)
	_update_flags(delta)
	_update_facade_lights(night)
	_update_birds(delta, night)


func _wx_float(prop: StringName, fallback: float) -> float:
	if _wx == null or not is_instance_valid(_wx):
		return fallback
	var v: Variant = _wx.get(prop)
	if typeof(v) == TYPE_FLOAT or typeof(v) == TYPE_INT:
		return float(v)
	return fallback


func _ground(gx: float, gz: float) -> float:
	return _wd.sample_height(gx, gz) if _wd != null else _z0


func _solid_mat(color: Color, roughness: float, metallic: float) -> StandardMaterial3D:
	var m := StandardMaterial3D.new()
	m.albedo_color = color
	m.roughness = roughness
	m.metallic = metallic
	return m


func _make_shared_materials() -> void:
	if not OS.has_feature("web"):
		var f := SystemFont.new()
		f.font_names = PackedStringArray(["Helvetica Neue", "Arial", "sans-serif"])
		f.font_weight = 700
		f.generate_mipmaps = true
		_sign_font = f
	else:
		_sign_font = ThemeDB.fallback_font
	_bronze_mat = _solid_mat(Color(0.25, 0.17, 0.10), 0.45, 0.30)
	_green_mat = _solid_mat(Color(0.0, 0.27, 0.17), 0.40, 0.05)
	_steel_mat = _solid_mat(Color(0.74, 0.76, 0.78), 0.30, 0.90)


func _add_mesh(parent: Node3D, mesh: Mesh, mat: Material, pos: Vector3, vis_end: float) -> MeshInstance3D:
	var mi := MeshInstance3D.new()
	mi.mesh = mesh
	mi.material_override = mat
	mi.position = pos
	if vis_end > 0.0:
		mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		mi.visibility_range_end = vis_end
	parent.add_child(mi)
	return mi


# =============================================================================
# 1. ADDRESS & STREET-NAME PLAQUES
# =============================================================================

func _build_address_plaques() -> void:
	# [number, second line, wall x, height above st9_z0, gz, facing (-1 = west, +1 = east), wall skew dx/dz]
	# Wall planes were ray-measured on station9_v4_pbr.glb / buildings_inner_v4.glb, on patches with no window or door.
	var specs: Array[Array] = [
		["1706", "STATION 9",         -25.48, 3.71,   3.6, -1.0,  0.0],
		["1722", "SE 39TH AVE",       -17.20, 2.35,  23.0, -1.0,  0.0],
		["1734", "SE 39TH AVE",       -17.15, 2.60,  38.05, -1.0, -0.005],
		["1616", "CESAR APTS",        -27.60, 2.00, -46.2, -1.0,  0.0],
		["1800", "SE 39TH AVE",       -15.61, 2.70,  54.2, -1.0, -0.006],
		["1705", "SE 39TH AVE",       -50.96, 2.20,  -6.8,  1.0,  0.006],
		["1713", "SE 39TH AVE",       -50.96, 2.40,   7.5,  1.0,  0.002],
		["1719", "SE 39TH AVE",       -50.69, 2.50,  17.2,  1.0, -0.021],
		["1621", "1621-1627 SE 39TH", -51.48, 2.50, -46.5,  1.0, -0.012],
		["1737", "SE 39TH AVE",       -49.44, 2.60,  44.8,  1.0, -0.001],
	]
	var root := Node3D.new()
	root.name = "Address_Plaques"
	add_child(root)
	for s in specs:
		var facing := float(s[5])
		var normal := Vector3(facing, 0.0, -facing * float(s[6])).normalized()
		var p := Node3D.new()
		p.name = "Address_" + String(s[0])
		p.position = Vector3(float(s[2]), _z0 + float(s[3]), float(s[4]))
		p.rotation.y = atan2(normal.x, normal.z)
		root.add_child(p)
		var main_w := _text_width(String(s[0]), 64)
		var sub_w := _text_width(String(s[1]), 18)
		var bm := BoxMesh.new()
		bm.size = Vector3(maxf(main_w, sub_w) + 0.12, 0.42, 0.04)
		_add_mesh(p, bm, _bronze_mat, Vector3(0.0, 0.0, 0.02), PLAQUE_CULL_M)
		_add_label(p, String(s[0]), 64, Vector3(0.0, 0.045, 0.046), PLAQUE_CULL_M)
		_add_label(p, String(s[1]), 18, Vector3(0.0, -0.145, 0.046), PLAQUE_CULL_M)
		address_plaque_count += 1


func _text_width(text: String, font_size: int) -> float:
	return _sign_font.get_string_size(text, HORIZONTAL_ALIGNMENT_LEFT, -1.0, font_size).x * LABEL_PIXEL_SIZE


func _add_label(parent: Node3D, text: String, font_size: int, pos: Vector3, vis_end: float) -> Label3D:
	var l := Label3D.new()
	l.text = text
	l.font = _sign_font
	l.font_size = font_size
	l.outline_size = 0
	l.pixel_size = LABEL_PIXEL_SIZE
	l.modulate = Color(0.96, 0.94, 0.88)
	l.shaded = true
	l.double_sided = false
	l.texture_filter = BaseMaterial3D.TEXTURE_FILTER_LINEAR_WITH_MIPMAPS_ANISOTROPIC
	l.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	l.visibility_range_end = vis_end
	l.position = pos
	parent.add_child(l)
	return l


func _build_street_name_plaques(gantries: Array) -> void:
	# Mounted on the existing PBOT signal mast arms. Mast arm = local -Z, 6.2 m up at the pole rising to 6.45 m
	# at 7.5 m out, with signal heads slung below it. Plaques stand on top of the arm so neither the heads nor
	# the pole hide them, spaced so each is clear of the other's edge.
	var crossings: Array[Array] = [
		["SE HAWTHORNE BLVD", Vector2(-30.2, -165.1), 49.62],
		["SE BELMONT ST",     Vector2(-40.5, -662.7), 50.30],
	]
	var root := Node3D.new()
	root.name = "Street_Name_Mast_Plaques"
	add_child(root)
	for c in crossings:
		var at: Vector2 = c[1]
		var pole := Vector3(at.x, float(c[2]), at.y)
		var yaw := 2.36
		var best := 25.0
		for g in gantries:
			if not (g is Array) or g.size() < 4:
				continue
			var d := Vector2(float(g[0]), float(g[2])).distance_to(at)
			if d < best:
				best = d
				pole = Vector3(float(g[0]), float(g[1]), float(g[2]))
				yaw = float(g[3])
		var arm := Basis(Vector3.UP, yaw) * Vector3.FORWARD
		# Drivers on Chavez (north/south) read the cross street; cross traffic (east/west) reads Chavez.
		_mount_street_plaque(root, String(c[0]), pole + arm * 3.4 + Vector3.UP * 6.90, 0.0)
		_mount_street_plaque(root, "SE CESAR E CHAVEZ BLVD", pole + arm * 6.2 + Vector3.UP * 6.99, PI * 0.5)


func _mount_street_plaque(root: Node3D, text: String, center: Vector3, yaw: float) -> void:
	var p := Node3D.new()
	p.name = "StreetName_%d" % street_plaque_count
	p.position = center
	p.rotation.y = yaw
	root.add_child(p)
	var bm := BoxMesh.new()
	bm.size = Vector3(_text_width(text, 48) + 0.24, 0.36, 0.04)
	_add_mesh(p, bm, _green_mat, Vector3.ZERO, MAST_CULL_M)
	var bracket := BoxMesh.new()
	bracket.size = Vector3(0.07, 0.46, 0.03)
	_add_mesh(p, bracket, _steel_mat, Vector3(0.0, -0.39, 0.0), MAST_CULL_M)
	_add_label(p, text, 48, Vector3(0.0, 0.0, 0.026), MAST_CULL_M)
	var back := _add_label(p, text, 48, Vector3(0.0, 0.0, -0.026), MAST_CULL_M)
	back.rotation.y = PI
	street_plaque_count += 1


# =============================================================================
# 2. WALK-IN INTERIORS
# =============================================================================
# Set meshes are authored with y = 0 at the furniture base. Everything touching the floor has a skirt reaching
# below it, because y_bot is rounded to 0.1 m and the visible floor sits 1-11 cm under y_bot + 0.14.

func _living_mesh(mat: Material) -> ArrayMesh:
	# Rug + sofa + coffee table: 2.0 m wide (u), 1.75 m deep, sofa back at z = 0 facing +Z.
	var b := MeshBuf.new()
	var tint := Vector2(1.0, 0.0)
	var fabric := Color(0.95, 0.95, 0.95)
	var wood := Color(0.54, 0.38, 0.25)
	b.box(Vector3(0.0, -0.05, 0.98), Vector3(2.0, 0.12, 1.50), Color(1.0, 1.0, 1.0), Vector2(0.0, 1.0))
	b.box(Vector3(0.0, -0.045, 0.98), Vector3(1.76, 0.12, 1.26), Color(0.80, 0.72, 0.60))
	b.box(Vector3(0.0, -0.04, 0.98), Vector3(1.62, 0.12, 1.12), Color(1.0, 1.0, 1.0), Vector2(0.0, 1.0))
	b.box(Vector3(0.0, 0.14, 0.45), Vector3(1.92, 0.44, 0.84), fabric.darkened(0.12), tint)      # base
	b.box(Vector3(0.0, 0.46, 0.11), Vector3(1.92, 0.72, 0.20), fabric, tint)                      # back
	for sx: float in [-1.0, 1.0]:
		b.box(Vector3(sx * 0.87, 0.34, 0.45), Vector3(0.18, 0.52, 0.84), fabric, tint)            # arms
		b.box(Vector3(sx * 0.385, 0.42, 0.51), Vector3(0.75, 0.15, 0.68), Color.WHITE, tint)
		b.box(Vector3(sx * 0.385, 0.66, 0.26), Vector3(0.72, 0.36, 0.15), Color.WHITE, tint)
		b.box(Vector3(sx * 0.60, 0.62, 0.39), Vector3(0.34, 0.30, 0.10), Color(0.88, 0.70, 0.38)) # throw pillows
	b.box(Vector3(0.0, 0.40, 1.50), Vector3(1.0, 0.05, 0.50), wood)                               # coffee table
	b.box(Vector3(0.0, 0.16, 1.50), Vector3(0.88, 0.03, 0.40), wood.darkened(0.2))
	for sx: float in [-0.44, 0.44]:
		for sz: float in [-0.20, 0.20]:
			b.box(Vector3(sx, 0.14, 1.50 + sz), Vector3(0.05, 0.48, 0.05), wood.darkened(0.2))
	b.box(Vector3(-0.18, 0.445, 1.52), Vector3(0.26, 0.04, 0.19), Color(0.16, 0.30, 0.42))        # books, mug
	b.box(Vector3(0.24, 0.47, 1.46), Vector3(0.08, 0.09, 0.08), Color(0.90, 0.88, 0.82))
	return b.to_mesh(mat)


func _dining_mesh(mat: Material) -> ArrayMesh:
	# Table + 4 chairs: 1.25 m wide (u), 1.70 m deep, centred on the origin.
	var b := MeshBuf.new()
	var oak := Color(0.70, 0.53, 0.35)
	var dark := Color(0.40, 0.29, 0.20)
	b.box(Vector3(0.0, 0.73, 0.0), Vector3(1.25, 0.05, 0.78), oak)
	for sx: float in [-0.56, 0.56]:
		for sz: float in [-0.32, 0.32]:
			b.box(Vector3(sx, 0.30, sz), Vector3(0.07, 0.82, 0.07), oak.darkened(0.15))
	b.box(Vector3(0.0, 0.80, 0.0), Vector3(0.24, 0.09, 0.24), Color(0.82, 0.84, 0.80))            # bowl of fruit
	b.box(Vector3(0.0, 0.86, 0.0), Vector3(0.15, 0.06, 0.15), Color(0.80, 0.36, 0.10))
	for sx: float in [-0.31, 0.31]:
		for side: float in [-1.0, 1.0]:
			b.box(Vector3(sx, 0.45, side * 0.60), Vector3(0.42, 0.05, 0.42), oak.lightened(0.08))
			b.box(Vector3(sx, 0.72, side * 0.80), Vector3(0.40, 0.42, 0.04), dark)
			for lx: float in [-0.18, 0.18]:
				b.box(Vector3(sx + lx, 0.16, side * 0.42), Vector3(0.04, 0.54, 0.04), dark)
				b.box(Vector3(sx + lx, 0.26, side * 0.80), Vector3(0.04, 0.74, 0.04), dark)
	return b.to_mesh(mat)


func _kitchen_mesh(mat: Material) -> ArrayMesh:
	# Counter run with sink and range: 1.75 m wide (u), 0.62 m deep, back at z = 0 facing -Z.
	var b := MeshBuf.new()
	var cab := Color(0.88, 0.88, 0.84)
	var steel := Color(0.62, 0.64, 0.66)
	b.box(Vector3(0.0, 0.38, -0.29), Vector3(1.72, 0.98, 0.56), cab)
	b.box(Vector3(0.0, 0.89, -0.31), Vector3(1.75, 0.05, 0.62), Color(0.38, 0.38, 0.38))
	b.box(Vector3(0.0, 1.02, -0.02), Vector3(1.75, 0.22, 0.03), Color(0.80, 0.84, 0.82))          # backsplash
	b.box(Vector3(0.54, 0.44, -0.585), Vector3(0.58, 0.80, 0.03), steel)                          # range front
	b.box(Vector3(0.54, 0.50, -0.603), Vector3(0.44, 0.34, 0.01), Color(0.05, 0.05, 0.06))        # oven glass
	b.box(Vector3(0.54, 0.92, -0.31), Vector3(0.56, 0.02, 0.48), Color(0.05, 0.05, 0.06))         # cooktop
	b.box(Vector3(-0.38, 0.918, -0.33), Vector3(0.56, 0.012, 0.38), steel)                        # sink
	b.box(Vector3(-0.38, 1.05, -0.09), Vector3(0.03, 0.28, 0.03), steel)
	b.box(Vector3(-0.38, 1.18, -0.17), Vector3(0.03, 0.03, 0.18), steel)
	for hx: float in [-0.70, -0.42, -0.34, -0.06]:
		b.box(Vector3(hx, 0.70, -0.58), Vector3(0.02, 0.14, 0.02), steel.darkened(0.3))
	return b.to_mesh(mat)


func _bookshelf_mesh(mat: Material) -> ArrayMesh:
	# 0.96 m wide (u), 0.32 m deep, 1.90 m tall, back at z = 0 facing -Z.
	var b := MeshBuf.new()
	var wood := Color(0.52, 0.37, 0.24)
	b.box(Vector3(0.0, 0.90, -0.015), Vector3(0.96, 2.0, 0.03), wood.darkened(0.25))
	for sx: float in [-0.465, 0.465]:
		b.box(Vector3(sx, 0.90, -0.16), Vector3(0.03, 2.0, 0.32), wood)
	var spines: Array[Color] = [
		Color(0.66, 0.32, 0.26), Color(0.34, 0.46, 0.58), Color(0.80, 0.70, 0.48), Color(0.38, 0.50, 0.40),
		Color(0.86, 0.84, 0.78), Color(0.46, 0.38, 0.48), Color(0.78, 0.52, 0.30),
	]
	for shelf in range(6):
		var y := 0.06 + float(shelf) * 0.364
		b.box(Vector3(0.0, y, -0.16), Vector3(0.90, 0.03, 0.31), wood)
		if shelf == 5:
			break
		for k in range(9):
			if (shelf * 5 + k * 3) % 11 == 0:
				continue    # gaps between books
			var h := 0.20 + float((shelf * 7 + k * 5) % 5) * 0.022
			b.box(Vector3(-0.38 + float(k) * 0.095, y + 0.015 + h * 0.5, -0.15), Vector3(0.08, h, 0.20), spines[(shelf * 3 + k * 2) % spines.size()])
	return b.to_mesh(mat)


func _build_interiors(walkins: Array) -> void:
	var near: Array[Array] = []
	for w in walkins:
		if w is Array and w.size() >= 6 and Vector2(float(w[0]), float(w[1])).length() < FURNISH_RADIUS_M:
			near.append(w)
	near.sort_custom(func(a: Array, b: Array) -> bool:
		return Vector2(float(a[0]), float(a[1])).length_squared() < Vector2(float(b[0]), float(b[1])).length_squared())
	if near.size() > FURNISHED_BUILDINGS:
		near.resize(FURNISHED_BUILDINGS)
	if near.is_empty():
		push_warning("InteriorAndStreetLife: no walkin_colliders supplied; interiors stay empty")
		return

	var sh := Shader.new()
	sh.code = FURNITURE_SHADER
	var mat := ShaderMaterial.new()
	mat.shader = sh
	var meshes: Array[ArrayMesh] = [_living_mesh(mat), _dining_mesh(mat), _kitchen_mesh(mat), _bookshelf_mesh(mat)]
	var mesh_names: Array[String] = ["Living", "Dining", "Kitchen", "Bookshelf"]
	var sofa_tints: Array[Color] = [
		Color(0.50, 0.56, 0.62), Color(0.66, 0.38, 0.27), Color(0.42, 0.50, 0.38), Color(0.78, 0.71, 0.60), Color(0.34, 0.40, 0.54),
	]

	# chunk key -> one Array of [Transform3D, Color] per mesh. Visibility range is measured from a MultiMesh's
	# centre, so furniture is chunked instead of sharing one block-wide MultiMesh per type.
	var chunks: Dictionary = {}
	for i in range(near.size()):
		var w := near[i]
		var gx := float(w[0])
		var gz := float(w[1])
		# Keep every piece inside +/-0.32 of the OBB; cap the half extents so big or L-shaped footprints get a
		# room-sized grouping instead of furniture scattered into their notched corners.
		var half_u := minf(float(w[2]) * 0.32, 3.0)
		var half_v := minf(float(w[3]) * 0.32, 2.4)
		var zone_w := half_u - 0.05
		var su := clampf(zone_w / 2.0, 0.6, 1.0)
		var flip := PI if i % 2 == 1 else 0.0
		var center := Vector3(gx, float(w[5]) + FURNITURE_FLOOR_OFFSET, gz)
		for n in ROOM_NUDGES:
			if absf(gx - float(n[0])) < 0.5 and absf(gz - float(n[1])) < 0.5:
				center += Basis(Vector3.UP, float(w[4])) * Vector3(float(n[2]), 0.0, float(n[3]))
		var room := Transform3D(Basis(Vector3.UP, float(w[4]) + flip), center)
		var squeeze := Basis.from_scale(Vector3(su, 1.0, 1.0))
		var live_u := -0.05 - zone_w * 0.5
		var kit_u := 0.05 + zone_w * 0.5
		var dine_v := -half_v + 0.86
		var locals: Array[Transform3D] = [
			Transform3D(squeeze, Vector3(live_u, 0.0, -half_v)),
			Transform3D(Basis.IDENTITY, Vector3(kit_u, 0.0, dine_v)),
			Transform3D(squeeze, Vector3(kit_u, 0.0, half_v)),
			Transform3D(Basis.IDENTITY, Vector3(live_u, 0.0, half_v)),
		]
		var custom := sofa_tints[(i * 3 + int(absf(gx))) % sofa_tints.size()].srgb_to_linear()
		custom.a = float(i % 3) * 0.5
		var key := Vector2i(floori(gx / FURNITURE_CHUNK_M), floori(gz / FURNITURE_CHUNK_M))
		if not chunks.has(key):
			chunks[key] = [[], [], [], []]
		for m in range(meshes.size()):
			chunks[key][m].append([room * locals[m], custom])
		furnished_building_count += 1

	var root := Node3D.new()
	root.name = "WalkIn_Interiors"
	add_child(root)
	for key: Vector2i in chunks:
		var origin := Vector3((float(key.x) + 0.5) * FURNITURE_CHUNK_M, _z0, (float(key.y) + 0.5) * FURNITURE_CHUNK_M)
		for m in range(meshes.size()):
			var items: Array = chunks[key][m]
			var mm := MultiMesh.new()
			mm.transform_format = MultiMesh.TRANSFORM_3D
			mm.use_custom_data = true
			mm.mesh = meshes[m]
			mm.instance_count = items.size()
			for k in range(items.size()):
				var tf: Transform3D = items[k][0]
				tf.origin -= origin
				mm.set_instance_transform(k, tf)
				mm.set_instance_custom_data(k, items[k][1])
			var mmi := MultiMeshInstance3D.new()
			mmi.name = "%s_%d_%d" % [mesh_names[m], key.x, key.y]
			mmi.multimesh = mm
			mmi.position = origin
			mmi.layers = LAYER_NO_MIRRORS
			mmi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
			mmi.visibility_range_end = FURNITURE_CULL_M
			root.add_child(mmi)
			furniture_multimesh_count += 1
			furniture_instance_count += items.size()


# =============================================================================
# 3. FLAGPOLE, FLAGS & FACADE LIGHTS
# =============================================================================

func _build_flagpole() -> void:
	var pole := Node3D.new()
	pole.name = "Station9_Flagpole"
	pole.position = Vector3(-26.8, _z0 + 0.12, 8.2)
	add_child(pole)

	var shaft := CylinderMesh.new()
	shaft.height = FLAGPOLE_HEIGHT
	shaft.bottom_radius = 0.060
	shaft.top_radius = 0.035
	shaft.radial_segments = 16
	shaft.rings = 1
	_add_mesh(pole, shaft, _steel_mat, Vector3(0.0, FLAGPOLE_HEIGHT * 0.5, 0.0), 0.0)
	var collar := CylinderMesh.new()
	collar.height = 0.10
	collar.bottom_radius = 0.15
	collar.top_radius = 0.10
	collar.radial_segments = 16
	collar.rings = 1
	_add_mesh(pole, collar, _steel_mat, Vector3(0.0, 0.05, 0.0), 0.0)
	var ball := SphereMesh.new()
	ball.radius = 0.09
	ball.height = 0.18
	ball.radial_segments = 20
	ball.rings = 10
	_add_mesh(pole, ball, _solid_mat(Color(0.95, 0.72, 0.22), 0.22, 0.95), Vector3(0.0, FLAGPOLE_HEIGHT + 0.07, 0.0), 0.0)

	var sh := Shader.new()
	sh.code = FLAG_SHADER
	var us_top := FLAGPOLE_HEIGHT - 0.15
	_add_flag(pole, "Flag_USA", sh, _us_flag_image(), US_FLAG_SIZE, us_top, false)
	_add_flag(pole, "Flag_Oregon", sh, _oregon_flag_image(), OR_FLAG_SIZE, us_top - US_FLAG_SIZE.y - 0.25, true)
	_flag_heading = _target_flag_heading()


func _add_flag(pole: Node3D, flag_name: String, sh: Shader, img: Image, size: Vector2, top_y: float, readable_back: bool) -> void:
	img.generate_mipmaps()
	var mat := ShaderMaterial.new()
	mat.shader = sh
	mat.set_shader_parameter("flag_tex", ImageTexture.create_from_image(img))
	mat.set_shader_parameter("flag_size", size)
	mat.set_shader_parameter("readable_back", readable_back)
	var grid := PlaneMesh.new()     # Only its UV grid matters; the shader places every vertex.
	grid.orientation = PlaneMesh.FACE_Z
	grid.size = Vector2.ONE
	grid.subdivide_width = 23
	grid.subdivide_depth = 5
	var mi := _add_mesh(pole, grid, mat, Vector3(0.0, top_y, 0.0), 0.0)
	mi.name = flag_name
	mi.custom_aabb = AABB(Vector3(-0.1, -size.x - size.y, -0.4), Vector3(size.x + 0.2, size.x + size.y + 0.1, 0.8))
	_flags.append(mi)
	_flag_mats.append(mat)


func _target_flag_heading() -> float:
	# Meteorological direction is where wind comes FROM; the flag flies the opposite way.
	var to := deg_to_rad(_wx_float("wind_dir_deg", DEFAULT_WIND_DIR_DEG) + 180.0)
	var limit := acos(-FLAG_MAX_EAST)
	return clampf(atan2(-cos(to), -sin(to)), -limit, limit)


func _update_flags(delta: float) -> void:
	var wind := maxf(_wx_float("wind_speed_mph", DEFAULT_WIND_MPH), 0.0)
	wind *= 1.0 + 0.22 * sin(_clock * 0.53) + 0.12 * sin(_clock * 1.31)     # light gusting
	var t := clampf(wind / 18.0, 0.0, 1.0)
	_flag_phase = fmod(_flag_phase + delta * lerpf(1.6, 10.0, t), TAU)
	# Plain lerp, not lerp_angle: going the short way round could sweep the flag through the building.
	_flag_heading = lerpf(_flag_heading, _target_flag_heading(), 1.0 - exp(-delta * 0.8))
	var droop := lerpf(1.10, 0.10, sqrt(t))
	var ripple := lerpf(0.035, 0.10, t)
	for i in range(_flags.size()):
		_flags[i].rotation.y = _flag_heading + PI + 0.05 * sin(_clock * 0.9 + float(i))
		_flag_mats[i].set_shader_parameter("phase", _flag_phase)
		_flag_mats[i].set_shader_parameter("droop", droop)
		_flag_mats[i].set_shader_parameter("ripple", ripple)


func _fill_poly(img: Image, poly: PackedVector2Array, color: Color) -> void:
	var r := Rect2(poly[0], Vector2.ZERO)
	for p in poly:
		r = r.expand(p)
	for y in range(maxi(int(r.position.y), 0), mini(int(r.end.y) + 1, img.get_height())):
		for x in range(maxi(int(r.position.x), 0), mini(int(r.end.x) + 1, img.get_width())):
			if Geometry2D.is_point_in_polygon(Vector2(float(x) + 0.5, float(y) + 0.5), poly):
				img.set_pixel(x, y, color)


func _us_flag_image() -> Image:
	var hgt := 416      # 13 stripes x 32 px
	var img := Image.create_empty(790, hgt, false, Image.FORMAT_RGB8)
	img.fill(Color(0.96, 0.96, 0.95))
	for s in range(0, 13, 2):
		img.fill_rect(Rect2i(0, s * 32, 790, 32), Color(0.698, 0.132, 0.203))
	img.fill_rect(Rect2i(0, 0, 316, 7 * 32), Color(0.06, 0.09, 0.27))
	for row in range(9):
		for col in range(11):
			if (row + col) % 2 != 0:
				continue
			var c := Vector2(float(col + 1) * 316.0 / 12.0, float(row + 1) * 224.0 / 10.0)
			var star := PackedVector2Array()
			for k in range(10):
				star.append(c + Vector2.UP.rotated(float(k) * PI / 5.0) * (12.8 if k % 2 == 0 else 4.9))
			_fill_poly(img, star, Color(0.96, 0.96, 0.95))
	return img


func _oregon_flag_image() -> Image:
	# Simplified obverse: lettering, eagle, escutcheon ringed by 33 stars, and the 1859 statehood date.
	var navy := Color(0.0, 0.12, 0.40)
	var gold := Color(0.98, 0.80, 0.16)
	var img := Image.create_empty(500, 300, false, Image.FORMAT_RGB8)
	img.fill(navy)
	_draw_text(img, "STATE OF OREGON", 250, 18, 4, gold)
	_draw_text(img, "1859", 250, 250, 5, gold)
	_fill_poly(img, PackedVector2Array([
		Vector2(180, 62), Vector2(228, 74), Vector2(243, 66), Vector2(250, 58), Vector2(257, 66), Vector2(272, 74),
		Vector2(320, 62), Vector2(284, 92), Vector2(262, 94), Vector2(250, 104), Vector2(238, 94), Vector2(216, 92),
	]), gold)
	var shield := PackedVector2Array([
		Vector2(-46, -58), Vector2(-20, -52), Vector2(0, -58), Vector2(20, -52), Vector2(46, -58),
		Vector2(48, 14), Vector2(34, 40), Vector2(0, 60), Vector2(-34, 40), Vector2(-48, 14),
	])
	var c := Vector2(250, 168)
	_fill_poly(img, Transform2D(0.0, c) * shield, gold)
	_fill_poly(img, Transform2D(0.0, Vector2(0.88, 0.88), 0.0, c) * shield, navy)
	img.fill_rect(Rect2i(209, 166, 82, 5), gold)
	_fill_poly(img, PackedVector2Array([Vector2(212, 164), Vector2(228, 138), Vector2(238, 152), Vector2(250, 130), Vector2(270, 164)]), gold)
	var sun := PackedVector2Array()
	for k in range(16):
		sun.append(Vector2(274, 134) + Vector2.UP.rotated(float(k) * TAU / 16.0) * 8.0)
	_fill_poly(img, sun, gold)
	img.fill_rect(Rect2i(247, 180, 6, 32), gold)        # sheaf, plough and pickaxe reduced to a crossed emblem
	_fill_poly(img, PackedVector2Array([Vector2(226, 184), Vector2(232, 180), Vector2(274, 206), Vector2(268, 210)]), gold)
	_fill_poly(img, PackedVector2Array([Vector2(274, 184), Vector2(268, 180), Vector2(226, 206), Vector2(232, 210)]), gold)
	for k in range(33):
		var a := lerpf(-0.80 * PI, 0.80 * PI, float(k) / 32.0) + PI * 0.5
		var p := c + Vector2(cos(a) * 76.0, sin(a) * 70.0)
		img.fill_rect(Rect2i(int(p.x) - 2, int(p.y) - 2, 4, 4), gold)
	return img


func _draw_text(img: Image, text: String, center_x: int, top: int, px: int, color: Color) -> void:
	var x := center_x - (text.length() * 6 - 1) * px / 2
	for ch in text:
		var rows: Array = GLYPHS.get(ch, [])
		for r in range(rows.size()):
			for bit in range(5):
				if (int(rows[r]) >> (4 - bit)) & 1:
					img.fill_rect(Rect2i(x + bit * px, top + r * px, px, px), color)
		x += 6 * px


func _build_facade_lights() -> void:
	_sconce_lens_mat = _solid_mat(Color(1.0, 0.86, 0.66), 0.3, 0.0)
	_sconce_lens_mat.emission_enabled = true
	_sconce_lens_mat.emission = Color(1.0, 0.78, 0.50)
	_sconce_lens_mat.emission_energy_multiplier = 0.0
	# Planter uplight washing the brick front, and a sconce on the brick pier between the two bay doors.
	_add_facade_light("Brick_Front_Uplight", Vector3(-26.55, _z0 + 0.74, 3.6), Vector3(-25.48, _z0 + 4.4, 3.6), 3.0, 11.0, 62.0)
	_add_facade_light("Bay_Apron_Sconce", Vector3(-17.92, _z0 + 5.05, -7.42), Vector3(-22.4, _z0 + 0.1, -7.42), 5.0, 14.0, 58.0)


func _add_facade_light(light_name: String, pos: Vector3, target: Vector3, peak: float, reach: float, angle: float) -> void:
	var holder := Node3D.new()
	holder.name = light_name
	# -Z aims along the beam, which is what SpotLight3D expects.
	holder.transform = Transform3D(Basis.looking_at(target - pos, Vector3.UP), pos)
	add_child(holder)
	var body := BoxMesh.new()
	body.size = Vector3(0.26, 0.16, 0.20)
	_add_mesh(holder, body, _bronze_mat, Vector3(0.0, 0.0, 0.12), 120.0)
	var lens := BoxMesh.new()
	lens.size = Vector3(0.22, 0.12, 0.01)
	_add_mesh(holder, lens, _sconce_lens_mat, Vector3(0.0, 0.0, 0.015), 120.0)
	var sl := SpotLight3D.new()
	sl.light_color = Color(1.0, 0.80, 0.56)
	sl.light_energy = 0.0
	sl.spot_range = reach
	sl.spot_angle = angle
	sl.spot_attenuation = 1.1
	sl.spot_angle_attenuation = 0.8
	sl.shadow_enabled = false
	sl.visible = false
	holder.add_child(sl)
	_facade_lights.append(sl)
	_facade_peak.append(peak)


func _update_facade_lights(night: float) -> void:
	var k := smoothstep(0.15, 0.80, night)
	for i in range(_facade_lights.size()):
		_facade_lights[i].light_energy = _facade_peak[i] * k
		_facade_lights[i].visible = k > 0.001
	if _sconce_lens_mat != null:
		_sconce_lens_mat.emission_energy_multiplier = 2.5 * k


# =============================================================================
# 4. CROWS
# =============================================================================

func _bird_mesh() -> ArrayMesh:
	# 4 triangles, 1.0 m wingspan, nose toward -Z: an inner and an outer triangle per swept wing.
	var verts := PackedVector3Array()
	var norms := PackedVector3Array()
	for side: float in [-1.0, 1.0]:
		var nose := Vector3(0.0, 0.0, -0.20)
		var tail := Vector3(0.0, 0.0, 0.26)
		var wrist := Vector3(side * 0.24, 0.0, -0.13)
		var tip := Vector3(side * 0.50, 0.0, 0.10)
		verts.append_array(PackedVector3Array([nose, wrist, tail, wrist, tip, tail.lerp(wrist, 0.45)]))
	for i in range(verts.size()):
		norms.append(Vector3.UP)
	var arr: Array = []
	arr.resize(Mesh.ARRAY_MAX)
	arr[Mesh.ARRAY_VERTEX] = verts
	arr[Mesh.ARRAY_NORMAL] = norms
	var sh := Shader.new()
	sh.code = BIRD_SHADER
	var mat := ShaderMaterial.new()
	mat.shader = sh
	var m := ArrayMesh.new()
	m.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arr)
	m.surface_set_material(0, mat)
	return m


func _build_birds() -> void:
	# [centre x, centre z, bird count]
	var haunts: Array[Array] = [
		[-8.0, 2.0, 5],         # Station 9
		[-36.0, -70.0, 5],      # SE Cesar E Chavez Blvd
		[-300.0, -1150.0, 4],   # Laurelhurst Park
	]
	var rng := RandomNumberGenerator.new()
	rng.seed = 1706
	var bounds := AABB()
	for h in haunts:
		var ground := _ground(float(h[0]), float(h[1]))
		for i in range(int(h[2])):
			var figure8 := i % 2 == 0
			var rx := rng.randf_range(34.0, 58.0) if figure8 else rng.randf_range(18.0, 34.0)
			var rz := rng.randf_range(24.0, 38.0) if figure8 else rx * rng.randf_range(0.80, 1.0)
			var bird := {
				"center": Vector3(float(h[0]) + rng.randf_range(-14.0, 14.0), ground + rng.randf_range(24.0, 43.0), float(h[1]) + rng.randf_range(-14.0, 14.0)),
				"rx": rx, "rz": rz, "figure8": figure8,
				"heading": rng.randf_range(0.0, TAU),
				"t": rng.randf_range(0.0, TAU),
				"speed": rng.randf_range(7.0, 10.0),
				"phase": rng.randf_range(0.0, TAU),
				"size": rng.randf_range(0.90, 1.12),
			}
			var box := AABB(bird["center"], Vector3.ZERO).grow(maxf(rx, rz) + 4.0)
			bounds = box if _birds.is_empty() else bounds.merge(box)
			_birds.append(bird)
	assert(_birds.size() == BIRD_COUNT)

	_birds_mm = MultiMesh.new()
	_birds_mm.transform_format = MultiMesh.TRANSFORM_3D
	_birds_mm.use_custom_data = true
	_birds_mm.mesh = _bird_mesh()
	_birds_mm.instance_count = _birds.size()
	_birds_node = MultiMeshInstance3D.new()
	_birds_node.name = "Portland_Crows"
	_birds_node.multimesh = _birds_mm
	_birds_node.custom_aabb = bounds
	_birds_node.layers = LAYER_NO_MIRRORS
	_birds_node.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	add_child(_birds_node)


func _update_birds(delta: float, night: float) -> void:
	if _birds_node == null:
		return
	_birds_node.visible = night < 0.60 and _wx_float("rain_intensity", 0.0) < 0.50
	if not _birds_node.visible:
		return
	for i in range(_birds.size()):
		var b := _birds[i]
		var t: float = b["t"]
		var rx: float = b["rx"]
		var rz: float = b["rz"]
		var ph: float = b["phase"]
		# Position plus first and second derivatives of the loop, for heading and bank angle.
		var pos: Vector3
		var vel: Vector3
		var acc: Vector3
		if b["figure8"]:
			pos = Vector3(rx * sin(t), 0.0, rz * 0.5 * sin(2.0 * t))
			vel = Vector3(rx * cos(t), 0.0, rz * cos(2.0 * t))
			acc = Vector3(-rx * sin(t), 0.0, -2.0 * rz * sin(2.0 * t))
		else:
			pos = Vector3(rx * cos(t), 0.0, rz * sin(t))
			vel = Vector3(-rx * sin(t), 0.0, rz * cos(t))
			acc = Vector3(-rx * cos(t), 0.0, -rz * sin(t))
		var rate := maxf(vel.length(), 1.0)
		var speed: float = b["speed"]
		b["t"] = fmod(t + delta * speed / rate, TAU)

		var dir := vel / rate
		var curvature := acc.dot(Vector3.UP.cross(dir)) / (rate * rate)     # positive = turning left
		var bank := clampf(atan(speed * speed * curvature / 9.81), -0.65, 0.65)
		var turn := Basis(Vector3.UP, float(b["heading"]))
		var size: float = b["size"]
		var orient := turn * Basis.looking_at(dir, Vector3.UP) * Basis(Vector3.BACK, bank) * Basis.from_scale(Vector3.ONE * size)
		var bob := 1.4 * sin(_clock * 0.21 + ph)
		_birds_mm.set_instance_transform(i, Transform3D(orient, Vector3(b["center"]) + turn * pos + Vector3.UP * bob))

		# Mostly gliding with a slight dihedral, broken up by short bursts of wingbeats.
		var burst := smoothstep(0.35, 0.90, sin(_clock * 0.37 + ph * 2.0))
		var wing := 0.20 + 0.04 * sin(_clock * 1.7 + ph) + burst * 0.48 * sin(_clock * 15.0 + ph)
		_birds_mm.set_instance_custom_data(i, Color(wing, 0.0, 0.0, 0.0))
