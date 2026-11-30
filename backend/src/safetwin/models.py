"""Normal-only chronological training and ONNX inference."""
import argparse
import json
from pathlib import Path

import joblib
import numpy as np
from sklearn.ensemble import IsolationForest
from sklearn.preprocessing import StandardScaler

from safetwin.domain import ASSETS, FEATURES


def build_lstm():
    import torch
    from torch import nn

    class Autoencoder(nn.Module):
        def __init__(self):
            super().__init__()
            self.encoder1 = nn.LSTM(8, 64, batch_first=True)
            self.encoder2 = nn.LSTM(64, 32, batch_first=True)
            self.decoder1 = nn.LSTM(32, 32, batch_first=True)
            self.decoder2 = nn.LSTM(32, 64, batch_first=True)
            self.output = nn.Linear(64, 8)

        def forward(self, x):
            encoded, _ = self.encoder1(x)
            _, (hidden, _) = self.encoder2(encoded)
            repeated = hidden[-1].unsqueeze(1).repeat(1, x.shape[1], 1)
            decoded, _ = self.decoder1(repeated)
            decoded, _ = self.decoder2(decoded)
            return self.output(decoded)

    return Autoencoder()


def windows(data):
    if len(data) < 60:
        raise ValueError("Each chronological split needs at least 60 rows")
    return np.stack([data[i:i+60] for i in range(len(data)-59)]).astype(np.float32)


def train(asset, normal, folder, epochs=8):
    import torch
    torch.set_num_threads(2)
    torch.manual_seed(42)
    if normal.ndim != 2 or normal.shape[1] != 8 or not np.isfinite(normal).all():
        raise ValueError("Expected finite normal samples with eight ordered features")
    n = len(normal)
    a, b = n * 70 // 100, n * 85 // 100
    scaler = StandardScaler().fit(normal[:a])
    train_x, valid_x, test_x = [windows(scaler.transform(split)) for split in (normal[:a], normal[a:b], normal[b:])]
    model = build_lstm()
    optimizer = torch.optim.Adam(model.parameters(), lr=.001)
    tensor = torch.from_numpy(train_x)
    model.train()
    for _ in range(epochs):
        # Preserve chronology; no leakage from validation/test into training.
        for batch in tensor.split(64):
            optimizer.zero_grad()
            loss = ((model(batch) - batch) ** 2).mean()
            loss.backward()
            optimizer.step()
    model.eval()
    with torch.no_grad():
        reconstructed = model(torch.from_numpy(valid_x)).numpy()
        scores = ((reconstructed - valid_x) ** 2).mean(axis=(1, 2))
        threshold = max(float(np.percentile(scores, 99)), 1e-9)
        test_scores = ((model(torch.from_numpy(test_x)).numpy() - test_x) ** 2).mean(axis=(1, 2))
    baseline = IsolationForest(n_estimators=100, random_state=42, contamination="auto").fit(train_x.mean(axis=1))
    baseline_threshold = float(np.percentile(-baseline.score_samples(valid_x.mean(axis=1)), 99))
    folder = Path(folder) / asset
    folder.mkdir(parents=True, exist_ok=True)
    joblib.dump(scaler, folder / "scaler.joblib")
    joblib.dump(baseline, folder / "isolation_forest.joblib")
    torch.save(model.state_dict(), folder / "lstm.pt")
    dummy = torch.from_numpy(valid_x[:1])
    torch.onnx.export(model, dummy, str(folder / "lstm.onnx"), input_names=["window"], output_names=["reconstruction"],
                      opset_version=17, dynamo=False)
    import onnxruntime as ort
    session = ort.InferenceSession(str(folder / "lstm.onnx"), providers=["CPUExecutionProvider"])
    actual = session.run(None, {"window": valid_x[:1]})[0]
    np.testing.assert_allclose(actual, reconstructed[:1], rtol=1e-3, atol=1e-4)
    from skl2onnx import to_onnx
    baseline_onnx = to_onnx(baseline, train_x.mean(axis=1)[:1], target_opset={"": 17, "ai.onnx.ml": 3})
    (folder / "isolation_forest.onnx").write_bytes(baseline_onnx.SerializeToString())
    metadata = {"version": "lstm-ae-1", "asset": asset, "features": FEATURES, "threshold": threshold,
                "baseline_threshold": baseline_threshold, "normal_vibration": float(normal[:a, 1].mean()),
                "split_rows": [a, b-a, n-b], "normal_only": True, "epochs": epochs,
                "test_normal_alarm_fraction": float((test_scores > threshold).mean()), "onnx_parity": True}
    (folder / "metadata.json").write_text(json.dumps(metadata, indent=2), encoding="utf-8")
    return metadata


class Scorer:
    version = "lstm-ae-1"

    def __init__(self, folder):
        self.models = {}
        for asset in ASSETS:
            path = Path(folder) / asset
            if not (path / "metadata.json").exists():
                continue
            import onnxruntime as ort
            metadata = json.loads((path / "metadata.json").read_text())
            if metadata["features"] != FEATURES:
                raise ValueError("Model feature order mismatch")
            self.models[asset] = (metadata, joblib.load(path / "scaler.joblib"),
                                  ort.InferenceSession(str(path / "lstm.onnx"), providers=["CPUExecutionProvider"]),
                                  joblib.load(path / "isolation_forest.joblib"))

    def available(self, asset):
        return asset in self.models

    def normal_vibration(self, asset):
        return self.models[asset][0]["normal_vibration"] if asset in self.models else 1.0

    def score(self, asset, window):
        metadata, scaler, session, _ = self.models[asset]
        normalized = scaler.transform(window).astype(np.float32)[None, :, :]
        reconstruction = session.run(None, {"window": normalized})[0]
        errors = ((normalized - reconstruction) ** 2).mean(axis=(0, 1))
        return float(errors.mean()), metadata["threshold"], [FEATURES[i] for i in np.argsort(errors)[::-1][:3]]

    def baseline_score(self, asset, window):
        metadata, scaler, _, baseline = self.models[asset]
        return {"score": float(-baseline.score_samples(scaler.transform(window).mean(axis=0)[None, :])[0]),
                "threshold": metadata["baseline_threshold"]}


def normal_samples(count=2400, seed=42):
    rng = np.random.default_rng(seed)
    center = np.array([45, 1, 1.8, 1.4, 12, 24, 45, 21])
    scale = np.array([1.5, .05, .1, .05, .08, .3, 1, 1.5])
    values = center + rng.normal(size=(count, 8)) * scale
    values[:, 7] = values[:, 0] - values[:, 5]
    return values


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--demo-normal", action="store_true", help="Train on synthetic NORMAL data only")
    parser.add_argument("--csv", type=Path, help="Factory normal-only CSV, eight feature columns in documented order")
    parser.add_argument("--asset", choices=ASSETS)
    parser.add_argument("--output", default="artifacts")
    parser.add_argument("--epochs", type=int, default=8)
    args = parser.parse_args()
    if not args.demo_normal and not (args.csv and args.asset):
        parser.error("Select --demo-normal or --csv and --asset; never mix fault data into normal training")
    for index, asset in enumerate([args.asset] if args.asset else ASSETS):
        data = np.loadtxt(args.csv, delimiter=",", skiprows=1) if args.csv else normal_samples(seed=42+index)
        print(json.dumps(train(asset, data, args.output, args.epochs)))


if __name__ == "__main__":
    main()
