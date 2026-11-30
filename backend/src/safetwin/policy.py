from graphlib import TopologicalSorter, CycleError
from pathlib import Path

import yaml

from safetwin.domain import Plan


class PolicyValidator:
    def __init__(self, path: Path):
        self.document = yaml.safe_load(path.read_text(encoding="utf-8"))
        self.rules = {r["id"]: r for r in self.document["rules"]}
        required = {"ENERGY_ISOLATION", "PPE_REQUIRED", "AUTHORIZATION", "QUALIFICATION", "FORBIDDEN_ACTION"}
        if not required <= self.rules.keys():
            raise ValueError("Missing required factory policy definitions")

    def validate(self, plan: Plan) -> dict:
        failures = set()
        ids = [task.id for task in plan.tasks]
        if len(ids) != len(set(ids)):
            failures.add("PLAN_DEPENDENCIES")
        for task in plan.tasks:
            if not task.energy_isolation:
                failures.add("ENERGY_ISOLATION")
            if not set(self.rules["PPE_REQUIRED"]["required"]) <= set(task.ppe):
                failures.add("PPE_REQUIRED")
            # This flag expresses a required approval, not a granted approval.
            if not task.authorized:
                failures.add("AUTHORIZATION")
            if task.qualification != task.required_skill:
                failures.add("QUALIFICATION")
            if task.action in self.rules["FORBIDDEN_ACTION"]["forbidden"]:
                failures.add("FORBIDDEN_ACTION")
            if not task.safety_precautions:
                failures.add("ENERGY_ISOLATION")
            if not set(task.dependencies) <= set(ids):
                failures.add("PLAN_DEPENDENCIES")
        try:
            tuple(TopologicalSorter({t.id: t.dependencies for t in plan.tasks}).static_order())
        except CycleError:
            failures.add("PLAN_DEPENDENCIES")
        if "PLAN_DEPENDENCIES" not in failures:
            by_id = {task.id: task for task in plan.tasks}
            def ancestors(task):
                result = set(task.dependencies)
                for dependency in task.dependencies:
                    result.update(ancestors(by_id[dependency]))
                return result
            for task in plan.tasks:
                if task.work_area != "asset" and not any(by_id[id].action == "isolate" for id in ancestors(task)):
                    failures.add("SAFE_PARALLEL_WORK")
        return {"passed": not failures, "violated_rule_ids": sorted(failures),
                "example_policies": self.document.get("example_policies", False)}
