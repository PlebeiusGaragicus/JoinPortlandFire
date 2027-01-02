extends Control
## First scene of the small macOS download. That app holds only the engine and this script; the game itself is one
## large .pck, which is fetched once from the GitHub Release, kept in user://packs, and mounted before the title screen.
##
## scripts/build_macos_release.py makes this the main scene in its staged copy only. A source checkout and the
## single-file (--monolithic) release start at boot_splash.tscn and never come here.
##
## Every file is checked against the SHA-256 values in res://release_pack_config.json, which is inside the signed app,
## so neither the server nor the published manifest has to be trusted.
##
## This script must not name any game class: they do not exist until the pack is mounted.
##
## STATION9_PACK_URL=http://127.0.0.1:8009   fetch the parts from there (a folder, or the URL of a file in it)
## --local-pack /absolute/path.pck           mount this file as it is, without download or checks

const CONFIG_PATH := "res://release_pack_config.json"
const GAME_SCENE := "res://scenes/boot_splash.tscn"
const PACK_DIR := "user://packs"

const CHUNK := 1 << 20             ## Bytes read from disk at a time; memory use stays near CHUNK + GZIP_BUFFER
const GZIP_BUFFER := 8 << 20
const HTTP_CHUNK := 4 << 20        ## The most that is received in one frame
const STALL_S := 30.0              ## A connection that delivers nothing for this long is dropped
const MAX_FAILURES := 5            ## In a row, without a single new byte, before the Retry button appears
const SPEED_SAMPLE_S := 0.5

const BACKGROUND := Color("#0b0c0e")
const CRIMSON := Color("#c8372d")
const TRACK := Color("#1d1f24")
const TEXT := Color("#f2f0ec")
const MUTED := Color("#8d9097")

var _config: Dictionary = {}
var _parts: Array = []
var _base_url := ""
var _pack := ""                    ## The cached game data
var _pack_bytes := 0
var _pack_sha := ""

var _thread: Thread
var _stopping := false             ## Tells the worker thread to give up, because the window was closed
var _work_done := 0                ## Bytes handled by the worker thread

var _status_lbl: Label
var _detail_lbl: Label
var _bar: ProgressBar
var _retry_btn: Button
var _speed := 0.0
var _speed_bytes := 0
var _speed_ms := 0


func _ready() -> void:
	var local := _argument("--local-pack")
	if local != "":
		if not _start_game(local):
			_build_ui()
			_show_error("This file is not usable game data: " + local, false)
		return
	if not _read_config():
		_build_ui()
		_show_error("This copy of the app is incomplete. Please download it again.", false)
		return
	if _is_cached() and _start_game(_pack):
		return

	_build_ui()
	while true:
		var error: String = await _install()
		if error == "":
			if _start_game(_pack):
				return
			_remove(_marker())
			error = "The game data could not be opened."
		_show_error(error, true)
		await _retry_btn.pressed
		_retry_btn.hide()


func _exit_tree() -> void:
	_stopping = true
	if _thread != null and _thread.is_started():
		_thread.wait_to_finish()


# =============================================================================
# CONFIGURATION AND CACHE
# =============================================================================

func _argument(option: String) -> String:
	var args := OS.get_cmdline_args() + OS.get_cmdline_user_args()
	for i in range(args.size()):
		if args[i].begins_with(option + "="):
			return args[i].substr(option.length() + 1)
		if args[i] == option and i + 1 < args.size():
			return args[i + 1]
	return ""


func _read_config() -> bool:
	if not FileAccess.file_exists(CONFIG_PATH):
		return false
	var parsed: Variant = JSON.parse_string(FileAccess.get_file_as_string(CONFIG_PATH))
	if not parsed is Dictionary:
		return false
	_config = parsed
	_parts = _config.get("parts", [])
	_pack_bytes = int(_config.get("pck_bytes", 0))
	_pack_sha = str(_config.get("expected_pck_sha256", ""))
	_pack = "%s/station9_full_%s.pck" % [PACK_DIR, _config.get("version", "")]
	_base_url = OS.get_environment("STATION9_PACK_URL")
	if _base_url == "":
		_base_url = str(_config.get("manifest_url", ""))
	if _base_url.ends_with(".json") or _base_url.ends_with(".gz"):
		_base_url = _base_url.get_base_dir()
	_base_url = _base_url.trim_suffix("/")
	return not _parts.is_empty() and _pack_bytes > 0 and _pack_sha.length() == 64 and _base_url != ""


func _marker() -> String:
	return _pack + ".verified"


## The marker names the hash, so a release that was published again under the same version is fetched again.
func _is_cached() -> bool:
	return _file_size(_pack) == _pack_bytes and FileAccess.file_exists(_marker()) \
			and FileAccess.get_file_as_string(_marker()).strip_edges() == _pack_sha


func _start_game(pack: String) -> bool:
	if not FileAccess.file_exists(pack) or not ProjectSettings.load_resource_pack(pack, true):
		return false
	if not ResourceLoader.exists(GAME_SCENE):
		return false
	print("[BOOTSTRAP] %d ms  mounted %s" % [Time.get_ticks_msec(), pack])
	get_tree().change_scene_to_file.call_deferred(GAME_SCENE)
	return true


func _file_size(path: String) -> int:
	if not FileAccess.file_exists(path):
		return 0
	var file := FileAccess.open(path, FileAccess.READ)
	return file.get_length() if file != null else 0


func _remove(path: String) -> void:
	if FileAccess.file_exists(path):
		DirAccess.remove_absolute(path)


# =============================================================================
# INSTALLATION. These functions return "" or a message for the player.
# =============================================================================

func _install() -> String:
	DirAccess.make_dir_recursive_absolute(PACK_DIR)
	var unpacked := _pack + ".tmp"
	_remove(_marker())
	_remove(_pack)
	_remove(unpacked)

	var total := 0
	var present := 0
	for part: Dictionary in _parts:
		total += int(part["bytes"])
		present += maxi(_file_size(_part_path(part)), _file_size(_part_path(part) + ".partial"))
	var needed := total - present + _pack_bytes
	var dir := DirAccess.open(PACK_DIR)
	if dir == null:
		return "The folder for the game data could not be created."
	var free := dir.get_space_left()
	if free > 0 and free < needed:
		return "Not enough disk space: %.1f GB needed, %.1f GB free." % [needed / 1e9, free / 1e9]

	var before := 0
	var paths: Array[String] = []
	for part: Dictionary in _parts:
		var error: String = await _fetch_part(part, before, total)
		if error != "":
			return error
		before += int(part["bytes"])
		paths.append(_part_path(part))

	_status_lbl.text = "Unpacking full-quality game data..."
	var failed: String = await _in_thread(_unpack.bind(paths, unpacked), _pack_bytes)
	if failed != "":
		_remove(unpacked)
		return failed
	_status_lbl.text = "Checking game data..."
	var sha: String = await _in_thread(_sha256.bind(unpacked), _pack_bytes)
	if sha != _pack_sha:
		_remove(unpacked)
		return "The unpacked game data is damaged."

	# The marker goes first: without the .pck it means nothing, so the rename is the moment the cache becomes valid
	var mark := FileAccess.open(_marker(), FileAccess.WRITE)
	if mark == null or not mark.store_string(_pack_sha):
		return "The game data could not be saved."
	mark.close()
	if DirAccess.rename_absolute(unpacked, _pack) != OK:
		return "The game data could not be saved."
	for file in DirAccess.get_files_at(PACK_DIR):
		for part: Dictionary in _parts:
			if file.begins_with(str(part["file"])):
				_remove(PACK_DIR.path_join(file))
	_status_lbl.text = "Starting..."
	return ""


func _part_path(part: Dictionary) -> String:
	return PACK_DIR.path_join(str(part["file"]))


## Leaves the verified part at _part_path(). What has arrived so far is kept in .partial, so that a dropped connection
## or a closed app continues where it stopped. Each request writes to a file of its own, named after the offset it
## started at: HTTPRequest's append mode would overwrite the partial file with the error page of a busy server.
func _fetch_part(part: Dictionary, before: int, total: int) -> String:
	var path := _part_path(part)
	var partial := path + ".partial"
	var bytes := int(part["bytes"])
	if _file_size(path) == bytes:
		return ""
	_remove(path)
	_status_lbl.text = "Downloading full-quality game data..."
	_speed = 0.0
	_speed_ms = 0
	var leftover := "%s.%d.tmp" % [path, _file_size(partial)]
	if _file_size(leftover) > 0:               # the app was closed during a request
		await _in_thread(_append.bind(leftover, partial, bytes), bytes)

	var failures := 0
	while true:
		var have := _file_size(partial)
		if have == bytes:
			break
		if have > bytes:
			_remove(partial)
			have = 0
		var tmp := "%s.%d.tmp" % [path, have]
		_remove(tmp)
		var http := HTTPRequest.new()
		# No use_threads: that mode reads in a loop that ends only when a whole chunk is there, so on a dead connection
		# cancel_request(), which waits for the thread, would freeze the app for good
		http.accept_gzip = false
		http.download_chunk_size = HTTP_CHUNK
		http.keep_partial_download = true
		http.download_file = tmp
		add_child(http)
		var reply: Array[int] = []
		http.request_completed.connect(
			func(result: int, code: int, _headers: PackedStringArray, _body: PackedByteArray) -> void:
				reply.append(result)
				reply.append(code))
		var headers := PackedStringArray(["User-Agent: Station9Simulator"])
		if have > 0:
			headers.append("Range: bytes=%d-" % have)
		if http.request("%s/%s" % [_base_url, str(part["file"])], headers) != OK:
			http.queue_free()
			return "The download address is not valid."

		var last := 0
		var moved_ms := Time.get_ticks_msec()
		while reply.is_empty():
			await get_tree().process_frame
			var got := http.get_downloaded_bytes()
			if got != last:
				last = got
				moved_ms = Time.get_ticks_msec()
			elif Time.get_ticks_msec() - moved_ms > STALL_S * 1000.0:
				http.cancel_request()
				reply.append(HTTPRequest.RESULT_TIMEOUT)
				reply.append(0)
			_show_download(before + got + (0 if http.get_body_size() == bytes else have), total)
		var body := http.get_body_size()
		http.queue_free()

		# The announced length tells what was sent: the whole part, the rest of it, or something else
		if body == bytes:
			if _file_size(tmp) > have:
				_remove(partial)
				DirAccess.rename_absolute(tmp, partial)
		elif body == bytes - have:
			var error: String = await _in_thread(_append.bind(tmp, partial, bytes), bytes)
			if error != "":
				return error
		_remove(tmp)

		if reply[0] in [HTTPRequest.RESULT_DOWNLOAD_FILE_CANT_OPEN, HTTPRequest.RESULT_DOWNLOAD_FILE_WRITE_ERROR]:
			return "The game data could not be saved. Is the disk full?"
		if reply[1] in [401, 403, 404, 410]:
			return "The server does not have the data for version %s (HTTP %d)." % [_config.get("version", ""), reply[1]]
		if _file_size(partial) == bytes:
			break
		failures = 0 if _file_size(partial) > have else failures + 1
		print("[BOOTSTRAP] request ended early: result %d, HTTP %d, %d of %d bytes" % [reply[0], reply[1], _file_size(partial), bytes])
		if failures >= MAX_FAILURES:
			return "The download server cannot be reached. Check your internet connection."
		_detail_lbl.text = "Connection lost. Reconnecting..."
		await get_tree().create_timer(pow(2.0, failures)).timeout

	_status_lbl.text = "Checking download..."
	var sha: String = await _in_thread(_sha256.bind(partial), bytes)
	if sha != str(part["sha256"]):
		_remove(partial)
		return "The download was damaged on the way."
	if DirAccess.rename_absolute(partial, path) != OK:
		return "The game data could not be saved."
	return ""


# =============================================================================
# WORKER THREAD. Nothing below here, up to the next heading, may touch a node.
# =============================================================================

## Runs a job next to the main loop, so that the window stays responsive, and shows _work_done on the bar.
func _in_thread(job: Callable, total: int) -> Variant:
	_work_done = 0
	_thread = Thread.new()
	_thread.start(job)
	while _thread.is_alive():
		_bar.value = 100.0 * _work_done / maxf(total, 1.0)
		_detail_lbl.text = "%d / %d MB" % [_work_done / 1000000.0, total / 1000000.0]
		await get_tree().process_frame
	return _thread.wait_to_finish()


func _sha256(path: String) -> String:
	var file := FileAccess.open(path, FileAccess.READ)
	if file == null:
		return ""
	var hasher := HashingContext.new()
	hasher.start(HashingContext.HASH_SHA256)
	var left := file.get_length()
	while left > 0 and not _stopping:
		var chunk := file.get_buffer(mini(CHUNK, left))
		if chunk.is_empty():
			return ""
		hasher.update(chunk)
		left -= chunk.size()
		_work_done += chunk.size()
	return hasher.finish().hex_encode()


## Moves the contents of `from` to the end of `to`. More than `limit` bytes cannot be right and are dropped.
func _append(from: String, to: String, limit: int) -> String:
	if not FileAccess.file_exists(to):
		if FileAccess.file_exists(from) and DirAccess.rename_absolute(from, to) != OK:
			return "The game data could not be saved."
		return ""
	var source := FileAccess.open(from, FileAccess.READ)
	var target := FileAccess.open(to, FileAccess.READ_WRITE)
	if source == null or target == null or source.get_length() + target.get_length() > limit:
		_remove(from)
		return ""
	target.seek_end()
	var left := source.get_length()
	while left > 0 and not _stopping:
		var chunk := source.get_buffer(mini(CHUNK, left))
		if chunk.is_empty() or not target.store_buffer(chunk):
			return "The game data could not be saved. Is the disk full?"
		left -= chunk.size()
		_work_done += chunk.size()
	source.close()
	if left == 0:
		_remove(from)
	return ""


## Each part is a complete .gz of the next stretch of the .pck. FileAccess.open_compressed() cannot read those: its
## "gzip" mode is a container of Godot's own.
func _unpack(paths: Array[String], to: String) -> String:
	var target := FileAccess.open(to, FileAccess.WRITE)
	if target == null:
		return "The game data could not be saved."
	for path in paths:
		var source := FileAccess.open(path, FileAccess.READ)
		var gzip := StreamPeerGZIP.new()
		if source == null or gzip.start_decompression(false, GZIP_BUFFER) != OK:
			return "The downloaded game data could not be read."
		var left := source.get_length()
		while left > 0:
			if _stopping:
				return "Stopped."
			var chunk := source.get_buffer(mini(CHUNK, left))
			if chunk.is_empty():
				return "The downloaded game data could not be read."
			left -= chunk.size()
			while not chunk.is_empty():          # one chunk can hold more than the buffer takes at once
				var put: Array = gzip.put_partial_data(chunk)
				var count := gzip.get_available_bytes()
				if int(put[0]) != OK or (int(put[1]) == 0 and count == 0):
					source.close()
					_remove(path)
					return "The downloaded game data is damaged."
				if count > 0:
					var got: Array = gzip.get_data(count)
					if not target.store_buffer(got[1]):
						return "The game data could not be saved. Is the disk full?"
					_work_done += count
				chunk = chunk.slice(int(put[1]))
	target.flush()
	return "" if target.get_error() == OK else "The game data could not be saved. Is the disk full?"


# =============================================================================
# SCREEN
# =============================================================================

func _show_download(done: int, total: int) -> void:
	var now := Time.get_ticks_msec()
	if _speed_ms == 0 or done < _speed_bytes:
		_speed_ms = now
		_speed_bytes = done
	elif now - _speed_ms >= SPEED_SAMPLE_S * 1000.0:
		var current := (done - _speed_bytes) * 1000.0 / (now - _speed_ms)
		_speed = current if _speed == 0.0 else lerpf(_speed, current, 0.2)
		_speed_ms = now
		_speed_bytes = done
	_bar.value = 100.0 * done / maxf(total, 1.0)
	var text := "%d / %d MB" % [done / 1000000.0, total / 1000000.0]
	if _speed > 1000.0:
		text += "     %.1f MB/s     %s left" % [_speed / 1e6, _duration((total - done) / _speed)]
	_detail_lbl.text = text


func _duration(seconds: float) -> String:
	if seconds < 60.0:
		return "%d s" % ceili(seconds)
	if seconds < 3600.0:
		return "%d min" % ceili(seconds / 60.0)
	return "%.1f h" % (seconds / 3600.0)


func _show_error(message: String, can_retry: bool) -> void:
	push_error("[BOOTSTRAP] " + message)
	_status_lbl.text = message
	_detail_lbl.text = "Select Retry to try again." if can_retry else ""
	_bar.visible = can_retry
	_retry_btn.visible = can_retry
	if can_retry:
		_retry_btn.grab_focus()


func _label(text: String, font_size: int, color: Color) -> Label:
	var label := Label.new()
	label.text = text
	label.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	label.add_theme_font_size_override("font_size", font_size)
	label.add_theme_color_override("font_color", color)
	return label


func _box(color: Color) -> StyleBoxFlat:
	var box := StyleBoxFlat.new()
	box.bg_color = color
	box.set_corner_radius_all(4)
	return box


func _gap(height: float) -> Control:
	var gap := Control.new()
	gap.custom_minimum_size.y = height
	return gap


func _build_ui() -> void:
	var font := SystemFont.new()
	font.font_names = PackedStringArray(["Helvetica Neue", "Arial"])
	theme = Theme.new()
	theme.default_font = font

	var back := ColorRect.new()
	back.color = BACKGROUND
	back.set_anchors_preset(Control.PRESET_FULL_RECT)
	add_child(back)
	var center := CenterContainer.new()
	center.set_anchors_preset(Control.PRESET_FULL_RECT)
	add_child(center)
	var column := VBoxContainer.new()
	column.custom_minimum_size.x = 720.0
	column.add_theme_constant_override("separation", 10)
	center.add_child(column)

	column.add_child(_label("STATION 9", 64, TEXT))
	column.add_child(_label("Portland Fire & Rescue  ·  FMA 09 Simulator", 20, MUTED))
	column.add_child(_gap(44.0))
	_status_lbl = _label("Preparing...", 20, TEXT)
	column.add_child(_status_lbl)
	_bar = ProgressBar.new()
	_bar.show_percentage = false
	_bar.custom_minimum_size.y = 8.0
	_bar.step = 0.0
	_bar.add_theme_stylebox_override("background", _box(TRACK))
	_bar.add_theme_stylebox_override("fill", _box(CRIMSON))
	column.add_child(_bar)
	_detail_lbl = _label("", 16, MUTED)
	column.add_child(_detail_lbl)
	column.add_child(_gap(20.0))
	column.add_child(_label("This happens only once. Afterwards the game starts at once, also without internet.", 16, MUTED))
	column.add_child(_gap(8.0))
	_retry_btn = Button.new()
	_retry_btn.text = "Retry"
	_retry_btn.custom_minimum_size = Vector2(160.0, 44.0)
	_retry_btn.size_flags_horizontal = Control.SIZE_SHRINK_BEGIN
	_retry_btn.add_theme_font_size_override("font_size", 18)
	for state: String in ["normal", "hover", "pressed", "focus"]:
		_retry_btn.add_theme_stylebox_override(state, _box(CRIMSON.lightened(0.12) if state == "hover" else CRIMSON))
	_retry_btn.hide()
	column.add_child(_retry_btn)
