import datetime
import json
import logging
import time
import urllib.error
import urllib.request
from logging.handlers import TimedRotatingFileHandler
from pathlib import Path
from urllib.parse import urlencode

import polars as pl

MAX_ATTEMPTS = 3
RETRY_WAIT_SECONDS = 5

logger = logging.getLogger(__name__)

SCRIPT_DIR = Path(__file__).parent
RAW_DIR = SCRIPT_DIR / "data" / "raw"

STAGE_DIR = SCRIPT_DIR / "data" / "stage"

LOG_DIR = SCRIPT_DIR / "log"

BASE_URL = "https://archive-api.open-meteo.com/v1/archive"
LATITUDE = 48.39
LONGITUDE = 11.26
START_DATE = "2026-11-01"
END_DATE = "2026-11-23"

STAGE_SCHEMA = {
    "date": pl.Date,
    "temperature": pl.Float64,
    "longitude": pl.Float64,
    "latitude": pl.Float64,
    "source": pl.String,
    "created_at": pl.Datetime(time_zone="UTC"),
    "updated_at": pl.Datetime(time_zone="UTC"),
}


def get_json(url):
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            with urllib.request.urlopen(url, timeout=30) as response:
                return json.load(response)
        except urllib.error.URLError as error:
            retryable = (
                not isinstance(error, urllib.error.HTTPError)
                or error.code == 429
                or error.code >= 500
            )
            logger.warning("Attempt %s of %s failed: %s", attempt, MAX_ATTEMPTS, error)
            if not retryable:
                logger.error("Error is not retryable, giving up.")
                raise
            if attempt == MAX_ATTEMPTS:
                logger.error("All %s attempts failed, giving up.", MAX_ATTEMPTS)
                raise
            wait_seconds = RETRY_WAIT_SECONDS * 2 ** (attempt - 1)
            logger.warning("Retrying in %s seconds.", wait_seconds)
            time.sleep(wait_seconds)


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

    return get_json(url)


def extract_temperatures(data):
    """Convert the raw API response into a list of weather records.

    Args:
        data: The raw API response as returned by fetch_weather().

    Returns:
        A list of dicts, one per day, with the keys "date", "temperature",
        "longitude", "latitude", "source", "created_at" and "updated_at".
        Days without a temperature are skipped.

    Raises:
        KeyError: If the API response is missing one of the keys "daily",
            "time", "temperature_2m_max", "latitude" or "longitude".
        ValueError: If "time" and "temperature_2m_max" have different
            lengths, or if a date is not formatted as "YYYY-MM-DD".
    """
    try:
        daily = data["daily"]
        pairs = zip(daily["time"], daily["temperature_2m_max"], strict=True)
        latitude = data["latitude"]
        longitude = data["longitude"]
    except KeyError as error:
        logger.error("Missing key in API response: %s", error)
        raise

    now = datetime.datetime.now(datetime.UTC)
    weather = []

    try:
        for date, temperature in pairs:
            if temperature is None:
                logger.warning("No temperature for %s, skipped.", date)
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

    except ValueError:
        logger.exception("Inconsistent data")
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
        logger.error("Could not write %s: %s", file_path, error)
        raise


def validate_records(data):
    """Check that every record has exactly the keys defined in STAGE_SCHEMA.

    Polars silently drops unexpected keys and fills missing keys with null,
    so this check catches such records before they are written.

    Args:
        data: A list of dicts, one per record.

    Raises:
        ValueError: If a record has missing or unexpected keys. The message
            lists the keys that differ from STAGE_SCHEMA.
    """
    expected_columns = set(STAGE_SCHEMA)
    for record in data:
        if set(record) != expected_columns:
            raise ValueError(
                f"Columns do not match STAGE_SCHEMA: {set(record) ^ expected_columns}"
            )


def save_parquet(data, file_path):
    """Validate a list of records and write it to a Parquet file.

    The records are checked with validate_records() before writing.
    The schema is taken from STAGE_SCHEMA.

    Args:
        data: A list of dicts whose keys match STAGE_SCHEMA exactly.
        file_path: Path of the target file. An existing file is overwritten.

    Raises:
        ValueError: If a record has missing or unexpected keys.
        OSError: If the file cannot be written.
        pl.exceptions.ComputeError: If a value does not match the data type
            defined in STAGE_SCHEMA.
    """
    try:
        validate_records(data)
    except ValueError:
        logger.exception("Validation failed")
        raise
    try:
        weather_table = pl.DataFrame(data, schema=STAGE_SCHEMA)
        weather_table.write_parquet(file_path)
    except OSError as error:
        logger.error("Could not write %s: %s", file_path, error)
        raise
    except pl.exceptions.ComputeError as error:
        logger.error("Data does not match STAGE_SCHEMA: %s", error)
        raise


def main():
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    STAGE_DIR.mkdir(parents=True, exist_ok=True)
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        handlers=[
            logging.StreamHandler(),
            TimedRotatingFileHandler(
                LOG_DIR / "weather.log",
                when="midnight",
                backupCount=30,
                encoding="utf-8",
            ),
        ],
    )
    logger.info("========== Pipeline started ==========")

    try:
        raw_data = fetch_weather(LATITUDE, LONGITUDE, START_DATE, END_DATE)

        period = f"{START_DATE.replace('-', '')}_{END_DATE.replace('-', '')}"

        file_path_raw = RAW_DIR / f"weather_{period}.json"
        file_path_stage = STAGE_DIR / f"weather_{period}.parquet"

        save_json(raw_data, file_path_raw)

        weather = extract_temperatures(raw_data)
        logger.info("Extracted %s records", len(weather))

        save_parquet(weather, file_path_stage)

    except Exception:
        logger.error("Pipeline failed")
        raise
    logger.info("Pipeline finished")


if __name__ == "__main__":
    main()
