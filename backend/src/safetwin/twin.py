from graphlib import TopologicalSorter, CycleError

from safetwin.domain import ASSETS, Plan


class DigitalTwin:
    """Deterministic planning approximation; parameters must be factory-calibrated."""
    def compare(self, plan: Plan, asset_id: str, priority: str, machines: dict) -> dict:
        failures = []
        try:
            order = list(TopologicalSorter({t.id: t.dependencies for t in plan.tasks}).static_order())
        except CycleError:
            return {"passed": False, "reasons": ["DEPENDENCY_CYCLE"]}
        by_id = {t.id: t for t in plan.tasks}
        if any(id not in by_id for id in order):
            return {"passed": False, "reasons": ["MISSING_DEPENDENCY"]}
        # Conservative simulation: one maintenance team on this asset at a time.
        # Critical path lower bound. Scheduler later verifies real technicians,
        # work-area conflicts and the mission deadline.
        ends = {}
        for id in order:
            ends[id] = max((ends[d] for d in by_id[id].dependencies), default=0) + by_id[id].duration_min
        duration = max(ends.values())
        if duration > min(480, plan.deadline_minutes):
            failures.append("PLAN_EXCEEDS_ONE_SHIFT")
        wait_minutes = {"P0": 480, "P1": 240, "P2": 120}[priority]
        apply = self.simulate(asset_id, duration, machines)
        wait = self.simulate(asset_id, wait_minutes, machines)
        if asset_id not in ASSETS:
            return {"passed": not failures and duration < wait_minutes, "reasons": failures,
                    "apply_plan": apply, "wait": wait, "scope": "badge_device_check",
                    "assumptions": "Badge checks do not imply a machine failure; supervisor verifies personnel safety"}
        if apply["production_loss_units"] >= wait["production_loss_units"]:
            failures.append("PLAN_NO_BETTER_THAN_WAIT")
        return {"passed": not failures, "reasons": failures, "apply_plan": apply,
                "wait": wait, "assumptions": "Example rates: 2 units/min, 1.2 kW running, 0.1 kW stopped; 8 h horizon"}

    def simulate(self, asset_id: str, downtime: int, machines: dict) -> dict:
        states = {}
        for asset in ASSETS:
            stopped = min(downtime, 480) if asset == asset_id else 480 if machines.get(asset, {}).get("status") == "ANOMALY" else 0
            states[asset] = {"state": "MAINTENANCE" if stopped else "RUNNING",
                             "downtime_min": stopped, "production_loss_units": stopped * 2,
                             "energy_kwh": round((480 - stopped) / 60 * 1.2 + stopped / 60 * .1, 3)}
        return {"machines": states, "downtime_min": downtime,
                "production_loss_units": sum(s["production_loss_units"] for s in states.values()),
                "energy_kwh": round(sum(s["energy_kwh"] for s in states.values()), 3),
                "resource_conflicts": []}
