"""Local demo HTTP format; deliberately separate from schema 1.2 MQTT contracts."""
from collections import OrderedDict
from datetime import datetime, timezone
from typing import Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field
from safetwin.domain import BADGES, Strict

ASSETS = ["MOTOR_001", "MOTOR_002", "MOTOR_003"]


class DemoLog(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(min_length=1, max_length=100)
    timestamp: AwareDatetime
    asset_id: Literal["MOTOR_001", "MOTOR_002", "MOTOR_003"]
    level: Literal["INFO", "WARN", "ERROR", "CRITICAL"]
    message: str = Field(min_length=1, max_length=1000)
    simulated: Literal[True]


class DemoBatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    logs: list[DemoLog] = Field(min_length=1, max_length=3)


class DemoEvent(Strict):
    """Additional local demo inputs; existing motor-log wire format is unchanged."""
    id: str = Field(min_length=1, max_length=100)
    timestamp: AwareDatetime
    asset_id: str = Field(pattern=r"^(MOTOR|MACHINE|BADGE)_[0-9]{3}$")
    level: Literal["INFO", "WARN", "ERROR", "CRITICAL"]
    message: str = Field(min_length=1, max_length=1000)
    simulated: Literal[True]
    source_type: Literal["machine", "worker_badge"]
    category: Literal["temperature", "vibration", "electrical", "machine_state", "presence", "motion", "fall", "battery"]
    values: dict[str, float | str | bool]


class DemoEvents(Strict):
    logs: list[DemoEvent] = Field(min_length=1, max_length=30)


class MonitorStore:
    def __init__(self):
        self.logs: OrderedDict[str, dict] = OrderedDict()
        self.last_received: datetime | None = None
        self.is_simulated = True

    def receive(self, logs: list[DemoLog]) -> int:
        accepted = 0
        for log in logs:
            if log.id in self.logs:
                continue
            raw = log.model_dump(mode="json")
            self.logs[log.id] = {
                "id": log.id, "timestamp": raw["timestamp"],
                "asset_id": log.asset_id, "level": log.level,
                "message": log.message, "raw": raw,
                "source_type": getattr(log, "source_type", "machine"),
                "category": getattr(log, "category", "machine_state"),
            }
            accepted += 1
            if len(self.logs) > 500:
                self.logs.popitem(last=False)
        if accepted:
            self.last_received = datetime.now(timezone.utc)
            self.is_simulated = all(getattr(log, "simulated", False) for log in logs)
        return accepted

    def snapshot(self) -> dict:
        now = datetime.now(timezone.utc)
        active = self.last_received and (now - self.last_received).total_seconds() <= 5
        return {
            "timestamp": now.isoformat(), "source": "backend",
            "ingestion": ("simulated" if self.is_simulated else "connected") if active else "stale" if self.last_received else "not_configured",
            "predictive": "not_implemented", "reactive": "not_implemented",
            "assets": sorted(set(ASSETS + BADGES + [log["asset_id"] for log in self.logs.values()])),
            "logs": list(reversed(self.logs.values())), "detections": [],
        }
