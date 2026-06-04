# etl-pipeline-bi-analytics
An enterprise-grade ETL pipeline that ingests data (mock data) from four source systems at the hospital clinic, transforms it into a star schema data warehouse, and publishes Power BI-ready exports.

#Hospital clinic — End-to-End ETL Pipeline
rce systems at the University of Washington Hall Health Center, transforms it into a star schema data warehouse, and publishes Power BI-ready exports.

---

## Architecture Overview

```
SOURCE SYSTEMS                 EXTRACT              TRANSFORM              LOAD / SERVE
──────────────                 ───────              ─────────              ────────────
Epic Clarity     ──────────►  epic_clarity    ──►  fact_encounters   ──►  DuckDB
  Appointments                 _extractor           fact_followups         Warehouse
  Provider master                                   dim_providers
  Follow-up orders

Epic Resolute    ──────────►  epic_resolute   ──►  fact_billing      ──►  powerbi_exports/
  Charges / billing            _extractor           (CSV + Parquet)
  Payments

PeopleSoft SIS   ──────────►  peoplesoft      ──►  fact_encounters
  Student demographics         _extractor           fact_followups
                                                     fact_survey
PeopleSoft Finance ────────►  peoplesoft      ──►  dim_academic_cal
  MyFD budgets                 _extractor           dim_myfd_budget

Qualtrics        ──────────►  qualtrics       ──►  fact_survey
  Survey responses             _extractor
```

---

## Star Schema (Target)

| Table | Grain | Source Systems |
|---|---|---|
| `fact_encounters` | One row per appointment | Epic Clarity + PeopleSoft |
| `fact_billing` | One row per completed encounter | Epic Resolute |
| `fact_followups` | One row per follow-up order | Epic Clarity + PeopleSoft |
| `fact_survey` | One row per survey response | Qualtrics + PeopleSoft |
| `dim_providers` | One row per provider | Epic Clarity |
| `dim_academic_calendar` | One row per academic term | PeopleSoft SIS |
| `dim_myfd_budget` | One row per department/term | PeopleSoft Finance |

---

## Project Structure

```
Monkey ETL/
├── config/
│   └── pipeline_config.yaml       All pipeline parameters and source definitions
├── src/
│   ├── mock_data/generators/      Faker-based source system simulators
│   ├── extract/                   Schema validation + type casting per source
│   ├── transform/                 Business logic + star schema builders
│   ├── load/                      DuckDB warehouse loader + Power BI exporter
│   ├── utils/                     Audit logger + data quality framework
│   └── pipeline_runner.py         Main orchestrator (runs all 4 stages)
├── staging/
│   ├── raw/                       Simulated source system exports (CSV)
│   └── extracted/                 Validated, type-cast staging data
├── warehouse/
│   └── husky_health.duckdb        Embedded analytical warehouse
├── powerbi_exports/               Final CSVs + Parquet files for Power BI
├── logs/
│   ├── pipeline_audit.csv         Row counts, timing, pass/fail per stage
│   └── dq_report.csv              Data quality check results
└── docs/
    ├── architecture.md
    ├── data_dictionary.md
    └── source_system_specs/
```

---

## Quick Start

```bash
# Install dependencies
pip install -r requirements.txt

# Run the full pipeline (generate -> extract -> transform -> load -> export)
python -m src.pipeline_runner

# Re-run transforms only (skip mock data regeneration)
python -m src.pipeline_runner --skip-gen
```

After the pipeline runs, Power BI-ready files are in `powerbi_exports/`.

---

## Pipeline Stages

### 1. Generate (Mock Data)
Simulates nightly source system exports using `Faker` + domain-specific logic.
Outputs land in `staging/raw/{source_system}/`.

### 2. Extract
Each source system has a dedicated extractor that:
- Validates required columns are present
- Casts data types
- Applies source-level business rules (reject test patients, enforce enums)
- Logs row counts via `AuditLogger`
- Writes validated data to `staging/extracted/{source_system}/`

### 3. Transform
Seven transform scripts build the star schema:
- **Dimensions** are built first (no cross-table dependencies)
- **Facts** join clinical data with PeopleSoft demographics and date logic
- Derived fields: `term`, `week_number`, `day_of_week`, `month_name`, `nps_score`, `avg_score`, `utilization_*`
- Data quality checks run after each table build (`data_quality.py`)

### 4. Load
- Tables loaded into DuckDB (`warehouse/husky_health.duckdb`)
- Full-refresh on each run (idempotent)
- DuckDB enables SQL querying of all tables without a database server

### 5. Export
- CSV files written to `powerbi_exports/` (column-compatible with existing dashboard)
- Parquet files also written for DirectQuery / large-scale scenarios

---

## Observability

| Artifact | Location | Contents |
|---|---|---|
| Audit log | `logs/pipeline_audit.csv` | Stage, source, rows read/written/rejected, timing, status |
| DQ report | `logs/dq_report.csv` | Null rate, range, uniqueness, referential integrity checks |
| Console logs | stdout | Structured log lines with timestamps |

---

## Configuration

All pipeline parameters are in `config/pipeline_config.yaml`:
- Term dates and encounter distribution
- Provider roster and scheduling weights
- Charge ranges and payment rates by payer
- Provider capacity for utilization calculation
- Data quality thresholds
