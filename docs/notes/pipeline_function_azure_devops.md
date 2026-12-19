# Azure DevOps Pipeline – Notes

CI/CD pipeline for the weather pipeline: lint and test on every push, build a
package, deploy to the Azure Function on `main`.

## Prerequisites

- Azure DevOps organization and private project
- Free tier for Microsoft-hosted agents (Organization settings → Pipelines →
  Parallel jobs). New organizations may have to request it via
  https://aka.ms/azpipelines-parallelism-request
- Service connection `sc-weather-dev` (workload identity federation, scoped to
  `rg-weather-dev-gwc`) – see `azure_devops_service_connection_notes.md`
- Environment `dev` (Pipelines → Environments → New environment, resource
  "None"). It is **not** always created automatically.

## Structure

| Level | Meaning |
|---|---|
| Stage | Large section, e.g. Test, Build, Deploy. Starts only when the previous one succeeded (`dependsOn`). |
| Job | Unit of work inside a stage. Every job runs on its own fresh agent (virtual machine). |
| Step | Single command or task inside a job. |

## The three stages

| Stage | What it does | Runs when |
|---|---|---|
| Test | `ruff check`, `pytest` on a fresh machine | every push (and pull request) |
| Build | export `requirements.txt` from `uv.lock`, install packages into the package folder, create zip, publish artifact | Test succeeded |
| Deploy | download artifact, deploy zip to the Function App | Build succeeded **and** branch is `main` |

## azure-pipelines.yml

```yaml
trigger:
  branches:
    include:
      - main

pool:
  vmImage: ubuntu-latest

variables:
  pythonVersion: "3.13"
  functionAppName: func-weather-dev-gwc
  serviceConnection: sc-weather-dev

stages:
  - stage: Test
    jobs:
      - job: lint_and_test
        steps:
          - task: UsePythonVersion@0
            inputs:
              versionSpec: $(pythonVersion)
            displayName: Use Python $(pythonVersion)

          - script: pip install uv
            displayName: Install uv

          - script: uv sync --frozen
            displayName: Install dependencies

          - script: uv run ruff check .
            displayName: Lint

          - script: uv run pytest
            displayName: Test

  - stage: Build
    dependsOn: Test
    jobs:
      - job: package
        steps:
          - task: UsePythonVersion@0
            inputs:
              versionSpec: $(pythonVersion)
            displayName: Use Python $(pythonVersion)

          - script: pip install uv
            displayName: Install uv

          - script: uv export --no-dev --no-hashes --no-emit-project --output-file requirements.txt
            displayName: Export requirements

          - script: |
              mkdir -p $(Build.ArtifactStagingDirectory)/app
              cp function_app.py weather_pipeline.py host.json requirements.txt $(Build.ArtifactStagingDirectory)/app/
              pip install --target="$(Build.ArtifactStagingDirectory)/app/.python_packages/lib/site-packages" -r requirements.txt
            displayName: Prepare package

          - task: ArchiveFiles@2
            inputs:
              rootFolderOrFile: $(Build.ArtifactStagingDirectory)/app
              includeRootFolder: false
              archiveType: zip
              archiveFile: $(Build.ArtifactStagingDirectory)/function_app.zip
            displayName: Create zip

          - publish: $(Build.ArtifactStagingDirectory)/function_app.zip
            artifact: function_app
            displayName: Publish artifact

  - stage: Deploy
    dependsOn: Build
    condition: and(succeeded(), eq(variables['Build.SourceBranch'], 'refs/heads/main'))
    jobs:
      - deployment: deploy_function
        environment: dev
        strategy:
          runOnce:
            deploy:
              steps:
                - task: AzureFunctionApp@2
                  inputs:
                    connectedServiceNameARM: $(serviceConnection)
                    appType: functionAppLinux
                    isFlexConsumption: true
                    appName: $(functionAppName)
                    package: $(Pipeline.Workspace)/function_app/function_app.zip
                  displayName: Deploy to Azure Functions
```

## Explanations

| Element | Meaning |
|---|---|
| `trigger` | Pipeline starts on every push to `main`. For GitHub repositories, Azure DevOps also runs pipelines for pull requests. |
| `pool: vmImage: ubuntu-latest` | Microsoft-hosted Linux agent – same OS as the Function App. |
| `variables` / `$(name)` | Values defined once and reused. |
| `task: …@n` | Ready-made building block from Microsoft, with version number. |
| `script` | Any command on the agent's command line. |
| `uv sync --frozen` | Installs exactly the versions from `uv.lock`; fails if the lock file does not match `pyproject.toml`. |
| `displayName` | Name shown in the UI. |
| `dependsOn` | Stage starts only after the named stage succeeded. |
| `condition` | Extra rule; here: deploy only from `main`, not from pull requests. |
| `$(Build.ArtifactStagingDirectory)` | Working folder on the agent provided by Azure DevOps. |
| `cp …` | Only the files Azure needs go into the package. `.funcignore` is not used here. **New Python files must be added to this list.** |
| `pip install --target=".python_packages/lib/site-packages"` | Installs the packages into the package, so Azure does not have to build anything. Works because the agent runs Linux like the Function App. |
| `deployment` / `environment` | A job recorded as a deployment. Pipelines → Environments shows what was deployed when. Approvals can be added there later. |
| `AzureFunctionApp@2` with `isFlexConsumption: true` | Deploys to a Flex Consumption app. Version 1 of the task does not support Flex Consumption. |

YAML indentation matters – one wrong space changes the structure.

## Artifacts

An artifact is a file or folder produced by a pipeline run and **stored by
Azure DevOps together with that run**.

- Every job runs on a fresh machine that is deleted afterwards. `publish`
  keeps a file beyond that.
- Later stages download it (deployment jobs automatically to
  `$(Pipeline.Workspace)/<artifact name>`).
- It can be downloaded from the run overview ("1 published") to see exactly
  what was deployed.
- It belongs to exactly one run and therefore one commit.
- Principle: **build once, deploy many** – the tested and built package is
  exactly what gets deployed, to every environment.
- Deleted automatically after the retention period.

## Setting up the pipeline

1. Commit `azure-pipelines.yml` to the repository root and push.
2. Azure DevOps → Pipelines → New pipeline → GitHub (YAML).
3. Authorize Azure Pipelines for GitHub, select the repository.
4. Existing Azure Pipelines YAML file → `/azure-pipelines.yml` → Run.
5. On the first run, permit the pipeline to use the service connection and the
   environment if asked.

## Troubleshooting

| Message | Meaning / fix |
|---|---|
| `Environment dev could not be found …` | Create the environment manually (Pipelines → Environments). If needed, add the pipeline under the environment's Security → Pipeline permissions. |
| `This agent request is not running yet. Current position in queue: 1 …` | Waiting for a Microsoft-hosted agent. Usually starts within minutes. If it hangs, cancel older runs that wait for approval – with one parallel job, one stuck run blocks all others. |
| `No hosted parallelism has been purchased or granted` | Free tier missing – request it via the form above. |

## Checking a deployment

- Pipelines → Environments → `dev`: deployment history
- Trigger the function once manually and check Application Insights
- End-to-end test: change a log message, push, wait for the pipeline, check
  that the new text appears in Application Insights
