"""Read the settings file, the secrets in .env, and define where every file goes."""

import os
import tomllib
from pathlib import Path

from dotenv import load_dotenv

# Run the script from the project folder (the folder that contains settings.toml).
ROOT = Path.cwd()
if not (ROOT / "settings.toml").exists():
    raise SystemExit("Please run this from the project folder (the one with settings.toml).")

load_dotenv(ROOT / ".env")  # puts EMAIL_FROM, EMAIL_TO, EMAIL_APP_PASSWORD in os.environ

with open(ROOT / "settings.toml", "rb") as f:
    SETTINGS = tomllib.load(f)

# Where files go (the template's folder rules: data/ for inputs, outputs/ for results)
BOUNDARIES_DIR = ROOT / "data" / "admin-boundaries"
BOUNDARIES_FILE = BOUNDARIES_DIR / "rwa-adm2.geojson"
PROVINCES_FILE = BOUNDARIES_DIR / "district-provinces.csv"
POINTS_FILE = ROOT / "data" / "derived-datasets" / "district-points.csv"
RAW_DIR = ROOT / "data" / "raw-data" / "open-meteo"

OUTPUTS_DIR = ROOT / "outputs"
HISTORY_FILE = OUTPUTS_DIR / "forecasts.parquet"
FIGURES_DIR = OUTPUTS_DIR / "figures"
LOG_FILE = OUTPUTS_DIR / "logs" / "runs.log"


def email_settings():
    """Return the email addresses and password from .env, or None if any is missing."""
    names = ["EMAIL_FROM", "EMAIL_TO", "EMAIL_APP_PASSWORD"]
    values = {name: os.environ.get(name, "").strip() for name in names}
    if not all(values.values()):
        return None
    return values
