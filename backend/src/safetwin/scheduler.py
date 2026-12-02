import math
from datetime import timedelta

from ortools.sat.python import cp_model

from safetwin.domain import Availability, Technician, now


def seed_technicians():
    start = now().replace(second=0, microsecond=0)
    span = Availability(start=start, end=start + timedelta(hours=24))
    return {id: Technician(id=id, name=name, skills=skills, qualifications=skills,
                            shifts=[span], availability=[span]).model_dump(mode="json")
            for id, name, skills in [("TECH_001", "Amira", ["electrical", "sensor"]),
                                     ("TECH_002", "Sami", ["mechanical"]),
                                     ("TECH_003", "Lina", ["electrical", "mechanical", "sensor"]),
                                     ("TECH_004", "Youssef", ["mechanical", "sensor"]),
                                     ("TECH_005", "Rania", ["electrical"]),
                                     ("TECH_006", "Mehdi", ["mechanical", "electrical"]),
                                     ("TECH_007", "Ines", ["sensor", "electrical"])]}


def allocate(tasks: dict, technicians: dict, inventory: dict, current=None) -> dict:
    """Plan all unlocked tasks together; frozen IN_PROGRESS intervals never move."""
    current = current or now()
    base = current.replace(second=0, microsecond=0)
    start_offset = int(math.ceil((current - base).total_seconds() / 60))
    horizon = 24 * 60
    live = {id: t for id, t in tasks.items() if t["status"] in {"PROPOSED", "SCHEDULED", "IN_PROGRESS"}}
    if not live:
        return {"passed": True, "assignments": {}}
    quantities = {}
    for task in live.values():
        if task.get("parts_consumed"):
            continue
        for part, quantity in task["parts"].items():
            quantities[part] = quantities.get(part, 0) + quantity
    if any(quantity > inventory.get(part, 0) for part, quantity in quantities.items()):
        return {"passed": False, "reason": "PARTS_UNAVAILABLE"}
    model = cp_model.CpModel()
    starts, ends, choices = {}, {}, {}
    tech_intervals = {id: [] for id in technicians}
    asset_exclusive, work_areas = {}, {}
    objective = []

    def minute(value):
        from datetime import datetime
        return int((datetime.fromisoformat(value) - base).total_seconds() // 60)

    for id, task in live.items():
        duration = task["duration_min"]
        frozen = task["status"] == "IN_PROGRESS"
        if frozen and minute(task["end"]) <= start_offset:
            duration = horizon - minute(task["start"])
        lower = min(0, minute(task["start"])) if frozen else start_offset
        upper = horizon
        start = starts[id] = model.new_int_var(lower, upper, f"s_{id}")
        end = ends[id] = model.new_int_var(lower, upper, f"e_{id}")
        model.add(end == start + duration)
        interval = model.new_interval_var(start, duration, end, f"a_{id}")
        if task.get("work_area", "asset") == "asset":
            asset_exclusive.setdefault(task["asset_id"], []).append(interval)
        else:
            work_areas.setdefault((task["asset_id"], task["work_area"]), []).append(interval)
        if task.get("deadline") and not frozen:
            model.add(end <= minute(task["deadline"]))
        choices[id] = []
        if frozen:
            model.add(start == minute(task["start"]))
        for technician_id, raw in technicians.items():
            technician = Technician.model_validate(raw)
            if frozen:
                if technician_id != task.get("technician_id"):
                    continue
                windows = [(lower, horizon)]
            else:
                if technician.absent or task["required_skill"] not in technician.skills or task["qualification"] not in technician.qualifications:
                    continue
                windows = []
                for shift in technician.shifts:
                    for availability in technician.availability:
                        left = max(shift.start, availability.start, current)
                        right = min(shift.end, availability.end, base + timedelta(minutes=horizon))
                        a = math.ceil((left - base).total_seconds() / 60)
                        b = math.floor((right - base).total_seconds() / 60)
                        if b - a >= duration:
                            windows.append((a, b))
            for index, (a, b) in enumerate(windows):
                selected = model.new_bool_var(f"assign_{id}_{technician_id}_{index}")
                interval = model.new_optional_interval_var(start, duration, end, selected, f"i_{id}_{technician_id}_{index}")
                model.add(start >= a).only_enforce_if(selected)
                model.add(end <= b).only_enforce_if(selected)
                tech_intervals[technician_id].append(interval)
                choices[id].append((technician_id, selected))
        if not choices[id]:
            return {"passed": False, "reason": "NO_FEASIBLE_TECHNICIAN", "task_id": id}
        model.add_exactly_one([selected for _, selected in choices[id]])
        weight = {"P0": 1_000_000, "P1": 1000, "P2": 1}[task["priority"]]
        objective.append(start * weight)
    for id, task in live.items():
        for dependency in task["dependencies"]:
            if dependency in ends:
                model.add(starts[id] >= ends[dependency])
            elif dependency not in tasks or tasks[dependency]["status"] != "COMPLETED":
                return {"passed": False, "reason": "DEPENDENCY_UNAVAILABLE"}
    for intervals in tech_intervals.values():
        model.add_no_overlap(intervals)
    for asset in {t["asset_id"] for t in live.values()}:
        exclusive = asset_exclusive.get(asset, [])
        groups = [intervals for (owner, _), intervals in work_areas.items() if owner == asset]
        if groups:
            for intervals in groups:
                model.add_no_overlap([*exclusive, *intervals])
        else:
            model.add_no_overlap(exclusive)
    model.minimize(sum(objective))
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = 5
    solver.parameters.num_search_workers = 1
    result = solver.solve(model)
    if result not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        return {"passed": False, "reason": "NO_FEASIBLE_SCHEDULE"}
    assignments = {}
    for id in live:
        technician = next(tech for tech, chosen in choices[id] if solver.value(chosen))
        assignments[id] = {"technician_id": technician,
                            "start": (base + timedelta(minutes=solver.value(starts[id]))).isoformat(),
                            "end": (base + timedelta(minutes=solver.value(ends[id]))).isoformat()}
    return {"passed": True, "assignments": assignments}
