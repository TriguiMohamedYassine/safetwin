from fastapi.testclient import TestClient
from safetwin.config import Settings
from safetwin.main import create_app
from safetwin.monitor import DemoBatch, MonitorStore
from safetwin.simulator import make_batch


def test_sender_backend_monitor_roundtrip_and_dedup():
    settings = Settings(_env_file=None, database_url=None, demo_logs_enabled=True)
    with TestClient(create_app(settings)) as client:
        batch = make_batch(0)
        response = client.post("/api/demo/logs", json=batch)
        assert response.status_code == 202
        assert response.json()["accepted"] == 3
        assert client.post("/api/demo/logs", json=batch).json()["accepted"] == 0
        snapshot = client.get("/api/monitor").json()
        assert snapshot["ingestion"] == "simulated"
        assert len(snapshot["logs"]) == 3
        assert snapshot["logs"][0]["raw"]["simulated"] is True
        assert snapshot["detections"] == []


def test_demo_endpoint_is_opt_in():
    with TestClient(create_app(Settings(_env_file=None, database_url=None, demo_logs_enabled=False))) as client:
        assert client.post("/api/demo/logs", json=make_batch(0)).status_code == 404


def test_invalid_severity_is_rejected():
    batch = make_batch(0)
    batch["logs"][0]["level"] = "INVALID"
    with TestClient(create_app(Settings(_env_file=None, database_url=None, demo_logs_enabled=True))) as client:
        assert client.post("/api/demo/logs", json=batch).status_code == 422
        assert client.get("/api/monitor").json()["logs"] == []


def test_browser_reads_do_not_generate_logs_and_store_is_bounded():
    store = MonitorStore()
    for tick in range(170):
        store.receive(DemoBatch.model_validate(make_batch(tick)).logs)
    assert len(store.snapshot()["logs"]) == 500
    assert store.snapshot()["logs"] == store.snapshot()["logs"]
