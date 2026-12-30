# Security Policy

## Supported Versions

| Version | Supported |
| :--- | :--- |
| `2.1.x` | Yes |
| `2.0.x` | Yes |
| `< 2.0.0` | No |

## Reporting a Vulnerability

Please **do not** open a public GitHub issue for security vulnerabilities.

Instead, report privately via **GitHub Security Advisories** (`Security` tab → `Report a vulnerability` on this repository). Include:
- Affected file(s), CLI command, or component
- Reproduction steps using synthetic/redacted data (never attach real cookies, tokens, or browser profiles)
- Potential impact and suggested fix (if known)

## Security Boundaries & Design Principles

- **Local-only session storage:** Browser profiles live under `profiles/` (and legacy `chatgpt/browser_profile/`), both gitignored. Never commit session data, cookies, or `config/canaries.yaml`.
- **No anti-bot / auth bypass:** `core/policy/challenge_detector.py` detects CAPTCHA, Cloudflare, WAF checkpoints, passkeys, and 2FA and pauses for manual human completion. Issues requesting bypasses are out of scope.
- **Safety gate & dry-run:** Mutating actions respect `SafetyGate` confirmation prompts and `--dry-run`.
- **Secret redaction:** `core/security/redactor.py` scrubs tokens and sensitive headers from logs, traces, failure diagnostics, and exported datasets.
- **Local dashboard binding:** `python bot.py dashboard` binds to `127.0.0.1` only.
- **Untrusted DOM/desktop envelopes:** Perceived web and UIA snapshots wrap page text inside untrusted-data boundaries to reduce prompt-injection risk.
