# Weather Data Pipeline
 
A self-built data project to learn modern data engineering and cloud technologies in practice.
The pipeline runs daily in Azure, is deployed automatically and its entire infrastructure is defined as code.
 
## Purpose
 
This project has two goals:
 
1. **Learning by doing** – gain hands-on experience with Python, cloud infrastructure and modern data platform concepts, without courses or certifications.
2. **A working showcase** – a real, documented project that demonstrates practical skills.
 
## What it does
 
Every day the pipeline fetches weather data for a set of locations from a public API, stores the original responses, transforms them into clean tables and builds up a growing history.
 
```
Open-Meteo API
     │
     ▼
 raw     JSON responses, unchanged
     │
     ▼
 stage   Parquet, typed and validated, with metadata
     │
     ▼
 target  Parquet, history with upsert (created_at / updated_at)
```
 
- Runs locally (folders) or in Azure (Data Lake Storage Gen2) – controlled by environment variables
- Incremental load based on a watermark plus a lookback window for late corrections
- Retries with exponential backoff for temporary API errors
 
## Architecture in Azure
 
| Component | Purpose |
|---|---|
| Azure Functions (Flex Consumption, Python 3.13) | Runs the pipeline daily via timer trigger |
| Data Lake Storage Gen2 | One container per layer: `raw`, `stage`, `target` |
| User-assigned managed identity | Access to storage and monitoring – no secrets, no keys |
| Application Insights | Logs, traces and exceptions |
| Log search alerts + action group | Notification when a run fails or doesn't happen at all |
 
## Tech stack
 
| Area | Tools |
|---|---|
| Language | Python 3.13 |
| Data processing | polars, Parquet |
| Storage access | fsspec / adlfs, azure-identity |
| Project management | uv |
| Quality | pytest, ruff |
| Cloud | Azure Functions, Data Lake Storage Gen2, Application Insights, Azure Monitor |
| CI/CD | Azure DevOps Pipelines (primary), GitHub Actions (alternative) |
| Infrastructure as code | Terraform (azurerm provider, remote state in Azure Storage) |
| Authentication | Managed identity at runtime, OIDC / workload identity federation in pipelines |
 
## CI/CD
 
**Application** (`azure-pipelines.yml`) – on every push to `main`:
 
1. **Test** – ruff and pytest
2. **Build** – package the function app including dependencies
3. **Deploy** – deploy to the Flex Consumption function app
 
A GitHub Actions workflow (`.github/workflows/deploy.yml`) does the same, started manually, as a comparison.
 
**Infrastructure** (`azure-pipelines-infra.yml`) – on changes in `infra/`:
 
1. **Plan** – `terraform plan`, saved as an artifact
2. **Approval** – manual review of the plan
3. **Apply** – applies exactly the reviewed plan
 
## Requirements
 
### Functional requirements
 
- Fetch daily weather data (e.g. maximum temperature) for multiple locations
- Store the original responses unchanged (raw data)
- Transform raw data into a clean, tabular structure with consistent data types
- Add metadata to every record (load timestamp, source)
- Load only new data on each run (incremental load)
- Build up a growing history over time
 
### Non-functional requirements
 
- **Robust:** errors are caught, temporary failures are retried
- **Traceable:** every run is logged
- **Idempotent:** running the pipeline twice produces the same result
- **Tested:** core logic is covered by automated tests
- **Secure:** credentials and secrets are never stored in code
- **Documented:** architecture decisions are recorded as ADRs
 
## Data source
 
[Open-Meteo Historical Weather API](https://open-meteo.com/) – free, no API key required, provides daily time series per location.
 
## Roadmap
 
| Phase | Goal | Environment |
|---|---|---|
| 1. Extract | Query the source and store responses as raw data | Local |
| 2. Transform | Convert raw data into clean tables with metadata | Local |
| 3. Harden | Error handling, retries, logging, incremental loads | Local |
| 4. Secure | Automated tests and version control | Local |
| 5. Move to the cloud | Storage and execution in Azure | Azure |
| 6. Automate | Scheduled runs, alerts, automated deployment, infrastructure as code | Azure |
| 7. Analytics layer | Delta tables and SQL access in Microsoft Fabric | Azure / Fabric |
| 8. Document | README and ADRs kept up to date | – |
 
## Status
 
- [x] Phase 1 – Extract
- [x] Phase 2 – Transform
- [x] Phase 3 – Harden
- [x] Phase 4 – Secure
- [x] Phase 5 – Move to the cloud
- [x] Phase 6 – Automate
- [ ] Phase 7 – Analytics layer
- [ ] Phase 8 – Document
 
## Repository structure
 
```
weather_pipeline.py          pipeline logic
function_app.py              Azure Functions entry point (timer trigger)
host.json                    Azure Functions host configuration
tests/                       pytest tests
infra/                       Terraform configuration
doc/adr/                     architecture decision records
doc/queries/                 KQL queries for monitoring
azure-pipelines.yml          CI/CD for the application
azure-pipelines-infra.yml    CI/CD for the infrastructure
.github/workflows/           GitHub Actions workflow
```
 
## Conventions
 
- All code, comments, log messages, documentation and commit messages are written in English
- Python naming follows snake_case
 
## Setup
 
### Prerequisites
 
- [uv](https://docs.astral.sh/uv/) (Python package and project manager)
 
Install on Windows:
 
```powershell
winget install --id=astral-sh.uv -e
```
 
### Install dependencies
 
```powershell
uv sync
```
 
This creates the virtual environment (`.venv`) and installs all dependencies
in the exact versions defined in `uv.lock`.
 
### Run locally
 
```powershell
uv run python weather_pipeline.py
```
 
Without environment variables, the pipeline writes to local folders.
To run against Azure Data Lake Storage, set `RAW_URL`, `STAGE_URL` and `TARGET_URL` (e.g. in a local `.env.azure` file, not committed) and sign in with `az login`:
 
```powershell
uv run --env-file .env.azure python weather_pipeline.py
```
 
### Tests and linting
 
```powershell
uv run pytest
uv run ruff check .
```
 
### Add a new dependency
 
```powershell
uv add <package_name>
```
 