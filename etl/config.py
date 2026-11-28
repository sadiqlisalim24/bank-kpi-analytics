import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

DATABASE_URL = os.getenv("DATABASE_URL", "postgresql+psycopg2://bank:bank@localhost:5433/bankdw")
RAW_DIR = ROOT / "data" / "raw"
SQL_DIR = ROOT / "sql"
CBAR_URL = "https://www.cbar.az/currencies/{date}.xml"
FX_CACHE = RAW_DIR / "fx_rates_cbar.csv"
REPORTING_START = "2024-11-01"
FX_START = "2022-12-01"  # loans issued before the reporting window need historical rates
REPORTING_END = "2026-10-31"
