"""Tests with a fake Open-Meteo answer, so they run without the internet.
Run them from the project folder with:  pytest
"""

import pandas as pd

from district_weather import alerts, email_report, forecast

RUN_TIME = pd.Timestamp("2026-12-05 06:00", tz="Africa/Kigali")
POINTS = pd.DataFrame({
    "district": ["Rubavu", "Huye"],
    "province": ["Western", "Southern"],
    "latitude": [-1.68, -2.6],
    "longitude": [29.35, 29.74],
})


def fake_forecast(rain, gust):
    """What Open-Meteo sends for one place: 7 days of values."""
    days = pd.date_range("2026-12-05", periods=7).strftime("%Y-%m-%d").tolist()
    return {"latitude": -1.7, "longitude": 29.3, "daily": {
        "time": days,
        "precipitation_sum": rain,
        "precipitation_probability_max": [80] * 7,
        "temperature_2m_max": [25.0] * 7,
        "temperature_2m_min": [15.0] * 7,
        "wind_gusts_10m_max": gust,
    }}


ANSWER = [
    fake_forecast(rain=[5, 30, 42, 0, 0, 0, 60], gust=[20] * 7),       # Rubavu: heavy on days 2, 3 and 7
    fake_forecast(rain=[1, 2, 3, 4, 5, 6, 7], gust=[20, 55, 20, 20, 20, 20, 20]),  # Huye: wind on day 2
]


def test_table_has_every_field():
    table = forecast.to_table(ANSWER, POINTS, RUN_TIME)
    assert len(table) == 14  # 2 districts x 7 days
    assert list(table.columns) == ["district", "province", "latitude", "longitude", "forecast_date",
                                   "rain_mm", "rain_chance_pct", "temp_max_c", "temp_min_c",
                                   "gust_max_kmh", "forecast_made_at"]
    # the coordinates are the ones WE asked for, not Open-Meteo's grid point
    assert table.loc[table.district == "Rubavu", "latitude"].iloc[0] == -1.68


def test_flags_use_the_limits():
    table = alerts.add_flags(forecast.to_table(ANSWER, POINTS, RUN_TIME), 30, 50)
    rubavu = table[table.district == "Rubavu"]
    assert rubavu["heavy_rain"].tolist() == [False, True, True, False, False, False, True]  # 30 mm counts
    assert table["strong_gust"].sum() == 1


def test_only_next_days_sorted_by_date_then_rain():
    table = alerts.add_flags(forecast.to_table(ANSWER, POINTS, RUN_TIME), 30, 50)
    at_risk = alerts.districts_at_risk(table, days_ahead=3)
    # day 7 (60 mm) is too far away; day 2 has Rubavu (30 mm) before Huye (2 mm, wind)
    assert at_risk[["district", "rain_mm"]].values.tolist() == [["Rubavu", 30], ["Huye", 2], ["Rubavu", 42]]


def test_email_lists_districts():
    table = alerts.add_flags(forecast.to_table(ANSWER, POINTS, RUN_TIME), 30, 50)
    at_risk = alerts.districts_at_risk(table, 3)
    limits = {"heavy_rain_mm": 30, "strong_gust_kmh": 50}
    msg = email_report.build_email(at_risk, RUN_TIME, 3, limits, "a@example.com", "b@example.com")
    assert "2 district(s) at risk" in msg["Subject"]
    assert "Rubavu" in msg.get_body(("html",)).get_content()


def test_email_when_nothing_at_risk():
    table = alerts.add_flags(forecast.to_table(ANSWER, POINTS, RUN_TIME), 100, 100)
    msg = email_report.build_email(alerts.districts_at_risk(table, 3), RUN_TIME, 3,
                                   {"heavy_rain_mm": 100, "strong_gust_kmh": 100}, "a@example.com", "b@example.com")
    assert "no district at risk" in msg["Subject"]


class FakeResponse:
    status_code = 200

    def __init__(self, data):
        self.data = data

    def raise_for_status(self):
        pass

    def json(self):
        return self.data


class FakeSession:
    def __init__(self, data):
        self.data = data
        self.calls = []

    def get(self, url, params=None, timeout=None):
        self.calls.append(params)
        return FakeResponse(self.data)


def test_one_request_for_all_districts():
    session = FakeSession(ANSWER)
    settings = {"url": "https://example.com", "timezone": "Africa/Kigali", "forecast_days": 7}
    forecast.download_forecast(session, POINTS, settings)
    assert len(session.calls) == 1
    assert session.calls[0]["latitude"] == "-1.68,-2.6"


def test_single_place_answer_is_a_dict():
    session = FakeSession(ANSWER[0])  # Open-Meteo sends a dict, not a list, for one place
    settings = {"url": "https://example.com", "timezone": "Africa/Kigali", "forecast_days": 7}
    assert len(forecast.download_forecast(session, POINTS.head(1), settings)) == 1


# ---------- what happens when things go wrong ----------

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
import requests

from district_weather import pipeline

SETTINGS = {"url": "https://example.com", "timezone": "Africa/Kigali", "forecast_days": 7, "timeout_seconds": 5}


class RaisingSession:
    """Pretends the network failed in a given way."""
    def __init__(self, error):
        self.error = error

    def get(self, *args, **kwargs):
        raise self.error


class AnswerSession:
    """Pretends Open-Meteo answered with a given code and text."""
    def __init__(self, status, text):
        self.status, self.text = status, text

    def get(self, *args, **kwargs):
        r = requests.Response()
        r.status_code, r._content = self.status, self.text.encode()
        return r


@pytest.mark.parametrize("error, message", [
    (requests.exceptions.RetryError(), "even after waiting and retrying"),
    (requests.exceptions.ConnectTimeout(), "did not answer in time"),
    (requests.exceptions.ConnectionError(), "Check the internet connection"),
])
def test_network_problems_give_clear_messages(error, message):
    with pytest.raises(RuntimeError, match=message):
        forecast.download_forecast(RaisingSession(error), POINTS, SETTINGS)


def test_bad_request_shows_open_meteo_reason():
    session = AnswerSession(400, json.dumps({"error": True, "reason": "Latitude must be in range of -90 to 90"}))
    with pytest.raises(RuntimeError, match="Latitude must be in range"):
        forecast.download_forecast(session, POINTS, SETTINGS)


def test_answer_that_is_not_json():
    with pytest.raises(RuntimeError, match="not valid JSON"):
        forecast.download_forecast(AnswerSession(200, "<html>maintenance</html>"), POINTS, SETTINGS)


def test_answer_without_forecast():
    with pytest.raises(RuntimeError, match="no daily forecast"):
        forecast.download_forecast(AnswerSession(200, json.dumps([{}, {}])), POINTS, SETTINGS)


def test_retries_and_waits_when_server_is_busy():
    """A real little server on this computer: answers '503 busy' twice, then the forecast."""
    calls = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            calls.append(self.headers["User-Agent"])
            if len(calls) <= 2:
                self.send_response(503)
                self.end_headers()
                return
            body = json.dumps(ANSWER).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    session = forecast.make_session("test-agent/1.0", retries=5)
    session.mount("http://", session.get_adapter("https://"))  # same retry rules for this local http server
    settings = {**SETTINGS, "url": f"http://127.0.0.1:{server.server_port}/v1/forecast"}

    answer = forecast.download_forecast(session, POINTS, settings)
    server.shutdown()
    assert len(answer) == 2
    assert len(calls) == 3                    # 2 failures + 1 success
    assert calls[0] == "test-agent/1.0"       # we said who we are


def test_does_not_ask_again_too_soon(monkeypatch):
    now = pd.Timestamp("2026-12-05 06:00", tz="Africa/Kigali")
    monkeypatch.setattr(pipeline.store, "last_run_time", lambda: now - pd.Timedelta(hours=2))
    assert pipeline.ran_recently(now, 6)
    monkeypatch.setattr(pipeline.store, "last_run_time", lambda: now - pd.Timedelta(hours=24))
    assert not pipeline.ran_recently(now, 6)
    monkeypatch.setattr(pipeline.store, "last_run_time", lambda: None)   # first run ever
    assert not pipeline.ran_recently(now, 6)


def test_failure_email_explains_the_problem():
    msg = email_report.build_failure_email("Could not reach Open-Meteo.", RUN_TIME, "a@example.com", "b@example.com")
    assert "could NOT be made" in msg["Subject"]
    assert "Could not reach Open-Meteo." in msg.get_content()


def test_dashboard_page_is_made(tmp_path, monkeypatch):
    from district_weather import dashboard
    monkeypatch.setattr(dashboard, "SITE_DIR", tmp_path / "site")
    monkeypatch.setattr(dashboard, "FIGURES_DIR", tmp_path / "figures")
    table = alerts.add_flags(forecast.to_table(ANSWER, POINTS, RUN_TIME), 30, 50)
    at_risk = alerts.districts_at_risk(table, 3)
    page = dashboard.build_dashboard(table, at_risk, RUN_TIME, {"heavy_rain_mm": 30, "strong_gust_kmh": 50,
                                                                "days_ahead": 3})
    html = page.read_text()
    assert "2 / 30" in html            # districts at risk
    assert "Rubavu" in html and "Open-Meteo" in html


def test_email_tries_port_587_when_465_is_blocked(monkeypatch):
    """Like on Nadia's network: port 465 closes the connection, port 587 works."""
    import smtplib
    sent = []

    class Blocked465:
        def __init__(self, *args, **kwargs):
            raise smtplib.SMTPServerDisconnected("Connection unexpectedly closed")

    class Works587:
        def __init__(self, host, port, timeout=None):
            self.port = port

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def starttls(self):
            pass

        def login(self, user, password):
            pass

        def send_message(self, msg):
            sent.append(self.port)

    monkeypatch.setattr(smtplib, "SMTP_SSL", Blocked465)
    monkeypatch.setattr(smtplib, "SMTP", Works587)
    msg = email_report.build_failure_email("test", RUN_TIME, "a@example.com", "b@example.com")
    email_report.send_email(msg, "password", "smtp.gmail.com", 465)
    assert sent == [587]


# ---------- what the daily email contains ----------

def test_email_gives_key_numbers_links_and_csv_files(tmp_path):
    table = alerts.add_flags(forecast.to_table(ANSWER, POINTS, RUN_TIME), 30, 50)
    at_risk = alerts.districts_at_risk(table, 3)
    csv_file = tmp_path / "latest-alerts.csv"
    at_risk.to_csv(csv_file, index=False)
    links = {"dashboard": "https://example.com/page", "app": "https://example.com/app"}
    msg = email_report.build_email(at_risk, RUN_TIME, 3, {"heavy_rain_mm": 30, "strong_gust_kmh": 50},
                                   "a@example.com", "b@example.com", table=table, csv_files=[csv_file],
                                   links=links)
    text = msg.get_body(("plain",)).get_content()
    assert "Most rain in one day: 42 mm in Rubavu" in text     # day 3, inside the 3-day window
    assert "Strongest gust: 55 km/h in Huye" in text
    assert "https://example.com/app" in text
    assert "heavy rain" in msg.get_body(("html",)).get_content()
    attached = [part.get_filename() for part in msg.iter_attachments()]
    assert attached == ["latest-alerts.csv"]


def test_email_without_risk_shows_the_wettest_days():
    table = alerts.add_flags(forecast.to_table(ANSWER, POINTS, RUN_TIME), 100, 100)
    msg = email_report.build_email(alerts.districts_at_risk(table, 3), RUN_TIME, 3,
                                   {"heavy_rain_mm": 100, "strong_gust_kmh": 100},
                                   "a@example.com", "b@example.com", table=table)
    text = msg.get_body(("plain",)).get_content()
    assert "No district is expected to reach the alert limits." in text
    assert "Closest to the heavy-rain limit (100 mm):" in text
    assert text.index("Rubavu (Western): 42 mm") < text.index("Rubavu (Western): 30 mm")  # most rain first


def test_why_gives_the_reasons_in_words():
    row = pd.Series({"heavy_rain": True, "strong_gust": True})
    assert email_report.why(row) == "heavy rain, strong wind"
