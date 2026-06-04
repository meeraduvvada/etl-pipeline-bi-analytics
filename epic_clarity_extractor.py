"""
epic_clarity_extractor.py
--------------------------
Extract stage for Epic Clarity.

Responsibilities
----------------
1. Read raw files from staging/raw/epic_clarity/
2. Validate schema (expected columns present)
3. Cast data types
4. Apply source-level business rules (e.g., drop test patients, enforce enums)
5. Log row counts and write validated data to staging/extracted/epic_clarity/
6. Record audit metrics via AuditLogger

In a production deployment this module would connect directly to the
Clarity SQL Server instance using pyodbc/sqlalchemy and execute the
extraction SQL queries defined in config.
"""

from datetime import datetime
from pathlib import Path

import pandas as pd
import yaml

from src.utils.audit_logger import AuditLogger, get_logger

_ROOT = Path(__file__).resolve().parents[2]
with open(_ROOT / "config" / "pipeline_config.yaml") as f:
    CFG = yaml.safe_load(f)

RAW_DIR = _ROOT / CFG["paths"]["staging_raw"] / "epic_clarity"
OUT_DIR = _ROOT / CFG["paths"]["staging_extracted"] / "epic_clarity"
OUT_DIR.mkdir(parents=True, exist_ok=True)

log = get_logger("extract.epic_clarity")

VALID_STATUSES = {"Completed", "No Show", "Cancelled"}
VALID_VISIT_TYPES = {"Primary care", "Mental health", "Urgent care"}


# ---------------------------------------------------------------------------
# Schema contracts (minimum required columns per source file)
# ---------------------------------------------------------------------------

_APPT_COLS = {
    "encounter_id", "patient_id", "provider_id", "visit_date",
    "visit_type", "appointment_status", "wait_time_mins", "followup_ordered",
    "term", "academic_year",
}
_PROV_COLS = {"provider_id", "provider_name", "department_name", "specialty", "npi"}
_FOLLOWUP_COLS = {
    "order_id", "encounter_id", "patient_id", "ordered_date",
    "followup_type", "completed_flag", "completed_date", "days_to_completion",
}


def _validate_schema(df: pd.DataFrame, required: set[str], label: str) -> None:
    missing = required - set(df.columns)
    if missing:
        raise ValueError(f"[{label}] Missing columns: {missing}")


# ---------------------------------------------------------------------------
# Extractors
# ---------------------------------------------------------------------------

def extract_appointments(run_id: str) -> pd.DataFrame:
    with AuditLogger(run_id, "extract", "epic_clarity", "appointments") as audit:
        df = pd.read_csv(RAW_DIR / "appointments.csv", parse_dates=["visit_date"])
        audit.rows_read = len(df)

        _validate_schema(df, _APPT_COLS, "appointments")

        # Type casting
        df["visit_date"] = pd.to_datetime(df["visit_date"]).dt.strftime("%Y-%m-%d")
        df["wait_time_mins"] = pd.to_numeric(df["wait_time_mins"], errors="coerce")
        df["followup_ordered"] = df["followup_ordered"].astype(str).str.upper().map(
            {"TRUE": True, "FALSE": False, "1": True, "0": False}
        )

        # Source-level filtering
        before = len(df)
        df = df[df["visit_type"].isin(VALID_VISIT_TYPES)]
        df = df[df["appointment_status"].isin(VALID_STATUSES)]
        rejected = before - len(df)

        df["extracted_at"] = datetime.utcnow().isoformat()

        audit.rows_written = len(df)
        audit.rows_rejected = rejected

    df.to_csv(OUT_DIR / "appointments.csv", index=False)
    log.info("Extracted appointments -> %s  (%d rows)", OUT_DIR / "appointments.csv", len(df))
    return df


def extract_providers(run_id: str) -> pd.DataFrame:
    with AuditLogger(run_id, "extract", "epic_clarity", "providers") as audit:
        df = pd.read_csv(RAW_DIR / "provider_master.csv")
        audit.rows_read = len(df)

        _validate_schema(df, _PROV_COLS, "provider_master")

        df = df[df["active_flag"] == "Y"].copy()
        df["extracted_at"] = datetime.utcnow().isoformat()

        audit.rows_written = len(df)
        audit.rows_rejected = audit.rows_read - len(df)

    df.to_csv(OUT_DIR / "provider_master.csv", index=False)
    return df


def extract_followups(run_id: str) -> pd.DataFrame:
    with AuditLogger(run_id, "extract", "epic_clarity", "followup_orders") as audit:
        df = pd.read_csv(RAW_DIR / "followup_orders.csv")
        audit.rows_read = len(df)

        _validate_schema(df, _FOLLOWUP_COLS, "followup_orders")

        df["completed_flag"] = df["completed_flag"].astype(str).str.upper().map(
            {"TRUE": True, "FALSE": False, "1": True, "0": False}
        )
        df["days_to_completion"] = pd.to_numeric(df["days_to_completion"], errors="coerce")
        df["extracted_at"] = datetime.utcnow().isoformat()

        audit.rows_written = len(df)
        audit.rows_rejected = 0

    df.to_csv(OUT_DIR / "followup_orders.csv", index=False)
    return df


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def run(run_id: str) -> dict[str, pd.DataFrame]:
    log.info("=== Epic Clarity Extract  run_id=%s ===", run_id)
    return {
        "appointments": extract_appointments(run_id),
        "providers": extract_providers(run_id),
        "followups": extract_followups(run_id),
    }
