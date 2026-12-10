"""Processing step: raw CSV -> cleaned train / validation / test splits.

Runs locally or as a SageMaker Processing job (reads /opt/ml/processing/input, writes /opt/ml/processing/output).
Splits are grouped by patient so no patient appears in more than one split (prevents leakage).

    python -m readmission.prepare --input data/raw/diabetic_data.csv --output data/processed
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

import pandas as pd
from sklearn.model_selection import GroupShuffleSplit

from readmission.features import GROUP, TARGET, clean_raw


DATA_URL = ("https://archive.ics.uci.edu/static/public/296/"
            "diabetes+130-us+hospitals+for+years+1999-2008.zip")


def load_raw(src: str) -> pd.DataFrame:
    """Read the raw CSV from a local path, or download the public UCI zip when given an http(s) URL."""
    if "://" in src:
        import io
        import urllib.parse
        import urllib.request
        import zipfile

        if urllib.parse.urlparse(src).scheme != "https":
            raise ValueError(f"only https:// data URLs are allowed, got {src!r}")
        with urllib.request.urlopen(src, timeout=120) as r:  # nosec B310
            z = zipfile.ZipFile(io.BytesIO(r.read()))
        with z.open("diabetic_data.csv") as f:
            return pd.read_csv(f, na_values=["?"], low_memory=False)
    return pd.read_csv(src, na_values=["?"], keep_default_na=True, low_memory=False)


def split(df: pd.DataFrame, seed: int = 42):
    gss = GroupShuffleSplit(n_splits=1, test_size=0.30, random_state=seed)
    train_idx, rest_idx = next(gss.split(df, groups=df[GROUP]))
    train, rest = df.iloc[train_idx], df.iloc[rest_idx]
    gss2 = GroupShuffleSplit(n_splits=1, test_size=0.50, random_state=seed)
    val_idx, test_idx = next(gss2.split(rest, groups=rest[GROUP]))
    return train, rest.iloc[val_idx], rest.iloc[test_idx]


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("--input", default=os.environ.get("PREP_INPUT", "/opt/ml/processing/input/diabetic_data.csv"))
    p.add_argument("--output", default=os.environ.get("PREP_OUTPUT", "/opt/ml/processing/output"))
    p.add_argument("--seed", type=int, default=42)
    a = p.parse_args(argv)

    raw = load_raw(a.input)
    df = clean_raw(raw)
    train, val, test = split(df, a.seed)

    out = Path(a.output)
    for name, part in (("train", train), ("validation", val), ("test", test)):
        (out / name).mkdir(parents=True, exist_ok=True)
        part.to_csv(out / name / f"{name}.csv", index=False)

    overlap = set(train[GROUP]) & (set(val[GROUP]) | set(test[GROUP]))
    stats = {
        "raw_rows": len(raw), "clean_rows": len(df),
        "train_rows": len(train), "validation_rows": len(val), "test_rows": len(test),
        "positive_rate": round(float(df[TARGET].mean()), 4),
        "patient_overlap_between_splits": len(overlap),
    }
    (out / "prepare_stats.json").write_text(json.dumps(stats, indent=2))
    print(json.dumps(stats, indent=2))


if __name__ == "__main__":
    main()
