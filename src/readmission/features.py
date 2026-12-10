"""Feature engineering shared by training, batch scoring, and the online API.

Keeping one implementation here guarantees training/serving parity: the FastAPI service and the SageMaker
training job call exactly the same functions.

Dataset: UCI "Diabetes 130-US Hospitals for Years 1999-2008" (public, de-identified).
Target:  readmitted within 30 days ("<30") -> 1, otherwise 0.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

TARGET = "readmitted_30d"
GROUP = "patient_nbr"  # split by patient so the same person never appears in train and test

# Discharge dispositions where a readmission is impossible or meaningless (expired / hospice).
EXCLUDED_DISCHARGE_IDS = {11, 13, 14, 19, 20, 21}

MEDICATIONS = [
    "metformin", "repaglinide", "nateglinide", "chlorpropamide", "glimepiride", "acetohexamide", "glipizide",
    "glyburide", "tolbutamide", "pioglitazone", "rosiglitazone", "acarbose", "miglitol", "troglitazone",
    "tolazamide", "examide", "citoglipton", "insulin", "glyburide-metformin", "glipizide-metformin",
    "glimepiride-pioglitazone", "metformin-rosiglitazone", "metformin-pioglitazone",
]

NUMERIC = [
    "age_years", "time_in_hospital", "num_lab_procedures", "num_procedures", "num_medications",
    "number_outpatient", "number_emergency", "number_inpatient", "number_diagnoses",
    "total_prior_visits", "n_meds_changed", "n_meds_active",
]
CATEGORICAL = [
    "race", "gender", "admission_type_id", "discharge_disposition_id", "admission_source_id",
    "medical_specialty", "diag_1_group", "diag_2_group", "diag_3_group", "max_glu_serum", "A1Cresult",
    "insulin", "metformin", "change", "diabetesMed",
]
FEATURES = NUMERIC + CATEGORICAL

# Raw columns the online API must receive (everything engineer_features reads).
RAW_INPUT_COLUMNS = sorted(set(
    ["race", "gender", "age", "admission_type_id", "discharge_disposition_id", "admission_source_id",
     "time_in_hospital", "medical_specialty", "num_lab_procedures", "num_procedures", "num_medications",
     "number_outpatient", "number_emergency", "number_inpatient", "diag_1", "diag_2", "diag_3",
     "number_diagnoses", "max_glu_serum", "A1Cresult", "change", "diabetesMed"] + MEDICATIONS
))


def icd9_group(code) -> str:
    """Map an ICD-9 diagnosis code to a broad clinical group (standard grouping for this dataset)."""
    if code is None or (isinstance(code, float) and np.isnan(code)):
        return "Missing"
    s = str(code).strip()
    if s in ("", "?"):
        return "Missing"
    if s[0] in ("V", "E"):
        return "External/Supplementary"
    try:
        v = float(s)
    except ValueError:
        return "Other"
    if 250 <= v < 251:
        return "Diabetes"
    if 390 <= v <= 459 or v == 785:
        return "Circulatory"
    if 460 <= v <= 519 or v == 786:
        return "Respiratory"
    if 520 <= v <= 579 or v == 787:
        return "Digestive"
    if 800 <= v <= 999:
        return "Injury"
    if 710 <= v <= 739:
        return "Musculoskeletal"
    if 580 <= v <= 629 or v == 788:
        return "Genitourinary"
    if 140 <= v <= 239:
        return "Neoplasms"
    return "Other"


def _age_to_years(age) -> float:
    """'[70-80)' -> 75.0 (bucket midpoint)."""
    s = str(age).strip("[)")
    try:
        lo, hi = s.split("-")
        return (float(lo) + float(hi)) / 2.0
    except ValueError:
        return np.nan


def clean_raw(df: pd.DataFrame) -> pd.DataFrame:
    """Training-time cleaning: drop impossible-readmission encounters and build the target."""
    out = df.copy()
    out = out[~out["discharge_disposition_id"].astype(int).isin(EXCLUDED_DISCHARGE_IDS)]
    out = out[out["gender"] != "Unknown/Invalid"]
    out[TARGET] = (out["readmitted"] == "<30").astype(int)
    return out.reset_index(drop=True)


def engineer_features(df: pd.DataFrame) -> pd.DataFrame:
    """Turn raw encounter columns into model features. Used identically in training and serving."""
    out = pd.DataFrame(index=df.index)
    out["age_years"] = df["age"].map(_age_to_years)
    for c in ["time_in_hospital", "num_lab_procedures", "num_procedures", "num_medications",
              "number_outpatient", "number_emergency", "number_inpatient", "number_diagnoses"]:
        out[c] = pd.to_numeric(df[c], errors="coerce")
    out["total_prior_visits"] = out["number_outpatient"] + out["number_emergency"] + out["number_inpatient"]

    meds = df[MEDICATIONS].astype(str)
    out["n_meds_changed"] = meds.isin(["Up", "Down"]).sum(axis=1)
    out["n_meds_active"] = (meds != "No").sum(axis=1)

    for c in ["race", "gender", "medical_specialty", "max_glu_serum", "A1Cresult", "insulin", "metformin",
              "change", "diabetesMed"]:
        out[c] = df[c].astype(str).replace({"?": "Missing", "nan": "Missing", "None": "Missing"})
    for c in ["admission_type_id", "discharge_disposition_id", "admission_source_id"]:
        out[c] = df[c].astype(str)
    for i in (1, 2, 3):
        out[f"diag_{i}_group"] = df[f"diag_{i}"].map(icd9_group)
    return out[FEATURES]
