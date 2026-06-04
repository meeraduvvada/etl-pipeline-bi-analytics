"""
peoplesoft_extractor.py
------------------------
Extract stage for PeopleSoft (UW Student Information System + Finance/MyFD).

Responsibilities
----------------
1. Read raw files for student demographics, academic calendar, and finance budget
2. Validate schemas and cast data types
3. Standardize key fields (student_level, college names)
4. Write validated records to staging/extracted/peoplesoft/

Production note: In production this module would issue queries against
PeopleSoft's PS_STDNT_ENRL, PS_PERSONAL_DATA, and UW_FIN_BUDG_ACTUALS
views via the UW Integration Hub or a read-only PeopleSoft reporting connection.
"""

from datetime import datetime
from pathlib import Path

import pandas as pd
import yaml

from src.utils.audit_logger import AuditLogger, get_logger

_ROOT = Path(__file__).resolve().parents[2]
with open(_ROOT / "config" / "pipeline_config.yaml") as f:
    CFG = yaml.safe_load(f)

RAW_DIR = _ROOT / CFG["paths"]["staging_raw"] / "peoplesoft"
OUT_DIR = _ROOT / CFG["paths"]["staging_extracted"] / "peoplesoft"
OUT_DIR.mkdir(parents=True, exist_ok=True)

log = get_logger("extract.peoplesoft")

VALID_LEVELS = {"Undergraduate", "Graduate"}
VALID_COLLEGES = set(CFG["mock_data"]["colleges"])
VALID_INSURANCE = {i["name"] for i in CFG["mock_data"]["insurance_types"]}


def extract_student_demographics(run_id: str) -> pd.DataFrame:
    with AuditLogger(run_id, "extract", "peoplesoft", "student_demographics") as audit:
        df = pd.read_csv(RAW_DIR / "student_demographics.csv")
        audit.rows_read = len(df)

        # Standardize
        df["student_level"] = df["student_level"].str.strip().str.title()
        df["college"] = df["college"].str.strip()
        df["insurance_type"] = df["insurance_type"].str.strip()

        before = len(df)
        df = df[df["student_level"].isin(VALID_LEVELS)]
        df = df[df["college"].isin(VALID_COLLEGES)]
        df = df[df["insurance_type"].isin(VALID_INSURANCE)]
        rejected = before - len(df)

        df["extracted_at"] = datetime.utcnow().isoformat()
        audit.rows_written = len(df)
        audit.rows_rejected = rejected

    df.to_csv(OUT_DIR / "student_demographics.csv", index=False)
    log.info("Extracted student_demographics -> %d rows", len(df))
    return df


def extract_academic_calendar(run_id: str) -> pd.DataFrame:
    with AuditLogger(run_id, "extract", "peoplesoft", "academic_calendar") as audit:
        df = pd.read_csv(RAW_DIR / "academic_calendar.csv")
        audit.rows_read = len(df)

        df["term_start_date"] = pd.to_datetime(df["term_start_date"]).dt.strftime("%Y-%m-%d")
        df["term_end_date"] = pd.to_datetime(df["term_end_date"]).dt.strftime("%Y-%m-%d")
        df["sort_order"] = df["sort_order"].astype(int)
        df["extracted_at"] = datetime.utcnow().isoformat()

        audit.rows_written = len(df)
        audit.rows_rejected = 0

    df.to_csv(OUT_DIR / "academic_calendar.csv", index=False)
    return df


def extract_finance_budget(run_id: str) -> pd.DataFrame:
    with AuditLogger(run_id, "extract", "peoplesoft", "finance_budget") as audit:
        df = pd.read_csv(RAW_DIR / "finance_budget.csv")
        audit.rows_read = len(df)

        for col in ["budget_amount", "actual_spend", "variance"]:
            df[col] = pd.to_numeric(df[col], errors="coerce")

        before = len(df)
        df = df[df["budget_amount"] > 0]
        rejected = before - len(df)

        df["extracted_at"] = datetime.utcnow().isoformat()
        audit.rows_written = len(df)
        audit.rows_rejected = rejected

    df.to_csv(OUT_DIR / "finance_budget.csv", index=False)
    log.info("Extracted finance_budget -> %d rows", len(df))
    return df


def run(run_id: str) -> dict[str, pd.DataFrame]:
    log.info("=== PeopleSoft Extract  run_id=%s ===", run_id)
    return {
        "demographics": extract_student_demographics(run_id),
        "calendar": extract_academic_calendar(run_id),
        "budget": extract_finance_budget(run_id),
    }
