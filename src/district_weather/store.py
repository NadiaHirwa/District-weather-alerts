"""Keep every run in one Parquet file, and save today's tables as CSV."""

import pandas as pd

from .settings import HISTORY_FILE, OUTPUTS_DIR


def last_run_time():
    """When the script last saved a forecast (None if it never ran)."""
    if not HISTORY_FILE.exists():
        return None
    times = pd.read_parquet(HISTORY_FILE, columns=["forecast_made_at"])["forecast_made_at"]
    return times.max()


def add_to_history(table):
    """Add this run to outputs/forecasts.parquet (create it the first time)."""
    if HISTORY_FILE.exists():
        old = pd.read_parquet(HISTORY_FILE)
        table = pd.concat([old, table], ignore_index=True)
    # running the script twice with the same result must not create copies
    table = table.drop_duplicates(subset=["district", "forecast_date", "forecast_made_at"], keep="last")
    OUTPUTS_DIR.mkdir(parents=True, exist_ok=True)
    table.to_parquet(HISTORY_FILE, index=False)
    return len(table)


def save_latest(table, at_risk):
    """Today's full forecast and today's alert list, easy to open in Excel."""
    table.to_csv(OUTPUTS_DIR / "latest-forecast.csv", index=False)
    at_risk.to_csv(OUTPUTS_DIR / "latest-alerts.csv", index=False)
