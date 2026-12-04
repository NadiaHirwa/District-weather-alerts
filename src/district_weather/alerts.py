"""Flag heavy rain and strong gusts, and pick the districts at risk in the next days."""


def add_flags(table, heavy_rain_mm, strong_gust_kmh):
    """Add True/False columns. Missing values count as 'no alert'."""
    table = table.copy()
    table["heavy_rain"] = table["rain_mm"] >= heavy_rain_mm
    table["strong_gust"] = table["gust_max_kmh"] >= strong_gust_kmh
    table["at_risk"] = table["heavy_rain"] | table["strong_gust"]
    return table


def districts_at_risk(table, days_ahead):
    """The at-risk district-days in the first `days_ahead` forecast days,
    sorted by date, then by rain (most rain first)."""
    first_days = sorted(table["forecast_date"].unique())[:days_ahead]
    soon = table[table["forecast_date"].isin(first_days) & table["at_risk"]]
    columns = ["forecast_date", "district", "province", "rain_mm", "rain_chance_pct",
               "gust_max_kmh", "heavy_rain", "strong_gust"]
    return soon.sort_values(["forecast_date", "rain_mm"], ascending=[True, False])[columns]
