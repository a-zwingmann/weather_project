# Environment Variables Cheat Sheet

How configuration via environment variables works in Python, locally and in
Azure – and when it is (not) a good idea.

## What an environment variable is

- Every running process has its own list of key–value pairs: its *environment*.
- A process that starts another process passes on a **copy** of its environment.
- Changes in a child process never flow back to the parent.
- Values are **always text**.

## Scope – the part that is easy to get wrong

| Where it is set | Lives for | Visible to |
|---|---|---|
| `$env:NAME = "..."` in PowerShell | the current PowerShell session | this session and every program started from it |
| `os.environ["NAME"] = "..."` in Python | the current Python process | this process and programs it starts – **not** the PowerShell that started Python |
| `[Environment]::SetEnvironmentVariable(..., "User")` | permanently | all new processes of this Windows user |
| `[Environment]::SetEnvironmentVariable(..., "Machine")` | permanently | all new processes on this machine |
| Azure App Settings | until changed in Azure | the Function App, on whatever host it runs |

For this project: use session-level or platform-level variables only. Never
machine-wide ones.

## PowerShell

```powershell
$env:RAW_URL = "abfss://raw@stweatherdevgwc.dfs.core.windows.net"   # set (session only)
$env:RAW_URL                                                        # read
Get-ChildItem Env:                                                  # list all
Remove-Item Env:RAW_URL                                             # remove
```

## Python

```python
import os

os.environ.get("RAW_URL")                  # value or None if not set
os.environ.get("RAW_URL", "default")       # value or default
os.environ["RAW_URL"]                      # value or KeyError if not set
"RAW_URL" in os.environ                    # is it set?
```

Differences to PowerShell:

- PowerShell returns an empty value for a missing variable; Python's
  `os.environ["NAME"]` raises a `KeyError`, `os.environ.get("NAME")` returns
  `None`.
- On Windows, names are case-insensitive in both; on Linux (e.g. Azure
  Functions) they are **case-sensitive**. Always use one spelling, upper case
  by convention.

## Values are text – convert them yourself

```python
lookback_days = int(os.environ.get("LOOKBACK_DAYS", "3"))
debug = os.environ.get("DEBUG", "false").lower() == "true"
```

`bool("false")` is `True` (any non-empty text is true) – never convert with
`bool()`.

## Pattern: read and check all settings at startup

Read configuration once, at the start of `main()`, and fail fast with a clear
message instead of failing somewhere in the middle of a run.

```python
REQUIRED_SETTINGS = ["RAW_URL", "STAGE_URL", "TARGET_URL"]


def load_settings():
    missing = [name for name in REQUIRED_SETTINGS if not os.environ.get(name)]
    if missing:
        raise RuntimeError(f"Missing settings: {', '.join(missing)}")
    return {name: os.environ[name] for name in REQUIRED_SETTINGS}
```

Or, with a safe local default per setting:

```python
RAW_URL = os.environ.get("RAW_URL", (SCRIPT_DIR / "data" / "raw").as_posix())
```

Rules:

- A **default must be harmless** (local folder) – a missing value must never
  lead to writing into production.
- **Log the active configuration** at startup (e.g. the target URL), so every
  log shows where a run wrote to. Never log secrets.
- **No secrets in code or in the repository.** In Azure, prefer Managed
  Identity, so there is no secret at all.

## Local development: .env file

`.env` in the project folder, one variable per line:

```
# Azure storage for test runs against the cloud
RAW_URL=abfss://raw@stweatherdevgwc.dfs.core.windows.net
STAGE_URL=abfss://stage@stweatherdevgwc.dfs.core.windows.net
TARGET_URL=abfss://target@stweatherdevgwc.dfs.core.windows.net
```

Run with:

```powershell
uv run --env-file .env python weather_pipeline.py
```

Add `.env` to `.gitignore`. Optionally commit a `.env.example` with the
variable names and placeholder values, so others know what to set.

## Azure Functions

**In Azure:** App Settings of the Function App (portal, CLI or Terraform/Bicep)
are passed to the code as environment variables.

**Locally** (Azure Functions Core Tools): `local.settings.json` – the entries
under `Values` become environment variables when the function starts.

```json
{
  "IsEncrypted": false,
  "Values": {
    "FUNCTIONS_WORKER_RUNTIME": "python",
    "AzureWebJobsStorage": "UseDevelopmentStorage=true",
    "RAW_URL": "abfss://raw@stweatherdevgwc.dfs.core.windows.net"
  }
}
```

`local.settings.json` belongs in `.gitignore` as well.

## Testing with environment variables

pytest's `monkeypatch` sets or removes variables for one test only:

```python
def test_load_settings_raises_if_setting_is_missing(monkeypatch):
    monkeypatch.setenv("RAW_URL", "raw")
    monkeypatch.setenv("STAGE_URL", "stage")
    monkeypatch.delenv("TARGET_URL", raising=False)

    with pytest.raises(RuntimeError, match="TARGET_URL"):
        load_settings()
```

Note: values read into module-level constants (`RAW_URL = os.environ.get(...)`
at the top of the file) are read **once, at import time**. Changing the
variable in a test afterwards has no effect – another reason to read settings
inside a function.

## Environment variables or config files?

| Situation | Better choice | Why |
|---|---|---|
| Cloud platform (Azure Functions, containers, Kubernetes) | Environment variables | The platform manages them centrally per app, independent of the host |
| Own servers, e.g. an on-prem failover cluster | Config files (versioned, deployed to all nodes) | Machine-wide variables would have to be maintained on every node and drift apart |
| Many settings, several environments | Config file per environment + one variable that selects the environment | Versioned and reviewable, the platform only provides the switch |

Environment variables are not better or worse than config files – they fit
platforms that manage them for you.
