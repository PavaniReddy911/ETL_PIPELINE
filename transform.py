def transform_air_quality(raw_json_paths):
    """
    Transform OpenAQ raw responses into a unified hourly dataset.

    Required Columns:
      city, time, pm10, pm2_5, carbon_monoxide, nitrogen_dioxide,
      sulphur_dioxide, ozone, uv_index

    Derived:
      aqi_category, severity_score, risk_flag, hour
    """
    import json
    import pandas as pd
    from pathlib import Path
    from datetime import datetime

    STAGED_DIR = Path(__file__).resolve().parents[0] / "data" / "staged"
    STAGED_DIR.mkdir(parents=True, exist_ok=True)

    frames = []

    for raw_file in raw_json_paths:
        city_name = Path(raw_file).name.split("_raw_")[0].capitalize()

        with open(raw_file, "r") as f:
            payload = json.load(f)

        if "hourly" not in payload:
            print(f"⚠️ No hourly data in {raw_file}, skipping.")
            continue

        hourly = payload["hourly"]
        time_list = hourly.get("time", [])

        df = pd.DataFrame({
            "city": city_name,
            "time": time_list,
            "pm10": hourly.get("pm10", []),
            "pm2_5": hourly.get("pm2_5", []),
            "carbon_monoxide": hourly.get("carbon_monoxide", []),
            "nitrogen_dioxide": hourly.get("nitrogen_dioxide", []),
            "sulphur_dioxide": hourly.get("sulphur_dioxide", []),
            "ozone": hourly.get("ozone", []),
            "uv_index": hourly.get("uv_index", []),
        })

        frames.append(df)

    if not frames:
        raise ValueError("No raw files produced any data")

    df = pd.concat(frames, ignore_index=True)

    # Convert time column to datetime
    df["time"] = pd.to_datetime(df["time"], errors="coerce")

    # Convert pollutants to numeric
    pollutant_cols = [
        "pm10","pm2_5","carbon_monoxide",
        "nitrogen_dioxide","sulphur_dioxide","ozone","uv_index"
    ]
    for col in pollutant_cols:
        df[col] = pd.to_numeric(df[col], errors="coerce")

    # Drop rows where all pollutants are missing
    df = df.dropna(subset=pollutant_cols, how="all")

    # Add hour feature
    df["hour"] = df["time"].dt.hour

    # AQI category based on PM2.5
    def aqi_label(pm):
        if pd.isna(pm):
            return "Unknown"
        if pm <= 50: return "Good"
        if pm <= 100: return "Moderate"
        if pm <= 200: return "Unhealthy"
        if pm <= 300: return "Very Unhealthy"
        return "Hazardous"

    df["aqi_category"] = df["pm2_5"].apply(aqi_label)

    # Severity score
    df["severity_score"] = (
        df["pm2_5"] * 5 +
        df["pm10"] * 3 +
        df["nitrogen_dioxide"] * 4 +
        df["sulphur_dioxide"] * 4 +
        df["carbon_monoxide"] * 2 +
        df["ozone"] * 3
    )

    # Risk classification
    def risk_flag(s):
        if s > 400: return "High Risk"
        if s > 200: return "Moderate Risk"
        return "Low Risk"

    df["risk_flag"] = df["severity_score"].apply(risk_flag)

    # Save to staged
    out_path = STAGED_DIR / f"air_quality_transformed_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
    df.to_csv(out_path, index=False)

    print(f"✅ Transformed data saved → {out_path}")
    return str(out_path)
