"""Select the few recent logs that explain an incident.

When a WARN/ERROR/CRITICAL log (or a model/rule detection) opens an incident, the
agents should not see the whole stream. This module takes the last `window_s`
seconds of logs for the affected asset and keeps only what is needed to find the
root cause:

* the trigger log itself,
* every other WARN/ERROR/CRITICAL log from the same asset in the window,
* a few recent INFO logs of the same categories (they show the trend before the fault),
* nothing else (presence, motion and battery chatter, other machines, repeats).
"""
from datetime import datetime, timedelta

SEVERITY = {"INFO": 0, "WARN": 1, "ERROR": 2, "CRITICAL": 3}
INFO_PER_CATEGORY = 3
CLOCK_TOLERANCE_S = 5


def _time(value) -> datetime:
    return value if isinstance(value, datetime) else datetime.fromisoformat(str(value).replace("Z", "+00:00"))


def build_log_window(rows, asset_id, end, trigger_id=None, window_s=120, max_logs=15, focus=()):
    end = _time(end)
    start = end - timedelta(seconds=window_s)
    in_window = []
    for row in rows:
        if row["asset_id"] != asset_id:
            continue
        stamp = _time(row["timestamp"])
        if start <= stamp <= end + timedelta(seconds=CLOCK_TOLERANCE_S):
            in_window.append((stamp, row))
    in_window.sort(key=lambda pair: pair[0])

    abnormal = [(s, r) for s, r in in_window if SEVERITY.get(r["level"], 0) > 0]
    categories = {r.get("category", "machine_state") for _, r in abnormal} | set(focus)

    kept, repeats = {}, {}
    for stamp, row in abnormal:
        key = (row.get("category"), row["level"], row["message"])
        if key in kept:
            repeats[key] += 1
        repeats.setdefault(key, 1)
        kept[key] = (stamp, row)  # keep the latest occurrence of identical messages

    selected = [(s, r, repeats[(r.get("category"), r["level"], r["message"])], "abnormal") for s, r in kept.values()]
    for category in sorted(categories):
        info = [(s, r) for s, r in in_window if r["level"] == "INFO" and r.get("category", "machine_state") == category]
        selected += [(s, r, 1, "context") for s, r in info[-INFO_PER_CATEGORY:]]

    selected = [(s, r, n, role if r["id"] != trigger_id else "trigger") for s, r, n, role in selected]
    dropped_by_cap = 0
    if len(selected) > max_logs:
        ranked = sorted(selected, key=lambda x: (x[3] == "trigger", SEVERITY.get(x[1]["level"], 0), x[0]), reverse=True)
        dropped_by_cap = len(selected) - max_logs
        selected = ranked[:max_logs]
    selected.sort(key=lambda x: x[0])

    return {
        "asset_id": asset_id,
        "window_seconds": window_s,
        "start": start.isoformat(),
        "end": end.isoformat(),
        "trigger_log_id": trigger_id,
        "total_in_window": len(in_window),
        "selected_count": len(selected),
        "filtered_out_count": len(in_window) - len(selected),
        "criteria": [
            f"Same asset only ({asset_id}); last {window_s} s before the detection",
            "Kept every WARN / ERROR / CRITICAL log; identical repeats merged",
            f"Kept the last {INFO_PER_CATEGORY} INFO logs of each affected category"
            + (f" ({', '.join(sorted(categories)).replace('_', ' ')})" if categories else "") + " as trend context",
            "Dropped other INFO noise (presence, motion, battery, unrelated categories)"
            + (f"; capped at {max_logs} logs" if dropped_by_cap else ""),
        ],
        "logs": [{"id": r["id"], "timestamp": r["timestamp"], "level": r["level"],
                  "category": r.get("category", "machine_state"), "message": r["message"],
                  "repeat": n, "role": role} for s, r, n, role in selected],
    }
