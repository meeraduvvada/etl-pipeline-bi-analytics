"""
fact_survey.py
---------------
Builds fact_survey from Qualtrics survey response export,
enriched with patient demographics from PeopleSoft.

Sources
-------
  qualtrics/survey_responses.csv        Raw Qualtrics export
  peoplesoft/student_demographics.csv   Patient attributes (student_level lookup)

Target columns
--------------
survey_id                  | e.g. "SRV-00001"
visit_type                 | e.g. "Primary care"
student_level              | Undergraduate | Graduate  (from PeopleSoft)
term                       | e.g. "Fall 2023"
academic_year              | e.g. "AY 2023-24"
q1_overall_satisfaction    | 1–5
q2_provider_communication  | 1–5
q3_wait_time_satisfaction  | 1–5
q4_staff_friendliness      | 1–5
q5_recommend               | 1–5
nps_score                  | Proxy NPS: Q5*15 if Q5>=4 else 0
avg_score                  | Mean of Q1–Q4, rounded to 1 decimal

NPS proxy logic
---------------
  q5=5 → 75   (high promoter signal)
  q5=4 → 60   (moderate promoter)
  q5<=3 → 0   (detractor / passive — penalized to 0 in this proxy)
"""

from pathlib import Path

import pandas as pd
import yaml

from src.utils.audit_logger import AuditLogger, get_logger
from src.utils.data_quality import run_all_checks

_ROOT = Path(__file__).resolve().parents[2]
with open(_ROOT / "config" / "pipeline_config.yaml") as f:
    CFG = yaml.safe_load(f)

EXT_QUALTRICS = _ROOT / CFG["paths"]["staging_extracted"] / "qualtrics"
EXT_PS = _ROOT / CFG["paths"]["staging_extracted"] / "peoplesoft"
log = get_logger("transform.fact_survey")

Q_COLS = [
    "q1_overall_satisfaction",
    "q2_provider_communication",
    "q3_wait_time_satisfaction",
    "q4_staff_friendliness",
]


def _nps_score(q5: pd.Series) -> pd.Series:
    return (q5 * 15).where(q5 >= 4, other=0).astype(int)


def build(run_id: str) -> pd.DataFrame:
    with AuditLogger(run_id, "transform", "qualtrics+peoplesoft", "fact_survey") as audit:
        surveys = pd.read_csv(EXT_QUALTRICS / "survey_responses.csv")
        demographics = pd.read_csv(EXT_PS / "student_demographics.csv")
        audit.rows_read = len(surveys)

        df = surveys.copy()

        # Join student_level from PeopleSoft (override Qualtrics-supplied value)
        df = df.merge(
            demographics[["patient_id", "student_level"]],
            on="patient_id",
            how="left",
        )
        # Use PeopleSoft value; fall back to Qualtrics-captured value if no match
        if "student_level_y" in df.columns:
            df["student_level"] = df["student_level_y"].fillna(
                df.get("student_level_x", "Unknown")
            )
            df = df.drop(columns=["student_level_x", "student_level_y"], errors="ignore")
        df["student_level"] = df["student_level"].fillna("Unknown")

        # Computed metrics
        df["nps_score"] = _nps_score(df["q5_recommend"])
        df["avg_score"] = df[Q_COLS].mean(axis=1).round(1)

        df = df.rename(columns={"response_id": "survey_id"})

        df = df[[
            "survey_id", "visit_type", "student_level", "term", "academic_year",
            "q1_overall_satisfaction", "q2_provider_communication",
            "q3_wait_time_satisfaction", "q4_staff_friendliness",
            "q5_recommend", "nps_score", "avg_score",
        ]]

        run_all_checks(
            run_id, "fact_survey", df,
            primary_key="survey_id",
            numeric_ranges={
                "q1_overall_satisfaction": (1, 5),
                "q5_recommend": (1, 5),
                "nps_score": (0, 100),
                "avg_score": (1.0, 5.0),
            },
        )

        audit.rows_written = len(df)
        audit.rows_rejected = audit.rows_read - len(df)

    return df
