from datetime import datetime, timezone
from typing import Literal
from uuid import uuid4

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

ASSETS = ["MOTOR_001", "MOTOR_002", "MOTOR_003"]
WORKERS = ["Yasmine", "Karim", "Nour", "Omar", "Salma", "Hedi"]
BADGES = [f"BADGE_{i:03d}" for i in range(1, len(WORKERS) + 1)]
FEATURES = ["temperature", "vibration_rms", "vibration_peak", "current", "voltage", "ambient_temperature", "humidity", "delta_t"]
Priority = Literal["P0", "P1", "P2"]


def now() -> datetime:
    return datetime.now(timezone.utc)


def uid() -> str:
    return str(uuid4())


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class Telemetry(Strict):
    """Normalized INTERNAL input. This is not a claim about gateway schema 1.2."""
    id: str = Field(default_factory=uid)
    timestamp: AwareDatetime
    asset_id: Literal["MOTOR_001", "MOTOR_002", "MOTOR_003"]
    temperature: float
    vibration_rms: float = Field(ge=0)
    vibration_peak: float = Field(ge=0)
    current: float = Field(ge=0)
    voltage: float
    ambient_temperature: float
    humidity: float = Field(ge=0, le=100)
    delta_t: float


class Prediction(Strict):
    anomaly_score: float | None
    threshold: float | None
    status: Literal["NORMAL", "WARNING", "ANOMALY", "UNKNOWN"]
    top_features: list[str]
    rule_triggered: list[str]
    data_quality: str
    model_version: str
    schema_version: Literal["1.2"] = "1.2"
    timestamp: AwareDatetime
    window_s: Literal[60] = 60


class Analysis(Strict):
    incident: str = Field(min_length=1)
    probable_cause: str = Field(min_length=1)
    confidence: float = Field(ge=0, le=1)
    evidence_ids: list[str] = Field(min_length=1)
    priority: Priority


class PlanTask(Strict):
    id: str = Field(min_length=1, max_length=80)
    title: str = Field(min_length=1, max_length=300)
    duration_min: int = Field(ge=1, le=480)
    required_skill: Literal["electrical", "mechanical", "sensor"]
    parts: dict[str, int] = Field(default_factory=dict)
    dependencies: list[str] = Field(default_factory=list)
    safety_precautions: list[str]
    energy_isolation: bool
    ppe: list[str]
    authorized: bool
    qualification: str
    action: Literal["inspect", "repair", "replace", "calibrate", "isolate", "bypass_interlock"]
    work_area: Literal["asset", "electrical_panel", "mechanical_drive", "sensor_station", "safety_zone"] = "asset"

    @model_validator(mode="after")
    def valid_parts(self):
        if any(value < 1 for value in self.parts.values()):
            raise ValueError("part quantities must be positive")
        return self


class Plan(Strict):
    tasks: list[PlanTask] = Field(min_length=1, max_length=12)
    deadline_minutes: int = Field(default=120, ge=5, le=1440)


class Availability(Strict):
    start: AwareDatetime
    end: AwareDatetime

    @model_validator(mode="after")
    def ordered(self):
        if self.end <= self.start:
            raise ValueError("availability end must follow start")
        return self


class Technician(Strict):
    id: str
    name: str
    skills: list[str]
    qualifications: list[str]
    shifts: list[Availability]
    availability: list[Availability]
    absent: bool = False
    current_tasks: list[str] = Field(default_factory=list)
