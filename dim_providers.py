"""
dim_providers.py
-----------------
Builds dim_providers by joining Epic Clarity provider master with
encounter-level utilization aggregates.

Sources
-------
  staging/extracted/epic_clarity/provider_master.csv   (provider attributes)
  staging/extracted/epic_clarity/appointments.csv      (for utilization calc)

Target : dim_providers

Columns produced
----------------
provider_id          | e.g. "PROV-001"
provider_name        | e.g. "Dr. Nguyen"
department           | e.g. "Primary care"
specialty            | e.g. "Internal Medicine"
utilization_fall     | % of capacity used in Fall term (0–100)
utilization_spring   | % of capacity used in Spring term (0–100)
utilization_summer   | % of capacity used in Summer term (0–100)

Utilization formula
-------------------
  utilization = (completed_encounters / term_capacity) * 100
  term_capacity: full_term=200 slots, summer=120 slots  (from config)
"""

from pathlib import Path

import pandas as pd
import yaml

from src.utils.audit_logger import AuditLogger, get_logger
from src.utils.data_quality import run_all_checks

_ROOT = Path(__file__).resolve().parents[2]
with open(_ROOT / "config" / "pipeline_config.yaml") as f:
    CFG = yaml.safe_load(f)

EXT_DIR = _ROOT / CFG["paths"]["staging_extracted"] / "epic_clarity"
log = get_logger("transform.dim_providers")

CAPACITY = CFG["mock_data"]["provider_capacity"]
TERMS = CFG["mock_data"]["terms"]
TERM_NAMES = [t["name"] for t in TERMS]


def _term_label(term_name: str) -> str:
    """Map term name to column suffix (fall / spring / summer)."""
    lower = term_name.lower()
    if "fall" in lower:
        return "fall"
    if "spring" in lower:
        return "spring"
    return "summer"


def build(run_id: str) -> pd.DataFrame:
    with AuditLogger(run_id, "transform", "epic_clarity", "dim_providers") as audit:
        providers = pd.read_csv(EXT_DIR / "provider_master.csv")
        appointments = pd.read_csv(EXT_DIR / "appointments.csv")
        audit.rows_read = len(providers)

        # --- Utilization aggregation ---
        completed = appointments[appointments["appointment_status"] == "Completed"].copy()
        completed["term_label"] = completed["term"].apply(_term_label)

        utilization = (
            completed.groupby(["provider_id", "term_label"])
            .size()
            .reset_index(name="encounter_count")
        )

        # Build provider dimension
        df = providers[["provider_id", "provider_name", "department_name", "specialty"]].copy()
        df = df.rename(columns={"department_name": "department"})

        for label, cap_key in [("fall", "full_term"), ("spring", "full_term"), ("summer", "summer_term")]:
            capacity = CAPACITY[cap_key]
            subset = utilization[utilization["term_label"] == label][["provider_id", "encounter_count"]]
            df = df.merge(subset, on="provider_id", how="left")
            df[f"utilization_{label}"] = (
                (df["encounter_count"].fillna(0) / capacity * 100)
                .round(0)
                .astype(int)
                .clip(0, 100)
            )
            df = df.drop(columns=["encounter_count"])

        run_all_checks(
            run_id, "dim_providers", df,
            primary_key="provider_id",
            numeric_ranges={
                "utilization_fall": (0, 100),
                "utilization_spring": (0, 100),
                "utilization_summer": (0, 100),
            },
        )

        audit.rows_written = len(df)
        audit.rows_rejected = 0

    return df
