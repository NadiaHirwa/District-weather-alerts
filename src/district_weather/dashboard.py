"""A one-page website (outputs/site/index.html) with today's alerts, map and charts.
GitHub Actions publishes it every morning on GitHub Pages."""

import shutil

import pandas as pd

from .settings import FIGURES_DIR, OUTPUTS_DIR

SITE_DIR = OUTPUTS_DIR / "site"

STYLE = """
body { font-family: Arial, Helvetica, sans-serif; color: #1f2328; margin: 0; background: #f6f8fa; }
header { background: #0b3d7a; color: white; padding: 28px 40px; }
header h1 { margin: 0 0 6px 0; font-size: 28px; }
header p { margin: 0; color: #cfe0f5; }
main { max-width: 1100px; margin: 0 auto; padding: 24px 40px 40px; }
.tiles { display: grid; grid-template-columns: repeat(4, 1fr); gap: 16px; margin-bottom: 24px; }
.tile { background: white; border-radius: 10px; padding: 16px 18px; border: 1px solid #e5e7eb; }
.tile .label { color: #6b7280; font-size: 13px; }
.tile .value { font-size: 30px; font-weight: bold; margin: 4px 0; }
.tile .note { color: #6b7280; font-size: 13px; }
.tile.risk .value { color: #b42318; }
section { background: white; border-radius: 10px; padding: 20px 24px; border: 1px solid #e5e7eb; margin-bottom: 24px; }
h2 { margin-top: 0; font-size: 20px; }
.grid2 { display: grid; grid-template-columns: 1fr 1fr; gap: 24px; }
img { max-width: 100%; }
table { border-collapse: collapse; width: 100%; font-size: 14px; }
th { text-align: left; background: #e8f1fc; padding: 8px; }
td { padding: 7px 8px; border-bottom: 1px solid #eef0f2; }
td.num, th.num { text-align: right; }
.tag { display: inline-block; padding: 2px 8px; border-radius: 10px; font-size: 12px; margin-right: 4px; }
.tag.rain { background: #e8f1fc; color: #0b3d7a; }
.tag.wind { background: #fdeee4; color: #9a3d08; }
footer { color: #6b7280; font-size: 13px; text-align: center; padding: 10px 0 30px; }
@media (max-width: 800px) { .tiles, .grid2 { grid-template-columns: 1fr 1fr; } main, header { padding-left: 16px; padding-right: 16px; } }
"""


def tile(label, value, note, risk=False):
    return (f"<div class='tile{' risk' if risk else ''}'><div class='label'>{label}</div>"
            f"<div class='value'>{value}</div><div class='note'>{note}</div></div>")


def why(row):
    """Coloured labels saying why a district-day is at risk."""
    tags = ""
    if row.heavy_rain:
        tags += "<span class='tag rain'>heavy rain</span>"
    if row.strong_gust:
        tags += "<span class='tag wind'>strong wind</span>"
    return tags


def figure(name, alt):
    if (SITE_DIR / "figures" / name).exists():
        return f"<img src='figures/{name}' alt='{alt}'>"
    return f"<p style='color:#6b7280'>({alt}: not available today)</p>"


def build_dashboard(table, at_risk, run_time, limits):
    """Write outputs/site/index.html and copy the pictures next to it."""
    (SITE_DIR / "figures").mkdir(parents=True, exist_ok=True)
    for png in FIGURES_DIR.glob("*.png"):
        shutil.copy(png, SITE_DIR / "figures" / png.name)

    days = sorted(table["forecast_date"].unique())[:limits["days_ahead"]]
    soon = table[table["forecast_date"].isin(days)]
    wettest = soon.loc[soon["rain_mm"].idxmax()]
    windiest = soon.loc[soon["gust_max_kmh"].idxmax()]
    province_rain = soon.groupby("province")["rain_mm"].mean().sort_values(ascending=False)

    tiles = "".join([
        tile("Districts at risk", f"{at_risk['district'].nunique()} / 30",
             f"in the next {limits['days_ahead']} days", risk=len(at_risk) > 0),
        tile("Most rain in one day", f"{wettest['rain_mm']:.0f} mm",
             f"{wettest['district']}, {pd.Timestamp(wettest['forecast_date']):%a %d %b}"),
        tile("Strongest gust", f"{windiest['gust_max_kmh']:.0f} km/h",
             f"{windiest['district']}, {pd.Timestamp(windiest['forecast_date']):%a %d %b}"),
        tile("Wettest province", province_rain.index[0],
             f"{province_rain.iloc[0]:.1f} mm a day on average"),
    ])

    if len(at_risk):
        rows = "".join(
            f"<tr><td>{r.forecast_date:%a %d %b}</td><td><b>{r.district}</b></td><td>{r.province}</td>"
            f"<td class='num'>{r.rain_mm:.0f}</td><td class='num'>{r.rain_chance_pct:.0f}%</td>"
            f"<td class='num'>{r.gust_max_kmh:.0f}</td><td>{why(r)}</td></tr>"
            for _, r in at_risk.iterrows())
        alert_table = ("<table><tr><th>Day</th><th>District</th><th>Province</th><th class='num'>Rain (mm)</th>"
                       f"<th class='num'>Chance</th><th class='num'>Gusts (km/h)</th><th>Why</th></tr>{rows}</table>")
    else:
        alert_table = "<p><b>No district is expected to reach the alert limits.</b></p>"

    # every district: rain on each of the next days
    rain = soon.pivot_table(index=["province", "district"], columns="forecast_date", values="rain_mm")
    head = "".join(f"<th class='num'>{pd.Timestamp(d):%a %d %b}</th>" for d in rain.columns)
    body = ""
    for (province, district), values in zip(rain.index, rain.values):
        cells = ""
        for v in values:
            heavy = "color:#b42318;font-weight:bold" if v >= limits["heavy_rain_mm"] else ""
            cells += f"<td class='num' style='{heavy}'>{v:.1f}</td>"
        body += f"<tr><td>{province}</td><td>{district}</td>{cells}</tr>"
    all_table = f"<table><tr><th>Province</th><th>District</th>{head}</tr>{body}</table>"

    html = f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>District Weather Alerts for Rwanda</title><style>{STYLE}</style></head>
<body>
<header><h1>District Weather Alerts for Rwanda</h1>
<p>Which districts should expect heavy rain or strong wind in the next {limits['days_ahead']} days?
Updated every morning at 06:00. Last forecast: {run_time:%A %d %B %Y, %H:%M} (Kigali time).</p></header>
<main>
<div class="tiles">{tiles}</div>
<section><h2>Districts at risk</h2>
<p style="color:#6b7280">At risk = rain of {limits['heavy_rain_mm']} mm or more in a day,
or wind gusts of {limits['strong_gust_kmh']} km/h or more.</p>{alert_table}</section>
<section><h2>Map of expected rain</h2>{figure("rain-map.png", "Map of expected rain")}</section>
<section class="grid2">
<div><h2>Districts at risk per day</h2>{figure("districts-at-risk-per-day.png", "Districts at risk per day")}</div>
<div><h2>Rain per province</h2>{figure("rain-by-province.png", "Rain per province")}</div>
</section>
<section class="grid2">
<div><h2>7-day rain per district</h2>{figure("rain-7-days.png", "7-day rain per district")}</div>
<div><h2>Temperatures tomorrow</h2>{figure("temperature-range.png", "Temperatures tomorrow")}</div>
</section>
<section><h2>Rain in every district (mm)</h2>{all_table}</section>
</main>
<footer>Weather data by <a href="https://open-meteo.com">Open-Meteo.com</a> (CC BY 4.0) ·
District boundaries: <a href="https://www.geoboundaries.org">geoBoundaries</a> ·
Official forecast: <a href="https://www.meteorwanda.gov.rw">Meteo Rwanda</a><br>
Group 8, Big Data Analytics with Python, AIMS Rwanda ·
<a href="https://github.com/NadiaHirwa/District-weather-alerts">Source code</a></footer>
</body></html>"""
    path = SITE_DIR / "index.html"
    path.write_text(html, encoding="utf-8")
    return path
