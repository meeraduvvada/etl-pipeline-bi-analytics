"""
epic_resolute_extractor.py
---------------------------
Extract stage for Epic Resolute (billing / revenue cycle).

Responsibilities
----------------
1. Read raw charges from staging/raw/epic_resolute/charges.csv
2. Validate schema and data types
3. Reject records with zero or negative charge amounts
4. Write validated records to staging/extracted/epic_resolute/
5. Log audit metrics

Production note: In a live environment this module would query Resolute's
ARPB_TRANSACTIONS and CLARITY_TDL_TRAN tables via the Epic reporting API
or a read-only SQL connection.
"""

from datetime import datetime
from pathlib import Path

import pandas as pd
import yaml

from src.utils.audit_logger import AuditLogger, get_logger

_ROOT = Path(__file__).resolve().parents[2]
with open(_ROOT / "config" / "pipeline_config.yaml") as f:
    CFG = yaml.safe_load(f)

RAW_DIR = _ROOT / CFG["paths"]["staging_raw"] / "epic_resolute"
OUT_DIR = _ROOT / CFG["paths"]["staging_extracted"] / "epic_resolute"
OUT_DIR.mkdir(parents=True, exist_ok=True)

log = get_logger("extract.epic_resolute")

_REQUIRED_COLS = {
    "charge_id", "encounter_id", "patient_id", "provider_id",
    "service_date", "visit_type", "cpt_code",
    "charge_amount", "payment_amount", "payer_type", "term", "academic_year",
}

VALID_PAYER_TYPES = {
    "Student insurance (SHIP)", "Self-pay", "Medicaid", "Private insurance"
}


def extract_charges(run_id: str) -> pd.DataFrame:
    with AuditLogger(run_id, "extract", "epic_resolute", "charges") as audit:
        df = pd.read_csv(RAW_DIR / "charges.csv")
        audit.rows_read = len(df)

        missing = _REQUIRED_COLS - set(df.columns)
        if missing:
            raise ValueError(f"charges.csv missing columns: {missing}")

        # Type coercion
        for col in ["charge_amount", "payment_amount", "adjustment_amount"]:
            df[col] = pd.to_numeric(df[col], errors="coerce")

        df["service_date"] = pd.to_datetime(df["service_date"], errors="coerce").dt.strftime("%Y-%m-%d")

        # Business rules: reject zero/negative charges and unknown payers
        before = len(df)
        df = df[df["charge_amount"] > 0]
        df = df[df["payer_type"].isin(VALID_PAYER_TYPES)]
        rejected = before - len(df)

        df["extracted_at"] = datetime.utcnow().isoformat()
        audit.rows_written = len(df)
        audit.rows_rejected = rejected

    df.to_csv(OUT_DIR / "charges.csv", index=False)
    log.info("Extracted charges -> %d rows", len(df))
    return df


def run(run_id: str) -> dict[str, pd.DataFrame]:
    log.info("=== Epic Resolute Extract  run_id=%s ===", run_id)
    return {"charges": extract_charges(run_id)}
