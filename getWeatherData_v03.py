import json
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlencode

SCRIPT_DIR = Path(__file__).parent
RAW_DIR = SCRIPT_DIR / "data" / "raw"
RAW_DIR.mkdir(parents=True, exist_ok=True)

BASE_URL = "https://archive-api.open-meteo.com/v1/archive"
LATITUDE = 48.39
LONGITUDE = 11.26
START_DATE = "2026-11-01"
END_DATE = "2026-11-21"


def fetch_weather(latitude, longitude, start_date, end_date):
    params = {
        "latitude": latitude,
        "longitude": longitude,
        "start_date": start_date,
        "end_date": end_date,
        "daily": "temperature_2m_max",
    }
    url = f"{BASE_URL}?{urlencode(params)}"

    try:
        with urllib.request.urlopen(url, timeout=30) as response:
            return json.load(response)
    except urllib.error.HTTPError as error:
        error_details = json.loads(error.read().decode())
        print(f"API returned an error: {error.code} {error_details['reason']}")
        raise
    except urllib.error.URLError as error:
        print(f"API not reachable: {error.reason}")
        raise


def extract_temperatures(data):
    try:
        daily = data["daily"]
        pairs = zip(daily["time"], daily["temperature_2m_max"], strict=True)
    except KeyError as error:
        print(f"Missing key in API response: {error}")
        raise

    temperatures = {}

    try:
        for date, temperature in pairs:
            if temperature is None:
                print(f"No temperature for {date}, skipped.")
                continue
            temperatures[date] = temperature
    except ValueError as error:
        print(f"Inconsistent data: {error}")
        raise

    return temperatures


def save_json(data, file_path):
    try:
        with open(file_path, "w", encoding="utf-8") as file:
            json.dump(data, file, indent=2)
    except OSError as error:
        print(f"Could not write {file_path}: {error}")
        raise


raw_data = fetch_weather(LATITUDE, LONGITUDE, START_DATE, END_DATE)
file_path = (
    RAW_DIR / f"weather_{START_DATE.replace('-', '')}_{END_DATE.replace('-', '')}.json"
)
save_json(raw_data, file_path)
temperatures = extract_temperatures(raw_data)
print(temperatures)
