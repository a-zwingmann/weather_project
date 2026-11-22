import csv
import datetime
import json
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlencode

SCRIPT_DIR = Path(__file__).parent
RAW_DIR = SCRIPT_DIR / "data" / "raw"
RAW_DIR.mkdir(parents=True, exist_ok=True)

STAGE_DIR = SCRIPT_DIR / "data" / "stage"
STAGE_DIR.mkdir(parents=True, exist_ok=True)

BASE_URL = "https://archive-api.open-meteo.com/v1/archive"
LATITUDE = 48.39
LONGITUDE = 11.26
START_DATE = "2026-11-01"
END_DATE = "2026-11-21"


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
    daily = data["daily"]
    dates = daily["time"]
    temperatures = daily["temperature_2m_max"]
    now = datetime.datetime.now()
    weather = [
        {
            "date": datetime.datetime.strptime(date, "%Y-%m-%d").date(),
            "temperature": float(temperature),
            "longitude": LONGITUDE,
            "latitude": LATITUDE,
            "source": "meteo",
            "created_at": now,
            "updated_at": now,
        }
        for date, temperature in zip(dates, temperatures)
    ]
    return weather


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

    The column names are taken from the keys of the first record.

    Args:
        data: A non-empty list of dicts with identical keys.
        file_path: Path of the target file. An existing file is overwritten.
    """
    with open(file_path, "w", encoding="utf-8", newline="\n") as file:
        # columns = [
        #     "date",
        #     "temperature",
        #     "longitude",
        #     "latitude",
        #     "source",
        #     "created_at",
        #     "updated_at",
        # ]
        columns = list(data[0].keys())
        writer = csv.DictWriter(
            file, fieldnames=columns, delimiter=";", extrasaction="ignore"
        )
        writer.writeheader()
        writer.writerows(data)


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
