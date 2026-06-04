# Data Dictionary — UW Husky Health Center Star Schema

All tables live in the `main` schema of `warehouse/husky_health.duckdb`
and are also exported as CSV + Parquet to `powerbi_exports/`.

---

## dim_academic_calendar

**Source:** PeopleSoft SIS — academic term definitions
**Grain:** One row per academic term
**Rows:** 3 (Fall 2023, Spring 2024, Summer 2024)

| Column | Type | Example | Description |
|---|---|---|---|
| `term` | VARCHAR | Fall 2023 | Display name used as FK in all fact tables |
| `term_start_date` | DATE | 2023-08-28 | First day of instruction |
| `term_end_date` | DATE | 2023-12-15 | Last day of finals |
| `academic_year` | VARCHAR | AY 2023-24 | UW academic year label |
| `sort_order` | INTEGER | 1 | Chronological ordering (1=Fall, 2=Spring, 3=Summer) |

---

## dim_myfd_budget

**Source:** PeopleSoft Finance / MyFD — departmental budget actuals
**Grain:** One row per department per term
**Rows:** 12 (4 departments × 3 terms)

| Column | Type | Example | Description |
|---|---|---|---|
| `department` | VARCHAR | Primary care | Health center department name |
| `term` | VARCHAR | Fall 2023 | FK to dim_academic_calendar.term |
| `budget_amount` | INTEGER | 320000 | Approved budget in USD |
| `actual_spend` | INTEGER | 298000 | Actual expenditure in USD |

**Departments:** Primary care, Mental health, Urgent care, Lab / imaging

---

## dim_providers

**Source:** Epic Clarity — provider master + encounter aggregates
**Grain:** One row per provider
**Rows:** 5

| Column | Type | Example | Description |
|---|---|---|---|
| `provider_id` | VARCHAR | PROV-001 | Internal provider identifier (PK) |
| `provider_name` | VARCHAR | Dr. Nguyen | Full name with title |
| `department` | VARCHAR | Primary care | Department assignment |
| `specialty` | VARCHAR | Internal Medicine | Clinical specialty |
| `utilization_fall` | INTEGER | 92 | % of capacity used in Fall term |
| `utilization_spring` | INTEGER | 88 | % of capacity used in Spring term |
| `utilization_summer` | INTEGER | 65 | % of capacity used in Summer term |

**Utilization formula:** `completed_encounters / term_capacity * 100`
Capacity: 200 slots (full term), 120 slots (summer)

---

## fact_encounters

**Source:** Epic Clarity (appointments) + PeopleSoft (demographics + calendar)
**Grain:** One row per scheduled appointment
**Rows:** ~450

| Column | Type | Example | Description |
|---|---|---|---|
| `encounter_id` | VARCHAR | ENC-00001 | Natural key from Epic Clarity (PK) |
| `patient_id` | VARCHAR | PAT-00001 | Patient identifier |
| `provider_id` | VARCHAR | PROV-005 | FK to dim_providers |
| `visit_date` | DATE | 2023-09-28 | Date of appointment |
| `visit_type` | VARCHAR | Mental health | Service category |
| `appointment_status` | VARCHAR | Completed | Completed / No Show / Cancelled |
| `wait_time_mins` | INTEGER | 23 | Minutes from scheduled to actual start (null if not completed) |
| `followup_ordered` | BOOLEAN | TRUE | Whether a follow-up order was placed |
| `student_level` | VARCHAR | Graduate | From PeopleSoft: Undergraduate or Graduate |
| `college` | VARCHAR | College of Engineering | UW college/school of enrollment |
| `insurance_type` | VARCHAR | Student insurance (SHIP) | Payer category from PeopleSoft |
| `term` | VARCHAR | Fall 2023 | Derived from visit_date via academic_calendar |
| `academic_year` | VARCHAR | AY 2023-24 | Derived from term |
| `week_number` | INTEGER | 39 | ISO calendar week of visit |
| `day_of_week` | VARCHAR | Thursday | Day name |
| `month_name` | VARCHAR | September 2023 | Month and year label |

---

## fact_billing

**Source:** Epic Resolute — professional fee charges
**Grain:** One row per completed encounter
**Rows:** ~380 (completed encounters only)

| Column | Type | Example | Description |
|---|---|---|---|
| `encounter_id` | VARCHAR | ENC-00001 | FK to fact_encounters (PK at this grain) |
| `visit_type` | VARCHAR | Mental health | Denormalized visit type |
| `charge_amount` | DECIMAL | 212.84 | Amount billed (professional fee) |
| `payment_received` | DECIMAL | 185.17 | Amount collected from payer |
| `payer_type` | VARCHAR | Student insurance (SHIP) | Payer category |
| `term` | VARCHAR | Fall 2023 | Academic term |
| `academic_year` | VARCHAR | AY 2023-24 | Academic year |

**Payment rates by payer:**
- Student insurance (SHIP): 87%
- Medicaid: 72%
- Private insurance: 90%
- Self-pay: 60%

---

## fact_followups

**Source:** Epic Clarity (follow-up orders) + PeopleSoft (demographics)
**Grain:** One row per follow-up order
**Rows:** ~130 (subset of encounters where followup_ordered = TRUE)

| Column | Type | Example | Description |
|---|---|---|---|
| `encounter_id` | VARCHAR | ENC-00001 | FK to fact_encounters |
| `patient_id` | VARCHAR | PAT-00001 | Patient identifier |
| `followup_ordered_date` | DATE | 2023-09-28 | Date follow-up was ordered |
| `followup_completed` | BOOLEAN | TRUE | Whether follow-up was completed |
| `days_to_completion` | INTEGER | 13 | Days from order to completion (null if not completed) |
| `student_level` | VARCHAR | Graduate | From PeopleSoft |
| `visit_type` | VARCHAR | Mental health | Type of follow-up |
| `term` | VARCHAR | Fall 2023 | Academic term |
| `academic_year` | VARCHAR | AY 2023-24 | Academic year |

---

## fact_survey

**Source:** Qualtrics (survey responses) + PeopleSoft (student_level lookup)
**Grain:** One row per submitted survey response
**Rows:** ~340 (75% response rate on completed encounters)

| Column | Type | Example | Description |
|---|---|---|---|
| `survey_id` | VARCHAR | SRV-00001 | Qualtrics response ID (PK) |
| `visit_type` | VARCHAR | Primary care | Service category surveyed |
| `student_level` | VARCHAR | Undergraduate | From PeopleSoft (authoritative) |
| `term` | VARCHAR | Fall 2023 | Academic term |
| `academic_year` | VARCHAR | AY 2023-24 | Academic year |
| `q1_overall_satisfaction` | INTEGER | 4 | 1–5 Likert scale |
| `q2_provider_communication` | INTEGER | 5 | 1–5 Likert scale |
| `q3_wait_time_satisfaction` | INTEGER | 3 | 1–5 Likert scale |
| `q4_staff_friendliness` | INTEGER | 4 | 1–5 Likert scale |
| `q5_recommend` | INTEGER | 5 | 1–5 Likelihood to recommend |
| `nps_score` | INTEGER | 75 | Proxy NPS: Q5×15 if Q5≥4 else 0 |
| `avg_score` | DECIMAL | 4.0 | Mean of Q1–Q4, rounded to 1 decimal |

---

## Key Relationships (Power BI Model)

```
dim_academic_calendar.term  ──┬──  fact_encounters.term
                               ├──  fact_billing.term
                               ├──  fact_followups.term
                               ├──  fact_survey.term
                               └──  dim_myfd_budget.term

dim_providers.provider_id   ───── fact_encounters.provider_id

fact_encounters.encounter_id ─┬─  fact_billing.encounter_id
                               └─  fact_followups.encounter_id
```
