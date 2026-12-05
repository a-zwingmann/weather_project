# ADR-0003: Configuration via environment variables instead of config files
 
| | |
|---|---|
| **Status** | Accepted |
| **Date** | 2026-11-29 |
| **Phase** | Phase 5 – Move to the cloud |
 
## Context
 
The pipeline has to run locally and as an Azure Function, with different storage locations for `raw`, `stage` and `target` (see ADR-0002).
 
In Azure Functions, App Settings are maintained once per Function App and passed to the code as environment variables.
 
## Decision
 
The pipeline reads its configuration from environment variables. There are no config files.
 
Without environment variables, the pipeline uses the local folders below `data/`. A missing setting never leads to writing into Azure.
 
For local runs against Azure, the variables are set from a local file that is not part of the repository.
 
## Alternatives considered
 
| Alternative | Why it was not chosen |
|---|---|
| JSON config files per environment | Known approach, but not the standard for Azure Functions. Using environment variables also adds a second approach to the known one |
 
## Consequences
 
**Positive**
 
- Follows the standard of the platform
- Settings are maintained once per Function App, not per server
- Local development and tests work without any setup
**Negative / trade-offs**
 
- Until infrastructure as code is introduced (Phase 6), the Azure settings are not versioned
- Environment variables are always text; values have to be converted and checked at startup 