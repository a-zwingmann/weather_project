import datetime
import io
import time
import urllib.request

import polars as pl
import pytest
from deltalake import DeltaTable
from deltalake.exceptions import DeltaError
from polars.testing import assert_frame_equal

from weather_pipeline import (
    INITIAL_START_DATE,
    MAX_ATTEMPTS,
    STAGE_SCHEMA,
    InvalidApiResponseError,
    calculate_load_period,
    delta_table_exists,
    extract_temperatures,
    get_json,
    get_watermark,
    maintain_target,
    upsert_target,
    validate_records,
)

OLD_TIME = datetime.datetime(2026, 11, 29, 8, 0, tzinfo=datetime.UTC)
NEW_TIME = datetime.datetime(2026, 11, 30, 8, 0, tzinfo=datetime.UTC)


def make_record():
    """Return a valid record that matches STAGE_SCHEMA."""
    now = datetime.datetime.now(datetime.UTC)
    return {
        "date": datetime.date(2026, 11, 1),
        "temperature": 7.4,
        "longitude": 11.33,
        "latitude": 48.40,
        "source": "open-meteo",
        "created_at": now,
        "updated_at": now,
    }


def write_records(records, path):
    """Write records to a Parquet file using STAGE_SCHEMA."""
    pl.DataFrame(records, schema=STAGE_SCHEMA).write_parquet(path)


def write_delta_records(records, table_path):
    """Write records to a Delta table using STAGE_SCHEMA."""
    pl.DataFrame(records, schema=STAGE_SCHEMA).write_delta(table_path)


def test_validate_records_accepts_valid_record():
    validate_records([make_record()])  # kein Fehler = bestanden


def test_validate_records_rejects_missing_column():
    record = make_record()
    del record["temperature"]
    with pytest.raises(ValueError):
        validate_records([record])


def test_validate_records_rejects_additional_key():
    record = make_record()
    record["town"] = "Altomuenster"
    with pytest.raises(ValueError, match="town"):
        validate_records([record])


def test_delta_table_exists_returns_false_if_folder_does_not_exist(tmp_path):
    table_path = (tmp_path / "weather").as_posix()
    assert delta_table_exists(table_path) is False


def test_delta_table_exists_returns_false_if_delta_log_is_missing(tmp_path):
    table_path = tmp_path / "weather"
    table_path.mkdir()
    assert delta_table_exists(table_path.as_posix()) is False


def test_delta_table_exists_returns_true_for_delta_table(tmp_path):
    table_path = (tmp_path / "weather").as_posix()
    records = [
        make_record_param(datetime.date(2026, 11, 28), 5.0, OLD_TIME, OLD_TIME),
    ]
    write_delta_records(records, table_path)

    assert delta_table_exists(table_path) is True


def test_get_watermark_returns_none_if_table_does_not_exist(tmp_path):
    table_path = (tmp_path / "weather").as_posix()
    assert get_watermark(table_path) is None


def test_get_watermark_returns_max_date(tmp_path):
    table_path = (tmp_path / "weather").as_posix()
    test_table = pl.DataFrame(
        {
            "date": [
                datetime.date(2026, 1, 1),
                datetime.date(2026, 5, 15),
                datetime.date(2026, 3, 10),
            ],
        }
    )
    test_table.write_delta(table_path)

    assert get_watermark(table_path) == datetime.date(2026, 5, 15)


def test_get_watermark_returns_none_if_table_is_empty(tmp_path):
    table_path = (tmp_path / "weather").as_posix()
    test_table = pl.DataFrame({"date": []}, schema={"date": pl.Date})
    test_table.write_delta(table_path)

    assert get_watermark(table_path) is None


def test_get_watermark_raises_if_date_column_is_missing(tmp_path):
    table_path = (tmp_path / "weather").as_posix()
    test_table = pl.DataFrame(
        {
            "day": [
                datetime.date(2026, 1, 1),
                datetime.date(2026, 5, 15),
                datetime.date(2026, 3, 10),
            ],
        }
    )
    test_table.write_delta(table_path)

    with pytest.raises(pl.exceptions.ColumnNotFoundError):
        get_watermark(table_path)


def test_calculate_load_period_starts_at_initial_date_without_watermark():
    result = calculate_load_period(
        watermark=None,
        today=datetime.date(2026, 12, 1),
        lookback_days=3,
    )

    assert result == {
        "start_date": INITIAL_START_DATE,
        "end_date": datetime.date(2026, 11, 30),
    }


def test_calculate_load_period_returns_watermark_minus_delta_with_watermark():
    result = calculate_load_period(
        watermark=datetime.date(2026, 12, 1),
        today=datetime.date(2026, 12, 10),
        lookback_days=3,
    )

    assert result == {
        "start_date": datetime.date(2026, 11, 28),
        "end_date": datetime.date(2026, 12, 9),
    }


def test_calculate_load_period_returns_same_date_start_equals_end():
    result = calculate_load_period(
        watermark=datetime.date(2026, 12, 4),
        today=datetime.date(2026, 12, 2),
        lookback_days=3,
    )

    assert result == {
        "start_date": datetime.date(2026, 12, 1),
        "end_date": datetime.date(2026, 12, 1),
    }


def test_calculate_load_period_raises_if_start_after_end():
    today = datetime.date(2026, 12, 1)
    lookback_days = 3
    watermark = datetime.date(2026, 12, 6)
    with pytest.raises(ValueError, match="start_date 2026-12-03 is after end_date 2026-11-30"):
        calculate_load_period(watermark, today, lookback_days)


def make_api_response():
    """Return a valid Open-Meteo archive API response with two days."""
    return {
        "latitude": 48.4007,
        "longitude": 11.325503,
        "generationtime_ms": 0.03635883331298828,
        "utc_offset_seconds": 0,
        "timezone": "GMT",
        "timezone_abbreviation": "GMT",
        "elevation": 526.0,
        "daily_units": {"time": "iso8601", "temperature_2m_max": "\u00b0C"},
        "daily": {
            "time": ["2026-11-22", "2026-11-23"],
            "temperature_2m_max": [3.5, 1.8],
        },
    }


@pytest.mark.parametrize("key", ["time", "temperature_2m_max"])
def test_extract_temperatures_raises_if_sub_level_key_is_missing(key):
    response = make_api_response()
    del response["daily"][key]
    with pytest.raises(InvalidApiResponseError, match="Missing key"):
        extract_temperatures(response)


@pytest.mark.parametrize("key", ["latitude", "longitude", "daily"])
def test_extract_temperatures_raises_if_top_level_key_is_missing(key):
    response = make_api_response()
    del response[key]
    with pytest.raises(InvalidApiResponseError, match="Missing key"):
        extract_temperatures(response)


def test_extract_temperatures_raises_if_different_lengths():
    response = make_api_response()
    del response["daily"]["time"][0]
    with pytest.raises(InvalidApiResponseError, match="different lengths"):
        extract_temperatures(response)


@pytest.mark.parametrize(
    ("time_values", "expected_message"),
    [
        ([123456, "2026-11-23"], "Wrong data format"),
        ([123456, 123457], "Wrong data format"),
        (["2026-24-11", "2026-11-23"], "Could not convert API response"),
    ],
    ids=["mixed_types", "only_numbers", "invalid_date"],
)
def test_extract_temperatures_raises_if_time_has_wrong_format(time_values, expected_message):
    response = make_api_response()
    response["daily"]["time"] = time_values
    with pytest.raises(InvalidApiResponseError, match=expected_message):
        extract_temperatures(response)


def test_extract_temperatures_skips_if_temperature_is_none():
    response = make_api_response()
    response["daily"]["temperature_2m_max"][0] = None
    result = extract_temperatures(response)

    assert len(result) == 1
    record = result[0]
    assert record["date"] == datetime.date(2026, 11, 23)
    assert record["temperature"] == 1.8


def test_extract_temperatures_returns_one_record_per_day():
    response = make_api_response()
    result = extract_temperatures(response)

    assert len(result) == 2
    assert result[0]["date"] == datetime.date(2026, 11, 22)
    assert result[0]["temperature"] == 3.5
    assert result[0]["latitude"] == 48.4007
    assert result[0]["longitude"] == 11.325503
    assert result[0]["source"] == "open-meteo"
    assert result[1]["date"] == datetime.date(2026, 11, 23)
    assert result[1]["temperature"] == 1.8
    assert result[1]["latitude"] == 48.4007
    assert result[1]["longitude"] == 11.325503
    assert result[1]["source"] == "open-meteo"


def make_record_param(date, temperature, created_at, updated_at):
    """Return a record with the given values for the upsert tests.

    The other keys of STAGE_SCHEMA are left out, so they become null when
    the record is written with write_records().
    """
    return {
        "date": date,
        "temperature": temperature,
        "created_at": created_at,
        "updated_at": updated_at,
    }


def test_upsert_target_creates_target_from_stage_if_target_does_not_exist(tmp_path):
    stage_file_path = tmp_path / "stage.parquet"
    target_table_path = (tmp_path / "weather").as_posix()

    records = [make_record()]
    write_records(records, stage_file_path)

    upsert_target(stage_file_path, target_table_path)

    assert_frame_equal(pl.read_delta(target_table_path), pl.read_parquet(stage_file_path))


def test_upsert_target_adds_new_date_and_keeps_unchanged_date(tmp_path):
    stage_file_path = tmp_path / "stage.parquet"
    target_table_path = (tmp_path / "weather").as_posix()

    target_records = [
        make_record_param(datetime.date(2026, 11, 28), 5.0, OLD_TIME, OLD_TIME),
    ]
    stage_records = [
        make_record_param(datetime.date(2026, 11, 28), 5.0, NEW_TIME, NEW_TIME),
        make_record_param(datetime.date(2026, 11, 29), 3.0, NEW_TIME, NEW_TIME),
    ]
    expected_records = [
        make_record_param(datetime.date(2026, 11, 28), 5.0, OLD_TIME, OLD_TIME),
        make_record_param(datetime.date(2026, 11, 29), 3.0, NEW_TIME, NEW_TIME),
    ]

    write_delta_records(target_records, target_table_path)
    write_records(stage_records, stage_file_path)

    upsert_target(stage_file_path, target_table_path)

    assert_frame_equal(
        pl.read_delta(target_table_path).sort("date"),
        pl.DataFrame(expected_records, schema=STAGE_SCHEMA),
    )


def test_upsert_target_changes_updated_at_if_temperature_is_changed(tmp_path):
    stage_file_path = tmp_path / "stage.parquet"
    target_table_path = (tmp_path / "weather").as_posix()

    target_records = [
        make_record_param(datetime.date(2026, 11, 29), 5.0, OLD_TIME, OLD_TIME),
    ]
    stage_records = [
        make_record_param(datetime.date(2026, 11, 29), 3.0, NEW_TIME, NEW_TIME),
    ]
    expected_records = [
        make_record_param(datetime.date(2026, 11, 29), 3.0, OLD_TIME, NEW_TIME),
    ]

    write_delta_records(target_records, target_table_path)
    write_records(stage_records, stage_file_path)

    upsert_target(stage_file_path, target_table_path)

    assert_frame_equal(
        pl.read_delta(target_table_path).sort("date"),
        pl.DataFrame(expected_records, schema=STAGE_SCHEMA),
    )


def no_sleep(seconds):
    """Replace time.sleep() so retry tests do not wait."""


def test_get_json_does_not_retry_client_error(monkeypatch):
    calls = []

    def fake_urlopen(url, timeout):
        calls.append(url)
        raise urllib.error.HTTPError(url, 400, "Bad Request", None, None)

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setattr(time, "sleep", no_sleep)

    with pytest.raises(urllib.error.HTTPError):
        get_json("http://test")

    assert len(calls) == 1


def test_get_json_returns_data_on_first_attempt(monkeypatch):
    calls = []

    def fake_urlopen(url, timeout):
        calls.append(url)
        return io.BytesIO(b'{"value": 1}')

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)

    result = get_json("http://test")

    assert len(calls) == 1
    assert result == {"value": 1}


def test_get_json_retries_server_error_and_returns_data(monkeypatch):
    calls = []

    def fake_urlopen(url, timeout):
        calls.append(url)
        if len(calls) == 1:
            raise urllib.error.HTTPError(url, 503, "Service Unavailable", None, None)
        return io.BytesIO(b'{"value": 1}')

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setattr(time, "sleep", no_sleep)

    result = get_json("http://test")

    assert len(calls) == 2
    assert result == {"value": 1}


def test_get_json_raises_after_max_attempts(monkeypatch):
    calls = []

    def fake_urlopen(url, timeout):
        calls.append(url)
        raise urllib.error.HTTPError(url, 503, "Service unvailable", None, None)

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setattr(time, "sleep", no_sleep)

    with pytest.raises(urllib.error.HTTPError):
        get_json("http://test")

    assert len(calls) == MAX_ATTEMPTS


def test_get_json_retries_many_requests_error_and_returns_data(monkeypatch):
    calls = []

    def fake_urlopen(url, timeout):
        calls.append(url)
        if len(calls) == 1:
            raise urllib.error.HTTPError(url, 429, "Too Many Requests", None, None)
        return io.BytesIO(b'{"value": 1}')

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setattr(time, "sleep", no_sleep)

    result = get_json("http://test")

    assert len(calls) == 2
    assert result == {"value": 1}


def test_get_json_raises_network_error_after_max_attempts(monkeypatch):
    calls = []

    def fake_urlopen(url, timeout):
        calls.append(url)
        raise urllib.error.URLError("no connection")

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setattr(time, "sleep", no_sleep)

    with pytest.raises(urllib.error.URLError):
        get_json("http://test")

    assert len(calls) == 3


def test_maintain_target_raises_deltaerror_missing_table(tmp_path):
    target_table_path = (tmp_path / "weather").as_posix()
    with pytest.raises(DeltaError):
        maintain_target(target_table_path)


def test_maintain_target_returns_compact_files(tmp_path):
    target_table_path = (tmp_path / "weather").as_posix()
    record_1 = [
        make_record_param(datetime.date(2026, 12, 30), 5.0, OLD_TIME, OLD_TIME),
    ]
    record_2 = [
        make_record_param(datetime.date(2026, 12, 31), -1.0, NEW_TIME, NEW_TIME),
    ]
    expected_records = [
        make_record_param(datetime.date(2026, 12, 30), 5.0, OLD_TIME, OLD_TIME),
        make_record_param(datetime.date(2026, 12, 31), -1.0, NEW_TIME, NEW_TIME),
    ]
    pl.DataFrame(record_1, schema=STAGE_SCHEMA).write_delta(target_table_path)
    pl.DataFrame(record_2, schema=STAGE_SCHEMA).write_delta(target_table_path, mode="append")
    maintain_target(target_table_path)

    assert len(DeltaTable(target_table_path).file_uris()) == 1
    assert_frame_equal(
        pl.read_delta(target_table_path).sort("date"),
        pl.DataFrame(expected_records, schema=STAGE_SCHEMA),
    )
