# District Weather Alerts for Rwanda

**Every morning at 06:00, this project answers one question for district disaster officers: which districts should expect heavy rain or strong wind in the next three days?**

It downloads the 7-day weather forecast for all 30 districts of Rwanda in **one request**, flags heavy rain (30 mm or more in a day) and strong gusts (50 km/h or more), keeps every forecast in a Parquet file, and emails a short list of the districts at risk, with a map.

*Group 8, Big Data Analytics with Python, AIMS Rwanda: Sara Elshafie Ahmed, Brigitte Uwingeneye, Gloria Yeboah, Calvin Kiiza, Nadia Iradukunda Hirwa, Aiyelabegan Abdulraheem Kehinde.*

**Live dashboards**, updated every morning: the daily page <https://nadiahirwa.github.io/District-weather-alerts/> and the interactive app <https://wanda-weather-alerts.streamlit.app>.

## How it works

```text
geoBoundaries district shapes ──► 30 district centres (computed once, saved as CSV)
                                          │
Open-Meteo forecast API ◄── ONE request with 30 coordinates ──► raw JSON saved (data/raw-data)
                                          │
                          table: 30 districts × 7 days = 210 rows
                                          │
              flag heavy rain / strong gusts (limits in settings.toml)
                                          │
   outputs/forecasts.parquet (every run) · latest CSVs · map + 4 charts · dashboard page · email
```

| Step | File in `src/district_weather/` |
|---|---|
| Settings and file locations | `settings.py` (reads `settings.toml` and `.env`) |
| One point per district, with its province | `districts.py` |
| Download the forecast and make the table | `forecast.py` |
| Flag heavy rain and strong gusts | `alerts.py` |
| Keep every run (Parquet) and today's CSVs | `store.py` |
| Map and 4 charts | `charts.py` |
| The dashboard web page | `dashboard.py` |
| Write and send the email | `email_report.py` |
| Run all the steps in order | `pipeline.py` |
| Prepare the data for the interactive dashboard | `app_data.py` |
| The interactive dashboard (Streamlit) | `app.py` |

## What is kept for each district and day

| Column | Meaning |
|---|---|
| `district`, `province` | the district and its province |
| `latitude`, `longitude` | the point we used (the centre of the district) |
| `forecast_date` | the day being forecast |
| `rain_mm`, `rain_chance_pct` | total rain for the day (mm) and the chance of rain (%) |
| `temp_max_c`, `temp_min_c` | highest and lowest temperature (°C) |
| `gust_max_kmh` | strongest wind gust (km/h) |
| `forecast_made_at` | when the script ran (Kigali time) |
| `heavy_rain`, `strong_gust`, `at_risk` | the flags |

## Run it on your computer

You need Python 3.11 or newer.

```bash
git clone https://github.com/NadiaHirwa/District-weather-alerts.git
cd District-weather-alerts
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
pip install -e .

python -m district_weather --no-email     # everything except sending the email
python -m district_weather --force        # run even if it already ran less than 6 hours ago
pytest                                    # the tests (no internet needed)
```

### What the daily email contains

- the subject says how many districts are at risk in the next 3 days (or that none is);
- three key numbers: the most rain in one day, the strongest gust and the wettest province;
- the table of district-days at risk, sorted by date and then rain, with the reason in words ("heavy rain", "strong wind");
- when no district is at risk, the 5 wettest district-days, so you see who is closest to the limit;
- links to the two dashboards;
- attached: the rain map (PNG) and today's tables `latest-alerts.csv` and `latest-forecast.csv` (open them in Excel).

To send the email, copy `.env.example` to `.env` and put in a Gmail **app password** (not your normal password), then run `python -m district_weather`. Without `.env`, the script still works: it saves the email to `outputs/latest-email.html` instead of sending it.

The first run also downloads the district shapes from geoBoundaries and saves the 30 district centres to `data/derived-datasets/district-points.csv`. Later runs reuse them.

## Dashboard

An interactive dashboard (Streamlit) lets a district disaster officer explore the forecasts: pick a forecast run, the days, the provinces and a district, try other alert limits ("what-if", only on the page, never in the saved data or the email), and choose what the map colours.

The page shows four key numbers, a map of the 30 districts (districts at risk get a red outline and a ⚠ label), the list of districts at risk with a **Download CSV** button, and five tabs: *District* (7 days of rain, temperature and gusts), *Provinces*, *All districts* (rain heat-map), *Forecast changes* (how the forecast for the same day changed from one morning to the next) and *About*.

It only **reads** `outputs/forecasts.parquet` and the district shapes. It never calls the weather API.

### Run it on your computer

```bash
pip install -r requirements.txt
python -m district_weather --no-email      # only if outputs/forecasts.parquet does not exist yet
streamlit run src/district_weather/app.py  # opens http://localhost:8501
```

### Put it online (Streamlit Community Cloud, free)

1. Go to [share.streamlit.io](https://share.streamlit.io) and **sign in with GitHub**.
2. Click **Create app** → **Deploy a public app from GitHub**.
3. Repository: `NadiaHirwa/District-weather-alerts`, branch: `main`, main file path: `src/district_weather/app.py`.
4. Under **Advanced settings**, choose **Python 3.12**. No secrets are needed.
5. Click **Deploy**. After a few minutes you get a link to share.

`requirements.txt` ends with `-e .`, so Streamlit Cloud also installs our own package. The colours are in `.streamlit/config.toml`.

**It updates by itself.** Every morning GitHub Actions saves the new forecast in the repository; Streamlit Cloud notices the change and loads it (the page keeps data in memory for at most 1 hour).

## Settings

All limits are in **`settings.toml`**, not in the code:

```toml
[alerts]
heavy_rain_mm = 30      # rain of 30 mm or more in a day
strong_gust_kmh = 50    # gusts of 50 km/h or more
days_ahead = 3          # the email covers today and the next 2 days
```

## Running every morning: GitHub Actions

We chose a **scheduled GitHub Actions workflow** (`.github/workflows/daily-forecast.yml`) rather than cron or Task Scheduler, because it runs on GitHub's computers: no laptop has to stay on, and every run is logged in the **Actions** tab. It runs at 04:00 UTC = **06:00 in Kigali**, runs the tests, runs the script, and saves the new forecast back into the repository.

Setup (once):

1. **Settings → Actions → General → Workflow permissions → Read and write permissions**.
2. **Settings → Secrets and variables → Actions → New repository secret**: add `EMAIL_FROM`, `EMAIL_TO` and `EMAIL_APP_PASSWORD`.
3. **Settings → Pages → Build and deployment → Source: GitHub Actions** (for the dashboard).
4. **Actions → Daily district weather alerts → Run workflow** to test it straight away.

GitHub may start scheduled runs a few minutes late when it is busy.

## Folders

```text
data/admin-boundaries/      district shapes (geoBoundaries) and the district → province list
data/derived-datasets/      the 30 district centres
data/raw-data/open-meteo/   the untouched answer of every run (JSON)
notebooks/                  explore-forecasts.ipynb: what the data shows
outputs/logs/runs.log       what happened in every run, with the time
outputs/                    forecasts.parquet (all runs), latest-forecast.csv, latest-alerts.csv,
                            latest-email.html
outputs/figures/            rain-map.png, rain-7-days.png, rain-by-province.png,
                            districts-at-risk-per-day.png, temperature-range.png
outputs/site/index.html     the dashboard page (open it in a browser, or online via GitHub Pages)
.streamlit/config.toml      colours of the interactive Streamlit dashboard
src/district_weather/       the code
tests/                      tests with a fake forecast (no internet needed)
settings.toml               the alert limits and API settings
```

## Being a good guest

- **One request a day** for all 30 districts (Open-Meteo accepts many coordinates separated by commas). The free API allows 10,000 calls a day for non-commercial use.
- **No asking again too soon:** if a forecast was saved less than 6 hours ago, the script stops politely (use `--force` to run anyway). The district shapes are downloaded **once** and the 30 centres computed **once**.
- Every request says who we are (`User-Agent` in `settings.toml`) and has a **60-second timeout**.
- Secrets live in `.env` (listed in `.gitignore`) or in GitHub secrets, never in the code.

## When something goes wrong

| What happens | What the script does |
|---|---|
| Open-Meteo is busy (`429`) or has a server problem (`500`–`504`) | waits and retries up to 5 times (about 1, 2, 4, 8, 16 s), and obeys the server's `Retry-After` |
| Still failing after the retries, no internet, or no answer in 60 s | stops with a clear message, e.g. "Could not reach Open-Meteo. Check the internet connection." |
| Open-Meteo says the request is wrong (`400`) | shows Open-Meteo's own reason |
| The answer is not JSON, has no forecast, or has no rain values | stops with a clear message instead of saving bad data |
| Some values are missing | keeps them as empty and writes a warning in the log |
| A chart, the map or the dashboard cannot be made | continues: each picture is tried on its own; the data is saved and the email is sent |
| Gmail refuses the login | explains that a Gmail **app password** is needed |
| The run fails for any reason | emails "today's forecast could NOT be made" with the reason, writes it in the log, and ends with exit code 1, so GitHub Actions shows a red cross and emails the repository owner |

Every run is written, with the time, to **`outputs/logs/runs.log`**. The tests check each of these cases, including a real local server that answers "503 busy" twice before answering.

## Data sources and licences

- **Weather forecast:** [Open-Meteo](https://open-meteo.com), free for non-commercial use, data under **CC BY 4.0**. "Weather data by Open-Meteo.com."
- **District boundaries:** [geoBoundaries](https://www.geoboundaries.org) (gbOpen, Rwanda ADM2), the same file as in the course labs. Its source and licence are saved in `data/admin-boundaries/rwa-adm2-meta.json` on the first run.
- **Official forecast for comparison:** [Meteo Rwanda](https://www.meteorwanda.gov.rw).

## What it cannot do yet

- One point per district: rain can differ a lot inside a large or hilly district.
- The alert limits (30 mm, 50 km/h) are simple fixed numbers, not official Meteo Rwanda warning levels.
- It does not yet check yesterday's forecast against what really fell (Open-Meteo's historical data would allow it).

## Licence

MIT (see `LICENSE`). This project started from the [World Bank project template](https://github.com/worldbank/template).
