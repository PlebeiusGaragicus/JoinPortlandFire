class_name PortlandMonumentsV15
extends Node3D
## V15-C3: Coe Circle (NE Cesar E Chavez Blvd & NE Glisan St) with the gilded Joan of Arc, and the 1910 Laurelhurst gates.
##
## Positions come from survey data, not from the old placeholder:
##   circle   centroid of OSM way 142981974 (61 points, radius 29.2 m; the carriageway centreline runs at 33.6 m)
##   statue   where three Street View bearings cross: 12.6 m south-west of the centre. It faces south.
##   gates    39th just north of Stark (photograph GPS), Burnside and Glisan just east of 32nd. The fourth site, Peerless
##            at Sandy, lies outside the terrain and is left out.
##
## Usage, after landmarks_v4.glb is in world_root:
##   var monuments := PortlandMonumentsV15.new()
##   add_child(monuments)
##   monuments.setup(world_data, weather_ctrl, world_root)

const GLB := "res://assets_v4/v15_coe_circle_monument.glb"

# V15C_02 Coe Circle lawn shader — kills the corduroy diagonal mowing stripes by blending the baked
# albedo 75% toward a neutral PNW turf tone and layering 3 octaves of value noise for natural variation.
const COE_LAWN_SHADER := """shader_type spatial;
render_mode cull_back, specular_schlick_ggx;

uniform sampler2D albedo_tex : source_color, filter_linear_mipmap;
uniform sampler2D normal_tex : hint_normal, filter_linear_mipmap;
uniform float stripe_reduction : hint_range(0.0, 1.0) = 0.75;
uniform float noise_scale = 48.0;
uniform vec3 neutral_turf : source_color = vec3(0.285, 0.38, 0.18);

float _h12(vec2 p) {
	p = fract(p * vec2(443.897, 441.423));
	p += dot(p, p.yx + 19.19);
	return fract((p.x + p.y) * p.x);
}

float _vnoise(vec2 p) {
	vec2 i = floor(p);
	vec2 f = fract(p);
	vec2 u = f * f * (3.0 - 2.0 * f);
	return mix(mix(_h12(i), _h12(i + vec2(1.0, 0.0)), u.x),
			mix(_h12(i + vec2(0.0, 1.0)), _h12(i + vec2(1.0, 1.0)), u.x), u.y);
}

void fragment() {
	vec3 base = texture(albedo_tex, UV).rgb;
	float lum = dot(base, vec3(0.299, 0.587, 0.114));
	vec3 neutral = mix(neutral_turf * (0.55 + lum), vec3(lum), 0.42);
	vec3 soft = mix(base, neutral, stripe_reduction);
	vec2 wp = UV * noise_scale;
	float n1 = _vnoise(wp);
	float n2 = _vnoise(wp * 3.3 + vec2(11.7, 5.1));
	float n3 = _vnoise(wp * 9.1 + vec2(-3.4, 8.9));
	float v = n1 * 0.55 + n2 * 0.28 + n3 * 0.17;
	soft *= 0.88 + 0.22 * v;
	soft.g *= mix(0.97, 1.05, v);
	ALBEDO = soft;
	NORMAL_MAP = texture(normal_tex, UV).xyz;
	ROUGHNESS = 0.87 + 0.09 * (1.0 - v);
	METALLIC = 0.0;
}
"""

const CIRCLE := Vector2(-51.27, -1755.21)        # Godot X, Z
const STATUE := Vector2(-53.05, -1742.76)
const KERB_R := 29.2
# Printed by build_v15_coe_circle_statue.py. The island mesh carries the real slope, so it hangs from the DEM at the centre.
const ISLAND_DATUM := 1.710
const BED_PAD := 1.411
const PEDESTAL_H := 3.06
const LAMP_R := 5.6
const LAMP_GLOBE_Y := 3.54
const GATE_GROUND := 0.45                         # pavement level inside the gate mesh, above its footing
const GATE_SPAN := 3.75

# Main pier X, Z, yaw (degrees; the footway arch runs along local +X), pavement height above the DEM there
# V15C_03 fix: Chavez_Stark_E/W yaws flipped so the arch span points inward over the Chavez sidewalk
# boulevard entrance, not sideways into the brown residential front yard / PGE utility pole.
const GATES: Array[Dictionary] = [
	{"name": "Chavez_Stark_E", "x": -46.55, "z": -974.0, "yaw": 180.0, "lift": 0.22},
	{"name": "Chavez_Stark_W", "x": -63.45, "z": -974.0, "yaw": 0.0, "lift": 0.2},
	{"name": "Burnside_32nd_N", "x": -717.0, "z": -1365.85, "yaw": 90.0, "lift": 0.22},
	{"name": "Burnside_32nd_S", "x": -717.0, "z": -1350.95, "yaw": -90.0, "lift": 0.4},
	{"name": "Glisan_32nd_N", "x": -717.0, "z": -1763.95, "yaw": 90.0, "lift": 0.165},
	{"name": "Glisan_32nd_S", "x": -717.0, "z": -1751.05, "yaw": -90.0, "lift": 0.125},
]

# V15C_03 gate-footprint clearance check: main pier half 0.7, secondary pier at +3.75 local X.
# A gate rect local X in [-0.70, 4.30], local Z in [-0.70, 0.70] covers both piers and the arch lintel.
const GATE_RECT_LX_MIN := -0.70
const GATE_RECT_LX_MAX := 4.30
const GATE_RECT_LZ_MIN := -0.70
const GATE_RECT_LZ_MAX := 0.70
const GATE_PROP_CLEAR_M := 2.50                    # hide any overlapping legacy prop/newspaper box within this

const LAYER_GROUND := 1
const LAYER_WALL := 2
const LAYER_VEHICLE := 4
const LAYER_STREET := 16
const KERB_SEGMENTS := 72
const LIGHT_RANGE_M := 320.0                      # lights go out beyond this; the lit globes stay
const TICK := 0.25

var world_data: WorldData
var weather_ctrl: WeatherLightingController
var legacy_surfaces_hidden := 0
var legacy_nodes_hidden := 0

var _root: Node3D
var _parts := {}                                  # node name in the GLB -> Mesh
var _circle_y := 0.0
var _statue_y := 0.0
var _globe_mat: StandardMaterial3D
var _gold_mat: StandardMaterial3D
var _lawn_mat: ShaderMaterial
var _lamp_lights: Array[OmniLight3D] = []
var _gate_lights: Array[OmniLight3D] = []
var _floods: Array[SpotLight3D] = []
var _guard: StaticBody3D
var _guard_open_to_player := false
var _colliders := 0
var _tris := {}
var _blank: ShaderMaterial
var _t := 0.0
var _night := -1.0
var _wet := -1.0


func setup(wd: WorldData, wx: WeatherLightingController, world_root: Node3D = null) -> void:
	if _root != null:
		return
	name = "Portland_Monuments_V15"
	world_data = wd
	weather_ctrl = wx
	_circle_y = wd.sample_height(CIRCLE.x, CIRCLE.y)
	_statue_y = _circle_y - ISLAND_DATUM + BED_PAD
	if not _load_parts():
		return                                    # keep the placeholder rather than leave the circle empty
	_root = Node3D.new()
	_root.name = "Monuments"
	add_child(_root)
	_hide_legacy(world_root if world_root != null else get_parent())
	_build_circle()
	for g: Dictionary in GATES:
		_build_gate(g)
	_refresh(true)


## Centre of the roundabout island, at ground level.
func get_coe_circle_pos() -> Vector3:
	return Vector3(CIRCLE.x, _circle_y, CIRCLE.y)


## Foot of the pedestal.
func get_statue_pos() -> Vector3:
	return Vector3(STATUE.x, _statue_y, STATUE.y)


func get_monument_stats() -> Dictionary:
	var placed := 0
	for c: Node in _root.find_children("*", "MeshInstance3D", true, false) if _root else []:
		placed += int(_tris.get((c as MeshInstance3D).mesh, 0))
	var unique := 0
	for m: Mesh in _tris:
		unique += int(_tris[m])
	return {
		"coe_circle_pos": get_coe_circle_pos(), "statue_pos": get_statue_pos(), "island_radius_m": KERB_R,
		"statue_top_y": _statue_y + PEDESTAL_H + 4.88, "gates": GATES.size() if _root else 0, "lamps": _lamp_lights.size(),
		"unique_tris": unique, "placed_tris": placed, "lights": _lamp_lights.size() + _gate_lights.size() + _floods.size(),
		"collision_shapes": _colliders, "legacy_surfaces_hidden": legacy_surfaces_hidden, "legacy_nodes_hidden": legacy_nodes_hidden,
		"loaded": _root != null,
	}


# --- assets ------------------------------------------------------------------------------------------------------------

func _load_parts() -> bool:
	if not ResourceLoader.exists(GLB):
		push_warning("PortlandMonumentsV15: missing " + GLB + " (run scripts/build_v15_coe_circle_statue.py and import)")
		return false
	var ps := load(GLB) as PackedScene
	if ps == null:
		return false
	var inst := ps.instantiate()
	for n: Node in inst.find_children("*", "MeshInstance3D", true, false):
		_parts[String(n.name)] = (n as MeshInstance3D).mesh
	inst.free()
	for want: String in ["JoanOfArc_Statue", "CoeCircle_Pedestal", "CoeCircle_Island", "Heritage_Lamp", "Laurelhurst_Gate_Pier"]:
		if not _parts.has(want):
			push_warning("PortlandMonumentsV15: " + GLB + " has no " + want)
			return false
		var mesh := _parts[want] as Mesh
		var n := 0
		for s in range(mesh.get_surface_count()):
			n += (mesh as ArrayMesh).surface_get_array_index_len(s) / 3
			var mat := mesh.surface_get_material(s) as StandardMaterial3D
			if mat == null:
				continue
			# Own copies: both are driven at run time
			if mat.resource_name == "Heritage_Lamp_Globe" and _globe_mat == null:
				_globe_mat = mat.duplicate() as StandardMaterial3D
				_globe_mat.emission_enabled = true
				_globe_mat.emission = Color(1.0, 0.74, 0.42)
			elif mat.resource_name == "JoanOfArc_GildedBronze":
				_gold_mat = mat.duplicate() as StandardMaterial3D
			elif mat.resource_name == "Coe_Lawn_Turf" and _lawn_mat == null:
				# V15C_02: wrap baked albedo/normal in a desaturating shader to kill corduroy stripes
				var sh := Shader.new()
				sh.code = COE_LAWN_SHADER
				_lawn_mat = ShaderMaterial.new()
				_lawn_mat.shader = sh
				_lawn_mat.set_shader_parameter("albedo_tex", mat.albedo_texture)
				_lawn_mat.set_shader_parameter("normal_tex", mat.normal_texture)
				_lawn_mat.set_shader_parameter("stripe_reduction", 0.75)
				_lawn_mat.set_shader_parameter("noise_scale", 54.0)
				_lawn_mat.set_shader_parameter("neutral_turf", Color(0.285, 0.38, 0.18))
		_tris[mesh] = n
	return true


func _place(part: String, xf: Transform3D, label: String, range_end: float, parent: Node3D) -> MeshInstance3D:
	var mi := MeshInstance3D.new()
	mi.name = label
	mi.mesh = _parts[part]
	mi.transform = xf
	if range_end > 0.0:
		mi.visibility_range_end = range_end
		mi.visibility_range_end_margin = range_end * 0.08
	for s in range(mi.mesh.get_surface_count()):
		var mat := mi.mesh.surface_get_material(s)
		if mat == null:
			continue
		if mat.resource_name == "Heritage_Lamp_Globe":
			mi.set_surface_override_material(s, _globe_mat)
		elif mat.resource_name == "JoanOfArc_GildedBronze":
			mi.set_surface_override_material(s, _gold_mat)
		elif mat.resource_name == "Coe_Lawn_Turf" and _lawn_mat != null:
			mi.set_surface_override_material(s, _lawn_mat)
	parent.add_child(mi)
	return mi


# --- the old placeholder -----------------------------------------------------------------------------------------------

func _hide_legacy(world: Node) -> void:
	## landmarks_v4.glb keeps its Coe Circle blocks and the Laurelhurst pond in one mesh, so only surfaces whose material
	## is named Coe_* go. A mesh that is nothing but Coe Circle, and stands there, is hidden whole.
	## V15C_03 also hides any small loose prop (newspaper box, paper drift, signage clutter) whose world-space
	## AABB center sits within GATE_PROP_CLEAR_M of any Laurelhurst gate footprint rect.
	if world == null:
		return
	for n: Node in world.find_children("*", "MeshInstance3D", true, false):
		var mi := n as MeshInstance3D
		if mi.mesh == null or is_ancestor_of(mi):
			continue
		var named := "coe" in mi.name.to_lower() or "joanofarc" in mi.name.to_lower()
		var hits: Array[int] = []
		for s in range(mi.mesh.get_surface_count()):
			var mat := mi.mesh.surface_get_material(s)
			if mat != null and mat.resource_name.begins_with("Coe_"):
				hits.append(s)
		if hits.size() == mi.mesh.get_surface_count() or (hits.is_empty() and named and _stands_on_circle(mi)):
			mi.visible = false
			legacy_nodes_hidden += 1
			continue
		for s in hits:
			if _blank == null:
				var sh := Shader.new()
				sh.code = "shader_type spatial;\nrender_mode unshaded, shadows_disabled;\nvoid fragment() { discard; }\n"
				_blank = ShaderMaterial.new()
				_blank.shader = sh
			mi.set_surface_override_material(s, _blank)
			legacy_surfaces_hidden += 1
		if mi.visible and _prop_overlaps_any_gate(mi):
			mi.visible = false
			legacy_nodes_hidden += 1


func _prop_overlaps_any_gate(mi: MeshInstance3D) -> bool:
	## True when a small prop (newspaper box, paper drift, signage, bike rack, newsrack) sits under a gate arch
	## or within GATE_PROP_CLEAR_M of any gate pier. Keeps large buildings / road decks untouched.
	var mesh_aabb := mi.mesh.get_aabb()
	if maxf(mesh_aabb.size.x, mesh_aabb.size.z) > 3.2:
		return false                                  # too big to be a street prop
	var lower := mi.name.to_lower()
	var name_hits := false
	for token: String in ["news", "paper", "rack", "box", "trash", "bin", "drift", "vendor", "kiosk"]:
		if token in lower:
			name_hits = true
			break
	if not name_hits and maxf(mesh_aabb.size.x, mesh_aabb.size.z) > 1.8:
		return false                                  # unnamed and not clearly a small prop
	var xf := Transform3D.IDENTITY
	var at: Node = mi
	while at is Node3D:
		xf = (at as Node3D).transform * xf
		at = at.get_parent()
	var c := (xf * mesh_aabb).get_center()
	for g: Dictionary in GATES:
		if _point_to_gate_rect(c.x, c.z, float(g["x"]), float(g["z"]), float(g["yaw"])) <= GATE_PROP_CLEAR_M:
			return true
	return false


static func _point_to_gate_rect(px: float, pz: float, gx: float, gz: float, gyaw_deg: float) -> float:
	var yaw := deg_to_rad(gyaw_deg)
	var co := cos(yaw)
	var si := sin(yaw)
	var dx := px - gx
	var dz := pz - gz
	var lx := co * dx + si * dz
	var lz := -si * dx + co * dz
	var cx := clampf(lx, GATE_RECT_LX_MIN, GATE_RECT_LX_MAX)
	var cz := clampf(lz, GATE_RECT_LZ_MIN, GATE_RECT_LZ_MAX)
	return Vector2(lx - cx, lz - cz).length()


func _stands_on_circle(mi: MeshInstance3D) -> bool:
	var xf := Transform3D.IDENTITY
	var at: Node = mi
	while at is Node3D:
		xf = (at as Node3D).transform * xf
		at = at.get_parent()
	var box := xf * mi.mesh.get_aabb()
	var c := box.get_center()
	return Vector2(c.x, c.z).distance_to(CIRCLE) < 18.0 and maxf(box.size.x, box.size.z) < 80.0


# --- Coe Circle --------------------------------------------------------------------------------------------------------

func _build_circle() -> void:
	var hub := Node3D.new()
	hub.name = "Coe_Circle"
	_root.add_child(hub)
	var island_at := Vector3(CIRCLE.x, _circle_y - ISLAND_DATUM, CIRCLE.y)
	_place("CoeCircle_Island", Transform3D(Basis.IDENTITY, island_at), "CoeCircle_Island", 1600.0, hub)
	var foot := get_statue_pos() - Vector3(0.0, 0.03, 0.0)
	_place("CoeCircle_Pedestal", Transform3D(Basis.IDENTITY, foot), "CoeCircle_Pedestal", 1200.0, hub)
	_place("JoanOfArc_Statue", Transform3D(Basis.IDENTITY, foot + Vector3(0.0, PEDESTAL_H, 0.0)), "JoanOfArc_Statue", 1200.0, hub)

	var island := _island_surface(island_at)
	var turf: PackedVector3Array = island["faces"]
	var kerb: PackedFloat32Array = island["kerb"]

	# Turf, apron and bark are walked on as they are drawn
	var ground := _body("Turf_Collider", LAYER_GROUND, hub)
	var tri := ConcavePolygonShape3D.new()
	tri.backface_collision = true
	tri.set_faces(turf)
	_shape(ground, tri, Transform3D.IDENTITY)

	# Kerb: the real 16 cm stone, which boots step over. Engine 9's belly clears it too, so a second rail at bumper height
	# stops vehicles there. The player is excused from that one (_open_guard).
	var stone := _body("Kerb_Collider", LAYER_STREET, hub)
	_guard = _body("Kerb_Vehicle_Rail", LAYER_VEHICLE, hub)
	var seg := TAU * KERB_R / KERB_SEGMENTS + 0.06
	for i in range(KERB_SEGMENTS):
		var a := (i + 0.5) * TAU / KERB_SEGMENTS
		var top := (kerb[i] + kerb[(i + 1) % KERB_SEGMENTS]) * 0.5
		var b := Basis(Vector3.UP, -a)            # local X points outward
		var at := Vector3(CIRCLE.x + cos(a) * (KERB_R - 0.14), top, CIRCLE.y + sin(a) * (KERB_R - 0.14))
		_shape(stone, _box(Vector3(0.28, 0.60, seg)), Transform3D(b, at - Vector3(0.0, 0.30, 0.0)))
		_shape(_guard, _box(Vector3(0.28, 0.80, seg)), Transform3D(b, at + Vector3(0.0, 0.70, 0.0)))

	# Pedestal: three steps, shaft with cornice, and the bronze itself for hose streams and ladders
	var ped := _body("Pedestal_Collider", LAYER_WALL, hub)
	for st: Array in [[2.56, 3.87, 0.0, 0.20], [2.16, 3.47, 0.20, 0.38], [1.78, 3.09, 0.38, 0.56], [1.38, 2.69, 0.56, 2.60], [1.59, 2.90, 2.60, 3.06],
			[1.05, 2.40, 3.06, 5.30], [0.55, 0.70, 5.30, 6.40]]:
		var y0: float = st[2]
		var y1: float = st[3]
		_shape(ped, _box(Vector3(st[0], y1 - y0, st[1])), Transform3D(Basis.IDENTITY, foot + Vector3(0.0, (y0 + y1) * 0.5, 0.0)))

	var posts := _body("Lamp_Colliders", LAYER_STREET, hub)
	for i in range(4):
		var a := PI * 0.25 + i * PI * 0.5
		var x := STATUE.x + cos(a) * LAMP_R
		var z := STATUE.y + sin(a) * LAMP_R
		var base := Vector3(x, _height_on(turf, x, z, _statue_y) - 0.03, z)
		# Arms square to the line from the statue, so neither globe stands in front of the other
		_place("Heritage_Lamp", Transform3D(Basis(Vector3.UP, PI * 0.5 - a), base), "Heritage_Lamp_%d" % i, 420.0, hub)
		var cyl := CylinderShape3D.new()
		cyl.radius = 0.16
		cyl.height = 3.6
		_shape(posts, cyl, Transform3D(Basis.IDENTITY, base + Vector3(0.0, 1.8, 0.0)))
		_lamp_lights.append(_omni(base + Vector3(0.0, LAMP_GLOBE_Y, 0.0), 10.0, hub))

	# Three narrow floods in the planting, aimed at horse, rider and standard
	for f: Array in [[Vector3(3.4, 0.25, 2.6), 5.0], [Vector3(-3.3, 0.25, 2.9), 5.2], [Vector3(0.9, 0.25, -4.0), 5.4]]:
		var sp := SpotLight3D.new()
		sp.name = "Statue_Flood_%d" % _floods.size()
		hub.add_child(sp)
		var at: Vector3 = get_statue_pos() + f[0]
		sp.look_at_from_position(at, get_statue_pos() + Vector3(0.0, float(f[1]), 0.0), Vector3.UP)
		sp.light_color = Color(1.0, 0.83, 0.55)
		sp.spot_range = 11.0
		sp.spot_angle = 27.0
		sp.spot_attenuation = 0.8
		sp.light_specular = 1.3
		_fade(sp)
		_floods.append(sp)


func _island_surface(at: Vector3) -> Dictionary:
	## Collision faces of everything but the foliage, in world space, and the kerb height at each of its 72 corners.
	var mesh := _parts["CoeCircle_Island"] as Mesh
	var faces := PackedVector3Array()
	var kerb := PackedFloat32Array()
	kerb.resize(KERB_SEGMENTS)
	kerb.fill(-INF)
	for s in range(mesh.get_surface_count()):
		var mat := mesh.surface_get_material(s)
		var nm := mat.resource_name if mat else ""
		if nm == "Coe_Foliage":
			continue
		var arr := mesh.surface_get_arrays(s)
		var v: PackedVector3Array = arr[Mesh.ARRAY_VERTEX]
		var ix: PackedInt32Array = arr[Mesh.ARRAY_INDEX]
		for i in ix:
			faces.append(v[i] + at)
		if nm == "Coe_Basalt_Curb":
			for p in v:
				if Vector2(p.x, p.z).length() > KERB_R - 0.05:
					var k := posmod(roundi(atan2(p.z, p.x) / TAU * KERB_SEGMENTS), KERB_SEGMENTS)
					kerb[k] = maxf(kerb[k], p.y + at.y)
	return {"faces": faces, "kerb": kerb}


static func _height_on(faces: PackedVector3Array, x: float, z: float, fallback: float) -> float:
	var best := -INF
	var p := Vector2(x, z)
	for i in range(0, faces.size(), 3):
		var a := faces[i]
		var b := faces[i + 1]
		var c := faces[i + 2]
		if x < minf(a.x, minf(b.x, c.x)) or x > maxf(a.x, maxf(b.x, c.x)) or z < minf(a.z, minf(b.z, c.z)) or z > maxf(a.z, maxf(b.z, c.z)):
			continue
		var hit: Variant = Geometry3D.ray_intersects_triangle(Vector3(p.x, 1000.0, p.y), Vector3.DOWN, a, b, c)
		if hit != null:
			best = maxf(best, (hit as Vector3).y)
	return best if best > -INF else fallback


# --- Laurelhurst gates -------------------------------------------------------------------------------------------------

func _build_gate(g: Dictionary) -> void:
	var x: float = g["x"]
	var z: float = g["z"]
	var xf := Transform3D(Basis(Vector3.UP, deg_to_rad(float(g["yaw"]))), Vector3(x, world_data.sample_height(x, z) + float(g["lift"]) - GATE_GROUND, z))
	var hub := Node3D.new()
	hub.name = "Laurelhurst_Gate_" + String(g["name"])
	_root.add_child(hub)
	_place("Laurelhurst_Gate_Pier", xf, "Laurelhurst_Gate_Pier", 700.0, hub)
	var body := _body("Gate_Collider", LAYER_WALL, hub)
	_shape(body, _box(Vector3(1.37, 1.05, 1.37)), xf * Transform3D(Basis.IDENTITY, Vector3(0.0, 0.525, 0.0)))
	_shape(body, _box(Vector3(1.24, 4.15, 1.24)), xf * Transform3D(Basis.IDENTITY, Vector3(0.0, 3.12, 0.0)))
	_shape(body, _box(Vector3(0.89, 1.05, 0.89)), xf * Transform3D(Basis.IDENTITY, Vector3(GATE_SPAN, 0.525, 0.0)))
	_shape(body, _box(Vector3(0.75, 2.85, 0.75)), xf * Transform3D(Basis.IDENTITY, Vector3(GATE_SPAN, 2.47, 0.0)))
	_shape(body, _box(Vector3(2.90, 0.70, 0.56)), xf * Transform3D(Basis.IDENTITY, Vector3(1.99, 3.58, 0.0)))
	_gate_lights.append(_omni(xf * Vector3(0.0, 4.05, 1.25), 6.5, hub))


# --- small builders ----------------------------------------------------------------------------------------------------

func _body(label: String, layer: int, parent: Node3D) -> StaticBody3D:
	var b := StaticBody3D.new()
	b.name = label
	b.collision_layer = layer
	b.collision_mask = 0
	parent.add_child(b)
	return b


func _shape(body: StaticBody3D, shape: Shape3D, xf: Transform3D) -> void:
	var c := CollisionShape3D.new()
	c.shape = shape
	c.transform = xf
	body.add_child(c)
	_colliders += 1


static func _box(size: Vector3) -> BoxShape3D:
	var s := BoxShape3D.new()
	s.size = size
	return s


func _omni(at: Vector3, reach: float, parent: Node3D) -> OmniLight3D:
	var o := OmniLight3D.new()
	o.position = at
	o.light_color = Color(1.0, 0.76, 0.46)
	o.omni_range = reach
	o.omni_attenuation = 1.3
	_fade(o)
	parent.add_child(o)
	return o


static func _fade(l: Light3D) -> void:
	l.shadow_enabled = false
	l.visible = false
	l.light_energy = 0.0
	l.distance_fade_enabled = true
	l.distance_fade_begin = 180.0
	l.distance_fade_length = 90.0


# --- night and rain ----------------------------------------------------------------------------------------------------

func _process(delta: float) -> void:
	if _root == null:
		return
	_t += delta
	if _t < TICK:
		return
	_t = 0.0
	if not _guard_open_to_player:
		_open_guard()
	_refresh(false)


func _open_guard() -> void:
	for p: Node in get_tree().get_nodes_in_group(&"touch_player"):
		if p is PhysicsBody3D:
			(p as PhysicsBody3D).add_collision_exception_with(_guard)
			_guard_open_to_player = true


func _refresh(force: bool) -> void:
	var night := clampf(weather_ctrl.night_factor, 0.0, 1.0) if weather_ctrl else 0.0
	var wet := clampf(weather_ctrl.road_wetness, 0.0, 1.0) if weather_ctrl else 0.0
	var cam := get_viewport().get_camera_3d() if is_inside_tree() else null
	var at := cam.global_position if cam else Vector3.INF
	if force or absf(night - _night) > 0.004:
		_night = night
		_globe_mat.emission_energy_multiplier = lerpf(0.04, 3.6, smoothstep(0.12, 0.70, night))
	if force or absf(wet - _wet) > 0.01:
		_wet = wet
		_gold_mat.roughness = lerpf(1.0, 0.70, wet)      # multiplies the baked roughness: wet leaf takes a harder shine
	# The floods come up with the last of the sun, ahead of the street lamps
	var lamp := smoothstep(0.12, 0.70, night)
	var flood := smoothstep(0.03, 0.50, night)
	var near := cam == null or Vector2(at.x, at.z).distance_to(STATUE) < LIGHT_RANGE_M
	for l in _lamp_lights:
		_drive(l, 2.1 * lamp, near)
	for s in _floods:
		_drive(s, 4.2 * flood, near)
	for l in _gate_lights:
		_drive(l, 1.3 * lamp, cam == null or l.global_position.distance_to(at) < LIGHT_RANGE_M)


static func _drive(l: Light3D, energy: float, near: bool) -> void:
	var on := near and energy > 0.01
	if l.visible != on:
		l.visible = on
	if on:
		l.light_energy = energy


func _exit_tree() -> void:
	# No per-frame RIDs or orphan instances to free: every node added by this module is a child of
	# self (freed with the tree), and _load_parts() already frees its temporary GLB instance.
	# Drop dict/array refs so Mesh/Material/Shader resources collect cleanly when we're despawned.
	_parts.clear()
	_tris.clear()
	_lamp_lights.clear()
	_gate_lights.clear()
	_floods.clear()
	_globe_mat = null
	_gold_mat = null
	_lawn_mat = null
	_blank = null
	_guard = null
	_root = null
