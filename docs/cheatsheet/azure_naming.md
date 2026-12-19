# Azure Naming Cheat Sheet

Based on the Microsoft **Cloud Adoption Framework (CAF)** naming convention.

## Pattern

```
<type>-<workload>-<environment>-<region>[-<instance>]
```

| Part | Meaning | Examples |
|---|---|---|
| `type` | CAF abbreviation of the resource type | `rg`, `func`, `id` |
| `workload` | Project or application | `weather`, `tfstate` |
| `environment` | Stage | `dev`, `test`, `prod` |
| `region` | Short form of the Azure region | `gwc` |
| `instance` | Only if several of the same kind | `001`, `a1` |

Example: `func-weather-dev-gwc`

Resources that **don't allow hyphens** (storage accounts, Fabric capacities): same parts, written together → `stweatherdevgwc`

## Abbreviations

### Used in my projects

| Resource | Abbreviation | Example |
|---|---|---|
| Resource group | `rg` | `rg-weather-dev-gwc` |
| Storage account | `st` | `stweatherdevgwc` |
| Function app | `func` | `func-weather-dev-gwc` |
| App Service plan | `asp` | `asp-weather-dev-gwc` (portal generated `ASP-rgweatherdevgwc-b47b`) |
| Application Insights | `appi` | `appi-weather-dev-gwc` |
| Log Analytics workspace | `log` | `log-weather-dev-gwc` |
| User-assigned managed identity | `id` | `id-weather-dev-gwc` |
| Action group | `ag` | `ag-weather-dev` |
| Alert rule | `alert` | `alert-weather-run-failed` |
| Fabric capacity | `fc` | `fcweatherdevgwc` |

### Other common ones

| Resource | Abbreviation |
|---|---|
| Key Vault | `kv` |
| Data Factory | `adf` |
| Databricks workspace | `dbw` |
| SQL server | `sql` |
| SQL database | `sqldb` |
| Logic App | `logic` |

Full list: Microsoft Learn → *Abbreviation recommendations for Azure resources*.

## Region short forms

CAF doesn't define these – pick one scheme and keep it.

| Region | Short form |
|---|---|
| Germany West Central | `gwc` |
| Germany North | `gn` |
| West Europe | `weu` |
| North Europe | `neu` |
| Sweden Central | `swc` |

## Rules per resource type

| Resource | Length | Allowed characters | Unique in |
|---|---|---|---|
| Resource group | 1–90 | Letters, digits, `-`, `_`, `.`, `()` | Subscription |
| Storage account | 3–24 | **Lowercase letters and digits only** | **All of Azure** |
| Blob container | 3–63 | Lowercase letters, digits, `-` | Storage account |
| Function app / App Service | 2–60 | Letters, digits, `-` | **All of Azure** (becomes a hostname) |
| Key Vault | 3–24 | Letters, digits, `-` | **All of Azure** |
| Managed identity | 3–128 | Letters, digits, `-`, `_` | Resource group |
| Log Analytics workspace | 4–63 | Letters, digits, `-` | Resource group |
| Fabric capacity | 3–63 | **Lowercase letters and digits only** | Region |
| Fabric lakehouse | – | Letters, digits, `_` – **no hyphens** | Workspace |

Globally unique names (storage, function app, Key Vault): if taken, add an instance suffix (`a1`, `001`).

## Not Azure, but related

| Thing | Convention in my projects |
|---|---|
| Terraform resource names | snake_case: `azurerm_storage_account.function_host` |
| Bicep symbolic names, params, vars | camelCase: `storageAccountName`, `roleIds` |
| Azure DevOps service connection | `sc-<workload>-<env>`: `sc-weather-dev` |
| Azure DevOps variable group | `vg-<workload>-<purpose>`: `vg-weather-terraform` |
| Azure DevOps environment | `dev`, `dev-infra` |
| Federated credential | `<source>-<workload>-<env>`: `github-weather-dev` |
| Fabric workspace | `ws-<workload>-<env>`: `ws-weather-dev` |
| Fabric lakehouse | `lh_<workload>`: `lh_weather` |

## Tips

- Decide the scheme once and write it down – consistency matters more than the exact scheme
- Names often can't be changed afterwards (storage, function app, capacity) → think before creating
- Portal-generated names (e.g. `ASP-rgweatherdevgwc-b47b`) don't follow the scheme – rename isn't possible, accept or recreate
- Things the name can't hold (owner, cost center, project) → **tags**