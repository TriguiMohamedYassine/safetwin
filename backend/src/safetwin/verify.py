"""Run an isolated, reproducible full-pipeline acceptance check."""
import argparse
import asyncio
import json
import tempfile
from datetime import timedelta
from pathlib import Path

from safetwin.config import Settings
from safetwin.domain import ASSETS, Telemetry, now
from safetwin.models import normal_samples
from safetwin.runtime import Runtime


async def verify(live=False):
    settings = Settings()
    settings.agent_mode = "groq" if live else "demo"
    settings.database_url = None
    settings.demo_logs_enabled = True
    with tempfile.TemporaryDirectory(prefix="safetwin-acceptance-") as folder:
        settings.state_file = Path(folder) / "state.sqlite3"
        runtime = Runtime(settings)
        await runtime.start()
        try:
            if not all(runtime.detector.scorer.available(asset) for asset in ASSETS):
                raise RuntimeError("Train all demo models before acceptance check")
            data = normal_samples(90)
            start = now() - timedelta(seconds=90)
            for second in range(90):
                for index, asset in enumerate(ASSETS):
                    row = dict(zip(["temperature", "vibration_rms", "vibration_peak", "current", "voltage", "ambient_temperature", "humidity", "delta_t"], map(float, data[second])))
                    if second >= 65 and index == 0:
                        row.update(temperature=62, vibration_rms=1.8, vibration_peak=2.9, delta_t=38)
                    if second >= 65 and index == 1:
                        row.update(temperature=85, current=3.4, delta_t=61)
                    await runtime.ingest_telemetry(Telemetry(asset_id=asset, timestamp=start + timedelta(seconds=second), **row))
            await asyncio.wait_for(asyncio.gather(*(queue.join() for queue in runtime.queues.values())), 150)
            items = list(runtime.incidents.values())
            assert runtime.proactive.snapshot(), "Model drift must produce proactive alerts"
            assert items and all(item["kind"] == "INCIDENT" for item in items)
            proactive_assets = {alert["asset_id"] for alert in runtime.proactive.snapshot()}
            assert "MOTOR_001" in proactive_assets
            assert not any(task["asset_id"] == "MOTOR_001" for task in runtime.tasks.values()), "Proactive alerts cannot create work"
            for item in items:
                if item["status"] == "AWAITING_APPROVAL":
                    await runtime.decision(item["id"], True)
            failures = [reason for item in items if item["status"] == "ESCALATED" for reason in item.get("failure_reasons", [])]
            output = {"mode": settings.agent_mode, "maintenance_and_proactive_monitor_triggered": True,
                      "proactive_alert_count": len(runtime.proactive.snapshot()),
                      "incidents": [{"kind": i["kind"], "priority": i["priority"], "status": i["status"]} for i in items],
                      "scheduled_tasks": sum(t["status"] == "SCHEDULED" for t in runtime.tasks.values()),
                      "failure_reasons": sorted(set(failures)), "passed": not failures and bool(runtime.tasks)}
            print(json.dumps(output, indent=2))
            return output["passed"]
        finally:
            await runtime.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--live-groq", action="store_true", help="Make real calls using the unified maintenance Groq key")
    args = parser.parse_args()
    raise SystemExit(0 if asyncio.run(verify(args.live_groq)) else 1)
