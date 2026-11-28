-- Oracle PL/SQL version of the KPI snapshot logic (same tables as the PostgreSQL warehouse,
-- schema prefixes removed). Tested on Oracle Database 23ai Free.

CREATE TABLE kpi_snapshot (
    kpi_month     DATE          NOT NULL,
    kpi_code      VARCHAR2(30)  NOT NULL,
    kpi_value     NUMBER(20, 4),
    calculated_at TIMESTAMP     DEFAULT SYSTIMESTAMP NOT NULL,
    CONSTRAINT pk_kpi_snapshot PRIMARY KEY (kpi_month, kpi_code)
);

CREATE OR REPLACE PACKAGE kpi_pkg AS
    c_npl_dpd CONSTANT PLS_INTEGER := 90;

    FUNCTION npl_ratio(p_month IN DATE) RETURN NUMBER;
    FUNCTION portfolio_azn(p_month IN DATE) RETURN NUMBER;
    PROCEDURE save_kpi(p_month IN DATE, p_code IN VARCHAR2, p_value IN NUMBER);
    PROCEDURE refresh_month(p_month IN DATE);
    PROCEDURE refresh_range(p_from IN DATE, p_to IN DATE);
END kpi_pkg;
/

CREATE OR REPLACE PACKAGE BODY kpi_pkg AS

    FUNCTION portfolio_azn(p_month IN DATE) RETURN NUMBER IS
        v_total NUMBER;
    BEGIN
        SELECT SUM(outstanding_azn) INTO v_total
          FROM loan_balances
         WHERE TRUNC(snapshot_date, 'MM') = TRUNC(p_month, 'MM');
        RETURN v_total;
    END portfolio_azn;

    FUNCTION npl_ratio(p_month IN DATE) RETURN NUMBER IS
        v_total NUMBER;
        v_npl   NUMBER;
    BEGIN
        SELECT SUM(outstanding_azn),
               SUM(CASE WHEN days_past_due > c_npl_dpd THEN outstanding_azn ELSE 0 END)
          INTO v_total, v_npl
          FROM loan_balances
         WHERE TRUNC(snapshot_date, 'MM') = TRUNC(p_month, 'MM');
        IF NVL(v_total, 0) = 0 THEN
            RETURN NULL;
        END IF;
        RETURN ROUND(v_npl / v_total, 4);
    END npl_ratio;

    PROCEDURE save_kpi(p_month IN DATE, p_code IN VARCHAR2, p_value IN NUMBER) IS
    BEGIN
        MERGE INTO kpi_snapshot t
        USING (SELECT TRUNC(p_month, 'MM') AS kpi_month, p_code AS kpi_code, p_value AS kpi_value FROM dual) s
           ON (t.kpi_month = s.kpi_month AND t.kpi_code = s.kpi_code)
         WHEN MATCHED THEN UPDATE SET t.kpi_value = s.kpi_value, t.calculated_at = SYSTIMESTAMP
         WHEN NOT MATCHED THEN INSERT (kpi_month, kpi_code, kpi_value) VALUES (s.kpi_month, s.kpi_code, s.kpi_value);
    END save_kpi;

    PROCEDURE refresh_month(p_month IN DATE) IS
        v_from DATE := TRUNC(p_month, 'MM');
        v_to   DATE := ADD_MONTHS(TRUNC(p_month, 'MM'), 1);
        v_txn_volume NUMBER;
        v_active     NUMBER;
        v_digital    NUMBER;
        v_disbursed  NUMBER;
    BEGIN
        SELECT SUM(t.amount_azn),
               COUNT(DISTINCT a.customer_id),
               ROUND(SUM(CASE WHEN t.channel IN ('Mobile', 'Internet') THEN 1 ELSE 0 END) / NULLIF(COUNT(*), 0), 4)
          INTO v_txn_volume, v_active, v_digital
          FROM transactions t
          JOIN accounts a ON a.account_id = t.account_id
         WHERE t.txn_date >= v_from AND t.txn_date < v_to;

        SELECT NVL(SUM(principal_azn), 0) INTO v_disbursed
          FROM loans WHERE issue_date >= v_from AND issue_date < v_to;

        save_kpi(v_from, 'TXN_VOLUME_AZN',   v_txn_volume);
        save_kpi(v_from, 'ACTIVE_CUSTOMERS', v_active);
        save_kpi(v_from, 'DIGITAL_SHARE',    v_digital);
        save_kpi(v_from, 'DISBURSED_AZN',    v_disbursed);
        save_kpi(v_from, 'PORTFOLIO_AZN',    portfolio_azn(v_from));
        save_kpi(v_from, 'NPL_RATIO',        npl_ratio(v_from));
    EXCEPTION
        WHEN OTHERS THEN
            DBMS_OUTPUT.PUT_LINE('KPI refresh failed for ' || TO_CHAR(v_from, 'YYYY-MM') || ': ' || SQLERRM);
            RAISE;
    END refresh_month;

    PROCEDURE refresh_range(p_from IN DATE, p_to IN DATE) IS
        v_month DATE := TRUNC(p_from, 'MM');
    BEGIN
        WHILE v_month <= TRUNC(p_to, 'MM') LOOP
            refresh_month(v_month);
            v_month := ADD_MONTHS(v_month, 1);
        END LOOP;
        COMMIT;
    END refresh_range;

END kpi_pkg;
/

-- Usage:
-- EXEC kpi_pkg.refresh_range(DATE '2024-11-01', DATE '2026-10-01');
-- SELECT * FROM kpi_snapshot WHERE kpi_code = 'NPL_RATIO' ORDER BY kpi_month;
