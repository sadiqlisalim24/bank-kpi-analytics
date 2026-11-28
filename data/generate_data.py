"""Generate synthetic banking source-system extracts.

Each file imitates a different source system:
  customers.json  - CRM REST API export (JSON)
  branches.xml    - branch registry (XML)
  accounts.csv    - core banking accounts
  loans.csv       - core banking loan contracts
  loan_balances_monthly.csv - month-end loan snapshots (DPD, outstanding)
  transactions.csv - card / payment processing

Realistic data quality issues are injected on purpose (duplicates, missing
values, inconsistent spelling, invalid amounts, orphan keys) so the ETL and
data-quality layers have something to detect.
"""
import json
import random
import xml.etree.ElementTree as ET
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

SEED = 42
RAW = Path(__file__).resolve().parent / "raw"
START = date(2024, 11, 1)
END = date(2026, 10, 31)
N_CUSTOMERS = 12_000
N_TRANSACTIONS = 400_000

rng = np.random.default_rng(SEED)
random.seed(SEED)

BRANCHES = [
    ("BR01", "Nərimanov", "Bakı", "Bakı", "2010-03-01"),
    ("BR02", "Nəsimi", "Bakı", "Bakı", "2008-06-15"),
    ("BR03", "Yasamal", "Bakı", "Bakı", "2012-09-01"),
    ("BR04", "Xətai", "Bakı", "Bakı", "2014-02-10"),
    ("BR05", "Sumqayıt", "Sumqayıt", "Abşeron", "2011-05-20"),
    ("BR06", "Gəncə", "Gəncə", "Gəncə-Daşkəsən", "2009-11-11"),
    ("BR07", "Mingəçevir", "Mingəçevir", "Mərkəzi Aran", "2015-04-01"),
    ("BR08", "Lənkəran", "Lənkəran", "Lənkəran-Astara", "2016-07-07"),
    ("BR09", "Şəki", "Şəki", "Şəki-Zaqatala", "2017-03-15"),
    ("BR10", "Quba", "Quba", "Quba-Xaçmaz", "2018-10-01"),
]
BRANCH_WEIGHTS = np.array([16, 18, 12, 12, 9, 10, 6, 6, 5, 6], dtype=float)
BRANCH_WEIGHTS /= BRANCH_WEIGHTS.sum()

# Spelling variants as they appear in a poorly validated CRM
CITY_VARIANTS = {
    "Bakı": ["Bakı", "Baki", "BAKU", "baku ", "Bakı"],
    "Sumqayıt": ["Sumqayıt", "Sumqayit"],
    "Gəncə": ["Gəncə", "Gence", "Ganja"],
}

FIRST_M = ["Əli", "Elvin", "Rəşad", "Tural", "Orxan", "Kamran", "Murad", "Nihad", "Ramil", "Səlim", "Fərid", "Emil"]
FIRST_F = ["Aysel", "Leyla", "Nigar", "Günel", "Səbinə", "Aynur", "Lalə", "Nərmin", "Fidan", "Könül", "Ülviyyə", "Sevinc"]
LAST = ["Məmmədov", "Əliyev", "Həsənov", "Hüseynov", "Quliyev", "İsmayılov", "Abbasov", "Rzayev", "Kərimov", "Sadiqli", "Cəfərov", "Babayev"]

LOAN_PRODUCTS = {
    # product: (share, min, max, rate range, terms, base PD)
    "Consumer": (0.45, 500, 15_000, (16, 28), [12, 24, 36], 0.075),
    "Credit card": (0.25, 300, 5_000, (24, 32), [12], 0.09),
    "Auto": (0.10, 8_000, 45_000, (13, 19), [36, 48, 60], 0.04),
    "Mortgage": (0.08, 40_000, 180_000, (8, 12), [120, 180, 240], 0.02),
    "SME": (0.12, 10_000, 120_000, (14, 22), [24, 36, 48], 0.06),
}


def rand_dates(n, start, end):
    days = (end - start).days
    return [start + timedelta(days=int(d)) for d in rng.integers(0, days + 1, n)]


def month_ends(start, end):
    return [d.date() for d in pd.date_range(start, end, freq="ME")]


def make_branches():
    root = ET.Element("Branches", source="BranchRegistry", exported=str(END))
    for bid, name, city, region, opened in BRANCHES:
        b = ET.SubElement(root, "Branch", id=bid)
        ET.SubElement(b, "Name").text = name
        ET.SubElement(b, "City").text = city
        ET.SubElement(b, "Region").text = region
        ET.SubElement(b, "OpenedDate").text = opened
    ET.indent(root)
    ET.ElementTree(root).write(RAW / "branches.xml", encoding="utf-8", xml_declaration=True)


def make_customers():
    ids = [f"C{100000 + i}" for i in range(N_CUSTOMERS)]
    gender = rng.choice(["M", "F"], N_CUSTOMERS)
    branch_idx = rng.choice(len(BRANCHES), N_CUSTOMERS, p=BRANCH_WEIGHTS)
    segment = rng.choice(["Retail", "SME", "VIP"], N_CUSTOMERS, p=[0.86, 0.10, 0.04])
    # Two thirds of the customer base existed before the analysis window
    reg_old = rand_dates(N_CUSTOMERS, date(2015, 1, 1), START - timedelta(days=1))
    reg_new = rand_dates(N_CUSTOMERS, START, END)
    is_new = rng.random(N_CUSTOMERS) < 0.33
    records = []
    for i, cid in enumerate(ids):
        g = gender[i]
        first = random.choice(FIRST_M if g == "M" else FIRST_F)
        last = random.choice(LAST) + ("a" if g == "F" else "")
        city = BRANCHES[branch_idx[i]][2]
        city_raw = random.choice(CITY_VARIANTS.get(city, [city]))
        birth = date(1950, 1, 1) + timedelta(days=int(rng.integers(0, 365 * 55)))
        rec = {
            "customerId": cid,
            "fullName": f"{first} {last}",
            "gender": g,
            "birthDate": birth.isoformat(),
            "city": city_raw,
            "segment": segment[i],
            "homeBranch": BRANCHES[branch_idx[i]][0],
            "registrationDate": (reg_new[i] if is_new[i] else reg_old[i]).isoformat(),
            "contact": {
                "phone": f"+99450{rng.integers(1000000, 9999999)}",
                "email": f"{first.lower()}.{cid.lower()}@mail.az",
            },
        }
        r = rng.random()
        if r < 0.02:
            rec["birthDate"] = None
        elif r < 0.03:
            rec["contact"]["email"] = "invalid-email"
        elif r < 0.035:
            rec["fullName"] = "  " + rec["fullName"].upper() + " "
        records.append(rec)
    # Duplicate records exported twice by the CRM API
    dups = random.sample(records, 60)
    records.extend(json.loads(json.dumps(dups)))
    random.shuffle(records)
    payload = {"source": "CRM API v2", "exportedAt": f"{END}T23:59:00", "count": len(records), "data": records}
    (RAW / "customers.json").write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
    df = pd.DataFrame(records).drop_duplicates("customerId")
    return df[["customerId", "segment", "homeBranch", "registrationDate"]]


def make_accounts(customers):
    rows = []
    aid = 500000
    for c in customers.itertuples():
        reg = date.fromisoformat(c.registrationDate)
        n_acc = 1 + int(rng.poisson(0.6))
        for k in range(n_acc):
            product = "Current" if k == 0 else rng.choice(["Card", "Deposit", "Current"], p=[0.5, 0.35, 0.15])
            currency = rng.choice(["AZN", "USD", "EUR"], p=[0.82, 0.14, 0.04])
            opened = reg + timedelta(days=int(rng.integers(0, 120)))
            if opened > END:
                opened = reg
            scale = {"Retail": 1, "SME": 6, "VIP": 15}[c.segment]
            balance = round(float(rng.lognormal(6.5, 1.1)) * scale * (8 if product == "Deposit" else 1), 2)
            closed = None
            if rng.random() < 0.06:
                closed = (opened + timedelta(days=int(rng.integers(30, 600)))).isoformat()
                balance = 0.0
            rows.append([f"A{aid}", c.customerId, product, currency, opened.isoformat(), closed, balance])
            aid += 1
    df = pd.DataFrame(rows, columns=["account_id", "customer_id", "product_type", "currency", "open_date", "close_date", "balance"])
    # inconsistent currency codes from a legacy module
    idx = df.sample(frac=0.01, random_state=SEED).index
    df.loc[idx, "currency"] = df.loc[idx, "currency"].str.lower()
    df.to_csv(RAW / "accounts.csv", index=False)
    return df


def make_loans(customers):
    products = list(LOAN_PRODUCTS)
    shares = np.array([LOAN_PRODUCTS[p][0] for p in products])
    borrowers = customers.sample(frac=0.42, random_state=SEED)
    rows, snaps = [], []
    lid = 900000
    me = month_ends(START, END)
    for c in borrowers.itertuples():
        n = 1 + int(rng.random() < 0.18)
        for _ in range(n):
            if c.segment == "SME":
                product = "SME"
            else:
                product = rng.choice(products[:4], p=shares[:4] / shares[:4].sum())
            _, lo, hi, (r1, r2), terms, pd_base = LOAN_PRODUCTS[product]
            principal = round(float(rng.uniform(lo, hi)), -1)
            rate = round(float(rng.uniform(r1, r2)), 1)
            term = int(rng.choice(terms))
            reg = max(date.fromisoformat(c.registrationDate), START - timedelta(days=700))
            issue = rand_dates(1, max(reg, START - timedelta(days=700)), END)[0]
            currency = "USD" if product == "Mortgage" and rng.random() < 0.3 else "AZN"
            # credit quality worsens slightly in 2026 and for young customers' consumer loans
            pd_loan = pd_base * (1.35 if issue.year == 2026 else 1.0) * (1.5 if c.segment == "Retail" and product == "Consumer" else 1)
            defaults = rng.random() < pd_loan
            default_month = int(rng.integers(3, 14)) if defaults else None
            status_final = "Active"
            dpd = 0
            for m_end in me:
                if m_end < issue:
                    continue
                age = (m_end.year - issue.year) * 12 + m_end.month - issue.month
                if age >= term:
                    status_final = "Closed"
                    break
                paid_share = age / term
                outstanding = round(principal * (1 - paid_share), 2)
                if defaults and age >= default_month:
                    dpd = min(30 * (age - default_month + 1), 360)
                    outstanding = round(principal * (1 - default_month / term), 2)
                elif rng.random() < 0.04:
                    dpd = int(rng.integers(1, 30))
                else:
                    dpd = 0
                snaps.append([f"L{lid}", m_end.isoformat(), outstanding, dpd])
            if status_final != "Closed" and dpd > 90:
                status_final = "Default"
            rows.append([f"L{lid}", c.customerId, c.homeBranch, product, currency, principal, rate, term, issue.isoformat(), status_final])
            lid += 1
    loans = pd.DataFrame(rows, columns=["loan_id", "customer_id", "branch_id", "product", "currency", "principal_amount", "interest_rate", "term_months", "issue_date", "status"])
    # data quality issues: missing rate, future issue date, negative principal
    bad = loans.sample(n=40, random_state=1).index
    loans.loc[bad[:15], "interest_rate"] = np.nan
    loans.loc[bad[15:25], "issue_date"] = "2027-03-01"
    loans.loc[bad[25:], "principal_amount"] *= -1
    loans.to_csv(RAW / "loans.csv", index=False)
    pd.DataFrame(snaps, columns=["loan_id", "snapshot_date", "outstanding_amount", "days_past_due"]).to_csv(
        RAW / "loan_balances_monthly.csv", index=False
    )


def make_transactions(accounts):
    acc = accounts[accounts["product_type"].isin(["Current", "Card"])].reset_index(drop=True)
    weights = rng.pareto(1.5, len(acc)) + 1
    weights /= weights.sum()
    picks = rng.choice(len(acc), N_TRANSACTIONS, p=weights)
    # growth trend + December seasonality + weekday effect
    days = pd.date_range(START, END, freq="D")
    t = np.arange(len(days))
    day_w = (1 + t / len(days) * 0.6) * np.where(days.month == 12, 1.35, 1.0) * np.where(days.dayofweek >= 5, 0.8, 1.05)
    day_w /= day_w.sum()
    txn_days = rng.choice(days, N_TRANSACTIONS, p=day_w)
    txn_type = rng.choice(["POS", "ATM", "Transfer", "Payment", "Deposit"], N_TRANSACTIONS, p=[0.42, 0.18, 0.2, 0.14, 0.06])
    progress = (pd.DatetimeIndex(txn_days) - pd.Timestamp(START)).days / len(days)
    p_digital = 0.45 + 0.25 * progress
    u = rng.random(N_TRANSACTIONS)
    channel = np.where(txn_type == "ATM", "ATM", np.where(u < p_digital, np.where(u < p_digital * 0.75, "Mobile", "Internet"), "Branch"))
    base = {"POS": 3.3, "ATM": 4.6, "Transfer": 5.2, "Payment": 4.0, "Deposit": 5.8}
    amount = np.round([rng.lognormal(base[x], 0.9) for x in txn_type], 2)
    df = pd.DataFrame({
        "txn_id": [f"T{10_000_000 + i}" for i in range(N_TRANSACTIONS)],
        "account_id": acc.loc[picks, "account_id"].values,
        "txn_ts": [pd.Timestamp(d) + pd.Timedelta(seconds=int(s)) for d, s in zip(txn_days, rng.integers(6 * 3600, 23 * 3600, N_TRANSACTIONS))],
        "txn_type": txn_type,
        "channel": channel,
        "amount": amount,
        "currency": acc.loc[picks, "currency"].str.upper().values,
    })
    df = df.sort_values("txn_ts").reset_index(drop=True)
    neg = df.sample(n=120, random_state=2).index
    df.loc[neg, "amount"] *= -1
    orphan = df.sample(n=80, random_state=3).index
    df.loc[orphan, "account_id"] = "A000000"
    df = pd.concat([df, df.sample(n=150, random_state=4)])  # duplicated messages from the processing queue
    df.to_csv(RAW / "transactions.csv", index=False)


def main():
    RAW.mkdir(parents=True, exist_ok=True)
    make_branches()
    customers = make_customers()
    accounts = make_accounts(customers)
    make_loans(customers)
    make_transactions(accounts)
    for f in sorted(RAW.iterdir()):
        print(f"{f.name:32s} {f.stat().st_size / 1e6:6.1f} MB")


if __name__ == "__main__":
    main()
