"""One point (the centre) for each of Rwanda's 30 districts, with its province."""

import json
import logging
import time

import geopandas as gpd
import pandas as pd

from .settings import BOUNDARIES_DIR, BOUNDARIES_FILE, POINTS_FILE, PROVINCES_FILE

log = logging.getLogger(__name__)

GEOBOUNDARIES_API = "https://www.geoboundaries.org/api/current/gbOpen/RWA/ADM2/"


def download_boundaries(session):
    """Download Rwanda's district shapes from geoBoundaries (only the first time)."""
    if BOUNDARIES_FILE.exists():
        return BOUNDARIES_FILE

    r = session.get(GEOBOUNDARIES_API, timeout=60)
    r.raise_for_status()
    meta = r.json()
    # keep the information about the file (source, licence, date) next to it
    (BOUNDARIES_DIR / "rwa-adm2-meta.json").write_text(json.dumps(meta, indent=2))

    url = meta.get("simplifiedGeometryGeoJSON") or meta["gjDownloadURL"]
    time.sleep(1)  # a short, polite pause between the two requests
    r = session.get(url, timeout=120)
    r.raise_for_status()
    BOUNDARIES_FILE.write_bytes(r.content)
    log.info("Downloaded the district boundaries to %s", BOUNDARIES_FILE)
    return BOUNDARIES_FILE


def load_shapes(session):
    """The 30 district shapes as a GeoDataFrame."""
    return gpd.read_file(download_boundaries(session))


def simple_name(names):
    """'Gasabo', ' gasabo ', 'Gasabo District' -> 'gasabo', so names can be matched."""
    return names.str.lower().str.replace("district", "").str.strip()


def load_district_points(session):
    """District, province, latitude, longitude: one row per district.

    The first run computes the centres from the shapes and saves them to a CSV.
    Later runs just read that CSV.
    """
    if POINTS_FILE.exists():
        return pd.read_csv(POINTS_FILE)

    shapes = load_shapes(session)
    metric = shapes.to_crs(32735)  # UTM zone 35 South: metres, so the centre is correct
    centres = metric.centroid
    # if a district has an odd shape and its centre falls outside it, use a point inside instead
    outside = ~centres.within(metric.geometry)
    centres[outside] = metric.geometry[outside].representative_point()
    centres = centres.to_crs(4326)  # back to latitude and longitude

    points = pd.DataFrame({
        "district": shapes["shapeName"],
        "latitude": centres.y.round(4),
        "longitude": centres.x.round(4),
    })

    provinces = pd.read_csv(PROVINCES_FILE)
    points["key"] = simple_name(points["district"])
    provinces["key"] = simple_name(provinces["district"])
    points = points.merge(provinces[["key", "province"]], on="key", how="left")

    missing = points.loc[points["province"].isna(), "district"].tolist()
    if missing:
        raise ValueError(f"No province found for {missing}. Check the names in {PROVINCES_FILE}.")
    if len(points) != 30:
        log.warning("Expected 30 districts, found %d", len(points))

    points = points[["district", "province", "latitude", "longitude"]].sort_values(["province", "district"])
    POINTS_FILE.parent.mkdir(parents=True, exist_ok=True)
    points.to_csv(POINTS_FILE, index=False)
    log.info("Saved the district centres to %s", POINTS_FILE)
    return points
