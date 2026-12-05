# pandas Variant

A parallel implementation of the pipeline with pandas instead of polars.
Purpose: learning pandas. The polars implementation stays the main version.

## Setup

```powershell
git switch -c pandas-variant
uv add pandas pyarrow
```

pandas needs `pyarrow` to read and write Parquet; polars has this built in.

## Order of work

1. `extract_temperatures` – returns a list of dicts, so the existing tests
   apply unchanged
2. `get_watermark`
3. `upsert_target` – the most demanding part

After each step: `uv run pytest`. The tests show where pandas behaves
differently.

## Pitfalls

### 1. Dates

pandas has no pure date type. `pd.to_datetime()` returns a timestamp with
time 00:00 (`datetime64[ns]`).

```python
pd.to_datetime(df["time"])            # timestamp, not a date
pd.to_datetime(df["time"]).dt.date    # Python date objects, column type "object"
```

The tests expect `datetime.date`, and the target written by polars has a
real date column.

### 2. Returning records

```python
df.to_dict(orient="records")   # equivalent of polars .to_dicts()
```

Timestamps come out as `pd.Timestamp`, not `datetime.datetime`.

### 3. Missing values

- `None` in a number column becomes `NaN`
- Filter with `df["temperature"].notna()`
- `NaN == NaN` is `False` – in the upsert, a day without temperature would
  always count as "changed"

### 4. Errors – different ones, and sometimes none

| Case | pandas |
|---|---|
| Missing column | `KeyError` |
| Lists of different lengths | `ValueError` when creating the DataFrame |
| Invalid date | `ValueError` from `pd.to_datetime` |
| Text and numbers mixed | **No error** – the column gets type "object" |

The mixed-types case has to be checked explicitly, otherwise the test
`mixed_types` fails. Thanks to `InvalidApiResponseError`, only the
translation inside the function changes – the tests stay the same.

### 5. No schema on creation

There is no equivalent of `schema=STAGE_SCHEMA` that fails on wrong types.
Types are set afterwards:

```python
df = df.astype({"temperature": "float64", "source": "string"})
```

### 6. Index

Every DataFrame has a row index.

```python
pd.concat([existing, new], ignore_index=True)
df.drop_duplicates(subset="date", keep="last").sort_values("date").reset_index(drop=True)
```

Without `ignore_index` / `reset_index`, comparisons of tables fail.

### 7. Changes to the original

```python
df["double"] = df["temperature"] * 2          # changes df itself
df = df.assign(double=df["temperature"] * 2)  # returns a new table, like polars
```

Prefer `.assign()`, especially in chains.

### 8. Watermark on an empty file

`.max()` on an empty column returns `NaT` (Not a Time), not `None`. The test
expects `None`:

```python
max_date = df["date"].max()
return None if pd.isna(max_date) else max_date
```

### 9. Timestamp precision

pandas stores timestamps in nanoseconds, polars in microseconds. Mixing a
pandas stage file with a polars target can lead to type conflicts.

## Building blocks for the upsert

| Purpose | polars | pandas |
|---|---|---|
| Read only one column | `pl.scan_parquet(path).select("date")` | `pd.read_parquet(path, columns=["date"])` |
| `LEFT JOIN` | `.join(..., how="left")` | `.merge(..., how="left")` |
| `COALESCE` | `pl.coalesce(a, b)` | `df[a].fillna(df[b])` |
| `CASE WHEN` | `pl.when(...).then(...).otherwise(...)` | `np.where(cond, a, b)` |
| `UNION ALL` | `pl.concat([a, b])` | `pd.concat([a, b], ignore_index=True)` |
| Remove duplicates | `.unique(subset="date", keep="last")` | `.drop_duplicates(subset="date", keep="last")` |
| Compare tables in tests | `polars.testing.assert_frame_equal` | `pandas.testing.assert_frame_equal` |

`np.where` needs `import numpy as np` (installed together with pandas).

## Most likely stumbling blocks

1. Dates (pitfall 1)
2. `NaN` instead of `None` (pitfall 3)
3. Mixed types without error (pitfall 4)
