import asyncio
from copy import deepcopy
from datetime import timedelta

from safetwin.agents import DemoProvider
from safetwin.config import Settings
from safetwin.domain import Plan, now
from safetwin.policy import PolicyValidator
from safetwin.scheduler import allocate, seed_technicians
from safetwin.twin import DigitalTwin


def plan():
    return asyncio.run(DemoProvider().generate("Remediation", {"incident": {"sensor_check": False, "priority": "P1", "kind": "INCIDENT"}}, Plan))


def test_policy_ids_and_twin_comparison():
    value = plan()
    validator = PolicyValidator(Settings(_env_file=None).policies_file)
    assert validator.validate(value)["passed"]
    assert DigitalTwin().compare(value, "MOTOR_001", "P1", {})["passed"]
    task = value.tasks[0]
    task.energy_isolation = False
    task.ppe = []
    task.authorized = False
    task.qualification = "wrong"
    task.action = "bypass_interlock"
    assert set(validator.validate(value)["violated_rule_ids"]) == {"ENERGY_ISOLATION", "PPE_REQUIRED", "AUTHORIZATION", "QUALIFICATION", "FORBIDDEN_ACTION", "SAFE_PARALLEL_WORK"}


def test_priority_dependencies_absence_parts_and_frozen_work():
    current = now().replace(second=0, microsecond=0)
    techs = seed_technicians()
    for tech in techs.values():
        tech["skills"] = tech["qualifications"] = ["mechanical"]
    techs = {"TECH_002": techs["TECH_002"]}
    raw = plan().tasks[0].model_dump()
    a = {**raw, "id": "a", "asset_id": "MOTOR_001", "priority": "P2", "status": "PROPOSED"}
    b = {**raw, "id": "b", "asset_id": "MOTOR_002", "priority": "P0", "status": "PROPOSED"}
    result = allocate({"a": a, "b": b}, techs, {}, current)
    assert result["passed"]
    assert result["assignments"]["b"]["start"] <= result["assignments"]["a"]["start"]
    fixed = {**a, **result["assignments"]["a"], "status": "IN_PROGRESS"}
    replanned = allocate({"a": fixed, "b": b}, techs, {}, current)
    assert replanned["assignments"]["a"] == result["assignments"]["a"]
    techs["TECH_002"]["absent"] = True
    assert not allocate({"b": b}, techs, {}, current)["passed"]
    assert allocate({"b": {**b, "parts": {"bearing": 1}}}, techs, {}, current)["reason"] == "PARTS_UNAVAILABLE"
