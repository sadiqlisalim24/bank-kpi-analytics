# Data governance

## Data sources and lineage

| Source system | Format | Delivery | Staging table | Core table |
|---|---|---|---|---|
| CRM (customer master) | JSON (REST API export) | daily full extract | `staging.customers` | `core.customers` |
| Branch registry | XML | on change | `staging.branches` | `core.branches` |
| Core banking — accounts | CSV | daily | `staging.accounts` | `core.accounts` |
| Core banking — loans | CSV | daily | `staging.loans` | `core.loans` |
| Core banking — loan month-end balances | CSV | monthly | `staging.loan_balances` | `core.loan_balances` |
| Card / payment processing | CSV | daily | `staging.transactions` | `core.transactions` |
| Central Bank of Azerbaijan (CBAR) | XML API | daily (month-end used) | — | `core.fx_rates` |

```
source files / API ──► staging (raw text, as delivered) ──► core (cleaned, typed, constrained) ──► mart (KPI views) ──► Superset / Power BI / Excel reports
                                                   │
                                                   └──► dq.issues, dq.check_results, dq.etl_runs
```

## Data quality dimensions and controls

| Dimension | Control | Where |
|---|---|---|
| Completeness | % non-null e-mail and birth date, % imputed interest rates | `quality/run_checks.py` |
| Uniqueness | primary keys on all core tables, duplicate rejection | `sql/01_schema.sql`, `etl/transform.py` |
| Validity | CHECK constraints (amount > 0, gender), ISO currency codes, rate within 1–40% | schema + checks |
| Consistency | staging ↔ core reconciliation, outstanding ≤ principal, PL/pgSQL NPL function = mart value | `quality/run_checks.py` |
| Timeliness | FX rates present for every month, latest transaction date lag | `quality/run_checks.py` |

The results of each run are shown on the **Data quality** row of the Superset dashboard.

## Ownership (RACI)

| Domain | Data owner | Data steward | Consumers |
|---|---|---|---|
| Customers | Retail Business | CRM team | Marketing, Risk, BI |
| Loans and balances | Lending | Core banking team | Risk, Finance, BI |
| Transactions | Payments | Processing team | Digital, Finance, BI |
| FX rates | Treasury | BI team | All |
| KPI definitions | Finance (CFO office) | BI team | Management |

## Access and security

* Personal data (name, phone, e-mail, birth date) is stored only in `core.customers`. Marts and dashboards use aggregated or pseudonymous fields (segment, age group, city).
* BI users get read-only access to the `mart` schema. Only the ETL service account can write to `staging` and `core`.
* KPI definitions change only after the KPI owner approves, and every change is recorded in `docs/methodology.md` through git history.

## Retention

| Layer | Retention |
|---|---|
| staging | replaced on every run |
| core | full history |
| `dq.*` logs | 24 months |
| `mart.kpi_snapshot` | permanent (audit trail of published figures) |
