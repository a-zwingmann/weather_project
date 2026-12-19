# Terraform Cheat Sheet

## Core commands

| Command | What it does | When |
|---|---|---|
| `terraform init` | Downloads providers, connects the backend | First time in a folder, after cloning, after changing the backend, after adding a provider or changing its version |
| `terraform plan` | Compares code, state and real Azure and shows what *would* happen – changes nothing | Whenever you want to check without intending to change anything |
| `terraform apply` | Creates its own plan, shows it, asks for `yes`, then makes the changes | To actually change infrastructure |
| `terraform destroy` | Deletes everything in the state | Cleaning up sandboxes – **never** on the weather project |
| `terraform init -reconfigure` | Re-initializes with a changed backend configuration | After editing the `backend` block |
| `terraform init -upgrade` | Updates providers within the version constraint | Deliberate provider update |

- `init` too often does no harm.
- Direct `apply` is fine interactively – **read the plan before typing `yes`**.

### Reading a plan

```
Plan: 1 to import, 0 to add, 0 to change, 0 to destroy.
```

- `destroy` or `must be replaced` → stop, don't apply, check the code first
- `No changes. Your infrastructure matches the configuration.` → code and reality match

| Symbol | Meaning |
|---|---|
| `+` | will be created / value will be set |
| `~` | will be updated in-place |
| `-` | will be destroyed / value will be removed |
| `-/+` | must be replaced (destroy, then create) – check `# forces replacement` |

A change during an import is acceptable if you understand it and it's intended (e.g. `sampling_percentage = 0 -> 100`). "Import without changes" is a rule of thumb, not a law.

### Plan and apply in a pipeline

```powershell
terraform plan -out=tfplan     # save the plan
# → someone reviews it (approval on the environment)
terraform apply tfplan         # applies exactly this plan, no prompt
```

`terraform apply -auto-approve` skips the prompt without review – only for sandboxes.

## Basics

- Terraform reads **all `.tf` files in a folder** as one configuration. The file name doesn't matter – the folder is the unit.
- Variants of the same thing → one folder per variant (or rename to `.tf.off`).
- Terraform describes the **target state**, not the steps to get there.
- `depends_on` only when Terraform can't detect a dependency through a reference.
- References instead of fixed values: `azurerm_resource_group.weather.name` instead of `"rg-weather-dev-gwc"`.

### for_each

```terraform
resource "azurerm_storage_container" "layer" {
  for_each           = toset(["raw", "stage", "target"])
  name               = each.key
  storage_account_id = azurerm_storage_account.lake.id
}
```

- One resource per entry, in state as `azurerm_storage_container.layer["raw"]`
- `toset(...)` because `for_each` needs a set or map, not a list
- `"${each.key}"` inserts a value into a string (like a Python f-string)

## Provider and versions

```terraform
terraform {
  required_providers {
    azurerm = {
      source  = "hashicorp/azurerm"
      version = "~> 5.0"   # any 5.x, never 6
    }
  }
}

provider "azurerm" {
  features {}
}
```

- `.terraform.lock.hcl` pins the exact provider version + checksums → **commit it** (like `uv.lock`)

## Authentication

| Where | How |
|---|---|
| Local | `az login` – your own identity, nothing to store |
| Pipeline | Service principal or managed identity with **OIDC** (federated credential, no secret), `ARM_USE_OIDC=true` |
| Old way | Service principal with client secret in `ARM_CLIENT_SECRET` – still common, but the secret can leak and expires |

Environment variables are not an authentication method themselves – they just pass the values to the provider.

## State and remote backend

- The state records which real resource belongs to which block in the code.
- Never in Git – it can contain sensitive values.
- Remote backend = state file in a central place (you, colleagues, pipeline) + **locking** (a second run waits).

```terraform
terraform {
  backend "azurerm" {
    resource_group_name  = "rg-terraform-state"
    storage_account_name = "sttfstatedevgwca1"
    container_name       = "tfstate"
    key                  = "weather-dev.tfstate"   # file name in the container, one per project
    use_azuread_auth     = true                    # Entra ID instead of account key
  }
}
```

State storage account (created once manually – Terraform can't manage its own state location):
- Versioning **enabled** → restore an earlier state if it breaks
- Key access disabled (optional) – then `use_azuread_auth = true` is required
- Your identity needs **Storage Blob Data Contributor** on the storage account
- Pipeline: same role for the pipeline identity + `use_oidc = true`

Error `KeyBasedAuthenticationNotPermitted` → `use_azuread_auth` missing in the backend block or not picked up → `terraform init -reconfigure`

## Importing existing resources

### Workflow

1. **Get the ID** of the resource (`az … show --query id --output tsv`)
2. **Import block** in `imports.tf`:
   ```terraform
   import {
     to = azurerm_storage_account.lake
     id = "/subscriptions/<sub-id>/resourceGroups/<rg>/providers/..."
   }
   ```
3. **Generate a draft:**
   ```powershell
   terraform plan "-generate-config-out=generated.tf"
   ```
   Quotes are required in PowerShell – otherwise it splits the argument at the dot.
4. **Clean up the draft** (see below)
5. `terraform plan` → expected: `n to import, 0 to change, 0 to destroy`
6. `terraform apply` → resource is taken over into the state, nothing changes in Azure
7. **Delete the import block**, move the resource block into a proper file, delete `generated.tf`
8. `terraform plan` → `No changes`

### Cleaning up generated code

The generated code is a **draft** (feature is experimental):

- Remove `id` – read-only, set by Azure (causes `Invalid or unknown key`)
- Remove everything with `null`, `{}` or default values
- Remove values the provider rejects (e.g. `change_feed_retention_in_days = 0`)
- Replace fixed values with references (resource group, location, identity IDs)
- `null # sensitive` does **not** mean the value is empty – Terraform never writes secrets into generated code. Set it yourself (e.g. `application_insights_connection_string = azurerm_application_insights.weather.connection_string`), otherwise Terraform removes it
- Resources Terraform should only read, not manage (e.g. the portal's default Log Analytics workspace) → `data` block instead of `resource`:
  ```terraform
  data "azurerm_log_analytics_workspace" "default" {
    name                = "DefaultWorkspace-<sub-id>-DEWC"
    resource_group_name = "DefaultResourceGroup-DEWC"
  }
  # usage: data.azurerm_log_analytics_workspace.default.id
  ```
- Keep: required attributes + your own decisions that differ from the default
- Watch out for settings that can't be changed afterwards (e.g. `is_hns_enabled`) – if missing, the plan shows `must be replaced`

### Special cases

| Case | Note |
|---|---|
| `for_each` | No config generation – write the resource block yourself. The import block supports `for_each` too: `to = azurerm_storage_container.layer[each.key]` |
| Managed identities | `az` returns `resourcegroups` (lowercase) – change it to `resourceGroups`, otherwise the ID can't be parsed |
| App Service plans | Same for `serverfarms` → `serverFarms`. Plan ID: `az appservice plan list --resource-group <rg> --query "[].id" --output tsv` |
| Role assignment scope casing | Portal stored the scope as `resourcegroups` / `microsoft.insights`. Terraform compares case-sensitively and the scope can't be changed → `must be replaced`. If only the casing differs: accept the replacement (permissions are briefly gone, then propagation takes a few minutes) |
| Role assignment scope level | Check the **path**, not only the casing – the portal may have assigned a role to a container instead of the whole storage account (e.g. deployment container). Use the matching reference (`azurerm_storage_container.deployment.id`) |
| Runtime-managed containers | `azure-webjobs-hosts`, `azure-webjobs-secrets` belong to the Functions runtime – don't import them |
| Role assignments | ID = scope + `/providers/Microsoft.Authorization/roleAssignments/<guid>`. Find with:<br>`az role assignment list --all --query "[?contains(scope, '<rg>')].{role:roleDefinitionName, principal:principalName, scope:scope, id:id}" --output yaml`<br>Same role on different scopes = different assignments. Check the principal before importing. |
| Resource exists but not in state | `already exists - to be managed via Terraform this resource needs to be imported` → import it (or delete it in a sandbox) |
| ID with `\|` | Pipe character in PowerShell → put the ID in quotes |

### Warning sign

Plan wants to **destroy** a resource "because it is not in configuration" → the resource is in the state but its block is missing in the code. Don't apply – restore the resource block.

## Known provider issue: Flex Consumption + managed identity

`azurerm_function_app_flex_consumption` re-injects `AzureWebJobsStorage` (and `DEPLOYMENT_STORAGE_CONNECTION_STRING`) into the app settings on **every update** of the function app – even when the app uses identity-based `AzureWebJobsStorage__*` settings. The plan doesn't show it.

Symptom:
- Portal Test/Run: `Encountered an error (InternalServerError) from host runtime`
- Logs: `Server failed to authenticate the request` / `error performing a read operation on the Blob Storage Secret Repository`
- Cause: host uses the key-based connection string, but shared key access is disabled on the host storage

Check after every apply that changes the function app:
```powershell
az functionapp config appsettings list --name func-weather-dev-gwc --resource-group rg-weather-dev-gwc --query "[].name" --output tsv
```

Fix:
```powershell
az functionapp config appsettings delete --name func-weather-dev-gwc --resource-group rg-weather-dev-gwc --setting-names AzureWebJobsStorage DEPLOYMENT_STORAGE_CONNECTION_STRING
az functionapp restart --name func-weather-dev-gwc --resource-group rg-weather-dev-gwc
```

Long-term: remove the setting automatically after each apply (to be solved together with the Terraform pipeline). Tracked in GitHub issue hashicorp/terraform-provider-azurerm#29149.

Errors in logs (App Insights → Logs):
```kusto
union traces, exceptions
| where timestamp > ago(1h)
| where severityLevel >= 3
| order by timestamp desc
| project timestamp, itemType, message, outerMessage
```

## Pitfalls in a new subscription (VMs)

| Error | Cause | Fix |
|---|---|---|
| `MissingSubscriptionRegistration` | Resource provider not registered (e.g. `Microsoft.Network`) | `az provider register --namespace Microsoft.Network`, check with `az provider show ... --query registrationState`. In code: `azurerm_resource_provider_registration` |
| `PlatformImageNotFound` | Image outdated and removed | `az vm image list --output table`, use a current image |
| `cannot boot Hypervisor Generation '2'` | Image generation and VM size don't match | Gen2 image needs a Gen2-capable size (e.g. B-series v2) |
| `SkuNotAvailable` | Size not available (in a zone) | `az vm list-skus --location <region> --size <prefix> --output table`, check `Restrictions`, set `zone` |
| `exceeding approved ... Cores quota` | Quota for the VM family is 0 | Portal → Quotas → Compute → request an increase |
| `Provider produced inconsistent result after apply` | Azure didn't see the resource right after creating it | Run `apply` again; if `already exists` → import |

Sizes with **p** (`B2ps_v2`) are ARM processors and need an ARM image.

## Variables and secrets

```terraform
variable "alert_email" {
  description = "E-mail address for alert notifications"
  type        = string
  sensitive   = true          # hidden in plan/apply output
}
# usage: var.alert_email
```

- Local value: `terraform.tfvars` (read automatically, ignored by `*.tfvars` in `.gitignore`)
- Pipeline: environment variable `TF_VAR_<name>` (e.g. `TF_VAR_alert_email`)
- The value is still in the **state** – fine as long as the state storage is private

## Heredoc (multi-line text)

```terraform
query = <<-QUERY
  requests
  | where success == false
QUERY
```

- Everything between the markers is the value, `-` removes the indentation
- **Line endings are part of the value** → CRLF (Windows) causes a change on every plan if Azure stored LF
- Fix: save `.tf` files with LF (VS Code status bar), `.gitattributes`: `*.tf text eol=lf`

## Terraform in an Azure DevOps pipeline

Details: `terraform_pipeline_notes.md`

- Terraform is **not** preinstalled on Microsoft-hosted agents → `TerraformInstaller@1` (extension *Terraform* by Microsoft DevLabs), in **every** stage
- Login via `AzureCLI@2` with `addSpnToEnvironment: true`, then:
  ```bash
  export ARM_CLIENT_ID=$servicePrincipalId
  export ARM_TENANT_ID=$tenantId
  export ARM_OIDC_TOKEN=$idToken
  export ARM_SUBSCRIPTION_ID=$(az account show --query id --output tsv)
  export ARM_USE_OIDC=true
  ```
- Secret pipeline variables must be mapped explicitly via `env:` – they are not passed to scripts automatically
- `plan -out=tfplan` → artifact → approval → `apply tfplan`
- Deployment jobs need `checkout: self`
- Service connection with resource-group scope → `resource_provider_registrations = "none"` in the provider
- Contributor can't create role assignments

## Git

Commit: all `.tf` files, `.terraform.lock.hcl`, README, `.gitattributes`

Ignore:
```gitignore
.terraform/
*.tfstate
*.tfstate.*
*.tfvars
tfplan
```