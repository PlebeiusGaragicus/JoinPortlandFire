class_name GaussianSplatLoader
extends Node3D
## Drop-in 3D Gaussian Splat slots: phone scans of the real station rendered over the solid Jolt world.
##   - Slots come from res://splats/splat_manifest.json. With nothing enabled this node does no work.
##   - Reads standard 3DGS binary .ply (any property order) and antimatter15 .splat (32 bytes per splat).
##   - Parsing and back-to-front sorting run on WorkerThreadPool, so neither stalls a frame.
##   - Splats are visual only. Walls and floors stay the existing colliders.
##
## Usage:  var s := GaussianSplatLoader.new(); add_child(s); s.setup(world_data)

const MANIFEST_PATH := "res://splats/splat_manifest.json"
const SPLAT_DIR := "res://splats/"
const SHADER_PATH := "res://shaders/gaussian_splat_v9.gdshader"

const SH_C0: float = 0.28209479
const MIN_OPACITY: float = 0.04
const DEFAULT_MAX_SPLATS: int = 120000
const SCAN_CHUNK: int = 8192           # records read at once while filtering by opacity
const SORT_QUANT: float = 10000.0      # depth steps per scan unit in the integer sort key
const SORT_INDEX_BITS: int = 24

@export var resort_move_m: float = 1.5
@export var resort_turn_deg: float = 15.0


class Job extends RefCounted:
	var task_id: int = -1
	var parsed: Dictionary = {}
	var buffer: PackedFloat32Array


class Slot extends RefCounted:
	var title: String
	var node: MultiMeshInstance3D
	var cull_dist_m: float
	var rows: PackedVector4Array        # 4 per splat: three transform rows, then (r, g, b, opacity)
	var centers: PackedVector3Array
	var aabb: AABB
	var load_job: Job
	var sort_job: Job
	var sorted: bool = false
	var sort_cam_pos: Vector3
	var sort_cam_fwd: Vector3
	var sort_xform: Transform3D


var slots: Array[Slot] = []


func _init() -> void:
	name = "GaussianSplatLoader"


func _ready() -> void:
	set_process(not slots.is_empty())


func _exit_tree() -> void:
	_clear_slots()


func setup(_wd: WorldData) -> void:
	_clear_slots()
	for entry: Variant in _read_manifest(MANIFEST_PATH):
		if entry is Dictionary and bool(entry.get("enabled", false)):
			_add_slot(entry)
	set_process(not slots.is_empty())
	if slots.is_empty():
		print("GaussianSplatLoader: 0 active splat slots (drop .ply/.splat into res://splats/)")
	else:
		print("GaussianSplatLoader: loading %d splat slot(s) in the background" % slots.size())


## True once every slot has loaded (or failed) and the ones in range have been sorted and shown.
func is_settled() -> bool:
	for s in slots:
		if s.load_job != null or s.sort_job != null:
			return false
	return true


# ------------------------------------------------------------------ manifest and slots

static func _read_manifest(path: String) -> Array:
	if not FileAccess.file_exists(path):
		return []
	var json := JSON.new()
	if json.parse(FileAccess.get_file_as_string(path)) != OK:
		push_warning("GaussianSplatLoader: %s line %d: %s" % [path, json.get_error_line(), json.get_error_message()])
		return []
	if not json.data is Array:
		push_warning("GaussianSplatLoader: %s must contain a JSON array of slots" % path)
		return []
	return json.data


static func _vec3(value: Variant) -> Vector3:
	if value is Array and value.size() == 3:
		return Vector3(float(value[0]), float(value[1]), float(value[2]))
	return Vector3.ZERO


func _add_slot(entry: Dictionary) -> void:
	var title := str(entry.get("name", "Splat"))
	var path := str(entry.get("file", ""))
	if not path.is_absolute_path():
		path = SPLAT_DIR + path
	if not FileAccess.file_exists(path):
		push_warning("GaussianSplatLoader: slot '%s' is enabled but %s does not exist" % [title, path])
		return

	var mat := ShaderMaterial.new()
	mat.shader = load(SHADER_PATH) as Shader
	mat.set_shader_parameter("brightness", float(entry.get("brightness", 1.0)))
	mat.set_shader_parameter("depth_bias_m", float(entry.get("depth_bias_m", 0.10)))
	var quad := QuadMesh.new()
	quad.size = Vector2(2.0, 2.0)
	quad.material = mat
	var mm := MultiMesh.new()
	mm.transform_format = MultiMesh.TRANSFORM_3D
	mm.use_custom_data = true
	mm.mesh = quad

	var s := Slot.new()
	s.title = title
	s.cull_dist_m = float(entry.get("cull_dist_m", 120.0))
	s.node = MultiMeshInstance3D.new()
	s.node.name = title.validate_node_name()
	s.node.multimesh = mm
	s.node.visible = false
	s.node.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	s.node.gi_mode = GeometryInstance3D.GI_MODE_DISABLED
	s.node.ignore_occlusion_culling = true   # the station occluder boxes enclose the rooms being scanned
	s.node.position = _vec3(entry.get("pos_godot"))
	s.node.rotation_degrees = _vec3(entry.get("rot_deg"))
	s.node.scale = Vector3.ONE * maxf(float(entry.get("scale", 1.0)), 0.0001)
	add_child(s.node)

	var job := Job.new()
	var max_splats := int(entry.get("max_splats", DEFAULT_MAX_SPLATS))
	job.task_id = WorkerThreadPool.add_task(func() -> void: job.parsed = load_splats(path, max_splats))
	s.load_job = job
	slots.append(s)


func _clear_slots() -> void:
	for s in slots:
		for job: Job in [s.load_job, s.sort_job]:
			if job != null:
				WorkerThreadPool.wait_for_task_completion(job.task_id)
		s.node.queue_free()
	slots.clear()


# ------------------------------------------------------------------ per-frame culling and sorting

func _process(_delta: float) -> void:
	var cam := get_viewport().get_camera_3d()
	for s in slots:
		if s.load_job != null:
			if not WorkerThreadPool.is_task_completed(s.load_job.task_id):
				continue
			_finish_load(s)
		if s.sort_job != null and WorkerThreadPool.is_task_completed(s.sort_job.task_id):
			WorkerThreadPool.wait_for_task_completion(s.sort_job.task_id)
			s.node.multimesh.buffer = s.sort_job.buffer
			s.sort_job = null
			s.sorted = true
		if cam == null or s.centers.is_empty():
			continue
		var cam_pos := cam.global_position
		var box := s.node.global_transform * s.aabb
		var in_range := cam_pos.distance_to(cam_pos.clamp(box.position, box.end)) <= s.cull_dist_m
		s.node.visible = in_range and s.sorted
		if in_range and s.sort_job == null and _needs_sort(s, cam):
			_start_sort(s, cam)


func _finish_load(s: Slot) -> void:
	WorkerThreadPool.wait_for_task_completion(s.load_job.task_id)
	var parsed := s.load_job.parsed
	s.load_job = null
	if parsed.has("error"):
		push_warning("GaussianSplatLoader: slot '%s': %s" % [s.title, parsed["error"]])
		return
	s.rows = parsed["rows"]
	s.centers = parsed["centers"]
	s.aabb = parsed["aabb"]
	s.node.multimesh.custom_aabb = s.aabb   # saves the engine rescanning every splat on each upload
	s.node.multimesh.instance_count = s.centers.size()
	print("GaussianSplatLoader: '%s' ready, %d of %d splats, size %.1f x %.1f x %.1f m" % [
		s.title, s.centers.size(), parsed["raw_count"],
		s.aabb.size.x * s.node.scale.x, s.aabb.size.y * s.node.scale.y, s.aabb.size.z * s.node.scale.z])


func _needs_sort(s: Slot, cam: Camera3D) -> bool:
	if not s.sorted or s.node.global_transform != s.sort_xform:
		return true
	return cam.global_position.distance_to(s.sort_cam_pos) > resort_move_m \
		or (-cam.global_basis.z).angle_to(s.sort_cam_fwd) > deg_to_rad(resort_turn_deg)


func _start_sort(s: Slot, cam: Camera3D) -> void:
	s.sort_xform = s.node.global_transform
	s.sort_cam_pos = cam.global_position
	s.sort_cam_fwd = -cam.global_basis.z
	var to_local := s.sort_xform.affine_inverse()
	var eye := to_local * s.sort_cam_pos
	var fwd := (to_local.basis * s.sort_cam_fwd).normalized()
	var rows := s.rows
	var centers := s.centers
	var job := Job.new()
	job.task_id = WorkerThreadPool.add_task(
		func() -> void: job.buffer = sort_back_to_front(rows, centers, eye, fwd))
	s.sort_job = job


## MultiMesh buffer with the splats ordered far to near along `fwd`, all in scan space. Thread-safe.
static func sort_back_to_front(rows: PackedVector4Array, centers: PackedVector3Array, eye: Vector3, fwd: Vector3) -> PackedFloat32Array:
	# Depth and index packed into one integer, so the native sort does all the comparing.
	var n := centers.size()
	var keys := PackedInt64Array()
	keys.resize(n)
	var eye_depth := eye.dot(fwd)
	for i in n:
		keys[i] = (int((eye_depth - centers[i].dot(fwd)) * SORT_QUANT) << SORT_INDEX_BITS) | i
	keys.sort()
	var out := PackedVector4Array()
	out.resize(n * 4)
	var mask := (1 << SORT_INDEX_BITS) - 1
	var w := 0
	for key in keys:
		var r := (key & mask) * 4
		out[w] = rows[r]
		out[w + 1] = rows[r + 1]
		out[w + 2] = rows[r + 2]
		out[w + 3] = rows[r + 3]
		w += 4
	return out.to_byte_array().to_float32_array()


# ------------------------------------------------------------------ file parsing (thread-safe)

## Returns {"rows", "centers", "aabb", "raw_count"}, or {"error": String}.
static func load_splats(path: String, max_splats: int = DEFAULT_MAX_SPLATS) -> Dictionary:
	var f := FileAccess.open(path, FileAccess.READ)
	if f == null:
		return {"error": "cannot open %s (%s)" % [path, error_string(FileAccess.get_open_error())]}
	f.big_endian = false
	var ext := path.get_extension().to_lower()
	var layout: Dictionary
	if ext == "ply":
		layout = _read_ply_layout(f)
	elif ext == "splat":
		layout = {"start": 0, "stride": 32, "count": f.get_length() / 32}
	else:
		return {"error": "unsupported file type '.%s' (use .ply or .splat)" % ext}
	if layout.has("error"):
		return layout

	var start: int = layout["start"]
	var stride: int = layout["stride"]
	var raw_count: int = layout["count"]
	var available := (f.get_length() - start) / stride
	if available < raw_count:
		push_warning("GaussianSplatLoader: %s is truncated, reading %d of %d splats" % [path, available, raw_count])
		raw_count = available

	var visible := _scan_visible(f, layout, raw_count)
	if visible.is_empty():
		return {"error": "no splats above %.2f opacity in %s" % [MIN_OPACITY, path]}
	var limit := mini(max_splats if max_splats > 0 else visible.size(), (1 << SORT_INDEX_BITS) - 1)
	var take := mini(visible.size(), limit)
	# Thinning leaves gaps. Scans are mostly surfaces, so widen what is left by the square root of the ratio.
	var step := float(visible.size()) / float(take)
	var widen := minf(sqrt(step), 2.0)

	var rows := PackedVector4Array()
	var centers := PackedVector3Array()
	rows.resize(take * 4)
	centers.resize(take)
	var lo := Vector3.INF
	var hi := -Vector3.INF
	var n := 0
	for i in take:
		f.seek(start + visible[int(i * step)] * stride)
		var rec := f.get_buffer(stride)
		var pos: Vector3
		var sigma: Vector3
		var rot: Quaternion
		var color: Vector4
		if ext == "ply":
			var o: PackedInt32Array = layout["offsets"]
			var d: PackedByteArray = layout["doubles"]
			var v := PackedFloat64Array()
			v.resize(o.size())
			for k in o.size():
				v[k] = rec.decode_double(o[k]) if d[k] else rec.decode_float(o[k])
			pos = Vector3(v[0], v[1], v[2])
			color = Vector4(
				clampf(0.5 + SH_C0 * v[3], 0.0, 1.0),
				clampf(0.5 + SH_C0 * v[4], 0.0, 1.0),
				clampf(0.5 + SH_C0 * v[5], 0.0, 1.0),
				1.0 / (1.0 + exp(-v[6])))
			sigma = Vector3(exp(minf(v[7], 8.0)), exp(minf(v[8], 8.0)), exp(minf(v[9], 8.0)))
			rot = Quaternion(v[11], v[12], v[13], v[10])   # stored w, x, y, z
		else:
			pos = Vector3(rec.decode_float(0), rec.decode_float(4), rec.decode_float(8))
			sigma = Vector3(rec.decode_float(12), rec.decode_float(16), rec.decode_float(20))
			color = Vector4(rec[24], rec[25], rec[26], rec[27]) / 255.0
			rot = Quaternion(rec[29] - 128, rec[30] - 128, rec[31] - 128, rec[28] - 128)
		if not (pos.is_finite() and sigma.is_finite() and rot.is_finite() and color.is_finite()):
			continue
		rot = rot.normalized() if rot.length_squared() > 1e-12 else Quaternion.IDENTITY
		sigma *= widen
		var b := Basis(rot)
		var ax := b.x * sigma.x
		var ay := b.y * sigma.y
		var az := b.z * sigma.z
		rows[n * 4] = Vector4(ax.x, ay.x, az.x, pos.x)
		rows[n * 4 + 1] = Vector4(ax.y, ay.y, az.y, pos.y)
		rows[n * 4 + 2] = Vector4(ax.z, ay.z, az.z, pos.z)
		rows[n * 4 + 3] = color
		centers[n] = pos
		var reach := (ax.abs() + ay.abs() + az.abs()) * 2.6
		lo = lo.min(pos - reach)
		hi = hi.max(pos + reach)
		n += 1
	if n == 0:
		return {"error": "every splat in %s has invalid numbers" % path}
	rows.resize(n * 4)
	centers.resize(n)
	return {"rows": rows, "centers": centers, "aabb": AABB(lo, hi - lo), "raw_count": raw_count}


## Record indices at or above MIN_OPACITY. Reads only the opacity of each record, so large files stay quick.
static func _scan_visible(f: FileAccess, layout: Dictionary, count: int) -> PackedInt32Array:
	var start: int = layout["start"]
	var stride: int = layout["stride"]
	var is_ply := layout.has("offsets")
	var at: int = layout["offsets"][6] if is_ply else 27
	var is_double: bool = is_ply and layout["doubles"][6] != 0
	var threshold := log(MIN_OPACITY / (1.0 - MIN_OPACITY)) if is_ply else MIN_OPACITY * 255.0   # .ply stores a logit
	var out := PackedInt32Array()
	f.seek(start)
	var first := 0
	while first < count:
		var rows_here := mini(SCAN_CHUNK, count - first)
		var bytes := f.get_buffer(rows_here * stride)
		var p := at
		for i in rows_here:
			var v: float
			if not is_ply:
				v = bytes[p]
			elif is_double:
				v = bytes.decode_double(p)
			else:
				v = bytes.decode_float(p)
			if v >= threshold:
				out.append(first + i)
			p += stride
		first += rows_here
	return out


const PLY_SIZES := {
	"char": 1, "int8": 1, "uchar": 1, "uint8": 1, "short": 2, "int16": 2, "ushort": 2, "uint16": 2,
	"int": 4, "int32": 4, "uint": 4, "uint32": 4, "float": 4, "float32": 4, "double": 8, "float64": 8,
}
const PLY_FIELDS: Array[String] = [
	"x", "y", "z", "f_dc_0", "f_dc_1", "f_dc_2", "opacity",
	"scale_0", "scale_1", "scale_2", "rot_0", "rot_1", "rot_2", "rot_3",
]


## Parses the text header and leaves byte offsets in PLY_FIELDS order, whatever order the file uses.
static func _read_ply_layout(f: FileAccess) -> Dictionary:
	if f.get_line().strip_edges() != "ply":
		return {"error": "not a PLY file"}
	var element := ""
	var element_count := 0
	var skip_bytes := 0          # elements stored before the vertices
	var seen_vertex := false
	var count := 0
	var stride := 0
	var found := {}              # property name -> [offset, type]
	while true:
		if f.eof_reached():
			return {"error": "PLY header has no end_header"}
		var t := f.get_line().strip_edges().split(" ", false)
		if t.is_empty():
			continue
		match t[0]:
			"end_header":
				break
			"format":
				if t.size() < 2 or t[1] != "binary_little_endian":
					return {"error": "PLY must be binary_little_endian (this one is %s)" % (t[1] if t.size() > 1 else "unknown")}
			"element":
				if t.size() < 3:
					return {"error": "malformed PLY element line"}
				element = t[1]
				element_count = t[2].to_int()
				if element == "vertex":
					seen_vertex = true
					count = element_count
			"property":
				if t.size() < 3:
					return {"error": "malformed PLY property line"}
				if element != "vertex" and seen_vertex:
					continue                 # stored after the vertices, never read
				if not PLY_SIZES.has(t[1]):
					return {"error": "unsupported PLY property type '%s'" % t[1]}
				var size: int = PLY_SIZES[t[1]]
				if element == "vertex":
					found[t[2]] = [stride, t[1]]
					stride += size
				else:
					skip_bytes += size * element_count
	if found.has("packed_position"):
		return {"error": "this is a compressed .ply; re-export it as a standard (uncompressed) splat .ply"}
	var offsets := PackedInt32Array()
	var doubles := PackedByteArray()
	for field in PLY_FIELDS:
		if not found.has(field):
			return {"error": "PLY has no '%s' property; export a Gaussian splat .ply, not a point cloud or mesh" % field}
		var size: int = PLY_SIZES[found[field][1]]
		if not str(found[field][1]).begins_with("float") and size != 8:
			return {"error": "PLY property '%s' must be float or double" % field}
		offsets.append(found[field][0])
		doubles.append(1 if size == 8 else 0)
	return {"start": f.get_position() + skip_bytes, "stride": stride, "count": count, "offsets": offsets, "doubles": doubles}


# ------------------------------------------------------------------ self-test

## Writes a 61-splat axis gizmo (1 m arms: red +X, green +Y, blue +Z) as .ply or .splat, chosen by extension.
## The last splat is below MIN_OPACITY, so a correct load keeps 60. Also handy for checking a slot's alignment.
static func write_tiny_test_splat(path: String) -> void:
	var f := FileAccess.open(path, FileAccess.WRITE)
	if f == null:
		push_error("GaussianSplatLoader: cannot write " + path)
		return
	var is_ply := path.get_extension().to_lower() == "ply"
	if is_ply:
		f.store_string("ply\nformat binary_little_endian 1.0\nelement vertex 61\n")
		for field in PLY_FIELDS:
			f.store_string("property float %s\n" % field)
		f.store_string("end_header\n")
	var half := sqrt(0.5)
	# Every splat is long in its own X, so the green and blue arms only look right if rotation is decoded right.
	var turns: Array[Quaternion] = [Quaternion.IDENTITY, Quaternion(0.0, 0.0, half, half), Quaternion(0.0, -half, 0.0, half)]
	var sigma := Vector3(0.03, 0.012, 0.012)
	for i in 61:
		var axis := (i / 20) % 3
		var pos := Vector3.ZERO
		pos[axis] = float(i % 20 + 1) * 0.05
		var color := Vector3(0.1, 0.1, 0.1)
		color[axis] = 0.9
		var opacity := 0.95 if i < 60 else 0.02
		var q := turns[axis]
		for k in 3:
			f.store_float(pos[k])
		if is_ply:
			for k in 3:
				f.store_float((color[k] - 0.5) / SH_C0)
			f.store_float(log(opacity / (1.0 - opacity)))
			for k in 3:
				f.store_float(log(sigma[k]))
			for v: float in [q.w, q.x, q.y, q.z]:
				f.store_float(v)
		else:
			for k in 3:
				f.store_float(sigma[k])
			for v: float in [color.x, color.y, color.z, opacity]:
				f.store_8(roundi(v * 255.0))
			for v: float in [q.w, q.x, q.y, q.z]:
				f.store_8(clampi(roundi(v * 128.0) + 128, 0, 255))
