# import polars as pl

# credential = pl.CredentialProviderAzure()
# path = "abfss://stage@stweatherdevgwc.dfs.core.windows.net/smoke_test.parquet"

# pl.DataFrame({"value": [1, 2, 3]}).write_parquet(path, credential_provider=credential)
# print(pl.read_parquet(path, credential_provider=credential))

import json

import fsspec

for url in [
    "C:/dev/fsspec_test/test.json",
    "abfss://raw@stweatherdevgwc.dfs.core.windows.net/test.json",
]:
    options = {"anon": False} if url.startswith("abfss://") else {}
    fs, path = fsspec.url_to_fs(url, **options)

    fs.makedirs(fs._parent(path), exist_ok=True)
    with fs.open(path, "w") as file:
        json.dump({"value": 1}, file)

    print(url, fs.exists(path))
