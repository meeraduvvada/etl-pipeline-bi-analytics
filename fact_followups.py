"""
fact_followups.py
------------------
Builds fact_followups from Epic Clarity follow-up order records,
enriched with patient demographics from PeopleSoft.

Sources
-------
  epic_clarity/followup_orders.csv      Follow-up order data
  peoplesoft/student_demographics.csv   Patient attributes

Target columns
--------------
encounter_id           | FK to fact_encounters
patient_id             | Patient identifier
followup_ordered_date  | Date follow-up was ordered (YYYY-MM-DD)
followup_completed     | Boolean
days_to_completion     | Integer (null if not completed)
student_level          | From PeopleSoft
visit_type             | Type of follow-up
term                   | Academic term
academic_year          | e.g. "AY 2023-24"
"""

from pathlib import Path

import pandas as pd
import yaml

from src.utils.audit_logger import AuditLogger, get_logger
from src.utils.data_quality import run_all_checks

_ROOT = Path(__file__).resolve().parents[2]
with open(_ROOT / "config" / "pipeline_config.yaml") as f:
    CFG = yaml.safe_load(f)

EXT_CLARITY = _ROOT / CFG["paths"]["staging_extracted"] / "epic_clarity"
EXT_PS = _ROOT / CFG["paths"]["staging_extracted"] / "peoplesoft"
log = get_logger("transform.fact_followups")


def build(run_id: str) -> pd.DataFrame:
    with AuditLogger(run_id, "transform", "epic_clarity+peoplesoft", "fact_followups") as audit:
        followups = pd.read_csv(EXT_CLARITY / "followup_orders.csv")
        demographics = pd.read_csv(EXT_PS / "student_demographics.csv")
        audit.rows_read = len(followups)

        df = followups.copy()

        # Join patient demographics
        df = df.merge(
            demographics[["patient_id", "student_level"]],
            on="patient_id",
            how="left",
        )
        df["student_level"] = df["student_level"].fillna("Unknown")

        # Coerce types
        df["followup_completed"] = df["completed_flag"].astype(bool)
        df["days_to_completion"] = pd.to_numeric(df["days_to_completion"], errors="coerce")

        df = df.rename(columns={
            "ordered_date": "followup_ordered_date",
            "followup_type": "visit_type",
        })

        df = df[[
            "encounter_id", "patient_id", "followup_ordered_date",
            "followup_completed", "days_to_completion",
            "student_level", "visit_type", "term", "academic_year",
        ]]

        run_all_checks(
            run_id, "fact_followups", df,
            numeric_ranges={"days_to_completion": (1, 365)},
            nullable_columns={"days_to_completion"},
        )

        audit.rows_written = len(df)
        audit.rows_rejected = audit.rows_read - len(df)

    return df
