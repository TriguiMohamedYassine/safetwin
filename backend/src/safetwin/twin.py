"""Physics-based digital twin used by the Policy stage to test a remediation plan.

For every plan the twin:

1. **Mirrors** the machine from its live telemetry: baseline current/temperature/
   vibration, ambient temperature and a steady-state thermal gain (°C per A²).
2. **Diagnoses** the physical deviations the plan must remove (over-current,
   excess vibration, heat not explained by current, sensor signal loss).
3. **Executes the plan** minute by minute on a first-order thermal/electrical
   model: isolation stops the motor and it cools, repairs remove the faults they
   address, the motor restarts after the last task.
4. **Tests safety and effectiveness**: no hands-on work before isolation, surface
   cool enough to touch, root cause removed, motor stays out of the danger zone
   after restart, plan fits the shift and the deadline.
5. **Compares with waiting**: the same model running the fault until the motor's
   thermal protection trips.

The model structure is physical; its constants (time constants, trip and touch
limits, production rate) are example values that must be calibrated on the real
machines before factory use.
"""
import math
from graphlib import CycleError, TopologicalSorter

from safetwin.domain import ASSETS, Plan

MODEL = "physics-thermal-electrical-1"
AMBIENT_DEFAULT, BASE_TEMP, BASE_CURRENT, BASE_VOLTAGE, BASE_VIBRATION = 24.0, 45.0, 1.4, 12.0, 1.0
TAU_RUN_MIN = 8.0       # heating time constant while running
TAU_STOP_MIN = 15.0     # natural cooling time constant when stopped
DANGER_TEMP, DANGER_CURRENT = 80.0, 3.0  # same limits as the detector's safety rules
TRIP_TEMP = 95.0        # assumed motor thermal-protection trip
TOUCH_SAFE_TEMP = 60.0  # max surface temperature for hands-on work
HORIZON_MIN = 480
POST_RESTART_MIN = 60
SAMPLE_EVERY_MIN = 4
UNITS_PER_MIN = 2       # example production rate per running machine
HANDS_ON = {"repair", "replace", "calibrate"}
MECHANICAL_WORDS = ("bearing", "friction", "mechanical", "shaft", "alignment", "lubric", "coupling", "load", "belt", "fan")
ELECTRICAL_WORDS = ("winding", "insulation", "electrical", "short", "drive", "inverter", "phase", "supply", "cable", "contactor", "resistance")


def _get(sample, key):
    return sample[key] if isinstance(sample, dict) else getattr(sample, key)


def _percentile(values, q):
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, max(0, int(round(q * (len(ordered) - 1)))))]


class MotorMirror:
    """Live mirror of one motor, calibrated from its recent telemetry."""

    def __init__(self, asset_id, samples, sensor_check=False):
        samples = list(samples or [])
        self.asset_id = asset_id
        self.samples_used = len(samples)
        if samples:
            last = samples[-1]
            self.temp, self.current = _get(last, "temperature"), _get(last, "current")
            self.voltage, self.vibration = _get(last, "voltage"), _get(last, "vibration_rms")
            self.ambient = _percentile([_get(s, "ambient_temperature") for s in samples[-10:]], .5)
            base_current = _percentile([_get(s, "current") for s in samples], .1)
            base_temp = _percentile([_get(s, "temperature") for s in samples], .1)
            base_vibration = _percentile([_get(s, "vibration_rms") for s in samples], .1)
            # History may be faulty end-to-end: fall back to nameplate values.
            self.base_current = base_current if 0.1 < base_current <= BASE_CURRENT * 1.3 else BASE_CURRENT
            self.base_temp = base_temp if base_temp <= BASE_TEMP + 10 else BASE_TEMP
            self.base_vibration = base_vibration if 0.05 < base_vibration <= BASE_VIBRATION * 1.5 else BASE_VIBRATION
            self.source = f"{len(samples)} live telemetry samples"
        else:
            self.temp, self.current, self.voltage, self.vibration = BASE_TEMP, BASE_CURRENT, BASE_VOLTAGE, BASE_VIBRATION
            self.ambient, self.base_current, self.base_temp, self.base_vibration = AMBIENT_DEFAULT, BASE_CURRENT, BASE_TEMP, BASE_VIBRATION
            self.source = "nameplate defaults (no telemetry)"
        self.gain = max(1.0, self.base_temp - self.ambient) / self.base_current ** 2   # °C rise per A² at steady state
        self.load_factor = self.current / self.base_current
        self.vibration_factor = self.vibration / self.base_vibration
        self.extra_rise = max(0.0, self.temp - self.steady_temp(self.current, 0.0))
        self.faults = {}
        if self.load_factor > 1.25:
            self.faults["OVER_CURRENT"] = round(self.load_factor, 2)
        if self.vibration_factor > 1.5:
            self.faults["EXCESS_VIBRATION"] = round(self.vibration_factor, 2)
        if self.extra_rise > 8:
            self.faults["UNEXPLAINED_HEAT"] = round(self.extra_rise, 1)
        if sensor_check:
            self.faults["SENSOR_SIGNAL"] = 1

    def steady_temp(self, current, extra):
        return self.ambient + self.gain * current ** 2 + extra

    def calibration(self):
        return {"source": self.source, "samples_used": self.samples_used, "ambient_c": round(self.ambient, 1),
                "baseline_temp_c": round(self.base_temp, 1), "baseline_current_a": round(self.base_current, 2),
                "baseline_vibration_mm_s": round(self.base_vibration, 2), "thermal_gain_c_per_a2": round(self.gain, 2),
                "tau_running_min": TAU_RUN_MIN, "tau_stopped_min": TAU_STOP_MIN,
                "now": {"temp_c": round(self.temp, 1), "current_a": round(self.current, 2), "vibration_mm_s": round(self.vibration, 2)}}


def _required_skills(analysis):
    text = (analysis or {}).get("probable_cause", "").lower()
    mechanical = any(w in text for w in MECHANICAL_WORDS)
    electrical = any(w in text for w in ELECTRICAL_WORDS)
    if mechanical and not electrical:
        return {"mechanical"}, "mechanical (root cause points to a mechanical fault)"
    if electrical and not mechanical:
        return {"electrical"}, "electrical (root cause points to an electrical fault)"
    return {"mechanical", "electrical"}, "mechanical or electrical"


def _fixes(task, fault, skills):
    if fault == "OVER_CURRENT":
        return task.action in {"repair", "replace"} and task.required_skill in skills
    if fault == "EXCESS_VIBRATION":
        return task.action in {"repair", "replace"} and task.required_skill == "mechanical"
    if fault == "UNEXPLAINED_HEAT":
        return task.action in {"repair", "replace", "calibrate"}
    if fault == "SENSOR_SIGNAL":
        return task.action == "calibrate" or (task.required_skill == "sensor" and task.action in {"inspect", "repair", "replace"})
    return False


def _schedule(plan):
    order = list(TopologicalSorter({t.id: t.dependencies for t in plan.tasks}).static_order())
    by_id = {t.id: t for t in plan.tasks}
    area_free, times = {}, {}
    for id in order:
        task = by_id[id]
        start = max([times[d][1] for d in task.dependencies] + [area_free.get(task.work_area, 0)])
        times[id] = (start, start + task.duration_min)
        area_free[task.work_area] = start + task.duration_min
    return order, by_id, times


def _simulate(mirror, minutes, running_at, current_at, extra_at, trip=True):
    """Minute-by-minute thermal model. Returns trajectory rows (minute, temp, current, running)."""
    temp, tripped, rows = mirror.temp, False, []
    for minute in range(minutes + 1):
        running = running_at(minute) and not tripped
        current = current_at(minute) if running else 0.0
        if running and trip and temp >= TRIP_TEMP:
            tripped, running, current = True, False, 0.0
        rows.append((minute, temp, current, running))
        target = mirror.steady_temp(current, extra_at(minute)) if running else mirror.ambient
        tau = TAU_RUN_MIN if running else TAU_STOP_MIN
        temp += (target - temp) * (1 - math.exp(-1 / tau))
    return rows


def _stops(rows):
    intervals, start = [], None
    for minute, _, _, running in rows[:-1]:
        if not running and start is None:
            start = minute
        elif running and start is not None:
            intervals.append([start, minute]); start = None
    if start is not None:
        intervals.append([start, rows[-1][0]])
    return intervals


def _run_summary(rows, voltage):
    stops = _stops(rows)
    downtime = sum(end - start for start, end in stops)
    energy_wh = sum(voltage * current / 60 for _, _, current, running in rows[:-1] if running)
    return {"stops": stops, "downtime_min": downtime, "production_loss_units": downtime * UNITS_PER_MIN,
            "energy_wh": round(energy_wh, 1), "energy_kwh": round(energy_wh / 1000, 4),
            "state": "MAINTENANCE" if downtime else "RUNNING"}


def _first(rows, predicate):
    return next((minute for minute, temp, current, running in rows if predicate(temp, current, running)), None)


class DigitalTwin:
    def compare(self, plan: Plan, asset_id: str, priority: str, machines: dict, samples=None, analysis=None, sensor_check=False) -> dict:
        try:
            order, by_id, times = _schedule(plan)
        except CycleError:
            return {"passed": False, "reasons": ["DEPENDENCY_CYCLE"], "details": ["Plan dependencies contain a cycle"], "model": MODEL}
        except KeyError:
            return {"passed": False, "reasons": ["MISSING_DEPENDENCY"], "details": ["A task depends on an unknown task"], "model": MODEL}
        makespan = max(end for _, end in times.values())
        samples = samples or {}
        if asset_id not in ASSETS:
            return self._badge(plan, makespan)

        mirror = MotorMirror(asset_id, samples.get(asset_id), sensor_check)
        skills, skill_text = _required_skills(analysis)
        isolations = [times[t.id] for t in plan.tasks if t.action == "isolate"]
        isolate_start = min((s for s, _ in isolations), default=None)
        isolated_at = min((e for _, e in isolations), default=None)
        fixed = {fault: next((t.id for t in (by_id[i] for i in order) if _fixes(t, fault, skills)), None) for fault in mirror.faults}
        remaining = [f for f, task in fixed.items() if task is None]
        current_after = mirror.base_current * (mirror.load_factor if "OVER_CURRENT" in remaining else 1.0)
        extra_after = mirror.extra_rise if "UNEXPLAINED_HEAT" in remaining else 0.0
        restart = makespan

        def apply_running(m):
            if m >= restart:
                return True
            return isolate_start is None or m < isolate_start
        apply_rows = _simulate(mirror, HORIZON_MIN, apply_running,
                               lambda m: current_after if m >= restart else mirror.current,
                               lambda m: extra_after if m >= restart else mirror.extra_rise)
        wait_rows = _simulate(mirror, HORIZON_MIN, lambda m: True, lambda m: mirror.current, lambda m: mirror.extra_rise)
        temp_at = {minute: temp for minute, temp, _, _ in apply_rows}

        checks, reasons, details = [], [], []
        def check(id, ok, message, fix=None):
            checks.append({"id": id, "passed": ok, "message": message})
            if not ok:
                reasons.append(id)
                details.append(f"{id}: {message}" + (f" Fix: {fix}" if fix else ""))

        timeline = []
        for id in order:
            task, (start, end) = by_id[id], times[id]
            energized = task.action != "isolate" and (isolated_at is None or start < isolated_at)
            timeline.append({"task_id": id, "title": task.title, "action": task.action, "required_skill": task.required_skill,
                             "work_area": task.work_area, "start_min": start, "end_min": end,
                             "temp_at_start_c": round(temp_at[min(start, HORIZON_MIN)], 1), "energized_at_start": energized})
        energized_work = [t for t in timeline if t["energized_at_start"]]
        check("SIM_ISOLATION_FIRST", not energized_work,
              "Every task starts after isolation is complete." if not energized_work else
              f"'{energized_work[0]['title']}' starts at minute {energized_work[0]['start_min']} while the motor is still energized.",
              "make every other task depend on the action=isolate task" if isolations else "add a first task with action=isolate")
        hot = [t for t in timeline if t["action"] in HANDS_ON and t["temp_at_start_c"] > TOUCH_SAFE_TEMP]
        if hot:
            first = hot[0]
            cooled = _first(apply_rows[first["start_min"]:], lambda temp, current, running: temp <= TOUCH_SAFE_TEMP)
            wait_more = (cooled - first["start_min"]) if cooled is not None else None
            check("SIM_HOT_SURFACE", False,
                  f"'{first['title']}' starts with the motor at {first['temp_at_start_c']} °C (touch-safe limit {TOUCH_SAFE_TEMP:.0f} °C).",
                  f"add a cool-down/inspection of at least {wait_more} min after isolation before hands-on work" if wait_more else "allow the motor to cool before hands-on work")
        else:
            hands = [t for t in timeline if t["action"] in HANDS_ON]
            check("SIM_HOT_SURFACE", True, f"Surface below {TOUCH_SAFE_TEMP:.0f} °C before hands-on work"
                  + (f" ({max(t['temp_at_start_c'] for t in hands)} °C at the hottest start)." if hands else " (no hands-on tasks)."))
        names = {"OVER_CURRENT": "over-current", "EXCESS_VIBRATION": "excess vibration", "UNEXPLAINED_HEAT": "heat not explained by current (cooling or sensor)", "SENSOR_SIGNAL": "sensor signal loss"}
        hints = {"OVER_CURRENT": f"add a repair/replace task with required_skill {skill_text}", "EXCESS_VIBRATION": "add a mechanical repair/replace task",
                 "UNEXPLAINED_HEAT": "add a repair/replace of the cooling path or a sensor calibration", "SENSOR_SIGNAL": "add a sensor calibration task"}
        if mirror.faults:
            check("SIM_ROOT_CAUSE_REMOVED", not remaining,
                  "Plan removes every simulated fault: " + ", ".join(f"{names[f]} by '{by_id[t].title}'" for f, t in fixed.items()) + "."
                  if not remaining else "After the plan the twin still has: " + ", ".join(names[f] for f in remaining) + ".",
                  "; ".join(hints[f] for f in remaining) if remaining else None)
        else:
            check("SIM_ROOT_CAUSE_REMOVED", True, "No physical deviation in the live telemetry; the plan is checked for safety only.")
        after = apply_rows[min(HORIZON_MIN, restart):min(HORIZON_MIN, restart + POST_RESTART_MIN) + 1]
        peak_after = max(temp for _, temp, _, _ in after) if after else mirror.temp
        steady_after = mirror.steady_temp(current_after, extra_after)
        safe_after = steady_after < DANGER_TEMP and current_after < DANGER_CURRENT and peak_after < DANGER_TEMP
        check("SIM_SAFE_AFTER_RESTART", safe_after,
              f"After restart the motor settles at {steady_after:.1f} °C and {current_after:.2f} A (limits {DANGER_TEMP:.0f} °C / {DANGER_CURRENT:.0f} A)."
              if safe_after else f"After restart the motor heads to {steady_after:.1f} °C at {current_after:.2f} A, above the {DANGER_TEMP:.0f} °C / {DANGER_CURRENT:.0f} A limits.",
              None if safe_after else "the plan must remove the root cause before restart")
        limit = min(HORIZON_MIN, plan.deadline_minutes)
        check("SIM_FITS_DEADLINE", makespan <= limit, f"Plan takes {makespan} min (limit {limit} min: deadline and one shift).",
              None if makespan <= limit else f"shorten or parallelize tasks to finish within {limit} min")

        apply_run = _run_summary(apply_rows, mirror.voltage)
        wait_run = _run_summary(wait_rows, mirror.voltage)
        wait_outcome = {"minutes_to_danger": _first(wait_rows, lambda temp, current, running: running and (temp >= DANGER_TEMP or current >= DANGER_CURRENT)),
                        "minutes_to_trip": _first(wait_rows[1:], lambda temp, current, running: not running),
                        "peak_temp_c": round(max(temp for _, temp, _, _ in wait_rows), 1)}
        apply_machines, wait_machines = {asset_id: apply_run}, {asset_id: wait_run}
        for other in ASSETS:
            if other == asset_id:
                continue
            twin = MotorMirror(other, samples.get(other))
            rows = _simulate(twin, HORIZON_MIN, lambda m: True, lambda m, t=twin: t.current, lambda m, t=twin: t.extra_rise)
            apply_machines[other] = wait_machines[other] = _run_summary(rows, twin.voltage)
        def total(runs):
            return {"machines": runs, "downtime_min": sum(r["downtime_min"] for r in runs.values()),
                    "production_loss_units": sum(r["production_loss_units"] for r in runs.values()),
                    "energy_wh": round(sum(r["energy_wh"] for r in runs.values()), 1),
                    "energy_kwh": round(sum(r["energy_wh"] for r in runs.values()) / 1000, 4), "resource_conflicts": []}
        def sample(rows):
            return [[m, round(temp, 1), round(current, 2), running] for m, temp, current, running in rows if m % SAMPLE_EVERY_MIN == 0]
        return {"passed": not reasons, "reasons": reasons, "details": details, "model": MODEL, "checks": checks,
                "calibration": mirror.calibration(),
                "diagnosis": {"faults": mirror.faults, "fixed_by": {f: (by_id[t].title if t else None) for f, t in fixed.items()},
                              "required_skill": skill_text},
                "timeline": timeline, "restart_min": restart, "makespan_min": makespan,
                "after_restart": {"steady_temp_c": round(steady_after, 1), "current_a": round(current_after, 2), "peak_temp_c": round(peak_after, 1)},
                "wait_outcome": wait_outcome,
                "trajectory": {"apply": sample(apply_rows), "wait": sample(wait_rows)},
                "limits": {"danger_temp_c": DANGER_TEMP, "trip_temp_c": TRIP_TEMP, "touch_safe_temp_c": TOUCH_SAFE_TEMP, "danger_current_a": DANGER_CURRENT},
                "apply_plan": total(apply_machines), "wait": total(wait_machines),
                "assumptions": (f"First-order thermal model calibrated from {mirror.source}; time constants {TAU_RUN_MIN:.0f}/{TAU_STOP_MIN:.0f} min, "
                                f"trip {TRIP_TEMP:.0f} °C, touch-safe {TOUCH_SAFE_TEMP:.0f} °C and {UNITS_PER_MIN} units/min are example values to calibrate on the real machines.")}

    def _badge(self, plan, makespan):
        ok = makespan <= min(HORIZON_MIN, plan.deadline_minutes)
        return {"passed": ok, "reasons": [] if ok else ["SIM_FITS_DEADLINE"],
                "details": [] if ok else [f"SIM_FITS_DEADLINE: badge check takes {makespan} min"], "model": MODEL,
                "checks": [{"id": "SIM_FITS_DEADLINE", "passed": ok, "message": f"Badge check takes {makespan} min."}],
                "scope": "badge_device_check",
                "assumptions": "Badge checks do not imply a machine failure; supervisor verifies personnel safety"}
