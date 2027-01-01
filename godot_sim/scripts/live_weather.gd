class_name LivePortlandWeather
extends Node
## Live Hourly Portland Station 9 (45.51064, -122.62234) Weather & Clock Sync via Open-Meteo API:
##   - Free, zero-API-key real-time Portland weather (temp °F, humidity, cloud cover, rain/showers,
##     wind speed mph & direction, visibility, WMO condition code)
##   - Fetches immediately on _ready() when live_enabled == true & auto-refreshes every 3600s (1 hour)
##   - 60-second clock tick keeps local Portland time & calendar day-of-year advancing smoothly
##   - Safe offline / headless fallback with zero hangs or crashes & clean HUD status badge

signal weather_updated(data: Dictionary)
signal clock_tick(local_hour: float, day_of_year: int)

const OPEN_METEO_URL := "https://api.open-meteo.com/v1/forecast?latitude=45.51064&longitude=-122.62234&current=temperature_2m,relative_humidity_2m,precipitation,rain,showers,weather_code,cloud_cover,wind_speed_10m,wind_direction_10m,visibility,is_day&temperature_unit=fahrenheit&wind_speed_unit=mph&timezone=America/Los_Angeles"
const REFRESH_INTERVAL_SEC := 3600.0
const CLOCK_TICK_SEC := 60.0
const OFFLINE_RETRY_SEC := 300.0
const HTTP_TIMEOUT_SEC := 8.0

var live_enabled: bool = true
var allow_network_in_headless: bool = false
var last_data: Dictionary = {}
var is_online: bool = false
var using_offline_fallback: bool = false
var last_error: String = ""

var sim_condition_text: String = "Overcast"
var sim_temperature_f: float = 52.0

var http_req: HTTPRequest
var hourly_timer: Timer
var clock_timer: Timer
var _retry_timer: Timer
var _request_in_flight: bool = false


func _ready() -> void:
	name = "LivePortlandWeather"

	http_req = HTTPRequest.new()
	http_req.name = "OpenMeteoHTTP"
	http_req.timeout = HTTP_TIMEOUT_SEC
	add_child(http_req)
	http_req.request_completed.connect(_on_request_completed)

	hourly_timer = Timer.new()
	hourly_timer.name = "HourlyWeatherTimer"
	hourly_timer.wait_time = REFRESH_INTERVAL_SEC
	hourly_timer.one_shot = false
	hourly_timer.autostart = false
	add_child(hourly_timer)
	hourly_timer.timeout.connect(_on_hourly_timer_timeout)

	clock_timer = Timer.new()
	clock_timer.name = "PortlandClockTimer"
	clock_timer.wait_time = CLOCK_TICK_SEC
	clock_timer.one_shot = false
	clock_timer.autostart = false
	add_child(clock_timer)
	clock_timer.timeout.connect(_on_clock_timer_timeout)

	_retry_timer = Timer.new()
	_retry_timer.name = "OfflineRetryTimer"
	_retry_timer.wait_time = OFFLINE_RETRY_SEC
	_retry_timer.one_shot = true
	_retry_timer.autostart = false
	add_child(_retry_timer)
	_retry_timer.timeout.connect(_on_retry_timer_timeout)

	if live_enabled:
		hourly_timer.start()
		clock_timer.start()
		refresh_now()


func _exit_tree() -> void:
	if _request_in_flight and http_req != null and is_instance_valid(http_req):
		http_req.cancel_request()
	_request_in_flight = false
	if hourly_timer != null and is_instance_valid(hourly_timer):
		hourly_timer.stop()
	if clock_timer != null and is_instance_valid(clock_timer):
		clock_timer.stop()
	if _retry_timer != null and is_instance_valid(_retry_timer):
		_retry_timer.stop()


func set_live_enabled(on: bool) -> void:
	live_enabled = on
	if not is_inside_tree():
		return
	if live_enabled:
		if hourly_timer and hourly_timer.is_stopped():
			hourly_timer.start()
		if clock_timer and clock_timer.is_stopped():
			clock_timer.start()
		refresh_now()
	else:
		if hourly_timer:
			hourly_timer.stop()
		if clock_timer:
			clock_timer.stop()
		if _retry_timer:
			_retry_timer.stop()
		if _request_in_flight and http_req:
			http_req.cancel_request()
			_request_in_flight = false


func set_sim_state(condition_text: String, temp_f: float = 52.0) -> void:
	if not condition_text.strip_edges().is_empty():
		sim_condition_text = condition_text.strip_edges()
	sim_temperature_f = temp_f


func get_status_badge(fallback_condition: String = "", fallback_temp_f: float = -999.0) -> String:
	if live_enabled and bool(last_data.get("ok", false)):
		var temp_f := float(last_data.get("temperature_f", 54.0))
		var cond := String(last_data.get("condition_text", "Partly Cloudy"))
		var wind_mph := float(last_data.get("wind_speed_mph", 5.0))
		var wind_card := wind_deg_to_compass(float(last_data.get("wind_dir_deg", 215.0)))
		return "LIVE PDX • %.0f°F %s • Wind %s %.0f mph" % [temp_f, cond, wind_card, wind_mph]
	var sim_cond := fallback_condition.strip_edges() if not fallback_condition.strip_edges().is_empty() else sim_condition_text
	if sim_cond.is_empty():
		sim_cond = "Overcast"
	var sim_t := fallback_temp_f if fallback_temp_f > -500.0 else sim_temperature_f
	return "SIM • %s %.0f°F" % [sim_cond, sim_t]


func get_offline_fallback_data(error_reason: String = "Offline fallback") -> Dictionary:
	var tinfo := _get_local_time_info()
	return {
		"ok": false,
		"offline_fallback": true,
		"error": error_reason,
		"temperature_f": sim_temperature_f,
		"humidity_pct": 76.0,
		"cloud_cover": 0.78,
		"rain_mm_h": 0.0,
		"rain_intensity": 0.0,
		"wind_speed_mph": 7.0,
		"wind_dir_deg": 215.0,
		"visibility_m": 11000.0,
		"weather_code": 3,
		"condition_text": sim_condition_text,
		"local_hour": tinfo["local_hour"],
		"day_of_year": tinfo["day_of_year"],
		"updated_str": tinfo["updated_str"],
	}


func _is_headless_offline_guard() -> bool:
	if allow_network_in_headless:
		return false
	return DisplayServer.get_name() == "headless" or OS.has_feature("headless")


func refresh_now() -> void:
	if http_req == null or not is_inside_tree():
		return
	if _is_headless_offline_guard():
		is_online = false
		using_offline_fallback = true
		last_error = "Headless offline safe mode"
		weather_updated.emit(get_offline_fallback_data(last_error))
		return
	if _request_in_flight:
		http_req.cancel_request()
		_request_in_flight = false
	var err := http_req.request(OPEN_METEO_URL)
	if err != OK:
		is_online = false
		using_offline_fallback = true
		last_error = "HTTP request error %d" % err
		_schedule_offline_retry()
		weather_updated.emit(get_offline_fallback_data(last_error))
		return
	_request_in_flight = true


func _schedule_offline_retry() -> void:
	if live_enabled and _retry_timer != null and is_inside_tree() and _retry_timer.is_stopped():
		_retry_timer.start()


func _on_retry_timer_timeout() -> void:
	if live_enabled and not is_online:
		refresh_now()


func _on_hourly_timer_timeout() -> void:
	if live_enabled:
		refresh_now()


func _on_clock_timer_timeout() -> void:
	if not live_enabled:
		return
	var tinfo := _get_local_time_info()
	clock_tick.emit(float(tinfo["local_hour"]), int(tinfo["day_of_year"]))


func _on_request_completed(result: int, response_code: int, _headers: PackedStringArray, body: PackedByteArray) -> void:
	_request_in_flight = false

	if result != HTTPRequest.RESULT_SUCCESS or response_code != 200:
		is_online = false
		using_offline_fallback = true
		last_error = "HTTP %d (res=%d)" % [response_code, result]
		_schedule_offline_retry()
		weather_updated.emit(get_offline_fallback_data(last_error))
		return

	var text := body.get_string_from_utf8()
	var parsed: Variant = JSON.parse_string(text)
	if not (parsed is Dictionary):
		is_online = false
		using_offline_fallback = true
		last_error = "Invalid JSON response"
		_schedule_offline_retry()
		weather_updated.emit(get_offline_fallback_data(last_error))
		return

	var data := parse_open_meteo_payload(parsed as Dictionary)
	if not bool(data.get("ok", false)):
		is_online = false
		using_offline_fallback = true
		last_error = String(data.get("error", "Missing current weather payload"))
		_schedule_offline_retry()
		weather_updated.emit(data)
		return

	is_online = true
	using_offline_fallback = false
	last_error = ""
	if _retry_timer != null and not _retry_timer.is_stopped():
		_retry_timer.stop()
	last_data = data
	weather_updated.emit(data)


func parse_open_meteo_payload(root: Dictionary) -> Dictionary:
	var tinfo := _get_local_time_info()
	var cur_v: Variant = root.get("current", null)
	if not (cur_v is Dictionary):
		return get_offline_fallback_data("Missing current weather payload")

	var cur := cur_v as Dictionary
	var temp_f := _fval(cur, "temperature_2m", 58.0)
	var humidity_pct := clampf(_fval(cur, "relative_humidity_2m", 68.0), 0.0, 100.0)
	var cloud_pct := clampf(_fval(cur, "cloud_cover", 28.0), 0.0, 100.0)
	var cloud_cov := cloud_pct / 100.0
	var precip_mm := maxf(_fval(cur, "precipitation", 0.0), 0.0)
	var rain_mm := maxf(_fval(cur, "rain", 0.0), 0.0)
	var showers_mm := maxf(_fval(cur, "showers", 0.0), 0.0)
	var rain_mm_h := maxf(rain_mm + showers_mm, precip_mm)
	var wind_mph := maxf(_fval(cur, "wind_speed_10m", 5.0), 0.0)
	var wind_dir := fposmod(_fval(cur, "wind_direction_10m", 215.0), 360.0)
	var vis_m := clampf(_fval(cur, "visibility", 16000.0), 100.0, 40000.0)
	var wcode := int(_fval(cur, "weather_code", 0.0))

	var cond_text := _wmo_to_condition(wcode)
	var rain_int := _compute_rain_intensity(rain_mm_h, wcode)
	if wcode == 45 or wcode == 48:
		vis_m = minf(vis_m, 950.0)

	return {
		"ok": true,
		"offline_fallback": false,
		"temperature_f": temp_f,
		"humidity_pct": humidity_pct,
		"cloud_cover": cloud_cov,
		"rain_mm_h": rain_mm_h,
		"rain_intensity": rain_int,
		"wind_speed_mph": wind_mph,
		"wind_dir_deg": wind_dir,
		"visibility_m": vis_m,
		"weather_code": wcode,
		"condition_text": cond_text,
		"updated_str": tinfo["updated_str"],
		"local_hour": tinfo["local_hour"],
		"day_of_year": tinfo["day_of_year"],
	}


func _fval(d: Dictionary, key: String, default_val: float) -> float:
	var v: Variant = d.get(key, default_val)
	if v == null:
		return default_val
	if v is float or v is int:
		return float(v)
	if v is String and (v as String).is_valid_float():
		return float(v)
	return default_val


func _get_local_time_info() -> Dictionary:
	var dt := Time.get_datetime_dict_from_system()
	var hr := int(dt.get("hour", 14))
	var mn := int(dt.get("minute", 0))
	var sc := int(dt.get("second", 0))
	var yr := int(dt.get("year", 2026))
	var mo := int(dt.get("month", 5))
	var dy := int(dt.get("day", 20))
	var local_hour := float(hr) + float(mn) / 60.0 + float(sc) / 3600.0
	var doy := _compute_day_of_year(yr, mo, dy)
	return {
		"local_hour": local_hour,
		"day_of_year": doy,
		"updated_str": "%02d:%02d" % [hr, mn],
	}


func _compute_day_of_year(year: int, month: int, day: int) -> int:
	var mdays := [31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
	if (year % 4 == 0 and year % 100 != 0) or (year % 400 == 0):
		mdays[1] = 29
	var doy := clampi(day, 1, 31)
	var m_end := clampi(month - 1, 0, 11)
	for i in range(m_end):
		doy += int(mdays[i])
	return doy


func _compute_rain_intensity(rain_mm_h: float, wcode: int) -> float:
	var r := 0.0
	if rain_mm_h > 0.01:
		r = clampf(pow(rain_mm_h / 6.0, 0.65), 0.14, 1.0)
	match wcode:
		51:
			r = maxf(r, 0.16)
		53, 55, 56, 57:
			r = maxf(r, 0.28)
		61, 80:
			r = maxf(r, 0.38)
		63, 66, 81:
			r = maxf(r, 0.65)
		65, 67, 82, 95, 96, 99:
			r = maxf(r, 0.90)
		71, 73, 75, 77, 85, 86:
			r = maxf(r, 0.24)
	return clampf(r, 0.0, 1.0)


func _wmo_to_condition(code: int) -> String:
	match code:
		0:
			return "Clear Sky"
		1:
			return "Mainly Clear"
		2:
			return "Partly Cloudy"
		3:
			return "Overcast"
		45, 48:
			return "Fog"
		51:
			return "Light Drizzle"
		53, 55, 56, 57:
			return "Drizzle"
		61, 80:
			return "Light Rain"
		63, 66, 81:
			return "Rain"
		65, 67, 82:
			return "Heavy Rain"
		71, 73, 75, 77, 85, 86:
			return "Snow"
		95, 96, 99:
			return "Thunderstorm"
	return "Partly Cloudy"


static func wind_deg_to_compass(deg: float) -> String:
	var dirs := ["N", "NE", "E", "SE", "S", "SW", "W", "NW"]
	return dirs[int(round(fposmod(deg, 360.0) / 45.0)) % 8]
