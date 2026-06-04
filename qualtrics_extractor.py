"""
qualtrics_extractor.py
-----------------------
Extract stage for Qualtrics (patient satisfaction survey platform).

Responsibilities
----------------
1. Read raw survey response export from staging/raw/qualtrics/
2. Validate schema — ensure all 5 survey questions are present
3. Filter to submitted (complete) responses only
4. Enforce Likert score range (1–5) — reject out-of-range scores
5. Write to staging/extracted/qualtrics/

Production note: In production this module would call the Qualtrics
Response Export API (POST /surveys/{surveyId}/export-responses) and
poll for the export file, then parse the resulting JSON/CSV payload.
"""

from datetime import datetime
from pathlib import Path

import pandas as pd
import yaml

from src.utils.audit_logger import AuditLogger, get_logger

_ROOT = Path(__file__).resolve().parents[2]
with open(_ROOT / "config" / "pipeline_config.yaml") as f:
    CFG = yaml.safe_load(f)

RAW_DIR = _ROOT / CFG["paths"]["staging_raw"] / "qualtrics"
OUT_DIR = _ROOT / CFG["paths"]["staging_extracted"] / "qualtrics"
OUT_DIR.mkdir(parents=True, exist_ok=True)

log = get_logger("extract.qualtrics")

_QUESTION_COLS = [
    "q1_overall_satisfaction",
    "q2_provider_communication",
    "q3_wait_time_satisfaction",
    "q4_staff_friendliness",
    "q5_recommend",
]
_REQUIRED_COLS = {
    "response_id", "encounter_id", "patient_id", "survey_date",
    "visit_type", "term", "academic_year", "submitted_flag",
} | set(_QUESTION_COLS)

VALID_SCORE_RANGE = (1, 5)


def extract_survey_responses(run_id: str) -> pd.DataFrame:
    with AuditLogger(run_id, "extract", "qualtrics", "survey_responses") as audit:
        df = pd.read_csv(RAW_DIR / "survey_responses.csv")
        audit.rows_read = len(df)

        missing = _REQUIRED_COLS - set(df.columns)
        if missing:
            raise ValueError(f"survey_responses.csv missing columns: {missing}")

        # Keep only submitted responses
        df["submitted_flag"] = df["submitted_flag"].astype(str).str.upper().map(
            {"TRUE": True, "FALSE": False, "1": True, "0": False}
        )
        before = len(df)
        df = df[df["submitted_flag"] == True].copy()

        # Enforce score range 1–5 for all question columns
        lo, hi = VALID_SCORE_RANGE
        for qcol in _QUESTION_COLS:
            df[qcol] = pd.to_numeric(df[qcol], errors="coerce")
        score_mask = df[_QUESTION_COLS].apply(
            lambda col: col.between(lo, hi)
        ).all(axis=1)
        df = df[score_mask].copy()

        rejected = before - len(df)
        df["extracted_at"] = datetime.utcnow().isoformat()

        audit.rows_written = len(df)
        audit.rows_rejected = rejected

    df.to_csv(OUT_DIR / "survey_responses.csv", index=False)
    log.info("Extracted survey_responses -> %d rows", len(df))
    return df


def run(run_id: str) -> dict[str, pd.DataFrame]:
    log.info("=== Qualtrics Extract  run_id=%s ===", run_id)
    return {"surveys": extract_survey_responses(run_id)}
