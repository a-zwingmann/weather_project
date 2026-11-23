import csv
import datetime
import json
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlencode

import polars as pl

SCRIPT_DIR = Path(__file__).parent
RAW_DIR = SCRIPT_DIR / "data" / "raw"
RAW_DIR.mkdir(parents=True, exist_ok=True)

STAGE_DIR = SCRIPT_DIR / "data" / "stage"
STAGE_DIR.mkdir(parents=True, exist_ok=True)

BASE_URL = "https://archive-api.open-meteo.com/v1/archive"
LATITUDE = 48.39
LONGITUDE = 11.26
START_DATE = "2026-11-01"
END_DATE = "2026-11-22"

STAGE_COLUMNS = [
    "date",
    "temperature",
    "longitude",
    "latitude",
    "source",
    "created_at",
    "updated_at",
]

STAGE_SCHEMA = {
    "date": pl.Date,
    "temperature": pl.Float64,
    "longitude": pl.Float64,
    "latitude": pl.Float64,
    "source": pl.String,
    "created_at": pl.Datetime(time_zone="UTC"),
    "updated_at": pl.Datetime(time_zone="UTC"),
}


def fetch_weather(latitude, longitude, start_date, end_date):
    """Fetch daily maximum temperatures from the Open-Meteo archive API.

    Args:
        latitude: Latitude of the location in decimal degrees.
        longitude: Longitude of the location in decimal degrees.
        start_date: First day of the period, formatted as "YYYY-MM-DD".
        end_date: Last day of the period, formatted as "YYYY-MM-DD".

    Returns:
        The parsed JSON response of the API as a dict.

    Raises:
        urllib.error.HTTPError: If the API returns an HTTP error status.
        urllib.error.URLError: If the API cannot be reached.
    """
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
    """Convert the raw API response into a list of weather records.

    Args:
        data: The raw API response as returned by fetch_weather().

    Returns:
        A list of dicts, one per day, with the keys "date", "temperature",
        "longitude", "latitude", "source", "created_at" and "updated_at".
    """
    try:
        daily = data["daily"]
        pairs = zip(daily["time"], daily["temperature_2m_max"], strict=True)
        latitude = data["latitude"]
        longitude = data["longitude"]
    except KeyError as error:
        print(f"Missing key in API response: {error}")
        raise

    now = datetime.datetime.now(datetime.UTC)
    weather = []

    try:
        for date, temperature in pairs:
            if temperature is None:
                print(f"No temperature for {date}, skipped.")
                continue
            record = {
                "date": datetime.datetime.strptime(date, "%Y-%m-%d").date(),
                "temperature": temperature,
                "longitude": longitude,
                "latitude": latitude,
                "source": "open-meteo",
                "created_at": now,
                "updated_at": now,
            }
            weather.append(record)

        return weather

    except ValueError as error:
        print(f"Inconsistent data: {error}")
        raise


def save_json(data, file_path):
    """Write data to a JSON file with an indentation of 2 spaces.

    Args:
        data: JSON-serializable data to save.
        file_path: Path of the target file. An existing file is overwritten.

    Raises:
        OSError: If the file cannot be written.
    """
    try:
        with open(file_path, "w", encoding="utf-8") as file:
            json.dump(data, file, indent=2)
    except OSError as error:
        print(f"Could not write {file_path}: {error}")
        raise


def save_csv(data, file_path):
    """Write a list of records to a semicolon-separated CSV file.

    The column names are taken from STAGE_COLUMNS.

    Args:
        data: A list of dicts with identical keys.
        file_path: Path of the target file. An existing file is overwritten.

    Raises:
        OSError: If the file cannot be written.
        ValueError: If there is a key that is not in STAGE_COLUMNS
    """
    try:
        with open(file_path, "w", encoding="utf-8", newline="") as file:
            writer = csv.DictWriter(file, fieldnames=STAGE_COLUMNS, delimiter=";")
            writer.writeheader()
            writer.writerows(data)
    except OSError as error:
        print(f"Could not write {file_path}: {error}")
        raise
    except ValueError as error:
        print(f"Inconsistent data: {error}")
        raise


def save_parquet(data, file_path):
    """Write a list of records to a Parquet file.

    Args:
        data: A list of dicts with identical keys.
        file_path: Path of the target file. An existing file is overwritten.

    Raises:
        OSError: If the file cannot be written.
    """
    try:
        weather_table = pl.DataFrame(data, schema=STAGE_SCHEMA)
        weather_table.write_parquet(file_path)
    except OSError as error:
        print(f"Could not write {file_path}: {error}")
        raise


raw_data = fetch_weather(LATITUDE, LONGITUDE, START_DATE, END_DATE)

file_path_raw = (
    RAW_DIR / f"weather_{START_DATE.replace('-', '')}_{END_DATE.replace('-', '')}.json"
)
save_json(raw_data, file_path_raw)

weather = extract_temperatures(raw_data)

file_path_stage = (
    STAGE_DIR / f"weather_{START_DATE.replace('-', '')}_{END_DATE.replace('-', '')}.csv"
)
save_csv(weather, file_path_stage)

file_path_parquet = (
    STAGE_DIR
    / f"weather_{START_DATE.replace('-', '')}_{END_DATE.replace('-', '')}.parquet"
)

save_parquet(weather, file_path_parquet)

weather_table = pl.read_parquet(file_path_parquet)
print(weather_table)
