from collections import defaultdict, deque
from dataclasses import dataclass
from datetime import datetime

import numpy as np

from safetwin.domain import FEATURES, Prediction, Telemetry


@dataclass
class Hysteresis:
    status: str = "NORMAL"
    above: int = 0
    below: int = 0

    def update(self, score, threshold, rules):
        danger = any(rule in {"TEMP_DANGER", "CURRENT_DANGER"} for rule in rules)
        warning = bool(rules)
        over = score is not None and threshold is not None and score > threshold
        self.above = self.above + 1 if over else 0
        severe = danger or (over and (self.above >= 15 or score > 2 * threshold))
        if severe:
            self.status = "ANOMALY"
            self.below = 0
        elif warning or self.above >= 5:
            if self.status != "ANOMALY":
                self.status = "WARNING"
            self.below = 0
        elif not over:
            self.below += 1
            limit = 60 if self.status == "ANOMALY" else 30
            if self.below >= limit:
                self.status = "NORMAL"
        else:
            self.below = 0
        return self.status


class Detector:
    def __init__(self, scorer=None):
        self.scorer = scorer
        self.samples = defaultdict(lambda: deque(maxlen=180))
        self.states = defaultdict(Hysteresis)
        self.last_evaluated = {}

    def window(self, asset: str, end: int):
        samples = {int(s.timestamp.timestamp()): s for s in self.samples[asset]}
        rows, fills = [], 0
        for second in range(end - 59, end + 1):
            sample = samples.get(second)
            if sample is None:
                sample = next((samples[t] for t in range(second - 1, second - 4, -1) if t in samples), None)
                if sample is None:
                    return None, "GAP_OR_INSUFFICIENT"
                fills += 1
            rows.append([getattr(sample, feature) for feature in FEATURES])
        return np.asarray(rows, dtype=np.float32), "FORWARD_FILLED" if fills else "GOOD"

    def ingest(self, sample: Telemetry):
        items = self.samples[sample.asset_id]
        if items and sample.timestamp <= items[-1].timestamp:
            return None  # QoS redelivery or out-of-order sample cannot advance counters.
        items.append(sample)
        return self.evaluate(sample.asset_id, sample.timestamp)

    def evaluate(self, asset: str, timestamp: datetime):
        samples = self.samples[asset]
        end = int(timestamp.timestamp())
        if self.last_evaluated.get(asset) == end:
            return None
        self.last_evaluated[asset] = end
        if not samples or (timestamp - samples[-1].timestamp).total_seconds() > 30:
            self.states[asset] = Hysteresis()
            return self.result(timestamp, "UNKNOWN", None, None, [], [], "SILENT")
        latest = samples[-1]
        rules = []
        if latest.temperature > 80:
            rules.append("TEMP_DANGER")
        if latest.current > 3:
            rules.append("CURRENT_DANGER")
        normal_vibration = self.scorer.normal_vibration(asset) if self.scorer else 1.0
        if latest.vibration_rms > normal_vibration * 3:
            rules.append("VIBRATION_WARNING")
        if not 10.5 <= latest.voltage <= 13.5:
            rules.append("VOLTAGE_WARNING")
        window, quality = self.window(asset, end)
        score = threshold = None
        top = []
        if window is not None and self.scorer and self.scorer.available(asset):
            score, threshold, top = self.scorer.score(asset, window)
        elif window is not None:
            quality = "MODEL_UNAVAILABLE"
        status = self.states[asset].update(score, threshold, rules)
        if not rules and score is None:
            status = "UNKNOWN"
            # Missing data must not count toward exit or consecutive windows.
            self.states[asset] = Hysteresis()
        return self.result(timestamp, status, score, threshold, top, rules, quality)

    def result(self, timestamp, status, score, threshold, top, rules, quality):
        return Prediction(anomaly_score=score, threshold=threshold, status=status, top_features=top,
                          rule_triggered=rules, data_quality=quality,
                          model_version=getattr(self.scorer, "version", "rules-only"), timestamp=timestamp)
