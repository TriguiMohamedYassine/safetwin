"""Per-incident report, sortable by criticality."""
from datetime import datetime, timedelta

SEVERITY_RANK = {"CRITICAL": 0, "HIGH": 1, "NORMAL": 2, "LOW": 3}
PIPELINE = ["Detector", "Analyzer", "Remediation", "Policy", "Planner"]
PRECURSOR_LOOKBACK = timedelta(minutes=30)


def severity_for(incident) -> str:
    """P0 -> CRITICAL, P1 -> HIGH, P2 -> NORMAL, P2 sensor/communication checks -> LOW."""
    priority = incident["priority"]
    if priority == "P0":
        return "CRITICAL"
    if priority == "P1":
        return "HIGH"
    return "LOW" if incident.get("sensor_check") else "NORMAL"


def _time(value) -> datetime:
    return datetime.fromisoformat(str(value).replace("Z", "+00:00"))


def _precursor(incident, proactive_alerts):
    detected = _time(incident["timestamp"])
    earlier = [a for a in proactive_alerts if a["asset_id"] == incident["asset_id"]
               and detected - PRECURSOR_LOOKBACK <= _time(a["timestamp"]) <= detected]
    if not earlier:
        return None
    linked = [a for a in earlier if a.get("incident_id") == incident["id"]]
    first = min(linked or earlier, key=lambda a: a["timestamp"])
    return {"alert_id": first["id"], "detected_at": first["timestamp"], "priority": first["priority"],
            "lead_seconds": round((detected - _time(first["timestamp"])).total_seconds()),
            "message": first["message"], "top_features": first.get("top_features", [])}


def build_report(incident, tasks, steps, proactive_alerts, generated_at):
    own = sorted((t for t in tasks if t["incident_id"] == incident["id"] and t["status"] != "SUPERSEDED"),
                 key=lambda t: (t.get("start") or "", t["title"]))
    titles = {t["id"]: t["title"] for t in own}
    # steps arrive newest-first; reversing gives arrival order even when timestamps tie
    chronological = [s for s in reversed(steps) if s["incident_id"] == incident["id"] and s["role"] in PIPELINE]
    stages = {}
    for step in chronological:
        stages[step["role"]] = step["status"]
    window = incident.get("log_window")
    trigger = None
    if window and window.get("trigger_log_id"):
        trigger = next((l for l in window["logs"] if l["id"] == window["trigger_log_id"]), None)
    analysis = incident.get("analysis")
    return {
        "id": incident["id"], "incident_id": incident["id"], "asset_id": incident["asset_id"],
        "severity": severity_for(incident), "priority": incident["priority"], "status": incident["status"],
        "detected_at": incident["timestamp"], "title": incident["summary"],
        "rules": incident.get("rules", []), "provider": incident.get("generated_by"),
        "trigger": trigger and {"log_id": trigger["id"], "level": trigger["level"], "message": trigger["message"]},
        "proactive": _precursor(incident, proactive_alerts),
        "log_window": window,
        "rca": analysis and {"probable_cause": analysis["probable_cause"], "confidence": analysis["confidence"],
                             "evidence_ids": analysis["evidence_ids"]},
        "remediation": [{"title": t["title"], "action": t["action"], "required_skill": t["required_skill"],
                         "duration_min": t["duration_min"], "work_area": t.get("work_area", "asset"),
                         "depends_on": [titles.get(d, d) for d in t["dependencies"]],
                         "safety": t["safety_precautions"]} for t in own],
        "policy": incident.get("policy") and {"passed": incident["policy"]["passed"],
                                              "violated_rule_ids": incident["policy"].get("violated_rule_ids", [])},
        "twin": incident.get("twin") and {
            "passed": incident["twin"]["passed"], "reasons": incident["twin"].get("reasons", []),
            "model": incident["twin"].get("model"), "checks": incident["twin"].get("checks", []),
            "diagnosis": incident["twin"].get("diagnosis"), "after_restart": incident["twin"].get("after_restart"),
            "wait_outcome": incident["twin"].get("wait_outcome"), "calibration": incident["twin"].get("calibration"),
            "apply_loss_units": (incident["twin"].get("apply_plan") or {}).get("production_loss_units"),
            "wait_loss_units": (incident["twin"].get("wait") or {}).get("production_loss_units"),
            "apply_downtime_min": (incident["twin"].get("apply_plan") or {}).get("downtime_min"),
            "wait_downtime_min": (incident["twin"].get("wait") or {}).get("downtime_min")},
        "schedule": [{"title": t["title"], "technician_id": t.get("technician_id"), "start": t.get("start"),
                      "end": t.get("end"), "status": t["status"]} for t in own],
        "deadline_minutes": (incident.get("plan") or {}).get("deadline_minutes"),
        "pipeline": [{"role": s["role"], "status": s["status"], "timestamp": s["timestamp"]} for s in chronological],
        "stages": {role: stages.get(role, "WAITING") for role in PIPELINE},
        "failure_reasons": incident.get("failure_reasons", []),
        "generated_at": generated_at,
    }


def sort_reports(reports):
    """Most critical first; within a level, newest first."""
    reports.sort(key=lambda r: r["detected_at"], reverse=True)
    reports.sort(key=lambda r: SEVERITY_RANK[r["severity"]])
    return reports
