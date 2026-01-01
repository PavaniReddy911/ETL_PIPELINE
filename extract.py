# extract.py
"""
Extract step for AtmosTrack – Air Quality Monitoring ETL.

- Calls Open-Meteo Air Quality API (no auth required)
- Fetches hourly pollutant readings for 5 Indian metro cities
- Saves each raw JSON response to: data/raw/<city>_raw_<timestamp>.json
- Implements retry with exponential backoff (3 attempts)
- Logs progress and errors
- Returns structured results:
     [{ "city": "Delhi", "success": "true", "raw_path": "..." }, ...]

Usage:
    from extract import fetch_all_cities
    results = fetch_all_cities()
"""

from __future__ import annotations

import json
import os
import time
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional

import requests
from dotenv import load_dotenv

load_dotenv()

# ============================================================
# Configurable paths
# ============================================================

RAW_DIR = Path(os.getenv("RAW_DIR", Path(__file__).resolve().parents[0] / "data" / "raw"))
RAW_DIR.mkdir(parents=True, exist_ok=True)

# ============================================================
# API configuration
# ============================================================

OPENMETEO_BASE = os.getenv("OPENMETEO_API_BASE", "https://air-quality-api.open-meteo.com/v1/air-quality")

HOURLY_VARS = (
    "pm10,pm2_5,carbon_monoxide,nitrogen_dioxide,"
    "ozone,sulphur_dioxide,uv_index"
)

# Metro city coordinates (fixed requirement)
CITY_COORDS = {
    "Delhi": (28.7041, 77.1025),
    "Mumbai": (19.0760, 72.8777),
    "Bengaluru": (12.9716, 77.5946),
    "Hyderabad": (17.3850, 78.4867),
    "Kolkata": (22.5726, 88.3639),
}

# Retry / networking config
MAX_RETRIES = int(os.getenv("EXTRACT_MAX_RETRIES", "3"))
TIMEOUT_SECONDS = int(os.getenv("TIMEOUT_SECONDS", "10"))
SLEEP_BETWEEN_CALLS = float(os.getenv("SLEEP_BETWEEN_CALLS", "0.5"))


# ============================================================
# Utility functions
# ============================================================

def _now_ts() -> str:
    """UTC compact timestamp for filenames."""
    return datetime.utcnow().strftime("%Y%m%dT%H%M%SZ")


def _save_raw(payload: dict, city: str) -> str:
    """
    Save payload as JSON to data/raw/<city>_raw_<timestamp>.json.
    Returns absolute file path.
    """
    safe_city = city.replace(" ", "_").lower()
    filename = RAW_DIR / f"{safe_city}_raw_{_now_ts()}.json"

    try:
        with open(filename, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2, ensure_ascii=False)
    except Exception:
        # fallback to writing raw text as last resort
        filename = RAW_DIR / f"{safe_city}_raw_{_now_ts()}.txt"
        with open(filename, "w", encoding="utf-8") as f:
            f.write(repr(payload))

    return str(filename.resolve())


def _fetch_city(city: str) -> Dict[str, Optional[str]]:
    """
    Fetch hourly air quality measurements for a single city.
    Implements retry with exponential backoff.
    Returns: {"city":..., "success":..., "raw_path":...} OR {"error":...}
    """
    lat, lon = CITY_COORDS[city]

    params = {
        "latitude": lat,
        "longitude": lon,
        "hourly": HOURLY_VARS,
    }

    attempt = 0
    last_error: Optional[str] = None

    while attempt < MAX_RETRIES:
        attempt += 1
        try:
            print(f"⏳ [{city}] Request attempt {attempt}/{MAX_RETRIES}")
            resp = requests.get(OPENMETEO_BASE, params=params, timeout=TIMEOUT_SECONDS)
            resp.raise_for_status()

            try:
                payload = resp.json()
            except ValueError:
                payload = {"raw_text": resp.text}

            path = _save_raw(payload, city)
            print(f"✅ [{city}] Saved raw data → {path}")
            return {"city": city, "success": "true", "raw_path": path}

        except requests.RequestException as e:
            last_error = str(e)
            print(f"⚠️ [{city}] Attempt {attempt} failed: {e}")

        # Backoff before retry
        backoff = 2 ** (attempt - 1)
        print(f"⏳ [{city}] Retrying in {backoff}s...")
        time.sleep(backoff)

    # All retries exhausted
    print(f"❌ [{city}] FAILED after {MAX_RETRIES} attempts. Last error: {last_error}")
    return {"city": city, "success": "false", "error": last_error}


def fetch_all_cities(cities: Optional[List[str]] = None) -> List[Dict[str, Optional[str]]]:
    """
    Fetch AQ data for all configured cities.
    Returns a list of result dicts.
    """
    if cities is None:
        cities = list(CITY_COORDS.keys())

    results: List[Dict[str, Optional[str]]] = []

    for city in cities:
        result = _fetch_city(city)
        results.append(result)
        time.sleep(SLEEP_BETWEEN_CALLS)

    return results


# ============================================================
# CLI Execution
# ============================================================

if __name__ == "__main__":
    print("Starting extraction for Open-Meteo Air Quality API")
    print(f"Cities: {list(CITY_COORDS.keys())}")

    output = fetch_all_cities()

    print("\nExtraction Summary:")
    for r in output:
        if r["success"] == "true":
            print(f"  ✔ {r['city']} → {r['raw_path']}")
        else:
            print(f"  ✖ {r['city']} → ERROR: {r['error']}")
