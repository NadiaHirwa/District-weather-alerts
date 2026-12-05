"""Run everything, in order: districts -> forecast -> flags -> save -> pictures -> email."""

import argparse
import logging

import pandas as pd

from . import alerts, charts, dashboard, districts, email_report, forecast, store
from .settings import LOG_FILE, OUTPUTS_DIR, SETTINGS, email_settings

log = logging.getLogger("district_weather")


def setup_logging():
    """Messages go to the screen AND to outputs/logs/runs.log, with the time."""
    LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s  %(levelname)-7s  %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
        handlers=[logging.StreamHandler(), logging.FileHandler(LOG_FILE, encoding="utf-8")],
    )


def ran_recently(run_time, hours):
    """True if a forecast was already saved less than `hours` ago."""
    last = store.last_run_time()
    if last is None:
        return False
    return run_time - last < pd.Timedelta(hours=hours)


def run(run_time, send):
    """The six steps. Any problem stops the run with a clear message.
    Returns False if everything worked except sending the email."""
    limits = SETTINGS["alerts"]
    session = forecast.make_session(SETTINGS["forecast"]["user_agent"], SETTINGS["forecast"]["retries"])

    # 1. one point per district
    points = districts.load_district_points(session)
    log.info("1. %d district points ready", len(points))

    # 2. the forecast for all districts, in ONE request; keep the raw answer first
    answer = forecast.download_forecast(session, points, SETTINGS["forecast"])
    raw_path = forecast.save_raw(answer, run_time)
    table = forecast.to_table(answer, points, run_time)
    log.info("2. Forecast downloaded: %d district-days (raw answer: %s)", len(table), raw_path.name)
    first_day = table["forecast_date"].min()
    if first_day.date() != run_time.date():   # Open-Meteo's first day is always "today" in Kigali
        log.warning("Open-Meteo's forecast starts on %s but this computer thinks today is %s. "
                    "Check the computer's date and time.", f"{first_day:%d %b}", f"{run_time:%d %b}")

    # 3. flag heavy rain and strong gusts
    table = alerts.add_flags(table, limits["heavy_rain_mm"], limits["strong_gust_kmh"])
    at_risk = alerts.districts_at_risk(table, limits["days_ahead"])
    log.info("3. %d district(s) at risk in the next %d days", at_risk["district"].nunique(), limits["days_ahead"])
    wettest = email_report.wettest_days(table, limits["days_ahead"], how_many=1).iloc[0]
    log.info("   Most rain expected: %.0f mm in %s on %s", wettest["rain_mm"], wettest["district"],
             f"{wettest['forecast_date']:%a %d %b}")

    # 4. keep every run
    total_rows = store.add_to_history(table)
    store.save_latest(table, at_risk)
    log.info("4. Saved. The history now has %d rows", total_rows)

    # 5. pictures and the dashboard: extras, so if one fails the alerts still go out
    def try_to(what, draw, *args):
        try:
            return draw(*args)
        except Exception as error:
            log.warning("5. Could not make the %s (%s); continuing without it", what, error)
            return None

    shapes = try_to("map (district shapes)", districts.load_shapes, session)
    map_path = None
    if shapes is not None:
        map_path = try_to("map", charts.rain_map, shapes, table, at_risk, limits["days_ahead"], run_time)
    try_to("7-day rain chart", charts.rain_table_chart, table, limits["heavy_rain_mm"], run_time)
    try_to("province chart", charts.rain_by_province, table, run_time)
    try_to("districts-at-risk chart", charts.risk_per_day, table, run_time)
    try_to("temperature chart", charts.temperature_range, table, run_time)
    site = try_to("dashboard", dashboard.build_dashboard, table, at_risk, run_time, limits)
    log.info("5. Pictures saved in outputs/figures%s", f"; dashboard: {site}" if site else "")

    # 6. the email (a copy is always saved, so you can see it even without sending)
    mail = email_settings()
    sender = mail["EMAIL_FROM"] if mail else "not-set@example.com"
    receivers = mail["EMAIL_TO"] if mail else "not-set@example.com"
    msg = email_report.build_email(at_risk, run_time, limits["days_ahead"], limits, sender, receivers, map_path,
                                   table=table, csv_files=[OUTPUTS_DIR / "latest-alerts.csv",
                                                           OUTPUTS_DIR / "latest-forecast.csv"],
                                   links=SETTINGS.get("links"))
    (OUTPUTS_DIR / "latest-email.html").write_text(msg.get_body(("html",)).get_content(), encoding="utf-8")

    if not send:
        log.info("6. Email not sent (--no-email). A copy is in outputs/latest-email.html")
        return True
    if mail is None:
        log.warning("6. Email not sent: EMAIL_FROM, EMAIL_TO or EMAIL_APP_PASSWORD is missing in .env")
        return True
    try:
        email_report.send_email(msg, mail["EMAIL_APP_PASSWORD"],
                                SETTINGS["email"]["smtp_host"], SETTINGS["email"]["smtp_port"])
    except RuntimeError as error:
        # the forecast IS saved; only the email failed, so no "forecast failed" email (it would fail too)
        log.error("6. The forecast was saved, but the email could not be sent: %s", error)
        return False
    log.info("6. Email sent to %s", receivers)
    return True


def tell_about_failure(error, run_time, send):
    """If today's run failed, try to say so by email, so nobody waits for an alert that never comes."""
    mail = email_settings()
    if not send or mail is None:
        return
    msg = email_report.build_failure_email(error, run_time, mail["EMAIL_FROM"], mail["EMAIL_TO"])
    try:
        email_report.send_email(msg, mail["EMAIL_APP_PASSWORD"],
                                SETTINGS["email"]["smtp_host"], SETTINGS["email"]["smtp_port"])
        log.info("A 'forecast failed' email was sent")
    except RuntimeError as mail_error:
        log.error("The 'forecast failed' email could not be sent either: %s", mail_error)


def main(argv=None):
    """Returns 0 if everything worked, 1 if something failed (GitHub Actions then shows a red cross)."""
    parser = argparse.ArgumentParser(description="Daily heavy-rain and wind alerts for Rwanda's 30 districts.")
    parser.add_argument("--no-email", action="store_true", help="do everything except sending the email")
    parser.add_argument("--force", action="store_true",
                        help="run even if a forecast was already saved a few hours ago")
    args = parser.parse_args(argv)
    send = not args.no_email

    setup_logging()
    run_time = pd.Timestamp.now(tz=SETTINGS["forecast"]["timezone"]).floor("s")
    log.info("Run started")

    hours = SETTINGS["forecast"]["min_hours_between_runs"]
    if not args.force and ran_recently(run_time, hours):
        log.info("Skipped: a forecast was already saved less than %d hours ago. "
                 "Open-Meteo updates a few times a day, so asking again so soon wastes its resources. "
                 "Use --force to run anyway.", hours)
        return 0

    try:
        email_ok = run(run_time, send)
    except Exception as error:
        log.error("Run failed: %s", error)
        tell_about_failure(error, run_time, send)
        return 1
    if not email_ok:
        return 1   # GitHub Actions shows a red cross, so we notice the email problem
    log.info("Run finished")
    return 0
