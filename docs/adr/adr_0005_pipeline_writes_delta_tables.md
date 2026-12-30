# ADR-0005: The pipeline writes Delta tables

| | |
|---|---|
| **Status** | Accepted |
| **Date** | 2026-12-30 |
| **Phase** | Phase 7 – Analytics layer |

## Context

The data in the target layer is to be queried in Microsoft Fabric. Fabric recognizes tables only in Delta format, the target layer currently holds plain Parquet.

The Fabric capacity (F2) is paid per hour and is paused when not in use.

## Decision

The pipeline writes the target layer as a Delta table into the data lake. Fabric reads it via a shortcut.

## Alternatives considered

| Alternative | Why it was not chosen |
|---|---|
| Convert Parquet to Delta in Fabric (notebook) | Fabric would hold a copy that is only current after each notebook run, and the capacity would have to be started every day for it. |

## Consequences

**Positive**

- The data can also be read without Fabric / OneLake
- New data is available in Fabric immediately
- All transformation code stays in one place

**Negative / trade-offs**

- The pipeline has to be adapted to Delta

**Follow-up**

- Adapt the pipeline (target layer as Delta, upsert via merge, clean up old files)
- Shortcut under *Tables* in the lakehouse
- Remove the notebook-created table `temperature`

## References

- `fabric_setup.md`