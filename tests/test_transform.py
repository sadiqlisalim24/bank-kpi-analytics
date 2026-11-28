import pandas as pd
import pytest

from etl import transform
from etl.extract import parse_cbar_xml

AS_OF = pd.Timestamp("2026-10-31")


def test_normalize_city_variants():
    for raw in ["Baki", "BAKU", "baku ", "Bakı"]:
        assert transform.normalize_city(raw) == "Bakı"
    assert transform.normalize_city("Ganja") == "Gəncə"
    assert transform.normalize_city(None) is None


@pytest.mark.parametrize("birth,expected", [("2005-01-01", "18-24"), ("1990-06-01", "35-44"), ("1950-01-01", "65+")])
def test_age_group(birth, expected):
    assert transform.age_group(pd.Timestamp(birth), AS_OF) == expected


def test_age_group_missing():
    assert transform.age_group(pd.NaT, AS_OF) == "Unknown"


def customers_raw():
    base = {"gender": "M", "segment": "Retail", "homeBranch": "BR01", "registrationDate": "2025-01-01", "phone": "+994501234567"}
    return pd.DataFrame([
        {**base, "customerId": "C1", "fullName": "  ƏLI MƏMMƏDOV ", "birthDate": "1990-01-01", "city": "Baki", "email": "a@mail.az"},
        {**base, "customerId": "C1", "fullName": "Əli Məmmədov", "birthDate": "1990-01-01", "city": "Bakı", "email": "a@mail.az"},
        {**base, "customerId": "C2", "fullName": "Leyla Quliyeva", "birthDate": None, "city": "Gence", "email": "invalid-email"},
    ])


def test_clean_customers_rules():
    issues = transform.IssueLog()
    df = transform.clean_customers(customers_raw(), issues, AS_OF)
    assert list(df["customer_id"]) == ["C1", "C2"]
    assert df.loc[df.customer_id == "C1", "full_name"].item() == "Əli Məmmədov"
    assert set(df["city"]) == {"Bakı", "Gəncə"}
    assert df.loc[df.customer_id == "C2", "email"].isna().all()
    rules = {r["rule"] for r in issues.rows}
    assert {"duplicate_customer_id", "invalid_email", "missing_birth_date", "city_spelling_variant", "name_whitespace_case"} <= rules


def fx():
    return pd.DataFrame({"rate_month": [pd.Timestamp("2026-10-01").date()] * 2, "currency": ["AZN", "USD"], "rate_azn": [1.0, 1.7]})


def test_clean_transactions_rejects_bad_rows():
    accounts = pd.DataFrame({"account_id": ["A1"]})
    raw = pd.DataFrame({
        "txn_id": ["T1", "T1", "T2", "T3", "T4"],
        "account_id": ["A1", "A1", "A1", "A9", "A1"],
        "txn_ts": ["2026-10-05 10:00:00"] * 5,
        "txn_type": ["POS"] * 5, "channel": ["Mobile"] * 5,
        "amount": ["10", "10", "-5", "20", "100"],
        "currency": ["AZN", "AZN", "AZN", "AZN", "USD"],
    })
    issues = transform.IssueLog()
    out = transform.clean_transactions(raw, accounts, fx(), issues)
    assert list(out["txn_id"]) == ["T1", "T4"]
    assert out.loc[out.txn_id == "T4", "amount_azn"].item() == pytest.approx(170.0)
    assert {r["rule"] for r in issues.rows} == {"duplicate_txn_id", "non_positive_amount", "unknown_account"}


def test_clean_loans_imputes_rate_and_rejects_invalid():
    customers = pd.DataFrame({"customer_id": ["C1"]})
    raw = pd.DataFrame({
        "loan_id": ["L1", "L2", "L3", "L4"], "customer_id": ["C1"] * 4, "branch_id": ["BR01"] * 4,
        "product": ["Consumer"] * 4, "currency": ["AZN"] * 4,
        "principal_amount": ["1000", "2000", "-50", "500"], "interest_rate": ["20", None, "18", "22"],
        "term_months": ["12"] * 4, "issue_date": ["2026-10-01", "2026-10-02", "2026-10-03", "2027-01-01"],
        "status": ["Active"] * 4,
    })
    issues = transform.IssueLog()
    out = transform.clean_loans(raw, customers, fx(), issues, AS_OF)
    assert list(out["loan_id"]) == ["L1", "L2"]
    assert out.loc[out.loan_id == "L2", "interest_rate"].item() == 20
    assert out.loc[out.loan_id == "L2", "rate_imputed"].item()


def test_dpd_bucket():
    assert list(transform.dpd_bucket(pd.Series([0, 15, 45, 75, 120]))) == ["Current", "1-30", "31-60", "61-90", "90+"]


def test_parse_cbar_xml():
    xml = """<ValCurs><ValType Type="Xarici valyutalar">
      <Valute Code="USD"><Nominal>1</Nominal><Name>ABŞ dolları</Name><Value>1.7</Value></Valute>
      <Valute Code="RUB"><Nominal>100</Nominal><Name>Rubl</Name><Value>2.1</Value></Valute>
      <Valute Code="EUR"><Nominal>1</Nominal><Name>Avro</Name><Value>1.98</Value></Valute>
    </ValType></ValCurs>"""
    assert parse_cbar_xml(xml) == {"USD": 1.7, "EUR": 1.98}
    assert parse_cbar_xml(xml, ("RUB",)) == {"RUB": pytest.approx(0.021)}
