class_name AICommandRadioClient
extends Node

## AI Command Radio Client — V15H-AI-INCIDENT-COMMANDER
## ======================================================
##
## Non-blocking Godot 4.8 bridge between `MaydayVoiceSystem` and the local
## Python microservice `scripts/ai_incident_commander_bridge.py`.
##
##  Real mic -> MaydayVoiceSystem captures 16 kHz mono WAV ->
##  this node POSTs the WAV path + LUNAR ctx to http://127.0.0.1:8799/mayday ->
##  bridge transcribes (mlx-whisper / whisper.cpp / openai-whisper), extracts
##  LUNAR, calls local Ollama on M1 Ultra (or the deterministic PF&R NFPA 1407
##  response engine) and returns a BC radio reply + tactical actions JSON ->
##  this node emits `ic_response_ready`, optionally plays the returned
##  macOS-`say` WAV on the radio bus.
##
## Safety contract: this client NEVER blocks a frame. The HTTP request
## uses Godot's async `HTTPRequest` with a short timeout. If the daemon is
## not running, it spawns `ai_incident_commander_bridge.py --wav ... --context
## ... --tts` in a background `WorkerThreadPool` task and parses the JSON
## blob it writes to stdout. Both paths are fire-and-forget from the caller's
## point of view — the signal is the only contract.
##
## Typical hookup (do once in main.gd):
##
##     var ic_client := AICommandRadioClient.new()
##     ic_client.name = "AICommandRadioClient"
##     add_child(ic_client)
##     ic_client.bind_to_mayday_system($MaydayVoiceSystem)
##     ic_client.ic_response_ready.connect(_on_ic_response)
##
## The node auto-tries daemon first, then CLI fallback, so you don't need to
## start the Python server manually — but for lowest latency you should.

const DEFAULT_ENDPOINT    := "http://127.0.0.1:8799/mayday"
const DEFAULT_HEALTH_URL  := "http://127.0.0.1:8799/health"
const DEFAULT_TIMEOUT_SEC := 12.0
const DEFAULT_BRIDGE_REL  := "../scripts/ai_incident_commander_bridge.py"
const REPLY_DIR           := "user://ic_replies"


signal ic_response_ready(
	transcript: String,
	radio_reply: String,
	actions: Array,
	lunar: Dictionary,
	tts_wav_path: String,
)
signal ic_request_failed(reason: String)


@export var endpoint_url: String = DEFAULT_ENDPOINT
@export var health_url: String   = DEFAULT_HEALTH_URL
@export var request_timeout_sec: float = DEFAULT_TIMEOUT_SEC
@export var bridge_script_path: String = ""   ## empty -> auto-resolve relative to res://
@export var request_tts: bool = true
@export var allow_llm: bool = true
@export var whisper_model: String = "small.en"
@export var ollama_model: String = "llama3.2:3b-instruct-q4_K_M"
@export var radio_bus_name: String = "RadioBus"
@export var auto_play_reply: bool = true


var _http: HTTPRequest = null
var _health_http: HTTPRequest = null
var _reply_player: AudioStreamPlayer = null
var _busy: bool = false
var _pending_lunar_ctx: Dictionary = {}
var _pending_wav_path: String = ""
var _daemon_available: bool = false
var _daemon_checked: bool = false
var _worker_lock := Mutex.new()


# --------------------------------------------------------------------------- #
# Lifecycle                                                                   #
# --------------------------------------------------------------------------- #

func _ready() -> void:
	_http = HTTPRequest.new()
	_http.timeout = request_timeout_sec
	_http.use_threads = true
	_http.request_completed.connect(_on_http_request_completed)
	add_child(_http)

	_health_http = HTTPRequest.new()
	_health_http.timeout = 1.5
	_health_http.use_threads = true
	_health_http.request_completed.connect(_on_health_check_completed)
	add_child(_health_http)

	_reply_player = AudioStreamPlayer.new()
	_reply_player.name = "ICReplyPlayer"
	if AudioServer.get_bus_index(radio_bus_name) >= 0:
		_reply_player.bus = radio_bus_name
	add_child(_reply_player)

	DirAccess.make_dir_recursive_absolute(ProjectSettings.globalize_path(REPLY_DIR))
	_probe_daemon_async()


# --------------------------------------------------------------------------- #
# Public API                                                                  #
# --------------------------------------------------------------------------- #

## Wire this client to an existing `MaydayVoiceSystem` instance. Call once.
func bind_to_mayday_system(mvs: Node) -> void:
	if mvs == null:
		push_warning("AICommandRadioClient: bind_to_mayday_system(null) — ignored")
		return
	if not mvs.has_signal("mayday_audio_captured"):
		push_warning("AICommandRadioClient: node %s lacks mayday_audio_captured signal"
			% mvs.name)
		return
	var cb := Callable(self, "_on_mayday_audio_captured")
	if not mvs.is_connected("mayday_audio_captured", cb):
		mvs.connect("mayday_audio_captured", cb)


## Submit a mayday WAV + LUNAR context directly (useful for replay/tests).
func submit_mayday(wav_path: String, lunar_ctx: Dictionary) -> void:
	if wav_path.is_empty():
		emit_signal("ic_request_failed", "empty_wav_path")
		return
	var abs_wav := ProjectSettings.globalize_path(wav_path)
	if not FileAccess.file_exists(wav_path) and not FileAccess.file_exists(abs_wav):
		emit_signal("ic_request_failed", "wav_missing: %s" % wav_path)
		return

	_pending_lunar_ctx = lunar_ctx.duplicate(true)
	_pending_wav_path  = abs_wav

	if _daemon_available:
		_submit_via_http(abs_wav, lunar_ctx)
	else:
		_submit_via_worker(abs_wav, lunar_ctx)


# --------------------------------------------------------------------------- #
# MaydayVoiceSystem signal handler                                            #
# --------------------------------------------------------------------------- #

func _on_mayday_audio_captured(
	wav_path: String,
	_pcm_mono: PackedFloat32Array,
	_sample_rate: int,
	lunar_ctx: Dictionary,
) -> void:
	if _busy:
		# One outstanding IC request at a time — avoid doubling up on LLM calls.
		push_warning("AICommandRadioClient: dropping mayday, previous request still in flight")
		return
	_busy = true
	submit_mayday(wav_path, lunar_ctx)


# --------------------------------------------------------------------------- #
# Daemon probe                                                                #
# --------------------------------------------------------------------------- #

func _probe_daemon_async() -> void:
	if _daemon_checked:
		return
	_daemon_checked = true
	var err := _health_http.request(
		health_url,
		PackedStringArray(["Accept: application/json"]),
		HTTPClient.METHOD_GET,
	)
	if err != OK:
		_daemon_available = false


func _on_health_check_completed(
	_result: int, response_code: int, _headers: PackedStringArray, _body: PackedByteArray,
) -> void:
	_daemon_available = (response_code == 200)


# --------------------------------------------------------------------------- #
# HTTP path                                                                   #
# --------------------------------------------------------------------------- #

func _submit_via_http(abs_wav: String, lunar_ctx: Dictionary) -> void:
	var payload := {
		"wav_path":  abs_wav,
		"lunar_ctx": lunar_ctx,
		"tts":       request_tts,
		"allow_llm": allow_llm,
		"model":     ollama_model,
		"whisper":   whisper_model,
	}
	var body := JSON.stringify(payload)
	var err := _http.request(
		endpoint_url,
		PackedStringArray([
			"Content-Type: application/json",
			"Accept: application/json",
		]),
		HTTPClient.METHOD_POST,
		body,
	)
	if err != OK:
		push_warning("AICommandRadioClient: HTTPRequest.request() error %d, falling back to worker" % err)
		_submit_via_worker(abs_wav, lunar_ctx)


func _on_http_request_completed(
	result: int,
	response_code: int,
	_headers: PackedStringArray,
	body: PackedByteArray,
) -> void:
	if result != HTTPRequest.RESULT_SUCCESS or response_code != 200:
		push_warning("AICommandRadioClient: HTTP result=%d code=%d, falling back to worker"
			% [result, response_code])
		_daemon_available = false
		_submit_via_worker(_pending_wav_path, _pending_lunar_ctx)
		return

	var text := body.get_string_from_utf8()
	var parsed: Variant = JSON.parse_string(text)
	if typeof(parsed) != TYPE_DICTIONARY:
		_fail("bad_json_from_http")
		return
	_dispatch_response(parsed)


# --------------------------------------------------------------------------- #
# WorkerThreadPool CLI fallback                                               #
# --------------------------------------------------------------------------- #

func _submit_via_worker(abs_wav: String, lunar_ctx: Dictionary) -> void:
	var script_abs := _resolve_bridge_script()
	if script_abs.is_empty() or not FileAccess.file_exists(script_abs):
		_fail("bridge_script_missing: %s" % script_abs)
		return

	var ctx_path := _write_temp_context(lunar_ctx)
	var payload := {
		"script": script_abs,
		"wav":    abs_wav,
		"ctx":    ctx_path,
		"tts":    request_tts,
		"allow_llm": allow_llm,
		"model":  ollama_model,
		"whisper": whisper_model,
	}
	WorkerThreadPool.add_task(_worker_run_bridge.bind(payload), true,
		"ai_ic_bridge")


func _worker_run_bridge(payload: Dictionary) -> void:
	_worker_lock.lock()
	var script_abs: String = payload["script"]
	var wav_abs:    String = payload["wav"]
	var ctx_path:   String = payload["ctx"]
	var args := [
		script_abs,
		"--wav", wav_abs,
		"--context", ctx_path,
	]
	if bool(payload.get("tts", true)):
		args.append("--tts")
	if not bool(payload.get("allow_llm", true)):
		args.append("--no-llm")
	args.append("--model");   args.append(String(payload.get("model", "")))
	args.append("--whisper-model"); args.append(String(payload.get("whisper", "")))

	var out: Array = []
	var rc := OS.execute("python3", args, out, true, false)
	var combined := ""
	for line in out:
		combined += String(line)
	_worker_lock.unlock()

	if rc != 0:
		call_deferred("_fail", "bridge_exit_%d" % rc)
		return

	var json_start := combined.find("{")
	if json_start < 0:
		call_deferred("_fail", "bridge_no_json")
		return
	var json_body := combined.substr(json_start)
	var parsed: Variant = JSON.parse_string(json_body)
	if typeof(parsed) != TYPE_DICTIONARY:
		call_deferred("_fail", "bridge_bad_json")
		return
	call_deferred("_dispatch_response", parsed)


# --------------------------------------------------------------------------- #
# Response handling                                                           #
# --------------------------------------------------------------------------- #

func _dispatch_response(data: Dictionary) -> void:
	_busy = false
	var transcript := String(data.get("transcript", ""))
	var reply      := String(data.get("ic_radio_reply", ""))
	var actions: Array = data.get("actions", [])
	var lunar:   Dictionary = data.get("lunar", {})
	var tts_wav := String(data.get("tts_wav_path", ""))

	if auto_play_reply and not tts_wav.is_empty() and FileAccess.file_exists(tts_wav):
		_play_reply_wav(tts_wav)

	emit_signal("ic_response_ready", transcript, reply, actions, lunar, tts_wav)


func _play_reply_wav(wav_path: String) -> void:
	var f := FileAccess.open(wav_path, FileAccess.READ)
	if f == null:
		return
	var bytes := f.get_buffer(f.get_length())
	f.close()
	var stream := AudioStreamWAV.new()
	stream.data = bytes
	stream.format = AudioStreamWAV.FORMAT_16_BITS
	stream.mix_rate = 22050
	stream.stereo = false
	_reply_player.stream = stream
	_reply_player.play()


func _fail(reason: String) -> void:
	_busy = false
	push_warning("AICommandRadioClient: " + reason)
	emit_signal("ic_request_failed", reason)


# --------------------------------------------------------------------------- #
# Helpers                                                                     #
# --------------------------------------------------------------------------- #

func _resolve_bridge_script() -> String:
	if not bridge_script_path.is_empty():
		var override_abs := ProjectSettings.globalize_path(bridge_script_path)
		if FileAccess.file_exists(override_abs):
			return override_abs
	# res:// is godot_sim/; the Python lives in ../scripts/
	var rel_abs := ProjectSettings.globalize_path("res://").path_join(DEFAULT_BRIDGE_REL)
	rel_abs = rel_abs.simplify_path()
	if FileAccess.file_exists(rel_abs):
		return rel_abs
	return ""


func _write_temp_context(lunar_ctx: Dictionary) -> String:
	var sanitized := {}
	for k in lunar_ctx.keys():
		var v: Variant = lunar_ctx[k]
		if v is Vector3:
			sanitized[k] = [v.x, v.y, v.z]
		else:
			sanitized[k] = v
	var dir_abs := ProjectSettings.globalize_path(REPLY_DIR)
	DirAccess.make_dir_recursive_absolute(dir_abs)
	var ctx_path := "%s/ctx_%d.json" % [dir_abs, int(Time.get_unix_time_from_system() * 1000)]
	var f := FileAccess.open(ctx_path, FileAccess.WRITE)
	if f == null:
		return ""
	f.store_string(JSON.stringify(sanitized))
	f.flush()
	f.close()
	return ctx_path
