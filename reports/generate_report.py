"""Automated daily / weekly / monthly management report (Excel).

Examples:
  python -m reports.generate_report --period monthly --as-of 2026-10-31
  python -m reports.generate_report --period daily               # yesterday relative to --as-of default
Schedule with cron (see scheduler/crontab).
"""
import argparse
from datetime import date, timedelta
from pathlib import Path

import pandas as pd
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter
from sqlalchemy import create_engine, text

from etl.config import DATABASE_URL, REPORTING_END

OUT_DIR = Path(__file__).resolve().parent / "output"
pd.options.display.float_format = "{:,.4f}".format


def period_bounds(period: str, as_of: date):
    if period == "daily":
        return as_of, as_of, as_of - timedelta(days=1), as_of - timedelta(days=1)
    if period == "weekly":
        start = as_of - timedelta(days=as_of.weekday())
        return start, start + timedelta(days=6), start - timedelta(days=7), start - timedelta(days=1)
    start = as_of.replace(day=1)
    end = (pd.Timestamp(start) + pd.offsets.MonthEnd(0)).date()
    prev_end = start - timedelta(days=1)
    return start, end, prev_end.replace(day=1), prev_end


TXN_SQL = text("""
    SELECT count(*) AS txn_count, coalesce(sum(amount_azn), 0) AS volume_azn,
           count(DISTINCT customer_id) AS active_customers,
           coalesce(avg(amount_azn), 0) AS avg_ticket_azn,
           coalesce(avg((channel IN ('Mobile', 'Internet'))::int), 0) AS digital_share
    FROM mart.v_transactions_enriched WHERE txn_date BETWEEN :s AND :e
""")
LOAN_SQL = text("""
    SELECT count(*) AS loans_issued, coalesce(sum(principal_azn), 0) AS disbursed_azn
    FROM core.loans WHERE issue_date BETWEEN :s AND :e
""")
PORT_SQL = text("""
    SELECT sum(outstanding_azn) AS portfolio_azn,
           sum(outstanding_azn) FILTER (WHERE days_past_due > 90) / nullif(sum(outstanding_azn), 0) AS npl_ratio
    FROM core.loan_balances
    WHERE snapshot_date = (SELECT max(snapshot_date) FROM core.loan_balances WHERE snapshot_date <= :e)
""")


def kpi_summary(conn, s, e, ps, pe):
    cur = {**conn.execute(TXN_SQL, {"s": s, "e": e}).mappings().one(), **conn.execute(LOAN_SQL, {"s": s, "e": e}).mappings().one(),
           **conn.execute(PORT_SQL, {"e": e}).mappings().one()}
    prev = {**conn.execute(TXN_SQL, {"s": ps, "e": pe}).mappings().one(), **conn.execute(LOAN_SQL, {"s": ps, "e": pe}).mappings().one(),
            **conn.execute(PORT_SQL, {"e": pe}).mappings().one()}
    rows = []
    for k in cur:
        c, p = float(cur[k] or 0), float(prev[k] or 0)
        rows.append({"KPI": k, "Current": round(c, 4), "Previous": round(p, 4),
                     "Change %": round((c / p - 1) * 100, 2) if p else None})
    return pd.DataFrame(rows)


def write_excel(path, sheets: dict, title: str):
    with pd.ExcelWriter(path, engine="openpyxl") as xw:
        for name, df in sheets.items():
            df.to_excel(xw, sheet_name=name, index=False, startrow=2)
            ws = xw.sheets[name]
            ws["A1"] = f"{title} — {name}"
            ws["A1"].font = Font(bold=True, size=13, color="0B3D6B")
            for cell in ws[3]:
                cell.font = Font(bold=True, color="FFFFFF")
                cell.fill = PatternFill("solid", fgColor="1F6FB2")
            for i, col in enumerate(df.columns, 1):
                width = max(len(str(col)), *(len(str(v)) for v in df[col].head(200))) + 2
                ws.column_dimensions[get_column_letter(i)].width = min(width, 45)
            ws.freeze_panes = "A4"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--period", choices=["daily", "weekly", "monthly"], default="monthly")
    ap.add_argument("--as-of", type=date.fromisoformat, default=date.fromisoformat(REPORTING_END))
    args = ap.parse_args()
    s, e, ps, pe = period_bounds(args.period, args.as_of)
    engine = create_engine(DATABASE_URL)
    with engine.connect() as conn:
        summary = kpi_summary(conn, s, e, ps, pe)
        by_channel = pd.read_sql(text("""
            SELECT channel, txn_type, count(*) AS txn_count, round(sum(amount_azn), 2) AS volume_azn
            FROM core.transactions WHERE txn_date BETWEEN :s AND :e GROUP BY 1, 2 ORDER BY 4 DESC"""), conn, params={"s": s, "e": e})
        branches = pd.read_sql(text("""
            SELECT b.branch_name, count(l.loan_id) AS loans_issued, round(coalesce(sum(l.principal_azn), 0), 2) AS disbursed_azn
            FROM core.branches b LEFT JOIN core.loans l ON l.branch_id = b.branch_id AND l.issue_date BETWEEN :s AND :e
            GROUP BY 1 ORDER BY 3 DESC"""), conn, params={"s": s, "e": e})
        dq = pd.read_sql(text("SELECT * FROM mart.v_dq_checks ORDER BY passed, dimension"), conn)
    title = f"{args.period.capitalize()} report {s} – {e}"
    OUT_DIR.mkdir(exist_ok=True)
    path = OUT_DIR / f"{args.period}_report_{e}.xlsx"
    write_excel(path, {"KPI summary": summary, "Transactions": by_channel, "Branches": branches, "Data quality": dq}, title)
    print(title)
    print(summary.to_string(index=False))
    print(f"Saved {path}")


if __name__ == "__main__":
    main()
