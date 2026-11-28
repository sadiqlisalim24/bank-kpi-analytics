"""Readers for each source system format: JSON (CRM API), XML (branch registry, CBAR API), CSV (core banking)."""
import json
import logging
import xml.etree.ElementTree as ET

import pandas as pd
import requests

from etl.config import CBAR_URL, FX_CACHE, FX_START, RAW_DIR, REPORTING_END

log = logging.getLogger(__name__)


def read_customers_json(path=RAW_DIR / "customers.json") -> pd.DataFrame:
    payload = json.loads(path.read_text(encoding="utf-8"))
    df = pd.json_normalize(payload["data"])
    log.info("customers.json: %s records (header count %s)", len(df), payload["count"])
    return df.rename(columns={"contact.phone": "phone", "contact.email": "email"})


def read_branches_xml(path=RAW_DIR / "branches.xml") -> pd.DataFrame:
    root = ET.parse(path).getroot()
    rows = [
        {
            "branch_id": b.get("id"),
            "branch_name": b.findtext("Name"),
            "city": b.findtext("City"),
            "region": b.findtext("Region"),
            "opened_date": b.findtext("OpenedDate"),
        }
        for b in root.iter("Branch")
    ]
    return pd.DataFrame(rows)


def read_csv(name: str) -> pd.DataFrame:
    return pd.read_csv(RAW_DIR / name, dtype=str)


def parse_cbar_xml(xml_text: str, currencies=("USD", "EUR")) -> dict:
    root = ET.fromstring(xml_text)
    out = {}
    for v in root.iter("Valute"):
        code = v.get("Code")
        if code in currencies:
            nominal = float(v.findtext("Nominal").split()[0])
            out[code] = float(v.findtext("Value")) / nominal
    return out


def fetch_fx_rates(start=FX_START, end=REPORTING_END, timeout=10) -> pd.DataFrame:
    """Month-end official rates from the Central Bank of Azerbaijan (CBAR) XML API.

    Falls back to the cached CSV when the API is unreachable, so the pipeline also runs offline.
    """
    months = pd.date_range(start, end, freq="ME")
    rows = []
    try:
        for m in months:
            resp = requests.get(CBAR_URL.format(date=m.strftime("%d.%m.%Y")), timeout=timeout)
            resp.raise_for_status()
            for cur, rate in parse_cbar_xml(resp.text).items():
                rows.append({"rate_month": m.date().replace(day=1), "currency": cur, "rate_azn": rate, "source": "CBAR API"})
        df = pd.DataFrame(rows)
        df.to_csv(FX_CACHE, index=False)
        log.info("Fetched %s FX rates from CBAR API", len(df))
    except (requests.RequestException, ET.ParseError) as exc:
        log.warning("CBAR API unavailable (%s); using cache %s", exc, FX_CACHE.name)
        df = pd.read_csv(FX_CACHE, parse_dates=["rate_month"])
        df["rate_month"] = df["rate_month"].dt.date
        df["source"] = "CBAR cache"
    azn = pd.DataFrame({"rate_month": [m.date().replace(day=1) for m in months], "currency": "AZN", "rate_azn": 1.0, "source": "base"})
    return pd.concat([df, azn], ignore_index=True)
