from datetime import timedelta

from safetwin.detector import Detector, Hysteresis
from safetwin.domain import now
from test_pipeline import sample


def test_hysteresis_exact_counts_and_safety_floor():
    state = Hysteresis()
    for _ in range(4): assert state.update(1.1, 1, []) == "NORMAL"
    assert state.update(1.1, 1, []) == "WARNING"
    for _ in range(9): assert state.update(1.1, 1, []) == "WARNING"
    assert state.update(1.1, 1, []) == "ANOMALY"
    for _ in range(59): assert state.update(.5, 1, []) == "ANOMALY"
    assert state.update(.5, 1, []) == "NORMAL"
    assert state.update(2.01, 1, []) == "ANOMALY"
    assert Hysteresis().update(None, None, ["TEMP_DANGER"]) == "ANOMALY"
    warning = Hysteresis()
    assert warning.update(None, None, ["VOLTAGE_WARNING"]) == "WARNING"
    for _ in range(29): assert warning.update(.1, 1, []) == "WARNING"
    assert warning.update(.1, 1, []) == "NORMAL"


def test_window_three_second_fill_four_second_gap_and_silence():
    detector = Detector()
    start = now().replace(microsecond=0)
    for second in range(60):
        if second not in {20, 21, 22}:
            detector.ingest(sample(timestamp=start + timedelta(seconds=second)))
    window, quality = detector.window("MOTOR_001", int((start + timedelta(seconds=59)).timestamp()))
    assert window.shape == (60, 8) and quality == "FORWARD_FILLED"
    detector.samples["MOTOR_001"] = type(detector.samples["MOTOR_001"])([s for s in detector.samples["MOTOR_001"] if s.timestamp != start+timedelta(seconds=23)], maxlen=180)
    assert detector.window("MOTOR_001", int((start+timedelta(seconds=59)).timestamp()))[0] is None
    result = detector.evaluate("MOTOR_001", start+timedelta(seconds=90))
    assert result.status == "UNKNOWN" and result.data_quality == "SILENT"


def test_rules_do_not_wait_for_model_and_duplicate_does_not_count():
    detector = Detector()
    value = sample(temperature=81)
    assert detector.ingest(value).status == "ANOMALY"
    assert detector.ingest(value) is None
    assert Detector().ingest(sample(current=3.1)).status == "ANOMALY"
    assert Detector().ingest(sample(voltage=10)).status == "WARNING"
    assert Detector().ingest(sample(vibration_rms=3.1)).status == "WARNING"
