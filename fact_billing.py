"""
fact_billing.py
----------------
Builds fact_billing from Epic Resolute charges.

Sources
-------
  epic_resolute/charges.csv     Charge and payment records

Target columns
--------------
encounter_id       | FK to fact_encounters
visit_type         | Denormalized from charge record
charge_amount      | Professional fee billed
payment_received   | Amount collected
payer_type         | e.g. "Student insurance (SHIP)"
term               | Academic term
academic_year      | e.g. "AY 2023-24"

Design note: fact_billing is grain=encounter (one billing record per encounter).
In a real revenue cycle there can be multiple claim lines per encounter;
this schema summarizes to encounter level for BI simplicity.
"""

from pathlib import Path

import pandas as pd
import yaml

from src.utils.audit_logger import AuditLogger, get_logger
from src.utils.data_quality import run_all_checks

_ROOT = Path(__file__).resolve().parents[2]
with open(_ROOT / "config" / "pipeline_config.yaml") as f:
    CFG = yaml.safe_load(f)

EXT_RESOLUTE = _ROOT / CFG["paths"]["staging_extracted"] / "epic_resolute"
log = get_logger("transform.fact_billing")


def build(run_id: str) -> pd.DataFrame:
    with AuditLogger(run_id, "transform", "epic_resolute", "fact_billing") as audit:
        charges = pd.read_csv(EXT_RESOLUTE / "charges.csv")
        audit.rows_read = len(charges)

        df = charges[[
            "encounter_id", "visit_type",
            "charge_amount", "payment_amount",
            "payer_type", "term", "academic_year",
        ]].copy()

        df = df.rename(columns={"payment_amount": "payment_received"})

        # Round monetary fields to 2 decimal places
        df["charge_amount"] = df["charge_amount"].round(2)
        df["payment_received"] = df["payment_received"].round(2)

        run_all_checks(
            run_id, "fact_billing", df,
            primary_key="encounter_id",
            numeric_ranges={
                "charge_amount": (50, 2000),
                "payment_received": (0, 2000),
            },
        )

        audit.rows_written = len(df)
        audit.rows_rejected = audit.rows_read - len(df)

    return df
