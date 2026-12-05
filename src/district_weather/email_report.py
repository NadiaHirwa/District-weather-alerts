"""Write the daily email (list of districts at risk) and send it with Gmail."""

import logging
import smtplib
from email.message import EmailMessage

log = logging.getLogger(__name__)


def why(row):
    """Why a district-day is at risk, in words: 'heavy rain', 'strong wind' or both."""
    reasons = []
    if row.heavy_rain:
        reasons.append("heavy rain")
    if row.strong_gust:
        reasons.append("strong wind")
    return ", ".join(reasons)


def key_numbers(table, days_ahead):
    """Three short facts about the next days, the same as on the dashboard:
    the most rain in one day, the strongest gust and the wettest province."""
    first_days = sorted(table["forecast_date"].unique())[:days_ahead]
    soon = table[table["forecast_date"].isin(first_days)]
    wettest = soon.loc[soon["rain_mm"].idxmax()]
    windiest = soon.loc[soon["gust_max_kmh"].idxmax()]
    province_rain = soon.groupby("province")["rain_mm"].mean().sort_values(ascending=False)
    return [
        f"Most rain in one day: {wettest['rain_mm']:.0f} mm in {wettest['district']} "
        f"on {wettest['forecast_date']:%a %d %b}",
        f"Strongest gust: {windiest['gust_max_kmh']:.0f} km/h in {windiest['district']} "
        f"on {windiest['forecast_date']:%a %d %b}",
        f"Wettest province: {province_rain.index[0]} ({province_rain.iloc[0]:.1f} mm a day per district)",
    ]


def wettest_days(table, days_ahead, how_many=5):
    """The district-days with the most rain in the next days, most rain first.
    Shown when no district is at risk, so the officer still sees who is closest to the limit."""
    first_days = sorted(table["forecast_date"].unique())[:days_ahead]
    soon = table[table["forecast_date"].isin(first_days)]
    return soon.sort_values("rain_mm", ascending=False).head(how_many)


def build_email(at_risk, run_time, days_ahead, limits, sender, receivers, map_path=None, table=None,
                csv_files=(), links=None):
    """An email with a short table of the district-days at risk, sorted by date and rain.
    If `table` (today's full forecast) is given, the email also gives three key numbers.
    `csv_files` are today's tables (alerts and full forecast), attached so they open in Excel.
    `links` (from settings.toml) adds links to the two dashboards at the bottom."""
    facts = key_numbers(table, days_ahead) if table is not None else []
    n_districts = at_risk["district"].nunique()
    if n_districts:
        subject = f"Weather alert {run_time:%d %b %Y}: {n_districts} district(s) at risk in the next {days_ahead} days"
    else:
        subject = f"Weather alert {run_time:%d %b %Y}: no district at risk in the next {days_ahead} days"

    rule = (f"At risk = rain of {limits['heavy_rain_mm']} mm or more in a day, "
            f"or wind gusts of {limits['strong_gust_kmh']} km/h or more.")

    # plain text version (for email apps that do not show HTML)
    lines = [subject, "", rule, ""]
    if facts:
        lines += [f"- {fact}" for fact in facts] + [""]
    if at_risk.empty:
        lines.append("No district is expected to reach the alert limits.")
    for _, r in at_risk.iterrows():
        lines.append(f"{r.forecast_date:%a %d %b}  {r.district} ({r.province}): "
                     f"{r.rain_mm:.0f} mm, chance {r.rain_chance_pct:.0f}%, gusts {r.gust_max_kmh:.0f} km/h")

    # HTML version: a simple table
    rows = "".join(
        f"<tr><td>{r.forecast_date:%a %d %b}</td><td><b>{r.district}</b></td><td>{r.province}</td>"
        f"<td style='text-align:right'>{r.rain_mm:.0f}</td><td style='text-align:right'>{r.rain_chance_pct:.0f}%</td>"
        f"<td style='text-align:right'>{r.gust_max_kmh:.0f}</td>"
        f"<td>{why(r)}</td></tr>"
        for _, r in at_risk.iterrows()
    )
    if rows:
        table_html = (
            "<table cellpadding='6' style='border-collapse:collapse;font-family:Arial;font-size:14px'>"
            "<tr style='background:#e8f1fc'><th align='left'>Day</th><th align='left'>District</th>"
            "<th align='left'>Province</th><th>Rain (mm)</th><th>Chance</th><th>Gusts (km/h)</th>"
            f"<th align='left'>Why</th></tr>{rows}</table>"
        )
    else:
        table_html = "<p><b>No district is expected to reach the alert limits.</b></p>"
        if table is not None:
            closest = wettest_days(table, days_ahead)
            items = "".join(f"<li>{r.forecast_date:%a %d %b}: {r.district} ({r.province}), "
                            f"{r.rain_mm:.0f} mm, chance {r.rain_chance_pct:.0f}%</li>"
                            for _, r in closest.iterrows())
            table_html += (f"<p style='margin-bottom:4px'>Closest to the heavy-rain limit "
                           f"({limits['heavy_rain_mm']} mm):</p><ul style='margin-top:0'>{items}</ul>")
            lines += ["", f"Closest to the heavy-rain limit ({limits['heavy_rain_mm']} mm):"]
            lines += [f"  {r.forecast_date:%a %d %b}  {r.district} ({r.province}): {r.rain_mm:.0f} mm"
                      for _, r in closest.iterrows()]
    facts_html = ""
    if facts:
        items = "".join(f"<li>{fact}</li>" for fact in facts)
        facts_html = f"<p style='margin-bottom:4px'><b>In the next {days_ahead} days</b></p><ul style='margin-top:0'>{items}</ul>"
    links_html = ""
    if links:
        links_html = (f"<p>See all districts and days: <a href='{links['dashboard']}'>daily page</a> · "
                      f"<a href='{links['app']}'>interactive dashboard</a></p>")
    html = (
        f"<div style='font-family:Arial;color:#1f2328'><h2 style='margin-bottom:4px'>{subject}</h2>"
        f"<p style='color:#6b7280;margin-top:0'>{rule}</p>{facts_html}{table_html}{links_html}"
        f"<p style='color:#6b7280;font-size:12px'>Forecast made {run_time:%d %b %Y at %H:%M} (Kigali time). "
        "Weather data by Open-Meteo.com (CC BY 4.0). Attached: the map of expected rain and "
        "today's tables (CSV, open them in Excel).</p></div>"
    )

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = sender
    msg["To"] = receivers
    if links:
        lines += ["", f"Daily page: {links['dashboard']}", f"Interactive dashboard: {links['app']}"]
    lines += ["", f"Forecast made {run_time:%d %b %Y at %H:%M} (Kigali time).",
              "Weather data by Open-Meteo.com (CC BY 4.0)."]
    msg.set_content("\n".join(lines))
    msg.add_alternative(html, subtype="html")
    if map_path is not None and map_path.exists():
        msg.add_attachment(map_path.read_bytes(), maintype="image", subtype="png", filename=map_path.name)
    for path in csv_files:
        if path.exists():
            msg.add_attachment(path.read_bytes(), maintype="text", subtype="csv", filename=path.name)
    return msg


def build_failure_email(error, run_time, sender, receivers):
    """A short email saying that today's forecast could not be made, and why."""
    msg = EmailMessage()
    msg["Subject"] = f"Weather alert {run_time:%d %b %Y}: today's forecast could NOT be made"
    msg["From"] = sender
    msg["To"] = receivers
    msg.set_content(
        f"The district weather script ran at {run_time:%H:%M} (Kigali time) but stopped:\n\n"
        f"    {error}\n\n"
        "No alert list could be made today. Please check the official forecast at "
        "https://www.meteorwanda.gov.rw and the run log (outputs/logs/runs.log)."
    )
    return msg


def login_and_send(server, msg, password):
    server.login(msg["From"], password)
    server.send_message(msg)


def send_email(msg, password, host, port):
    """Send through Gmail. The password is a Gmail APP password, kept in .env.
    Tries the secure port (465) first; some networks block it, so then tries port 587.
    Problems become a RuntimeError with a clear message."""
    try:
        with smtplib.SMTP_SSL(host, port, timeout=60) as server:
            login_and_send(server, msg, password)
        return
    except smtplib.SMTPAuthenticationError:
        raise RuntimeError("Gmail refused the login. Use a Gmail APP password (16 letters), "
                           "not your normal password, and check EMAIL_FROM.") from None
    except (smtplib.SMTPException, OSError) as error:
        log.warning("Sending on port %d did not work (%s); trying port 587", port, error)

    try:
        with smtplib.SMTP(host, 587, timeout=60) as server:
            server.starttls()                     # switch to an encrypted connection
            login_and_send(server, msg, password)
    except smtplib.SMTPAuthenticationError:
        raise RuntimeError("Gmail refused the login. Use a Gmail APP password (16 letters), "
                           "not your normal password, and check EMAIL_FROM.") from None
    except (smtplib.SMTPException, OSError) as error:
        raise RuntimeError(f"Could not send the email on port {port} or 587 ({error}). "
                           "This network may block email; try another network.") from None
