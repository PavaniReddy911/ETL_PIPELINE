# run_pipeline.py
"""
Robust pipeline runner that tolerates slight differences in function names
across your ETL modules (transform, load, etl_analysis).
"""

import time
import sys
from pathlib import Path

# --- helpful resolver ----------------------------------------------------
def resolve_callable(module, names):
    """
    Given a module and a list of possible function names, return the first
    callable found or None.
    """
    for n in names:
        if hasattr(module, n):
            attr = getattr(module, n)
            if callable(attr):
                return attr
    return None

# --- imports for steps (best-effort, non-fatal) --------------------------
# Extract: expect fetch_all_cities() or extract_all() or extract_weather_data()
try:
    import extract as extract_mod
except Exception as e:
    print("ERROR: failed importing extract module:", e)
    extract_mod = None

# Transform: expect transform_air_quality() or transform_data() or transform()
try:
    import transform as transform_mod
except Exception as e:
    print("ERROR: failed importing transform module:", e)
    transform_mod = None

# Load: expect load_csv_to_supabase() or load_to_supabase() or load()
try:
    import load as load_mod
except Exception as e:
    print("ERROR: failed importing load module:", e)
    load_mod = None

# Analysis: expect run_analysis() or main() or analyze()
try:
    import etl_analysis as analysis_mod
except Exception as e:
    print("ERROR: failed importing etl_analysis module:", e)
    analysis_mod = None

# --- resolve callables with fallbacks -----------------------------------
extract_fn = None
if extract_mod:
    extract_fn = resolve_callable(extract_mod, ["fetch_all_cities", "extract_all", "extract_weather_data", "fetch_all"])
if not extract_fn:
    print("No extract function found. Please provide one of: fetch_all_cities, extract_all, extract_weather_data.")
    
transform_fn = None
if transform_mod:
    transform_fn = resolve_callable(transform_mod, ["transform_air_quality", "transform_data", "transform", "transform_and_stage"])
if not transform_fn:
    print("No transform function found. Please provide one of: transform_air_quality, transform_data, transform, transform_and_stage.")

load_fn = None
if load_mod:
    load_fn = resolve_callable(load_mod, ["load_csv_to_supabase", "load_to_supabase", "load", "load_data"])
if not load_fn:
    print("No load function found. Please provide one of: load_csv_to_supabase, load_to_supabase, load, load_data.")

analysis_fn = None
if analysis_mod:
    analysis_fn = resolve_callable(analysis_mod, ["run_analysis", "main", "analyze", "run"])
if not analysis_fn:
    print("No analysis function found. Please provide one of: run_analysis, main, analyze, run.")

# --- pipeline runner -----------------------------------------------------
def run_full_pipeline():
    print("\n===== STARTING FULL PIPELINE =====\n")
    raw_files = []

    # 1) EXTRACT
    if not extract_fn:
        print("SKIPPING EXTRACT: extract function not available.")
    else:
        print("1) EXTRACT STEP")
        try:
            res = extract_fn()
            # res may be list of dicts, or list of filepaths, or single filepath
            # Try to normalize to list of raw file paths
            if isinstance(res, list):
                # possible list of dicts like {"city":..,"raw_path":..}
                if res and isinstance(res[0], dict):
                    raw_files = [r.get("raw_path") for r in res if r.get("raw_path")]
                else:
                    # assume list of paths
                    raw_files = [r for r in res if isinstance(r, str)]
            elif isinstance(res, dict):
                # maybe single dict with raw_path
                path = res.get("raw_path") or res.get("path") or res.get("file")
                if path:
                    raw_files = [path]
            elif isinstance(res, str):
                raw_files = [res]
            else:
                raw_files = []
            print(f"  Extract returned {len(raw_files)} raw file(s).")
            for p in raw_files:
                print("   -", p)
        except Exception as e:
            print("  Extract failed with exception:", e)

    time.sleep(1)

    # 2) TRANSFORM
    staged_csv = None
    if not transform_fn:
        print("SKIPPING TRANSFORM: transform function not available.")
    else:
        print("\n2) TRANSFORM STEP")
        try:
            # Try to call transform with raw_files if it accepts args, else call without.
            try:
                staged_csv = transform_fn(raw_files)
            except TypeError:
                staged_csv = transform_fn()
            print("  Transform produced:", staged_csv)
        except Exception as e:
            print("  Transform failed with exception:", e)

    time.sleep(1)

    # 3) LOAD
    if not load_fn:
        print("SKIPPING LOAD: load function not available.")
    else:
        print("\n3) LOAD STEP")
        try:
            # Call load with staged_csv if available; otherwise call with defaults
            if staged_csv:
                try:
                    # prefer signature (csv_path, batch_size=...)
                    load_fn(staged_csv, batch_size=200)
                except TypeError:
                    # maybe expects only csv_path
                    load_fn(staged_csv)
            else:
                # no staged csv found: call loader with defaults (it may pick default CSV path)
                load_fn()
            print("  Load step finished.")
        except Exception as e:
            print("  Load failed with exception:", e)

    time.sleep(1)

    # 4) ANALYSIS
    if not analysis_fn:
        print("SKIPPING ANALYSIS: analysis function not available.")
    else:
        print("\n4) ANALYSIS STEP")
        try:
            # call analysis function (likely main() without args)
            analysis_fn()
            print("  Analysis finished.")
        except Exception as e:
            print("  Analysis failed with exception:", e)

    print("\n===== PIPELINE RUN COMPLETE =====\n")


if __name__ == "__main__":
    run_full_pipeline()


