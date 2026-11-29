# pytest Cheat Sheet

Patterns and rules for writing tests with pytest, collected while testing the weather pipeline.

## Setup

```powershell
uv add --dev pytest
uv run pytest          # run all tests
uv run pytest -v       # show the name of every test
uv run pytest -k watermark   # only tests whose name contains "watermark"
```

`pyproject.toml` – so tests in `tests/` can import modules from the project root:

```toml
[tool.pytest.ini_options]
pythonpath = ["."]
```

Structure – pytest finds files and functions that start with `test_`:

```
project/
  my_module.py
  tests/
    test_my_module.py
```

Importing from the module only works without side effects if the module uses:

```python
if __name__ == "__main__":
    main()
```

You can import functions **and** constants: `from my_module import my_function, MY_CONSTANT`.

## Naming

Pattern: `test_<function>_<expected behaviour>_<condition>`

```python
test_get_watermark_returns_none_if_file_does_not_exist
test_calculate_load_period_raises_if_start_after_end
test_extract_temperatures_skips_day_if_temperature_is_none
```

- Use consistent verbs: `returns`, `raises`, `skips`, …
- The name is the first thing you see when a test fails – it must say what was expected.

## Structure of a test: Arrange – Act – Assert

```python
def test_function_returns_x_if_y():
    # Arrange: prepare the input
    record = make_record()
    record["value"] = 42

    # Act: call the function under test
    result = my_function(record)

    # Assert: check the result
    assert result == 42
```

## Assertions

```python
assert result == expected          # compare values (also dicts and lists, by content)
assert result is None              # check for None with "is", not "=="
assert len(result) == 2            # check the number of items
assert isinstance(value, datetime.date)
```

Several `assert` statements in one test are fine.

## Expecting an error

```python
import re
import pytest

with pytest.raises(ValueError):
    my_function(bad_input)

# also check the message (match is a regular expression)
with pytest.raises(ValueError, match="does not match format"):
    my_function(bad_input)

# fixed text with special characters like ( ) . * + ? [ → use re.escape
with pytest.raises(ValueError, match=re.escape("zip() argument 2 is longer")):
    my_function(bad_input)
```

Use `match` whenever several tests expect the **same error type** – otherwise they cannot tell the causes apart.

## Helper functions for test data

```python
def make_record():
    """Return a valid record."""
    return {"date": datetime.date(2026, 11, 1), "temperature": 7.4}


def test_function_raises_if_key_is_missing():
    record = make_record()       # fresh copy for every test
    del record["temperature"]    # change exactly one thing
    ...
```

- Always a **function**, never a shared variable: every test gets its own fresh data, so tests stay independent of each other and of their order.
- Start from a valid object and change exactly one thing per test.
- Take real data (e.g. a raw API response) as a template and shorten it.

## Temporary files: tmp_path

```python
def test_function_reads_file(tmp_path):
    file_path = tmp_path / "data.parquet"   # empty folder, unique per test
    ...
```

pytest passes a fresh, empty folder as `tmp_path` and cleans it up afterwards. Use it instead of invented paths.

## One test, several values: parametrize

```python
@pytest.mark.parametrize("key", ["latitude", "longitude", "daily"])
def test_function_raises_if_key_is_missing(key):
    response = make_api_response()
    del response[key]
    with pytest.raises(KeyError):
        my_function(response)
```

pytest runs the test once per value and reports each run separately.

## Expected values: write them down, don't calculate them

```python
# Bad – repeats the logic of the function; a wrong calculation stays green
assert result == today - datetime.timedelta(days=1)

# Good – an independent, fixed value
assert result == datetime.date(2026, 11, 30)
```

Fixed values also make test inputs easier to read (`watermark = datetime.date(2026, 12, 6)` instead of a calculation).

## Make functions testable: pass in what changes

If a function gets the current date/time or a configuration value itself, it is hard to test. Pass it in as a parameter instead:

```python
def calculate_load_period(watermark, today, lookback_days): ...

# in the code
calculate_load_period(watermark, datetime.date.today(), LOOKBACK_DAYS)

# in the test
calculate_load_period(datetime.date(2026, 12, 1), datetime.date(2026, 12, 10), 3)
```

Tests show you where a function depends on something it should receive as a parameter.

## Timestamps

Two calls to `datetime.now()` are never equal. Either:

- leave timestamps out of the comparison and check the other fields, or
- pass `now` in as a parameter and compare with a fixed value.

Fixed timestamps as constants at the top of the test file:

```python
OLD_TIME = datetime.datetime(2026, 11, 29, tzinfo=datetime.UTC)
NEW_TIME = datetime.datetime(2026, 11, 30, tzinfo=datetime.UTC)
```

Use `datetime.datetime` with `tzinfo` for timestamp columns, `datetime.date`
for date columns – they are different types.

## Test data must look like real data

Build test input exactly as the real code produces it. If the test input
already contains what the function is supposed to produce, the test stays
green even if the function is broken.

Example: stage records always have `created_at = NEW_TIME`. Restoring the old
`created_at` is the job of the upsert – so the stage test data must not
contain `OLD_TIME`.

## Several tables or files: build records, then write them

```python
def make_record_param(date, temperature, created_at, updated_at):
    return {"date": date, "temperature": temperature, ...}   # all columns!


def write_records(records, path):
    pl.DataFrame(records, schema=STAGE_SCHEMA).write_parquet(path)


def test_upsert_target_adds_new_date(tmp_path):
    stage_file_path = tmp_path / "stage.parquet"
    target_file_path = tmp_path / "target.parquet"

    target_records = [make_record_param(date_1, 5.0, OLD_TIME, OLD_TIME)]
    stage_records = [
        make_record_param(date_1, 5.0, NEW_TIME, NEW_TIME),
        make_record_param(date_2, 3.0, NEW_TIME, NEW_TIME),
    ]
    expected_records = [
        make_record_param(date_1, 5.0, OLD_TIME, OLD_TIME),
        make_record_param(date_2, 3.0, NEW_TIME, NEW_TIME),
    ]
    write_records(target_records, target_file_path)
    write_records(stage_records, stage_file_path)

    upsert_target(stage_file_path, target_file_path)

    assert_frame_equal(
        pl.read_parquet(target_file_path),
        pl.DataFrame(expected_records, schema=STAGE_SCHEMA),
    )
```

- The helper builds **one** record; the test decides how many go into a list.
- Write the expected result as a list in the test – not as a file.
- Helper functions bypass the real validation, so they must produce complete,
  correctly typed records.

## Comparing tables

```python
from polars.testing import assert_frame_equal

assert_frame_equal(actual_table, expected_table)
```

Checks columns, order, types and all values and shows exactly what differs.
`actual == expected` does **not** work for tables – it compares cell by cell
and returns a table, not `True` / `False`.

Big libraries usually ship test helpers in a `testing` submodule
(`polars.testing`, `pandas.testing`, `numpy.testing`) – look there first.

## Mocking: replacing functions with monkeypatch

`monkeypatch` is a fixture like `tmp_path`. It replaces something only for
the duration of one test.

```python
import io
import time
import urllib.error
import urllib.request


def no_sleep(seconds):
    pass


def test_get_json_retries_server_error_and_returns_data(monkeypatch):
    calls = []

    def fake_urlopen(url, timeout):          # same parameters as the original
        calls.append(url)                    # count the calls
        if len(calls) == 1:                  # react per call
            raise urllib.error.HTTPError(url, 503, "Service Unavailable", None, None)
        return io.BytesIO(b'{"value": 1}')  # fake response for json.load

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setattr(time, "sleep", no_sleep)   # no real waiting in tests

    result = get_json("http://test")

    assert result == {"value": 1}
    assert len(calls) == 2
```

Building blocks:

| Purpose | Code |
|---|---|
| Replace a function | `monkeypatch.setattr(module, "name", replacement)` |
| Fake a successful response | `return io.BytesIO(b'{"value": 1}')` |
| Fake a network error | `raise urllib.error.URLError("no connection")` |
| Fake an HTTP error | `raise urllib.error.HTTPError(url, 503, "Service Unavailable", None, None)` |
| Count calls | append to a list defined in the test |
| Different behaviour per call | `if len(calls) == 1: ...` |
| Skip waiting | replace `time.sleep` |

Rules:

- The fake must accept the **same parameters** as the original
  (e.g. `timeout`), otherwise Python raises a `TypeError`.
- Define the fake **inside** the test. It can then use the test's local
  variables (e.g. `calls`) – a so-called closure – and every test has its
  own fake and its own counter.
- Never test the external service itself, only how your code reacts to it.

## Which cases to test

For each function:

- **Normal case** – valid input gives the expected result
- **Boundary cases** – e.g. start date equals end date, empty input, empty file
- **Error cases** – missing keys, wrong formats, inconsistent data
- Everything the docstring promises (Returns, Raises)

Boundaries are where typical bugs hide (`>=` instead of `>`).

## What to test – and what not

Test:

- Business logic and rules (merge/upsert, validation, calculations)
- Decisions in the code (e.g. which errors are retried)

Do not test:

- Thin wrappers around libraries (polars, json, urllib are tested already)
- `main()` and glue code – at most one test for the whole flow

When a bug is found in your own logic: first write a test that reproduces it, then fix it.

## Behaviour tests vs. detail tests

- **Behaviour tests** check input → output ("this API response gives these records"). They survive refactoring.
- **Detail tests** depend on internal structure (e.g. a list of dicts). They must be rewritten when the implementation changes.

Before refactoring, make sure behaviour tests exist – they show whether the new version does the same.

## Check that a test can fail

A test that can never fail checks nothing. Once, deliberately break the condition (e.g. comment out the `del`) and make sure the test turns red.

## Test first or code first?

- **Test first** when the requirement is clear (rules, calculations, checks)
- **Code first** when exploring (new API, unknown data) – add tests once the behaviour is settled
- **Bugs: always test first**