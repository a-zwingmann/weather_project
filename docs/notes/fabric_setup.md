# Microsoft Fabric Setup – Notes

Phase 7 (analytics layer): make the weather data available in Microsoft Fabric as Delta tables with SQL access.

## Overview

```
Azure subscription
 ├─ rg-weather-dev-gwc (Terraform)
 │    └─ stweatherdevgwc ── raw / stage / target
 │                              ▲
 │                              │ shortcuts (no copy)
 └─ rg-fabric-dev-gwc (manual)  │
      ├─ fcweatherdevgwc  (F2 capacity) ──► ws-weather-dev ──► lh_weather
      └─ logic-fabric-pause-dev-gwc (pauses the capacity daily at 22:00)
```

## Account

| What | Value / note |
|---|---|
| Fabric user | `anne.admin` – member user in my own tenant |
| Why not my usual login | It's a guest account (personal Microsoft account). Fabric requires an organizational account |
| License | *Microsoft Fabric (Free)* – a **license**, not a role. Allows using Fabric, but gives no rights in Azure |

## Trial vs. paid capacity

- Fabric trial could be started for the user, but the **trial capacity** couldn't be started: *"Die Testversion kann derzeit leider nicht gestartet werden"* (status code 200)
- Cause: new tenants can't use the trial capacity (community reports: tenant must be ~90 days old; the user can be new)
- The trial clock still ran → when the tenant is old enough, a **new user** can start a fresh trial
- Decision: small paid capacity (F2) instead of waiting

## Capacity – prerequisites

| Step | Who | Where | Why |
|---|---|---|---|
| Resource group `rg-fabric-dev-gwc` | my usual account (Owner) | Portal | Keep Fabric separate from the Terraform-managed resource group |
| **Contributor** for `anne.admin` on `rg-fabric-dev-gwc` | my usual account | RG → IAM | Capacity must be created with an organizational account. Minimal: only this RG, not the subscription |
| Register `Microsoft.Fabric` | my usual account | Subscription → Resource providers | Registration is at subscription level – `anne.admin` has no rights there |
| Quota `CapacityQuota` = 2 in Germany West Central | my usual account | Quotas → Microsoft Fabric → New Quota Request | Default quota is 0 CU. Automatic approval was refused → **support request** (Issue type *Service and subscription limits (quotas)*, Quota type *Microsoft Fabric*), approved after the weekend. Quota requests are free |

Only `CapacityQuota` is needed. All "On-demand" quotas belong to the on-demand billing model – left at 0, so nothing can be billed through them.

## Capacity – settings

| Setting | Value | Note |
|---|---|---|
| Name | `fcweatherdevgwc` | Lowercase letters and digits only |
| Region | Germany West Central | Next to the data lake |
| Size | F2 | |
| Capacity administrator | `anne.admin` | |
| Capacity overage | **Off** | On = exceeding capacity is billed extra. Off = throttling instead |

Hint during creation: *"Your tenant's location is 'Sweden Central'"* – the Fabric home region of the tenant (metadata). The capacity can still be in another region (multi-geo). Not relevant for a learning project.

## Costs

- Estimate in the portal: ~**$321/month** = capacity running 24/7
- Billed per hour while running (~€0.42/h in Germany West Central according to a community post from 2025 – check the price calculator)
- Paused = no compute costs. Storage in Fabric is still billed, but data stays in my data lake via shortcuts
- Real bills can be higher than hours × price (Spark, data movement)
- **Pause right after creating** – the capacity starts running immediately

### Safety net 1: budget

Cost Management → Budgets → scope: subscription, monthly, ~€20, alerts: *Actual 80 %* and *Forecasted 100 %*. A budget only **warns**, it doesn't stop anything.

### Safety net 2: automatic pause (Logic App)

| Step | Setting |
|---|---|
| Logic App | `logic-fabric-pause-dev-gwc`, **Plan type: Consumption** (pay per run, fractions of a cent per day), `rg-fabric-dev-gwc` |
| Identity | Settings → Identity → System assigned → **On** |
| Role | Capacity → IAM → **Contributor** → *Managed identity* → Logic App → `logic-fabric-pause-dev-gwc`. Done with my usual account (Contributor `anne.admin` can't assign roles). Scope: only the capacity |
| Trigger | **Recurrence**: Interval 1, Frequency Day, Time zone *(UTC+01:00) Amsterdam, Berlin…*, hours `22`, minutes `0` |
| Action | **HTTP**, Method `POST`, URI = `https://management.azure.com` + capacity resource ID + `/suspend?api-version=2023-11-01` |
| Authentication | *Managed identity* → *System-assigned* → Audience `https://management.azure.com/` |

Resource ID: capacity → Overview → JSON View.

Portal banner *"legacy Logic Apps experience"* = only the editor UI. Switched to the new experience – the Logic App itself is unaffected.

### Reading a run

Logic App → Overview → **Runs history** → click a run → click the HTTP step:

| Status code | Meaning |
|---|---|
| `202` / `200` | Accepted – capacity is being paused |
| `400` / `409` | Rejected – usually already paused (harmless) |
| `401` / `403` | No permission – role or identity missing |

Final check: capacity → Overview → **Paused**.

## Fabric

### Data lake access for the shortcuts

**Storage Blob Data Reader** for `anne.admin` on `stweatherdevgwc` (my usual account, IAM). Reader is enough – Fabric only reads. This role isn't in the Terraform code; Terraform only manages role assignments that are in the code, so there's no conflict.

### Workspace and lakehouse

| Item | Name | Note |
|---|---|---|
| Workspace | `ws-weather-dev` | Advanced → License mode → **Fabric capacity** → `fcweatherdevgwc` |
| Lakehouse | `lh_weather` | **No hyphens** – letters, digits, underscores only (the name is also the database name in the SQL endpoint) |

The capacity must be running (*Resume*) to work in Fabric.

### Shortcuts

Lakehouse → **Files** → … → New shortcut → Azure Data Lake Storage Gen2
- URL: `https://stweatherdevgwc.dfs.core.windows.net`
- Connection: new, **Organizational account** (`anne.admin`)
- Containers: `raw`, `stage`, `target`

**Files vs. Tables:** under *Tables* Fabric only recognizes **Delta tables**. Plain Parquet/JSON → shortcuts under *Files*.

### Table shortcut to the Delta table (lakehouse with schemas)

The lakehouse has **schemas enabled** (default for new lakehouses) – tables live in a schema such as `dbo`.

- **Right:** `dbo` → … → **New table shortcut** → ADLS Gen2 → existing connection → container `target` → folder **`weather`** → `dbo.weather`
- **Wrong:** shortcut directly under *Tables* → becomes a **schema shortcut** (schema icon). Fabric then expects several tables as subfolders – a single Delta table shows as **"Unidentified"**
- Point the shortcut at the table folder (`target/weather`), not at the container

Schema shortcut is useful when a folder contains several Delta tables as subfolders – one shortcut, one schema.

### First Delta table (notebook)

```python
df = spark.read.parquet("Files/target")
df.write.mode("overwrite").format("delta").saveAsTable("temperature")
```

- Path: … on the shortcut → **Copy relative path for Spark**
- Result: Delta table `temperature` under *Tables*, queryable via the SQL analytics endpoint
- The first Spark session takes 1–2 minutes and uses capacity

## Troubleshooting

| Error / message | Cause | Fix |
|---|---|---|
| *Die Testversion kann derzeit leider nicht gestartet werden* | Tenant too new for the trial capacity | Wait (~90 days) or paid capacity |
| *You cannot create a Microsoft capacity using a personal account* | Logged in with a guest / personal account | Use an organizational account (`anne.admin`) |
| *Resource provider Microsoft.Fabric must be registered* | Provider not registered, user has no subscription rights | Register with the subscription owner |
| *Request exceeded subscription's regional Microsoft Fabric capacity quota* | Quota 0 CU | Quota request, if refused → support request |
| *Unable to retrieve the quota limit* (during creation) | Provider registration not finished yet | Wait until *Registered*, reload |
| Shortcut shows **Unidentified**, schema icon | Shortcut created directly under *Tables* in a lakehouse with schemas → schema shortcut | Delete it, create it under `dbo` → *New table shortcut* |

## Next steps

1. Query `temperature` in the SQL analytics endpoint with T-SQL, a few views (e.g. monthly averages)
2. Write Delta locally with polars (`write_delta`) – variant "the pipeline writes Delta itself"
3. Compare both variants → ADR on where Delta is written