"""Interactive dashboard for the district weather alerts (Streamlit).

Run it from the project folder with:
    streamlit run src/district_weather/app.py

It only reads files that the daily pipeline already saved (outputs/forecasts.parquet and the
district shapes). It never calls the weather API and never changes the saved data.
"""

import plotly.graph_objects as go
import streamlit as st

from district_weather import app_data

# ---------- colours (the same everywhere on the page) ----------
PROVINCE_COLOURS = {
    "Eastern": "#257de0",
    "Kigali City": "#f47230",
    "Northern": "#00b894",
    "Southern": "#f2a600",
    "Western": "#ee7fac",
}
RISK_RED = "#dc3c3d"       # only for "at risk", always with a label or the ⚠ sign
RAIN_BLUE = "#2f6fb5"      # rain bars
DARK_BLUE = "#0b3d7a"      # heavy-rain bars (they also get a ⚠ label)
GREY = "#6b7280"
GRID = "#e5e7eb"
TEMP_MIN = "#8fb8ea"       # light blue for the lowest temperature
TEMP_MAX = "#b45309"       # dark amber for the highest temperature

# Map colour scales: one colour family per measure, light = low, dark = high. Never a rainbow.
MAP_SCALES = {"rain_total_mm": "Blues", "rain_chance_pct": "Blues", "gust_max_kmh": "Purples",
              "temp_max_c": "Oranges", "temp_min_c": "Oranges"}

SOURCE_LINE = ("Weather data by [Open-Meteo.com](https://open-meteo.com) (CC BY 4.0) · "
               "District boundaries: [geoBoundaries](https://www.geoboundaries.org) · "
               "Official forecasts: [Meteo Rwanda](https://www.meteorwanda.gov.rw)")

st.set_page_config(page_title="District Weather Alerts for Rwanda", page_icon="🌧", layout="wide")


# ---------- loading (kept in memory for 1 hour, so the page is fast) ----------

@st.cache_data(ttl=3600)
def get_history():
    return app_data.load_history()


@st.cache_data(ttl=3600)
def get_shapes():
    return app_data.load_shapes()


@st.cache_data(ttl=3600)
def get_limits():
    return app_data.load_alert_limits()


# ---------- small helpers ----------

def day(d):
    """A day as 'Sat 05 Dec'."""
    return f"{d:%a %d %b}"


def run_label(t):
    """A run time as 'Sat 05 Dec 2026, 06:00'."""
    return f"{t:%a %d %b %Y, %H:%M}"


def clean_layout(fig, title, y_title, height=360):
    """The same quiet style for every chart: white background, light grid, short title."""
    fig.update_layout(
        title={"text": title, "x": 0, "font": {"size": 16}},
        height=height,
        margin={"l": 10, "r": 10, "t": 50, "b": 10},
        plot_bgcolor="white",
        paper_bgcolor="white",
        legend={"orientation": "h", "y": 1.12, "x": 1, "xanchor": "right"},   # top right, above the chart
        hoverlabel={"bgcolor": "white"},
    )
    fig.update_xaxes(showgrid=False, linecolor=GRID, tickformat="%a<br>%d %b")
    fig.update_yaxes(title=y_title, gridcolor=GRID, zeroline=False, rangemode="tozero")
    return fig


def show_chart(fig):
    st.plotly_chart(fig, width="stretch", config={"displaylogo": False})


# ---------- no data yet: explain how to make it ----------

history = get_history()
if history is None:
    st.title("District Weather Alerts for Rwanda")
    st.info(
        "There is no forecast to show yet. The dashboard reads **outputs/forecasts.parquet**, "
        "which the daily pipeline creates. To make it on your computer, run this in the project folder:"
    )
    st.code("python -m district_weather --no-email", language="bash")
    st.caption("Online, GitHub Actions creates it every morning at 06:00 Kigali time.")
    if st.button("Check again"):
        st.cache_data.clear()
        st.rerun()
    st.stop()

limits = get_limits()
runs = app_data.list_runs(history)

# ---------- sidebar: the filters ----------

st.sidebar.header("Filters")

run_time = st.sidebar.selectbox(
    "Forecast run", runs, index=0,
    format_func=lambda t: run_label(t) + (" (latest)" if t == runs[0] else ""),
    help="Every morning's forecast is kept. Pick an older one to see what was expected then.")

run_table = app_data.pick_run(history, run_time)
days = app_data.forecast_days(run_table)
last_default = days[min(limits["days_ahead"], len(days)) - 1]
first_day, last_day = st.sidebar.select_slider(
    "Days to show", options=days, value=(days[0], last_default), format_func=day,
    help=f"By default the first {limits['days_ahead']} days, like the email.")
chosen_days = [d for d in days if first_day <= d <= last_day]

all_provinces = sorted(run_table["province"].unique())
provinces = st.sidebar.multiselect("Provinces", all_provinces, default=all_provinces)
if not provinces:
    st.warning("Choose at least one province in the sidebar.")
    st.stop()

district_names = sorted(run_table.loc[run_table["province"].isin(provinces), "district"].unique())
district = st.sidebar.selectbox("District", district_names,
                                help="Used in the 'District' and 'Forecast changes' tabs.")

st.sidebar.header("What-if: try other limits")
st.sidebar.caption("These sliders only change what this page shows. "
                   "The saved data and the daily email always use settings.toml.")
heavy_rain_mm = st.sidebar.slider("Heavy rain from (mm in a day)", 5, 100, int(limits["heavy_rain_mm"]), 5)
strong_gust_kmh = st.sidebar.slider("Strong gust from (km/h)", 20, 120, int(limits["strong_gust_kmh"]), 5)

st.sidebar.header("Map")
measure_label = st.sidebar.radio("What the map colours", list(app_data.MAP_MEASURES))
map_day = None
if measure_label == "Rain on one day":
    map_day = st.sidebar.selectbox("Which day", chosen_days, format_func=day)

# ---------- prepare the tables for this choice ----------

flagged = app_data.reflag(run_table, heavy_rain_mm, strong_gust_kmh)   # a copy, with the what-if limits
flagged = app_data.keep_provinces(flagged, provinces)
shown = app_data.keep_days(flagged, chosen_days)                       # only the chosen days
period = day(chosen_days[0]) if len(chosen_days) == 1 else f"{day(chosen_days[0])} to {day(chosen_days[-1])}"
rule = (f"At risk = rain of **{heavy_rain_mm} mm** or more in a day, "
        f"or wind gusts of **{strong_gust_kmh} km/h** or more.")

# ---------- 1. title ----------

st.title("District Weather Alerts for Rwanda")
st.markdown("Which of Rwanda's 30 districts should expect **heavy rain** or **strong wind** in the coming days?")
st.markdown(f"**Last forecast:** {run_label(runs[0])} Kigali time  \n{SOURCE_LINE}")
if run_time != runs[0]:
    st.info(f"You are looking at an older forecast, made {run_label(run_time)}.")
if heavy_rain_mm != limits["heavy_rain_mm"] or strong_gust_kmh != limits["strong_gust_kmh"]:
    st.warning(f"What-if limits in use: {heavy_rain_mm} mm and {strong_gust_kmh} km/h "
               f"(the official settings are {limits['heavy_rain_mm']} mm and {limits['strong_gust_kmh']} km/h).")

# ---------- 2. four key numbers ----------

numbers = app_data.key_numbers(shown)
tiles = st.columns(4)
with tiles[0], st.container(border=True):
    n = numbers["districts_at_risk"]
    sign = "⚠" if n else "✅"
    st.metric("Districts at risk", f"{sign} {n} / {numbers['districts_shown']}")
    st.caption(period)
with tiles[1], st.container(border=True):
    st.metric("Most rain in one day", f"{numbers['wettest_mm']:.0f} mm")
    st.caption(f"{numbers['wettest_district']}, {day(numbers['wettest_day'])}")
with tiles[2], st.container(border=True):
    st.metric("Strongest gust", f"{numbers['windiest_kmh']:.0f} km/h")
    st.caption(f"{numbers['windiest_district']}, {day(numbers['windiest_day'])}")
with tiles[3], st.container(border=True):
    st.metric("Wettest province", numbers["wettest_province"])
    st.caption(f"{numbers['wettest_province_mm']:.1f} mm a day per district, on average")

# ---------- 3. map ----------

map_table = app_data.keep_days(flagged, [map_day]) if map_day is not None else shown
summary = app_data.district_summary(map_table)
column = app_data.MAP_MEASURES[measure_label]
unit = app_data.UNITS[column]
map_title = measure_label if map_day is None else f"Rain on {day(map_day)}"
if column == "rain_total_mm" and map_day is None:
    map_title = f"Total rain, {period}"

summary["status"] = summary["at_risk"].map({True: "⚠ At risk", False: "Not at risk"})
hover = ("<b>%{customdata[0]}</b> (%{customdata[1]})<br>"
         "Total rain: %{customdata[2]:.1f} mm<br>"
         "Chance of rain (highest): %{customdata[3]:.0f}%<br>"
         "Strongest gust: %{customdata[4]:.0f} km/h<br>"
         "Temperature: %{customdata[5]:.0f} to %{customdata[6]:.0f} °C<br>"
         "%{customdata[7]}<extra></extra>")
customdata = summary[["district", "province", "rain_total_mm", "rain_chance_pct", "gust_max_kmh",
                      "temp_min_c", "temp_max_c", "status"]]

fig = go.Figure()
fig.add_trace(go.Choropleth(
    geojson=get_shapes(), featureidkey="properties.shapeName",
    locations=summary["district"], z=summary[column],
    colorscale=MAP_SCALES[column], zmin=0 if unit in ("mm", "%", "km/h") else None,
    marker_line_color="white", marker_line_width=1,
    colorbar={"title": unit, "thickness": 12, "len": 0.7},
    customdata=customdata, hovertemplate=hover, name=""))

risky = summary[summary["at_risk"]]
if len(risky):
    # a red outline around the districts at risk...
    fig.add_trace(go.Choropleth(
        geojson=get_shapes(), featureidkey="properties.shapeName",
        locations=risky["district"], z=[1] * len(risky),
        colorscale=[[0, "rgba(0,0,0,0)"], [1, "rgba(0,0,0,0)"]], showscale=False,
        marker_line_color=RISK_RED, marker_line_width=2.5, hoverinfo="skip"))
    # ...and a ⚠ label with the name, so it does not rely on colour alone
    fig.add_trace(go.Scattergeo(
        lat=risky["latitude"], lon=risky["longitude"], mode="markers+text",
        text="⚠ " + risky["district"], textposition="top center",
        textfont={"size": 11, "color": "#1f2328"},
        marker={"symbol": "triangle-up", "size": 10, "color": RISK_RED, "line": {"color": "white", "width": 1}},
        name="⚠ District at risk", hoverinfo="skip"))

fig.update_geos(fitbounds="locations", visible=False)
fig.update_layout(title={"text": f"{map_title} ({unit})", "x": 0, "font": {"size": 16}},
                  height=520, margin={"l": 0, "r": 0, "t": 50, "b": 0},
                  legend={"orientation": "h", "y": -0.02, "x": 0}, showlegend=len(risky) > 0)
show_chart(fig)
st.caption("Districts with a red outline and ⚠ reach at least one alert limit on the days shown. "
           "Hover over a district (or tap it on a phone) to see its numbers.")

# ---------- 4. alert table ----------

st.subheader(f"Districts at risk, {period}")
st.markdown(rule)
at_risk = app_data.alert_list(shown)
if at_risk.empty:
    st.success("✅ No district reaches the alert limits on these days.")
else:
    why = at_risk["heavy_rain"].map({True: "🌧 heavy rain", False: ""}) + " " + \
        at_risk["strong_gust"].map({True: "💨 strong wind", False: ""})
    alert_table = (at_risk.assign(why=why.str.strip(), day=at_risk["forecast_date"].dt.strftime("%a %d %b"))
                   [["day", "district", "province", "rain_mm", "rain_chance_pct", "gust_max_kmh", "why"]]
                   .rename(columns={"day": "Day", "district": "District", "province": "Province",
                                    "rain_mm": "Rain (mm)", "rain_chance_pct": "Chance of rain (%)",
                                    "gust_max_kmh": "Strongest gust (km/h)", "why": "Why"}))
    st.dataframe(alert_table, hide_index=True, width="stretch", column_config={
        "Rain (mm)": st.column_config.NumberColumn(format="%.1f"),
        "Chance of rain (%)": st.column_config.NumberColumn(format="%.0f"),
        "Strongest gust (km/h)": st.column_config.NumberColumn(format="%.0f"),
    })
    st.download_button("Download CSV", alert_table.to_csv(index=False).encode("utf-8"),
                       file_name=f"districts-at-risk-{run_time:%Y-%m-%d}.csv", mime="text/csv")

# ---------- 5. tabs ----------

tab_district, tab_provinces, tab_all, tab_changes, tab_about = st.tabs(
    ["District", "Provinces", "All districts", "Forecast changes", "About"])

with tab_district:
    one = app_data.one_district(flagged, district)
    st.markdown(f"**{district}** ({one['province'].iloc[0]} Province): the full 7-day forecast.")

    # rain bars: heavy-rain days are darker AND labelled with ⚠
    labels = [f"⚠ {r:.0f}" if heavy else f"{r:.0f}" for r, heavy in zip(one["rain_mm"], one["heavy_rain"])]
    rain = go.Figure(go.Bar(
        x=one["forecast_date"], y=one["rain_mm"], text=labels, textposition="outside",
        marker_color=[DARK_BLUE if heavy else RAIN_BLUE for heavy in one["heavy_rain"]],
        customdata=one["rain_chance_pct"],
        hovertemplate="%{x|%a %d %b}<br>Rain: %{y:.1f} mm<br>Chance: %{customdata:.0f}%<extra></extra>"))
    rain.add_hline(y=heavy_rain_mm, line_dash="dash", line_color=GREY,
                   annotation_text=f"heavy rain: {heavy_rain_mm} mm", annotation_position="top left")
    clean_layout(rain, "Rain per day", "Rain (mm)")
    rain.update_yaxes(range=[0, max(one["rain_mm"].max(), heavy_rain_mm) * 1.25])
    show_chart(rain)

    left, right = st.columns(2)
    with left:
        temp = go.Figure()
        temp.add_trace(go.Scatter(x=one["forecast_date"], y=one["temp_max_c"], name="Highest",
                                  mode="lines+markers", line={"color": TEMP_MAX, "width": 2},
                                  hovertemplate="%{x|%a %d %b}: %{y:.0f} °C<extra>Highest</extra>"))
        temp.add_trace(go.Scatter(x=one["forecast_date"], y=one["temp_min_c"], name="Lowest",
                                  mode="lines+markers", line={"color": TEMP_MIN, "width": 2},
                                  hovertemplate="%{x|%a %d %b}: %{y:.0f} °C<extra>Lowest</extra>"))
        clean_layout(temp, "Temperature", "Temperature (°C)", height=300)
        temp.update_yaxes(rangemode="normal")
        show_chart(temp)
    with right:
        gust_labels = ["⚠" if strong else "" for strong in one["strong_gust"]]
        gust = go.Figure(go.Bar(
            x=one["forecast_date"], y=one["gust_max_kmh"], text=gust_labels, textposition="outside",
            marker_color=[RISK_RED if strong else "#9ca3af" for strong in one["strong_gust"]],
            hovertemplate="%{x|%a %d %b}: %{y:.0f} km/h<extra></extra>"))
        gust.add_hline(y=strong_gust_kmh, line_dash="dash", line_color=GREY,
                       annotation_text=f"strong: {strong_gust_kmh} km/h", annotation_position="top left")
        clean_layout(gust, "Strongest gust", "Gust (km/h)", height=300)
        gust.update_yaxes(range=[0, max(one["gust_max_kmh"].max(), strong_gust_kmh) * 1.25])
        show_chart(gust)

with tab_provinces:
    per_province = app_data.province_daily_rain(flagged)
    lines = go.Figure()
    for province in provinces:
        rows = per_province[per_province["province"] == province]
        lines.add_trace(go.Scatter(x=rows["forecast_date"], y=rows["rain_mm"], name=province,
                                   mode="lines+markers", line={"color": PROVINCE_COLOURS.get(province, GREY),
                                                               "width": 2},
                                   hovertemplate="%{x|%a %d %b}: %{y:.1f} mm<extra>" + province + "</extra>"))
    clean_layout(lines, "Average rain per district, by province", "Rain (mm per day)", height=400)
    show_chart(lines)
    st.caption("Each point is the average of the districts in that province for that day.")

with tab_all:
    grid = app_data.rain_grid(flagged)
    cell_text = [[f"{v:.0f}" if v >= heavy_rain_mm else "" for v in row] for row in grid.values]
    heat = go.Figure(go.Heatmap(
        z=grid.values, x=[day(d) for d in grid.columns], y=grid.index,
        colorscale="Blues", zmin=0, text=cell_text, texttemplate="%{text}",
        colorbar={"title": "mm", "thickness": 12},
        hovertemplate="%{y}, %{x}: %{z:.1f} mm<extra></extra>"))
    clean_layout(heat, "Rain per district and day (mm)", "", height=28 * len(grid) + 120)
    heat.update_xaxes(tickformat=None, side="top")
    heat.update_yaxes(autorange="reversed", gridcolor="white")
    heat.update_layout(margin={"t": 90})
    show_chart(heat)
    st.caption(f"Darker = more rain. A number is written only in cells with {heavy_rain_mm} mm or more "
               "(heavy rain). The wettest district over the week is at the top.")

with tab_changes:
    if len(runs) < 2:
        st.info("This tab compares forecasts made on different mornings for the same day. "
                "There is only one forecast run so far; it fills up as the daily runs accumulate.")
    else:
        changes = app_data.forecast_changes(history, district)
        if changes.empty:
            st.info(f"No day has been forecast by two runs yet for {district}. Come back after the next run.")
        else:
            target_days = app_data.forecast_days(changes)
            target = st.selectbox("Day being forecast", target_days, format_func=day, index=0)
            rows = changes[changes["forecast_date"] == target]
            change = go.Figure(go.Scatter(
                x=rows["forecast_made_at"], y=rows["rain_mm"], mode="lines+markers+text",
                text=[f"{v:.1f}" for v in rows["rain_mm"]], textposition="top center",
                line={"color": RAIN_BLUE, "width": 2},
                hovertemplate="Forecast made %{x|%a %d %b, %H:%M}: %{y:.1f} mm<extra></extra>"))
            clean_layout(change, f"{district}: rain expected on {day(target)}, as forecast on each run",
                         "Rain (mm)", height=340)
            change.update_xaxes(tickformat="%d %b<br>%H:%M", title="When the forecast was made")
            show_chart(change)

            table = changes.assign(
                day=changes["forecast_date"].dt.strftime("%a %d %b"),
                made=changes["forecast_made_at"].dt.strftime("%d %b %H:%M"))
            table = table.pivot_table(index="day", columns="made", values="rain_mm", sort=False)
            st.markdown("**Rain (mm) for each day, by the run that forecast it**")
            st.dataframe(table, width="stretch", column_config={
                c: st.column_config.NumberColumn(format="%.1f") for c in table.columns})

with tab_about:
    st.markdown(f"""
### What this project does
Every morning at 06:00 (Kigali time), a GitHub Actions job downloads the 7-day weather forecast for
the centre of each of Rwanda's 30 districts from Open-Meteo (one request), flags heavy rain and strong
wind, saves the forecast, and emails a short list of the districts at risk. This page shows those
saved forecasts. It does not call the weather API itself.

### The alert rules (from settings.toml)
- **Heavy rain:** {limits['heavy_rain_mm']} mm of rain or more in one day.
- **Strong wind:** wind gusts of {limits['strong_gust_kmh']} km/h or more.
- A district is **at risk** on a day if either is true. The email covers the first
  {limits['days_ahead']} days. The *what-if* sliders let you try other limits on this page only.

### Data sources and licences
- Weather data by [Open-Meteo.com](https://open-meteo.com), licence CC BY 4.0.
- District boundaries: [geoBoundaries](https://www.geoboundaries.org) (gbOpen, Rwanda ADM2).
- For official forecasts and warnings, always check [Meteo Rwanda](https://www.meteorwanda.gov.rw).

### Limitations
- One point per district (its centre): rain can differ a lot inside a large or hilly district.
- The limits are simple fixed numbers, not official Meteo Rwanda warning levels.
- A forecast is not an observation: we do not yet compare it with the rain that really fell.

Group 8, Big Data Analytics with Python, AIMS Rwanda ·
[Source code](https://github.com/NadiaHirwa/District-weather-alerts)
""")

st.divider()
st.caption(f"Forecast shown: {run_label(run_time)} Kigali time. {SOURCE_LINE}")
