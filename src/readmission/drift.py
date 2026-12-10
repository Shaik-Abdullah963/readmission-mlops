"""Data-drift check: Population Stability Index (PSI) per numeric feature, reference vs. current batch.

PSI < 0.1 stable, 0.1-0.25 moderate shift, > 0.25 significant shift (common rule of thumb). Any feature above
--threshold flags drift, which a scheduled job can use to trigger retraining. Emits a CloudWatch-friendly JSON.

    python -m readmission.drift --reference data/processed/train --current data/processed/test
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from readmission.features import NUMERIC, engineer_features


def psi(ref: np.ndarray, cur: np.ndarray, bins: int = 10) -> float:
    ref, cur = ref[~np.isnan(ref)], cur[~np.isnan(cur)]
    edges = np.unique(np.quantile(ref, np.linspace(0, 1, bins + 1)))
    if len(edges) < 3:  # near-constant feature
        return 0.0
    edges[0], edges[-1] = -np.inf, np.inf
    r = np.histogram(ref, edges)[0] / len(ref)
    c = np.histogram(cur, edges)[0] / len(cur)
    r, c = np.clip(r, 1e-6, None), np.clip(c, 1e-6, None)
    return float(np.sum((c - r) * np.log(c / r)))


def drift_report(reference: pd.DataFrame, current: pd.DataFrame, threshold: float = 0.25) -> dict:
    fr, fc = engineer_features(reference), engineer_features(current)
    scores = {c: round(psi(fr[c].to_numpy(float), fc[c].to_numpy(float)), 4) for c in NUMERIC}
    drifted = sorted(c for c, v in scores.items() if v > threshold)
    return {"psi": scores, "threshold": threshold, "drifted_features": drifted, "drift_detected": bool(drifted)}


def _read(path: str) -> pd.DataFrame:
    return pd.concat([pd.read_csv(f, low_memory=False) for f in sorted(Path(path).glob("*.csv"))])


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("--reference", required=True)
    p.add_argument("--current", required=True)
    p.add_argument("--threshold", type=float, default=0.25)
    a = p.parse_args(argv)
    print(json.dumps(drift_report(_read(a.reference), _read(a.current), a.threshold), indent=2))


if __name__ == "__main__":
    main()
