import asyncio
from datetime import timedelta

from fastapi.testclient import TestClient

from safetwin.config import Settings
from safetwin.domain import now
from safetwin.main import create_app
from safetwin.monitor import DemoLog, DemoEvents
from safetwin.runtime import Runtime
from safetwin.scheduler import allocate
from safetwin.simulator import make_events, make_telemetry


def test_completed_tasks_are_persisted_and_dependencies_cannot_be_skipped():
    settings = Settings(_env_file=None, database_url=None, demo_logs_enabled=True)
    with TestClient(create_app(settings)) as client:
        log = DemoLog(id="completion", timestamp=now(), asset_id="MOTOR_001", level="ERROR", message="Test fault", simulated=True)
        client.post("/api/demo/logs", json={"logs": [log.model_dump(mode="json")]})
        client.portal.call(client.app.state.runtime.queues["RESPONSE"].join)
        incident = client.get("/api/incidents").json()[0]
        tasks = client.get("/api/tasks").json()
        assert len(tasks) == 4
        first = next(task for task in tasks if not task["dependencies"])
        last = next(task for task in tasks if len(task["dependencies"]) == 2)
        assert client.post(f"/api/tasks/{first['id']}/complete").status_code == 409
        assert client.post(f"/api/incidents/{incident['id']}/approve", json={}).status_code == 200
        assert client.post(f"/api/tasks/{last['id']}/complete").status_code == 409
        assert client.post(f"/api/tasks/{first['id']}/complete").status_code == 200
        assert client.post(f"/api/tasks/{first['id']}/complete").status_code == 409
        snapshot = client.get("/api/monitor").json()
        completed = next(task for task in snapshot["tasks"] if task["id"] == first["id"])
        assert completed["status"] == "COMPLETED" and completed["completed_at"]
        for task in tasks:
            if task["id"] not in {first["id"], last["id"]}:
                assert client.post(f"/api/tasks/{task['id']}/complete").status_code == 200
        assert client.post(f"/api/tasks/{last['id']}/complete").status_code == 200
        assert client.get(f"/api/incidents/{incident['id']}").json()["status"] == "RESOLVED"
        assert len(client.get("/api/tasks").json()) == 4


def test_multi_technician_parallel_mini_tasks_and_deadline():
    async def run():
        runtime = Runtime(Settings(_env_file=None, database_url=None))
        await runtime.start()
        try:
            incident = runtime.incident("MOTOR_001", now(), "INCIDENT", "P1", "fault", "mission")
            await asyncio.wait_for(runtime.queues["RESPONSE"].join(), 10)
            assert incident["status"] == "AWAITING_APPROVAL", incident
            tasks = list(runtime.tasks.values())
            assert len({task["technician_id"] for task in tasks}) >= 2
            by_area = {task["work_area"]: task for task in tasks}
            mechanical, electrical = by_area["mechanical_drive"], by_area["electrical_panel"]
            assert mechanical["start"] < electrical["end"] and electrical["start"] < mechanical["end"]
            assert all(task["end"] <= task["deadline"] for task in tasks)
            assert all(task["required_skill"] in runtime.technicians[task["technician_id"]]["skills"] for task in tasks)
            impossible = {task["id"]: {**task, "deadline": now().isoformat()} for task in tasks}
            assert not allocate(impossible, runtime.technicians, runtime.inventory)["passed"]
        finally: await runtime.close()
    asyncio.run(run())


def test_rich_machine_and_worker_badge_logs_are_received_and_filterable():
    batch = make_events(0, [make_telemetry(asset, 0) for asset in ["MOTOR_001", "MOTOR_002", "MOTOR_003"]])
    assert len(DemoEvents.model_validate(batch).logs) == 27  # 3 machines x 3 + 6 workers x 3
    with TestClient(create_app(Settings(_env_file=None, database_url=None, demo_logs_enabled=True))) as client:
        response = client.post("/api/demo/events", json=batch)
        assert response.json()["accepted"] == 27
        snapshot = client.get("/api/monitor").json()
        assert len(snapshot["badges"]) == 6
        assert {row["category"] for row in snapshot["logs"]} >= {"temperature", "vibration", "electrical", "presence", "motion", "battery"}
        assert all(row["asset_id"] == "BADGE_001" for row in client.get("/api/logs?asset_id=BADGE_001").json())
        assert client.post("/api/demo/events", json=batch).json()["accepted"] == 0
