#!/usr/bin/env python3
"""V15S acceptance gate for godot_sim/scripts/fire_zone_dynamics.gd.

Runs the real GDScript model in headless Godot. The Godot side only drives the scenarios and dumps raw samples; every
pass/fail decision is made here. The runner script lives in a temp directory, so the repo is left untouched.

    python3 scripts/verify_v15s_smoke_physics.py [--json report.json]

Exit code 0 when every check passes. Set GODOT to use another binary.
"""
import argparse
import json
import math
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GODOT = os.environ.get("GODOT", "/Applications/Godot.app/Contents/MacOS/Godot")
MODEL = "res://scripts/fire_zone_dynamics.gd"
MARK = "@@V15S@@"

RUNNER = r'''
extends SceneTree
const Z = preload("res://scripts/fire_zone_dynamics.gd")
const DT := 1.0 / 60.0
const MARK := "@@V15S@@"

func _initialize() -> void:
	s1(); s2(); s3(); s4(); s5(); s6(); rates(); glass(); perf(); fuzz()
	print(MARK + JSON.stringify({"name": "done"}))
	quit(0)

func make() -> Z:
	var z: Z = Z.new()
	z.setup(30.0, 2.65, 1.5)
	z.add_vent("door", "door", Vector3(0, 1, 2.5), Vector3.BACK, 0.91, 2.08, 0.0)
	z.add_vent("win", "window", Vector3(3, 1.6, 0), Vector3.RIGHT, 1.1, 1.3, 0.95)
	return z

func snap(z: Z, t: float, ev: Dictionary) -> Dictionary:
	var s: Dictionary = z.get_vvdc_state()
	for k: String in ["color_rgb", "attic_color_rgb"]:
		var c: Color = s[k]
		s[k] = [c.r, c.g, c.b]
	s["t"] = t
	s["pyr_kg"] = z.fuel_pyrolyzate_kg
	s["glass"] = z.thermal_glass_stress
	s["ev_flash"] = ev.get("flashover_started", false)
	s["ev_bd"] = ev.get("backdraft_started", false)
	s["ev_blast"] = ev.get("backdraft_detonated", false)
	s["broken"] = ev.get("auto_broken_vents", [])
	s["inrush_sec"] = z.backdraft_inrush_sec
	return s

## acts: {step index: Callable}
func run(name: String, z: Z, seconds: float, acts: Dictionary = {}, water: Vector2 = Vector2(-1, -1), dt: float = DT) -> void:
	var rows: Array = [snap(z, 0.0, {})]
	for i: int in roundi(seconds / dt):
		if acts.has(i):
			acts[i].call()
		var t: float = i * dt
		if t >= water.x and t < water.y:
			z.apply_water(150.0, 125.0, dt)
		var ev: Dictionary = z.step(dt)
		rows.append(snap(z, (i + 1) * dt, ev))
	print(MARK + JSON.stringify({"name": name, "rows": rows}, "", true, true))

func s1() -> void:
	var z := make(); z.open_vent("win"); z.ignite()
	run("S1", z, 18.0)
	z = make(); z.preset_scenario("incipient")
	run("P1", z, 6.0)

func s2() -> void:
	var z := make(); z.ignite(true)
	run("S2", z, 28.0)
	z = make(); z.preset_scenario("attic_eave_push")
	run("P2", z, 10.0)

func s3() -> void:
	# Leakage only: no window, so the glass cannot vent the room.
	var z: Z = Z.new(); z.setup(30.0, 2.65, 1.5); z.ignite()
	run("S3", z, 65.0)
	z = make(); z.preset_scenario("vent_limited_pumping")
	run("P3", z, 15.0)

func s4() -> void:
	var z := make(); z.preset_scenario("door_open_flashover", false)
	run("S4", z, 16.0, {0: func() -> void: z.open_vent("door")})
	var c := make(); c.preset_scenario("door_open_flashover", false)
	run("S4_closed", c, 16.0)
	var a := make(); a.preset_scenario("door_open_flashover")
	run("P4", a, 16.0)

func s5() -> void:
	var z := make(); z.preset_scenario("pre_backdraft")
	run("S5a", z, 12.0, {0: func() -> void: z.open_vent("door")})
	var c := make(); c.preset_scenario("pre_backdraft")
	run("S5b", c, 16.0, {0: func() -> void: c.register_roof_ventilation(1.5), 240: func() -> void: c.open_vent("door")})
	# Same four-second wait and same door, no roof cut: the blast must still happen.
	var n := make(); n.preset_scenario("pre_backdraft")
	run("S5b_nocut", n, 8.0, {240: func() -> void: n.open_vent("door")})
	# A door that swings open over half a second is still one opening.
	var w := make(); w.preset_scenario("pre_backdraft")
	var acts: Dictionary = {}
	for i: int in 30:
		acts[i] = func() -> void: w.open_vent("door", (i + 1) / 30.0)
	run("S5_swing", w, 4.0, acts)

func s6() -> void:
	var z := make(); z.preset_scenario("water_steam_shift", false)
	run("S6", z, 12.0, {}, Vector2(0.0, 4.0))
	var d := make(); d.preset_scenario("water_steam_shift", false)
	run("S6_dry", d, 4.0)
	var a := make(); a.preset_scenario("water_steam_shift")
	run("P6", a, 5.0)

func rates() -> void:
	for hz: int in [10, 20, 60, 120]:
		var z := make(); z.preset_scenario("door_open_flashover")
		run("R%d" % hz, z, 16.0, {}, Vector2(-1, -1), 1.0 / hz)
	var b := make(); b.preset_scenario("door_open_flashover")
	run("R60b", b, 16.0)

func glass() -> void:
	var z := make(); z.preset_scenario("vent_limited_pumping")
	run("G", z, 90.0)

func perf() -> void:
	var out: Dictionary = {}
	for mode: String in ["sealed", "door_open", "12_windows", "state_read"]:
		var z := make(); z.preset_scenario("vent_limited_pumping")
		if mode == "door_open":
			z.open_vent("door")
		if mode == "12_windows":
			for i: int in 12:
				z.add_vent("w%d" % i, "window", Vector3.ZERO, Vector3.RIGHT, 1.1, 1.3, 0.95, float(i % 2))
		var t0: int = Time.get_ticks_usec()
		if mode == "state_read":
			for i: int in 10000:
				z.get_vvdc_state()
		else:
			for i: int in 10000:
				z.step(DT)
		out[mode] = (Time.get_ticks_usec() - t0) / 10000.0 / 1000.0
	print(MARK + JSON.stringify({"name": "perf", "ms": out}))

func bad(z: Z) -> String:
	var s: Dictionary = z.get_vvdc_state()
	for k: String in s:
		if s[k] is float and not is_finite(s[k]):
			return k
		if s[k] is Color and not (is_finite(s[k].r) and is_finite(s[k].g) and is_finite(s[k].b)):
			return k
	for p: Dictionary in z.get_property_list():
		if p["type"] == TYPE_FLOAT and p["usage"] & PROPERTY_USAGE_SCRIPT_VARIABLE and not is_finite(z.get(p["name"])):
			return p["name"]
	if z.o2_fraction < 0.0749 or z.o2_fraction > 0.2091 or z.temp_upper_c < 19.9 or z.temp_upper_c > 1150.1:
		return "range"
	if z.hrr_kw < 0.0 or z.fuel_pyrolyzate_kg < 0.0 or z.steam_fraction < 0.0 or z.steam_fraction > 1.0:
		return "range2"
	return ""

func fuzz() -> void:
	# Seeded random abuse: odd room sizes, odd time steps, every action in any order.
	var rng := RandomNumberGenerator.new(); rng.seed = 9009
	var fails: Array = []; var ticks: int = 0
	var stages: Dictionary = {}
	for c: int in 20:
		var z: Z = Z.new()
		z.setup(rng.randf_range(8.0, 172.0), rng.randf_range(2.2, 4.5), rng.randf_range(0.8, 4.0))
		for i: int in 4:
			z.add_vent("d%d" % i, "door" if i < 2 else "window", Vector3.ZERO, Vector3.BACK, rng.randf_range(0.5, 3.0), 2.0 if i < 2 else 1.2, 0.0 if i < 2 else 0.95)
		z.ignite(c % 3 == 0)
		for i: int in 500:
			match rng.randi() % 40:
				0: z.open_vent("d%d" % (rng.randi() % 4), rng.randf())
				1: z.close_vent("d%d" % (rng.randi() % 4))
				2: z.register_roof_ventilation(rng.randf_range(0.0, 1.5))
				3: z.set_ppv_airflow(rng.randf_range(0.0, 15.0), 45.0)
				4: z.preset_scenario(["incipient", "attic_eave_push", "vent_limited_pumping", "door_open_flashover", "pre_backdraft", "water_steam_shift"][rng.randi() % 6])
				5: z.set_grid_coupling(rng.randf_range(-5.0, 20.0), rng.randf(), rng.randf())
				6: z.apply_water(rng.randf_range(-50.0, 1000.0), rng.randf_range(-10.0, 300.0), 0.5)
				7: z.step([NAN, INF, -1.0, 0.0][rng.randi() % 4])
			z.step([0.001, DT, 0.05, 0.1, 1.0, 5.0][rng.randi() % 6])
			ticks += 1
			stages[z.stage_name] = true
			var b: String = bad(z)
			if b != "":
				fails.append("case %d tick %d: %s" % [c, i, b])
				break
	# 10,000 plain 60 Hz ticks of one fire.
	var z2 := make(); z2.ignite()
	for i: int in 10000:
		z2.step(DT)
		var b2: String = bad(z2)
		if b2 != "":
			fails.append("long run tick %d: %s" % [i, b2])
			break
	print(MARK + JSON.stringify({"name": "fuzz", "ticks": ticks, "long_ticks": 10000, "fails": fails, "stages": stages.keys()}))
'''

CHECKS = []


def check(sid, what, value, ok, bound):
    CHECKS.append({"id": sid, "check": what, "value": value, "bound": bound, "pass": bool(ok)})


def rng(sid, what, value, lo=None, hi=None):
    ok = value is not None and math.isfinite(value) and (lo is None or value >= lo) and (hi is None or value <= hi)
    bound = f"{lo:g} .. {hi:g}" if None not in (lo, hi) else (f">= {lo:g}" if hi is None else f"<= {hi:g}")
    check(sid, what, value, ok, bound)


def eq(sid, what, value, want):
    check(sid, what, value, value == want, f"== {want}")


def at(rows, t):
    return min(rows, key=lambda r: abs(r["t"] - t))


def first(rows, pred):
    return next((r["t"] for r in rows if pred(r)), None)


def col(rows, k):
    return [r[k] for r in rows]


def run_godot():
    with tempfile.TemporaryDirectory() as d:
        runner = Path(d) / "v15s_runner.gd"
        runner.write_text(RUNNER)
        base = [GODOT, "--headless", "--no-header", "--path", str(ROOT / "godot_sim")]
        lint = subprocess.run(base + ["--check-only", "--script", MODEL], capture_output=True, text=True, timeout=180)
        noise = (lint.stdout + lint.stderr).strip()
        check("LINT", "--check-only exit 0, no output", noise[:200] or "clean", lint.returncode == 0 and not noise, "clean")
        p = subprocess.run(base + ["--script", str(runner)], capture_output=True, text=True, timeout=600)
    data = {}
    for line in p.stdout.splitlines():
        if line.startswith(MARK):
            rec = json.loads(line[len(MARK):])
            data[rec["name"]] = rec
    errors = [s for s in (p.stdout + "\n" + p.stderr).splitlines() if "ERROR" in s]
    if "done" not in data or p.returncode:
        sys.exit(f"Godot runner failed (exit {p.returncode}):\n{p.stderr[-4000:]}")
    check("RUN", "Godot script errors", errors[0][:160] if errors else 0, not errors, "== 0")
    return data


def evaluate(d):
    R = {k: v["rows"] for k, v in d.items() if "rows" in v}

    a, b = at(R["S1"], 6), at(R["S1"], 18)
    eq("S1", "stage at 6 s", a["stage"], "INCIPIENT")
    rng("S1", "T_upper at 6 s (C)", a["temp_upper_c"], 20, 160)
    rng("S1", "O2 at 6 s (%)", a["o2_pct"], 19.5)
    rng("S1", "HRR at 6 s (kW)", a["hrr_kw"], 35, 220)
    rng("S1", "smoke speed at 6 s (m/s)", a["velocity_mps"], 0.8, 1.6)
    rng("S1", "smoke albedo at 6 s", a["color_rgb"][0], 0.6)
    rng("S1", "turbulence at 6 s", a["turbulence"], 0, 0.3)
    eq("S1", "stage at 18 s", b["stage"], "GROWTH")
    rng("S1", "T_upper at 18 s (C)", b["temp_upper_c"], 180, 380)
    rng("S1", "O2 at 18 s (%)", b["o2_pct"], 16)
    rng("S1", "neutral plane at 18 s (m)", b["neutral_plane_y"], 1.35)

    for name, t in (("S2", 28), ("P2", 10)):
        r = at(R[name], t)
        tag = "from ignition" if name == "S2" else "preset"
        eq("S2", f"stage, {tag}", r["stage"], "ATTIC_PUSH")
        rng("S2", f"attic T, {tag} (C)", r["attic_temp_c"], 210)
        rng("S2", f"attic wood ratio, {tag}", r["attic_wood_ratio"], 0.7)
        rng("S2", f"eave push, {tag} (m/s)", r["eave_velocity_mps"], 1.2, 3.5)
        rng("S2", f"attic pressure, {tag} (Pa)", r["attic_pressure_pa"], 3.5)
        c = r["attic_color_rgb"]
        rng("S2", f"attic smoke red/blue, {tag} (brown)", c[0] / c[2], 1.5)
        eq("S2", f"room flashed, {tag}", any(x["flashover_active"] for x in R[name]), False)

    for name, t0, t1 in (("S3", 55, 65), ("P3", 5, 15)):
        w = [r for r in R[name] if t0 <= r["t"] <= t1]
        r = w[-1]
        tag = "from ignition" if name == "S3" else "preset"
        eq("S3", f"stage, {tag}", r["stage"], "VENT_LIMITED_PUMPING")
        rng("S3", f"O2, {tag} (%)", r["o2_pct"], 9.5, 13.8)
        rng("S3", f"T_upper, {tag} (C)", r["temp_upper_c"], 450, 680)
        rng("S3", f"pyrolyzate, {tag} (kg)", r["pyr_kg"], 3.2)
        rng("S3", f"Y_f, {tag}", r["fuel_mass_fraction"], 0.16)
        rng("S3", f"pulse, {tag} (Hz)", r["pulse_hz"], 0.35, 0.85)
        p = col(w, "pressure_pa")
        rng("S3", f"pressure cycles in 10 s, {tag}", sum(1 for x, y in zip(p, p[1:]) if x < 0 <= y), 4)
        rng("S3", f"lowest pressure, {tag} (Pa)", min(p), None, -1)
        rng("S3", f"highest pressure, {tag} (Pa)", max(p), 1)
        rng("S3", f"smoke albedo, {tag}", r["color_rgb"][0], 0, 0.08)
        rng("S3", f"density, {tag}", r["density"], 0.85)
        rng("S3", f"smoke layer bottom, {tag} (m)", r["layer_interface_y"], 0, 0.6)

    for name, tag in (("S4", "open_vent"), ("P4", "preset")):
        r = at(R[name], 1.5)
        rng("S4", f"intake at 1.5 s, {tag} (m/s)", r["intake_velocity_mps"], 1.2)
        rng("S4", f"exhaust at 1.5 s, {tag} (m/s)", r["velocity_mps"], 3.5)
        rng("S4", f"neutral plane at 1.5 s, {tag} (m)", r["neutral_plane_y"], 0.65, 1.05)
        rng("S4", f"time to flashover, {tag} (s)", first(R[name], lambda x: x["ev_flash"]), 6, 14)
        rng("S4", f"peak HRR, {tag} (kW)", max(col(R[name], "hrr_kw")), 2600, 4700)
        rng("S4", f"peak exhaust, {tag} (m/s)", max(col(R[name], "velocity_mps")), 4, 8)
        rng("S4", f"hottest gas, {tag} (C)", max(col(R[name], "temp_upper_c")), 600, 1000)
        eq("S4", f"backdraft, {tag}", any(x["ev_bd"] for x in R[name]), False)
    eq("S4", "control, door kept shut: flashover", any(x["ev_flash"] for x in R["S4_closed"]), False)

    rows = R["S5a"]
    inr = [r for r in rows if r["backdraft_stage"] == "INRUSH"]
    bla = [r for r in rows if r["backdraft_stage"] == "DEFLAGRATION"]
    eq("S5a", "backdraft starts on opening", bool(rows[1]["ev_bd"]), True)
    rng("S5a", "inrush (s)", rows[-1]["inrush_sec"], 1.5, 2.6)
    rng("S5a", "blast time after opening (s)", first(rows, lambda x: x["ev_blast"]), 1.5, 2.65)
    rng("S5a", "inrush pressure (Pa)", max(col(inr, "pressure_pa") or [1]), None, -1)
    rng("S5a", "inrush intake (m/s)", min(col(inr, "intake_velocity_mps") or [0]), 2)
    rng("S5a", "inrush exhaust (m/s)", max(col(inr, "velocity_mps") or [9]), 0, 0.5)
    rng("S5a", "blast duration (s)", len(bla) / 60, 1.35, 1.45)
    rng("S5a", "peak pressure (Pa)", max(col(rows, "pressure_pa")), 4000, 8600)
    rng("S5a", "fireball (m)", max(col(rows, "fireball_radius_m")), 7, 11)
    rng("S5a", "hottest gas after the blast (C)", max(col(rows, "temp_upper_c")), 820, 1000)
    eq("S5a", "window blown out", any("win" in r["broken"] for r in rows), True)
    eq("S5a", "stage after blast", rows[-1]["backdraft_stage"], "POST_FLASHOVER")
    eq("S5a", "fully involved at 12 s", rows[-1]["flashover_active"], True)
    eq("S5a", "door swung open over 0.5 s", any(r["ev_blast"] for r in R["S5_swing"]), True)

    rows = R["S5b"]
    pre, op = rows[0], at(rows, 4)
    eq("S5b", "primed before the roof cut", pre["backdraft_primed"], True)
    eq("S5b", "backdraft after roof cut, then door", any(r["ev_bd"] or r["ev_blast"] for r in rows), False)
    eq("S5b", "same timing without the roof cut: blast", any(r["ev_blast"] for r in R["S5b_nocut"]), True)
    rng("S5b", "Y_f when the door opens", op["fuel_mass_fraction"], 0, 0.14)
    rng("S5b", "neutral plane lift by then (m)", op["neutral_plane_y"] - pre["neutral_plane_y"], 0.45)
    rng("S5b", "peak pressure (Pa)", max(col(rows, "pressure_pa")), None, 60)

    rows = R["S6"]
    o = rows[0]
    dry = at(rows, 0.1)
    rng("S6", "before: exhaust (m/s)", dry["velocity_mps"], 4.5, 6.5)
    rng("S6", "before: albedo", o["color_rgb"][0], 0, 0.09)
    rng("S6", "peak cooling (kW)", max(col(rows, "water_cooling_kw")), 6000, 11000)
    shift = first(rows, lambda x: x["steam_fraction"] >= 0.6 and x["velocity_mps"] <= 2.2
                  and x["color_rgb"][0] >= 0.78 and x["turbulence"] < 0.4 and x["hrr_kw"] <= 0.45 * o["hrr_kw"])
    rng("S6", "time to full steam read (s)", shift, 1.5, 3.0)
    r = at(rows, 3)
    rng("S6", "at 3 s: steam fraction", r["steam_fraction"], 0.6)
    rng("S6", "at 3 s: exhaust (m/s)", r["velocity_mps"], None, 2.2)
    rng("S6", "at 3 s: albedo", r["color_rgb"][0], 0.78)
    rng("S6", "at 3 s: turbulence", r["turbulence"], None, 0.4)
    rng("S6", "at 3 s: HRR drop (%)", 100 * (1 - r["hrr_kw"] / o["hrr_kw"]), 55)
    eq("S6", "at 3 s: stage", r["stage"], "WATER_STEAM_SHIFT")
    eq("S6", "8 s after shutdown: stage", rows[-1]["stage"], "KNOCKDOWN")
    rng("S6", "8 s after shutdown: albedo", rows[-1]["color_rgb"][0], 0.6)
    rng("S6", "control, no water: steam at 4 s", R["S6_dry"][-1]["steam_fraction"], 0, 0.01)
    eq("S6", "preset with auto line: stage at 4 s", at(R["P6"], 4)["stage"], "WATER_STEAM_SHIFT")

    g = R["G"]
    brk = first(g, lambda x: "win" in x["broken"])
    rng("GLASS", "closed window fails on its own (s)", brk, 15, 90)
    if brk:
        rng("GLASS", "T_upper at failure (C)", at(g, brk)["temp_upper_c"], 360)

    eq("NUM", "same run twice is identical", R["R60"] == R["R60b"], True)
    fl = {h: first(R[f"R{h}"], lambda x: x["ev_flash"]) for h in (10, 20, 60, 120)}
    rng("NUM", "flashover time spread, 10-120 Hz (s)", max(fl.values()) - min(fl.values()) if all(fl.values()) else None, 0, 0.5)
    f = d["fuzz"]
    check("NUM", "NaN / range faults, random abuse", f["fails"][0] if f["fails"] else f"0 in {f['ticks']} ticks", not f["fails"], "0")
    check("NUM", "NaN / range faults, 60 Hz run", f"{f['long_ticks']} ticks", not f["fails"], "10000 clean")
    for k, v in d["perf"]["ms"].items():
        rng("PERF", f"{k} (ms per call, mean of 10,000)", v, 0, 0.08)
    return R


def table(R, name, times):
    cols = [("t", "t s", 1), ("stage", "stage", 0), ("temp_upper_c", "T_up", 0), ("o2_pct", "O2 %", 1), ("hrr_kw", "HRR kW", 0),
            ("fuel_mass_fraction", "Y_f", 3), ("neutral_plane_y", "NP m", 2), ("velocity_mps", "v_out", 2), ("intake_velocity_mps", "v_in", 2),
            ("pressure_pa", "P Pa", 1), ("steam_fraction", "steam", 2), ("color_rgb", "albedo", 3), ("attic_temp_c", "T_attic", 0),
            ("eave_velocity_mps", "v_eave", 2), ("attic_wood_ratio", "wood", 2)]
    print(f"\n{name}\n" + " | ".join(h.rjust(20 if k == "stage" else 7) for k, h, _ in cols))
    for t in times:
        r = at(R[name], t)
        cells = []
        for k, _, n in cols:
            v = r[k][0] if k == "color_rgb" else r[k]
            cells.append(v.rjust(20) if k == "stage" else f"{v:7.{n}f}")
        print(" | ".join(cells))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", help="also write the checks to this file")
    args = ap.parse_args()
    R = evaluate(run_godot())
    table(R, "S1", (0, 3, 6, 9, 12, 15, 18))
    table(R, "S2", (0, 7, 14, 21, 28))
    table(R, "S3", (0, 15, 25, 35, 45, 55, 65))
    table(R, "S4", (0, 0.5, 1.5, 3, 5, 7, 9, 11, 13, 16))
    table(R, "S5a", (0, 0.5, 1.5, 2.0, 2.3, 2.7, 3.2, 4, 6, 9, 12))
    table(R, "S5b", (0, 2, 4, 6, 8, 12, 16))
    table(R, "S6", (0, 0.5, 1, 1.5, 2, 2.5, 3, 4, 6, 8, 12))
    print()
    for c in CHECKS:
        v = f"{c['value']:.4g}" if isinstance(c["value"], float) else str(c["value"])
        print(f"{'PASS' if c['pass'] else 'FAIL'}  {c['id']:<5} {c['check']:<46} {v:<22} [{c['bound']}]")
    bad = sum(not c["pass"] for c in CHECKS)
    print(f"\n{len(CHECKS) - bad}/{len(CHECKS)} checks passed")
    if args.json:
        Path(args.json).write_text(json.dumps({"passed": bad == 0, "checks": CHECKS}, indent=2))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
