"""Cleaning and business rules. Every rule that changes or rejects data logs an issue for the DQ layer."""
import re
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

EMAIL_RE = re.compile(r"^[\w.+-]+@[\w-]+\.[\w.]+$")
CITY_MAP = {
    "baki": "Bakı", "bakı": "Bakı", "baku": "Bakı",
    "sumqayit": "Sumqayıt", "sumqayıt": "Sumqayıt",
    "gence": "Gəncə", "gəncə": "Gəncə", "ganja": "Gəncə",
}
VALID_CURRENCIES = {"AZN", "USD", "EUR"}


@dataclass
class IssueLog:
    rows: list = field(default_factory=list)

    def add(self, table, rule, severity, keys, detail=""):
        for k in keys:
            self.rows.append({"table_name": table, "rule": rule, "severity": severity, "record_key": str(k), "detail": detail})

    def frame(self, run_id):
        df = pd.DataFrame(self.rows, columns=["table_name", "rule", "severity", "record_key", "detail"])
        df.insert(0, "run_id", run_id)
        return df


def normalize_city(value):
    if value is None or (isinstance(value, float) and np.isnan(value)):
        return None
    key = str(value).strip().lower()
    return CITY_MAP.get(key, str(value).strip().title())


def age_group(birth, as_of):
    if pd.isna(birth):
        return "Unknown"
    age = (as_of - birth).days // 365
    for limit, label in [(25, "18-24"), (35, "25-34"), (45, "35-44"), (55, "45-54"), (65, "55-64")]:
        if age < limit:
            return label
    return "65+"


def clean_customers(raw: pd.DataFrame, issues: IssueLog, as_of: pd.Timestamp) -> pd.DataFrame:
    df = raw.copy()
    dup = df.duplicated("customerId", keep="first")
    issues.add("customers", "duplicate_customer_id", "REJECT", df.loc[dup, "customerId"], "duplicate record in CRM export")
    df = df[~dup]

    df["full_name"] = df["fullName"].str.strip().str.title()
    changed = df["full_name"] != df["fullName"]
    issues.add("customers", "name_whitespace_case", "WARN", df.loc[changed, "customerId"], "trimmed / title-cased")

    df["city_clean"] = df["city"].map(normalize_city)
    changed = df["city_clean"] != df["city"]
    issues.add("customers", "city_spelling_variant", "WARN", df.loc[changed, "customerId"], "standardized city name")

    bad_email = ~df["email"].fillna("").str.match(EMAIL_RE)
    issues.add("customers", "invalid_email", "WARN", df.loc[bad_email, "customerId"], "email set to NULL")
    df.loc[bad_email, "email"] = None

    df["birth_date"] = pd.to_datetime(df["birthDate"], errors="coerce")
    issues.add("customers", "missing_birth_date", "WARN", df.loc[df["birth_date"].isna(), "customerId"])
    df["age_group"] = [age_group(b, as_of) for b in df["birth_date"]]

    return pd.DataFrame({
        "customer_id": df["customerId"],
        "full_name": df["full_name"],
        "gender": df["gender"],
        "birth_date": df["birth_date"].dt.date,
        "age_group": df["age_group"],
        "city": df["city_clean"],
        "segment": df["segment"],
        "home_branch_id": df["homeBranch"],
        "registration_date": pd.to_datetime(df["registrationDate"]).dt.date,
        "phone": df["phone"],
        "email": df["email"],
    })


def clean_accounts(raw: pd.DataFrame, customers: pd.DataFrame, issues: IssueLog) -> pd.DataFrame:
    df = raw.copy()
    upper = df["currency"].str.upper()
    issues.add("accounts", "currency_code_case", "WARN", df.loc[upper != df["currency"], "account_id"], "upper-cased")
    df["currency"] = upper
    bad = ~df["currency"].isin(VALID_CURRENCIES) | ~df["customer_id"].isin(customers["customer_id"])
    issues.add("accounts", "invalid_currency_or_customer", "REJECT", df.loc[bad, "account_id"])
    df = df[~bad]
    df["balance"] = df["balance"].astype(float)
    df["open_date"] = pd.to_datetime(df["open_date"]).dt.date
    df["close_date"] = pd.to_datetime(df["close_date"]).dt.date
    df["close_date"] = df["close_date"].astype(object).where(df["close_date"].notna(), None)
    return df


def add_fx(df: pd.DataFrame, date_col: str, fx: pd.DataFrame, amount_col: str, out_col: str) -> pd.DataFrame:
    month = pd.to_datetime(df[date_col]).dt.to_period("M").dt.to_timestamp().dt.date
    rates = fx.set_index(["rate_month", "currency"])["rate_azn"]
    keys = pd.MultiIndex.from_arrays([month, df["currency"]])
    df[out_col] = (df[amount_col].astype(float).values * rates.reindex(keys).values).round(2)
    return df


def clean_loans(raw, customers, fx, issues: IssueLog, as_of: pd.Timestamp) -> pd.DataFrame:
    df = raw.copy()
    df["principal_amount"] = df["principal_amount"].astype(float)
    df["interest_rate"] = pd.to_numeric(df["interest_rate"], errors="coerce")
    df["issue_date"] = pd.to_datetime(df["issue_date"])

    future = df["issue_date"] > as_of
    issues.add("loans", "issue_date_in_future", "REJECT", df.loc[future, "loan_id"])
    negative = df["principal_amount"] <= 0
    issues.add("loans", "non_positive_principal", "REJECT", df.loc[negative, "loan_id"])
    orphan = ~df["customer_id"].isin(customers["customer_id"])
    issues.add("loans", "unknown_customer", "REJECT", df.loc[orphan, "loan_id"])
    df = df[~(future | negative | orphan)].copy()

    missing = df["interest_rate"].isna()
    issues.add("loans", "missing_interest_rate", "WARN", df.loc[missing, "loan_id"], "imputed with product median")
    df["rate_imputed"] = missing
    df["interest_rate"] = df["interest_rate"].fillna(df.groupby("product")["interest_rate"].transform("median"))

    df["issue_date"] = df["issue_date"].dt.date
    fx_issue = fx.copy()
    df = add_fx(df, "issue_date", fx_issue, "principal_amount", "principal_azn")
    df["term_months"] = df["term_months"].astype(int)
    return df[["loan_id", "customer_id", "branch_id", "product", "currency", "principal_amount", "principal_azn",
               "interest_rate", "rate_imputed", "term_months", "issue_date", "status"]]


def dpd_bucket(dpd: pd.Series) -> pd.Series:
    return pd.cut(dpd, bins=[-1, 0, 30, 60, 90, 10_000], labels=["Current", "1-30", "31-60", "61-90", "90+"]).astype(str)


def clean_loan_balances(raw, loans, fx, issues: IssueLog) -> pd.DataFrame:
    df = raw.copy()
    orphan = ~df["loan_id"].isin(loans["loan_id"])
    issues.add("loan_balances", "snapshot_for_rejected_loan", "REJECT", df.loc[orphan, "loan_id"].unique())
    df = df[~orphan].merge(loans[["loan_id", "currency"]], on="loan_id")
    df["days_past_due"] = df["days_past_due"].astype(int)
    df = add_fx(df, "snapshot_date", fx, "outstanding_amount", "outstanding_azn")
    df["dpd_bucket"] = dpd_bucket(df["days_past_due"])
    df["snapshot_date"] = pd.to_datetime(df["snapshot_date"]).dt.date
    return df[["loan_id", "snapshot_date", "outstanding_azn", "days_past_due", "dpd_bucket"]]


def clean_transactions(raw, accounts, fx, issues: IssueLog) -> pd.DataFrame:
    df = raw.copy()
    dup = df.duplicated("txn_id", keep="first")
    issues.add("transactions", "duplicate_txn_id", "REJECT", df.loc[dup, "txn_id"], "duplicate message from processing queue")
    df = df[~dup].copy()
    df["amount"] = df["amount"].astype(float)
    neg = df["amount"] <= 0
    issues.add("transactions", "non_positive_amount", "REJECT", df.loc[neg, "txn_id"])
    orphan = ~df["account_id"].isin(accounts["account_id"])
    issues.add("transactions", "unknown_account", "REJECT", df.loc[orphan, "txn_id"])
    df = df[~(neg | orphan)].copy()
    df["txn_ts"] = pd.to_datetime(df["txn_ts"])
    df["txn_date"] = df["txn_ts"].dt.date
    return add_fx(df, "txn_date", fx, "amount", "amount_azn")[
        ["txn_id", "account_id", "txn_ts", "txn_date", "txn_type", "channel", "amount", "currency", "amount_azn"]
    ]
