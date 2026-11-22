import json
import urllib.request
from urllib.parse import urlencode

BASE_URL = "https://archive-api.open-meteo.com/v1/archive"
latitude = 48.39
longitude = 11.26
start_date = "2026-11-01"
end_date = "2026-11-21"

params = {
    "latitude": latitude,
    "longitude": longitude,
    "start_date": start_date,
    "end_date": end_date,
    "daily": "temperature_2m_max",
}

url = f"{BASE_URL}?{urlencode(params)}"

with urllib.request.urlopen(url) as antwort:
    daten = json.load(antwort)

print(json.dumps(daten, indent=2))

temperature = {}
dates = daten["daily"]["time"]
temps = daten["daily"]["temperature_2m_max"]

for date in dates:
    temperature.setdefault(date, temps[dates.index(date)])

print(temperature)
