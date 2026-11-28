"""Full pipeline: extract (JSON/XML/CSV/API) -> staging -> clean -> core -> marts -> DQ checks."""
import logging
import time
from datetime import datetime

import pandas as pd
from sqlalchemy import create_engine, text

from etl import extract, transform
from etl.config import DATABASE_URL, REPORTING_END, SQL_DIR
from etl.load import copy_frame, run_sql_file, stage

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("etl")


def main():
    t0 = time.time()
    run_id = datetime.now().strftime("%Y%m%d%H%M%S")
    engine = create_engine(DATABASE_URL)
    as_of = pd.Timestamp(REPORTING_END)
    issues = transform.IssueLog()

    log.info("Extract")
    src = {
        "customers": extract.read_customers_json(),
        "branches": extract.read_branches_xml(),
        "accounts": extract.read_csv("accounts.csv"),
        "loans": extract.read_csv("loans.csv"),
        "loan_balances": extract.read_csv("loan_balances_monthly.csv"),
        "transactions": extract.read_csv("transactions.csv"),
    }
    fx = extract.fetch_fx_rates()

    log.info("Create schema and stage raw data")
    run_sql_file(engine, SQL_DIR / "01_schema.sql")
    for name, df in src.items():
        stage(engine, df, name)
    rows_staged = sum(len(d) for d in src.values())

    log.info("Transform")
    branches = src["branches"]
    customers = transform.clean_customers(src["customers"], issues, as_of)
    accounts = transform.clean_accounts(src["accounts"], customers, issues)
    loans = transform.clean_loans(src["loans"], customers, fx, issues, as_of)
    balances = transform.clean_loan_balances(src["loan_balances"], loans, fx, issues)
    txns = transform.clean_transactions(src["transactions"], accounts, fx, issues)

    log.info("Load core")
    core = [("core.branches", branches), ("core.customers", customers), ("core.fx_rates", fx),
            ("core.accounts", accounts), ("core.loans", loans), ("core.loan_balances", balances),
            ("core.transactions", txns)]
    for table, df in core:
        copy_frame(engine, df, table)
        log.info("  %-22s %8d rows", table, len(df))

    issue_df = issues.frame(run_id)
    copy_frame(engine, issue_df, "dq.issues")
    with engine.begin() as conn:
        conn.execute(text("""INSERT INTO dq.etl_runs VALUES (:r, :s, now(), :st, :ld, :rj)"""),
                     {"r": run_id, "s": datetime.fromtimestamp(t0), "st": rows_staged,
                      "ld": sum(len(d) for _, d in core), "rj": int((issue_df["severity"] == "REJECT").sum())})

    log.info("Build marts and procedures")
    for f in ["02_marts.sql", "03_kpi_procedures.sql"]:
        run_sql_file(engine, SQL_DIR / f)
    with engine.begin() as conn:
        conn.execute(text("CALL mart.refresh_kpi_snapshots()"))

    from quality.run_checks import run_checks
    run_checks(engine, run_id)

    log.info("Issues logged: %s", issue_df.groupby(["table_name", "rule", "severity"]).size().to_dict())
    log.info("Done in %.1fs (run_id=%s)", time.time() - t0, run_id)


if __name__ == "__main__":
    main()
