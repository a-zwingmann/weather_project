# Azure Functions Cheat Sheet (Python)

How Azure Functions work and how the weather pipeline runs as a timer-triggered
function.

## Concept

- **Serverless:** code runs in Azure when an event occurs. The platform takes
  care of servers, operating system and scaling.
- **Billing (Flex Consumption):** per execution and runtime, with a monthly free
  grant. No costs while nothing runs.

## Building blocks

| Term | Meaning |
|---|---|
| Function App | The resource in Azure. Defines Python version, plan, identity and App Settings. Contains one or more functions. Always deployed as a whole. |
| Function | A single entry point with exactly one trigger. |
| Trigger | The event that starts a function: timer, HTTP request, new blob, queue message, … |
| Hosting plan | How the Function App is billed and scaled. Flex Consumption = pay per use. |

## Timer trigger

CRON expression with **six** fields – the first one is the second:

```
{second} {minute} {hour} {day} {month} {day of week}

0 0 6 * * *        every day at 06:00:00
0 30 5 * * 1-5     Monday to Friday at 05:30:00
0 0 */6 * * *      every 6 hours
```

- Times are in **UTC** by default. Plan the schedule in UTC.
- The platform makes sure a timer does not run twice at the same time.

Compared to a SQL Agent job:

| | SQL Agent job | Timer-triggered function |
|---|---|---|
| Schedule | Yes | Yes (CRON, UTC) |
| Steps | Yes | No – one function call |
| Runs on | A specific server | Wherever the platform starts it |
| History | Job history in SSMS | Logs in Application Insights |

## Code (Python programming model v2)

`function_app.py`:

```python
import azure.functions as func

from weather_pipeline import main

app = func.FunctionApp()


@app.timer_trigger(schedule="0 0 6 * * *", arg_name="timer")
def weather_pipeline_timer(timer: func.TimerRequest) -> None:
    main()
```

- The function is a normal Python function with a decorator.
- The pipeline itself stays unchanged; the function only calls `main()`.

## Project files

| File | Purpose | In Git? |
|---|---|---|
| `function_app.py` | Entry point with the trigger | yes |
| `host.json` | Runtime settings (logging, timeout, …) | yes |
| `requirements.txt` | Packages Azure installs | yes |
| `local.settings.json` | Settings for local runs only | **no** |

Azure does not read `pyproject.toml` or `uv.lock`. Generate the requirements
from uv:

```powershell
uv export --no-dev --no-hashes --no-emit-project --output-file requirements.txt
```

Use `--output-file` instead of `> requirements.txt`: in Windows PowerShell the
redirection may write UTF-16, which the build in Azure cannot read.
Regenerate the file whenever dependencies change.

Files that must not be deployed are listed in `.funcignore` (same syntax as
`.gitignore`), e.g. `.venv`, `.env*`, `tests`, `data`, `log`,
`local.settings.json`.

Minimal `host.json`:

```json
{
  "version": "2.0"
}
```

`local.settings.json`:

```json
{
  "IsEncrypted": false,
  "Values": {
    "FUNCTIONS_WORKER_RUNTIME": "python",
    "AzureWebJobsStorage": "UseDevelopmentStorage=true",
    "RAW_URL": "abfss://raw@stweatherdevgwc.dfs.core.windows.net",
    "STAGE_URL": "abfss://stage@stweatherdevgwc.dfs.core.windows.net",
    "TARGET_URL": "abfss://target@stweatherdevgwc.dfs.core.windows.net"
  }
}
```

## What the Function App needs in Azure

- **Its own storage account for internal state** (e.g. timer locks) –
  separate from the data storage. Created automatically in the portal.
- **Managed Identity** switched on, with the role
  *Storage Blob Data Contributor* on the data storage account.
- **App Settings** `RAW_URL`, `STAGE_URL`, `TARGET_URL` – the same values as in
  `.env.azure`.

## Logging

- Everything written with `logger` goes to **Application Insights**
  automatically.
- No log file in Azure: there is no persistent local file system. File
  logging has to be switched off when running as a function.

## Local development

| Tool | Purpose |
|---|---|
| Azure Functions Core Tools | Run functions locally (`func start`) |
| VS Code extension "Azure Functions" | Create, run and deploy functions from VS Code |
| Azurite | Local emulator for the internal storage (`UseDevelopmentStorage=true`) – needed by the timer trigger |

```powershell
func --version     # check installation
func start         # run the Function App locally
```

## Deployment

- Now: manually from VS Code (extension "Azure Functions").
- Phase 6: automated via a CI/CD pipeline.

## Order of work

1. Install Core Tools, VS Code extension and Azurite
2. Create `function_app.py` and `host.json`, switch logging for Azure
3. Test locally with `func start`
4. Create the Function App in the portal, enable Managed Identity, assign the
   role, set App Settings
5. Deploy and check the first run in Application Insights