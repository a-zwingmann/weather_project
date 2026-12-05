"""Incremental pipeline for daily maximum temperatures from Open-Meteo.

The pipeline loads the daily maximum temperature for one location
(LATITUDE, LONGITUDE) from the Open-Meteo archive API and stores it in
three layers:

- raw: the unchanged API response as JSON (data/raw).
- stage: the extracted records of one load as Parquet (data/stage).
- target: all records merged by date into one Parquet file
  (data/target/weather.parquet).

Each run only loads the days since the last loaded date (watermark),
plus LOOKBACK_DAYS before it, to pick up corrected values.
"""

import datetime
import json
import logging
import os
import time
import urllib.error
import urllib.request
from logging.handlers import TimedRotatingFileHandler
from pathlib import Path
from urllib.parse import urlencode

import fsspec
import polars as pl
from fsspec.utils import get_protocol

MAX_ATTEMPTS = 3
RETRY_WAIT_SECONDS = 5

logger = logging.getLogger(__name__)

SCRIPT_DIR = Path(__file__).parent
RAW_DIR = SCRIPT_DIR / "data" / "raw"
STAGE_DIR = SCRIPT_DIR / "data" / "stage"
TARGET_DIR = SCRIPT_DIR / "data" / "target"
LOG_DIR = SCRIPT_DIR / "log"

BASE_URL = "https://archive-api.open-meteo.com/v1/archive"
LATITUDE = 48.39
LONGITUDE = 11.26
INITIAL_START_DATE = datetime.date(2026, 11, 1)
LOOKBACK_DAYS = 3

DEFAULT_SETTINGS = {
    "RAW_URL": (SCRIPT_DIR / "data" / "raw").as_posix(),
    "STAGE_URL": (SCRIPT_DIR / "data" / "stage").as_posix(),
    "TARGET_URL": (SCRIPT_DIR / "data" / "target").as_posix(),
}

STAGE_SCHEMA = {
    "date": pl.Date,
    "temperature": pl.Float64,
    "longitude": pl.Float64,
    "latitude": pl.Float64,
    "source": pl.String,
    "created_at": pl.Datetime(time_zone="UTC"),
    "updated_at": pl.Datetime(time_zone="UTC"),
}


class InvalidApiResponseError(Exception):
    """Raised when the API response does not have the expected structure."""


class InvalidSettingsError(Exception):
    """Raised when the data paths have an error."""


def fsspec_options(url):
    return {"anon": False} if get_protocol(url) != "file" else {}


def polars_options(url):
    return {"credential_provider": pl.CredentialProviderAzure()} if get_protocol(url) != "file" else {}


def setup_logging():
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


def prepare_settings():
    """Read the storage locations from environment variables.

    For each key in DEFAULT_SETTINGS (RAW_URL, STAGE_URL, TARGET_URL) the
    value of the environment variable with the same name is used. If the
    variable is not set, the default value from DEFAULT_SETTINGS is used.
    All locations must use the same storage protocol, e.g. all local paths
    or all Azure URLs.

    Returns:
        A dict that maps each setting name to its URL or path as a string.

    Raises:
        InvalidSettingsError: If a setting is set to an empty string, or if
            the locations use different protocols.
    """
    settings = {}
    for name, default in DEFAULT_SETTINGS.items():
        value = os.environ.get(name, default)
        if not value:
            raise InvalidSettingsError(f"{name} is empty")
        settings[name] = value

    protocols = {get_protocol(url) for url in settings.values()}
    if len(protocols) > 1:
        raise InvalidSettingsError(f"Mixed local and Azure storage locations: {settings}")

    return settings


def prepare_storage(settings):
    """Make sure that every storage location exists.

    Local directories are created if they do not exist yet. Remote
    locations (e.g. Azure) are not created, they must already exist.

    Args:
        settings: A dict that maps setting names to URLs or paths, as
            returned by prepare_settings().

    Raises:
        InvalidSettingsError: If a location does not exist after the
            preparation.
    """
    for url in settings.values():
        fs, path = fsspec.url_to_fs(url, **fsspec_options(url))
        if get_protocol(url) == "file":
            fs.makedirs(path, exist_ok=True)
        if not fs.exists(path):
            raise InvalidSettingsError(f"url does not exist: {url}")


def get_watermark(file_path):
    """Return the watermark: the latest date stored in a Parquet file.

    The watermark is used to decide from which date on new data has to be
    loaded. Only the "date" column is read, so the whole file does not have
    to be loaded into memory.

    Args:
        file_path: Path of the Parquet file as a pathlib.Path. The file must
            have a "date" column.

    Returns:
        The maximum value of the "date" column as a datetime.date. None if
        the file does not exist yet or has no rows, which means that no data
        has been loaded so far.

    Raises:
        pl.exceptions.ColumnNotFoundError: If the file has no "date" column.
    """
    try:
        fs, path = fsspec.url_to_fs(file_path, **fsspec_options(file_path))
        if fs.exists(path):
            max_date = (
                pl.scan_parquet(file_path, **polars_options(file_path)).select(pl.col("date").max()).collect().item()
            )

            return max_date
        else:
            return None
    except pl.exceptions.ColumnNotFoundError as error:
        logger.error("File has no 'date' column: %s", error)
        raise


def calculate_load_period(watermark, today, lookback_days):
    """Calculate the date range for the next incremental load.

    The period always ends yesterday, because today's data is not complete
    yet. If a watermark exists, the period starts lookback_days before it,
    so recent days are loaded again in case their data was corrected.
    Without a watermark (first run), the period starts at
    INITIAL_START_DATE.

    Args:
        watermark: The last loaded date as a datetime.date, or None if
            nothing has been loaded yet.
        today: The current date as a datetime.date.
        lookback_days: The number of days before the watermark to load
            again.

    Returns:
        A dict with the keys "start_date" and "end_date", both
        datetime.date values.

    Raises:
        ValueError: If the calculated start_date is after end_date.
    """
    end_date = today - datetime.timedelta(days=1)
    if watermark is not None:
        start_date = watermark - datetime.timedelta(days=lookback_days)
    else:
        start_date = INITIAL_START_DATE

    if start_date > end_date:
        raise ValueError(f"start_date {start_date} is after end_date {end_date}")

    return {"start_date": start_date, "end_date": end_date}


def get_json(url):
    """Send a GET request to a URL and return the parsed JSON response.

    Failed requests are retried up to MAX_ATTEMPTS times. The wait time
    before each retry starts at RETRY_WAIT_SECONDS and doubles every time.
    Only errors that may be temporary are retried: network errors,
    HTTP 429 (Too Many Requests) and HTTP 5xx server errors. All other
    HTTP errors are raised immediately.

    Args:
        url: The full URL to request, including the query string.

    Returns:
        The parsed JSON response.

    Raises:
        urllib.error.HTTPError: If the server returns an error status that
            is not retryable, or a retryable one on the last attempt.
        urllib.error.URLError: If the server cannot be reached on the last
            attempt.
        json.JSONDecodeError: If the response is not valid JSON.
    """
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            with urllib.request.urlopen(url, timeout=30) as response:
                return json.load(response)
        except urllib.error.URLError as error:
            retryable = not isinstance(error, urllib.error.HTTPError) or error.code == 429 or error.code >= 500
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
        start_date: First day of the period as a datetime.date.
        end_date: Last day of the period as a datetime.date (inclusive).

    Returns:
        The parsed JSON response of the API as a dict.

    Raises:
        urllib.error.HTTPError: If the API returns an HTTP error status
            (see get_json() for which errors are retried).
        urllib.error.URLError: If the API cannot be reached after all
            retries.
        json.JSONDecodeError: If the response is not valid JSON.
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
        "longitude", "latitude", "source", "created_at" and "updated_at"
        (the keys of STAGE_SCHEMA). "date" is a datetime.date, "created_at"
        and "updated_at" are both set to the current UTC time. Days without
        a temperature are skipped and logged as a warning.

    Raises:
        InvalidApiResponseError: If the API response does not have the
            expected structure, for example because one of the keys
            "daily", "latitude", "longitude", "daily.time" or
            "daily.temperature_2m_max" is missing, "time" and
            "temperature_2m_max" have different lengths, or a value has the
            wrong data format (e.g. an invalid date). The original error is
            attached as __cause__.
    """
    now = datetime.datetime.now(datetime.UTC)
    source = "open-meteo"

    try:
        weather = pl.DataFrame(data["daily"]).select(
            pl.col("time").str.to_date().alias("date"),
            pl.col("temperature_2m_max").alias("temperature"),
            pl.lit(data["longitude"]).alias("longitude"),
            pl.lit(data["latitude"]).alias("latitude"),
            pl.lit(source).alias("source"),
            pl.lit(now).alias("created_at"),
            pl.lit(now).alias("updated_at"),
        )

        missing_count = weather["temperature"].null_count()
        if missing_count:
            logger.warning("%s days without temperature, skipped.", missing_count)

        weather = weather.filter(pl.col("temperature").is_not_null())

        return weather.to_dicts()

    except (pl.exceptions.ColumnNotFoundError, KeyError) as error:
        raise InvalidApiResponseError("Missing key in API response") from error
    except pl.exceptions.ShapeError as error:
        raise InvalidApiResponseError("time and temperature_2m_max have different lengths") from error
    except (pl.exceptions.SchemaError, TypeError) as error:
        raise InvalidApiResponseError("Wrong data format") from error
    except pl.exceptions.PolarsError as error:
        raise InvalidApiResponseError("Could not convert API response") from error


def save_json(data, file_path):
    """Write data to a JSON file with an indentation of 2 spaces.

    Args:
        data: JSON-serializable data to save.
        file_path: Path of the target file. An existing file is overwritten.

    Raises:
        OSError: If the file cannot be written.
    """
    try:
        fs, path = fsspec.url_to_fs(file_path, **fsspec_options(file_path))
        with fs.open(path, "w", encoding="utf-8") as file:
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
            raise ValueError(f"Columns do not match STAGE_SCHEMA: {set(record) ^ expected_columns}")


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
        weather_table.write_parquet(file_path, **polars_options(file_path))
    except OSError as error:
        logger.error("Could not write %s: %s", file_path, error)
        raise
    except pl.exceptions.ComputeError as error:
        logger.error("Data does not match STAGE_SCHEMA: %s", error)
        raise


def upsert_target(stage_file, target_file):
    """Merge the records of a stage file into the target file.

    The key is the "date" column. If the target file does not exist yet,
    the stage file is copied to it unchanged. Otherwise:

    - New dates are added.
    - Existing dates are replaced by the stage record, but keep their
      original "created_at".
    - "updated_at" is only changed if the temperature has changed.
      Otherwise the existing "updated_at" is kept.

    The result is sorted by date and overwrites the target file.

    Args:
        stage_file: Path of the Parquet file with the new records.
        target_file: Path of the Parquet file to update. It is created if
            it does not exist.

    Raises:
        OSError: If the stage file or the target file cannot be read or
            written, for example because the stage file does not exist.
        pl.exceptions.PolarsError: If the files cannot be merged, for
            example because a column is missing (ColumnNotFoundError) or
            has a different data type in the two files (SchemaError,
            InvalidOperationError).
    """
    try:
        new = pl.read_parquet(stage_file, **polars_options(stage_file))
        fs, path = fsspec.url_to_fs(target_file, **fsspec_options(target_file))

        if not fs.exists(path):
            new.write_parquet(target_file, **polars_options(target_file))
            return

        existing = pl.read_parquet(target_file, **polars_options(target_file))

        existing_values = existing.select(
            "date",
            pl.col("temperature").alias("exist_temperature"),
            pl.col("created_at").alias("exist_created_at"),
            pl.col("updated_at").alias("exist_updated_at"),
        )

        new = (
            new.join(existing_values, on="date", how="left")
            .with_columns(
                pl.coalesce("exist_created_at", "created_at").alias("created_at"),
                pl.when(pl.col("exist_temperature") == pl.col("temperature"))
                .then(pl.col("exist_updated_at"))
                .otherwise(pl.col("updated_at"))
                .alias("updated_at"),
            )
            .drop("exist_temperature", "exist_created_at", "exist_updated_at")
        )

        target = pl.concat([existing, new]).unique(subset="date", keep="last").sort("date")
        target.write_parquet(target_file, **polars_options(target_file))
    except OSError as error:
        logger.error("Could not read/write %s or %s: %s", stage_file, target_file, error)
        raise
    except pl.exceptions.PolarsError as error:
        logger.error(
            "Could not merge stage file %s into target file %s. Both files "
            "must have the same columns with matching data types: %s",
            stage_file,
            target_file,
            error,
        )
        raise


def main():
    """Run the weather pipeline once.

    Steps:

    1. Create the data and log directories and set up logging to the
       console and to a log file that rotates daily (30 files are kept).
    2. Read the watermark from the target file and calculate the load
       period.
    3. Fetch the weather data for the period and save the raw response as
       JSON in RAW_DIR.
    4. Extract the temperatures and save them as Parquet in STAGE_DIR.
    5. Merge the stage file into the target file in TARGET_DIR.

    Raw and stage files are named weather_<start>_<end> with the dates in
    the format YYYYMMDD.

    Raises:
        Exception: Any error of the steps above is logged with its
            traceback and raised again.
    """
    logging.getLogger("azure").setLevel(logging.WARNING)

    logger.info("========== Pipeline started ==========")

    try:
        settings = prepare_settings()

        prepare_storage(settings)

        logger.info("data paths: %s", settings)

        file_path_target = f"{settings['TARGET_URL']}/weather.parquet"

        watermark = get_watermark(file_path_target)
        period = calculate_load_period(watermark, datetime.date.today(), LOOKBACK_DAYS)
        end_date = period["end_date"]
        start_date = period["start_date"]

        raw_data = fetch_weather(LATITUDE, LONGITUDE, start_date, end_date)

        period = f"{start_date.strftime('%Y%m%d')}_{end_date.strftime('%Y%m%d')}"

        file_path_raw = f"{settings['RAW_URL']}/weather_{period}.json"
        file_path_stage = f"{settings['STAGE_URL']}/weather_{period}.parquet"

        save_json(raw_data, file_path_raw)

        weather = extract_temperatures(raw_data)

        logger.info("Extracted %s records", len(weather))

        save_parquet(weather, file_path_stage)

        upsert_target(file_path_stage, file_path_target)

        print(pl.read_parquet(file_path_target))

    except Exception:
        logger.exception("Pipeline failed")
        raise
    logger.info("Pipeline finished")


if __name__ == "__main__":
    setup_logging()
    main()
