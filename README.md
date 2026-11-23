# Weather Data Pipeline

A small, self-built data project to learn modern data engineering and cloud technologies in practice.

## Purpose

This project has two goals:

1. **Learning by doing** – gain hands-on experience with Python, cloud infrastructure and modern data platform concepts, without courses or certifications.
2. **A working showcase** – end up with a real, documented project that demonstrates practical skills.

## Requirements

The pipeline regularly fetches weather data for a set of locations from a public source, builds up a history and makes the data available for analysis.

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
| 5. Move to the cloud | Storage and execution in Azure, secrets in Key Vault | Azure |
| 6. Automate | Scheduled runs, automated deployment | Azure |
| 7. Analytics layer | Layered data model (raw → stage → target) | Azure / Fabric |
| 8. Document | README and ADRs kept up to date | – |

## Status

- [x] Phase 1 – Extract
- [ ] Phase 2 – Transform
- [ ] Phase 3 – Harden
- [ ] Phase 4 – Secure
- [ ] Phase 5 – Move to the cloud
- [ ] Phase 6 – Automate
- [ ] Phase 7 – Analytics layer
- [ ] Phase 8 – Document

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

### Run

```powershell
uv run python <script_name>.py
```

### Add a new dependency

```powershell
uv add <package_name>
```
