# ADR-0002: One storage container per layer

| | |
|---|---|
| **Status** | Accepted |
| **Date** | 2026-11-29 |
| **Phase** | Phase 5 – Move to the cloud |

## Context

The pipeline stores its data in three layers: `raw`, `stage` and `target`. In Azure, the layers can either be separate containers or folders within a single container.

In real data platforms, the layers usually have different access rights – e.g. consumers may read `target`, but not `raw`.

## Decision

Each layer gets its own container in the storage account: `raw`, `stage` and `target`. Permissions are granted per container.

Locally, the layers are three folders below `data/`.

## Consequences

**Positive**

- Permissions can be granted per layer with standard Azure roles
- The structure matches typical real data platforms

**Negative / trade-offs**

- Three storage locations have to be configured instead of one
- Addresses are built differently locally (`data/raw/...`) and in Azure (container as part of the address)