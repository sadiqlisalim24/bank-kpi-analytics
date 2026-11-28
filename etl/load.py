import io

import pandas as pd
from sqlalchemy import text


def copy_frame(engine, df: pd.DataFrame, table: str):
    """Bulk load with PostgreSQL COPY (much faster than INSERT for 100k+ rows)."""
    buf = io.StringIO()
    df.to_csv(buf, index=False, header=False, na_rep="\\N")
    buf.seek(0)
    cols = ", ".join(f'"{c}"' for c in df.columns)
    raw = engine.raw_connection()
    try:
        with raw.cursor() as cur:
            cur.copy_expert(f"COPY {table} ({cols}) FROM STDIN WITH (FORMAT csv, NULL '\\N')", buf)
        raw.commit()
    finally:
        raw.close()


def stage(engine, df: pd.DataFrame, name: str):
    """Land raw data as text columns, exactly as delivered by the source."""
    raw = df.astype("string")
    raw.head(0).to_sql(name, engine, schema="staging", if_exists="replace", index=False)
    copy_frame(engine, raw, f"staging.{name}")


def run_sql_file(engine, path):
    with engine.begin() as conn:
        conn.execute(text(path.read_text(encoding="utf-8")))
