import asyncio
from datetime import timedelta

from fastapi.testclient import TestClient

from safetwin.agents import DemoProvider
from safetwin.config import Settings
from safetwin.domain import Plan, Telemetry, now
from safetwin.main import create_app
from safetwin.monitor import DemoLog
from safetwin.runtime import Runtime


def sample(asset="MOTOR_001", timestamp=None, **values):
    fields = dict(asset_id=asset, timestamp=timestamp or now(), temperature=45, vibration_rms=1,
                  vibration_peak=1.8, current=1.4, voltage=12, ambient_temperature=24, humidity=45, delta_t=21)
    fields.update(values)
    return Telemetry(**fields)


def test_unified_agents_and_independent_alert_monitor():
    async def run():
        from safetwin.domain import Prediction
        started, release = asyncio.Event(), asyncio.Event()
        class BlockingProvider(DemoProvider):
            calls = 0
            async def generate(self, role, context, schema):
                self.calls += 1
                if role == "Analyzer":
                    started.set()
                    await asyncio.wait_for(release.wait(), 3)
                return await super().generate(role, context, schema)
        provider = BlockingProvider()
        runtime = Runtime(Settings(_env_file=None, database_url=None, demo_logs_enabled=True), {"RESPONSE": provider})
        await runtime.start()
        try:
            runtime.incident("MOTOR_002", now(), "INCIDENT", "P0", "Current danger", "e1", rules=["CURRENT_DANGER"])
            await asyncio.wait_for(started.wait(), 3)
            runtime.handle_prediction("MOTOR_001", Prediction(anomaly_score=1.2, threshold=1, status="WARNING",
                top_features=["temperature"], rule_triggered=[], data_quality="GOOD", model_version="test", timestamp=now()))
            assert len(runtime.proactive.snapshot()) == 1
            assert runtime.proactive.snapshot()[0]["creates_tasks"] is False
            assert len(runtime.incidents) == 1 and not runtime.tasks
            assert provider.calls == 1, "Proactive monitor must not call any agent"
            assert set(runtime.queues) == {"RESPONSE"}
            release.set()
            await asyncio.wait_for(runtime.queues["RESPONSE"].join(), 10)
            incident = next(iter(runtime.incidents.values()))
            assert incident["status"] == "AWAITING_APPROVAL", incident
            assert len(runtime.tasks) == 4
            completed = [step["role"] for step in reversed(runtime.steps) if step["status"] in {"COMPLETED", "PASSED"}]
            assert completed == ["Detector", "Analyzer", "Remediation", "Policy", "Planner"]
            await runtime.decision(incident["id"], True)
            assert all(task["status"] == "SCHEDULED" for task in runtime.tasks.values())
        finally:
            release.set()
            await runtime.close()
    asyncio.run(run())



def test_incident_dedup_and_priority_upgrade():
    runtime = Runtime(Settings(_env_file=None, database_url=None))
    timestamp = now()
    first = runtime.incident("MOTOR_001", timestamp, "INCIDENT", "P2", "drift", "a")
    upgraded = runtime.incident("MOTOR_001", timestamp, "INCIDENT", "P0", "danger", "b")
    assert first["id"] == upgraded["id"]
    assert len(runtime.incidents) == 1
    assert upgraded["priority"] == "P0" and upgraded["kind"] == "INCIDENT"
    assert upgraded["evidence_ids"] == ["a", "b"]
    continuing = runtime.incident("MOTOR_001", timestamp+timedelta(minutes=6), "INCIDENT", "P0", "danger", "c")
    assert continuing["id"] == first["id"]
    assert len(runtime.incidents) == 1


def test_failed_policy_bounded_retries_then_escalation():
    async def run():
        class Unsafe(DemoProvider):
            calls = 0
            async def generate(self, role, context, schema):
                result = await super().generate(role, context, schema)
                if role == "Remediation":
                    self.calls += 1
                    for task in result.tasks: task.energy_isolation = False
                return result
        provider = Unsafe()
        runtime = Runtime(Settings(_env_file=None, database_url=None), {k: provider for k in ("RESPONSE",)})
        await runtime.start()
        try:
            item = runtime.incident("MOTOR_001", now(), "INCIDENT", "P0", "danger", "a")
            await asyncio.wait_for(runtime.queues["RESPONSE"].join(), 10)
            assert provider.calls == 3  # Original attempt plus max two remediation retries.
            assert item["status"] == "ESCALATED"
            assert "ENERGY_ISOLATION" in item["failure_reasons"]
            assert not runtime.tasks
        finally: await runtime.close()
    asyncio.run(run())


def test_log_to_plan_api_and_websocket():
    settings = Settings(_env_file=None, database_url=None, demo_logs_enabled=True)
    with TestClient(create_app(settings)) as client:
        with client.websocket_connect("/ws") as websocket:
            assert websocket.receive_json()["type"] == "snapshot"
            log = DemoLog(id="log-api", timestamp=now(), asset_id="MOTOR_002", level="ERROR", message="Drive fault", simulated=True)
            assert client.post("/api/demo/logs", json={"logs": [log.model_dump(mode="json")]}).status_code == 202
            assert websocket.receive_json()["type"] == "log.new"
        # Polling the read projection does not synthesize extra records.
        assert len(client.get("/api/logs").json()) == 1
        assert len(client.get("/api/incidents").json()) == 1
        assert client.get("/api/statistics").json()["incidents"] == 1
        assert client.post("/api/incidents/missing/approve", json={}).status_code == 404


def test_persistence_reload():
    async def run():
        settings = Settings(_env_file=None, database_url=None)
        runtime = Runtime(settings)
        await runtime.start()
        item = runtime.incident("MOTOR_001", now(), "INCIDENT", "P2", "test", "persisted")
        await asyncio.wait_for(runtime.queues["RESPONSE"].join(), 10)
        await runtime.close()
        reloaded = Runtime(settings)
        await reloaded.start()
        try:
            assert reloaded.incidents[item["id"]]["status"] == "AWAITING_APPROVAL"
            assert len(reloaded.tasks) == 4
        finally: await reloaded.close()
    asyncio.run(run())


def test_no_technician_escalates_and_unknown_checks_sensor():
    async def run():
        runtime = Runtime(Settings(_env_file=None, database_url=None))
        await runtime.start()
        try:
            for technician in runtime.technicians.values(): technician["absent"] = True
            timestamp = now()-timedelta(seconds=31)
            await runtime.ingest_telemetry(sample(timestamp=timestamp))
            prediction = runtime.detector.evaluate("MOTOR_001", now())
            runtime.handle_prediction("MOTOR_001", prediction)
            await asyncio.wait_for(runtime.queues["RESPONSE"].join(), 10)
            item = next(iter(runtime.incidents.values()))
            assert item["sensor_check"] is True
            assert item["status"] == "ESCALATED"
            assert "NO_FEASIBLE_TECHNICIAN" in item["failure_reasons"]
        finally: await runtime.close()
    asyncio.run(run())


def test_analyzer_cannot_lower_safety_priority():
    async def run():
        class Downgrade(DemoProvider):
            async def generate(self, role, context, schema):
                result = await super().generate(role, context, schema)
                if role == "Analyzer": result.priority = "P2"
                return result
        runtime = Runtime(Settings(_env_file=None, database_url=None), {kind: Downgrade() for kind in ("RESPONSE",)})
        await runtime.start()
        try:
            item = runtime.incident("MOTOR_001", now(), "INCIDENT", "P0", "Safety rule", "safety")
            await asyncio.wait_for(runtime.queues["RESPONSE"].join(), 10)
            assert item["analysis"]["priority"] == item["priority"] == "P0"
            assert item["status"] == "AWAITING_APPROVAL"
        finally: await runtime.close()
    asyncio.run(run())
