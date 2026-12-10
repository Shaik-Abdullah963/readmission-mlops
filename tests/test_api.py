"""API tests. Trains a tiny model on synthetic rows so CI never needs the real dataset or AWS."""
import importlib
import sys

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from tests.test_features import sample_record


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    from readmission import train

    d = tmp_path_factory.mktemp("data")
    rows = []
    for i in range(200):
        r = sample_record(time_in_hospital=1 + i % 10, number_inpatient=i % 4, patient_nbr=i,
                          readmitted="<30" if i % 5 == 0 else "NO")
        r["readmitted_30d"] = int(i % 5 == 0)
        rows.append(r)
    for split in ("train", "validation"):
        (d / split).mkdir()
        pd.DataFrame(rows).to_csv(d / split / f"{split}.csv", index=False)
    model_dir = d / "model"
    train.main(["--train", str(d / "train"), "--validation", str(d / "validation"), "--model-dir", str(model_dir),
                "--max-iter", "20"])

    import os
    os.environ["MODEL_PATH"] = str(model_dir / "model.joblib")
    os.environ.pop("MODEL_S3_URI", None)
    sys.modules.pop("serving.app", None)
    app_module = importlib.import_module("serving.app")
    return TestClient(app_module.app)


def test_health(client):
    r = client.get("/health")
    assert r.status_code == 200 and r.json()["status"] == "ok"


def test_predict_returns_probabilities(client):
    r = client.post("/predict", json={"records": [sample_record(), sample_record(number_inpatient=3)]})
    assert r.status_code == 200
    preds = r.json()["predictions"]
    assert len(preds) == 2 and all(0.0 <= p <= 1.0 for p in preds)


def test_predict_rejects_missing_columns(client):
    rec = sample_record()
    rec.pop("diag_1")
    r = client.post("/predict", json={"records": [rec]})
    assert r.status_code == 422
    assert "diag_1" in r.json()["detail"]["missing_columns"]


def test_predict_rejects_empty(client):
    assert client.post("/predict", json={"records": []}).status_code == 422
