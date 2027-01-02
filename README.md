# WebBot Control

[![CI](https://github.com/VivekVRobo/webbot-control-public/actions/workflows/ci.yml/badge.svg)](https://github.com/VivekVRobo/webbot-control-public/actions/workflows/ci.yml)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue.svg)](https://www.python.org/downloads/)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)
[![M8ven Score](https://m8ven.ai/badge/mcp/vivekvrobo-webbot-control-public-72vaj4?v=361e7fcc36e2c9cc5029cdffcc8d8f9e)](https://m8ven.ai/mcp/vivekvrobo-webbot-control-public-72vaj4?s=readme)

Local-first, self-healing web application automation runtime powered by Playwright, plus a 131-app adapter catalog, zero-adapter autonomous planner, workflow engine, MCP server, and opt-in Windows desktop UI Automation support.

> **Adapter coverage** · 131 registered adapters. The public check covers 23 sites. The other 108 require sign-in and are outside that run.

---

## Quickstart (Fresh PC)

```bash
git clone https://github.com/VivekVRobo/webbot-control-public.git
cd webbot-control-public
python -m venv .venv
# Windows PowerShell: .venv\Scripts\Activate.ps1   |   macOS/Linux: source .venv/bin/activate
pip install -e ".[dev,ui]" httpx
python bot.py workflow wikipedia_search --preview
```

The preview works offline, even before you install Chromium. It prints a JSON outline of five steps. Look for `type_query`, `submit_search`, and the two text extractions. It leaves Wikipedia untouched and omits variable values, selectors and action targets.

Next, try a real browser locally. This example opens a small HTML page from the command line and reads its heading. It needs no website or login.

```bash
python -m playwright install chromium
# Linux only: python -m playwright install-deps chromium
webbot chain offline_demo navigate "data:text/html,<h1>WebBot ready</h1>" scrape h1 --browser chromium --headless --isolated
python bot.py list
```

Look for `Extracted: WebBot ready`. The demo uses a separate local profile for `offline_demo`. Chrome remains the default for browser commands. To use the Chromium build installed above, put `--browser chromium` after a [supported subcommand](docs/USER_GUIDE.md#4-how-profiles--login-work-on-your-pc).

Need full Windows/macOS/Linux setup, login/profile flow, env vars, or troubleshooting? See **[docs/USER_GUIDE.md](docs/USER_GUIDE.md)** and **[.env.example](.env.example)**.

Useful next commands:

```bash
# Offline audit of DB state, locks, browsers, traces, and dependencies
python bot.py doctor --system

# Run a zero-adapter goal on any public URL (dry-run blocks mutating actions)
python bot.py do https://en.wikipedia.org "search Python programming" --browser chromium --isolated --headless --dry-run
```

To create a new adapter, follow the [contributor guide](CONTRIBUTING.md#adding-a-new-adapter). The scaffold command writes starter files into the checkout.

---

### Example Output (Fresh Clone, Live Run)

```text
$ python bot.py doctor --system
{"registered_apps": 131, "browsers": {"chrome": "...", "brave": "...", "edge": "..."}}

$ python bot.py do https://en.wikipedia.org "search Python programming" --headless --dry-run
{"success": true, "status": "completed", "final_url": "https://en.wikipedia.org/wiki/Python_(programming_language)", "plan_saved_to": null}

$ python bot.py workflow wikipedia_search --var query=Playwright --headless
Mission completed | Jobs: 1/1 completed
  text: Playwright
  text: A playwright or dramatist is a person who writes a script for plays...
```

## Coverage Transparency

All 131 registered adapters under `apps/` implement the shared `BaseWebAppBot` contract and stay aligned 1:1 with `core/runtime/capabilities.py` (`APP_CAPABILITIES`) and `core/policy/rate_limiter.py` (`SERVICE_POLICIES`), enforced in CI.

| Tier | Scope | Verification Method |
| :--- | :--- | :--- |
| **Core Engine** | Runtime, state store, planner, verifier, safety gate, challenge detector, MCP server | Deterministic pytest suite (CI Tier A) |
| **Signed-in (108)** | Local opt-in checks only | Five were previously reported as tested locally. The public report cannot establish their current status. Use `pytest -m live_canary` with `config/canaries.yaml`. |
| **Live Public (23)** | Public unauthenticated sites (`auth_req=False`) | Weekly canary (`scripts/canary_batch_audit.py --public-only --limit 0`); **2026-12-29 CI `ubuntu-latest`:** `17 ok`, `5 cloudflare_blocked`, `1 error` (`behance` HTTP failure) — `0` selector drift |

See [docs/ADAPTER_STATUS.md](docs/ADAPTER_STATUS.md) for the dated snapshot and [CONTRIBUTING.md](CONTRIBUTING.md) for how to mark or refresh an adapter against a live site.

---

The weekly check saves the report even when a site fails. Errors, unexpected logins, selector drift or zero successful checks fail the run. A challenge is reported separately. A repeated selector failure with the same affected apps does not generate another issue comment.

## Ethical Use & No-Bypass Stance

`webbot-control` is built strictly for **user-authorized automation** on websites and accounts you own or have permission to access.

- **No CAPTCHA / anti-bot bypass:** When the engine encounters Cloudflare, Turnstile, WAF checkpoints, CAPTCHAs, passkeys/WebAuthn, or 2FA prompts (`core/policy/challenge_detector.py`), it **pauses and hands control back to a human operator** with a password-masked diagnostic snapshot. It never solves, evades, or bypasses anti-bot protections or access controls.
- **No bundled credentials or sessions:** This repository ships zero cookies, profiles, tokens, or account data. Browser profiles live locally under `profiles/` (gitignored), and `config/canaries.yaml` is gitignored.
- **Rate limits & safety gate:** Per-app cooldowns (`SERVICE_POLICIES`), dry-run mode (`--dry-run`), and irreversible-action confirmation prompts are built in. Respect target sites' Terms of Service and rate limits.
- **Session consistency helpers:** `core/stealth/` contains `HumanMovement` (paced pointer/keystroke helpers) and an **opt-in** `StealthInjector` (`stealth=False` by default) that only normalizes `navigator.webdriver` — zero plugin/permission/language/User-Agent spoofing. They are not anti-bot bypasses and will not defeat site challenges.

---

## Architecture Overview

```text
webbot-control/
├── bot.py                 # Thin backwards-compatible CLI shim (`webbot = "bot:main"`)
├── cli/                   # Modular CLI package (parser, helpers, 5 domain command modules)
├── apps/                  # 131 categorized web app adapters + dynamic registry.py
├── core/
│   ├── autonomous/        # Zero-adapter page perceiver, SoM annotator, resolver, planner, verifier
│   ├── auth/              # Local profile vault (profiles/) & cross-platform advisory profile locks
│   ├── desktop/           # Optional Windows UI Automation backend (lazy win32 imports)
│   ├── durability/        # Recovery engine, obstacle cleanup, autonomous remediation
│   ├── engine/            # Action chains, workflow compiler, mission runner, unified orchestrator
│   ├── learning/          # Trajectory logging, bandit selection, eval-gated policy evolution
│   ├── locators/          # Multi-tier fallback locators & structural fingerprinting
│   ├── server/            # Local FastAPI dashboard (dashboard.py) & stdio MCP server (mcp_server.py)
│   ├── notifications/     # Windows toast, webhook (httpx), opt-in Telegram relay hooks
│   ├── policy/            # Rate limiter, SafetyGate, detect-and-pause ChallengeDetector
│   ├── repair/            # Sandboxed branch-gated code-repair workbench
│   ├── runtime/           # Contracts, ExecutionContext, 1:1 APP_CAPABILITIES registry
│   ├── security/          # Log/trace/dataset secret redactor
│   ├── state/             # SQLite mission/job/checkpoint/event store
│   └── stealth/           # Paced input & basic Playwright session consistency helpers
├── chatgpt/               # Dedicated multi-capability ChatGPT engine & CLI
├── config/                # canaries.example.yaml (copy to gitignored canaries.yaml)
├── docs/                  # USER_GUIDE.md, ADAPTER_STATUS.md & archived roadmap notes
├── scripts/               # Canary audit & benchmark utilities
├── workflows/             # YAML templates + public-site learned workflow recipes
└── tests/                 # Unit, contract, adversarial, and opt-in live benchmark suites
```

### Platform Support

- **Browser automation (`core/`, `apps/`, `chatgpt/`):** Python 3.11+ on Linux, macOS, and Windows (Chrome, Brave, Edge, or Playwright Chromium).
- **Native desktop UI Automation (`core/desktop/`):** Windows only (`pip install -e ".[desktop]"`). All Windows libraries (`pywinauto`, `pywin32`, `ctypes.windll`, `msvcrt`) are guarded and lazily imported so non-Windows imports succeed cleanly.

---

## Optional Extras

```bash
pip install -e ".[llm]"      # openai, google-genai, httpx
pip install -e ".[ui]"       # fastapi, uvicorn, rich, typer (dashboard & CLI UX)
pip install -e ".[desktop]"  # pywinauto (Windows only)
pip install -e ".[dev]"      # pytest, pytest-asyncio, ruff, httpx2
```

---

## Common Commands

| Command | Purpose |
| :--- | :--- |
| `python bot.py list` | List all 131 discovered web app adapters |
| `python bot.py doctor --system` | Fast offline diagnostic (DB, locks, browsers, traces, deps) |
| `python bot.py login --url <url>` | Open a regular browser window to sign in manually |
| `python bot.py <app> send "<prompt>"` | Run an action against a registered adapter |
| `python bot.py do <url> "<goal>"` | Zero-adapter multi-step planner with optional `--save-workflow` |
| `python bot.py workflow <name> --var k=v` | Execute a YAML workflow template |
| `python bot.py batch <name> --input file.csv` | Run concurrent batch workflows with `--failure-budget` |
| `python bot.py dashboard --port 8765` | Local-only FastAPI operator dashboard (`127.0.0.1`) |
| `python bot.py mcp` | Stdio JSON-RPC MCP tool server |
| `python bot.py desktop list` | List visible desktop windows (Windows only) |
| `python bot.py learn status` | Inspect reward traces, bandits, and policy versions |
| `python bot.py repair scan` | Triage recorded failure clusters into repair candidates |

---

The installed package includes 23 example workflows. Commands look for local `workflows/` files first when names overlap. New local recordings are excluded from the published examples.

## Resumable campaigns

Use a JSON array, JSONL file or CSV with a goal and URL per row. Pass `--url` or a registered `--app` to supply a default URL. The planner executes the goal on the target page. Naming an app selects its browser profile and rate policy. A prompt alone does not guarantee an app-specific generation workflow.

```json
[
  {"id": "table", "url": "https://example.org/reports", "goal": "extract table"},
  {"id": "plot", "url": "https://example.org/plots", "goal": "extract text", "image_selector": "img#chart", "expected_ratio": "16:9", "min_bytes": 1024}
]
```

Replace the example URLs and selector with a permitted page. Start with a dry run to check the manifest and policy locally. This step does not test the website.

```bash
python bot.py campaign --manifest jobs.json --dedup --dry-run
python bot.py campaign --manifest jobs.json --dedup --max-per-session 15
python bot.py campaign --manifest jobs.json --dedup --resume --mission-id MISSION_ID
```

- `--count` limits input rows. `--max-per-session` rotates tabs within the same browser context. A new tab can still restore the previous conversation.
- `image_selector` requires one image and enables validated capture. Use `require_artifact: true` in JSON to require a file from a download or supported media surface. Text-only jobs can finish without files.
- `--dedup` compares outputs against this campaign's committed artifacts using SHA-256 and image similarity. Near matches may need human review. Missing, invalid and duplicate outputs count as failures. Inspect `items` for this invocation and the totals for the whole campaign.
- Resume with the original rows, app and dedup setting. A live lease keeps the campaign running. After lease expiry, only read-only extraction jobs can automatically repeat. `--max-retries` defaults to two additional attempts. Use `--retry-failed` with resume to retry failed extractions.
- A challenge requires human intervention. A navigation returning HTTP 429 pauses the job until its cooldown expires and you resume. If a write might already have happened, inspect the remote state. Use `--skip-reviewed JOB_ID` on resume to record that uncertain job as failed and continue without repeating the action.

## Reading dynamic pages

Replace the sample URLs and endpoint with ones you have permission to read.

```bash
python bot.py do https://example.org/feed "scroll collect 30" --headless
python bot.py do https://example.org/dashboard "extract api_json" --observe-json /api/orders --headless
```

`scroll collect N` reads up to N items (1–1,000, default 100) from overlapping
viewports. It deduplicates recycled rows using IDs, positions, links or text.
Rows without stable identifiers can collapse if their text matches. Check
`item_count` and `stop_reason` in `extracted_data`. The command stops after
40 viewports or three idle reads at the bottom, and pauses on detected
challenges, including during saved workflow replay.

JSON observation is off by default. `--observe-json` listens to existing
main-frame fetch/XHR traffic on the original scheme, host, port and exact path.
All query variants of that path match. It keeps up to eight successful JSON
objects or arrays in memory and clears them on navigation and exit. Redirects,
compressed bodies, missing lengths and bodies over 256 KiB are skipped.
If nothing qualifies, extraction reports a failure.

Observation disables workflow caching, saving and trajectory learning for that
run. The observer omits request headers and URLs and masks common secrets.
The printed payload can still include personal data. Review it before sharing.

## Running Tests

```bash
# Deterministic CI test suite (Tier A — single line works in PowerShell, bash, and zsh)
pytest -m "not live_public and not live_canary and not live_desktop" --ignore=tests/test_131_apps_30_complex_tasks.py --ignore=tests/test_all_131_apps_deep_reasoning.py --ignore=tests/test_massive_fleet_60_tests_per_app.py -q

# Opt-in live public perception smoke suite (Tier B)
pytest -m live_public -v

# Opt-in live authenticated canaries (requires your own config/canaries.yaml)
pytest -m live_canary -v
```

---

## Security

See [SECURITY.md](SECURITY.md) for vulnerability reporting and security boundaries.

## Contributing

Live selector checks and fixes are welcome. Read [CONTRIBUTING.md](CONTRIBUTING.md) before opening a pull request.

## License

Released under the [MIT License](LICENSE).
