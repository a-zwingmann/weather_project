# Architecture Decision Records

This folder documents the architecture decisions of the weather data pipeline.
Each ADR explains **why** a decision was made; the code shows **how**.

New ADRs are created from [adr_0000_template.md](adr_0000_template.md).

An ADR is written when a decision

- is hard to reverse,
- affects several parts of the system, or
- would later raise the question "why is it like this?" and the answer is
  not in the code.

Design details and business rules belong in the code and its docstrings.

## Overview

| No. | Decision | Status | Decided | Document |
|---|---|---|---|---|
| [0001](adr_0001_file_naming_convention.md) | File names use underscores only, dates as `YYYYMMDD` | Accepted | 2026-11-22 | ✓ |
| 0002 | One storage container per layer (`raw`, `stage`, `target`) to allow separate permissions | Accepted | 2026-11-29 | open |
| 0003 | Configuration via environment variables instead of config files | Accepted | 2026-11-29 | open |

## Open decisions

| Topic | Phase | Note |
|---|---|---|
| Transformation as Python loop or as polars expressions | 4 / 5 | Decide after building the polars variant in a branch and comparing it against the behaviour tests |
| Terraform or Bicep for infrastructure as code | 6 | – |
| Delta Lake in Microsoft Fabric as the final target | 7 | – |

## Status values

- **Proposed** – under discussion
- **Accepted** – in force
- **Superseded by ADR-XXXX** – replaced by a newer decision
- **Deprecated** – no longer relevant, without replacement