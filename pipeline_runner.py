"""
pipeline_runner.py
-------------------
Main orchestrator for the UW Husky Health Center ETL pipeline.

Execution stages (in order)
----------------------------
  0. GENERATE    — Produce mock raw source files (simulates source system exports)
  1. EXTRACT     — Validate, type-cast, and write to staging/extracted/
  2. TRANSFORM   — Apply business logic; build all 7 star schema tables
  3. LOAD        — Write tables into DuckDB warehouse
  4. EXPORT      — Publish CSV + Parquet files to powerbi_exports/

Usage
-----
  python -m src.pipeline_runner              # full run
  python -m src.pipeline_runner --skip-gen   # skip mock data generation (re-use existing)

The pipeline is idempotent: re-running it produces the same outputs
(deterministic random seed in config).
"""

import argparse
import sys
import uuid
from datetime import datetime
from pathlib import Path

import yaml

# Add project root to path when running as __main__
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.utils.audit_logger import get_logger

log = get_logger("pipeline_runner")

_ROOT = Path(__file__).resolve().parents[1]
with open(_ROOT / "config" / "pipeline_config.yaml") as f:
    CFG = yaml.safe_load(f)

NUM_PATIENTS = CFG["mock_data"]["num_patients"]
PATIENT_IDS = [f"PAT-{i:05d}" for i in range(1, NUM_PATIENTS + 1)]


# ---------------------------------------------------------------------------
# Stage: Generate
# ---------------------------------------------------------------------------

def stage_generate():
    log.info("--- STAGE: GENERATE ---")
    from src.mock_data.generators import epic_clarity_generator
    from src.mock_data.generators import epic_resolute_generator
    from src.mock_data.generators import peoplesoft_generator
    from src.mock_data.generators import qualtrics_generator

    # PeopleSoft and Clarity generate independently; Resolute and Qualtrics
    # depend on the encounter list produced by Clarity.
    print("\n[1/4] Epic Clarity mock data...")
    clarity_data = epic_clarity_generator.run(PATIENT_IDS)

    print("\n[2/4] Epic Resolute mock data...")
    epic_resolute_generator.run(clarity_data["appointments"])

    print("\n[3/4] PeopleSoft mock data...")
    peoplesoft_generator.run(PATIENT_IDS)

    print("\n[4/4] Qualtrics mock data...")
    qualtrics_generator.run(clarity_data["appointments"])

    log.info("GENERATE complete.")


# ---------------------------------------------------------------------------
# Stage: Extract
# ---------------------------------------------------------------------------

def stage_extract(run_id: str) -> dict:
    log.info("--- STAGE: EXTRACT ---")
    from src.extract import epic_clarity_extractor
    from src.extract import epic_resolute_extractor
    from src.extract import peoplesoft_extractor
    from src.extract import qualtrics_extractor

    clarity = epic_clarity_extractor.run(run_id)
    resolute = epic_resolute_extractor.run(run_id)
    ps = peoplesoft_extractor.run(run_id)
    qualtrics = qualtrics_extractor.run(run_id)

    log.info("EXTRACT complete.")
    return {**clarity, **resolute, **ps, **qualtrics}


# ---------------------------------------------------------------------------
# Stage: Transform
# ---------------------------------------------------------------------------

def stage_transform(run_id: str) -> dict:
    log.info("--- STAGE: TRANSFORM ---")
    from src.transform import dim_academic_calendar
    from src.transform import dim_myfd_budget
    from src.transform import dim_providers
    from src.transform import fact_encounters
    from src.transform import fact_billing
    from src.transform import fact_followups
    from src.transform import fact_survey

    tables = {}

    print("\n  Building dim_academic_calendar...")
    tables["dim_academic_calendar"] = dim_academic_calendar.build(run_id)

    print("  Building dim_myfd_budget...")
    tables["dim_myfd_budget"] = dim_myfd_budget.build(run_id)

    print("  Building dim_providers...")
    tables["dim_providers"] = dim_providers.build(run_id)

    print("  Building fact_encounters...")
    tables["fact_encounters"] = fact_encounters.build(run_id)

    print("  Building fact_billing...")
    tables["fact_billing"] = fact_billing.build(run_id)

    print("  Building fact_followups...")
    tables["fact_followups"] = fact_followups.build(run_id)

    print("  Building fact_survey...")
    tables["fact_survey"] = fact_survey.build(run_id)

    log.info("TRANSFORM complete. Tables built: %s", list(tables.keys()))
    return tables


# ---------------------------------------------------------------------------
# Stage: Load
# ---------------------------------------------------------------------------

def stage_load(run_id: str, tables: dict):
    log.info("--- STAGE: LOAD ---")
    from src.load import warehouse_loader
    conn = warehouse_loader.run(run_id, tables)
    log.info("LOAD complete.")
    return conn


# ---------------------------------------------------------------------------
# Stage: Export
# ---------------------------------------------------------------------------

def stage_export(run_id: str, conn):
    log.info("--- STAGE: EXPORT ---")
    from src.load import export_for_powerbi
    exported = export_for_powerbi.run(run_id, conn)
    log.info("EXPORT complete.")
    return exported


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main(skip_gen: bool = False):
    run_id = f"RUN-{datetime.utcnow().strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:6].upper()}"
    start = datetime.utcnow()

    log.info("=" * 60)
    log.info("UW Husky Health Center ETL Pipeline")
    log.info("run_id  : %s", run_id)
    log.info("started : %s UTC", start.strftime("%Y-%m-%d %H:%M:%S"))
    log.info("=" * 60)

    try:
        if not skip_gen:
            stage_generate()
        else:
            log.info("Skipping GENERATE stage (--skip-gen flag).")

        stage_extract(run_id)
        tables = stage_transform(run_id)
        conn = stage_load(run_id, tables)
        exported = stage_export(run_id, conn)
        conn.close()

        elapsed = round((datetime.utcnow() - start).total_seconds(), 1)
        log.info("=" * 60)
        log.info("PIPELINE COMPLETE  run_id=%s  elapsed=%.1fs", run_id, elapsed)
        log.info("Outputs:")
        log.info("  Warehouse   : %s", _ROOT / CFG["paths"]["warehouse"])
        log.info("  Power BI    : %s", _ROOT / CFG["paths"]["powerbi_exports"])
        log.info("  Audit log   : %s", _ROOT / CFG["paths"]["logs"] / "pipeline_audit.csv")
        log.info("  DQ report   : %s", _ROOT / CFG["paths"]["logs"] / "dq_report.csv")
        log.info("=" * 60)

    except Exception as e:
        log.error("PIPELINE FAILED  run_id=%s  error=%s", run_id, e, exc_info=True)
        sys.exit(1)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="UW Husky Health Center ETL Pipeline")
    parser.add_argument(
        "--skip-gen",
        action="store_true",
        help="Skip mock data generation (use existing staging/raw files)",
    )
    args = parser.parse_args()
    main(skip_gen=args.skip_gen)
