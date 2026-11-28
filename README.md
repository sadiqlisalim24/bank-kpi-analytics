# Bank KPI Analytics — SQL · PL/SQL · Python · Apache Superset

A complete BI project for a retail bank. It collects data from several source systems (**JSON API, XML, CSV, CBAR XML API**), cleans and transforms it, loads it into a PostgreSQL warehouse and calculates the main banking **KPIs** (loan portfolio, NPL, PAR30, active customers, digital share) with SQL and PL/pgSQL / Oracle PL/SQL. It runs **data quality controls**, produces automated **daily, weekly and monthly reports** and shows the results in an interactive **Apache Superset** dashboard.

![Superset dashboard](docs/images/dashboard_full.png)

## Architecture

```mermaid
flowchart LR
    A[CRM API<br/>customers.json] --> S
    B[Branch registry<br/>branches.xml] --> S
    C[Core banking<br/>accounts / loans / balances .csv] --> S
    D[Card processing<br/>transactions.csv] --> S
    E[CBAR XML API<br/>FX rates] --> T
    S[(staging<br/>raw text)] --> T[Python cleaning<br/>business rules]
    T --> K[(core<br/>typed, constrained)]
    T --> Q[(dq<br/>issues, checks)]
    K --> M[(mart<br/>KPI views, PL/pgSQL)]
    M --> SS[Apache Superset]
    M --> R[Excel reports<br/>daily / weekly / monthly]
    M --> N[Jupyter<br/>statistical analysis]
```

## What it covers

| Area | Implementation |
|---|---|
| Data integration | JSON (`pd.json_normalize`), XML (`ElementTree`), CSV, live **CBAR REST/XML API** with offline cache — `etl/extract.py` |
| Cleaning and transformation | deduplication, standardization, imputation, FX conversion, referential checks — `etl/transform.py` |
| SQL | layered schema with constraints, CTEs, window functions (`LAG`, `RANK`, running totals), `FILTER`, materialized view — `sql/` |
| PL/SQL | PL/pgSQL function and procedure (`sql/03_kpi_procedures.sql`) and an Oracle package `kpi_pkg` (`sql/oracle/kpi_pkg.sql`) |
| KPIs | portfolio, NPL ratio, PAR30, disbursements, active customers, digital share, churn risk, MoM growth — [methodology](docs/methodology.md) |
| Data quality and governance | 15 rules logged per record, 14 automated checks across 5 DQ dimensions, lineage, ownership, access — [governance](docs/data_governance.md) |
| Reporting automation | `reports/generate_report.py --period daily\|weekly\|monthly` → formatted Excel, scheduled with cron (`scheduler/crontab`) |
| BI | Apache Superset dashboard created as code through the REST API (`superset/bootstrap_dashboard.py`), plus an export zip |
| Statistics | trend regression and forecast, Welch t-test, Mann-Whitney, chi-square, correlation — `notebooks/analysis.ipynb` |
| Engineering | Docker Compose, unit tests (pytest), GitHub Actions CI |

Data volume: 12k customers, 19k accounts, 6k loans, 59k monthly loan snapshots, **400k transactions** over 24 months.
The data is synthetic (`data/generate_data.py`) and contains deliberately injected quality problems.

## Quick start

```bash
make setup        # Python virtualenv + dependencies
make data         # generate source extracts
make up           # PostgreSQL (5433) + Superset (8088)
make etl          # staging -> core -> marts -> DQ checks (~1 min)
make dashboard    # Superset dashboard at http://localhost:8088/superset/dashboard/bank-kpi/  (admin / admin)
make reports      # Excel reports in reports/output/
make test
```

## Sample results (October 2026)

| KPI | Value | MoM |
|---|---|---|
| Loan portfolio | 98.9 M AZN | +8.7% |
| NPL ratio (90+ DPD) | 1.61% | −0.25 pp |
| Active customers | 7,577 | +1.8% |
| Digital channel share | 56.7% | +1.2 pp |

Findings from the notebook:
- December daily transaction volume is **+21.7%** above other months (p < 0.001).
- Consumer loans have the highest default rate (**5.6%**) and mortgages the lowest (**0.2%**). The difference is significant (χ² p < 0.001).
- Mobile and branch transfer amounts do not differ significantly (p = 0.12).

## Project structure

```
data/generate_data.py        synthetic source systems
etl/                         extract, transform, load, pipeline runner
sql/01_schema.sql            staging / core / dq schema
sql/02_marts.sql             KPI views
sql/03_kpi_procedures.sql    PL/pgSQL
sql/oracle/kpi_pkg.sql       Oracle PL/SQL package
quality/run_checks.py        data quality checks
reports/generate_report.py   automated Excel reports
superset/                    Docker image, config, dashboard-as-code, export
notebooks/analysis.ipynb     statistical analysis
docs/                        methodology, data governance, data dictionary
```

## Author

**Səlim Sadiqli** — Data Analyst / BI · [LinkedIn](https://www.linkedin.com/in/s%C9%99lim-sadiqli-217454303/)
