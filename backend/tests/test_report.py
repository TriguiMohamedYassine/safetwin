import asyncio
from datetime import timedelta

from fastapi.testclient import TestClient

from safetwin.config import Settings
from safetwin.domain import Prediction, now
from safetwin.logwindow import build_log_window
from safetwin.main import create_app
from safetwin.monitor import DemoLog
from safetwin.report import SEVERITY_RANK, severity_for, sort_reports
from safetwin.runtime import Runtime


def row(id, offset, level="INFO", category="temperature", message="ok", asset="MOTOR_001", base=None):
    base = base or now()
    return {"id": id, "timestamp": (base + timedelta(seconds=offset)).isoformat(), "asset_id": asset,
            "level": level, "message": message, "category": category}


def test_window_keeps_only_relevant_logs():
    base = now()
    rows = [row(f"t{i}", -60 + i, category="temperature", base=base) for i in range(10)]          # temperature trend
    rows += [row(f"p{i}", -50 + i, category="presence", base=base) for i in range(10)]            # presence noise
    rows += [row("other", -5, level="ERROR", asset="MOTOR_002", base=base)]                       # other machine
    rows += [row("old", -500, level="ERROR", category="temperature", base=base)]                  # outside window
    rows += [row("w1", -20, "WARN", "temperature", "Temp high", base=base),
             row("w2", -10, "WARN", "temperature", "Temp high", base=base),                      # repeat, merged
             row("e1", 0, "ERROR", "electrical", "Over current", base=base)]
    window = build_log_window(rows, "MOTOR_001", base, trigger_id="e1")
    ids = [entry["id"] for entry in window["logs"]]
    assert "e1" in ids and "w2" in ids and "w1" not in ids                      # identical warnings merged to the latest
    assert next(l for l in window["logs"] if l["id"] == "w2")["repeat"] == 2
    assert not any(i.startswith("p") for i in ids)                              # presence noise dropped
    assert "other" not in ids and "old" not in ids
    assert sum(i.startswith("t") for i in ids) == 3                             # only 3 trend logs of the affected category
    assert next(l for l in window["logs"] if l["id"] == "e1")["role"] == "trigger"
    assert window["selected_count"] == len(ids) < window["total_in_window"]
    assert ids == sorted(ids, key=lambda i: next(l["timestamp"] for l in window["logs"] if l["id"] == i))


def test_severity_levels_and_sorting():
    def inc(priority, sensor=False):
        return {"priority": priority, "sensor_check": sensor}
    assert [severity_for(inc("P0")), severity_for(inc("P1")), severity_for(inc("P2")), severity_for(inc("P2", True))] == \
        ["CRITICAL", "HIGH", "NORMAL", "LOW"]
    reports = [{"severity": s, "detected_at": f"2026-01-01T00:00:0{i}+00:00"} for i, s in enumerate(["LOW", "NORMAL", "CRITICAL", "HIGH", "CRITICAL"])]
    ordered = sort_reports(reports)
    assert [r["severity"] for r in ordered] == ["CRITICAL", "CRITICAL", "HIGH", "NORMAL", "LOW"]
    assert ordered[0]["detected_at"] > ordered[1]["detected_at"]               # newest first within a level
    assert list(SEVERITY_RANK) == ["CRITICAL", "HIGH", "NORMAL", "LOW"]


def test_warn_log_triggers_windowed_rca_pipeline_and_report():
    async def run():
        settings = Settings(_env_file=None, database_url=None, demo_logs_enabled=True, agent_mode="demo")
        runtime = Runtime(settings)
        await runtime.start()
        try:
            start = now() - timedelta(seconds=30)
            logs = []
            for i in range(12):
                logs.append(DemoLog(id=f"info{i}", timestamp=start + timedelta(seconds=i), asset_id="MOTOR_001", level="INFO",
                                    message=f"Vibration RMS 1.0{i}", simulated=True))
            # Proactive alert first (model drift), then the warning log.
            runtime.handle_prediction("MOTOR_001", Prediction(anomaly_score=1.5, threshold=1, status="WARNING", top_features=["vibration_rms"],
                rule_triggered=[], data_quality="GOOD", model_version="t", timestamp=start))
            logs.append(DemoLog(id="warn1", timestamp=start + timedelta(seconds=20), asset_id="MOTOR_001", level="WARN",
                                message="Bearing vibration above limit", simulated=True))
            assert await runtime.ingest_logs(logs) == 13
            await asyncio.wait_for(runtime.queues["RESPONSE"].join(), 10)
            incident = next(iter(runtime.incidents.values()))
            window = incident["log_window"]
            assert window["trigger_log_id"] == "warn1" and "warn1" in incident["evidence_ids"]
            assert window["selected_count"] <= 4 and window["filtered_out_count"] > 0          # filtered, not the whole stream
            assert "Bearing vibration above limit" in incident["analysis"]["probable_cause"]  # RCA used the log content
            assert set(incident["analysis"]["evidence_ids"]) <= set(window_ids := [l["id"] for l in window["logs"]])
            order = [s["role"] for s in reversed(runtime.steps) if s["status"] in {"COMPLETED", "PASSED"}]
            assert order == ["Detector", "Analyzer", "Remediation", "Policy", "Planner"]
            report = runtime.reports()[0]
            assert report["severity"] == "NORMAL" and report["trigger"]["log_id"] == "warn1"
            assert report["rca"]["probable_cause"] and report["remediation"] and report["schedule"]
            assert report["policy"]["passed"] and all(v != "WAITING" for v in report["stages"].values())
            assert report["proactive"] and report["proactive"]["lead_seconds"] == 20          # alert preceded the incident
            warning = runtime.proactive.snapshot()[0]
            assert warning["outcome"] == "INCIDENT_CONFIRMED" and warning["incident_id"] == incident["id"]
            assert warning["lead_seconds"] == 20 and warning["message"].startswith("Early warning: vibration rms")
            assert report["twin"]["passed"] and {c["id"] for c in report["twin"]["checks"]} >= {"SIM_ISOLATION_FIRST", "SIM_HOT_SURFACE", "SIM_ROOT_CAUSE_REMOVED", "SIM_SAFE_AFTER_RESTART"}
        finally:
            await runtime.close()
    asyncio.run(run())


def test_reports_endpoint_is_sorted_by_criticality():
    settings = Settings(_env_file=None, database_url=None, demo_logs_enabled=True, agent_mode="demo")
    with TestClient(create_app(settings)) as client:
        runtime = client.app.state.runtime
        stamp = now()
        for asset, level, text in [("MOTOR_001", "WARN", "warm"), ("MOTOR_002", "CRITICAL", "fire risk"), ("MOTOR_003", "ERROR", "fault")]:
            payload = {"logs": [{"id": f"{asset}-x", "timestamp": stamp.isoformat(), "asset_id": asset, "level": level, "message": text, "simulated": True}]}
            assert client.post("/api/demo/logs", json=payload).status_code == 202
        reports = client.get("/api/reports").json()
        assert [r["severity"] for r in reports] == ["CRITICAL", "HIGH", "NORMAL"]
        assert client.get(f"/api/reports/{reports[0]['id']}").json()["asset_id"] == "MOTOR_002"
        assert client.get("/api/reports/missing").status_code == 404
        assert [r["severity"] for r in client.get("/api/monitor").json()["reports"]] == ["CRITICAL", "HIGH", "NORMAL"]


def test_rule_detection_window_keeps_matching_categories():
    base = now()
    rows = [row(f"t{i}", -30 + i, category="temperature", message=f"Temperature {60+i} C", base=base) for i in range(6)]
    rows += [row(f"e{i}", -20 + i, category="electrical", base=base) for i in range(6)]
    rows += [row(f"v{i}", -20 + i, category="vibration", base=base) for i in range(6)]
    window = build_log_window(rows, "MOTOR_001", base, focus={"temperature", "electrical"})
    cats = [entry["category"] for entry in window["logs"]]
    assert cats.count("temperature") == 3 and cats.count("electrical") == 3 and "vibration" not in cats


def test_report_stage_order_survives_identical_timestamps():
    from safetwin.report import build_report
    stamp = now().isoformat()
    incident = {"id": "i", "asset_id": "MOTOR_001", "priority": "P1", "status": "AWAITING_APPROVAL", "timestamp": stamp, "summary": "x"}
    arrival = [("Policy", "RUNNING"), ("Policy", "PASSED"), ("Planner", "RUNNING"), ("Planner", "COMPLETED")]
    steps = [{"incident_id": "i", "role": r, "status": s, "timestamp": stamp} for r, s in reversed(arrival)]  # newest first, same time
    report = build_report(incident, [], steps, [], stamp)
    assert report["stages"]["Policy"] == "PASSED" and report["stages"]["Planner"] == "COMPLETED"


def test_demo_motor2_drifts_below_safety_limits_before_fault():
    from safetwin.simulator import make_telemetry
    early = make_telemetry("MOTOR_002", 70)
    fault = make_telemetry("MOTOR_002", 80)
    normal = make_telemetry("MOTOR_002", 0)
    assert early["temperature"] < 80 and early["current"] < 3 and early["vibration_rms"] < 3   # no safety rule yet
    assert early["current"] > normal["current"] + .5 and early["temperature"] > normal["temperature"] + 8
    assert fault["temperature"] > 80 and fault["current"] > 3


def test_refreshed_window_at_processing_includes_later_logs():
    async def run():
        settings = Settings(_env_file=None, database_url=None, demo_logs_enabled=True, agent_mode="demo")
        runtime = Runtime(settings)
        await runtime.start()
        try:
            stamp = now() - timedelta(seconds=5)
            runtime.handle_prediction("MOTOR_002", Prediction(anomaly_score=None, threshold=None, status="ANOMALY", top_features=[],
                rule_triggered=["TEMP_DANGER"], data_quality="GOOD", model_version="t", timestamp=stamp))
            from safetwin.monitor import DemoEvent
            await runtime.ingest_logs([DemoEvent(id="late", timestamp=stamp + timedelta(seconds=1), asset_id="MOTOR_002", level="CRITICAL",
                message="Temperature 85.2 C", simulated=True, source_type="machine", category="temperature", values={})])
            await asyncio.wait_for(runtime.queues["RESPONSE"].join(), 10)
            incident = next(i for i in runtime.incidents.values() if i["asset_id"] == "MOTOR_002")
            assert "late" in [entry["id"] for entry in incident["log_window"]["logs"]]
        finally:
            await runtime.close()
    asyncio.run(run())


def test_policy_explains_each_violation_for_the_retry():
    from pathlib import Path
    from safetwin.domain import Plan
    from safetwin.policy import PolicyValidator
    base = dict(title="x", duration_min=10, required_skill="electrical", qualification="electrical", parts={}, safety_precautions=["lockout"],
                energy_isolation=True, ppe=["gloves", "safety_glasses"], authorized=True)
    plan = Plan(tasks=[dict(base, id="t1", action="isolate", work_area="electrical_panel", dependencies=[]),
                       dict(base, id="t5", action="inspect", work_area="asset", dependencies=["t1"], energy_isolation=False)])
    result = PolicyValidator(Path(__file__).resolve().parents[1] / "policies.yaml").validate(plan)
    assert result["violated_rule_ids"] == ["ENERGY_ISOLATION", "SAFE_PARALLEL_WORK"]
    text = " | ".join(result["details"])
    assert "task 't5' must set energy_isolation=true" in text and "isolate task itself must use work_area=asset" in text


def test_more_technicians_and_live_telemetry_for_twin():
    from safetwin.scheduler import seed_technicians
    techs = seed_technicians()
    assert len(techs) == 7
    for skill in ["electrical", "mechanical", "sensor"]:
        assert sum(skill in t["skills"] for t in techs.values()) >= 3
    settings = Settings(_env_file=None, database_url=None, demo_logs_enabled=True, agent_mode="demo")
    with TestClient(create_app(settings)) as client:
        sample = {"asset_id": "MOTOR_003", "timestamp": now().isoformat(), "temperature": 45, "vibration_rms": 1, "vibration_peak": 1.8,
                  "current": 1.4, "voltage": 12, "ambient_temperature": 24, "humidity": 45, "delta_t": 21}
        assert client.post("/api/demo/telemetry", json=sample).status_code == 202
        snapshot = client.get("/api/monitor").json()
        assert snapshot["telemetry"]["MOTOR_003"]["current"] == 1.4
        assert len(snapshot["technicians"]) == 7
