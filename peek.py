import sqlite3
con = sqlite3.connect("data/weather.db")
for row in con.execute("""
    SELECT c.city_name, w.observed_at, w.temperature_c, w.weather_description
    FROM weather_current w JOIN dim_city c USING (city_id)
    ORDER BY c.city_name"""):
    print(row)