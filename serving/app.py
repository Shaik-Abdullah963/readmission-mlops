"""Online prediction service (FastAPI). Runs locally, in Docker, and on Amazon ECS Fargate.

Model source, in order:
  1. MODEL_S3_URI  - s3://bucket/key/model.tar.gz of the approved model (ECS; needs boto3 + IAM task role)
  2. MODEL_PATH    - local path to model.joblib (default: /app/model/model.joblib, or artifacts/model locally)

Endpoints: GET /health, POST /predict
"""
from __future__ import annotations

import json
import logging
import os
import tarfile
import tempfile
import time
from pathlib import Path
from typing import Any

import joblib
import pandas as pd
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from readmission.features import RAW_INPUT_COLUMNS, engineer_features

# One JSON object per line, so CloudWatch Logs metric filters can read fields such as latency_ms.
logging.basicConfig(level=logging.INFO, format="%(message)s")
log = logging.getLogger("readmission-api")


def _load_model():
    s3_uri = os.environ.get("MODEL_S3_URI")
    if s3_uri:
        import boto3  # only needed in the cloud image

        bucket, key = s3_uri.removeprefix("s3://").split("/", 1)
        tmp = Path(tempfile.mkdtemp())
        boto3.client("s3").download_file(bucket, key, str(tmp / "model.tar.gz"))
        with tarfile.open(tmp / "model.tar.gz") as t:
            t.extractall(tmp, filter="data")
        model_dir = tmp
    else:
        model_dir = Path(os.environ.get("MODEL_PATH", "/app/model/model.joblib")).parent
    meta_file = model_dir / "metadata.json"
    meta = json.loads(meta_file.read_text()) if meta_file.exists() else {}
    log.info(json.dumps({"event": "model_loaded", "source": s3_uri or str(model_dir),
                         "model": meta.get("selected_model", "unknown"),
                         "model_version": meta.get("model_version", "unknown")}))
    return joblib.load(model_dir / "model.joblib"), meta


MODEL, META = _load_model()
app = FastAPI(title="Hospital Readmission Risk API", version="1.0.0")


class PredictRequest(BaseModel):
    records: list[dict[str, Any]] = Field(..., min_length=1, max_length=1000,
                                          description="Raw encounter records (same columns as the UCI dataset)")


class PredictResponse(BaseModel):
    model_version: str
    predictions: list[float]
    latency_ms: float


@app.get("/health")
def health():
    return {"status": "ok", "model": META.get("selected_model", "unknown"),
            "model_version": META.get("model_version", "unknown")}


@app.post("/predict", response_model=PredictResponse)
def predict(req: PredictRequest):
    t0 = time.perf_counter()
    df = pd.DataFrame(req.records)
    missing = [c for c in RAW_INPUT_COLUMNS if c not in df.columns]
    if missing:
        raise HTTPException(status_code=422, detail={"missing_columns": missing})
    proba = MODEL.predict_proba(engineer_features(df))[:, 1]
    latency = round((time.perf_counter() - t0) * 1000, 2)
    # Structured log line -> CloudWatch Logs metric filters (latency, volume)
    log.info(json.dumps({"event": "predict", "n": len(df), "latency_ms": latency}))
    return PredictResponse(model_version=str(META.get("model_version", "unknown")),
                           predictions=[round(float(p), 4) for p in proba], latency_ms=latency)
