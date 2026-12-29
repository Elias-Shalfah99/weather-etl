-- Sample analytical queries (work on PostgreSQL and SQLite).
-- is_forecast = false means a real measurement (not a future hour).

-- 1) Average daily temperature per city
SELECT c.city_name,
       DATE(h.observed_at)                              AS day,
       ROUND(CAST(AVG(h.temperature_c) AS NUMERIC), 1)  AS avg_temp_c,
       MIN(h.temperature_c)                             AS min_temp_c,
       MAX(h.temperature_c)                             AS max_temp_c
FROM weather_hourly h
JOIN dim_city c USING (city_id)
WHERE NOT h.is_forecast
GROUP BY c.city_name, DATE(h.observed_at)
ORDER BY day, c.city_name;

-- 2) Windiest city (by average wind), with its strongest gust-hour
SELECT c.city_name,
       ROUND(CAST(AVG(h.wind_speed_kmh) AS NUMERIC), 1) AS avg_wind_kmh,
       MAX(h.wind_speed_kmh)                            AS max_wind_kmh
FROM weather_hourly h
JOIN dim_city c USING (city_id)
WHERE NOT h.is_forecast
GROUP BY c.city_name
ORDER BY avg_wind_kmh DESC;

-- 3) Rainiest city: total rain and number of hours with rain
SELECT c.city_name,
       ROUND(CAST(SUM(h.precipitation_mm) AS NUMERIC), 1)          AS total_rain_mm,
       SUM(CASE WHEN h.precipitation_mm > 0 THEN 1 ELSE 0 END)     AS rainy_hours
FROM weather_hourly h
JOIN dim_city c USING (city_id)
WHERE NOT h.is_forecast
GROUP BY c.city_name
ORDER BY total_rain_mm DESC;

-- 4) Latest current-conditions reading per city (window function)
SELECT city_name, observed_at, temperature_c, humidity_pct, wind_speed_kmh, weather_description
FROM (
    SELECT c.city_name, w.*,
           ROW_NUMBER() OVER (PARTITION BY w.city_id ORDER BY w.observed_at DESC) AS rn
    FROM weather_current w
    JOIN dim_city c USING (city_id)
) latest
WHERE rn = 1
ORDER BY city_name;

-- 5) Hottest and coldest city right now (from the latest readings)
SELECT city_name, temperature_c
FROM (
    SELECT c.city_name, w.temperature_c,
           ROW_NUMBER() OVER (PARTITION BY w.city_id ORDER BY w.observed_at DESC) AS rn
    FROM weather_current w JOIN dim_city c USING (city_id)
) latest
WHERE rn = 1
ORDER BY temperature_c DESC;

-- 6) How many hours of each weather category per city
SELECT c.city_name, h.weather_category, COUNT(*) AS hours
FROM weather_hourly h
JOIN dim_city c USING (city_id)
WHERE NOT h.is_forecast
GROUP BY c.city_name, h.weather_category
ORDER BY c.city_name, hours DESC;

-- 7) Change in daily average temperature compared with the previous day (LAG)
WITH daily AS (
    SELECT c.city_name, DATE(h.observed_at) AS day, AVG(h.temperature_c) AS avg_temp
    FROM weather_hourly h JOIN dim_city c USING (city_id)
    WHERE NOT h.is_forecast
    GROUP BY c.city_name, DATE(h.observed_at)
)
SELECT city_name, day,
       ROUND(CAST(avg_temp AS NUMERIC), 1) AS avg_temp_c,
       ROUND(CAST(avg_temp - LAG(avg_temp) OVER (PARTITION BY city_name ORDER BY day) AS NUMERIC), 1) AS change_vs_prev_day
FROM daily
ORDER BY city_name, day;

-- 8) Data quality check: must return ZERO rows (no duplicates per city and hour)
SELECT city_id, observed_at, COUNT(*) AS copies
FROM weather_hourly
GROUP BY city_id, observed_at
HAVING COUNT(*) > 1;
