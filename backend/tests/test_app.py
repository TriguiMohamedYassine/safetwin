from fastapi.testclient import TestClient

from safetwin.config import Settings
from safetwin.main import create_app


def test_liveness_does_not_claim_readiness(tmp_path):
    settings = Settings(
        _env_file=None, database_url=None,
        contracts_dir=tmp_path / "contracts", gateway_dir=tmp_path / "gateway",
    )
    with TestClient(create_app(settings)) as client:
        assert client.get("/health/live").json() == {"status": "alive"}
        response = client.get("/health/ready")
        assert response.status_code == 503
        assert response.json()["database"] == "sqlite_demo"
        assert response.json()["integration"]["mqtt_ingestion_enabled"] is False


def test_directories_alone_do_not_enable_unverified_contracts(tmp_path):
    settings = Settings(
        _env_file=None, database_url=None,
        contracts_dir=tmp_path, gateway_dir=tmp_path,
    )
    with TestClient(create_app(settings)) as client:
        system = client.get("/api/system").json()
        assert system["integration"]["shared_contracts_present"] is True
        assert system["integration"]["mqtt_ingestion_enabled"] is False
        assert client.get("/health/ready").status_code == 503
        # No guessed ingestion format is exposed.
        assert client.post("/api/telemetry", json={}).status_code == 404


def test_monitor_reports_missing_workers_without_fake_events(tmp_path):
    settings = Settings(_env_file=None, database_url=None, contracts_dir=tmp_path, gateway_dir=tmp_path)
    with TestClient(create_app(settings)) as client:
        response = client.get("/api/monitor")
        assert response.status_code == 200
        result = response.json()
        assert result["source"] == "backend"
        assert result["logs"] == []
        assert result["detections"] == []
        assert result["ingestion"] == "not_configured"
        assert result["workflow"] == "IDLE"
        assert result["proactive"] == "MONITORING"
        assert {"MOTOR_001", "MOTOR_002", "MOTOR_003", "BADGE_001", "BADGE_002", "BADGE_003"} <= set(result["assets"])
