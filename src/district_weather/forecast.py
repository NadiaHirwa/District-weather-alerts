"""Download the 7-day forecast for all districts in ONE request, and turn it into a table."""

import json
import logging

import pandas as pd
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from .settings import RAW_DIR

log = logging.getLogger(__name__)

# The daily values we ask Open-Meteo for, and the column names we give them
DAILY_VARIABLES = {
    "precipitation_sum": "rain_mm",
    "precipitation_probability_max": "rain_chance_pct",
    "temperature_2m_max": "temp_max_c",
    "temperature_2m_min": "temp_min_c",
    "wind_gusts_10m_max": "gust_max_kmh",
}


def make_session(user_agent, retries=5):
    """A requests Session that retries politely (Chapter 4) and says who we are."""
    retry = Retry(
        total=retries,
        backoff_factor=1,                            # wait about 1, 2, 4, 8, 16 seconds between tries
        status_forcelist=[429, 500, 502, 503, 504],  # only temporary problems are worth retrying
        respect_retry_after_header=True,             # if the server says "wait 30 s", we wait 30 s
        allowed_methods=["GET"],
    )
    session = requests.Session()
    session.mount("https://", HTTPAdapter(max_retries=retry))
    session.headers["User-Agent"] = user_agent
    return session


def download_forecast(session, points, settings):
    """One request for all districts: coordinates are separated by commas.
    Every problem becomes a RuntimeError with a message a person can understand."""
    params = {
        "latitude": ",".join(points["latitude"].astype(str)),
        "longitude": ",".join(points["longitude"].astype(str)),
        "daily": ",".join(DAILY_VARIABLES),
        "timezone": settings["timezone"],
        "forecast_days": settings["forecast_days"],
    }
    try:
        r = session.get(settings["url"], params=params, timeout=settings.get("timeout_seconds", 60))
    except requests.exceptions.RetryError:
        raise RuntimeError("Open-Meteo kept answering 'busy' or 'server error', even after waiting and "
                           "retrying. Try again later.") from None
    except requests.exceptions.Timeout:
        raise RuntimeError("Open-Meteo did not answer in time. Try again later.") from None
    except requests.exceptions.ConnectionError:
        raise RuntimeError("Could not reach Open-Meteo. Check the internet connection.") from None

    if r.status_code == 400:  # Open-Meteo explains what is wrong in a 'reason' field
        try:
            reason = r.json().get("reason", r.text[:200])
        except ValueError:
            reason = r.text[:200]
        raise RuntimeError(f"Open-Meteo refused the request: {reason}")
    if r.status_code in (401, 403):
        raise RuntimeError(f"Open-Meteo refused access (code {r.status_code}). Check its terms and our limits.")
    if r.status_code != 200:
        raise RuntimeError(f"Open-Meteo answered with error code {r.status_code}.")

    try:
        answer = r.json()
    except ValueError:
        raise RuntimeError("Open-Meteo's answer was not valid JSON.") from None

    if isinstance(answer, dict):  # with only one location, Open-Meteo sends one object, not a list
        answer = [answer]
    if len(answer) != len(points):
        raise RuntimeError(f"Asked for {len(points)} places but got {len(answer)} forecasts.")
    for forecast in answer:
        if "time" not in forecast.get("daily", {}):
            raise RuntimeError("Open-Meteo's answer has no daily forecast in it.")
    return answer  # one forecast per district, in the same order as `points`


def save_raw(answer, run_time):
    """Keep the untouched answer first (raw data), so we can always parse it again."""
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    path = RAW_DIR / f"forecast-{run_time:%Y-%m-%d-%H%M%S}.json"
    path.write_text(json.dumps(answer))
    return path


def to_table(answer, points, run_time):
    """One row per district and forecast day, with all the fields the brief asks for."""
    tables = []
    for (_, place), forecast in zip(points.iterrows(), answer):
        days = pd.DataFrame(forecast["daily"]).rename(columns={"time": "forecast_date", **DAILY_VARIABLES})
        days.insert(0, "district", place["district"])
        days.insert(1, "province", place["province"])
        days.insert(2, "latitude", place["latitude"])  # the point WE used, not Open-Meteo's grid point
        days.insert(3, "longitude", place["longitude"])
        tables.append(days)

    table = pd.concat(tables, ignore_index=True)
    table["forecast_date"] = pd.to_datetime(table["forecast_date"])
    table["forecast_made_at"] = run_time
    columns = ["district", "province", "latitude", "longitude", "forecast_date",
               *DAILY_VARIABLES.values(), "forecast_made_at"]
    table = table[columns]

    # quality checks: a forecast with no rain values at all is useless
    if table["rain_mm"].isna().all():
        raise RuntimeError("The forecast has no rain values at all.")
    missing = int(table[list(DAILY_VARIABLES.values())].isna().sum().sum())
    if missing:
        log.warning("%d values are missing in today's forecast (kept as empty)", missing)
    return table
