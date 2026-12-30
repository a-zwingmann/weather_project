# Where Delta Is Written – Notes

Question in Phase 7: the target layer holds plain Parquet, but Fabric recognizes only Delta tables. Who converts the data to Delta – Fabric or the pipeline?

Decision: **Variant B** – see ADR-0005.

## The two variants

### Variant A – Fabric converts (notebook)

```
Function ──► target (Parquet, data lake)
                 │ shortcut under Files
                 ▼
          Fabric notebook (Spark) ──► Delta table in the lakehouse (OneLake)
```

```python
df = spark.read.parquet("Files/target")
df.write.mode("overwrite").format("delta").saveAsTable("temperature")
```

- The pipeline stays unchanged
- Fabric holds a **copy** of the data in OneLake
- The table is only current after each notebook run → the notebook has to be scheduled after the function
- Every run needs the capacity running (Spark)

### Variant B – the pipeline writes Delta

```
Function ──► target (Delta, data lake)
                 │ shortcut under Tables
                 ▼
          Fabric lakehouse table (no copy)
```

```python
new_df.write_delta(
    target_url,
    mode="merge",
    delta_merge_options={...},
).when_matched_update(...).when_not_matched_insert_all().execute()
```

- Delta is written where the transformation already happens (Azure Function, polars + `deltalake`)
- **One copy** of the data – Fabric reads it via shortcut
- New data is visible in Fabric immediately
- Capacity only needed for querying, not for loading
- Readable without Fabric by any Delta-capable engine (polars, Spark, Databricks, …)
- Upsert via `MERGE` replaces the own join/`coalesce` logic

### Comparison

| | A: Fabric converts | B: Pipeline writes Delta |
|---|---|---|
| Where Delta lives | Lakehouse (OneLake) | Own data lake (`target`) |
| Freshness in Fabric | After each notebook run | Immediately |
| Extra scheduling | Notebook after the function | None |
| Capacity needed | Every run (Spark) | Only for querying |
| Upsert | Rebuild in Spark | `MERGE` in the pipeline |
| Pipeline changes | None | Target as Delta, `deltalake` dependency, `VACUUM` / `OPTIMIZE` |
| Readable without Fabric | No | Yes |
| Copies of the data | Two (Parquet + Delta in OneLake) | One |

## Why B in this project

- Data readable without Fabric / OneLake
- Immediately available in Fabric
- All transformation code in one place
- No need to start the paid F2 capacity every day just for loading

## The two schools of thought

### Fabric-centric (tends to variant A)

Fabric is **the** data platform of the company.

- Microsoft recommends building the layers (bronze → silver → gold, *medallion architecture*) in OneLake
- Transformation inside Fabric: notebooks, pipelines, dataflows
- Advantages: everything in one place – one permission model, lineage, monitoring, one tool for all teams
- Disadvantages: data and logic are bound to Fabric, capacity needed for every load

Typical for: companies that standardize on Fabric, many teams, central governance.

### Open format in your own lake (tends to variant B)

The data lives as an **open table format (Delta or Iceberg) in your own storage**.

- Any engine reads it there: Fabric via shortcuts, Databricks, Spark, polars, …
- Idea: **the data doesn't belong to the tool**. Tools can be changed or combined without moving data
- Microsoft explicitly supports this – shortcuts exist so that data isn't copied
- Advantages: no lock-in, one copy, transformation wherever the compute already runs
- Disadvantages: governance spread over several tools, maintenance (`OPTIMIZE`, `VACUUM`) is your own job

Typical for: mixed tool landscapes, existing pipelines outside Fabric, cost-sensitive setups.

## The general principle

Both schools agree on three points:

1. **Open table format** – Delta (or Iceberg), not proprietary storage
2. **One copy of the data** – read it where it is (shortcuts), don't duplicate it
3. **Transform where the compute already runs** – don't start a second engine just to convert

In this project the compute runs in the Azure Function, Fabric only reads → variant B.
In a company that runs everything in Fabric, the same principle points to variant A, because there Fabric *is* where the compute runs.

## Next steps (variant B)

- Adapt the pipeline: target layer as Delta, upsert via `MERGE`
- Adapt tests
- Maintenance: `VACUUM` (and `OPTIMIZE`) regularly
- Lakehouse: shortcut under *Tables* to the Delta folder
- Remove the notebook table `temperature` from the experiment