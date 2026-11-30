"""Dashboard-controlled fake-data scenario; never starts automatically."""
import asyncio
from datetime import timedelta
from safetwin.domain import ASSETS, Telemetry, now, uid
from safetwin.monitor import DemoBatch, DemoEvents
from safetwin.simulator import make_telemetry, raw_log_request


class DemoController:
    def __init__(self, runtime):
        self.runtime = runtime
        self.task = None
        self.lock = asyncio.Lock()
        self.generation = uid()
        self.status = "IDLE"
        self.tick = 0

    def snapshot(self):
        return {"enabled": self.runtime.settings.demo_logs_enabled, "status": self.status,
                "generation": self.generation, "elapsed_seconds": self.tick, "log_interval_seconds": 1}

    async def stop(self):
        if self.task:
            self.task.cancel()
            await asyncio.gather(self.task, return_exceptions=True)
            self.task = None
        self.status = "IDLE"

    def start(self):
        if self.task and not self.task.done():
            return
        self.status = "WARMING_UP"
        self.task = asyncio.create_task(self.run())

    async def run(self):
        try:
            end = now().replace(microsecond=0)
            for second in range(60, 0, -1):
                for asset in ASSETS:
                    await self.runtime.ingest_telemetry(Telemetry.model_validate(make_telemetry(asset, 0, end - timedelta(seconds=second))))
            self.status = "RUNNING"
            self.tick = 0
            while True:
                phase = 0 if self.tick < 10 else 65 if self.tick < 30 else 80
                samples = [make_telemetry(asset, phase) for asset in ASSETS]
                for sample in samples:
                    await self.runtime.ingest_telemetry(Telemetry.model_validate(sample))
                raw = raw_log_request(self.tick, phase, samples)
                if raw:
                    endpoint, payload = raw
                    batch = DemoBatch if endpoint == "/api/demo/logs" else DemoEvents
                    await self.runtime.ingest_logs(batch.model_validate(payload).logs)
                await asyncio.sleep(1)
                self.tick += 1
        except asyncio.CancelledError:
            raise
        except Exception:
            self.status = "FAILED"
