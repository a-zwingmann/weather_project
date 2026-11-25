import polars as pl

a = pl.DataFrame({"date": [1, 2, 3], "temp": [5.0, 6.0, 7.0]})
b = pl.DataFrame({"date": [3, 4], "temp": [7.5, 8.0]})

a.select("date")
a.select("date", pl.col("temp").alias("old_temp"))  # alias = AS

a.join(b, on="date", how="left")

a.with_columns((pl.col("temp") * 2).alias("double"))  # neue Spalte
a.with_columns((pl.col("temp") + 1).alias("temp"))  # bestehende überschreiben

c = a.join(b, on="date", how="left")
print(c)
d = c.with_columns(pl.coalesce("temp_right", "temp"))
print(d.select("date", "temp_right"))
print(d.filter(pl.col("temp_right") > 5))

pl.when(pl.col("temp") > 6).then(pl.lit("warm")).otherwise(pl.lit("kalt"))

a.drop("temp")

e = pl.concat([a, b])
pl.concat([a, b]).unique(subset="date", keep="last")

print(
    e.group_by("date")
    .agg(
        pl.len().alias("count"),
        pl.col("temp").max().alias("max_temp"),
        pl.col("temp").mean().alias("avg_temp"),
    )
    .sort("date")
)

print(a)
print(a.item(0, 1))
print(a.with_columns(pl.lit("active").alias("status")))
print(a.height)
print(a.schema)

a.sort("date")
