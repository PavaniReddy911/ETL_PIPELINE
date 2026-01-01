# etl_analysis.py
"""
Analysis step for Air Quality ETL.

Fetches data from Supabase table `air_quality_data`, computes KPIs,
produces CSV summaries, and saves PNG visualizations.

Outputs saved to: data/processed/
"""

from __future__ import annotations

import os
from pathlib import Path
import pandas as pd
import matplotlib.pyplot as plt
from dotenv import load_dotenv
from supabase import create_client


# --------------------------------------------
# Setup
# --------------------------------------------
load_dotenv()

BASE_DIR = Path(__file__).resolve().parents[0]
PROCESSED_DIR = BASE_DIR / "data" / "processed"
PROCESSED_DIR.mkdir(parents=True, exist_ok=True)

SUPABASE_URL = os.getenv("SUPABASE_URL")
SUPABASE_KEY = os.getenv("SUPABASE_KEY")

if not SUPABASE_URL or not SUPABASE_KEY:
    raise SystemExit("Missing SUPABASE_URL or SUPABASE_KEY in .env")

supabase = create_client(SUPABASE_URL, SUPABASE_KEY)

TABLE = "air_quality_data"


# --------------------------------------------
# Fetch data from Supabase
# --------------------------------------------
def fetch_all_data() -> pd.DataFrame:
    print("🔄 Fetching data from Supabase...")
    res = supabase.table(TABLE).select("*").execute()

    data = res.data if hasattr(res, "data") else res["data"]
    df = pd.DataFrame(data)

    # Type fixes
    if "time" in df.columns:
        df["time"] = pd.to_datetime(df["time"], errors="coerce")

    numeric_cols = [
        "pm10", "pm2_5", "carbon_monoxide", "nitrogen_dioxide",
        "sulphur_dioxide", "ozone", "uv_index",
        "severity_score", "hour"
    ]
    for col in numeric_cols:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce")

    return df


# --------------------------------------------
# KPI METRICS
# --------------------------------------------
def compute_kpis(df: pd.DataFrame) -> pd.DataFrame:
    metrics = {}

    # City with highest average PM2.5
    city_pm25 = df.groupby("city")["pm2_5"].mean().sort_values(ascending=False)
    metrics["highest_avg_pm25_city"] = city_pm25.index[0]
    metrics["highest_avg_pm25_value"] = city_pm25.iloc[0]

    # City with highest average severity score
    city_sev = df.groupby("city")["severity_score"].mean().sort_values(ascending=False)
    metrics["highest_severity_city"] = city_sev.index[0]
    metrics["highest_severity_value"] = city_sev.iloc[0]

    # Percentage of High / Moderate / Low risk hours
    risk_counts = df["risk_flag"].value_counts(normalize=True) * 100
    metrics["pct_high_risk"] = risk_counts.get("High Risk", 0)
    metrics["pct_moderate_risk"] = risk_counts.get("Moderate Risk", 0)
    metrics["pct_low_risk"] = risk_counts.get("Low Risk", 0)

    # Hour of day with worst AQI (highest PM2.5)
    hourly_pm25 = df.groupby("hour")["pm2_5"].mean().sort_values(ascending=False)
    metrics["worst_hour"] = int(hourly_pm25.index[0])
    metrics["worst_hour_pm25"] = hourly_pm25.iloc[0]

    return pd.DataFrame([metrics])


# --------------------------------------------
# City Pollution Trend Report
# --------------------------------------------
def pollution_trends(df: pd.DataFrame) -> pd.DataFrame:
    trend_cols = ["city", "time", "pm2_5", "pm10", "ozone"]
    return df[trend_cols].sort_values("time")


# --------------------------------------------
# City Risk Distribution CSV
# --------------------------------------------
def risk_distribution(df: pd.DataFrame) -> pd.DataFrame:
    return df.groupby(["city", "risk_flag"]).size().reset_index(name="count")


# --------------------------------------------
# VISUALIZATIONS
# --------------------------------------------
def create_plots(df: pd.DataFrame):

    # 1. Histogram — PM2.5
    plt.figure(figsize=(8,4))
    df["pm2_5"].dropna().plot(kind="hist", bins=30)
    plt.title("PM2.5 Distribution")
    plt.xlabel("PM2.5")
    plt.tight_layout()
    plt.savefig(PROCESSED_DIR / "pm25_hist.png")
    plt.close()

    # 2. Risk per City — Bar Chart
    plt.figure(figsize=(8,4))
    df.groupby("city")["risk_flag"].value_counts().unstack().plot(kind="bar")
    plt.title("Risk Flags per City")
    plt.ylabel("Count")
    plt.tight_layout()
    plt.savefig(PROCESSED_DIR / "risk_flag_bar.png")
    plt.close()

    # 3. Hourly PM2.5 Trend — Line Chart
    plt.figure(figsize=(10,4))
    df.groupby("hour")["pm2_5"].mean().plot(marker="o")
    plt.title("Hourly Average PM2.5 Trend")
    plt.ylabel("PM2.5")
    plt.tight_layout()
    plt.savefig(PROCESSED_DIR / "pm25_hourly_trend.png")
    plt.close()

    # 4. Scatter: severity_score vs pm2_5
    plt.figure(figsize=(6,4))
    plt.scatter(df["pm2_5"], df["severity_score"], alpha=0.5)
    plt.xlabel("PM2.5")
    plt.ylabel("Severity Score")
    plt.title("Severity Score vs PM2.5")
    plt.tight_layout()
    plt.savefig(PROCESSED_DIR / "severity_vs_pm25.png")
    plt.close()


# --------------------------------------------
# MAIN RUNNER
# --------------------------------------------
def run_analysis():
    df = fetch_all_data()

    if df.empty:
        print("⚠️ No data available in Supabase.")
        return

    # KPI Metrics
    summary = compute_kpis(df)
    summary.to_csv(PROCESSED_DIR / "summary_metrics.csv", index=False)
    print("✅ Saved summary_metrics.csv")

    # Risk distribution
    risk_df = risk_distribution(df)
    risk_df.to_csv(PROCESSED_DIR / "city_risk_distribution.csv", index=False)
    print("✅ Saved city_risk_distribution.csv")

    # Pollution trends
    trends = pollution_trends(df)
    trends.to_csv(PROCESSED_DIR / "pollution_trends.csv", index=False)
    print("✅ Saved pollution_trends.csv")

    # Plots
    create_plots(df)
    print("📊 Saved all plots.")

    print("\n🎯 Analysis complete!")


if __name__ == "__main__":
    run_analysis()