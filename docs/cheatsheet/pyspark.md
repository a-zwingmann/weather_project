# PySpark Cheat Sheet

Compared with polars, which I already know.

## Core concepts

### 1. Everything is lazy

| Kind | Examples | What happens |
|---|---|---|
| **Transformation** | `select`, `filter`, `withColumn`, `join`, `groupBy`, `orderBy` | Only recorded – nothing is computed |
| **Action** | `show`, `count`, `collect`, `toPandas`, `write`, `saveAsTable` | Spark computes everything now |

- polars: eager (`pl.read_parquet`) **or** lazy (`pl.scan_parquet`)
- Spark: **always** lazy
- Consequence: an error in a transformation often shows up only at the action, not in the line where it is

### 2. Distributed: driver and executors

- **Driver**: controls the job (your notebook)
- **Executors**: do the computing, in parallel
- `collect()` and `toPandas()` bring **all** data to the driver → classic way to crash a job with large data
- To look at data: `show()`, `limit(n)`, `display(df)` (Fabric)

### 3. Built-in functions instead of own Python functions

```python
from pyspark.sql import functions as F
```

- Almost everything is there: dates, strings, conditions, aggregations
- Own Python functions (UDFs) work, but are **much slower** – every row travels between the Spark engine and Python
- Same principle as in polars: `pl.when` instead of `map_elements`

## polars → PySpark

| | polars | PySpark |
|---|---|---|
| Read Parquet | `pl.read_parquet(path)` | `spark.read.parquet(path)` |
| Read Delta | `pl.read_delta(path)` | `spark.read.format("delta").load(path)` or `spark.table("name")` |
| Column | `pl.col("x")` | `F.col("x")` |
| Literal | `pl.lit(1)` | `F.lit(1)` |
| Select | `select(...)` | `select(...)` |
| Add / change column | `with_columns(...)` | `withColumn("name", expr)` (one) or `withColumns({...})` (several) |
| Rename | `rename({"a": "b"})` | `withColumnRenamed("a", "b")` |
| Filter | `filter(...)` | `filter(...)` or `where(...)` |
| Condition | `pl.when(...).then(...).otherwise(...)` | `F.when(cond, value).otherwise(value)` |
| NULL replace | `pl.coalesce(...)`, `fill_null` | `F.coalesce(...)`, `fillna` |
| Group | `group_by(...).agg(...)` | `groupBy(...).agg(...)` |
| Sort | `sort(...)` | `orderBy(...)` |
| Join | `join(other, on=..., how=...)` | `join(other, on=..., how=...)` |
| Distinct | `unique()` | `distinct()` / `dropDuplicates([...])` |
| Look at it | `print(df)` | `df.show()` |
| Schema | `df.schema` | `df.printSchema()` |
| Naming | snake_case | camelCase |

Logical operators in both: `&` (and), `|` (or), `~` (not) – with parentheses around each condition.

## Examples

```python
from pyspark.sql import functions as F

df = spark.read.parquet("Files/target")

monthly = (
    df.withColumn("month", F.date_format("date", "yyyy-MM"))
    .groupBy("location", "month")
    .agg(
        F.avg("temperature").alias("avg_temperature"),
        F.max("temperature").alias("max_temperature"),
    )
    .orderBy("location", "month")
)

monthly.show()
```

Write as Delta table:

```python
df.write.mode("overwrite").format("delta").saveAsTable("temperature")
```

| Mode | Effect |
|---|---|
| `overwrite` | Replace the table (new version, old files stay until `VACUUM`) |
| `append` | Add rows |
| `error` / `errorifexists` | Fail if the table exists (default) |

## SQL from Python

```python
df.createOrReplaceTempView("new_data")  # DataFrame → temp view
result = spark.sql("SELECT * FROM new_data WHERE temperature > 30")
```

In a Fabric notebook also as a cell with `%%sql`.

## MERGE (upsert)

### PySpark

```python
from delta.tables import DeltaTable

target = DeltaTable.forName(spark, "temperature")

(
    target.alias("t")
    .merge(new_df.alias("s"), "t.location = s.location AND t.date = s.date")
    .whenMatchedUpdate(
        condition="s.temperature <> t.temperature",
        set={"temperature": "s.temperature", "updated_at": "s.updated_at"},
    )
    .whenNotMatchedInsertAll()
    .execute()
)
```

### polars (deltalake) – for comparison

```python
(
    new_df.write_delta(
        "data/target_delta",
        mode="merge",
        delta_merge_options={
            "predicate": "s.location = t.location AND s.date = t.date",
            "source_alias": "s",
            "target_alias": "t",
        },
    )
    .when_matched_update(
        updates={"temperature": "s.temperature", "updated_at": "s.updated_at"},
        predicate="s.temperature != t.temperature",
    )
    .when_not_matched_insert_all()
    .execute()
)
```

- Same structure, PySpark in camelCase, polars in snake_case
- Conditions and values are **strings** in both – they are executed by the engine (Spark / Rust), not by Python
- Values in `updates` / `set` must be expressions as text (`"s.updated_at"`), not Python values

## Things to know

| Topic | Note |
|---|---|
| Session start | A Spark session takes 1–2 minutes in Fabric and uses capacity |
| Small data | Spark is oversized – polars is done before Spark has started. Spark pays off when data doesn't fit on one machine |
| Shuffle | `join` and `groupBy` move data between executors – the most common reason for slow jobs |
| Small files | Every write creates files; many small files slow Delta down → `OPTIMIZE` |
| Old files | `overwrite` and `MERGE` leave old files for time travel → `VACUUM` |
| Schema | `inferSchema` reads data to guess types – for reliable pipelines define the schema explicitly |
| `spark` | In Fabric notebooks the Spark session already exists as `spark` |