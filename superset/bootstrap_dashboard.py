"""Create the Superset database connection, datasets, charts and the 'Bank KPI Dashboard' via the REST API.

Idempotent: existing objects with the same names are replaced. Run after `docker compose up` and the ETL.
"""
import json
import os
import uuid
from pathlib import Path

import requests

URL = os.getenv("SUPERSET_URL", "http://localhost:8088")
USER, PASSWORD = "admin", os.getenv("SUPERSET_ADMIN_PASSWORD", "admin")
DB_NAME = "Bank DW"
DB_URI = "postgresql+psycopg2://bank:bank@postgres:5432/bankdw"
SLUG = "bank-kpi"
LAST_MONTH, LAST_DAY = "2026-10-01", "2026-10-31"


class Superset:
    def __init__(self):
        self.s = requests.Session()
        tok = self.s.post(f"{URL}/api/v1/security/login",
                          json={"username": USER, "password": PASSWORD, "provider": "db", "refresh": True}).json()
        self.s.headers["Authorization"] = f"Bearer {tok['access_token']}"
        csrf = self.s.get(f"{URL}/api/v1/security/csrf_token/").json()["result"]
        self.s.headers.update({"X-CSRFToken": csrf, "Referer": URL})

    def call(self, method, path, **kw):
        r = self.s.request(method, f"{URL}/api/v1/{path}", **kw)
        if r.status_code >= 400:
            raise RuntimeError(f"{method} {path} -> {r.status_code}: {r.text[:500]}")
        return r.json() if r.content and r.headers.get("content-type", "").startswith("application/json") else r

    def find(self, resource, col, value):
        q = json.dumps({"filters": [{"col": col, "opr": "eq", "value": value}], "page_size": 100})
        return [x["id"] for x in self.call("GET", f"{resource}/", params={"q": q})["result"]]


def metric(sql, label):
    return {"expressionType": "SQL", "sqlExpression": sql, "label": label}


def where(sql):
    return {"expressionType": "SQL", "clause": "WHERE", "sqlExpression": sql}


def no_time_filter(col):
    return {"expressionType": "SIMPLE", "clause": "WHERE", "subject": col, "operator": "TEMPORAL_RANGE", "comparator": "No filter"}


def big_number(m, fmt, subheader):
    return {"viz_type": "big_number", "metric": m, "x_axis": "month", "time_grain_sqla": "P1M",
            "adhoc_filters": [no_time_filter("month")], "y_axis_format": fmt, "show_trend_line": True,
            "start_y_axis_at_zero": False, "compare_lag": 1, "compare_suffix": "MoM", "subheader": subheader}


def timeseries(viz, x, metrics, groupby=(), fmt="SMART_NUMBER", stack=False, temporal=True, extra=None):
    p = {"viz_type": viz, "x_axis": x, "metrics": metrics, "groupby": list(groupby), "row_limit": 10000,
         "adhoc_filters": [no_time_filter(x)] if temporal else [], "y_axis_format": fmt, "show_legend": True,
         "legendOrientation": "top", "rich_tooltip": True, "truncate_metric": True, "markerEnabled": True,
         "x_axis_title_margin": 15, "y_axis_title_margin": 30, "zoomable": False}
    if temporal:
        p["time_grain_sqla"] = "P1M"
    if stack:
        p["stack"] = "Stack"
    p.update(extra or {})
    return p


CHARTS = [
    # (key, title, dataset, params)
    ("portfolio", "Loan portfolio (AZN)", "monthly_kpi",
     big_number(metric("SUM(portfolio_azn)", "Portfolio"), "SMART_NUMBER", "Outstanding loans, month-end")),
    ("npl", "NPL ratio (90+ DPD)", "monthly_kpi",
     big_number(metric("MAX(npl_ratio)", "NPL ratio"), ".2%", "Share of portfolio 90+ days past due")),
    ("active", "Active customers", "monthly_kpi",
     big_number(metric("SUM(active_customers)", "Active customers"), "SMART_NUMBER", "Customers with ≥1 transaction")),
    ("digital", "Digital channel share", "monthly_kpi",
     big_number(metric("MAX(digital_share)", "Digital share"), ".1%", "Mobile + Internet transactions")),
    ("portfolio_trend", "Portfolio vs disbursements", "monthly_kpi",
     timeseries("echarts_timeseries_line", "month",
                [metric("SUM(portfolio_azn)", "Portfolio AZN"), metric("SUM(disbursed_azn)", "Disbursed AZN")])),
    ("txn_channel", "Transaction volume by channel (AZN)", "v_daily_transactions",
     timeseries("echarts_timeseries_bar", "txn_date", [metric("SUM(volume_azn)", "Volume AZN")], ["channel"], stack=True)),
    ("npl_product", "NPL ratio by product", "v_product_portfolio",
     timeseries("echarts_timeseries_line", "month", [metric("MAX(npl_ratio)", "NPL ratio")], ["product"], fmt=".1%")),
    ("dpd", f"DPD buckets ({LAST_DAY})", "v_dpd_distribution",
     {"viz_type": "pie", "metric": metric("SUM(outstanding_azn)", "Outstanding AZN"), "groupby": ["dpd_bucket"],
      "adhoc_filters": [where(f"snapshot_date = '{LAST_DAY}'")], "show_labels": True, "label_type": "key_percent",
      "donut": True, "show_legend": True, "number_format": "SMART_NUMBER", "sort_by_metric": True}),
    ("branches", f"Branch league table ({LAST_MONTH[:7]})", "v_branch_kpi",
     {"viz_type": "table", "query_mode": "raw",
      "all_columns": ["portfolio_rank", "branch_name", "region", "portfolio_azn", "portfolio_share", "npl_ratio", "loans_issued", "disbursed_azn"],
      "adhoc_filters": [where(f"month = '{LAST_MONTH}'")], "order_by_cols": [json.dumps(["portfolio_rank", True])],
      "row_limit": 20, "table_timestamp_format": "smart_date", "show_cell_bars": True,
      "column_config": {"npl_ratio": {"d3NumberFormat": ".2%"}, "portfolio_share": {"d3NumberFormat": ".1%"},
                        "portfolio_azn": {"d3NumberFormat": ",.0f"}, "disbursed_azn": {"d3NumberFormat": ",.0f"}}}),
    ("segments", "Customers by segment and age group", "v_customer_segments",
     timeseries("echarts_timeseries_bar", "age_group", [metric("SUM(customers)", "Customers")], ["segment"],
                stack=True, temporal=False, extra={"x_axis_sort_asc": True})),
    ("churn", "Churn risk (days since last transaction)", "v_churn_risk",
     {"viz_type": "pie", "metric": metric("COUNT(*)", "Customers"), "groupby": ["churn_risk"], "adhoc_filters": [],
      "show_labels": True, "label_type": "key_percent", "donut": False, "show_legend": True, "number_format": "SMART_NUMBER"}),
    ("dq_checks", "Data quality checks (latest ETL run)", "v_dq_checks",
     {"viz_type": "table", "query_mode": "raw", "all_columns": ["check_name", "dimension", "metric", "threshold", "passed"],
      "adhoc_filters": [], "order_by_cols": [json.dumps(["dimension", True])], "row_limit": 50}),
    ("dq_issues", "Data quality issues by rule", "v_dq_summary",
     timeseries("echarts_timeseries_bar", "rule", [metric("SUM(records)", "Records")], ["severity"], stack=True,
                temporal=False, extra={"orientation": "horizontal"})),
]

LAYOUT = [
    [("portfolio", 3, 50), ("npl", 3, 50), ("active", 3, 50), ("digital", 3, 50)],
    [("portfolio_trend", 6, 60), ("txn_channel", 6, 60)],
    [("npl_product", 8, 60), ("dpd", 4, 60)],
    [("branches", 8, 60), ("churn", 4, 60)],
    [("segments", 12, 55)],
    [("dq_checks", 6, 70), ("dq_issues", 6, 70)],
]


def build_position(chart_ids, titles):
    pos = {"DASHBOARD_VERSION_KEY": "v2",
           "ROOT_ID": {"type": "ROOT", "id": "ROOT_ID", "children": ["GRID_ID"]},
           "GRID_ID": {"type": "GRID", "id": "GRID_ID", "children": [], "parents": ["ROOT_ID"]},
           "HEADER_ID": {"type": "HEADER", "id": "HEADER_ID", "meta": {"text": "Bank KPI Dashboard"}}}
    for row in LAYOUT:
        rid = f"ROW-{uuid.uuid4().hex[:8]}"
        pos["GRID_ID"]["children"].append(rid)
        pos[rid] = {"type": "ROW", "id": rid, "children": [], "parents": ["ROOT_ID", "GRID_ID"],
                    "meta": {"background": "BACKGROUND_TRANSPARENT"}}
        for key, width, height in row:
            cid = f"CHART-{key}"
            pos[rid]["children"].append(cid)
            pos[cid] = {"type": "CHART", "id": cid, "children": [], "parents": ["ROOT_ID", "GRID_ID", rid],
                        "meta": {"chartId": chart_ids[key], "width": width, "height": height, "sliceName": titles[key]}}
    return pos


def main():
    api = Superset()

    for dash_id in api.find("dashboard", "slug", SLUG):
        api.call("DELETE", f"dashboard/{dash_id}")
    for _, title, _, _ in CHARTS:
        for cid in api.find("chart", "slice_name", title):
            api.call("DELETE", f"chart/{cid}")

    db_ids = api.find("database", "database_name", DB_NAME)
    db_id = db_ids[0] if db_ids else api.call("POST", "database/", json={
        "database_name": DB_NAME, "sqlalchemy_uri": DB_URI, "expose_in_sqllab": True, "allow_run_async": False})["id"]

    datasets = {}
    for name in sorted({c[2] for c in CHARTS}):
        existing = [i for i in api.find("dataset", "table_name", name)]
        if existing:
            ds_id = existing[0]
            api.call("PUT", f"dataset/{ds_id}/refresh")
        else:
            ds_id = api.call("POST", "dataset/", json={"database": db_id, "schema": "mart", "table_name": name})["id"]
        datasets[name] = ds_id

    dash_id = api.call("POST", "dashboard/", json={"dashboard_title": "Bank KPI Dashboard", "slug": SLUG, "published": True})["id"]

    chart_ids, titles = {}, {}
    for key, title, ds, params in CHARTS:
        params = {**params, "datasource": f"{datasets[ds]}__table"}
        chart_ids[key] = api.call("POST", "chart/", json={
            "slice_name": title, "viz_type": params["viz_type"], "datasource_id": datasets[ds],
            "datasource_type": "table", "params": json.dumps(params), "dashboards": [dash_id]})["id"]
        titles[key] = title

    metadata = {"color_scheme": "supersetColors", "refresh_frequency": 0, "cross_filters_enabled": True,
                "native_filter_configuration": []}
    api.call("PUT", f"dashboard/{dash_id}", json={
        "position_json": json.dumps(build_position(chart_ids, titles)), "json_metadata": json.dumps(metadata)})

    export = api.s.get(f"{URL}/api/v1/dashboard/export/", params={"q": f"!({dash_id})"})
    out = Path(__file__).resolve().parent / "exports" / "bank_kpi_dashboard.zip"
    out.parent.mkdir(exist_ok=True)
    out.write_bytes(export.content)
    print(f"Dashboard ready: {URL}/superset/dashboard/{SLUG}/  (export: {out.name})")


if __name__ == "__main__":
    main()
