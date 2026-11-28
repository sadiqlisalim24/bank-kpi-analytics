-- Layered warehouse: staging (raw, as delivered) -> core (cleaned, conformed) -> mart (KPIs) ; dq = data quality log
CREATE SCHEMA IF NOT EXISTS staging;
CREATE SCHEMA IF NOT EXISTS core;
CREATE SCHEMA IF NOT EXISTS mart;
CREATE SCHEMA IF NOT EXISTS dq;

DROP TABLE IF EXISTS core.transactions, core.loan_balances, core.loans, core.accounts,
                     core.customers, core.branches, core.fx_rates CASCADE;

CREATE TABLE core.branches (
    branch_id    VARCHAR(10) PRIMARY KEY,
    branch_name  VARCHAR(100) NOT NULL,
    city         VARCHAR(50)  NOT NULL,
    region       VARCHAR(50)  NOT NULL,
    opened_date  DATE
);

CREATE TABLE core.customers (
    customer_id       VARCHAR(12) PRIMARY KEY,
    full_name         VARCHAR(120) NOT NULL,
    gender            CHAR(1) CHECK (gender IN ('M', 'F')),
    birth_date        DATE,
    age_group         VARCHAR(10),
    city              VARCHAR(50),
    segment           VARCHAR(10) NOT NULL,
    home_branch_id    VARCHAR(10) REFERENCES core.branches,
    registration_date DATE NOT NULL,
    phone             VARCHAR(20),
    email             VARCHAR(120)
);

CREATE TABLE core.fx_rates (
    rate_month DATE        NOT NULL,
    currency   CHAR(3)     NOT NULL,
    rate_azn   NUMERIC(12, 4) NOT NULL,
    source     VARCHAR(30) NOT NULL,
    PRIMARY KEY (rate_month, currency)
);

CREATE TABLE core.accounts (
    account_id   VARCHAR(12) PRIMARY KEY,
    customer_id  VARCHAR(12) NOT NULL REFERENCES core.customers,
    product_type VARCHAR(20) NOT NULL,
    currency     CHAR(3)     NOT NULL,
    open_date    DATE        NOT NULL,
    close_date   DATE,
    balance      NUMERIC(16, 2) NOT NULL
);

CREATE TABLE core.loans (
    loan_id            VARCHAR(12) PRIMARY KEY,
    customer_id        VARCHAR(12) NOT NULL REFERENCES core.customers,
    branch_id          VARCHAR(10) NOT NULL REFERENCES core.branches,
    product            VARCHAR(20) NOT NULL,
    currency           CHAR(3)     NOT NULL,
    principal_amount   NUMERIC(16, 2) NOT NULL CHECK (principal_amount > 0),
    principal_azn      NUMERIC(16, 2) NOT NULL,
    interest_rate      NUMERIC(5, 2) NOT NULL,
    rate_imputed       BOOLEAN NOT NULL DEFAULT FALSE,
    term_months        SMALLINT NOT NULL,
    issue_date         DATE NOT NULL,
    status             VARCHAR(10) NOT NULL
);

CREATE TABLE core.loan_balances (
    loan_id          VARCHAR(12) NOT NULL REFERENCES core.loans,
    snapshot_date    DATE NOT NULL,
    outstanding_azn  NUMERIC(16, 2) NOT NULL,
    days_past_due    SMALLINT NOT NULL,
    dpd_bucket       VARCHAR(10) NOT NULL,
    PRIMARY KEY (loan_id, snapshot_date)
);

CREATE TABLE core.transactions (
    txn_id      VARCHAR(12) PRIMARY KEY,
    account_id  VARCHAR(12) NOT NULL REFERENCES core.accounts,
    txn_ts      TIMESTAMP NOT NULL,
    txn_date    DATE NOT NULL,
    txn_type    VARCHAR(10) NOT NULL,
    channel     VARCHAR(10) NOT NULL,
    amount      NUMERIC(16, 2) NOT NULL CHECK (amount > 0),
    currency    CHAR(3) NOT NULL,
    amount_azn  NUMERIC(16, 2) NOT NULL
);

CREATE INDEX ix_txn_date ON core.transactions (txn_date);
CREATE INDEX ix_txn_account ON core.transactions (account_id);
CREATE INDEX ix_lb_snapshot ON core.loan_balances (snapshot_date);
CREATE INDEX ix_loans_customer ON core.loans (customer_id);

CREATE TABLE IF NOT EXISTS dq.issues (
    run_id      VARCHAR(20) NOT NULL,
    table_name  VARCHAR(40) NOT NULL,
    rule        VARCHAR(60) NOT NULL,
    severity    VARCHAR(10) NOT NULL,   -- REJECT = row excluded, WARN = row kept/fixed
    record_key  VARCHAR(40),
    detail      TEXT,
    logged_at   TIMESTAMP NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS dq.check_results (
    run_id      VARCHAR(20) NOT NULL,
    check_name  VARCHAR(80) NOT NULL,
    dimension   VARCHAR(20) NOT NULL,   -- completeness, uniqueness, validity, consistency, timeliness
    metric      NUMERIC(18, 4),
    threshold   NUMERIC(18, 4),
    passed      BOOLEAN NOT NULL,
    checked_at  TIMESTAMP NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS dq.etl_runs (
    run_id       VARCHAR(20) PRIMARY KEY,
    started_at   TIMESTAMP NOT NULL,
    finished_at  TIMESTAMP,
    rows_staged  INTEGER,
    rows_loaded  INTEGER,
    rows_rejected INTEGER
);
