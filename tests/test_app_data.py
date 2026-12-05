"""Tests for the dashboard's data functions (app_data.py), with small fake tables.
No internet and no files from outputs/ are needed. Run them with:  pytest
"""

import json

import pandas as pd

from district_weather import app_data

RUN_1 = pd.Timestamp("2026-12-04 06:00", tz="Africa/Kigali")
RUN_2 = pd.Timestamp("2026-12-05 06:00", tz="Africa/Kigali")


def fake_run(run_time, first_day, rubavu_rain, huye_gust):
    """A fake forecast run: 2 districts x 3 days, already flagged with 30 mm and 50 km/h."""
    days = pd.date_range(first_day, periods=3)
    rows = []
    for i, d in enumerate(days):
        rows.append({"district": "Rubavu", "province": "Western", "latitude": -1.68, "longitude": 29.35,
                     "forecast_date": d, "rain_mm": rubavu_rain[i], "rain_chance_pct": 80,
                     "temp_max_c": 24.0, "temp_min_c": 14.0, "gust_max_kmh": 20.0, "forecast_made_at": run_time})
        rows.append({"district": "Huye", "province": "Southern", "latitude": -2.6, "longitude": 29.74,
                     "forecast_date": d, "rain_mm": 2.0, "rain_chance_pct": 40,
                     "temp_max_c": 27.0, "temp_min_c": 16.0, "gust_max_kmh": huye_gust[i], "forecast_made_at": run_time})
    table = pd.DataFrame(rows)
    table["heavy_rain"] = table["rain_mm"] >= 30
    table["strong_gust"] = table["gust_max_kmh"] >= 50
    table["at_risk"] = table["heavy_rain"] | table["strong_gust"]
    return table


# Run 1 (4 Dec) forecasts 4-6 Dec, run 2 (5 Dec) forecasts 5-7 Dec: 5 and 6 Dec are in both runs.
HISTORY = pd.concat([
    fake_run(RUN_1, "2026-12-04", rubavu_rain=[5.0, 20.0, 35.0], huye_gust=[20.0, 20.0, 20.0]),
    fake_run(RUN_2, "2026-12-05", rubavu_rain=[10.0, 40.0, 0.0], huye_gust=[20.0, 55.0, 20.0]),
], ignore_index=True)


def latest():
    return app_data.pick_run(HISTORY, RUN_2)


def test_runs_newest_first_and_pick_one():
    assert app_data.list_runs(HISTORY) == [RUN_2, RUN_1]
    table = latest()
    assert len(table) == 6                                  # 2 districts x 3 days
    assert (table["forecast_made_at"] == RUN_2).all()


def test_forecast_days_in_order():
    assert app_data.forecast_days(latest()) == list(pd.date_range("2026-12-05", periods=3))


def test_reflag_uses_new_limits_and_keeps_the_data():
    table = latest()
    lower = app_data.reflag(table, heavy_rain_mm=10, strong_gust_kmh=100)
    rubavu = lower[lower["district"] == "Rubavu"]
    assert rubavu["heavy_rain"].tolist() == [True, True, False]  # 10 mm now counts as heavy
    assert not lower["strong_gust"].any()                         # 55 km/h is below 100
    assert table["strong_gust"].sum() == 1                        # the original table is unchanged


def test_keep_days_and_provinces():
    table = latest()
    first_two = app_data.forecast_days(table)[:2]
    assert len(app_data.keep_days(table, first_two)) == 4
    assert set(app_data.keep_provinces(table, ["Western"])["district"]) == {"Rubavu"}


def test_alert_list_sorted_by_date_then_rain():
    at_risk = app_data.alert_list(latest())
    # 6 Dec: Rubavu (40 mm, heavy rain) before Huye (2 mm, strong wind)
    assert at_risk[["district", "rain_mm"]].values.tolist() == [["Rubavu", 40.0], ["Huye", 2.0]]


def test_three_day_totals_per_district():
    summary = app_data.district_summary(latest()).set_index("district")
    assert summary.loc["Rubavu", "rain_total_mm"] == 50.0       # 10 + 40 + 0
    assert summary.loc["Huye", "gust_max_kmh"] == 55.0
    assert summary.loc["Rubavu", "at_risk"] and summary.loc["Huye", "at_risk"]
    assert summary.loc["Rubavu", "heavy_rain_days"] == 1


def test_key_numbers():
    numbers = app_data.key_numbers(latest())
    assert numbers["districts_at_risk"] == 2 and numbers["districts_shown"] == 2
    assert numbers["wettest_district"] == "Rubavu" and numbers["wettest_mm"] == 40.0
    assert numbers["wettest_day"] == pd.Timestamp("2026-12-06")
    assert numbers["windiest_district"] == "Huye" and numbers["windiest_kmh"] == 55.0
    assert numbers["wettest_province"] == "Western"


def test_key_numbers_of_nothing():
    assert app_data.key_numbers(latest().iloc[0:0]) is None


def test_province_rain():
    per_day = app_data.province_daily_rain(latest())
    assert len(per_day) == 6                                    # 2 provinces x 3 days
    western = per_day[per_day["province"] == "Western"]["rain_mm"].tolist()
    assert western == [10.0, 40.0, 0.0]
    assert app_data.province_average_rain(latest()).index[0] == "Western"


def test_rain_grid_wettest_on_top():
    grid = app_data.rain_grid(latest())
    assert grid.shape == (2, 3)                                 # districts x days
    assert grid.index[0] == "Rubavu"


def test_one_district():
    huye = app_data.one_district(latest(), "Huye")
    assert len(huye) == 3 and set(huye["district"]) == {"Huye"}


def test_forecast_changes_between_runs():
    changes = app_data.forecast_changes(HISTORY, "Rubavu")
    # only 5 and 6 Dec were forecast by both runs
    assert app_data.forecast_days(changes) == [pd.Timestamp("2026-12-05"), pd.Timestamp("2026-12-06")]
    dec_6 = changes[changes["forecast_date"] == "2026-12-06"]
    assert dec_6["rain_mm"].tolist() == [35.0, 40.0]           # run 1, then run 2
    assert dec_6["rain_change_mm"].tolist()[1] == 5.0          # 5 mm more than the day before


def test_forecast_changes_with_one_run():
    one_run = app_data.pick_run(HISTORY, RUN_2)
    assert app_data.forecast_changes(one_run, "Rubavu").empty


def test_load_history_when_file_is_missing(tmp_path):
    assert app_data.load_history(tmp_path / "forecasts.parquet") is None


def test_alert_limits_come_from_settings_toml():
    limits = app_data.load_alert_limits()
    assert set(limits) >= {"heavy_rain_mm", "strong_gust_kmh", "days_ahead"}


def test_shapes_are_turned_clockwise_for_the_map(tmp_path):
    from shapely.geometry import shape
    square = [[[29, -2], [30, -2], [30, -1], [29, -1], [29, -2]]]          # anticlockwise, like geoBoundaries
    path = tmp_path / "shapes.geojson"
    path.write_text(json.dumps({"type": "FeatureCollection", "features": [
        {"type": "Feature", "properties": {"shapeName": "Test"},
         "geometry": {"type": "Polygon", "coordinates": square}}]}))
    shapes = app_data.load_shapes(path)
    assert not shape(shapes["features"][0]["geometry"]).exterior.is_ccw   # now clockwise
    assert shapes["features"][0]["properties"]["shapeName"] == "Test"
