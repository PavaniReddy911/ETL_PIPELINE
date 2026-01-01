# make_plots.py
"""
Generate and save visualizations for AtmosTrack ETL.

Produces PNGs in data/plots/:
 - pm25_histogram.png               (Histogram of PM2.5)
 - risk_flags_per_city.png          (Stacked bar of risk flags per city)
 - hourly_pm25_trends.png           (Line chart: avg hourly PM2.5 per city)
 - severity_vs_pm25_scatter.png     (Scatter: severity_score vs pm2_5)

Usage:
    python make_plots.py
Environment:
    CSV_PATH (optional) - path to transformed CSV (default: data/staged/air_quality_transformed.csv)
"""

from __future__ import annotations
import os
from pathlib import Path
import sys
import json

import pandas as pd
import numpy as np
import matplotlib.pyplot as plt

# Paths
BASE = Path(__file__).resolve().parent
DEFAULT_CSVS = [
    BASE / "data" / "staged" / "air_quality_transformed.csv",
    BASE / "data" / "processed" / "pollution_trends.csv",
    BASE / "data" / "staged" / "air_quality_hourly.csv"
]
CSV_PATH = Path(os.getenv("CSV_PATH", "")) if os.getenv("CSV_PATH") else None
if CSV_PATH:
    CSV_PATH = Path(CSV_PATH)
else:
    # pick first existing default
    CSV_PATH = next((p for p in DEFAULT_CSVS if p.exists()), None)

PLOTS_DIR = BASE / "data" / "plots"
PLOTS_DIR.mkdir(parents=True, exist_ok=True)

if CSV_PATH is None or not CSV_PATH.exists():
    print("No transformed CSV found. Tried defaults:")
    for p in DEFAULT_CSVS:
        print("  -", p)
    print("You can set CSV_PATH env var to point to your CSV.")
    raise SystemExit(1)

print("Reading data from:", CSV_PATH)
df = pd.read_csv(CSV_PATH, parse_dates=["time"], infer_datetime_format=True, low_memory=False)

# ensure columns exist; create minimal defaults where missing
expected = ["city","time","pm2_5","pm10","ozone","severity_score","risk_flag"]
for c in expected:
    if c not in df.columns:
        df[c] = np.nan

# sanitize risk_flag & aqi column names (accept multiple variants)
if "risk_flag" not in df.columns and "risk_class" in df.columns:
    df["risk_flag"] = df["risk_class"]
if "pm2_5" not in df.columns and "pm25" in df.columns:
    df["pm2_5"] = df["pm25"]
if "pm10" not in df.columns and "pm_10" in df.columns:
    df["pm10"] = df["pm_10"]

# Helper to safely drop NaNs for plotting numeric fields
def numeric_series(s):
    return pd.to_numeric(s, errors="coerce").dropna()

# 1) Histogram of PM2.5
def plot_pm25_histogram(df):
    data = numeric_series(df.get("pm2_5", pd.Series(dtype=float)))
    if data.empty:
        print("Skipping PM2.5 histogram (no numeric pm2_5 values).")
        return
    plt.figure(figsize=(8,6))
    plt.hist(data, bins=30)
    plt.title("Histogram of PM2.5")
    plt.xlabel("PM2.5")
    plt.ylabel("Frequency")
    plt.tight_layout()
    out = PLOTS_DIR / "pm25_histogram.png"
    plt.savefig(out)
    plt.close()
    print("Saved:", out)

# 2) Bar chart of risk flags per city
def plot_risk_flags_per_city(df):
    df2 = df.copy()
    df2["risk_flag"] = df2["risk_flag"].fillna("Unknown").astype(str)
    ct = df2.groupby(["city","risk_flag"]).size().unstack(fill_value=0)
    if ct.empty:
        print("Skipping risk flags plot (no risk_flag/city data).")
        return
    # plot stacked bars for readability
    ax = ct.plot(kind="bar", stacked=False, figsize=(12,6))
    ax.set_title("Risk Flags per City")
    ax.set_xlabel("City")
    ax.set_ylabel("Count")
    plt.xticks(rotation=45, ha="right")
    plt.tight_layout()
    out = PLOTS_DIR / "risk_flags_per_city.png"
    plt.savefig(out)
    plt.close()
    print("Saved:", out)

# 3) Line chart of hourly PM2.5 trends (avg per hour per city)
def plot_hourly_pm25_trends(df):
    if "time" not in df.columns:
        print("Skipping hourly PM2.5 trends (no time column).")
        return
    tmp = df.copy()
    tmp["time"] = pd.to_datetime(tmp["time"], errors="coerce")
    tmp = tmp.dropna(subset=["time"])
    tmp["hour"] = tmp["time"].dt.hour
    tmp["pm2_5"] = pd.to_numeric(tmp["pm2_5"], errors="coerce")
    grouped = tmp.groupby(["hour","city"])["pm2_5"].mean().reset_index()
    if grouped.empty:
        print("Skipping hourly PM2.5 trends (no pm2_5 data).")
        return
    pivot = grouped.pivot(index="hour", columns="city", values="pm2_5")
    ax = pivot.plot(figsize=(12,6))
    ax.set_title("Hourly PM2.5 Trends (avg per hour)")
    ax.set_xlabel("Hour of Day (0-23)")
    ax.set_ylabel("Average PM2.5")
    plt.xticks(range(0,24))
    plt.legend(title="City", bbox_to_anchor=(1.02,1), loc="upper left")
    plt.tight_layout()
    out = PLOTS_DIR / "hourly_pm25_trends.png"
    plt.savefig(out)
    plt.close()
    print("Saved:", out)

# 4) Scatter: severity_score vs pm2_5
def plot_severity_vs_pm25(df):
    tmp = df.copy()
    tmp["pm2_5"] = pd.to_numeric(tmp["pm2_5"], errors="coerce")
    tmp["severity_score"] = pd.to_numeric(tmp["severity_score"], errors="coerce")
    tmp = tmp.dropna(subset=["pm2_5","severity_score"])
    if tmp.empty:
        print("Skipping severity vs pm2.5 scatter (not enough data).")
        return
    plt.figure(figsize=(8,6))
    plt.scatter(tmp["pm2_5"], tmp["severity_score"], alpha=0.6)
    plt.title("Severity Score vs PM2.5")
    plt.xlabel("PM2.5")
    plt.ylabel("Severity Score")
    plt.tight_layout()
    out = PLOTS_DIR / "severity_vs_pm25_scatter.png"
    plt.savefig(out)
    plt.close()
    print("Saved:", out)

# run all plots
plot_pm25_histogram(df)
plot_risk_flags_per_city(df)
plot_hourly_pm25_trends(df)
plot_severity_vs_pm25(df)

print("All done. Plots written to:", PLOTS_DIR)
