# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Commands

Python 3.13, managed with `uv`.

```powershell
uv sync                                                    # install dependencies
uv run pytest                                              # all tests
uv run pytest tests/test_weather_pipeline.py::test_get_watermark_returns_max_date   # single test
uv run ruff check .                                        # lint (CI fails on findings)
uv run python weather_pipeline.py                          # run locally, writes to data/ and log/
uv run --env-file .env.azure python weather_pipeline.py    # run against the real data lake (needs `az login`)
uv run func start                                          # run the Function App locally (start Azurite first)
```

Pushing to `main` deploys: `azure-pipelines.yml` runs test, build and deploy of the function app. Changes under `infra/` trigger `azure-pipelines-infra.yml` (Terraform plan, manual approval, apply). The GitHub Actions workflow is a manually started alternative for the app deployment.

## Architecture

A daily incremental load from the Open-Meteo archive API through three layers. All logic is in `weather_pipeline.py`; `function_app.py` is only the Azure Functions timer trigger that calls `main()`.

1. The watermark is the max `date` in the target Delta table. The load period runs from watermark minus `LOOKBACK_DAYS` (to pick up late corrections) to yesterday, or from `INITIAL_START_DATE` on the first run.
2. **raw**: unchanged API response, `weather_<start>_<end>.json`
3. **stage**: typed records of this load, `weather_<start>_<end>.parquet`, matching `STAGE_SCHEMA` exactly (`validate_records` enforces this because polars silently drops or null-fills mismatched keys)
4. **target**: Delta table `weather`, merged on `date`. A row is only updated when its temperature changed; `created_at` is never overwritten. Reruns must stay idempotent.
5. `maintain_target` then runs optimize and vacuum on the Delta table.

The merge key is `date` alone, so the target supports only one location. Adding locations requires changing the merge predicate and the watermark logic.

**Storage abstraction:** the same code runs on local folders and on ADLS Gen2 (`abfss://`), chosen by `RAW_URL`, `STAGE_URL` and `TARGET_URL`. If unset, they default to `data/`, so a missing setting never writes to Azure; mixing local and Azure locations is rejected. Paths are therefore strings/URLs, not `Path` objects, and each library needs its own auth options: `fsspec_options`, `polars_options` and `delta_storage_options`.

**Fabric:** a lakehouse reads the target table through a shortcut as `dbo.weather`. The T-SQL views on top of it are in `fabric/`; no pipeline deploys them. Changing target columns can break these views.

**Infrastructure:** `infra/` is Terraform with remote state in Azure Storage. Azure access uses a user-assigned managed identity, with shared keys disabled. The infra pipeline deletes the `AzureWebJobsStorage` and `DEPLOYMENT_STORAGE_CONNECTION_STRING` app settings after apply to work around a provider bug; keep that step. The Fabric resources are created manually and are not in Terraform.

## Things that break easily

- Both app pipelines copy an explicit file list into the package (`cp function_app.py weather_pipeline.py host.json requirements.txt`). A new Python module must be added in `azure-pipelines.yml` and `.github/workflows/deploy.yml`.
- The alerts in `infra/alerts.tf` and the queries in `docs/queries/` filter on the function name `weather_pipeline_timer`. They also rely on failures being re-raised from `main()`, so don't swallow exceptions.
- `requirements.txt` is generated with `uv export --no-dev --no-hashes --no-emit-project --output-file requirements.txt`; don't edit it by hand.
- `check_azure.py` is a manual smoke test that writes to the real `raw` container.

## Conventions

- Code, comments, log messages, documentation and commit messages are in English.
- File names use only lowercase letters, digits and underscores (no hyphens), with dates as `YYYYMMDD`, unless a tool fixes the name (ADR-0001).
- Architecture decisions are recorded in `docs/adr/` (template: `adr_0000_template.md`). Write one when a decision is hard to reverse or affects several parts of the system; design details belong in code and docstrings.
- Tests use `tmp_path` with real local Parquet/Delta files, and monkeypatch `urllib.request.urlopen` and `time.sleep` for API calls.

## Code style

- Prefer readable code over compact code. Clever ideas are welcome if they make the code simpler, not just shorter.
- Use descriptive names, even where short forms are common: `as error`, not `as e`; `as file`, not `as f`.
- One function does one thing. Split a function when it needs comments to separate its steps.
- Avoid nested comprehensions and chained one-liners. Use named intermediate results.
- Transform data with polars expressions, not row-by-row loops.
- Add functions, not classes, unless state must be kept.
- Comments explain why, not what.
- Do not add a dependency or a new abstraction without asking.
- Follow the patterns in `weather_pipeline.py` before introducing new ones.
