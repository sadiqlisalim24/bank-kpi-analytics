-- KPI marts consumed by Apache Superset, Power BI and the automated reports.
-- Definitions are documented in docs/methodology.md.

DROP MATERIALIZED VIEW IF EXISTS mart.monthly_kpi CASCADE;
DROP VIEW IF EXISTS mart.v_branch_kpi, mart.v_product_portfolio, mart.v_daily_transactions,
                    mart.v_customer_segments, mart.v_churn_risk, mart.v_dpd_distribution,
                    mart.v_dq_summary, mart.v_dq_checks, mart.v_transactions_enriched CASCADE;

-- One row per month with all headline KPIs and month-over-month change
CREATE MATERIALIZED VIEW mart.monthly_kpi AS
WITH months AS (
    SELECT generate_series(date '2024-11-01', date '2026-10-01', interval '1 month')::date AS month
),
cust AS (
    SELECT date_trunc('month', registration_date)::date AS month, count(*) AS new_customers
    FROM core.customers GROUP BY 1
),
txn AS (
    SELECT date_trunc('month', t.txn_date)::date AS month,
           count(*)                                   AS txn_count,
           sum(t.amount_azn)                          AS txn_volume_azn,
           count(DISTINCT a.customer_id)              AS active_customers,
           avg(t.amount_azn) FILTER (WHERE t.txn_type = 'POS') AS avg_pos_ticket_azn,
           count(*) FILTER (WHERE t.channel IN ('Mobile', 'Internet'))::numeric / count(*) AS digital_share
    FROM core.transactions t
    JOIN core.accounts a USING (account_id)
    GROUP BY 1
),
disb AS (
    SELECT date_trunc('month', issue_date)::date AS month, count(*) AS loans_issued, sum(principal_azn) AS disbursed_azn
    FROM core.loans GROUP BY 1
),
port AS (
    SELECT date_trunc('month', snapshot_date)::date AS month,
           sum(outstanding_azn)                                         AS portfolio_azn,
           sum(outstanding_azn) FILTER (WHERE days_past_due > 90)       AS npl_azn,
           sum(outstanding_azn) FILTER (WHERE days_past_due > 30)       AS par30_azn,
           count(DISTINCT loan_id)                                      AS active_loans
    FROM core.loan_balances GROUP BY 1
)
SELECT m.month,
       coalesce(c.new_customers, 0)            AS new_customers,
       t.active_customers,
       t.txn_count,
       round(t.txn_volume_azn, 2)              AS txn_volume_azn,
       round(t.avg_pos_ticket_azn, 2)          AS avg_pos_ticket_azn,
       round(t.digital_share, 4)               AS digital_share,
       coalesce(d.loans_issued, 0)             AS loans_issued,
       round(coalesce(d.disbursed_azn, 0), 2)  AS disbursed_azn,
       p.active_loans,
       round(p.portfolio_azn, 2)               AS portfolio_azn,
       round(p.npl_azn / nullif(p.portfolio_azn, 0), 4)   AS npl_ratio,
       round(p.par30_azn / nullif(p.portfolio_azn, 0), 4) AS par30_ratio,
       round(t.txn_volume_azn / nullif(lag(t.txn_volume_azn) OVER w, 0) - 1, 4) AS txn_volume_mom,
       round(p.portfolio_azn / nullif(lag(p.portfolio_azn) OVER w, 0) - 1, 4)   AS portfolio_mom,
       sum(coalesce(c.new_customers, 0)) OVER (ORDER BY m.month)               AS cumulative_new_customers
FROM months m
LEFT JOIN cust c USING (month)
LEFT JOIN txn  t USING (month)
LEFT JOIN disb d USING (month)
LEFT JOIN port p USING (month)
WINDOW w AS (ORDER BY m.month);

CREATE UNIQUE INDEX ON mart.monthly_kpi (month);

-- Branch league table per month with ranking
CREATE VIEW mart.v_branch_kpi AS
WITH p AS (
    SELECT date_trunc('month', lb.snapshot_date)::date AS month, l.branch_id,
           sum(lb.outstanding_azn) AS portfolio_azn,
           sum(lb.outstanding_azn) FILTER (WHERE lb.days_past_due > 90) AS npl_azn
    FROM core.loan_balances lb JOIN core.loans l USING (loan_id)
    GROUP BY 1, 2
),
d AS (
    SELECT date_trunc('month', issue_date)::date AS month, branch_id,
           count(*) AS loans_issued, sum(principal_azn) AS disbursed_azn
    FROM core.loans GROUP BY 1, 2
)
SELECT p.month, b.branch_id, b.branch_name, b.city, b.region,
       round(p.portfolio_azn, 2) AS portfolio_azn,
       round(coalesce(p.npl_azn, 0) / nullif(p.portfolio_azn, 0), 4) AS npl_ratio,
       coalesce(d.loans_issued, 0) AS loans_issued,
       round(coalesce(d.disbursed_azn, 0), 2) AS disbursed_azn,
       rank() OVER (PARTITION BY p.month ORDER BY p.portfolio_azn DESC) AS portfolio_rank,
       round(p.portfolio_azn / sum(p.portfolio_azn) OVER (PARTITION BY p.month), 4) AS portfolio_share
FROM p
JOIN core.branches b USING (branch_id)
LEFT JOIN d ON d.month = p.month AND d.branch_id = p.branch_id;

CREATE VIEW mart.v_product_portfolio AS
SELECT date_trunc('month', lb.snapshot_date)::date AS month, l.product,
       count(DISTINCT l.loan_id) AS active_loans,
       round(sum(lb.outstanding_azn), 2) AS portfolio_azn,
       round(sum(lb.outstanding_azn) FILTER (WHERE lb.days_past_due > 90) / nullif(sum(lb.outstanding_azn), 0), 4) AS npl_ratio,
       round(avg(l.interest_rate), 2) AS avg_interest_rate
FROM core.loan_balances lb JOIN core.loans l USING (loan_id)
GROUP BY 1, 2;

CREATE VIEW mart.v_dpd_distribution AS
SELECT snapshot_date, dpd_bucket, count(*) AS loans, round(sum(outstanding_azn), 2) AS outstanding_azn
FROM core.loan_balances GROUP BY 1, 2;

CREATE VIEW mart.v_transactions_enriched AS
SELECT t.txn_id, t.txn_ts, t.txn_date, t.txn_type, t.channel, t.currency, t.amount, t.amount_azn,
       a.product_type, c.customer_id, c.segment, c.age_group, c.gender, c.city, b.branch_name
FROM core.transactions t
JOIN core.accounts a USING (account_id)
JOIN core.customers c USING (customer_id)
LEFT JOIN core.branches b ON b.branch_id = c.home_branch_id;

CREATE VIEW mart.v_daily_transactions AS
SELECT txn_date, channel, txn_type, count(*) AS txn_count, round(sum(amount_azn), 2) AS volume_azn
FROM core.transactions GROUP BY 1, 2, 3;

CREATE VIEW mart.v_customer_segments AS
WITH bal AS (
    SELECT customer_id, sum(balance) FILTER (WHERE product_type = 'Deposit') AS deposits,
           sum(balance) AS total_balance
    FROM core.accounts WHERE close_date IS NULL GROUP BY 1
),
lo AS (SELECT DISTINCT customer_id FROM core.loans),
act AS (
    SELECT DISTINCT a.customer_id FROM core.transactions t JOIN core.accounts a USING (account_id)
    WHERE t.txn_date > date '2026-10-31' - 90
)
SELECT c.segment, c.age_group,
       count(*) AS customers,
       count(act.customer_id) AS active_90d,
       round(count(lo.customer_id)::numeric / count(*), 4) AS loan_penetration,
       round(avg(coalesce(bal.total_balance, 0)), 2) AS avg_balance_azn,
       round(sum(coalesce(bal.deposits, 0)), 2) AS deposits_azn
FROM core.customers c
LEFT JOIN bal USING (customer_id)
LEFT JOIN lo  USING (customer_id)
LEFT JOIN act USING (customer_id)
GROUP BY 1, 2;

-- Customers with no transaction in the last 90 days of the reporting period
CREATE VIEW mart.v_churn_risk AS
WITH last_txn AS (
    SELECT a.customer_id, max(t.txn_date) AS last_txn_date, count(*) AS txn_count
    FROM core.transactions t JOIN core.accounts a USING (account_id) GROUP BY 1
)
SELECT c.customer_id, c.segment, c.age_group, c.city, l.last_txn_date, l.txn_count,
       date '2026-10-31' - l.last_txn_date AS days_inactive,
       CASE WHEN date '2026-10-31' - l.last_txn_date > 180 THEN 'High'
            WHEN date '2026-10-31' - l.last_txn_date > 90  THEN 'Medium'
            ELSE 'Low' END AS churn_risk
FROM core.customers c JOIN last_txn l USING (customer_id);

CREATE VIEW mart.v_dq_summary AS
SELECT run_id, table_name, rule, severity, count(*) AS records
FROM dq.issues WHERE run_id = (SELECT max(run_id) FROM dq.etl_runs)
GROUP BY 1, 2, 3, 4;

CREATE VIEW mart.v_dq_checks AS
SELECT check_name, dimension, metric, threshold, passed, checked_at
FROM dq.check_results WHERE run_id = (SELECT max(run_id) FROM dq.etl_runs);
