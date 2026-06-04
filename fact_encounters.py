"""
fact_encounters.py
-------------------
Builds fact_encounters — the central clinical fact table.

Sources
-------
  epic_clarity/appointments.csv       Core encounter data
  peoplesoft/student_demographics.csv Patient attributes (left join on patient_id)
  peoplesoft/academic_calendar.csv    Term date ranges (for derived date fields)

Target columns
--------------
encounter_id        | Natural key from Epic Clarity
patient_id          | FK to patient (not a separate dim in this schema)
provider_id         | FK to dim_providers
visit_date          | YYYY-MM-DD
visit_type          | Primary care | Mental health | Urgent care
appointment_status  | Completed | No Show | Cancelled
wait_time_mins      | Integer minutes (null for non-completed)
followup_ordered    | Boolean
student_level       | Undergraduate | Graduate  (from PeopleSoft)
college             | e.g. College of Engineering  (from PeopleSoft)
insurance_type      | e.g. Student insurance (SHIP)  (from PeopleSoft)
term                | e.g. Fall 2023  (derived from visit_date + academic_calendar)
academic_year       | e.g. AY 2023-24
week_number         | ISO week number
day_of_week         | e.g. Monday
month_name          | e.g. September 2023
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
log = get_logger("transform.fact_encounters")


def _assign_term(visit_date: pd.Series, calendar: pd.DataFrame) -> pd.DataFrame:
    """Left-join each visit_date into its academic term via date range lookup."""
    dates = pd.to_datetime(visit_date)
    result_term = pd.Series(["Unknown"] * len(dates), index=dates.index)
    result_ay = pd.Series(["Unknown"] * len(dates), index=dates.index)

    for _, row in calendar.iterrows():
        start = pd.to_datetime(row["term_start_date"])
        end = pd.to_datetime(row["term_end_date"])
        mask = (dates >= start) & (dates <= end)
        result_term[mask] = row["term_name"]
        result_ay[mask] = row["academic_year"]

    return result_term, result_ay


def build(run_id: str) -> pd.DataFrame:
    with AuditLogger(run_id, "transform", "epic_clarity+peoplesoft", "fact_encounters") as audit:
        appointments = pd.read_csv(EXT_CLARITY / "appointments.csv")
        demographics = pd.read_csv(EXT_PS / "student_demographics.csv")
        calendar = pd.read_csv(EXT_PS / "academic_calendar.csv")
        audit.rows_read = len(appointments)

        df = appointments.copy()

        # --- Join patient demographics (left join — preserve all encounters) ---
        demo_cols = ["patient_id", "student_level", "college", "insurance_type"]
        df = df.merge(demographics[demo_cols], on="patient_id", how="left")

        # Fill unmatched patients (edge case: encounter without PeopleSoft record)
        df["student_level"] = df["student_level"].fillna("Unknown")
        df["college"] = df["college"].fillna("Unknown")
        df["insurance_type"] = df["insurance_type"].fillna("Unknown")

        # --- Derive term from visit_date (authoritative source: PeopleSoft calendar) ---
        df["visit_date"] = pd.to_datetime(df["visit_date"])
        df["term"], df["academic_year"] = _assign_term(df["visit_date"], calendar)

        # --- Date dimension fields ---
        df["week_number"] = df["visit_date"].dt.isocalendar().week.astype(int)
        df["day_of_week"] = df["visit_date"].dt.strftime("%A")
        df["month_name"] = df["visit_date"].dt.strftime("%B %Y")

        df["visit_date"] = df["visit_date"].dt.strftime("%Y-%m-%d")

        # --- Select and order final columns ---
        df = df[[
            "encounter_id", "patient_id", "provider_id", "visit_date",
            "visit_type", "appointment_status", "wait_time_mins", "followup_ordered",
            "student_level", "college", "insurance_type",
            "term", "academic_year", "week_number", "day_of_week", "month_name",
        ]]

        run_all_checks(
            run_id, "fact_encounters", df,
            primary_key="encounter_id",
            numeric_ranges={"wait_time_mins": (0, 300)},
            nullable_columns={"wait_time_mins", "actual_start_datetime"},
            referential_checks={
                "provider_id": pd.Series(
                    [p["provider_id"] for p in CFG["mock_data"]["providers"]]
                ),
            },
        )

        audit.rows_written = len(df)
        audit.rows_rejected = audit.rows_read - len(df)

    return df
