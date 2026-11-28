-- PL/pgSQL: persist monthly KPI snapshots so reported figures stay reproducible (audit trail).
-- An equivalent Oracle PL/SQL package is in sql/oracle/kpi_pkg.sql.

CREATE TABLE IF NOT EXISTS mart.kpi_snapshot (
    kpi_month    DATE        NOT NULL,
    kpi_code     VARCHAR(30) NOT NULL,
    kpi_value    NUMERIC(20, 4),
    calculated_at TIMESTAMP  NOT NULL DEFAULT now(),
    PRIMARY KEY (kpi_month, kpi_code)
);

CREATE OR REPLACE FUNCTION mart.calc_npl_ratio(p_month DATE)
RETURNS NUMERIC LANGUAGE plpgsql STABLE AS $$
DECLARE
    v_total NUMERIC;
    v_npl   NUMERIC;
BEGIN
    SELECT sum(outstanding_azn), sum(outstanding_azn) FILTER (WHERE days_past_due > 90)
      INTO v_total, v_npl
      FROM core.loan_balances
     WHERE date_trunc('month', snapshot_date) = date_trunc('month', p_month);
    IF v_total IS NULL OR v_total = 0 THEN
        RETURN NULL;
    END IF;
    RETURN round(coalesce(v_npl, 0) / v_total, 4);
END;
$$;

CREATE OR REPLACE PROCEDURE mart.refresh_kpi_snapshots()
LANGUAGE plpgsql AS $$
DECLARE
    r RECORD;
BEGIN
    REFRESH MATERIALIZED VIEW mart.monthly_kpi;
    FOR r IN SELECT * FROM mart.monthly_kpi LOOP
        INSERT INTO mart.kpi_snapshot (kpi_month, kpi_code, kpi_value)
        VALUES (r.month, 'NEW_CUSTOMERS',    r.new_customers),
               (r.month, 'ACTIVE_CUSTOMERS', r.active_customers),
               (r.month, 'TXN_VOLUME_AZN',   r.txn_volume_azn),
               (r.month, 'DIGITAL_SHARE',    r.digital_share),
               (r.month, 'DISBURSED_AZN',    r.disbursed_azn),
               (r.month, 'PORTFOLIO_AZN',    r.portfolio_azn),
               (r.month, 'NPL_RATIO',        mart.calc_npl_ratio(r.month)),
               (r.month, 'PAR30_RATIO',      r.par30_ratio)
        ON CONFLICT (kpi_month, kpi_code)
        DO UPDATE SET kpi_value = EXCLUDED.kpi_value, calculated_at = now();
    END LOOP;
END;
$$;
