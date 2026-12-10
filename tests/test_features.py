import pandas as pd
import pytest

from readmission.features import (FEATURES, RAW_INPUT_COLUMNS, TARGET, clean_raw, engineer_features, icd9_group)
from readmission.drift import psi

import numpy as np


@pytest.mark.parametrize("code,group", [
    ("250.83", "Diabetes"), ("428", "Circulatory"), ("786", "Respiratory"), ("V45", "External/Supplementary"),
    ("820", "Injury"), ("?", "Missing"), (None, "Missing"), ("174", "Neoplasms"), ("999", "Injury"),
])
def test_icd9_group(code, group):
    assert icd9_group(code) == group


def sample_record(**overrides):
    rec = {c: "No" for c in RAW_INPUT_COLUMNS}
    rec.update({
        "race": "Caucasian", "gender": "Female", "age": "[70-80)", "admission_type_id": 1,
        "discharge_disposition_id": 1, "admission_source_id": 7, "time_in_hospital": 4,
        "medical_specialty": "?", "num_lab_procedures": 41, "num_procedures": 1, "num_medications": 15,
        "number_outpatient": 0, "number_emergency": 1, "number_inpatient": 2, "diag_1": "428",
        "diag_2": "250.01", "diag_3": "V45", "number_diagnoses": 9, "max_glu_serum": None, "A1Cresult": ">8",
        "change": "Ch", "diabetesMed": "Yes", "insulin": "Up", "metformin": "Steady",
    })
    rec.update(overrides)
    return rec


def test_engineer_features_shape_and_values():
    X = engineer_features(pd.DataFrame([sample_record()]))
    assert list(X.columns) == FEATURES
    row = X.iloc[0]
    assert row["age_years"] == 75.0
    assert row["total_prior_visits"] == 3
    assert row["n_meds_changed"] == 1          # insulin "Up"
    assert row["n_meds_active"] == 2           # insulin + metformin
    assert row["medical_specialty"] == "Missing"
    assert row["diag_1_group"] == "Circulatory"


def test_clean_raw_excludes_hospice_and_builds_target():
    df = pd.DataFrame([
        sample_record(discharge_disposition_id=11, readmitted="<30"),   # expired -> dropped
        sample_record(readmitted="<30"),
        sample_record(readmitted=">30"),
        sample_record(readmitted="NO"),
    ])
    out = clean_raw(df)
    assert len(out) == 3
    assert out[TARGET].tolist() == [1, 0, 0]


def test_psi_detects_shift():
    rng = np.random.default_rng(0)
    ref = rng.normal(0, 1, 5000)
    assert psi(ref, rng.normal(0, 1, 5000)) < 0.1
    assert psi(ref, rng.normal(1.5, 1, 5000)) > 0.25
