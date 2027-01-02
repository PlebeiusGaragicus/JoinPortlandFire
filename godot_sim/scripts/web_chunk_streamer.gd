class_name WebChunkStreamer
extends Node
## V16-ARCH1: Unified Spatial Chunk Streamer & Device Tier Controller for WebGL2/WebGPU & Amazon VegaOS Firestick.
##
## Streams 2–6 MB neighborhood chunk packs (.glb via GLTFDocument.append_from_buffer OR .pck via
## ProjectSettings.load_resource_pack) over HTTPS (or local res:///user:// storage on native VegaOS),
## caps concurrent downloads at 2 so the main thread never stutters, dynamically re-prioritizes the
## download queue toward the player's current position, and evicts + frees chunks beyond
## `evict_radius_m` (LRU order) once `max_active_chunks` or `ram_budget_mb` is reached.

signal chunk_loaded(chunk_id: String, bytes: int, ms: int)
signal chunk_evicted(chunk_id: String)
signal streaming_progress(loaded: int, total: int)
signal chunk_failed(chunk_id: String, reason: String)

const MAX_CONCURRENT_DOWNLOADS: int = 2
const PCK_CACHE_DIR: String = "user://v16_chunks"
const RETRY_BACKOFF_MSEC: int = 8000
const MAX_RETRIES: int = 2
const BYTES_PER_MB: float = 1048576.0

enum ChunkState { UNLOADED, QUEUED, DOWNLOADING, LOADED, FAILED }

const TIER_DESKTOP_NATIVE: String = "DESKTOP_NATIVE"
const TIER_DESKTOP_BROWSER: String = "DESKTOP_BROWSER"
const TIER_IPAD_BROWSER: String = "IPAD_BROWSER"
const TIER_IPHONE_SAFARI: String = "IPHONE_SAFARI"
const TIER_VEGAOS_FIRESTICK: String = "VEGAOS_FIRESTICK"

# Public configuration / state
var world_root: Node3D = null
var base_url: String = ""
var tier_config: Dictionary = {}
var auto_process_local_loads: bool = true

# Internal streaming tables
var _chunks: Dictionary = {}                 # chunk_id -> Dictionary descriptor
var _chunk_order: Array[String] = []         # stable manifest declaration order
var _download_queue: Array[String] = []      # chunk_ids sorted nearest-first
var _active_downloads: Dictionary = {}       # chunk_id -> Dictionary {http, start_msec, url}
var _loaded_nodes: Dictionary = {}           # chunk_id -> Node3D mounted under world_root
var _loaded_pck_paths: Dictionary = {}       # chunk_id -> String local cached .pck path
var _last_player_pos: Vector3 = Vector3.ZERO
var _has_player_pos: bool = false
var _estimated_ram_mb: float = 0.0
var _evictions_count: int = 0
var _total_bytes_downloaded: int = 0
var _touch_seq: int = 0                      # monotonic LRU clock (deterministic even within same msec)


func _ready() -> void:
	name = "WebChunkStreamer"
	if tier_config.is_empty():
		tier_config = detect_hardware_tier()


func _exit_tree() -> void:
	_cancel_all_downloads()


# =============================================================================
# HARDWARE TIER DETECTION
# =============================================================================

func detect_hardware_tier() -> Dictionary:
	## Auto-detects DESKTOP_NATIVE, DESKTOP_BROWSER, IPAD_BROWSER, IPHONE_SAFARI, or VEGAOS_FIRESTICK
	## using OS, browser User-Agent, GPU adapter, screen metrics & VRAM heuristics.
	var os_name := OS.get_name()
	var is_web := OS.has_feature("web") or os_name == "Web"
	var ua := _query_web_user_agent() if is_web else ""
	var adapter := RenderingServer.get_video_adapter_name()
	var model_name := OS.get_model_name()
	var screen_size := Vector2i.ZERO
	if DisplayServer.get_name() != "headless" and DisplayServer.get_screen_count() > 0:
		screen_size = DisplayServer.screen_get_size()

	var features := PackedStringArray()
	for feat: String in ["web", "ios", "android", "vegaos", "firetv", "mobile"]:
		if OS.has_feature(feat):
			features.append(feat)
	if not OS.get_environment("VEGA_OS").is_empty() or not OS.get_environment("AMAZON_VEGA").is_empty():
		features.append("vegaos")

	var vram_mb := _estimate_device_vram_mb(is_web, adapter, ua)
	return classify_hardware_tier(os_name, is_web, ua, adapter, model_name, screen_size, vram_mb, features)


static func classify_hardware_tier(
	os_name: String,
	is_web: bool,
	user_agent: String,
	adapter_name: String,
	model_name: String = "",
	screen_size: Vector2i = Vector2i.ZERO,
	vram_mb: int = 0,
	features: PackedStringArray = PackedStringArray()
) -> Dictionary:
	## Pure, deterministic hardware tier classifier (unit-testable headless on any host).
	var ua_low := user_agent.to_lower()
	var ad_low := adapter_name.to_lower()
	var mdl_low := model_name.to_lower()
	var has_vega_feat := features.has("vegaos") or features.has("firetv")

	# 1. Amazon Fire TV Stick running VegaOS (native ARM64 Linux/VegaOS OR Fire TV Silk/WebView)
	var is_firetv_model := (
		mdl_low.begins_with("aft")
		or "firetv" in mdl_low
		or "fire tv" in mdl_low
		or "vega" in mdl_low
		or "kepler" in mdl_low
	)
	var is_firetv_ua := (
		"aft" in ua_low and ("amazon" in ua_low or "silk" in ua_low or "fire" in ua_low or "vega" in ua_low)
	) or ("vegaos" in ua_low) or ("firetv" in ua_low) or ("fire tv" in ua_low) or ("silk/" in ua_low and "tv" in ua_low)

	if has_vega_feat or is_firetv_model or is_firetv_ua:
		return _build_tier_dict(TIER_VEGAOS_FIRESTICK, is_web, not is_web)

	# 2. Browser runtime tiers (WebGL2 / WebGPU)
	if is_web or os_name == "Web" or features.has("web"):
		var is_iphone := ("iphone" in ua_low) or ("ipod" in ua_low)
		var is_android_phone := ("android" in ua_low) and ("mobile" in ua_low)
		# iPadOS Safari often reports "Macintosh" with maxTouchPoints >= 2 (encoded via "||touch=N")
		var touch_pts := _parse_ua_kv_int(ua_low, "touch=")
		var is_ipad := ("ipad" in ua_low) or ("macintosh" in ua_low and touch_pts >= 2)
		var is_android_tablet := ("android" in ua_low) and not ("mobile" in ua_low)

		if is_iphone or is_android_phone:
			return _build_tier_dict(TIER_IPHONE_SAFARI, true, false)

		if is_ipad or is_android_tablet:
			return _build_tier_dict(TIER_IPAD_BROWSER, true, false)

		# Low-VRAM / software rasterizer / constrained small-screen fallback in browser
		var is_strong_desktop_gpu := (
			"apple m" in ad_low
			or "rtx" in ad_low
			or "gtx" in ad_low
			or "geforce" in ad_low
			or "radeon" in ad_low
			or "quadro" in ad_low
		)
		if (vram_mb > 0 and vram_mb <= 512) or "swiftshader" in ad_low or "powervr" in ad_low:
			return _build_tier_dict(TIER_IPHONE_SAFARI, true, false)
		if screen_size.x > 0 and mini(screen_size.x, screen_size.y) <= 500:
			return _build_tier_dict(TIER_IPHONE_SAFARI, true, false)
		if not is_strong_desktop_gpu and ((vram_mb > 0 and vram_mb <= 1024) or ("intel" in ad_low and ("iris" in ad_low or "uhd" in ad_low))):
			return _build_tier_dict(TIER_IPAD_BROWSER, true, false)

		return _build_tier_dict(TIER_DESKTOP_BROWSER, true, false)

	# 3. Native iOS / Android mobile builds
	if os_name == "iOS" or features.has("ios"):
		if "ipad" in mdl_low:
			return _build_tier_dict(TIER_IPAD_BROWSER, false, false)
		return _build_tier_dict(TIER_IPHONE_SAFARI, false, false)
	if os_name == "Android" or features.has("android"):
		return _build_tier_dict(TIER_IPHONE_SAFARI, false, false)

	# 4. Native Desktop (macOS Metal, Windows/Linux Vulkan)
	return _build_tier_dict(TIER_DESKTOP_NATIVE, false, false)


static func _build_tier_dict(tier_id: String, is_web: bool, is_native_vegaos: bool) -> Dictionary:
	match tier_id:
		TIER_DESKTOP_NATIVE:
			return {
				"tier_id": TIER_DESKTOP_NATIVE,
				"dpr": 1.0,
				"msaa_3d": Viewport.MSAA_4X,
				"msaa_label": "4x",
				"fxaa": true,
				"bloom_enabled": true,
				"shadow_size": 2048,
				"shadow_filter_quality": 2,
				"load_radius_m": 900.0,
				"evict_radius_m": 1200.0,
				"max_active_chunks": 12,
				"max_concurrent_downloads": MAX_CONCURRENT_DOWNLOADS,
				"ram_budget_mb": 2400,
				"controller_profile": "kbm_gamepad",
				"is_web": is_web,
				"is_native_vegaos": false,
			}
		TIER_DESKTOP_BROWSER:
			return {
				"tier_id": TIER_DESKTOP_BROWSER,
				"dpr": 1.0,
				"msaa_3d": Viewport.MSAA_4X,
				"msaa_label": "4x",
				"fxaa": true,
				"bloom_enabled": true,
				"shadow_size": 2048,
				"shadow_filter_quality": 2,
				"load_radius_m": 600.0,
				"evict_radius_m": 820.0,
				"max_active_chunks": 6,
				"max_concurrent_downloads": MAX_CONCURRENT_DOWNLOADS,
				"ram_budget_mb": 750,
				"controller_profile": "kbm_gamepad",
				"is_web": true,
				"is_native_vegaos": false,
			}
		TIER_IPAD_BROWSER:
			return {
				"tier_id": TIER_IPAD_BROWSER,
				"dpr": 1.0,
				"msaa_3d": Viewport.MSAA_2X,
				"msaa_label": "2x",
				"fxaa": true,
				"bloom_enabled": true,
				"shadow_size": 1536,
				"shadow_filter_quality": 1,
				"load_radius_m": 480.0,
				"evict_radius_m": 640.0,
				"max_active_chunks": 4,
				"max_concurrent_downloads": MAX_CONCURRENT_DOWNLOADS,
				"ram_budget_mb": 512,
				"controller_profile": "touch_gamepad",
				"is_web": is_web,
				"is_native_vegaos": false,
			}
		TIER_VEGAOS_FIRESTICK:
			return {
				"tier_id": TIER_VEGAOS_FIRESTICK,
				"dpr": 0.85,
				"msaa_3d": Viewport.MSAA_DISABLED,
				"msaa_label": "disabled",
				"fxaa": true,
				"bloom_enabled": true,
				"shadow_size": 1024,
				"shadow_filter_quality": 1,
				"load_radius_m": 340.0,
				"evict_radius_m": 420.0,
				"max_active_chunks": 2,
				"max_concurrent_downloads": MAX_CONCURRENT_DOWNLOADS,
				"ram_budget_mb": 320,
				"controller_profile": "tv_dpad_bluetooth_gamepad",
				"is_web": is_web,
				"is_native_vegaos": is_native_vegaos,
			}
		_:
			# TIER_IPHONE_SAFARI (and conservative mobile fallback)
			return {
				"tier_id": TIER_IPHONE_SAFARI,
				"dpr": 0.85,
				"msaa_3d": Viewport.MSAA_DISABLED,
				"msaa_label": "disabled",
				"fxaa": true,
				"bloom_enabled": true,
				"shadow_size": 1024,
				"shadow_filter_quality": 1,
				"load_radius_m": 340.0,
				"evict_radius_m": 420.0,
				"max_active_chunks": 2,
				"max_concurrent_downloads": MAX_CONCURRENT_DOWNLOADS,
				"ram_budget_mb": 320,
				"controller_profile": "touch_gamepad",
				"is_web": is_web,
				"is_native_vegaos": false,
			}


func apply_tier_to_viewport(vp: Viewport, custom_tier: Dictionary = {}) -> void:
	## Applies DPR scaling, MSAA, FXAA, and directional shadow atlas budget to the target Viewport.
	if vp == null:
		return
	var cfg: Dictionary = custom_tier if not custom_tier.is_empty() else tier_config
	if cfg.is_empty():
		cfg = detect_hardware_tier()
	vp.scaling_3d_scale = clampf(float(cfg.get("dpr", 1.0)), 0.5, 1.0)
	vp.msaa_3d = int(cfg.get("msaa_3d", Viewport.MSAA_DISABLED)) as Viewport.MSAA
	vp.screen_space_aa = Viewport.SCREEN_SPACE_AA_FXAA if bool(cfg.get("fxaa", true)) else Viewport.SCREEN_SPACE_AA_DISABLED
	var shadow_px := int(cfg.get("shadow_size", 1024))
	if shadow_px >= 512:
		RenderingServer.directional_shadow_atlas_set_size(shadow_px, true)


func set_tier_config(cfg: Dictionary) -> void:
	## Overrides active hardware tier configuration (useful for QA previews and headless tests).
	if cfg.is_empty():
		return
	tier_config = cfg.duplicate(true)
	if not tier_config.has("max_concurrent_downloads"):
		tier_config["max_concurrent_downloads"] = MAX_CONCURRENT_DOWNLOADS


static func _query_web_user_agent() -> String:
	if not OS.has_feature("web"):
		return ""
	var js := "(function(){try{return String(navigator.userAgent||'')+'||touch='+String(navigator.maxTouchPoints||0)+'||mem='+String(navigator.deviceMemory||0);}catch(e){return '';}})()"
	var res: Variant = JavaScriptBridge.eval(js, false)
	return str(res) if res != null else ""


static func _parse_ua_kv_int(ua_low: String, key: String) -> int:
	var idx := ua_low.find(key)
	if idx < 0:
		return 0
	var start := idx + key.length()
	var end := ua_low.find("||", start)
	var raw := ua_low.substr(start, end - start) if end >= 0 else ua_low.substr(start)
	return int(raw) if raw.is_valid_int() else 0


static func _estimate_device_vram_mb(is_web: bool, adapter: String, ua: String) -> int:
	if is_web:
		var dev_mem_gb := _parse_ua_kv_int(ua.to_lower(), "mem=")
		if dev_mem_gb > 0:
			return dev_mem_gb * 256
	var ad_low := adapter.to_lower()
	if "apple m" in ad_low or "rtx" in ad_low or "radeon rx" in ad_low:
		return 8192
	if "powervr" in ad_low or "swiftshader" in ad_low:
		return 384
	return 0


# =============================================================================
# SETUP & MANIFEST REGISTRATION
# =============================================================================

func setup(p_world_root: Node3D, p_base_url: String, manifest: Dictionary) -> void:
	## Initializes the chunk streamer with target mount root, HTTP/local base URL, and parsed chunk manifest.
	_cancel_all_downloads()
	_clear_loaded_chunks()

	world_root = p_world_root
	base_url = _normalize_base_url(p_base_url)
	_chunks.clear()
	_chunk_order.clear()
	_download_queue.clear()
	_estimated_ram_mb = 0.0
	_evictions_count = 0
	_total_bytes_downloaded = 0
	_touch_seq = 0
	_has_player_pos = false

	if tier_config.is_empty():
		tier_config = detect_hardware_tier()

	if manifest.has("tier_override") and manifest["tier_override"] is Dictionary:
		set_tier_config(manifest["tier_override"] as Dictionary)

	var raw_chunks: Variant = manifest.get("chunks", [])
	if raw_chunks is Array:
		for item: Variant in raw_chunks:
			if item is Dictionary:
				_register_chunk_entry(item as Dictionary)
	elif raw_chunks is Dictionary:
		var dict_chunks := raw_chunks as Dictionary
		for key: Variant in dict_chunks.keys():
			var val: Variant = dict_chunks[key]
			if val is Dictionary:
				var entry := (val as Dictionary).duplicate(true)
				if not entry.has("id"):
					entry["id"] = str(key)
				_register_chunk_entry(entry)

	streaming_progress.emit(0, _chunk_order.size())


func _register_chunk_entry(raw: Dictionary) -> void:
	var cid := str(raw.get("id", "")).strip_edges()
	if cid.is_empty():
		return
	var rel_url := str(raw.get("url", "chunks/%s.glb" % cid)).strip_edges()
	var fmt := str(raw.get("format", "")).to_lower().strip_edges()
	if fmt.is_empty():
		fmt = "pck" if rel_url.to_lower().ends_with(".pck") else "glb"

	var center := _parse_vec3(raw.get("center", Vector3.ZERO))
	var radius_m := maxf(0.0, float(raw.get("radius_m", 150.0)))
	var priority := int(raw.get("priority", 10))
	var bytes_est := int(raw.get("bytes_uncompressed", raw.get("bytes", 0)))
	var est_ram_mb := float(raw.get("est_ram_mb", maxf(4.0, (float(bytes_est) / BYTES_PER_MB) * 3.5)))
	var scene_path := str(raw.get("scene_path", "")).strip_edges()

	_chunks[cid] = {
		"id": cid,
		"name": str(raw.get("name", cid)),
		"url": rel_url,
		"format": fmt,
		"scene_path": scene_path,
		"center": center,
		"radius_m": radius_m,
		"priority": priority,
		"bytes_est": bytes_est,
		"est_ram_mb": est_ram_mb,
		"state": ChunkState.UNLOADED,
		"last_touch_seq": 0,
		"last_dist_m": INF,
		"retries": 0,
		"retry_after_msec": 0,
	}
	_chunk_order.append(cid)


static func _normalize_base_url(url: String) -> String:
	var clean := url.strip_edges()
	if clean.is_empty():
		return ""
	if not clean.ends_with("/"):
		clean += "/"
	return clean


static func _parse_vec3(val: Variant) -> Vector3:
	if val is Vector3:
		return val as Vector3
	if val is Array:
		var arr := val as Array
		if arr.size() >= 3:
			return Vector3(float(arr[0]), float(arr[1]), float(arr[2]))
		if arr.size() == 2:
			return Vector3(float(arr[0]), 0.0, float(arr[1]))
	if val is Dictionary:
		var d := val as Dictionary
		return Vector3(float(d.get("x", 0.0)), float(d.get("y", 0.0)), float(d.get("z", 0.0)))
	return Vector3.ZERO


# =============================================================================
# SPATIAL STREAMING, QUEUE PRIORITIZATION & LRU EVICTION
# =============================================================================

func update_streaming(player_pos: Vector3) -> void:
	## Evaluates player proximity to all manifest chunks, evicts distant chunks beyond
	## `evict_radius_m` (LRU order), prioritizes unloaded chunks within `load_radius_m`
	## nearest-first, and pumps at most 2 concurrent HTTP/local downloads.
	_last_player_pos = player_pos
	_has_player_pos = true

	var load_radius := float(tier_config.get("load_radius_m", 340.0))
	var evict_radius := maxf(load_radius + 40.0, float(tier_config.get("evict_radius_m", 420.0)))
	var max_active := maxi(1, int(tier_config.get("max_active_chunks", 2)))
	var ram_budget := maxf(64.0, float(tier_config.get("ram_budget_mb", 320.0)))
	var now_msec := Time.get_ticks_msec()

	# 1. Measure distances for every chunk and refresh LRU timestamps on nearby loaded chunks
	for cid: String in _chunk_order:
		var c: Dictionary = _chunks[cid]
		var edge_dist := _chunk_edge_distance_xz(player_pos, c)
		c["last_dist_m"] = edge_dist
		if int(c["state"]) == ChunkState.LOADED and edge_dist <= load_radius:
			_touch_seq += 1
			c["last_touch_seq"] = _touch_seq

	# 2. Rebuild / re-prioritize the pending download queue (nearest unloaded chunks within load_radius_m)
	var desired_ids: Array[String] = []
	for cid: String in _chunk_order:
		var c: Dictionary = _chunks[cid]
		var st := int(c["state"])
		var edge_dist := float(c["last_dist_m"])
		if st == ChunkState.QUEUED:
			if edge_dist <= load_radius:
				desired_ids.append(cid)
			else:
				c["state"] = ChunkState.UNLOADED
		elif st == ChunkState.UNLOADED:
			if edge_dist <= load_radius:
				c["state"] = ChunkState.QUEUED
				desired_ids.append(cid)
		elif st == ChunkState.FAILED:
			if edge_dist <= load_radius and int(c["retries"]) < MAX_RETRIES and now_msec >= int(c["retry_after_msec"]):
				c["state"] = ChunkState.QUEUED
				desired_ids.append(cid)

	desired_ids.sort_custom(func(a: String, b: String) -> bool:
		var ca: Dictionary = _chunks[a]
		var cb: Dictionary = _chunks[b]
		var da := float(ca["last_dist_m"])
		var db := float(cb["last_dist_m"])
		if not is_equal_approx(da, db):
			return da < db
		var pa := int(ca["priority"])
		var pb := int(cb["priority"])
		if pa != pb:
			return pa < pb
		return a < b
	)
	_download_queue = desired_ids

	# 3. Evict distant chunks (> evict_radius_m) in LRU order when over capacity / RAM budget
	#    OR when new closer chunks are queued and need a slot!
	_evict_distant_chunks(evict_radius, max_active, ram_budget, not _download_queue.is_empty())

	# 4. Pump downloads strictly capped at max_concurrent_downloads (<= 2)
	_pump_downloads()


func _evict_distant_chunks(evict_radius: float, max_active: int, ram_budget: float, need_slot_for_queue: bool) -> void:
	var loaded_count := _loaded_nodes.size()
	var in_flight := _active_downloads.size()

	# Collect evictable chunks strictly beyond evict_radius_m
	var candidates: Array[String] = []
	for cid: String in _loaded_nodes.keys():
		var c: Dictionary = _chunks.get(cid, {})
		if c.is_empty():
			continue
		if float(c["last_dist_m"]) > evict_radius:
			candidates.append(cid)

	if candidates.is_empty():
		return

	# Sort LRU first (lowest last_touch_seq), breaking ties by farthest distance first
	candidates.sort_custom(func(a: String, b: String) -> bool:
		var ca: Dictionary = _chunks[a]
		var cb: Dictionary = _chunks[b]
		var ta := int(ca["last_touch_seq"])
		var tb := int(cb["last_touch_seq"])
		if ta != tb:
			return ta < tb
		return float(ca["last_dist_m"]) > float(cb["last_dist_m"])
	)

	var needed_slots := 0
	if need_slot_for_queue:
		needed_slots = mini(_download_queue.size(), maxi(1, _max_concurrent_downloads() - in_flight))

	for cid: String in candidates:
		var over_count := loaded_count > max_active
		var over_ram := _estimated_ram_mb > ram_budget
		var blocking_queue := need_slot_for_queue and (loaded_count + in_flight + needed_slots > max_active) and (loaded_count + in_flight >= max_active)
		if not over_count and not over_ram and not blocking_queue:
			break
		if _evict_chunk(cid):
			loaded_count = _loaded_nodes.size()


func _evict_chunk(chunk_id: String) -> bool:
	if not _loaded_nodes.has(chunk_id):
		return false
	var node: Node3D = _loaded_nodes[chunk_id] as Node3D
	_loaded_nodes.erase(chunk_id)

	if is_instance_valid(node):
		if node.get_parent() != null:
			node.get_parent().remove_child(node)
		# Recursively clear mesh/material references to nudge WebGL2/GLES3 GPU buffer reclamation
		_release_gpu_references(node)
		node.queue_free()

	if _chunks.has(chunk_id):
		var c: Dictionary = _chunks[chunk_id]
		c["state"] = ChunkState.UNLOADED
		_estimated_ram_mb = maxf(0.0, _estimated_ram_mb - float(c.get("est_ram_mb", 0.0)))

	_evictions_count += 1
	chunk_evicted.emit(chunk_id)
	streaming_progress.emit(_loaded_nodes.size(), _chunk_order.size())
	return true


static func _release_gpu_references(root: Node) -> void:
	var stack: Array[Node] = [root]
	while not stack.is_empty():
		var cur: Node = stack.pop_back()
		if cur is MeshInstance3D:
			var mi := cur as MeshInstance3D
			mi.material_override = null
			mi.mesh = null
		elif cur is MultiMeshInstance3D:
			var mmi := cur as MultiMeshInstance3D
			mmi.material_override = null
			mmi.multimesh = null
		for child: Node in cur.get_children():
			stack.append(child)


func _pump_downloads() -> void:
	var max_conc := _max_concurrent_downloads()
	var max_active := maxi(1, int(tier_config.get("max_active_chunks", 2)))

	while _active_downloads.size() < max_conc and not _download_queue.is_empty():
		if _loaded_nodes.size() + _active_downloads.size() >= max_active:
			break
		var cid: String = _download_queue.pop_front()
		if not _chunks.has(cid):
			continue
		var c: Dictionary = _chunks[cid]
		if int(c["state"]) != ChunkState.QUEUED:
			continue
		_start_chunk_download(cid)


func _start_chunk_download(chunk_id: String) -> void:
	var c: Dictionary = _chunks[chunk_id]
	var full_url := _resolve_chunk_url(str(c["url"]))
	c["state"] = ChunkState.DOWNLOADING
	var start_msec := Time.get_ticks_msec()

	# Local res:// or user:// or file:// path (Native Amazon VegaOS Firestick / Desktop Native / Offline cache)
	if _is_local_path(full_url):
		_active_downloads[chunk_id] = {
			"http": null,
			"start_msec": start_msec,
			"url": full_url,
			"local": true,
		}
		if auto_process_local_loads:
			call_deferred("_finish_local_load", chunk_id, full_url, start_msec)
		return

	# Asynchronous HTTPRequest download for WebGL2/WebGPU & HTTPS CDN streaming
	var http := HTTPRequest.new()
	http.name = "ChunkHTTP_%s" % chunk_id
	http.use_threads = not OS.has_feature("web")
	http.timeout = 25.0
	add_child(http)

	_active_downloads[chunk_id] = {
		"http": http,
		"start_msec": start_msec,
		"url": full_url,
		"local": false,
	}
	http.request_completed.connect(_on_http_request_completed.bind(chunk_id))
	var err := http.request(full_url)
	if err != OK:
		_fail_download(chunk_id, "HTTPRequest.request failed (err=%d)" % err)


func _finish_local_load(chunk_id: String, full_url: String, start_msec: int) -> void:
	if not _active_downloads.has(chunk_id):
		return
	var local_path := full_url.trim_prefix("file://")
	if not FileAccess.file_exists(local_path):
		_fail_download(chunk_id, "Local chunk file missing: %s" % local_path)
		return
	var data := FileAccess.get_file_as_bytes(local_path)
	var elapsed := maxi(0, Time.get_ticks_msec() - start_msec)
	_finalize_download_bytes(chunk_id, data, elapsed)


func _on_http_request_completed(
	result: int,
	response_code: int,
	_headers: PackedStringArray,
	body: PackedByteArray,
	chunk_id: String
) -> void:
	if not _active_downloads.has(chunk_id):
		return
	var slot: Dictionary = _active_downloads[chunk_id]
	var elapsed := maxi(0, Time.get_ticks_msec() - int(slot.get("start_msec", 0)))
	if result != HTTPRequest.RESULT_SUCCESS or response_code < 200 or response_code >= 300:
		_fail_download(chunk_id, "HTTP %d (result=%d)" % [response_code, result])
		return
	if body.is_empty():
		_fail_download(chunk_id, "Empty response body")
		return
	_finalize_download_bytes(chunk_id, body, elapsed)


func ingest_chunk_bytes(chunk_id: String, payload: PackedByteArray, elapsed_ms: int = 0) -> bool:
	## Public ingestion entry point for Service Worker cache hits, preloaded buffers, or headless tests.
	if not _chunks.has(chunk_id):
		return false
	if payload.is_empty():
		_fail_download(chunk_id, "Empty payload passed to ingest_chunk_bytes")
		return false
	return _finalize_download_bytes(chunk_id, payload, elapsed_ms)


func _finalize_download_bytes(chunk_id: String, body: PackedByteArray, elapsed_ms: int) -> bool:
	_cleanup_download_slot(chunk_id)
	if not _chunks.has(chunk_id):
		return false

	var c: Dictionary = _chunks[chunk_id]
	var fmt := str(c["format"])
	var container := Node3D.new()
	container.name = "Chunk_%s" % chunk_id

	var ok := false
	var err_msg := ""
	if fmt == "pck":
		ok = _mount_pck_bytes(chunk_id, c, body, container)
		if not ok:
			err_msg = "Failed to load .pck resource pack for %s" % chunk_id
	else:
		ok = _mount_glb_bytes(chunk_id, body, container)
		if not ok:
			err_msg = "GLTFDocument.append_from_buffer failed for %s" % chunk_id

	if not ok:
		container.free()
		_mark_chunk_failed(chunk_id, err_msg)
		_pump_downloads()
		return false

	return _commit_mounted_chunk(chunk_id, container, body.size(), elapsed_ms)


func mount_external_chunk_node(chunk_id: String, container: Node3D, byte_size: int, elapsed_ms: int = 0) -> bool:
	## Mounts an already-constructed chunk Node3D (e.g., procedural fallback or test fixture) through the
	## exact same capacity tracking, LRU clock, signal emission, and eviction pipeline.
	if not _chunks.has(chunk_id) or container == null:
		return false
	_cleanup_download_slot(chunk_id)
	return _commit_mounted_chunk(chunk_id, container, byte_size, elapsed_ms)


func _commit_mounted_chunk(chunk_id: String, container: Node3D, byte_size: int, elapsed_ms: int) -> bool:
	var c: Dictionary = _chunks[chunk_id]
	if is_instance_valid(world_root):
		if container.get_parent() != world_root:
			world_root.add_child(container)

	_loaded_nodes[chunk_id] = container
	c["state"] = ChunkState.LOADED
	c["retries"] = 0
	_touch_seq += 1
	c["last_touch_seq"] = _touch_seq
	_estimated_ram_mb += float(c.get("est_ram_mb", 0.0))
	_total_bytes_downloaded += byte_size

	chunk_loaded.emit(chunk_id, byte_size, elapsed_ms)
	streaming_progress.emit(_loaded_nodes.size(), _chunk_order.size())

	# Enforce post-mount eviction if player moved while download was in flight
	if _has_player_pos:
		var load_radius := float(tier_config.get("load_radius_m", 340.0))
		var evict_radius := maxf(load_radius + 40.0, float(tier_config.get("evict_radius_m", 420.0)))
		var max_active := maxi(1, int(tier_config.get("max_active_chunks", 2)))
		var ram_budget := maxf(64.0, float(tier_config.get("ram_budget_mb", 320.0)))
		_evict_distant_chunks(evict_radius, max_active, ram_budget, not _download_queue.is_empty())

	_pump_downloads()
	return true


func _mount_glb_bytes(_chunk_id: String, body: PackedByteArray, container: Node3D) -> bool:
	var doc := GLTFDocument.new()
	var state := GLTFState.new()
	var err := doc.append_from_buffer(body, "", state)
	if err != OK:
		return false
	var scene := doc.generate_scene(state)
	if scene == null:
		return false
	container.add_child(scene)
	return true


func _mount_pck_bytes(chunk_id: String, chunk_meta: Dictionary, body: PackedByteArray, container: Node3D) -> bool:
	DirAccess.make_dir_recursive_absolute(PCK_CACHE_DIR)
	var pck_path := "%s/%s.pck" % [PCK_CACHE_DIR, chunk_id]
	var f := FileAccess.open(pck_path, FileAccess.WRITE)
	if f == null:
		return false
	f.store_buffer(body)
	f.close()

	var loaded_ok := ProjectSettings.load_resource_pack(pck_path, true)
	if not loaded_ok:
		return false
	_loaded_pck_paths[chunk_id] = pck_path

	var scene_path := str(chunk_meta.get("scene_path", ""))
	if not scene_path.is_empty() and ResourceLoader.exists(scene_path):
		var res := ResourceLoader.load(scene_path)
		if res is PackedScene:
			var inst := (res as PackedScene).instantiate()
			if inst != null:
				container.add_child(inst)
	return true


func _fail_download(chunk_id: String, reason: String) -> void:
	_cleanup_download_slot(chunk_id)
	_mark_chunk_failed(chunk_id, reason)
	_pump_downloads()


func _mark_chunk_failed(chunk_id: String, reason: String) -> void:
	if _chunks.has(chunk_id):
		var c: Dictionary = _chunks[chunk_id]
		c["state"] = ChunkState.FAILED
		c["retries"] = int(c["retries"]) + 1
		c["retry_after_msec"] = Time.get_ticks_msec() + RETRY_BACKOFF_MSEC
	chunk_failed.emit(chunk_id, reason)


func _cleanup_download_slot(chunk_id: String) -> void:
	if not _active_downloads.has(chunk_id):
		return
	var slot: Dictionary = _active_downloads[chunk_id]
	_active_downloads.erase(chunk_id)
	var http_obj: Variant = slot.get("http", null)
	if http_obj is HTTPRequest and is_instance_valid(http_obj):
		var http := http_obj as HTTPRequest
		http.cancel_request()
		http.queue_free()


func _cancel_all_downloads() -> void:
	var ids := _active_downloads.keys()
	for cid: Variant in ids:
		_cleanup_download_slot(str(cid))


func _clear_loaded_chunks() -> void:
	var ids := _loaded_nodes.keys()
	for cid: Variant in ids:
		var node: Node3D = _loaded_nodes[cid] as Node3D
		if is_instance_valid(node):
			if node.get_parent() != null:
				node.get_parent().remove_child(node)
			_release_gpu_references(node)
			node.queue_free()
	_loaded_nodes.clear()
	_loaded_pck_paths.clear()


func _max_concurrent_downloads() -> int:
	return clampi(int(tier_config.get("max_concurrent_downloads", MAX_CONCURRENT_DOWNLOADS)), 1, MAX_CONCURRENT_DOWNLOADS)


func _resolve_chunk_url(rel_url: String) -> String:
	if rel_url.begins_with("http://") or rel_url.begins_with("https://") or _is_local_path(rel_url):
		return rel_url
	return base_url + rel_url.trim_prefix("/")


static func _is_local_path(url: String) -> bool:
	return url.begins_with("res://") or url.begins_with("user://") or url.begins_with("file://")


static func _chunk_edge_distance_xz(player_pos: Vector3, chunk_meta: Dictionary) -> float:
	var center: Vector3 = chunk_meta["center"] as Vector3
	var dx := player_pos.x - center.x
	var dz := player_pos.z - center.z
	var center_dist := sqrt(dx * dx + dz * dz)
	return maxf(0.0, center_dist - float(chunk_meta["radius_m"]))


# =============================================================================
# DIAGNOSTICS & STATS
# =============================================================================

func get_streaming_stats() -> Dictionary:
	## Returns live streaming telemetry: loaded chunks, queued downloads, RAM estimate, tier & evictions.
	var loaded_ids: Array[String] = []
	for cid: Variant in _loaded_nodes.keys():
		loaded_ids.append(str(cid))
	loaded_ids.sort()

	var active_ids: Array[String] = []
	for cid: Variant in _active_downloads.keys():
		active_ids.append(str(cid))
	active_ids.sort()

	return {
		"loaded_chunks": loaded_ids,
		"loaded_count": loaded_ids.size(),
		"total_chunks": _chunk_order.size(),
		"queued_downloads": _download_queue.duplicate(),
		"queued_count": _download_queue.size(),
		"active_downloads": active_ids,
		"active_download_count": active_ids.size(),
		"estimated_ram_mb": snappedf(_estimated_ram_mb, 0.1),
		"ram_budget_mb": int(tier_config.get("ram_budget_mb", 320)),
		"current_tier": str(tier_config.get("tier_id", TIER_IPHONE_SAFARI)),
		"tier_config": tier_config.duplicate(true),
		"evictions_count": _evictions_count,
		"total_bytes_downloaded": _total_bytes_downloaded,
		"last_player_pos": _last_player_pos,
	}
