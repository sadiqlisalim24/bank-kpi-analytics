"""Post-load data quality checks grouped by DQ dimension. Results are stored in dq.check_results."""
import logging

from sqlalchemy import text

log = logging.getLogger(__name__)

# (name, dimension, SQL returning one numeric metric, threshold, comparison)
CHECKS = [
    ("customers_pk_unique", "uniqueness",
     "SELECT count(*) - count(DISTINCT customer_id) FROM core.customers", 0, "eq"),
    ("transactions_pk_unique", "uniqueness",
     "SELECT count(*) - count(DISTINCT txn_id) FROM core.transactions", 0, "eq"),
    ("customer_email_completeness_pct", "completeness",
     "SELECT 100.0 * count(email) / count(*) FROM core.customers", 95, "ge"),
    ("customer_birth_date_completeness_pct", "completeness",
     "SELECT 100.0 * count(birth_date) / count(*) FROM core.customers", 95, "ge"),
    ("loan_rate_imputed_pct", "completeness",
     "SELECT 100.0 * count(*) FILTER (WHERE rate_imputed) / count(*) FROM core.loans", 1, "le"),
    ("transactions_positive_amount", "validity",
     "SELECT count(*) FROM core.transactions WHERE amount <= 0", 0, "eq"),
    ("loans_issue_date_not_future", "validity",
     "SELECT count(*) FROM core.loans WHERE issue_date > date '2026-10-31'", 0, "eq"),
    ("loans_rate_in_range", "validity",
     "SELECT count(*) FROM core.loans WHERE interest_rate NOT BETWEEN 1 AND 40", 0, "eq"),
    ("accounts_currency_iso", "validity",
     "SELECT count(*) FROM core.accounts WHERE currency NOT IN ('AZN','USD','EUR')", 0, "eq"),
    ("txn_reconciliation_staging_vs_core_pct", "consistency",
     "SELECT 100.0 * (SELECT count(*) FROM core.transactions) / (SELECT count(DISTINCT txn_id) FROM staging.transactions)", 99.5, "ge"),
    ("loan_balance_not_above_principal", "consistency",
     """SELECT count(*) FROM core.loan_balances lb JOIN core.loans l USING (loan_id)
        WHERE lb.outstanding_azn > l.principal_azn * 1.05""", 0, "eq"),
    ("npl_ratio_function_matches_mart", "consistency",
     """SELECT count(*) FROM mart.monthly_kpi
        WHERE abs(coalesce(npl_ratio,0) - coalesce(mart.calc_npl_ratio(month),0)) > 0.0001""", 0, "eq"),
    ("fx_rates_all_months_present", "timeliness",
     "SELECT count(DISTINCT rate_month) FROM core.fx_rates WHERE currency = 'USD' AND rate_month >= date '2024-11-01'", 24, "ge"),
    ("transactions_latest_date_lag_days", "timeliness",
     "SELECT date '2026-10-31' - max(txn_date) FROM core.transactions", 1, "le"),
]

OPS = {"eq": lambda m, t: m == t, "ge": lambda m, t: m >= t, "le": lambda m, t: m <= t}


def run_checks(engine, run_id):
    results = []
    with engine.begin() as conn:
        for name, dim, sql, threshold, op in CHECKS:
            metric = float(conn.execute(text(sql)).scalar() or 0)
            passed = OPS[op](metric, threshold)
            results.append((name, passed, metric))
            conn.execute(
                text("INSERT INTO dq.check_results (run_id, check_name, dimension, metric, threshold, passed) "
                     "VALUES (:r, :n, :d, :m, :t, :p)"),
                {"r": run_id, "n": name, "d": dim, "m": metric, "t": threshold, "p": passed},
            )
    failed = [r for r in results if not r[1]]
    log.info("DQ checks: %d passed, %d failed %s", len(results) - len(failed), len(failed),
             [f"{n}={m:.2f}" for n, _, m in failed])
    return results


if __name__ == "__main__":
    from datetime import datetime

    from sqlalchemy import create_engine

    from etl.config import DATABASE_URL

    logging.basicConfig(level=logging.INFO)
    run_checks(create_engine(DATABASE_URL), datetime.now().strftime("%Y%m%d%H%M%S"))
