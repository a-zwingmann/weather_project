# ADR-0001: File names use underscores only, dates as YYYYMMDD

| | |
|---|---|
| **Status** | Accepted |
| **Date** | 2026-11-22 |
| **Phase** | Phase 1 – Extract |

## Context

The pipeline writes one file per run and layer, named after the loaded period. The first draft used ISO dates with hyphens, e.g. `weather_2026-11-01_2026-11-21.json`.

In daily work on other data platforms, file names containing hyphens have repeatedly caused failures when they were passed to scripts and tools without being enclosed in double quotes. To avoid this class of errors, a single naming rule is needed for all files in this project.

## Decision

File names only contain lowercase letters, digits and underscores.
Dates in file names are written as `YYYYMMDD` without separators.

Pattern for data files:

```
<entity>_<start date>_<end date>.<extension>
weather_20261101_20261121.json
weather_20261101_20261121.parquet
```

The rule applies to data files, Python modules, documentation and ADRs
(`adr_0001_file_naming_convention.md`).

Exceptions are only files whose names are fixed by tools, e.g. `pyproject.toml`, `uv.lock`, `.gitignore`, `README.md`,
`local.settings.json`.

## Alternatives considered

| Alternative | Why it was not chosen |
|---|---|
| ISO dates with hyphens (`2026-11-01`) | Slightly more readable, but hyphens have repeatedly caused failures when names were not quoted |
| camelCase (`getWeatherData.py`) | Not the Python convention: PEP 8 asks for lowercase module names with underscores |
| Hyphens as word separator (`weather-pipeline.py`) | Same quoting issue; hyphenated module names cannot be imported in Python |

## Consequences

**Positive**

- No quoting issues in shells, scripts and tools
- Names sort chronologically, because `YYYYMMDD` sorts like a number
- Consistent with PEP 8 for Python modules

**Negative / trade-offs**

- Dates without separators are slightly harder to read
- Some tools and templates suggest hyphenated names by default and have to   be renamed