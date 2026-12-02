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
        details = []  # human-readable reasons, fed back to the Remediation agent on retry
        def fail(rule, message):
            failures.add(rule)
            details.append(f"{rule}: {message}")
        ids = [task.id for task in plan.tasks]
        if len(ids) != len(set(ids)):
            fail("PLAN_DEPENDENCIES", "task ids must be unique")
        for task in plan.tasks:
            if not task.energy_isolation:
                fail("ENERGY_ISOLATION", f"task '{task.id}' must set energy_isolation=true (every task, including the final check)")
            if not set(self.rules["PPE_REQUIRED"]["required"]) <= set(task.ppe):
                fail("PPE_REQUIRED", f"task '{task.id}' ppe must include {', '.join(self.rules['PPE_REQUIRED']['required'])}")
            # This flag expresses a required approval, not a granted approval.
            if not task.authorized:
                fail("AUTHORIZATION", f"task '{task.id}' must set authorized=true (supervisor approval required)")
            if task.qualification != task.required_skill:
                fail("QUALIFICATION", f"task '{task.id}' qualification must equal required_skill '{task.required_skill}'")
            if task.action in self.rules["FORBIDDEN_ACTION"]["forbidden"]:
                fail("FORBIDDEN_ACTION", f"task '{task.id}' uses forbidden action '{task.action}'")
            if not task.safety_precautions:
                fail("ENERGY_ISOLATION", f"task '{task.id}' needs at least one safety precaution")
            if not set(task.dependencies) <= set(ids):
                fail("PLAN_DEPENDENCIES", f"task '{task.id}' depends on an unknown task")
        try:
            tuple(TopologicalSorter({t.id: t.dependencies for t in plan.tasks}).static_order())
        except CycleError:
            fail("PLAN_DEPENDENCIES", "dependencies contain a cycle")
        if "PLAN_DEPENDENCIES" not in failures:
            by_id = {task.id: task for task in plan.tasks}
            def ancestors(task):
                result = set(task.dependencies)
                for dependency in task.dependencies:
                    result.update(ancestors(by_id[dependency]))
                return result
            for task in plan.tasks:
                if task.work_area != "asset" and not any(by_id[id].action == "isolate" for id in ancestors(task)):
                    hint = ("the isolate task itself must use work_area=asset" if task.action == "isolate"
                            else "it must depend (directly or indirectly) on a task with action=isolate")
                    fail("SAFE_PARALLEL_WORK", f"task '{task.id}' uses work_area={task.work_area}; {hint}")
        return {"passed": not failures, "violated_rule_ids": sorted(failures), "details": details,
                "example_policies": self.document.get("example_policies", False)}
