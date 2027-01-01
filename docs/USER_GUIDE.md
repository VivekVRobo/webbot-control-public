# User Guide — Running WebBot Control on Your PC

Complete step-by-step setup for **Windows**, **macOS**, and **Linux** users. Everything runs **locally on your machine** — no external backend, no shared credentials, and no bundled browser profiles.

---

## 1. Prerequisites

- **Python `3.11`, `3.12`, or `3.13`** (`python --version` or `python3 --version`)
- **Git** (`git --version`)
- **Browser:** Chrome is the default. The installation steps below also install Playwright Chromium, which you can select explicitly for automation.

---

## 2. Installation (Fresh PC)

### Windows (PowerShell)
```powershell
git clone https://github.com/VivekVRobo/webbot-control-public.git
cd webbot-control-public
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -e ".[dev,ui]" httpx
python -m playwright install chromium
python bot.py list
```

### macOS (Terminal)
```bash
git clone https://github.com/VivekVRobo/webbot-control-public.git
cd webbot-control-public
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev,ui]" httpx
python -m playwright install chromium
python bot.py list
```

### Linux (Ubuntu / Debian)
```bash
git clone https://github.com/VivekVRobo/webbot-control-public.git
cd webbot-control-public
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev,ui]" httpx
python -m playwright install chromium
python -m playwright install-deps chromium
python bot.py list
```

> **Tip:** Installing the package also exposes the `webbot` CLI command (`webbot --help`, `webbot list`), equivalent to `python bot.py ...`.

### Optional Feature Extras
| Extra | Command | Purpose |
| :--- | :--- | :--- |
| Core only | `pip install -e .` | Runtime browser engine, CLI, workflows, MCP server |
| UI & Dashboard | `pip install -e ".[ui]"` | FastAPI local dashboard (`127.0.0.1`), Rich, Typer |
| LLM Grounding | `pip install -e ".[llm]"` | Optional OpenAI / Gemini SDKs + `httpx` |
| Desktop UIA | `pip install -e ".[desktop]"` | **Windows only** native desktop app control (`pywinauto`) |
| Dev & Tests | `pip install -e ".[dev]"` | `pytest`, `pytest-asyncio`, `ruff`, `httpx2` |

---

## 3. First Health Check (Offline)

```bash
python bot.py doctor --system
```

Prints detected browsers (Chrome / Brave / Edge), registered adapter count (`131`), and local trace KPIs without touching the internet or logging into any site.

---

## 4. How Profiles & Login Work on Your PC

WebBot Control never stores or uploads credentials. Browser sessions live locally in gitignored folders:

- **Default shared profile:** `profiles/shared/default/` (sign in once, reused across adapters)
- **Named accounts:** pass `--account work` or `--account personal` → `profiles/shared/<name>/`
- **Isolated per-app profile:** pass `--isolated` → `profiles/<app_id>/<account>/`
- **Browser choice:** pass `--browser chrome`, `--browser brave`, or `--browser edge`.

To launch Playwright Chromium, put `--browser chromium` after `inspect`, `auto`, `do`, `chain`, `workflow`, `batch`, `campaign` or `mission resume`. The global option, native login, adapter `run` and `reset-profile` still use installed browsers.

Chrome and Chromium use the same shared profile by default. For the [offline browser demo](../README.md#quickstart-fresh-pc), `--isolated` selects a separate per-app profile and avoids attaching to a running shared browser.

### Sign in manually to a site you own
```bash
# Opens a normal browser window with zero Playwright automation hooks
python bot.py login --url https://github.com/login
```
Complete sign-in (SSO, passkey, or 2FA) in the open window, then press **Enter** in the terminal to save the session locally.

### Reset a broken or logged-out profile
```bash
python bot.py reset-profile --account default --browser chrome
```

---

## 5. Everyday Workflows

### Zero-adapter task on any public URL
```bash
python bot.py do https://en.wikipedia.org "search Python programming" --browser chromium --isolated --headless --dry-run
```
- `--dry-run` blocks mutating actions via `SafetyGate`.
- Add `--save-workflow workflows/learned/<name>.yaml` to save verified steps for deterministic replay.

### Run a registered adapter
```bash
python bot.py wikipedia search "Python" --headless
python bot.py chatgpt send "Explain recursion in 2 sentences" --account default
```

### Run a sequence of actions

`webbot chain --help` lists the actions and their arguments. An unknown action or a missing trailing argument stops the command before the browser starts.

Each step must succeed before the next one runs. On a pause, cancellation or failure (including a timeout), `chain` reports the step ID and state on stderr and exits with code 1. It does not retry or undo earlier actions. Check what already happened before running the chain again.

### Run YAML workflows & batches

Use the installed CLI to inspect a template before running it.

```bash
webbot workflow wikipedia_search --preview
```

The JSON shows the app, variable names and steps in declaration order. Each step includes its ID, action and extraction type. The preview reads local YAML and stops before opening a browser or creating a mission. It cannot verify live selectors or predict which branches will run. A matching template in the current directory’s `workflows/` folder overrides the bundled example.

Omit `--preview` to run the workflow. Use `batch` for multiple inputs.

```bash
python bot.py workflow wikipedia_search --var query="Playwright"
python bot.py batch wikipedia_search --input jobs.csv --workers 2 --failure-budget 5
```

Repeat `--var key=value` for each workflow input. Use `--var key=` for an empty value. Only the first `=` separates the key from the value. If you repeat a key, the last value wins. Both preview and execution reject a missing `=` or a blank key before opening a browser.

The run header shows the variable count. Shell history and workflow results can still contain input values.

For `batch`, supply a UTF-8 CSV with unique, nonblank column names and one row per job, or a JSON object or array of objects. UTF-8 files with a byte order mark are supported. Each CSV row must match the header width. Leave a field empty by keeping its delimiter.

A header-only CSV or an empty JSON array stops the command before it opens a browser. A malformed row also stops the entire batch, even when earlier rows are valid. To run one job with the template defaults, use `workflow` or pass `[{}]` as the JSON input.

Each row overrides the template defaults independently. For example, `[{"query":"Playwright"}, {}, {"query":""}]` runs `wikipedia_search` with `Playwright`, then the template's default query, then an empty string. An empty CSV field also overrides the default.

### Local operator dashboard & MCP server
```bash
# Local-only FastAPI dashboard (127.0.0.1)
python bot.py dashboard --port 8765

# Stdio JSON-RPC MCP server for AI clients
python bot.py mcp
```

#### Copy-Paste MCP Client Config (Claude Desktop / Cursor / VS Code)
Replace `/abs/path/to/webbot-control-public` with your local clone path (use `.venv\Scripts\python.exe` on Windows or `.venv/bin/python` on macOS/Linux):

```json
{
  "mcpServers": {
    "webbot-control": {
      "command": "/abs/path/to/webbot-control-public/.venv/bin/python",
      "args": ["/abs/path/to/webbot-control-public/bot.py", "mcp"],
      "cwd": "/abs/path/to/webbot-control-public"
    }
  }
}
```

### Windows-only native desktop control
```powershell
pip install -e ".[desktop]"
python bot.py desktop list
python bot.py desktop inspect "Notepad"
```

### Authenticated canary config (optional)
```bash
cp config/canaries.example.yaml config/canaries.yaml
# Edit config/canaries.yaml locally (gitignored) with your own account names
pytest -m live_canary -v
```

---

## 6. Environment Variables

Copy [.env.example](../.env.example) to `.env` (gitignored) or set variables in your shell. All are optional:

| Variable | Used By | Purpose |
| :--- | :--- | :--- |
| `OPENAI_API_KEY` | `core/autonomous/providers.py` | Optional Tier-4 OpenAI grounding (needs `.[llm]`) |
| `GEMINI_API_KEY` | `core/autonomous/providers.py` | Optional Tier-4 Gemini grounding (needs `.[llm]`) |
| `WEBBOT_DASHBOARD_TOKEN` | `core/server/dashboard.py` | Optional auth token for `127.0.0.1` dashboard API |
| `WEBBOT_WEBHOOK_URL` | `core/notifications/notifier.py` | Optional Discord/Slack webhook alerts |
| `WEBBOT_CANARY_NOTIFY` | `tests/benchmarks/live_canary_suite.py` | Set to `1` to notify on failed live canaries |
| `TELEGRAM_BOT_TOKEN` / `TELEGRAM_CHAT_ID` | `core/notifications/telegram_relay.py` | Optional two-way Telegram bot relay (restricted to `TELEGRAM_CHAT_ID`) |
| `CHATGPT_BROWSER` / `CHATGPT_BROWSER_PATH` | `chatgpt/config.py` | Optional overrides for legacy standalone `chatgpt/` engine |
| `PROMPTS_BATCH_PATH` / `PROMPTS_BATCH_PATHS` / `PROMPTS_TOPIC` | `chatgpt/config.py` | Optional batch input overrides for standalone `chatgpt/` scripts |

> **Note on `chatgpt/`:** `chatgpt/` is an older standalone engine (`chatgpt/README.md`) kept alongside the unified `bot.py` CLI. For normal use, prefer `python bot.py ...`.

---

## 7. Running Tests (Windows, macOS, Linux)

```bash
# Tier A — deterministic offline suite (single line works in PowerShell, bash, and zsh)
pytest -m "not live_public and not live_canary and not live_desktop" --ignore=tests/test_131_apps_30_complex_tasks.py --ignore=tests/test_all_131_apps_deep_reasoning.py --ignore=tests/test_massive_fleet_60_tests_per_app.py -q

# Lint (matches CI)
ruff check .

# Tier B — opt-in live public perception check
pytest -m live_public -v
```

---

## 8. Troubleshooting

| Symptom | Fix |
| :--- | :--- |
| Linux error launching Chromium (`libnss3.so`, `libatk`, etc.) | Run `python -m playwright install-deps chromium`. |
| Site pauses on Cloudflare / CAPTCHA / 2FA / passkey | **Expected behavior.** This project never bypasses anti-bot or auth challenges. Open the browser headed (drop `--headless`), complete the prompt manually, and resume. |
| `Profile '...' is locked by another process` | Close any running Chromium window using that profile, or use `--account <other_name>` / `--isolated`. |
| `python: command not found` on macOS/Linux | Use `python3` when creating the venv; inside the activated venv `python` works. |
| `Native desktop backend ... is not available` | `core/desktop/` requires Windows + `pip install -e ".[desktop]"`. Browser automation works on all OSes. |
| PowerShell `ParserError` pasting multi-line `pytest` | Use the single-line `pytest` command above (bash `\` continuations do not work in PowerShell). |
| Selector no longer matches a page | Run `python scripts/canary_batch_audit.py --apps <app_id> --headless` to confirm drift and see [CONTRIBUTING.md](../CONTRIBUTING.md). |
