from datetime import timedelta

from safetwin.domain import Plan, Telemetry, now
from safetwin.twin import DigitalTwin, MotorMirror, TOUCH_SAFE_TEMP


def history(fault=True):
    start = now() - timedelta(seconds=90)
    rows = []
    for i in range(90):
        bad = fault and i >= 70
        temp, current = (85, 3.4) if bad else (45, 1.4)
        rows.append(Telemetry(asset_id="MOTOR_002", timestamp=start + timedelta(seconds=i), temperature=temp, vibration_rms=1.0,
                              vibration_peak=1.8, current=current, voltage=12, ambient_temperature=24, humidity=45, delta_t=temp - 24))
    return {"MOTOR_002": rows}


def task(id, action, skill, minutes, deps=(), area="asset"):
    return dict(id=id, title=id.replace("_", " "), action=action, required_skill=skill, qualification=skill, duration_min=minutes,
                dependencies=list(deps), work_area=area, parts={}, safety_precautions=["lockout"], energy_isolation=True,
                ppe=["gloves", "safety_glasses"], authorized=True)


GOOD = Plan(tasks=[task("isolate", "isolate", "electrical", 15), task("replace_bearing", "replace", "mechanical", 30, ["isolate"], "mechanical_drive"),
                   task("verify", "inspect", "electrical", 10, ["replace_bearing"])], deadline_minutes=120)
BEARING = {"probable_cause": "Bearing friction increased motor load and current"}


def run(plan, analysis=BEARING, samples=None):
    return DigitalTwin().compare(plan, "MOTOR_002", "P0", {}, samples=history() if samples is None else samples, analysis=analysis)


def test_mirror_calibrates_from_live_telemetry_and_diagnoses_over_current():
    mirror = MotorMirror("MOTOR_002", history()["MOTOR_002"])
    assert abs(mirror.base_current - 1.4) < .01 and abs(mirror.base_temp - 45) < .5
    assert abs(mirror.gain - 21 / 1.4 ** 2) < .1
    assert mirror.faults == {"OVER_CURRENT": 2.43}


def test_good_plan_passes_and_beats_waiting():
    result = run(GOOD)
    assert result["passed"], result["details"]
    assert all(c["passed"] for c in result["checks"])
    assert result["after_restart"]["steady_temp_c"] < 50 and result["after_restart"]["current_a"] < 1.5
    hands_on = next(t for t in result["timeline"] if t["action"] == "replace")
    assert hands_on["temp_at_start_c"] <= TOUCH_SAFE_TEMP and not hands_on["energized_at_start"]
    assert result["wait_outcome"]["minutes_to_trip"] is not None and result["wait_outcome"]["minutes_to_trip"] < 10
    assert result["apply_plan"]["production_loss_units"] < result["wait"]["production_loss_units"]
    assert result["apply_plan"]["machines"]["MOTOR_002"]["stops"] == [[0, 55]]
    assert len(result["trajectory"]["apply"]) == 121


def test_hands_on_work_on_a_hot_motor_fails_with_cool_down_hint():
    plan = Plan(tasks=[task("isolate", "isolate", "electrical", 2), task("replace_bearing", "replace", "mechanical", 30, ["isolate"], "mechanical_drive")])
    result = run(plan)
    assert "SIM_HOT_SURFACE" in result["reasons"]
    assert "cool-down" in " ".join(result["details"])


def test_plan_that_does_not_remove_the_cause_fails():
    plan = Plan(tasks=[task("isolate", "isolate", "electrical", 15), task("inspect", "inspect", "mechanical", 20, ["isolate"])])
    result = run(plan)
    assert {"SIM_ROOT_CAUSE_REMOVED", "SIM_SAFE_AFTER_RESTART"} <= set(result["reasons"])
    assert "repair/replace" in " ".join(result["details"])


def test_repair_must_match_the_root_cause():
    result = run(GOOD, analysis={"probable_cause": "Winding insulation short raised current"})
    assert "SIM_ROOT_CAUSE_REMOVED" in result["reasons"]
    assert "electrical" in " ".join(result["details"])


def test_work_before_isolation_fails():
    plan = Plan(tasks=[task("replace_bearing", "replace", "mechanical", 30), task("isolate", "isolate", "electrical", 10, ["replace_bearing"])])
    assert "SIM_ISOLATION_FIRST" in run(plan)["reasons"]


def test_without_telemetry_uses_nameplate_and_checks_safety_only():
    result = DigitalTwin().compare(GOOD, "MOTOR_001", "P2", {}, samples={})
    assert result["passed"] and result["calibration"]["source"].startswith("nameplate")
    assert result["diagnosis"]["faults"] == {}
