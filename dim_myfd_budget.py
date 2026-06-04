"""
dim_myfd_budget.py
-------------------
Transforms PeopleSoft Finance (MyFD) budget extract into dim_myfd_budget.

Source  : staging/extracted/peoplesoft/finance_budget.csv
Target  : dim_myfd_budget  (4 departments × 3 terms = 12 rows)

Columns produced
----------------
department      | e.g. "Primary care"
term            | e.g. "Fall 2023"
budget_amount   | approved budget (integer dollars)
actual_spend    | actual expenditure (integer dollars)

This dimension is used in Power BI to show budget vs. actual spend
per department and term alongside encounter/revenue metrics.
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
log = get_logger("transform.dim_myfd_budget")


def build(run_id: str) -> pd.DataFrame:
    with AuditLogger(run_id, "transform", "peoplesoft", "dim_myfd_budget") as audit:
        src = pd.read_csv(EXT_DIR / "finance_budget.csv")
        audit.rows_read = len(src)

        df = src[["dept_name", "term_name", "budget_amount", "actual_spend"]].copy()
        df = df.rename(columns={"dept_name": "department", "term_name": "term"}) # Column name change

        # Round to nearest dollar
        df["budget_amount"] = df["budget_amount"].round(0).astype(int)
        df["actual_spend"] = df["actual_spend"].round(0).astype(int)

        df = df.sort_values(["department", "term"]).reset_index(drop=True)

        run_all_checks(
            run_id, "dim_myfd_budget", df,
            numeric_ranges={
                "budget_amount": (1000, 1_000_000),
                "actual_spend": (1000, 1_000_000),
            },
        )

        audit.rows_written = len(df)
        audit.rows_rejected = 0

    return df
