import datetime
import re

import polars as pl
import pytest

from weather_pipeline import (
    INITIAL_START_DATE,
    calculate_load_period,
    extract_temperatures,
    get_watermark,
    validate_records,
)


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


def test_get_watermark_returns_none_if_file_does_not_exist(tmp_path):
    file_path = tmp_path / "weather.parquet"
    assert get_watermark(file_path) is None


def test_get_watermark_returns_max_date(tmp_path):
    file_path = tmp_path / "data.parquet"
    test_table = pl.DataFrame(
        {
            "date": [
                datetime.date(2026, 1, 1),
                datetime.date(2026, 5, 15),
                datetime.date(2026, 3, 10),
            ],
        }
    )
    test_table.write_parquet(file_path)

    assert get_watermark(file_path) == datetime.date(2026, 5, 15)


def test_get_watermark_returns_none_if_file_is_empty(tmp_path):
    file_path = tmp_path / "data.parquet"
    test_table = pl.DataFrame({"date": []}, schema={"date": pl.Date})
    test_table.write_parquet(file_path)

    assert get_watermark(file_path) is None


def test_get_watermark_raises_if_date_column_is_missing(tmp_path):
    file_path = tmp_path / "data.parquet"
    test_table = pl.DataFrame(
        {
            "day": [
                datetime.date(2026, 1, 1),
                datetime.date(2026, 5, 15),
                datetime.date(2026, 3, 10),
            ],
        }
    )
    test_table.write_parquet(file_path)

    with pytest.raises(pl.exceptions.ColumnNotFoundError):
        get_watermark(file_path)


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
    with pytest.raises(
        ValueError, match="start_date 2026-12-03 is after end_date 2026-11-30"
    ):
        calculate_load_period(watermark, today, lookback_days)


def make_api_response():
    """Return a valid response that matches API-Response."""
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
    with pytest.raises(KeyError):
        extract_temperatures(response)


@pytest.mark.parametrize("key", ["latitude", "longitude", "daily"])
def test_extract_temperatures_raises_if_top_level_key_is_missing(key):
    response = make_api_response()
    del response[key]
    with pytest.raises(KeyError):
        extract_temperatures(response)


def test_extract_temperatures_raises_if_different_lengths():
    response = make_api_response()
    del response["daily"]["time"][0]
    with pytest.raises(
        ValueError, match=re.escape("zip() argument 2 is longer than argument 1")
    ):
        extract_temperatures(response)


def test_extract_temperatures_raises_if_wrong_date_format():
    response = make_api_response()
    response["daily"]["time"][0] = "2026-24-11"
    with pytest.raises(ValueError, match="does not match format"):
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
