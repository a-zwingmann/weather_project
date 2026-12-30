# T-SQL vs. Spark SQL Cheat Sheet

The basics are the same: `SELECT`, `JOIN`, `GROUP BY`, CTEs, window functions work almost identically. The differences are in the details – and some of them return a **different result without an error**.

Where which dialect is used in Fabric:

| Place | Dialect |
|---|---|
| Lakehouse → SQL analytics endpoint | T-SQL (read-only on tables, views and functions allowed) |
| Notebook (`%%sql` cell or `spark.sql(...)`) | Spark SQL |

Same data, two dialects. If results differ, check the pitfalls first.

## Pitfalls – different result, no error

| | T-SQL | Spark SQL |
|---|---|---|
| **Case in string comparisons** | Usually ignored (collation `CI`) | **Case-sensitive**: `'Berlin' = 'berlin'` → `false`. Use `lower(a) = lower(b)` |
| **Integer division** | `5 / 2` = `2` | `5 / 2` = `2.5`. Integer division: `5 div 2` |
| **`ISNULL`** | `ISNULL(x, 0)` replaces NULL | `isnull(x)` **tests** for NULL → `true`/`false`. Replace: `coalesce(x, 0)` or `nvl(x, 0)` |
| **`DATEDIFF`** | `DATEDIFF(day, start, end)` | `datediff(end, start)` – **reversed order**, always days |

## Different syntax – error shows immediately

| | T-SQL | Spark SQL |
|---|---|---|
| First n rows | `SELECT TOP 10 ...` | `... LIMIT 10` |
| Identifiers with special characters | `[column name]` | `` `column name` `` |
| String concatenation | `'a' + 'b'` | `'a' \|\| 'b'` or `concat('a', 'b')` |
| Current time | `GETDATE()`, `SYSUTCDATETIME()` | `current_timestamp()` |
| Current date | `CAST(GETDATE() AS date)` | `current_date()` |
| Add days | `DATEADD(day, 1, d)` | `date_add(d, 1)` |
| Add months | `DATEADD(month, 1, d)` | `add_months(d, 1)` |
| Format date | `FORMAT(d, 'yyyy-MM')` | `date_format(d, 'yyyy-MM')` |
| Year / month | `YEAR(d)`, `MONTH(d)` | `year(d)`, `month(d)` (same) |
| Convert | `CAST(x AS INT)`, `CONVERT(...)` | `CAST(x AS INT)` – no `CONVERT` |
| String type | `NVARCHAR(n)`, `VARCHAR(n)` | `STRING` |
| Timestamp | `DATETIME2` | `TIMESTAMP` |
| Boolean | `BIT` (0/1) | `BOOLEAN` (`true`/`false`) |
| Update with join | `UPDATE t SET ... FROM t JOIN s ...` | `MERGE INTO` |
| Statement terminator | `;` (required for `MERGE`) | optional |

## Not available in Spark SQL

| T-SQL | Spark instead |
|---|---|
| `DECLARE @var`, `IF`, `WHILE` | Python / PySpark around the SQL |
| Stored procedures | Python functions, notebooks |
| Temp tables `#temp` | Temporary views: `CREATE OR REPLACE TEMP VIEW v AS SELECT ...` or `df.createOrReplaceTempView("v")` |
| `BEGIN TRAN ... COMMIT` over several statements | Each statement is atomic on its own – nothing more |
| Indexes | Not needed / not available. Delta: `OPTIMIZE` |
| Enforced primary / foreign keys | Not enforced. Delta supports `NOT NULL` and `CHECK` constraints |
| `OUTPUT` clause | `DESCRIBE HISTORY` on the Delta table |

## MERGE in comparison

### T-SQL

```sql
MERGE INTO dbo.temperature AS t
USING #new_data AS s
    ON  t.location = s.location
    AND t.date     = s.date
WHEN MATCHED AND s.temperature <> t.temperature THEN
    UPDATE SET
        t.temperature = s.temperature,
        t.updated_at  = s.updated_at
WHEN NOT MATCHED THEN
    INSERT (location, date, temperature, created_at, updated_at)
    VALUES (s.location, s.date, s.temperature, s.created_at, s.updated_at);
```

### Spark SQL (Delta)

```sql
MERGE INTO temperature AS t
USING new_data AS s
  ON  t.location = s.location
  AND t.date     = s.date
WHEN MATCHED AND s.temperature <> t.temperature THEN
  UPDATE SET
    t.temperature = s.temperature,
    t.updated_at  = s.updated_at
WHEN NOT MATCHED THEN
  INSERT *
```

Differences: `INSERT *` (all columns), no `;` required, no `OUTPUT`, source is usually a temp view.

### Why MERGE is fine in Delta

T-SQL `MERGE` has a bad reputation (historic bugs, race conditions without `HOLDLOCK`) – many write separate `UPDATE` and `INSERT`.

In Delta, `MERGE` is **the** standard way for upserts:
- Delta doesn't change single rows, it rewrites affected files
- Separate `UPDATE` + `INSERT` = two commits, twice the writing
- `MERGE` = one atomic commit – all or nothing

## Delta maintenance (Spark SQL)

| Command | What it does |
|---|---|
| `DESCRIBE HISTORY temperature` | All versions with operation, time, metrics (rows inserted, updated) |
| `SELECT * FROM temperature VERSION AS OF 3` | Time travel to version 3 |
| `SELECT * FROM temperature TIMESTAMP AS OF '2026-12-30'` | Time travel to a point in time |
| `OPTIMIZE temperature` | Combines many small files into fewer large ones |
| `VACUUM temperature` | Deletes files no longer referenced and older than the retention period (default 7 days). Time travel only works within that period afterwards |
| `DESCRIBE DETAIL temperature` | Location, number of files, size |

## Spark SQL vs. PySpark

Both compile to the same execution plan – neither is faster.

| | Spark SQL | PySpark |
|---|---|---|
| Readability | Immediately clear for SQL people | Needs Python |
| Dynamic logic (loops, parameters, conditions) | Awkward, often string building | Natural |
| Reuse | Views | Functions, modules |
| Testing | Harder | pytest |

Common practice: **Spark SQL for queries and transformations** (joins, aggregations, `MERGE`), **PySpark for everything around it** (parameters, loops, error handling, logging). In a Fabric notebook both work side by side, cell by cell.