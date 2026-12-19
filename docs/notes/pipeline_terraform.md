# Terraform Pipeline (Azure DevOps) – Notes

Separate pipeline for the infrastructure in `infra/`. The app pipeline (`azure-pipelines.yml`) ignores `infra/`.

## Overview

```
push to main with changes in infra/
  └─ Plan    → install Terraform, init, plan -out=tfplan → artifact
      └─ Apply   → waits for approval on environment dev-infra
                   → install Terraform, init, apply tfplan
                   → remove AzureWebJobsStorage + restart function app (provider bug)
```

## One-time setup (manual – the foundation Terraform needs to run)

| What | Where | Why |
|---|---|---|
| State storage `sttfstatedevgwca1` with container `tfstate` | `rg-terraform-state` | Terraform can't manage its own state location |
| Service connection `sc-weather-dev`: **Storage Blob Data Contributor** | State storage account (IAM) | Read and write the state (key access is disabled) |
| Service connection: **Reader** | `DefaultResourceGroup-DEWC` (IAM) | `data` block reads the Log Analytics workspace there |
| `resource_provider_registrations = "none"` | `provider.tf` | Service connection has no subscription-level rights; automatic registration would fail |
| Environment `dev-infra` with **Approval** | Azure DevOps → Pipelines → Environments | Apply waits until I've read the plan. Separate from `dev`, so app deployments still run without approval |
| Variable group `vg-weather-terraform` with secret `TF_VAR_alert_email` | Azure DevOps → Pipelines → Library | Email address must not be in the public repo |
| Extension **Terraform** (Microsoft DevLabs) | Azure DevOps → Organization settings → Extensions | Provides `TerraformInstaller@1` – Terraform is **not** preinstalled on Microsoft-hosted agents |
| `paths: exclude: infra/*` | `azure-pipelines.yml` (app pipeline) | Infrastructure changes don't redeploy the app |

Finding the service connection in the IAM dialog: Azure DevOps → Project settings → Service connections → `sc-weather-dev` → **Manage App registration** → copy the display name. Or Entra ID → App registrations → All applications → search for the client ID.

Role for the Log Analytics workspace: plain **Reader** ("View all resources, but does not allow you to make any changes") – not Log Analytics Reader or Monitoring Reader, those also allow reading log data.

### Known limitation

The service connection is **Contributor**. Contributor can change resources but **cannot create role assignments**. As long as no role assignment changes, this doesn't matter. Adding a role via the pipeline would fail → would need an additional role such as *Role Based Access Control Administrator*.

## Pipeline

File: `azure-pipelines-infra.yml` (repo root)

```yaml
trigger:
  branches:
    include:
      - main
  paths:
    include:
      - infra/*

pool:
  vmImage: ubuntu-latest

variables:
  - group: vg-weather-terraform
  - name: workingDirectory
    value: $(System.DefaultWorkingDirectory)/infra

stages:
  - stage: Plan
    jobs:
      - job: Plan
        steps:
          - task: TerraformInstaller@1
            displayName: Install Terraform
            inputs:
              terraformVersion: '1.17.3'

          - task: AzureCLI@2
            displayName: Terraform init and plan
            inputs:
              azureSubscription: sc-weather-dev
              scriptType: bash
              scriptLocation: inlineScript
              addSpnToEnvironment: true
              workingDirectory: $(workingDirectory)
              inlineScript: |
                export ARM_CLIENT_ID=$servicePrincipalId
                export ARM_TENANT_ID=$tenantId
                export ARM_OIDC_TOKEN=$idToken
                export ARM_SUBSCRIPTION_ID=$(az account show --query id --output tsv)
                export ARM_USE_OIDC=true
                terraform init -input=false
                terraform plan -input=false -out=tfplan
            env:
              TF_VAR_alert_email: $(TF_VAR_alert_email)

          - publish: $(workingDirectory)/tfplan
            artifact: tfplan
            displayName: Publish plan

  - stage: Apply
    dependsOn: Plan
    condition: and(succeeded(), eq(variables['Build.SourceBranch'], 'refs/heads/main'))
    jobs:
      - deployment: Apply
        environment: dev-infra
        strategy:
          runOnce:
            deploy:
              steps:
                - checkout: self

                - task: TerraformInstaller@1
                  displayName: Install Terraform
                  inputs:
                    terraformVersion: '1.17.3'

                - download: current
                  artifact: tfplan

                - task: AzureCLI@2
                  displayName: Terraform init and apply
                  inputs:
                    azureSubscription: sc-weather-dev
                    scriptType: bash
                    scriptLocation: inlineScript
                    addSpnToEnvironment: true
                    workingDirectory: $(workingDirectory)
                    inlineScript: |
                      export ARM_CLIENT_ID=$servicePrincipalId
                      export ARM_TENANT_ID=$tenantId
                      export ARM_OIDC_TOKEN=$idToken
                      export ARM_SUBSCRIPTION_ID=$(az account show --query id --output tsv)
                      export ARM_USE_OIDC=true
                      terraform init -input=false
                      terraform apply -input=false $(Pipeline.Workspace)/tfplan/tfplan

                - task: AzureCLI@2
                  displayName: Remove AzureWebJobsStorage (provider bug)
                  inputs:
                    azureSubscription: sc-weather-dev
                    scriptType: bash
                    scriptLocation: inlineScript
                    inlineScript: |
                      az functionapp config appsettings delete \
                        --name func-weather-dev-gwc \
                        --resource-group rg-weather-dev-gwc \
                        --setting-names AzureWebJobsStorage DEPLOYMENT_STORAGE_CONNECTION_STRING \
                        --output none
                      az functionapp restart \
                        --name func-weather-dev-gwc \
                        --resource-group rg-weather-dev-gwc
```

## Explanations

- **`TerraformInstaller@1` in both stages** – every stage runs on its own fresh VM. Version `1.17.3` = same as local.
- **`AzureCLI@2` with `addSpnToEnvironment: true`** – logs in via the service connection and provides `servicePrincipalId`, `tenantId` and `idToken` (OIDC token) to the script.
- **`export ARM_...`** – passes these values to Terraform under the names the provider expects. `ARM_USE_OIDC=true` = log in with the token, no secret. Applies to the provider **and** the backend (state).
- **`env: TF_VAR_alert_email`** – secret variables from a variable group are **not** passed to scripts automatically. They must be mapped explicitly. Terraform reads every environment variable starting with `TF_VAR_` as a Terraform variable.
- **`plan -out=tfplan` + artifact** – apply uses exactly the plan that was reviewed before approval. Apply doesn't need `TF_VAR_alert_email`, the value is already in the saved plan.
- **`checkout: self` in the deployment job** – deployment jobs don't check out code automatically (normal jobs do). Terraform needs the `.tf` files for apply.
- **Last step** – removes the settings the provider re-injects (see Terraform cheat sheet, known provider issue). Runs after every apply; deleting settings that don't exist does nothing. The restart happens every time – harmless.
- **Approval** – the apply stage waits even if the plan shows "No changes".

## Troubleshooting

| Error | Cause | Fix |
|---|---|---|
| `terraform: command not found` | Terraform isn't preinstalled on Microsoft-hosted agents | `TerraformInstaller@1` (Microsoft DevLabs extension) |
| Warning `Task Install Terraform relies on Node.js 20` | The extension isn't updated yet | Ignore as long as the step is green. If it ever stops working: install Terraform via script |
| Plan shows a change in a heredoc although the text looks identical | CRLF line endings (Windows) in the `.tf` file – inside a heredoc the line break is part of the value | VS Code status bar → CRLF → LF. `.gitattributes`: `*.tf text eol=lf` |
| "This pipeline needs permission" on first run | Variable group / environment not yet authorized for this pipeline | Click *Permit* once |
| Apply fails on a role assignment | Service connection is only Contributor | Additional role (e.g. Role Based Access Control Administrator) |

## Checking after a run

- Portal → function app → Test/Run loads without error
- Next scheduled run at 06:00 UTC succeeds (alerts would notify otherwise)
