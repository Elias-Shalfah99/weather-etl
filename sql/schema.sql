-- PostgreSQL version of the schema. The pipeline creates the same tables
-- automatically (SQLAlchemy, src/load.py); this file is for reading / manual setup.
-- SQLite: same idea, but use INTEGER PRIMARY KEY, TIMESTAMP and INTEGER for booleans.

CREATE TABLE IF NOT EXISTS dim_city (
    city_id    SERIAL PRIMARY KEY,
    city_name  VARCHAR(100) NOT NULL UNIQUE,
    country    VARCHAR(100),
    latitude   DOUBLE PRECISION NOT NULL,
    longitude  DOUBLE PRECISION NOT NULL
);

-- One row per city per hour (past hours = measurements, future hours = forecast).
CREATE TABLE IF NOT EXISTS weather_hourly (
    city_id              INTEGER     NOT NULL REFERENCES dim_city (city_id),
    observed_at          TIMESTAMPTZ NOT NULL,           -- UTC
    temperature_c        DOUBLE PRECISION NOT NULL,
    temperature_f        DOUBLE PRECISION NOT NULL,
    humidity_pct         DOUBLE PRECISION,
    wind_speed_kmh       DOUBLE PRECISION,
    precipitation_mm     DOUBLE PRECISION,
    weather_code         INTEGER,
    weather_description  VARCHAR(60),
    weather_category     VARCHAR(30),
    is_forecast          BOOLEAN     NOT NULL,
    ingested_at          TIMESTAMPTZ NOT NULL,
    CONSTRAINT pk_weather_hourly PRIMARY KEY (city_id, observed_at),   -- makes the upsert possible
    CONSTRAINT ck_weather_hourly_humidity CHECK (humidity_pct IS NULL OR humidity_pct BETWEEN 0 AND 100),
    CONSTRAINT ck_weather_hourly_wind     CHECK (wind_speed_kmh IS NULL OR wind_speed_kmh >= 0),
    CONSTRAINT ck_weather_hourly_precip   CHECK (precipitation_mm IS NULL OR precipitation_mm >= 0)
);
CREATE INDEX IF NOT EXISTS ix_weather_hourly_observed_at ON weather_hourly (observed_at);

-- The latest "current conditions" snapshot of each run (same columns).
CREATE TABLE IF NOT EXISTS weather_current (LIKE weather_hourly INCLUDING ALL);

-- The upsert the pipeline runs (shown for learning):
-- INSERT INTO weather_hourly (city_id, observed_at, temperature_c, ...)
-- VALUES (1, '2026-12-26 13:00+00', 18.2, ...)
-- ON CONFLICT (city_id, observed_at)
-- DO UPDATE SET temperature_c = EXCLUDED.temperature_c, ...;
