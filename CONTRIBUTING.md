# Contributing to WebBot Control

Thanks for helping improve `webbot-control`! Contributions of all sizes are welcome — especially live verification and selector fixes for adapters in `apps/`.

---

## Development Setup

```bash
git clone https://github.com/VivekVRobo/webbot-control-public.git
cd webbot-control-public
python -m venv .venv
# Linux/macOS: source .venv/bin/activate
# Windows PowerShell: .venv\Scripts\Activate.ps1

pip install -e ".[dev,ui]" httpx
python -m playwright install chromium
```

### Verify Your Changes

```bash
# Deterministic Tier A suite (matches CI; single line works in PowerShell, bash, and zsh)
pytest -m "not live_public and not live_canary and not live_desktop" --ignore=tests/test_131_apps_30_complex_tasks.py --ignore=tests/test_all_131_apps_deep_reasoning.py --ignore=tests/test_massive_fleet_60_tests_per_app.py -q

# Lint (enforced in CI — zero unapproved findings)
ruff check .

# Exact 1:1 registry alignment check (apps == APP_CAPABILITIES == SERVICE_POLICIES)
python -c "
from apps.registry import registry
from core.runtime.capabilities import APP_CAPABILITIES
from core.policy.rate_limiter import SERVICE_POLICIES
registry.discover_all()
apps = {a['app_id'] for a in registry.list_apps()}
assert apps == set(APP_CAPABILITIES), apps ^ set(APP_CAPABILITIES)
assert apps == set(SERVICE_POLICIES), apps ^ set(SERVICE_POLICIES)
print(f'Registry aligned: {len(apps)} apps')
"
```

---

## Ethical Guidelines & Security

1. **No anti-bot bypass PRs:** Do not submit CAPTCHA solvers, Turnstile/WAF bypasses, credential-stuffing flows, or fingerprint-spoofing evasion libraries. Challenge handling must remain detect-and-pause for human handoff (`core/policy/challenge_detector.py`).
2. **Never commit sessions or secrets:** Keep `profiles/`, `chatgpt/browser_profile/`, `config/canaries.yaml`, `data/*.db`, `failed/`, and `.env` out of commits.
3. **Use synthetic fixtures in tests:** Never embed real API keys, emails, account names, cookies, or personal conversation URLs in tests, scripts, or docs.
4. **Keep platform code guarded:** Gate Windows-only imports (`pywinauto`, `win32gui`, `win32process`, `msvcrt`, `ctypes.windll`/`wintypes`) behind `sys.platform == "win32"` / `os.name == "nt"` or lazy imports inside functions so Linux/macOS imports stay clean.

---

## Verifying or Adding an App Adapter

Current coverage status:
- **Core engine:** Deterministic test suite verified in CI
- **23 public adapters** are checked by the weekly read-only workflow. The [dated matrix](docs/ADAPTER_STATUS.md) records results, including blocked checks and errors.
- **108 signed-in adapters** require opt-in local checks. Five were previously reported as tested locally. Keep local evidence separate from the public run.

### Updating an existing adapter's selectors
1. Confirm selector drift using a read-only check (`python scripts/canary_batch_audit.py --apps <app_id> --headless` or a local `config/canaries.yaml`).
2. Keep edits scoped to `apps/<category>/<app_id>/selectors.py` and `adapter.py`.
3. Prefer accessible, resilient selectors (`role`, `aria-label`, `data-testid`, placeholder) over brittle hashed CSS classes.
4. Open a PR using the `Adapter Verification / Selector Fix` issue template notes (site URL checked, date verified, public vs signed-in, read-only test result). Never attach raw cookies or unredacted screenshots containing private data.

### Adding a new adapter
1. Choose a new app ID and category that work as Python package names. Run the generator from an editable checkout.
   ```bash
   python bot.py scaffold --app example_app --category productivity --name "Example App" --url "https://example.com"
   ```
   The generator creates a starter package under `apps/<category>/<app_id>/`. It refuses an existing destination or an app ID used in another category. Edit the generated files directly after the first run.
2. Customize the selectors and actions, then test the health check with a synthetic page. Add matching entries in **both** `core/runtime/capabilities.py` (`APP_CAPABILITIES`) and `core/policy/rate_limiter.py` (`SERVICE_POLICIES`) so the 1:1 registry check passes.
3. Confirm `python bot.py list` and the deterministic test suite pass.

> **Note on `chatgpt/`:** The standalone `chatgpt/` engine (67 files) is maintenance-only for legacy scripts and backwards compatibility (`cli/commands/apps.py` reads its DB only for `--reconcile-stale`). New ChatGPT features belong in `apps/ai/chatgpt/`.

---

## CLI Structure (`bot.py` + `cli/`)

`bot.py` is now a thin backwards-compatible entrypoint shim (`webbot = "bot:main"`) delegating to the modular `cli/` package:
- `cli/parser.py` — `build_parser()` and shared flag definitions
- `cli/helpers.py` — logging setup, clipboard helper, code-block extraction
- `cli/main.py` — subcommand dispatcher across the 5 domain modules
- `cli/commands/apps.py` — `list`, `scaffold`, `doctor`, `login`, `run`, `reset-profile`
- `cli/commands/workflows.py` — `chain`, `workflow`, `batch`, `mission`, `unified`
- `cli/commands/autonomous.py` — `inspect`, `auto`, `do`, `swarm`, `code-heal`
- `cli/commands/ops.py` — `dashboard`, `mcp`, `telegram-relay`, `desktop`
- `cli/commands/evolution.py` — `learn`, `repair`

---

## Pull Request Checklist

- [ ] No secrets, tokens, cookies, browser profiles, or personal paths in the diff
- [ ] `apps/`, `APP_CAPABILITIES`, and `SERVICE_POLICIES` remain aligned 1:1
- [ ] Deterministic Tier A pytest suite passes
- [ ] Any new behavior includes unit tests using mock/offline fixtures
- [ ] Respects ethical no-bypass stance and existing `SafetyGate` defaults

## Release checks

Check the dependency audit summary, including advisories without a published fix. Scanner errors fail the job. Findings remain advisory and generate an Actions warning.

A release tag must match the version in `pyproject.toml` with a leading `v`. The release workflow publishes through the GitHub environment `pypi`. For an `invalid-publisher` error, check the following fields in the project's PyPI publishing settings, or in the pending publisher settings for a first release.

| PyPI field | Expected value |
| --- | --- |
| Project | `webbot-control` |
| Owner | `VivekVRobo` |
| Repository | `webbot-control-public` |
| Workflow filename | `release.yml` |
| Environment | `pypi` |

See [PyPI's troubleshooting guide](https://docs.pypi.org/trusted-publishers/troubleshooting/). A GitHub release alone does not confirm that the distribution reached PyPI.
