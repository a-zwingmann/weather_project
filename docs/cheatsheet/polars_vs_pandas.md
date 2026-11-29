# polars vs. pandas Cheat Sheet

Side-by-side syntax for the operations used in the weather pipeline, plus the
features that exist only in one of the two libraries.

```python
import polars as pl
import pandas as pd
import numpy as np  # pandas often needs numpy for conditions
```

## Mindset in one sentence each

- **polars:** SQL-like. You describe *what* you want with expressions
  (`select`, `filter`, `join`, `group_by`); every operation returns a new table.
- **pandas:** Index-based. You work with rows/columns via an index and often
  change the table in place.

## Creating tables

| Task | polars | pandas |
|---|---|---|
| From list of dicts | `pl.DataFrame(records)` | `pd.DataFrame(records)` |
| With fixed types | `pl.DataFrame(records, schema=SCHEMA)` | `pd.DataFrame(records).astype({...})` |
| Empty with types | `pl.DataFrame({"date": []}, schema={"date": pl.Date})` | `pd.DataFrame({"date": pd.Series(dtype="datetime64[ns]")})` |
| Show types | `df.schema` | `df.dtypes` |
| Number of rows | `df.height` or `len(df)` | `len(df)` |

## Reading and writing files

| Task | polars | pandas |
|---|---|---|
| Read Parquet | `pl.read_parquet(path)` | `pd.read_parquet(path)` |
| Read Parquet lazily | `pl.scan_parquet(path)` | – (no lazy mode) |
| Write Parquet | `df.write_parquet(path)` | `df.to_parquet(path)` |
| Read CSV | `pl.read_csv(path, separator=";")` | `pd.read_csv(path, sep=";")` |
| Write CSV | `df.write_csv(path, separator=";")` | `df.to_csv(path, sep=";", index=False)` |
| Delta table | `pl.read_delta(path)`, `df.write_delta(path)` (needs `deltalake`) | – (only via other packages) |

Note `index=False` in pandas – otherwise the index is written as an extra column.

## Selecting and changing columns

| Task | polars | pandas |
|---|---|---|
| Select columns | `df.select("date", "temp")` | `df[["date", "temp"]]` |
| Rename | `pl.col("temp").alias("old_temp")` | `df.rename(columns={"temp": "old_temp"})` |
| Add / overwrite column | `df.with_columns((pl.col("temp") * 2).alias("double"))` | `df.assign(double=df["temp"] * 2)` or `df["double"] = df["temp"] * 2` |
| Fixed value | `pl.lit("open-meteo").alias("source")` | `df["source"] = "open-meteo"` |
| Drop columns | `df.drop("temp")` | `df.drop(columns=["temp"])` |

`df["double"] = ...` in pandas **changes the original table** – polars never does.

## Filtering, sorting, removing duplicates

| Task | polars | pandas |
|---|---|---|
| Filter rows (`WHERE`) | `df.filter(pl.col("temp") > 6)` | `df[df["temp"] > 6]` or `df.query("temp > 6")` |
| Not null | `pl.col("temp").is_not_null()` | `df["temp"].notna()` |
| Sort (`ORDER BY`) | `df.sort("date")` | `df.sort_values("date")` |
| Remove duplicates | `df.unique(subset="date", keep="last")` | `df.drop_duplicates(subset="date", keep="last")` |

## Combining tables

| Task | polars | pandas |
|---|---|---|
| `LEFT JOIN` | `new.join(old, on="date", how="left")` | `new.merge(old, on="date", how="left")` |
| `UNION ALL` | `pl.concat([a, b])` | `pd.concat([a, b], ignore_index=True)` |

Duplicate column names after a join: polars adds `_right`, pandas adds `_x` / `_y`.

## Conditions and null handling

| Task | polars | pandas |
|---|---|---|
| `COALESCE(a, b)` | `pl.coalesce("a", "b")` | `df["a"].fillna(df["b"])` or `df["a"].combine_first(df["b"])` |
| `CASE WHEN … THEN … ELSE` | `pl.when(cond).then(x).otherwise(y)` | `np.where(cond, x, y)` |
| Missing value | `null` (one concept for all types) | `NaN`, `None`, `NaT`, `pd.NA` (depends on type) |

## Aggregating

| Task | polars | pandas |
|---|---|---|
| `GROUP BY` | `df.group_by("date").agg(pl.len().alias("count"), pl.col("temp").max())` | `df.groupby("date").agg(count=("temp", "size"), max_temp=("temp", "max"))` |
| Keep group order | `group_by("date", maintain_order=True)` | sorted by default |
| Single value (e.g. watermark) | `df.select(pl.col("date").max()).item()` or `df["date"].max()` | `df["date"].max()` |

## Converting between the two

```python
pandas_df = polars_df.to_pandas()  # needs pyarrow
polars_df = pl.from_pandas(pandas_df)
```

---

## Only in polars

- **Expressions** (`pl.col`, `pl.when`, `pl.lit`): reusable building blocks,
  very close to SQL thinking.
- **Lazy mode** (`scan_parquet` … `.collect()`): polars plans the whole query
  first and only reads what is needed (columns, rows). Used for the watermark.
- **Strict, explicit schema**: types are enforced; a real `Date` type
  without time.
- **Immutability**: every operation returns a new table – no hidden changes.
- **Speed**: written in Rust, uses all CPU cores by default.
- **Native Delta Lake support** via `read_delta` / `write_delta` – relevant
  for Phase 7.

## Only in pandas

- **Index**: every table has a row index (`set_index`, `reset_index`,
  `loc`, `iloc`). Powerful for time series, confusing for SQL people.
- **In-place changes** (`df["x"] = …`): convenient, but a common source of
  bugs.
- **Time series helpers** like `resample("W")` (e.g. weekly averages from daily
  values).
- **Built-in plotting**: `df.plot()` draws a chart directly.
- **Ecosystem**: most libraries for charts, statistics and machine learning
  expect pandas tables.
- **Spread**: by far the most tutorials, answers and existing code – and the
  name that appears in most job ads.

## Pitfalls when coming from polars

- pandas has **no pure date type** – dates become `datetime64` (with time) or
  plain Python objects.
- A missing value in an integer column silently turns it into a float column
  (`NaN` is a float).
- Forgetting `index=False` when writing CSV adds an unwanted column.
- `df[...] = ...` on a filtered table may not change what you expect –
  work with `.loc` or `.assign` instead.

## Rule of thumb

Build with **polars**. Be able to **read pandas**, because it appears in
existing code, notebooks and interviews.
