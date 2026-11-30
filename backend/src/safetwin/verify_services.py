"""Integration test against local PostgreSQL and MQTT; uses a temporary database."""
import asyncio
import json
import tempfile
from pathlib import Path

import psycopg

from safetwin.config import Settings
from safetwin.domain import FEATURES, now
from safetwin.mqtt import Gateway
from safetwin.runtime import Runtime
from safetwin.simulator import make_telemetry


async def run():
    root_env = Path("../.env")
    env = dict(line.split("=", 1) for line in root_env.read_text().splitlines() if "=" in line and not line.startswith("#"))
    admin = f"postgresql://safetwin:{env['POSTGRES_PASSWORD']}@127.0.0.1:{env.get('POSTGRES_PORT', '55432')}/safetwin"
    database = "safetwin_acceptance"
    connection = await psycopg.AsyncConnection.connect(admin, autocommit=True)
    await connection.execute("DROP DATABASE IF EXISTS safetwin_acceptance WITH (FORCE)")
    await connection.execute("CREATE DATABASE safetwin_acceptance")
    settings = Settings()
    settings.agent_mode = "demo"
    settings.database_url = admin.rsplit("/", 1)[0] + "/" + database
    # Programmatic SecretStr assignment is not validated by BaseSettings.
    from pydantic import SecretStr
    settings.database_url = SecretStr(settings.database_url)
    with tempfile.TemporaryDirectory(prefix="safetwin-contract-fixture-") as folder:
        path = Path(folder)
        telemetry_fields = {field: f"measurements.{field}" for field in FEATURES}
        telemetry_fields.update(timestamp="timestamp", id="id")
        entries = {"schema_version": "1.2", "telemetry": {"schema": "telemetry.json", "fields": telemetry_fields},
                   "logs": {"schema": "logs.json", "fields": {field: field for field in ["id", "timestamp", "level", "message"]}},
                   "prediction": {"schema": "prediction.json"}}
        for kind in ("telemetry", "logs", "prediction"):
            required = ["measurements", "timestamp", "id"] if kind == "telemetry" else ["id", "timestamp", "level", "message"] if kind == "logs" else ["anomaly_score", "threshold", "status", "top_features", "rule_triggered", "data_quality", "model_version", "schema_version", "timestamp", "window_s"]
            (path / f"{kind}.json").write_text(json.dumps({"type": "object", "required": required}))
        (path / "manifest.json").write_text(json.dumps(entries))
        settings.contracts_dir = path
        settings.contract_manifest = path / "manifest.json"
        settings.mqtt_host = "127.0.0.1"
        runtime = Runtime(settings)
        gateway = Gateway(settings, runtime)
        await runtime.start()
        await gateway.start()
        try:
            for _ in range(30):
                if gateway.connected: break
                await asyncio.sleep(.1)
            assert gateway.connected, "MQTT did not connect"
            sample = make_telemetry("MOTOR_001", 0)
            raw = {"id": sample["id"], "timestamp": sample["timestamp"], "measurements": {field: sample[field] for field in FEATURES}}
            gateway.client.publish("safetwin/v1/MOTOR_001/telemetry", json.dumps(raw), qos=1)
            log = {"id": "mqtt-original", "timestamp": now().isoformat(), "level": "ERROR", "message": "Fixture motor drive fault", "vendor_field": "must be preserved"}
            gateway.client.publish("safetwin/v1/MOTOR_002/logs", json.dumps(log), qos=1)
            for _ in range(50):
                if runtime.incidents and runtime.predictions: break
                await asyncio.sleep(.1)
            await asyncio.wait_for(runtime.queues["RESPONSE"].join(), 15)
            assert runtime.store.logs["mqtt-original"]["raw"] == log
            assert runtime.predictions["MOTOR_001"]["schema_version"] == "1.2"
            assert any(item["status"] == "AWAITING_APPROVAL" for item in runtime.incidents.values()), runtime.incidents
            await runtime.persist()
            incident_ids = set(runtime.incidents)
        finally:
            await gateway.close()
            await runtime.close()
        reloaded = Runtime(settings)
        await reloaded.start()
        try:
            assert incident_ids == set(reloaded.incidents)
            assert reloaded.tasks
        finally: await reloaded.close()
    await connection.execute("DROP DATABASE safetwin_acceptance WITH (FORCE)")
    await connection.close()
    print(json.dumps({"postgres_persistence_reload": True, "mqtt_contract_fixture": True,
                      "raw_payload_preserved": True, "passed": True,
                      "note": "Fixture schemas only; actual shared_contracts remains required"}))


if __name__ == "__main__":
    asyncio.run(run())
