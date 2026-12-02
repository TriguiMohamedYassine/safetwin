"""Independent alert-only monitor. No provider, queue, plan or scheduler access."""
from collections import OrderedDict
from datetime import datetime, timedelta

from safetwin.domain import uid


class ProactiveMonitor:
    def __init__(self, window_s=300):
        self.window_s = window_s
        self.alerts = OrderedDict()

    def observe(self, asset, prediction):
        changed = []
        if prediction.status in {"WARNING", "ANOMALY"} and not prediction.rule_triggered:
            key = f"{asset}:{int(prediction.timestamp.timestamp()) // self.window_s}"
            item = self.alerts.get(key)
            priority = "P1" if prediction.status == "ANOMALY" else "P2"
            if item is None:
                item = {"id": uid(), "dedup_key": key, "asset_id": asset,
                        "timestamp": prediction.timestamp.isoformat(), "kind": "PROACTIVE",
                        "priority": priority, "status": "ACTIVE", "model_status": prediction.status,
                        "message": ("Early warning: " + ", ".join(f.replace("_", " ") for f in prediction.top_features[:3])
                                    + " drifting from normal; an incident may follow") if prediction.top_features
                                   else "Early warning: model deviation detected; an incident may follow",
                        "creates_tasks": False}
                self.alerts[key] = item
                changed.append(item)
            elif priority < item["priority"] or item["status"] != "ACTIVE":
                item.update(priority=min(priority, item["priority"]), status="ACTIVE", model_status=prediction.status)
                changed.append(item)
            item.update(anomaly_score=prediction.anomaly_score, threshold=prediction.threshold,
                        top_features=prediction.top_features, last_seen=prediction.timestamp.isoformat())
            if len(self.alerts) > 300:
                self.alerts.popitem(last=False)
        elif prediction.status == "NORMAL" or prediction.rule_triggered:
            status = "CLEARED" if prediction.status == "NORMAL" else "SAFETY_INCIDENT"
            for item in self.alerts.values():
                if item["asset_id"] == asset and item["status"] == "ACTIVE":
                    item.update(status=status, last_seen=prediction.timestamp.isoformat())
                    changed.append(item)
        return changed

    def confirm(self, asset, incident_id, timestamp, lookback_s=1800):
        """Link earlier warnings on this asset to the incident they predicted (lead time in seconds)."""
        changed = []
        for item in self.alerts.values():
            if item["asset_id"] != asset or item.get("incident_id") or item["status"] == "HISTORICAL":
                continue
            seen = datetime.fromisoformat(item["timestamp"])
            lead = (timestamp - seen).total_seconds()
            if 0 <= lead <= lookback_s:
                item.update(outcome="INCIDENT_CONFIRMED", incident_id=incident_id, lead_seconds=round(lead))
                changed.append(item)
        return changed

    def snapshot(self):
        return list(reversed(self.alerts.values()))
