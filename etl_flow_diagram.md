# ETL Flow Diagram — UW Husky Health Center

## Full Pipeline Diagram

```mermaid
flowchart TD

    %% ── Styles ──────────────────────────────────────────────────────────────
    classDef src      fill:#1e3a5f,color:#fff,stroke:#0d2137,stroke-width:2px
    classDef ext      fill:#6a0572,color:#fff,stroke:#4a0350,stroke-width:2px
    classDef staged   fill:#264653,color:#fff,stroke:#1a2f38,stroke-width:1px
    classDef xfm      fill:#e76f51,color:#fff,stroke:#c1440e,stroke-width:2px
    classDef dim      fill:#457b9d,color:#fff,stroke:#1d3557,stroke-width:2px
    classDef fact     fill:#2a9d8f,color:#fff,stroke:#1a6b64,stroke-width:2px
    classDef wh       fill:#343a40,color:#fff,stroke:#111,stroke-width:3px
    classDef export   fill:#f4a261,color:#000,stroke:#c67a3c,stroke-width:2px
    classDef pbi      fill:#e63946,color:#fff,stroke:#9b1b26,stroke-width:3px
    classDef obs      fill:#6b705c,color:#fff,stroke:#3d405b,stroke-width:1px,stroke-dasharray:5

    %% ════════════════════════════════════════════════════════════════════════
    %% SOURCE SYSTEMS
    %% ════════════════════════════════════════════════════════════════════════
    subgraph SOURCES["  SOURCE SYSTEMS  "]
        direction LR
        EC["Epic Clarity\nClinical DW\n(PAT_ENC · CLARITY_EMP · ORDER_PROC)"]:::src
        ER["Epic Resolute\nBilling / Revenue Cycle\n(ARPB_TRANSACTIONS)"]:::src
        PS["PeopleSoft\nSIS + Finance / MyFD\n(PS_STDNT_ENRL · UW_FIN_BUDG_ACTUALS)"]:::src
        QT["Qualtrics\nPatient Satisfaction\n(Response Export API)"]:::src
    end

    %% ════════════════════════════════════════════════════════════════════════
    %% STAGE 1 — EXTRACT
    %% ════════════════════════════════════════════════════════════════════════
    subgraph EXTRACT["  STAGE 1 — EXTRACT  (validate · type-cast · audit)  "]
        direction LR
        X_EC["epic_clarity_extractor\n① Schema contract check\n② visit_type enum filter\n③ appointment_status enum filter\n④ bool cast: followup_ordered\n⑤ active_flag = Y for providers"]:::ext
        X_ER["epic_resolute_extractor\n① Schema contract check\n② charge_amount > 0\n③ valid payer_type enum\n④ date format coercion"]:::ext
        X_PS["peoplesoft_extractor\n① str.strip + str.title on student_level\n② valid college + insurance enum check\n③ budget_amount > 0\n④ date format coercion on calendar"]:::ext
        X_QT["qualtrics_extractor\n① submitted_flag = TRUE only\n② Q1–Q5 score range 1–5\n③ all 5 columns must pass\n   (row dropped if any out-of-range)"]:::ext
    end

    %% ════════════════════════════════════════════════════════════════════════
    %% STAGING EXTRACTED
    %% ════════════════════════════════════════════════════════════════════════
    subgraph EXTZONE["  staging/extracted/  "]
        direction LR
        E_EC["epic_clarity/\nappointments · providers · followups\n(typed · validated)"]:::staged
        E_ER["epic_resolute/\ncharges\n(typed · validated)"]:::staged
        E_PS["peoplesoft/\ndemographics · calendar · budget\n(standardized · validated)"]:::staged
        E_QT["qualtrics/\nsurvey_responses\n(complete submissions only)"]:::staged
    end

    %% ════════════════════════════════════════════════════════════════════════
    %% STAGE 2 — TRANSFORM
    %% ════════════════════════════════════════════════════════════════════════
    subgraph TRANSFORM["  STAGE 2 — TRANSFORM  (business logic · joins · DQ checks)  "]
        direction TB

        subgraph DIMS["  Dimensions  (built first — no cross-table deps)  "]
            direction LR
            D_CAL["dim_academic_calendar\nSource: PeopleSoft calendar\nSelect + rename columns\n3 rows"]:::dim
            D_BUD["dim_myfd_budget\nSource: PeopleSoft finance\nSelect + rename + round to $\n12 rows"]:::dim
            D_PRV["dim_providers\nSource: Clarity provider_master\n+ encounters aggregate\nutilization = encounters÷capacity×100\n5 rows"]:::dim
        end

        subgraph FACTS["  Facts  (join dims + enrich with demographics)  "]
            direction LR
            F_ENC["fact_encounters\nSources: Clarity appts\n+ PeopleSoft demographics LEFT JOIN\n+ calendar date range join\nDerived: week_number · day_of_week\n         month_name · term\n450 rows"]:::fact
            F_BIL["fact_billing\nSource: Resolute charges\nSelect cols + rename\npayment_amount→payment_received\n416 rows"]:::fact
            F_FOL["fact_followups\nSources: Clarity followup_orders\n+ PeopleSoft demographics LEFT JOIN\nCoerce: completed_flag→bool\n113 rows"]:::fact
            F_SRV["fact_survey\nSources: Qualtrics responses\n+ PeopleSoft demographics LEFT JOIN\nPS overrides Qualtrics student_level\nDerived: nps_score = Q5×15 if Q5≥4 else 0\n         avg_score = mean(Q1–Q4)\n312 rows"]:::fact
        end
    end

    %% ════════════════════════════════════════════════════════════════════════
    %% STAGE 3 — LOAD
    %% ════════════════════════════════════════════════════════════════════════
    subgraph LOAD["  STAGE 3 — LOAD  "]
        WH["DuckDB Warehouse\nwarehouse/husky_health.duckdb\nFull refresh · 7 tables\nSQL-queryable · no server needed"]:::wh
    end

    %% ════════════════════════════════════════════════════════════════════════
    %% STAGE 4 — EXPORT
    %% ════════════════════════════════════════════════════════════════════════
    subgraph EXPORTZONE["  STAGE 4 — EXPORT  "]
        direction LR
        CSV["powerbi_exports/*.csv\n7 files · column-compatible\nwith existing dashboard"]:::export
        PARQ["powerbi_exports/*.parquet\n7 files · columnar\nfor DirectQuery scenarios"]:::export
    end

    %% ════════════════════════════════════════════════════════════════════════
    %% POWER BI
    %% ════════════════════════════════════════════════════════════════════════
    PBI["Power BI Dashboard\nHall Health Center Analytics\nencounters · billing · surveys · budget"]:::pbi

    %% ════════════════════════════════════════════════════════════════════════
    %% OBSERVABILITY (cross-cutting)
    %% ════════════════════════════════════════════════════════════════════════
    subgraph OBS["  OBSERVABILITY  "]
        direction LR
        AUDIT["logs/pipeline_audit.csv\nPer-stage: rows_read · rows_written\nrows_rejected · elapsed_s · status\nrun_id for full traceability"]:::obs
        DQ["logs/dq_report.csv\n85 DQ checks across 7 tables\nNull rate · Range · Uniqueness\nReferential integrity"]:::obs
    end

    %% ════════════════════════════════════════════════════════════════════════
    %% EDGES — Source → Extract
    %% ════════════════════════════════════════════════════════════════════════
    EC -->|"nightly export"| X_EC
    ER -->|"nightly export"| X_ER
    PS -->|"nightly export"| X_PS
    QT -->|"nightly export"| X_QT

    %% Extract → Extracted staging
    X_EC --> E_EC
    X_ER --> E_ER
    X_PS --> E_PS
    X_QT --> E_QT

    %% Extracted → Transform — Dimensions
    E_PS -->|"academic_calendar"| D_CAL
    E_PS -->|"finance_budget"| D_BUD
    E_EC -->|"provider_master\n+ appointments\n(utilization agg)"| D_PRV

    %% Extracted → Transform — Facts
    E_EC -->|"appointments"| F_ENC
    E_PS -->|"demographics LEFT JOIN\ncalendar date range join"| F_ENC

    E_ER -->|"charges"| F_BIL

    E_EC -->|"followup_orders"| F_FOL
    E_PS -->|"demographics LEFT JOIN"| F_FOL

    E_QT -->|"survey_responses"| F_SRV
    E_PS -->|"demographics LEFT JOIN\n(overrides student_level)"| F_SRV

    %% Transform → Load
    D_CAL --> WH
    D_BUD --> WH
    D_PRV --> WH
    F_ENC --> WH
    F_BIL --> WH
    F_FOL --> WH
    F_SRV --> WH

    %% Load → Export
    WH --> CSV
    WH --> PARQ

    %% Export → Power BI
    CSV -->|"Text/CSV connector"| PBI
    PARQ -->|"Parquet connector\nor DirectQuery"| PBI

    %% Observability edges (dashed — cross-cutting)
    X_EC -.->|"AuditLogger"| AUDIT
    X_ER -.->|"AuditLogger"| AUDIT
    X_PS -.->|"AuditLogger"| AUDIT
    X_QT -.->|"AuditLogger"| AUDIT
    D_CAL -.->|"AuditLogger\n+ DQ checks"| AUDIT
    F_ENC -.->|"AuditLogger\n+ DQ checks"| AUDIT
    WH   -.->|"AuditLogger"| AUDIT
    D_CAL -.-> DQ
    D_BUD -.-> DQ
    D_PRV -.-> DQ
    F_ENC -.-> DQ
    F_BIL -.-> DQ
    F_FOL -.-> DQ
    F_SRV -.-> DQ
```

---

## Stage-by-Stage Summary

| Stage | Script(s) | Input | Output | Key Logic |
|---|---|---|---|---|
| **Extract** | `*_extractor.py` | Source system exports | `staging/extracted/` | Schema check, enum filter, type cast, audit log |
| **Transform — Dims** | `dim_*.py` | `staging/extracted/` | DataFrames | Select/rename, utilization aggregation |
| **Transform — Facts** | `fact_*.py` | `staging/extracted/` | DataFrames | Left joins, date range lookup, NPS/avg derivation |
| **Load** | `warehouse_loader.py` | DataFrames | `warehouse/husky_health.duckdb` | DROP + CREATE, full refresh |
| **Export** | `export_for_powerbi.py` | DuckDB | `powerbi_exports/` | CSV + Parquet per table |

---

## Cross-System Join Map

```mermaid
flowchart LR
    classDef src  fill:#1e3a5f,color:#fff,stroke:#0d2137
    classDef fact fill:#2a9d8f,color:#fff,stroke:#1a6b64
    classDef dim  fill:#457b9d,color:#fff,stroke:#1d3557

    EC["Epic Clarity"]:::src
    ER["Epic Resolute"]:::src
    PS["PeopleSoft"]:::src
    QT["Qualtrics"]:::src

    FE["fact_encounters"]:::fact
    FB["fact_billing"]:::fact
    FF["fact_followups"]:::fact
    FS["fact_survey"]:::fact
    DC["dim_academic_calendar"]:::dim
    DB["dim_myfd_budget"]:::dim
    DP["dim_providers"]:::dim

    EC -->|"appointments"| FE
    EC -->|"followup_orders"| FF
    EC -->|"provider_master + appts"| DP
    ER -->|"charges"| FB
    PS -->|"demographics"| FE
    PS -->|"demographics"| FF
    PS -->|"demographics\n(student_level override)"| FS
    PS -->|"academic_calendar"| DC
    PS -->|"academic_calendar\n(date range join → term)"| FE
    PS -->|"finance_budget"| DB
    QT -->|"survey_responses"| FS
```

---

## Data Volumes

| Table | Rows | Grain |
|---|---|---|
| `dim_academic_calendar` | 3 | One per term |
| `dim_myfd_budget` | 12 | One per department × term |
| `dim_providers` | 5 | One per provider |
| `fact_encounters` | ~450 | One per appointment |
| `fact_billing` | ~416 | One per completed encounter |
| `fact_followups` | ~113 | One per follow-up order |
| `fact_survey` | ~312 | One per submitted survey response |

---

## Observability Artifacts

```mermaid
flowchart LR
    classDef obs fill:#6b705c,color:#fff,stroke:#3d405b

    A["logs/pipeline_audit.csv"]:::obs
    D["logs/dq_report.csv"]:::obs

    A --> A1["run_id\nstage\nsource_system\ntarget_table"]:::obs
    A --> A2["rows_read\nrows_written\nrows_rejected\nelapsed_seconds"]:::obs
    A --> A3["status: SUCCESS / FAILED\nmessage: error text if failed"]:::obs

    D --> D1["null_rate check\n≤5% per column\n(nullable cols exempted)"]:::obs
    D --> D2["range check\nnumeric bounds\ne.g. charge_amount 50–2000"]:::obs
    D --> D3["uniqueness check\nno duplicate PKs\ne.g. encounter_id"]:::obs
    D --> D4["referential integrity\nFK values exist in dim\ne.g. provider_id in dim_providers"]:::obs
    D --> D5["row_count check\ntable must be non-empty"]:::obs
```
