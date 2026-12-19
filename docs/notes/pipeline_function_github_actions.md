# GitHub Actions Deployment Pipeline – Notes

Alternative to the Azure DevOps pipeline (`azure-pipelines.yml`).
Azure DevOps stays the primary pipeline; the GitHub Actions workflow is started manually only (`workflow_dispatch`) to avoid double deployments.

## Overview

```
manual start (Run workflow)
  └─ test    → ruff + pytest
      └─ build   → requirements.txt, .python_packages, function_app.zip → artifact
          └─ deploy  → OIDC login → deploy zip to func-weather-dev-gwc
```

## Setup

### Azure

| What | Value |
|---|---|
| Identity | User-assigned managed identity `id-weather-github-dev-gwc` in `rg-weather-dev-gwc` |
| Why a separate identity | `id-weather-dev-gwc` is the runtime identity of the Function App – no deployment rights there |
| Role | Contributor, scope `rg-weather-dev-gwc` (same as the Azure DevOps service connection) |
| Federated credential | Scenario "GitHub Actions deploying Azure resources", entity type **Environment**, name `dev` |
| Audience | `api://AzureADTokenExchange` (default, do not change) |

Organization ID and repository ID (not shown in the GitHub UI):

```powershell
gh api repos/<user>/<repo> --jq '.id, .owner.id'
```

- `.id` → repository ID
- `.owner.id` → organization ID (for a personal account this is the user ID)
- Azure uses IDs because names can change and be reused by someone else

### GitHub

- Environment `dev` (Settings → Environments)
- Deployment branches and tags: only `main`
- Environment variables (not secrets – IDs, no passwords):
  - `AZURE_CLIENT_ID` (client ID of the identity)
  - `AZURE_TENANT_ID`
  - `AZURE_SUBSCRIPTION_ID`
- Variables are not masked in logs – fine for IDs, never use them for real secrets

## Workflow

File: `.github/workflows/deploy.yml` (the folder path is fixed, the file name is free)

```yaml
name: Deploy function app

on:
  workflow_dispatch:

permissions:
  contents: read

env:
  PYTHON_VERSION: "3.13"
  FUNCTION_APP_NAME: func-weather-dev-gwc

jobs:
  test:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: ${{ env.PYTHON_VERSION }}
      - run: pip install uv
      - run: uv sync --frozen
      - run: uv run ruff check .
      - run: uv run pytest

  build:
    needs: test
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: ${{ env.PYTHON_VERSION }}
      - run: pip install uv
      - name: Package app
        run: |
          uv export --no-dev --no-hashes --no-emit-project --output-file requirements.txt
          mkdir app
          cp function_app.py weather_pipeline.py host.json requirements.txt app/
          pip install --target="app/.python_packages/lib/site-packages" -r requirements.txt
          cd app && zip -r ../function_app.zip .
      - uses: actions/upload-artifact@v4
        with:
          name: function_app
          path: function_app.zip

  deploy:
    needs: build
    runs-on: ubuntu-latest
    environment: dev
    permissions:
      id-token: write
      contents: read
    steps:
      - uses: actions/download-artifact@v4
        with:
          name: function_app
      - uses: azure/login@v2
        with:
          client-id: ${{ vars.AZURE_CLIENT_ID }}
          tenant-id: ${{ vars.AZURE_TENANT_ID }}
          subscription-id: ${{ vars.AZURE_SUBSCRIPTION_ID }}
      - uses: Azure/functions-action@v1
        with:
          app-name: ${{ env.FUNCTION_APP_NAME }}
          package: function_app.zip
```

### Explanations

- **`actions/checkout` in every job** – unlike Azure DevOps, code is not checked out automatically. Without it the VM is empty.
- **`needs:`** – jobs run on separate fresh VMs; `needs` defines the order (replaces stages).
- **`permissions: id-token: write`** – required to request the OIDC token. Granted only in the deploy job; the workflow default is `contents: read`.
- **`environment: dev`** – the token then carries "environment dev" as its origin (must match the federated credential) and the environment variables become available as `vars.…`.
- **Zip before upload** – `upload-artifact` skips files and folders starting with a dot by default. `.python_packages` would be missing and the app would fail at runtime. Inside the zip it is safe.
- **Flex Consumption** – `Azure/functions-action` detects the plan itself when using RBAC login; no `sku` parameter needed.

### Run

- `workflow_dispatch` only appears once the file is on `main`
- Repo → Actions → "Deploy function app" → **Run workflow**
- After a failure: **Re-run failed jobs** reruns only the failed job and everything after it

## Troubleshooting

| Error | Cause | Fix |
|---|---|---|
| `Resource func-weather-dev-gwc of type Microsoft.Web/Sites doesn't exist` (login was successful) | Identity can't see the resource – Azure doesn't distinguish "doesn't exist" from "not allowed to see". In my case: Contributor assigned at the wrong scope. | Identity → Azure role assignments → Contributor on `rg-weather-dev-gwc`. Also check the subscription in the `azure/login` log. New role assignments can take a few minutes. |
| `azure/login` fails (federated credential / subject mismatch) | Entity type in the federated credential doesn't match the job (e.g. "Branch main" while the job uses `environment: dev`) | Federated credential with entity type Environment, name `dev` |
| `azure/login` fails (no token) | `permissions: id-token: write` missing | Add it to the deploy job |

## Azure DevOps vs. GitHub Actions

| | Azure DevOps | GitHub Actions |
|---|---|---|
| File | `azure-pipelines.yml` (repo root) | `.github/workflows/<name>.yml` |
| Structure | Stages → jobs → steps | Jobs → steps, order via `needs:` |
| Building blocks | `task: Name@version` | `uses: owner/action@version` |
| Commands | `script:` | `run:` |
| Checkout | automatic | explicit `actions/checkout` |
| Passing files | publish / download artifact | `actions/upload-artifact` / `download-artifact` |
| Azure login | Service connection (identity created automatically) | `azure/login` with OIDC (identity + federated credential set up manually) |
| Deployment | `AzureFunctionApp@2` with `isFlexConsumption: true` | `Azure/functions-action@v1` (plan detected automatically) |
| Environment | Environment `dev` (approvals, history) | Environment `dev` (branch rules, variables, approvals) |
| Trigger here | every push to `main` | manual only |

Same principle (test → build → deploy) and both YAML – but different syntax and different setup effort for the Azure login.
