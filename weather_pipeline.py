"""Incremental pipeline for daily maximum temperatures from Open-Meteo.

The pipeline loads the daily maximum temperature for one location
(LATITUDE, LONGITUDE) from the Open-Meteo archive API and stores it in
three layers:

- raw: the unchanged API response as JSON (data/raw).
- stage: the extracted records of one load as Parquet (data/stage).
- target: all records merged by date into one delta table
  (data/target/weather).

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
from azure.identity import DefaultAzureCredential
from deltalake import DeltaTable
from deltalake.exceptions import DeltaError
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


def delta_storage_options(url):
    token = DefaultAzureCredential().get_token("https://storage.azure.com/.default").token
    storage_options = {"bearer_token": token}
    return storage_options if get_protocol(url) != "file" else {}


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
            raise InvalidSettingsError(f"URL does not exist: {url}")


def delta_table_exists(table_path):
    """Check whether a Delta table exists at the given path.

    A path counts as a Delta table if it contains a "_delta_log" entry.
    The content of the log is not checked.

    Args:
        table_path: Local path or URL of the table directory, without a
            trailing slash.

    Returns:
        True if "_delta_log" exists under table_path, otherwise False.
    """
    fs, path = fsspec.url_to_fs(table_path, **fsspec_options(table_path))
    return fs.exists(f"{path}/_delta_log")


def get_watermark(table_path):
    """Return the watermark: the latest date stored in a Delta table.

    The watermark is used to decide from which date on new data has to be
    loaded. Only the "date" column is read, so the whole table does not have
    to be loaded into memory.

    Args:
        table_path: Local path or URL of the table directory as a string,
            without a trailing slash. The table must have a "date" column.

    Returns:
        The maximum value of the "date" column as a datetime.date. None if
        the table does not exist yet or has no rows, which means that no
        data has been loaded so far.

    Raises:
        pl.exceptions.ColumnNotFoundError: If the table has no "date"
            column.
    """
    try:
        if delta_table_exists(table_path):
            max_date = (
                pl.scan_delta(table_path, **polars_options(table_path)).select(pl.col("date").max()).collect().item()
            )

            return max_date
        else:
            return None
    except pl.exceptions.ColumnNotFoundError as error:
        logger.error("Table has no 'date' column: %s", error)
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
            logger.warning("%s day(s) without temperature, skipped.", missing_count)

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


def upsert_target(stage_file, table_path):
    """Merge the records of a stage file into the target Delta table.

    The key is the "date" column. If the target table does not exist yet,
    it is created from the records of the stage file. Otherwise:

    - New dates are inserted.
    - Existing dates with a different temperature get the "temperature" and
      "updated_at" of the stage record. All other columns, including
      "created_at", keep their values.
    - Existing dates with the same temperature are not changed.

    Args:
        stage_file: Local path or URL of the Parquet file with the new
            records.
        table_path: Local path or URL of the target table directory, without
            a trailing slash.

    Raises:
        OSError: If the stage file or the target table cannot be read or
            written, for example because the stage file does not exist.
        pl.exceptions.PolarsError: If Polars cannot process the stage file
            or its data types.
        DeltaError: If the target table cannot be created or merged.
    """
    try:
        new = pl.read_parquet(stage_file, **polars_options(stage_file))

        if not delta_table_exists(table_path):
            new.write_delta(table_path, **polars_options(table_path))
            return

        result = (
            new.write_delta(
                table_path,
                mode="merge",
                delta_merge_options={
                    "predicate": "s.date = t.date",
                    "source_alias": "s",
                    "target_alias": "t",
                },
                **polars_options(table_path),
            )
            .when_matched_update(
                updates={"temperature": "s.temperature", "updated_at": "s.updated_at"},
                predicate="s.temperature != t.temperature",
            )
            .when_not_matched_insert_all()
            .execute()
        )

        logger.info("Merge result: %s", result)
    except OSError as error:
        logger.error("Could not read/write %s or %s: %s", stage_file, table_path, error)
        raise
    except pl.exceptions.PolarsError as error:
        logger.error(
            "Could not merge stage file %s into target table %s. stage file and target table "
            "must have the same columns with matching data types: %s",
            stage_file,
            table_path,
            error,
        )
        raise
    except DeltaError as error:
        logger.error(
            "Could not write stage file %s into target table %s: %s",
            stage_file,
            table_path,
            error,
        )
        raise


def maintain_target(table_path):
    """Compact the target Delta table and delete files it no longer needs.

    Two maintenance steps are run:

    - Optimize: many small data files are merged into fewer larger ones.
    - Vacuum: data files that the current table version no longer uses are
      deleted, if they are older than the retention period of the table
      (Delta default: 7 days). Older table versions that need these files
      can no longer be read afterwards.

    The records in the table are not changed.

    Args:
        table_path: Local path or URL of the table directory, without a
            trailing slash. The table must already exist.

    Raises:
        OSError: If the table cannot be read or written.
        DeltaError: If the table does not exist, or if optimize or vacuum
            fails.
    """
    try:
        table = DeltaTable(table_path, storage_options=delta_storage_options(table_path))
        result_optimize = table.optimize.compact()
        logger.info("deltatable optimize ist finished: %s", result_optimize)
        result_vacuum = table.vacuum(dry_run=False)
        logger.info("deltatable vacuum ist finished: %s", result_vacuum)
    except OSError as error:
        logger.error("Could not read/write %s: %s", table_path, error)
        raise
    except DeltaError as error:
        logger.error(
            "Could not optimize/vacuum target table %s: %s",
            table_path,
            error,
        )
        raise


def main():
    """Run the weather pipeline once.

    Steps:

    1. Create the data and log directories and set up logging to the
       console and to a log file that rotates daily (30 files are kept).
    2. Read the watermark from the target table and calculate the load
       period.
    3. Fetch the weather data for the period and save the raw response as
       JSON in RAW_DIR.
    4. Extract the temperatures and save them as Parquet in STAGE_DIR.
    5. Merge the stage file into the target table in TARGET_DIR.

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

        table_path_target = f"{settings['TARGET_URL']}/weather"

        watermark = get_watermark(table_path_target)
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

        upsert_target(file_path_stage, table_path_target)

        maintain_target(table_path_target)

    except Exception:
        logger.exception("Pipeline failed")
        raise
    logger.info("Pipeline finished")


if __name__ == "__main__":
    setup_logging()
    main()
