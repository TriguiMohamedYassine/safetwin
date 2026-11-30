import joblib
import numpy as np

from safetwin.models import Scorer, normal_samples, train


def test_training_chronological_scaler_and_onnx_export(tmp_path):
    normal = normal_samples(720)
    metadata = train("MOTOR_001", normal, tmp_path, epochs=1)
    assert metadata["split_rows"] == [504, 108, 108]
    assert metadata["normal_only"] and metadata["onnx_parity"]
    scaler = joblib.load(tmp_path / "MOTOR_001" / "scaler.joblib")
    np.testing.assert_allclose(scaler.mean_, normal[:504].mean(axis=0))
    scorer = Scorer(tmp_path)
    score, threshold, features = scorer.score("MOTOR_001", normal[-60:].astype(np.float32))
    assert np.isfinite(score) and threshold > 0 and len(features) == 3
    assert (tmp_path / "MOTOR_001" / "isolation_forest.onnx").exists()
    assert scorer.baseline_score("MOTOR_001", normal[-60:])["threshold"] > 0
