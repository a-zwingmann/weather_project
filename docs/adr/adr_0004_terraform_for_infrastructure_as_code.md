# ADR-0004: Terraform for infrastructure as code

| | |
|---|---|
| **Status** | Accepted |
| **Date** | 2026-12-19 |
| **Phase** | Phase 6 – Automate |

## Context

The Azure resources of the pipeline were created manually in the portal. To make the infrastructure reproducible and deployable via pipeline, it has to be described as code.

This is a personal learning project. The choice of tool is also driven by what is most useful to learn beyond this project.

## Decision

The infrastructure is managed with Terraform.

## Alternatives considered

| Alternative | Why it was not chosen |
|---|---|
| Bicep | Limited to Azure. Terraform is used more widely, also outside Azure, which makes it the more valuable skill. In a long-term, Azure-only company project, Bicep would have been the choice from the start. |

## Consequences

**Positive**

- One tool that is also usable for other platforms
- Skill that is transferable beyond Azure

**Negative / trade-offs**

- Additional state storage has to be operated
- New Azure features and fixes depend on the Terraform provider

**Follow-up**

- Bicep is learned in parallel in a separate repository (`learn_bicep`) for comparison

## References

- `infra/` – Terraform configuration
- `learn_bicep` repository