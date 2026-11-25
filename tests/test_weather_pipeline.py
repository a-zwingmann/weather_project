import datetime

import pytest

from weather_pipeline import validate_records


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
