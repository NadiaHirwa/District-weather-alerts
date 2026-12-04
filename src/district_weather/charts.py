"""Two pictures: a map of rain in the next days, and a 7-day rain table per district."""

import matplotlib

matplotlib.use("Agg")  # draw to files, no window (needed on GitHub Actions)
import matplotlib.pyplot as plt
import pandas as pd
from matplotlib.lines import Line2D

from .settings import FIGURES_DIR

TEXT = "#1f2328"        # dark grey for titles and labels
MUTED = "#6b7280"       # lighter grey for notes
RISK = "#dc3c3d"        # red outline for districts at risk
SOURCE = "Data: Open-Meteo (CC BY 4.0) · Boundaries: geoBoundaries"


def rain_map(shapes, table, at_risk, days_ahead, run_time):
    """Map of Rwanda, each district coloured by its total rain in the next `days_ahead` days."""
    first_days = [pd.Timestamp(d) for d in sorted(table["forecast_date"].unique())[:days_ahead]]
    rain = (table[table["forecast_date"].isin(first_days)]
            .groupby("district")["rain_mm"].sum())
    shapes = shapes.copy()
    shapes["rain_mm"] = shapes["shapeName"].map(rain)

    fig, ax = plt.subplots(figsize=(8, 7))
    shapes.plot(column="rain_mm", cmap="Blues", vmin=0, edgecolor="white", linewidth=0.8, ax=ax,
                legend=True, legend_kwds={"label": f"Total rain, next {days_ahead} days (mm)", "shrink": 0.6},
                missing_kwds={"color": "#e5e7eb", "label": "no data"})

    risky = shapes[shapes["shapeName"].isin(at_risk["district"])]
    if len(risky):
        risky.boundary.plot(ax=ax, color=RISK, linewidth=2.2)
        for _, d in risky.iterrows():
            p = d.geometry.representative_point()
            ax.annotate(d["shapeName"], (p.x, p.y), ha="center", fontsize=8, color=TEXT,
                        bbox={"boxstyle": "round,pad=0.2", "fc": "white", "ec": "none", "alpha": 0.8})
        ax.legend(handles=[Line2D([], [], color=RISK, linewidth=2.2, label="⚠ District at risk")],
                  loc="lower left", frameon=False)

    start, end = first_days[0], first_days[-1]
    ax.set_title(f"Expected rain in Rwanda's districts, {start:%d %b} to {end:%d %b %Y}",
                 loc="left", fontsize=13, color=TEXT)
    ax.text(0, -0.04, f"{len(risky)} of {len(shapes)} districts at risk. "
                      f"Forecast made {run_time:%d %b %Y, %H:%M}. {SOURCE}",
            transform=ax.transAxes, fontsize=8, color=MUTED)
    ax.set_axis_off()

    FIGURES_DIR.mkdir(parents=True, exist_ok=True)
    path = FIGURES_DIR / "rain-map.png"
    fig.savefig(path, dpi=150, bbox_inches="tight")
    plt.close(fig)
    return path


def rain_table_chart(table, heavy_rain_mm, run_time):
    """A coloured table: one row per district, one column per day, darker = more rain.
    Days with heavy rain show their number."""
    grid = table.pivot_table(index="district", columns="forecast_date", values="rain_mm")
    grid = grid.loc[grid.sum(axis=1).sort_values(ascending=False).index]  # wettest district on top

    fig, ax = plt.subplots(figsize=(8, 10))
    image = ax.imshow(grid.values, cmap="Blues", vmin=0, aspect="auto")
    ax.set_xticks(range(grid.shape[1]), [d.strftime("%a\n%d %b") for d in grid.columns], fontsize=8, color=TEXT)
    ax.set_yticks(range(grid.shape[0]), grid.index, fontsize=8, color=TEXT)
    ax.tick_params(length=0)
    for side in ax.spines.values():
        side.set_visible(False)

    # write the number only where the rain is heavy, so the eye goes there first
    for row in range(grid.shape[0]):
        for col in range(grid.shape[1]):
            value = grid.values[row, col]
            if value >= heavy_rain_mm:
                ax.text(col, row, f"{value:.0f}", ha="center", va="center", fontsize=7, color="white",
                        fontweight="bold")

    fig.colorbar(image, ax=ax, shrink=0.5, label="Rain (mm per day)")
    ax.set_title(f"Daily rain forecast per district (numbers = {heavy_rain_mm} mm or more)",
                 loc="left", fontsize=12, color=TEXT)
    fig.text(0.01, 0.01, f"Forecast made {run_time:%d %b %Y, %H:%M}. {SOURCE}", fontsize=8, color=MUTED)

    FIGURES_DIR.mkdir(parents=True, exist_ok=True)
    path = FIGURES_DIR / "rain-7-days.png"
    fig.savefig(path, dpi=150, bbox_inches="tight")
    plt.close(fig)
    return path


# One fixed colour per province, always in the same order, so a province keeps its colour in every chart
PROVINCE_COLOURS = {
    "Eastern": "#257de0",
    "Kigali City": "#f47230",
    "Northern": "#00b894",
    "Southern": "#f2a600",
    "Western": "#ee7fac",
}
RAIN_COLOUR = "#257de0"
WIND_COLOUR = "#f47230"


def clean_axes(ax):
    """Light, quiet axes: no box, a pale grid behind the data."""
    ax.spines[["top", "right"]].set_visible(False)
    ax.spines[["left", "bottom"]].set_color("#d1d5db")
    ax.tick_params(colors=TEXT, labelsize=9)
    ax.grid(axis="y", color="#e5e7eb")
    ax.set_axisbelow(True)


def save(fig, name):
    FIGURES_DIR.mkdir(parents=True, exist_ok=True)
    path = FIGURES_DIR / name
    fig.savefig(path, dpi=150, bbox_inches="tight")
    plt.close(fig)
    return path


def day_labels(dates):
    return [pd.Timestamp(d).strftime("%a\n%d %b") for d in dates]


def rain_by_province(table, run_time):
    """Average rain per district in each province, for each of the 7 days."""
    grid = table.pivot_table(index="forecast_date", columns="province", values="rain_mm", aggfunc="mean")
    fig, ax = plt.subplots(figsize=(8, 4))
    for province in grid.columns:
        ax.plot(grid.index, grid[province], color=PROVINCE_COLOURS.get(province, MUTED),
                linewidth=2, marker="o", markersize=5, label=province)
    ax.set_xticks(grid.index, day_labels(grid.index))
    ax.set_ylim(bottom=0)
    ax.set_ylabel("Average rain per district (mm)", color=TEXT)
    ax.set_title("Expected rain per province, next 7 days", loc="left", fontsize=12, color=TEXT)
    ax.legend(frameon=False, fontsize=9, loc="upper left", bbox_to_anchor=(1, 1))
    clean_axes(ax)
    fig.text(0.01, -0.04, f"Forecast made {run_time:%d %b %Y, %H:%M}. {SOURCE}", fontsize=8, color=MUTED)
    return save(fig, "rain-by-province.png")


def risk_per_day(table, run_time):
    """How many districts are at risk each day, because of rain or because of wind only."""
    table = table.assign(wind_only=table["strong_gust"] & ~table["heavy_rain"])  # counted once if both
    per_day = table.groupby("forecast_date").agg(rain=("heavy_rain", "sum"), wind_only=("wind_only", "sum"))
    x = range(len(per_day))
    fig, ax = plt.subplots(figsize=(8, 3.6))
    ax.bar(x, per_day["rain"], color=RAIN_COLOUR, width=0.6, label="Heavy rain", edgecolor="white", linewidth=2)
    ax.bar(x, per_day["wind_only"], bottom=per_day["rain"], color=WIND_COLOUR, width=0.6,
           label="Strong wind only", edgecolor="white", linewidth=2)
    totals = per_day["rain"] + per_day["wind_only"]
    for i, total in zip(x, totals):
        ax.text(i, total + 0.3, f"{total}", ha="center", fontsize=9, color=TEXT)
    ax.set_xticks(list(x), day_labels(per_day.index))
    ax.set_ylim(0, max(totals.max() + 2, 5))
    ax.set_ylabel("Districts at risk (of 30)", color=TEXT)
    ax.set_title("How many districts are at risk each day", loc="left", fontsize=12, color=TEXT)
    ax.legend(frameon=False, fontsize=9, loc="upper left", bbox_to_anchor=(1, 1))
    clean_axes(ax)
    fig.text(0.01, -0.06, f"Forecast made {run_time:%d %b %Y, %H:%M}. {SOURCE}", fontsize=8, color=MUTED)
    return save(fig, "districts-at-risk-per-day.png")


def temperature_range(table, run_time):
    """Tomorrow's lowest and highest temperature in every district, coldest at the bottom."""
    days = sorted(table["forecast_date"].unique())
    tomorrow = pd.Timestamp(days[1] if len(days) > 1 else days[0])
    one_day = table[table["forecast_date"] == tomorrow].sort_values("temp_max_c")
    y = range(len(one_day))
    fig, ax = plt.subplots(figsize=(7, 8))
    ax.hlines(y, one_day["temp_min_c"], one_day["temp_max_c"], color="#d1d5db", linewidth=3)
    ax.scatter(one_day["temp_min_c"], y, color=RAIN_COLOUR, s=40, zorder=3, label="Lowest")
    ax.scatter(one_day["temp_max_c"], y, color=WIND_COLOUR, s=40, zorder=3, label="Highest")
    ax.set_yticks(list(y), one_day["district"])
    ax.set_xlabel("Temperature (°C)", color=TEXT)
    ax.set_title(f"Lowest and highest temperature, {tomorrow:%A %d %b}", loc="left", fontsize=12, color=TEXT)
    ax.legend(frameon=False, fontsize=9, loc="lower right")
    clean_axes(ax)
    ax.grid(axis="y", visible=False)
    ax.grid(axis="x", color="#e5e7eb")
    fig.text(0.01, -0.02, f"Forecast made {run_time:%d %b %Y, %H:%M}. {SOURCE}", fontsize=8, color=MUTED)
    return save(fig, "temperature-range.png")
