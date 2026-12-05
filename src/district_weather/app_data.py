"""Small, pure functions that prepare the data for the Streamlit dashboard (app.py).

There is no Streamlit code here, so every function can be tested with a small fake table.
The dashboard only READS files that the daily pipeline already saved: it never calls an API.
"""

import json
import tomllib
from pathlib import Path

import pandas as pd
from shapely.geometry import MultiPolygon, mapping, shape
from shapely.geometry.polygon import orient

from . import alerts

# The project folder: two levels above this file (src/district_weather/app_data.py).
# We do not import settings.py here, because it also loads the email password from .env,
# and the dashboard does not need it.
ROOT = Path(__file__).resolve().parents[2]
HISTORY_FILE = ROOT / "outputs" / "forecasts.parquet"
SHAPES_FILE = ROOT / "data" / "admin-boundaries" / "rwa-adm2.geojson"
SETTINGS_FILE = ROOT / "settings.toml"

# What the map can show: the label in the menu -> the column made by district_summary()
MAP_MEASURES = {
    "Total rain over the selected days": "rain_total_mm",
    "Rain on one day": "rain_total_mm",
    "Chance of rain (highest)": "rain_chance_pct",
    "Strongest gust": "gust_max_kmh",
    "Highest temperature": "temp_max_c",
    "Lowest temperature": "temp_min_c",
}
UNITS = {"rain_total_mm": "mm", "rain_chance_pct": "%", "gust_max_kmh": "km/h", "temp_max_c": "°C",
         "temp_min_c": "°C"}


# ---------- loading ----------

def load_alert_limits(path=SETTINGS_FILE):
    """The [alerts] part of settings.toml: heavy_rain_mm, strong_gust_kmh, days_ahead."""
    with open(path, "rb") as f:
        return tomllib.load(f)["alerts"]


def load_history(path=HISTORY_FILE):
    """Every saved forecast run, or None if the pipeline has not run yet."""
    path = Path(path)
    if not path.exists():
        return None
    table = pd.read_parquet(path)
    table["forecast_date"] = pd.to_datetime(table["forecast_date"])
    return table


def load_shapes(path=SHAPES_FILE):
    """The district shapes (GeoJSON) as a dictionary, for the plotly map.

    geoBoundaries draws the outer border of each district anticlockwise, but plotly's map
    expects it clockwise; otherwise it colours everything OUTSIDE the district.
    So we turn every border round once here (orient with sign=-1 means clockwise).
    """
    with open(path, encoding="utf-8") as f:
        shapes = json.load(f)
    for feature in shapes["features"]:
        geometry = shape(feature["geometry"])
        if geometry.geom_type == "Polygon":
            geometry = orient(geometry, sign=-1.0)
        else:  # a district made of several pieces (MultiPolygon)
            geometry = MultiPolygon([orient(piece, sign=-1.0) for piece in geometry.geoms])
        feature["geometry"] = mapping(geometry)
    return shapes


# ---------- choosing what to show ----------

def list_runs(history):
    """The times of all forecast runs, newest first."""
    return sorted((pd.Timestamp(t) for t in history["forecast_made_at"].unique()), reverse=True)


def pick_run(history, run_time):
    """Only the rows of one forecast run (30 districts x 7 days)."""
    return history[history["forecast_made_at"] == run_time].reset_index(drop=True)


def forecast_days(table):
    """The days in a forecast, in order."""
    return sorted(pd.Timestamp(d) for d in table["forecast_date"].unique())


def reflag(table, heavy_rain_mm, strong_gust_kmh):
    """Flag the rows again with other limits (the 'what-if' sliders).
    It uses the same rule as the daily pipeline (alerts.add_flags) and returns a copy,
    so the saved data is never changed."""
    return alerts.add_flags(table, heavy_rain_mm, strong_gust_kmh)


def keep_days(table, days):
    """Only the rows of the chosen days."""
    return table[table["forecast_date"].isin(days)]


def keep_provinces(table, provinces):
    """Only the rows of the chosen provinces."""
    return table[table["province"].isin(provinces)]


def alert_list(table):
    """The at-risk district-days, sorted by date and then by rain (most rain first).
    Same columns and order as the email."""
    days = forecast_days(table)
    return alerts.districts_at_risk(table, days_ahead=len(days))


# ---------- summaries ----------

def district_summary(table):
    """One row per district over the given days: total rain, highest chance of rain,
    strongest gust, highest and lowest temperature, and whether it is at risk on any day."""
    summary = table.groupby(["district", "province"], as_index=False).agg(
        latitude=("latitude", "first"),
        longitude=("longitude", "first"),
        rain_total_mm=("rain_mm", "sum"),
        rain_chance_pct=("rain_chance_pct", "max"),
        gust_max_kmh=("gust_max_kmh", "max"),
        temp_max_c=("temp_max_c", "max"),
        temp_min_c=("temp_min_c", "min"),
        heavy_rain_days=("heavy_rain", "sum"),
        strong_gust_days=("strong_gust", "sum"),
        at_risk=("at_risk", "any"),
    )
    return summary


def key_numbers(table):
    """The four numbers at the top of the page. None if the table is empty."""
    if table.empty:
        return None
    wettest = table.loc[table["rain_mm"].idxmax()]
    windiest = table.loc[table["gust_max_kmh"].idxmax()]
    province_rain = province_average_rain(table)
    return {
        "districts_at_risk": table.loc[table["at_risk"], "district"].nunique(),
        "districts_shown": table["district"].nunique(),
        "wettest_district": wettest["district"],
        "wettest_day": wettest["forecast_date"],
        "wettest_mm": wettest["rain_mm"],
        "windiest_district": windiest["district"],
        "windiest_day": windiest["forecast_date"],
        "windiest_kmh": windiest["gust_max_kmh"],
        "wettest_province": province_rain.index[0],
        "wettest_province_mm": province_rain.iloc[0],
    }


def province_average_rain(table):
    """Average daily rain per district in each province, wettest province first."""
    return table.groupby("province")["rain_mm"].mean().sort_values(ascending=False)


def province_daily_rain(table):
    """Average rain per district, for each province and each day (one row per province-day)."""
    return table.groupby(["forecast_date", "province"], as_index=False)["rain_mm"].mean()


def rain_grid(table):
    """District x day table of rain, the wettest district (over all days) on top."""
    grid = table.pivot_table(index="district", columns="forecast_date", values="rain_mm")
    order = grid.sum(axis=1).sort_values(ascending=False).index
    return grid.loc[order]


def one_district(table, district):
    """The forecast of one district, one row per day."""
    return table[table["district"] == district].sort_values("forecast_date").reset_index(drop=True)


# ---------- forecast changes between runs ----------

def forecast_changes(history, district):
    """How the forecast for the same day changed from run to run, for one district.

    Keeps only the days that were forecast by at least 2 runs, and adds
    'rain_change_mm': the difference with the previous run for that same day.
    """
    rows = history[history["district"] == district]
    rows = rows[["forecast_date", "forecast_made_at", "rain_mm", "rain_chance_pct", "gust_max_kmh"]]
    rows = rows.sort_values(["forecast_date", "forecast_made_at"])
    runs_per_day = rows.groupby("forecast_date")["forecast_made_at"].transform("nunique")
    rows = rows[runs_per_day >= 2].copy()
    rows["rain_change_mm"] = rows.groupby("forecast_date")["rain_mm"].diff()
    return rows.reset_index(drop=True)
