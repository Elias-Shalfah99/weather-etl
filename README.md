# Weather Data ETL Pipeline

An automated **Extract → Transform → Load** pipeline in Python and SQL.
It downloads real weather data from the free [Open-Meteo API](https://open-meteo.com/) for several cities,
cleans and validates it with pandas, and loads it into a relational database (SQLite or PostgreSQL)
with an **idempotent upsert**, so running it many times never creates duplicates.

## Architecture

```
Open-Meteo API ──► extract.py ──► transform.py ──► load.py ──► SQLite / PostgreSQL
 (JSON, UTC)      requests,       pandas: types,    SQLAlchemy    dim_city
                  retries,        UTC, validation,  UPSERT        weather_hourly
                  timeouts        derived columns                 weather_current
                                                                       │
                                                                       ▼
                                                              sql/queries.sql (analytics)
```

| File | Job |
|---|---|
| `config.py` | Cities, API settings, database URL, logging (reads `.env`) |
| `src/extract.py` | HTTP session with retries + backoff + timeout; one city failing does not stop the others |
| `src/weather_codes.py` | WMO weather code → description and category |
| `src/transform.py` | Clean, convert to UTC, null/outlier handling, derived columns, de-duplicate, validate |
| `src/load.py` | Table definitions, `init_db`, `upsert` (PostgreSQL and SQLite) |
| `main.py` | Runs the pipeline, logging, exit codes |
| `sql/schema.sql`, `sql/queries.sql` | Schema and sample analytics |
| `tests/` | Offline tests (the API is mocked) |

## Data model

- `dim_city` – one row per city (`city_id`, name, country, latitude, longitude).
- `weather_hourly` – one row per city per hour. Primary key `(city_id, observed_at)`. Past hours are measurements, future hours are forecasts (`is_forecast`).
- `weather_current` – the "current conditions" snapshot of each run (same columns).

Derived columns: `temperature_f`, `weather_description`, `weather_category`, `is_forecast`, `ingested_at`.

**Why it is idempotent:** the primary key `(city_id, observed_at)` plus `INSERT ... ON CONFLICT DO UPDATE`.
The same hour loaded again is updated, not duplicated (a forecast hour is later replaced by the measured value).

## Setup

```bash
python -m venv .venv
.venv\Scripts\activate          # Windows PowerShell      (Linux/macOS: source .venv/bin/activate)
pip install -r requirements.txt
copy .env.example .env          # Linux/macOS: cp .env.example .env
```

SQLite is the default (no setup). For PostgreSQL, set `DATABASE_URL` in `.env`:
`postgresql+psycopg2://user:password@localhost:5432/weather`

## Run

```bash
python main.py                      # full run
python main.py --dry-run            # extract + transform only, no database
python main.py --cities Latakia London
python -m unittest discover -s tests -t . -v
```

Exit codes: `0` success, `1` failed, `2` finished but some cities failed. Logs: console and `logs/pipeline.log`.

## Analytics

Open `sql/queries.sql`: average daily temperature per city, windiest city, rainiest city, latest reading per city (window function),
temperature change vs previous day (`LAG`), and a data-quality check that must return zero rows.
With SQLite: `sqlite3 data/weather.db < sql/queries.sql` (or use DB Browser for SQLite).

## Run it every hour

**Linux / macOS (cron)** – `crontab -e`:
```
5 * * * * cd /path/to/weather-etl && /path/to/weather-etl/.venv/bin/python main.py >> logs/cron.log 2>&1
```

**Windows (Task Scheduler)** – one command in PowerShell:
```
schtasks /Create /SC HOURLY /TN "WeatherETL" /TR "C:\path\weather-etl\.venv\Scripts\python.exe C:\path\weather-etl\main.py"
```
The paths inside the project are absolute, so it works from any starting folder. The computer must be on.

**GitHub Actions (free, computer can be off)** – `.github/workflows/etl.yml` is included (cron every hour).
A GitHub runner is erased after every run, so SQLite would be lost: use a **hosted PostgreSQL** (for example a free tier of Neon or Supabase),
and save its URL in *Settings → Secrets and variables → Actions* as `DATABASE_URL`.
Scheduled runs can be a few minutes late, and GitHub pauses them in public repos after 60 days without repository activity.

## Ideas for next steps

Add a `--backfill` option, move the schedule to Airflow, run the pipeline in Docker, add a dashboard (Looker Studio / Power BI) on top of the database.

### Table structure
![Table](screenshots/weather_hourly.png)

---
Data: [Open-Meteo.com](https://open-meteo.com/) (CC BY 4.0, free for non-commercial use).
