"""Evaluation step + quality gate.

Scores the held-out test split, writes evaluation.json, and reports whether the model passes the gate
(test ROC AUC >= --min-auc). Step Functions reads "passed" in a Choice state to decide whether to register the
model in the SageMaker Model Registry. Locally the exit code is 0 either way; "passed" carries the decision.

    python -m readmission.evaluate --model-dir artifacts/model --test data/processed/test --output artifacts/eval
"""
from __future__ import annotations

import argparse
import json
import os
import tarfile
import tempfile
from pathlib import Path

import joblib
import pandas as pd
from sklearn.metrics import average_precision_score, brier_score_loss, roc_auc_score

from readmission.features import TARGET, engineer_features


def _load_model(model_dir: Path):
    tar = model_dir / "model.tar.gz"  # SageMaker packages model artifacts as model.tar.gz
    if tar.exists():
        model_dir = Path(tempfile.mkdtemp())  # input mounts may be read-only; extract elsewhere
        with tarfile.open(tar) as t:
            t.extractall(model_dir, filter="data")
    return joblib.load(model_dir / "model.joblib")


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("--model-dir", default=os.environ.get("EVAL_MODEL_DIR", "/opt/ml/processing/model"))
    p.add_argument("--test", default=os.environ.get("EVAL_TEST_DIR", "/opt/ml/processing/test"))
    p.add_argument("--output", default=os.environ.get("EVAL_OUTPUT", "/opt/ml/processing/evaluation"))
    p.add_argument("--min-auc", type=float, default=float(os.environ.get("MIN_AUC", "0.65")))
    p.add_argument("--passed-file", default=None, help="optional file to write 'true'/'false' (pipeline output)")
    p.add_argument("--processed", default=None, help="directory with a test/ subfolder (overrides --test)")
    a = p.parse_args(argv)
    if a.processed:
        a.test = f"{a.processed}/test"

    model = _load_model(Path(a.model_dir))
    test = pd.concat([pd.read_csv(f, low_memory=False) for f in sorted(Path(a.test).glob("*.csv"))])
    y = test[TARGET].astype(int)
    proba = model.predict_proba(engineer_features(test))[:, 1]

    auc = float(roc_auc_score(y, proba))
    report = {
        "test_rows": int(len(test)),
        "test_roc_auc": round(auc, 4),
        "test_pr_auc": round(float(average_precision_score(y, proba)), 4),
        "test_brier": round(float(brier_score_loss(y, proba)), 4),
        "positive_rate": round(float(y.mean()), 4),
        "min_auc_gate": a.min_auc,
        "passed": auc >= a.min_auc,
    }
    out = Path(a.output)
    out.mkdir(parents=True, exist_ok=True)
    (out / "evaluation.json").write_text(json.dumps(report, indent=2))
    if a.passed_file:
        Path(a.passed_file).parent.mkdir(parents=True, exist_ok=True)
        Path(a.passed_file).write_text("true" if report["passed"] else "false")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
