"""Training step. SageMaker script-mode compatible (SKLearn framework container) and runnable locally.

SageMaker sets SM_CHANNEL_TRAIN, SM_CHANNEL_VALIDATION, SM_MODEL_DIR, SM_OUTPUT_DATA_DIR. Locally, pass paths.

Trains a logistic-regression baseline and a gradient-boosting model on the same features, selects the better one
by validation ROC AUC, and saves model.joblib + metadata.json into the model directory.

    python -m readmission.train --train data/processed/train --validation data/processed/validation \
        --model-dir artifacts/model
"""
from __future__ import annotations

import argparse
import json
import os
import tarfile
import time
from pathlib import Path

import joblib
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, roc_auc_score
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

from readmission.features import CATEGORICAL, NUMERIC, TARGET, engineer_features

MODEL_VERSION_ENV = "MODEL_VERSION"


def _read_dir(path: str) -> pd.DataFrame:
    files = sorted(Path(path).glob("*.csv"))
    if not files:
        raise FileNotFoundError(f"no CSV files in {path}")
    return pd.concat([pd.read_csv(f, low_memory=False) for f in files], ignore_index=True)


def build_candidates(seed: int, max_iter: int, learning_rate: float):
    pre_linear = ColumnTransformer([
        ("num", Pipeline([("imp", SimpleImputer(strategy="median")), ("sc", StandardScaler())]), NUMERIC),
        ("cat", OneHotEncoder(handle_unknown="infrequent_if_exist", min_frequency=20), CATEGORICAL),
    ])
    pre_tree = ColumnTransformer([
        ("num", SimpleImputer(strategy="median"), NUMERIC),
        ("cat", OneHotEncoder(handle_unknown="infrequent_if_exist", min_frequency=20, sparse_output=False),
         CATEGORICAL),
    ])
    return {
        "logistic_regression": Pipeline([
            ("pre", pre_linear),
            ("clf", LogisticRegression(max_iter=2000, class_weight="balanced")),
        ]),
        "hist_gradient_boosting": Pipeline([
            ("pre", pre_tree),
            ("clf", HistGradientBoostingClassifier(
                max_iter=max_iter, learning_rate=learning_rate, max_leaf_nodes=31, l2_regularization=1.0,
                early_stopping=True, validation_fraction=0.1, class_weight="balanced", random_state=seed)),
        ]),
    }


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("--train", default=os.environ.get("SM_CHANNEL_TRAIN", "data/processed/train"))
    p.add_argument("--validation", default=os.environ.get("SM_CHANNEL_VALIDATION", "data/processed/validation"))
    p.add_argument("--model-dir", default=os.environ.get("SM_MODEL_DIR", "artifacts/model"))
    p.add_argument("--max-iter", type=int, default=300)
    p.add_argument("--learning-rate", type=float, default=0.05)
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--processed", default=None,
                   help="directory with train/ and validation/ subfolders (overrides --train/--validation)")
    p.add_argument("--package-dir", default=None,
                   help="also write model.tar.gz here (SageMaker Training packages the model itself; "
                        "a Processing job does not)")
    a = p.parse_args(argv)
    if a.processed:
        a.train, a.validation = f"{a.processed}/train", f"{a.processed}/validation"

    train, val = _read_dir(a.train), _read_dir(a.validation)
    Xtr, ytr = engineer_features(train), train[TARGET].astype(int)
    Xva, yva = engineer_features(val), val[TARGET].astype(int)

    results, fitted = {}, {}
    for name, model in build_candidates(a.seed, a.max_iter, a.learning_rate).items():
        t0 = time.time()
        model.fit(Xtr, ytr)
        proba = model.predict_proba(Xva)[:, 1]
        results[name] = {
            "val_roc_auc": round(float(roc_auc_score(yva, proba)), 4),
            "val_pr_auc": round(float(average_precision_score(yva, proba)), 4),
            "fit_seconds": round(time.time() - t0, 1),
        }
        fitted[name] = model
        # SageMaker parses these lines with metric_definitions regexes.
        print(f"[{name}] validation:roc_auc={results[name]['val_roc_auc']} "
              f"validation:pr_auc={results[name]['val_pr_auc']}")

    best = max(results, key=lambda k: results[k]["val_roc_auc"])
    out = Path(a.model_dir)
    out.mkdir(parents=True, exist_ok=True)
    joblib.dump(fitted[best], out / "model.joblib")
    meta = {
        "selected_model": best,
        "model_version": os.environ.get(MODEL_VERSION_ENV, "local"),
        "candidates": results,
        "train_rows": len(train), "validation_rows": len(val),
        "train_positive_rate": round(float(ytr.mean()), 4),
    }
    (out / "metadata.json").write_text(json.dumps(meta, indent=2))
    if a.package_dir:
        package_dir = Path(a.package_dir)
        package_dir.mkdir(parents=True, exist_ok=True)
        with tarfile.open(package_dir / "model.tar.gz", "w:gz") as t:
            for name in ("model.joblib", "metadata.json"):
                t.add(out / name, arcname=name)
    print(json.dumps(meta, indent=2))


if __name__ == "__main__":
    main()
