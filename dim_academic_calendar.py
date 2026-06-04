"""
dim_academic_calendar.py
-------------------------
Transforms PeopleSoft academic_calendar extract into dim_academic_calendar.

Source  : staging/extracted/peoplesoft/academic_calendar.csv
Target  : dim_academic_calendar  (3 rows — one per UW academic term)

Columns produced
----------------
term            | e.g. "Fall 2023"
term_start_date | YYYY-MM-DD
term_end_date   | YYYY-MM-DD
academic_year   | e.g. "AY 2023-24"
sort_order      | integer for chronological ordering in Power BI
"""

from pathlib import Path

import pandas as pd
import yaml

from src.utils.audit_logger import AuditLogger, get_logger
from src.utils.data_quality import run_all_checks

_ROOT = Path(__file__).resolve().parents[2]
with open(_ROOT / "config" / "pipeline_config.yaml") as f:
    CFG = yaml.safe_load(f)

EXT_DIR = _ROOT / CFG["paths"]["staging_extracted"] / "peoplesoft"
log = get_logger("transform.dim_academic_calendar")


def build(run_id: str) -> pd.DataFrame:
    with AuditLogger(run_id, "transform", "peoplesoft", "dim_academic_calendar") as audit:
        src = pd.read_csv(EXT_DIR / "academic_calendar.csv")
        audit.rows_read = len(src)

        df = src[["term_name", "term_start_date", "term_end_date",
                   "academic_year", "sort_order"]].copy()

        df = df.rename(columns={"term_name": "term"})
        df = df.sort_values("sort_order").reset_index(drop=True)

        run_all_checks(
            run_id, "dim_academic_calendar", df,
            primary_key="term",
            numeric_ranges={"sort_order": (1, 99)},
        )

        audit.rows_written = len(df)
        audit.rows_rejected = 0

    return df
