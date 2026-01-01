# load.py
"""
Load staged air quality CSV into Supabase table `air_quality_data`.

Features:
- Creates table using DATABASE_URL if present (psycopg2 required).
- Batch insert (batch_size=200).
- Converts NaN -> NULL, datetimes -> ISO strings.
- Retries failed batches (2 retries).
- Prints summary of inserted rows.
"""

from __future__ import annotations
import os
import sys
import time
import json
from typing import List, Dict, Any, Optional

import pandas as pd
from dotenv import load_dotenv

# Optional imports (we'll handle missing gracefully)
try:
    from supabase import create_client  # supabase-py
except Exception:
    create_client = None

try:
    import psycopg2
    from psycopg2 import sql
except Exception:
    psycopg2 = None

load_dotenv()

# Config from environment
SUPABASE_URL = os.getenv("SUPABASE_URL")         # e.g. https://xyz.supabase.co
SUPABASE_KEY = os.getenv("SUPABASE_KEY")         # service_role or anon key with insert perms
DATABASE_URL = os.getenv("DATABASE_URL")         # optional direct Postgres URL for DDL (psycopg2)
BATCH_SIZE = int(os.getenv("BATCH_SIZE", "200"))
MAX_RETRIES = int(os.getenv("LOAD_MAX_RETRIES", "2"))
CSV_PATH = os.getenv("CSV_PATH", "data/staged/air_quality_transformed.csv")

TABLE_NAME = "air_quality_data"

DDL_CREATE = f"""
CREATE TABLE IF NOT EXISTS {TABLE_NAME} (
    id BIGSERIAL PRIMARY KEY,
    city TEXT,
    time TIMESTAMP,
    pm10 DOUBLE PRECISION,
    pm2_5 DOUBLE PRECISION,
    carbon_monoxide DOUBLE PRECISION,
    nitrogen_dioxide DOUBLE PRECISION,
    sulphur_dioxide DOUBLE PRECISION,
    ozone DOUBLE PRECISION,
    uv_index DOUBLE PRECISION,
    aqi_category TEXT,
    severity_score DOUBLE PRECISION,
    risk_flag TEXT,
    hour INTEGER
);
"""

def try_create_table_via_psycopg2():
    """Attempt to create table using DATABASE_URL. Optional; will skip if psycopg2 not installed."""
    if DATABASE_URL is None:
        print("DATABASE_URL not provided — skipping automatic DDL. Use Supabase SQL editor to create the table.")
        print("DDL to run:\n", DDL_CREATE)
        return

    if psycopg2 is None:
        print("psycopg2 not installed — cannot auto-create table. Install psycopg2-binary or run DDL in Supabase SQL editor.")
        print("DDL to run:\n", DDL_CREATE)
        return

    print("Attempting to create table via DATABASE_URL...")
    conn = None
    try:
        conn = psycopg2.connect(DATABASE_URL, sslmode="require")
        conn.autocommit = True
        cur = conn.cursor()
        cur.execute(DDL_CREATE)
        cur.close()
        print("DDL executed successfully (or table already exists).")
    except Exception as e:
        print("Failed to run DDL via psycopg2:", e)
        print("Please run the following DDL manually in Supabase SQL editor:\n", DDL_CREATE)
    finally:
        if conn:
            conn.close()


def _load_csv(path: str) -> pd.DataFrame:
    if not os.path.exists(path):
        raise FileNotFoundError(f"CSV file not found: {path}")
    df = pd.read_csv(path, parse_dates=["time"], infer_datetime_format=True)
    return df


def _prepare_records(df_chunk: pd.DataFrame) -> List[Dict[str, Any]]:
    """
    Convert DataFrame chunk to list of dicts suitable for .insert([...]) of supabase-py.
    - Convert NaN -> None
    - Convert pandas.Timestamp to ISO string (UTC) or None
    """
    df = df_chunk.copy()

    # Ensure columns exist (so missing columns don't crash)
    expected_cols = [
        "city", "time", "pm10", "pm2_5", "carbon_monoxide", "nitrogen_dioxide",
        "sulphur_dioxide", "ozone", "uv_index", "pm25_aqi_bucket", "severity_score", "risk_class", "hour"
    ]
    for c in expected_cols:
        if c not in df.columns:
            df[c] = None

    # map DataFrame column names to DB column names
    df = df.rename(columns={
        "pm25_aqi_bucket": "aqi_category",
        "risk_class": "risk_flag"
    })

    # Convert time to ISO strings. If timezone-aware, convert to UTC then isoformat.
    def to_iso(v):
        if pd.isna(v):
            return None
        if isinstance(v, pd.Timestamp):
            # convert to UTC and drop zone info for Postgres timestamp or keep ISO with timezone
            # We will use ISO format without offset (timezone-aware is ok too). Use .isoformat()
            try:
                if v.tzinfo is None:
                    return v.to_pydatetime().isoformat()
                else:
                    return v.tz_convert("UTC").isoformat()
            except Exception:
                return v.isoformat()
        # string fallback: return as-is
        return str(v)

    df["time"] = df["time"].apply(to_iso)

    # Replace NaN with None
    df = df.where(pd.notnull(df), None)

    # Select only columns that exist in DB (excluding 'id')
    db_cols = ["city", "time", "pm10", "pm2_5", "carbon_monoxide", "nitrogen_dioxide",
               "sulphur_dioxide", "ozone", "uv_index", "aqi_category", "severity_score", "risk_flag", "hour"]

    records = df[db_cols].to_dict(orient="records")
    return records


def _insert_batch_supabase(supabase_client, records: List[Dict[str, Any]]) -> Optional[str]:
    """
    Insert a batch using supabase client. Returns None on success, or error message string on failure.
    """
    try:
        res = supabase_client.table(TABLE_NAME).insert(records).execute()
        # supabase-py returns a dict-like response with 'error' in older versions or raises
        if hasattr(res, "error") and res.error:
            return str(res.error)
        # newer returns a tuple-like (data, count, status_code)? handle generic
        # If res contains status_code and error info:
        if isinstance(res, dict) and res.get("error"):
            return str(res.get("error"))
        # assume success
        return None
    except Exception as e:
        return str(e)


def load_csv_to_supabase(csv_path: str, batch_size: int = BATCH_SIZE, max_retries: int = MAX_RETRIES):
    # Validate supabase client availability
    if create_client is None:
        raise RuntimeError("supabase library not installed. Install supabase (supabase-py) to use this loader.")

    if SUPABASE_URL is None or SUPABASE_KEY is None:
        raise RuntimeError("SUPABASE_URL and SUPABASE_KEY environment variables must be set.")

    # create supabase client
    supabase = create_client(SUPABASE_URL, SUPABASE_KEY)

    # Try to create table via DATABASE_URL if available
    try_create_table_via_psycopg2()

    # load CSV
    df = _load_csv(csv_path)
    total_rows = len(df)
    if total_rows == 0:
        print("No rows to load.")
        return

    print(f"Loaded {total_rows} rows from CSV. Preparing to insert in batches of {batch_size}...")

    success_rows = 0
    failed_batches = []
    sample_errors = []

    # process in batches
    for start in range(0, total_rows, batch_size):
        end = min(start + batch_size, total_rows)
        chunk = df.iloc[start:end]
        records = _prepare_records(chunk)

        attempt = 0
        inserted = False
        last_err = None
        while attempt <= max_retries and not inserted:
            attempt += 1
            err = _insert_batch_supabase(supabase, records)
            if err is None:
                inserted = True
                success_rows += len(records)
                print(f"Inserted rows {start + 1}-{end} (batch size {len(records)}) on attempt {attempt}.")
            else:
                last_err = err
                print(f"Batch {start + 1}-{end} failed on attempt {attempt}: {err}")
                if attempt <= max_retries:
                    backoff = 2 ** (attempt - 1)
                    print(f"Retrying batch in {backoff}s...")
                    time.sleep(backoff)

        if not inserted:
            failed_batches.append((start + 1, end))
            sample_errors.append(last_err)

    # summary
    print("\n=== LOAD SUMMARY ===")
    print(f"CSV rows processed : {total_rows}")
    print(f"Rows successfully inserted : {success_rows}")
    print(f"Failed batches : {len(failed_batches)}")
    if failed_batches:
        print("Failed batch ranges (start-end):", failed_batches)
        print("Sample errors:")
        for e in sample_errors[:5]:
            print(" -", e)

    print("Load complete.")


if __name__ == "__main__":
    try:
        load_csv_to_supabase(CSV_PATH, batch_size=BATCH_SIZE, max_retries=MAX_RETRIES)
    except Exception as exc:
        print("Fatal error during load:", exc)
        sys.exit(1)
