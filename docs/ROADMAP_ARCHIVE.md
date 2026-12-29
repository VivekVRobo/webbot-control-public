> **Archival Note:** This is a historical design roadmap preserved for context. Current architecture and coverage live in [README.md](../README.md).

# Master Implementation Plan: Universal Durability, UI Fragility Immunity & Self-Healing Architecture

## Executive Summary & System Vision
This document outlines the engineering specification to transform our multi-app web automation platform (`webb app controlling`) into a **bulletproof, self-healing, zero-crash ecosystem** across all 50+ web application bots (ChatGPT, Claude, Gemini, DeepSeek, GitHub, Notion, Canva, Midjourney, Twitter/X, Discord, etc.).

### Hard Truths Learned From 645+ Production Generations
During our 645-image production run on ChatGPT, we isolated the exact failure modes that degrade web automation at scale:
1. **IPC & Buffer Bloat (The Silent Freeze):** Calling `page.content()` inside polling loops serialized multi-megabyte HTML strings across Playwright's communication bridge every 2 seconds, exhausting Windows pipes and deadlocking Python silently.
2. **Tab Lifecycle Invariance (The Vanishing Browser):** Closing the last open tab in Chromium terminates the entire browser process on Windows. Subsequent `context.new_page()` calls crashed with `TargetClosedError`.
3. **Asyncio Loop Collision:** Re-calling `sync_playwright().start()` during connection recovery on an active event loop threw `Sync API inside asyncio loop`.
4. **State Machine Fragility (Runaway Failure Traps):**
   - Single selector lookup timeouts immediately raised fatal `UiIncompatible` and halted the engine instead of performing a simple page refresh and retry.
   - Account rate limits triggered rapid-fire failures that burned through 50+ queued jobs instead of engaging a graceful cooldown sleep.
5. **DOM Mutation Fragility:** Obfuscated Tailwind classes, React/ProseMirror unmounting, and unexpected release modals ("What's new in vX", "Stay on free plan") intercepted user inputs.

---

## Master System Architecture

```mermaid
graph TD
    Trigger["Job Trigger / Task Queue"] --> Preflight["Phase 1: Preflight & Health Probe"]
    Preflight -->|Authenticated| Sweeper["Phase 2: Universal Obstacle Sweeper<br/>(Modal, Banner & Backdrop Shredder)"]
    Preflight -->|Not Authenticated| AuthReq["AUTH_REQUIRED Halt / Operator Alert"]

    Sweeper --> LocatorEngine["Phase 3: Self-Healing Locator Waterfall<br/>1. ARIA Role & Label<br/>2. Functional Attributes<br/>3. Data-TestID & ContentEditable<br/>4. Text Heuristics<br/>5. Structural Fingerprint"]

    LocatorEngine -->|Element Found| ActionDispatch["Phase 4: Escalated Action Dispatch<br/>Standard -> Force -> Synthetic JS -> CDP Coords"]
    LocatorEngine -->|Missing| RecoverPage["Page Refresh & Route Reset"]
    RecoverPage -->|Retry <= 3| LocatorEngine
    RecoverPage -->|Exhausted| SelfHeal["Fingerprint Learning & Cache Update"]

    ActionDispatch --> InBrowserWait["Phase 5: In-Browser V8 State Monitor<br/>(Lightweight page.evaluate() - ZERO IPC Bloat)"]
    InBrowserWait -->|Rate Limit Detected| QuotaSleep["Phase 6: Smart Cooldown Sleep<br/>(Preserve Queue, Do Not Fail Jobs)"]
    InBrowserWait -->|Output Ready| HighResAcquire["Phase 7: Master Resolution Asset Pipeline<br/>(In-Memory Blob / Canvas Master Download)"]
    HighResAcquire --> JobSuccess["JOB_COMPLETED -> Sidecar Metadata -> Disk"]
```

---

## Implementation Sprints & Technical Deliverables

### Sprint 1: Core Browser & IPC Hardening (`core/browser.py`, `core/base_bot.py`)
**Objective:** Guarantee that the underlying Chromium/Brave instance and IPC communication never deadlock or terminate prematurely.

#### Task 1.1: The "N+1 Tab Invariance Rule"
- **Problem:** Chromium terminates on Windows whenever its active tab count drops to zero.
- **Implementation in `core/browser.py`:**
  - In `restart_page()` and `restart_context()`, **always create the replacement page first** before closing the previous page:
    ```python
    def restart_page(self) -> Any:
        old_page = self.page
        new_page = None
        try:
            if self.context:
                new_page = self.context.new_page()
        except Exception:
            new_page = None
        if not new_page:
            return self.start_shared() if self._is_cdp else self.start()
        if old_page:
            try:
                if not old_page.is_closed():
                    old_page.close()
            except Exception:
                pass
        self.page = new_page
        return self.page
    ```

#### Task 1.2: Mandatory In-Browser V8 Evaluation (Zero-Megabyte IPC)
- **Problem:** Calling `page.content()` or multiple `.count()` queries in tight polling loops transfers multi-megabyte payloads across the IPC socket, locking the greenlet thread.
- **Rule:** Strict ban on `page.content()` in all polling and monitoring routines.
- **Implementation:** Standardize state detection via in-browser JavaScript evaluation returning atomic string tokens (`READY`, `RATE_LIMITED`, `BUSY`, `IDLE`):
  ```python
  state_str = page.evaluate("""() => {
      const text = (document.body.innerText || '').toLowerCase();
      if (text.includes("limit resets") || text.includes("out of image creations")) return "RATE_LIMITED";
      if (document.querySelector("button[aria-label*='Stop' i]")) return "BUSY";
      if (document.querySelectorAll("article img[src*='blob:']").length > 0) return "READY";
      return "IDLE";
  }""")
  ```

#### Task 1.3: Singleton Playwright Controller
- **Problem:** Re-invoking `sync_playwright().start()` on an active thread raises `Error('It looks like you are using Playwright Sync API inside the asyncio loop')`.
- **Implementation:**
  - Wrap Playwright lifecycle so `playwright` is started once per process.
  - Recovery routines only recreate contexts (`self.context.new_page()`) or reconnect CDP sessions (`chromium.connect_over_cdp()`), never re-calling `.start()`.

#### Task 1.4: Windows Subprocess Detachment
- **Implementation:** Ensure all native browser launches (Chrome, Brave, Edge) pass:
  ```python
  creationflags = (subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP) if sys.platform == "win32" else 0
  ```
  Guarantees the browser process survives parent console terminations and background task restarts.

---

### Sprint 2: Universal Obstacle & Modal Shredder (`core/durability/autonomous_remediator.py`)
**Objective:** Prevent 70%+ of element interaction failures caused by unexpected overlays, modals, and backdrops.

#### Task 2.1: Universal Pre-Action Sweeper
- **Implementation:** Wire `AutonomousRemediator.sweep_obstacles(page)` into `BaseWebAppBot.before_action()`.
- **Dismissal Matrix:**
  - **Account & Upsell Popups:** `"Stay on free plan"`, `"Upgrade to Pro"`, `"Try Plus"`, `"Dismiss"`, `"Not now"`, `"Maybe later"`.
  - **Cookie Consent:** `#onetrust-accept-btn-handler`, `#CybotCookiebotDialogBodyLevelButtonLevelOptinAllowAll`, `button:has-text("Accept all")`.
  - **Release Notes & Onboarding:** `"What's new"`, `"Got it"`, `"Next"`, `button[aria-label*="Close" i]`.
- **Execution:** Fast non-blocking pass (200ms timeout per check) so successful runs experience zero latency.

#### Task 2.2: Non-Destructive Viewport & Scroll Unlocker
- **Problem:** Many web applications inject `overflow: hidden; pointer-events: none;` on `<body>` when a backdrop is present, freezing the bot even after closing the modal.
- **Implementation:**
  ```python
  page.evaluate("""() => {
      document.body.style.overflow = 'auto';
      document.documentElement.style.overflow = 'auto';
      const backdrops = document.querySelectorAll('[class*="backdrop"], [class*="overlay"], [aria-hidden="true"]');
      backdrops.forEach(b => {
          if (getComputedStyle(b).position === 'fixed' && !b.innerText.trim()) {
              b.remove();
          }
      });
  }""")
  ```

#### Task 2.3: 4-Tier Escalated Action Dispatcher
- **Problem:** Playwright's `locator.click()` fails with `ElementClickIntercepted` when an invisible transparent SVG or div overlaps the button.
- **Escalation Hierarchy:**
  1. **Tier 1:** Native Playwright Click (`locator.click(timeout=1500)`)
  2. **Tier 2:** Forced Click (`locator.click(force=True, timeout=1000)`)
  3. **Tier 3:** Synthetic DOM Dispatch:
     ```python
     locator.evaluate("el => el.dispatchEvent(new MouseEvent('click', {bubbles: true, cancelable: true}))")
     ```
  4. **Tier 4:** CDP Coordinate Click (Calculate bounding box `(x, y)` and dispatch raw mouse event directly via `page.mouse.click(x + w/2, y + h/2)`).

---

### Sprint 3: Resilient State Machine & Rate-Limit Engine (`core/state/`, `core/engine/`)
**Objective:** Eliminate runaway queue failures and ensure graceful backoff when third-party APIs or platforms throttle requests.

#### Task 3.1: Decoupling Transient vs Fatal Errors
- **Current Problem:** An initial `UiIncompatible` or element lookup lag was marked as a fatal condition, shutting down the entire batch engine.
- **Policy:**
  - **Fatal Immediate Halt:** Only true credentials/security blocks: `ACCOUNT_BANNED`, `AUTH_REQUIRED`, `HARDWARE_CHALLENGE`.
  - **Transient Retryable:** `UI_INCOMPATIBLE`, `TIMEOUT`, `ELEMENT_DETACHED`, `NETWORK_IDLE_TIMEOUT`.
  - **Rule:** On transient errors, mark job requeued, reload the application home URL, refresh the tab, and retry up to `max_attempts = 4`.

#### Task 3.2: Smart Quota & Rate-Limit Cooldown Engine
- **Current Problem:** When OpenAI hits the Go/Plus plan image generation limit, subsequent queued jobs fail sequentially within seconds.
- **Implementation in `JobManager`:**
  - When `RATE_LIMITED` is detected:
    1. Do **NOT** fail the job. Immediately revert it to `QUEUED`.
    2. Extract reset time from page text (e.g. *"limit resets at 3:00 PM"* or *"try again in 1 hour"*).
    3. If time is detectable, schedule an engine wake-up; if not, enter exponential backoff cooldown (e.g., sleep 30 minutes, probe 1 test prompt, resume if cleared).
    4. Provide clear terminal dashboard telemetry: `[QUOTA PAUSED: Resuming in 29m 40s]`.

#### Task 3.3: Deadlock-Proof Lease Renewal (Heartbeat Worker)
- **Problem:** During heavy 45-second DALL-E or LLM reasoning renders, if a sync thread blocks, the database lease expires, causing other workers to falsely mark the job abandoned.
- **Implementation:** Background timer thread renewing the database lease every 15 seconds independently of whether Playwright is waiting on a network request.

---

### Sprint 4: Dynamic Self-Healing Locator Vault (`core/locators/engine.py`)
**Objective:** Enable all bots to automatically discover and heal broken selectors without requiring code changes when web frontends update.

#### Task 4.1: 4-Tier Semantic Locator Waterfall
- Standardize all app bot definitions (`apps/*/bot.py`) to declare element targets as semantic tuples:
  ```python
  COMPOSER_SELECTORS = [
      ("aria-textbox", '[role="textbox"]'),
      ("id-prompt", '#prompt-textarea'),
      ("contenteditable", 'div[contenteditable="true"]'),
      ("textarea-placeholder", 'textarea[placeholder*="Ask" i]'),
      ("prosemirror", '.ProseMirror'),
  ]
  ```

#### Task 4.2: Empirical Success Ranking (`profiles/locators_cache.json`)
- Each time a selector succeeds, increment its weight in `locators_cache.json`.
- On next execution, the fastest, most reliable selector is tested first.
- If ChatGPT or Claude alters `#prompt-textarea`, the next selector in the waterfall (`[contenteditable="true"]`) automatically succeeds, updates the cache, and becomes the new primary selector.

#### Task 4.3: Structural Fingerprint Fallback
- If all text/class selectors fail, [`core/locators/fingerprint.py`](../core/locators/fingerprint.py) evaluates node topology:
  - Tag name + Parent container role + Input type + Sibling count.
  - Matches the element geometrically even if all class names and IDs have been randomized by Webpack/Vite.

---

### Sprint 5: Automated Daily Canary & Health Matrix (`scripts/canary_audit.py`)
**Objective:** Automatically verify that every bot in the fleet is healthy and operational before running multi-hundred job production runs.

#### Task 5.1: Rapid 30-Second Canary Probe
- Build `scripts/canary_audit.py`:
  - Iterates over registered applications (`--apps all` or `--apps chatgpt,claude,gemini,notion`).
  - Launches regular browser profile over CDP.
  - Checks:
    1. **Authentication State:** Valid session vs login screen.
    2. **DOM Readiness:** Composer / Input target identified.
    3. **Submit Control:** Send button enabled & clickable.
    4. **Obstacle Clearance:** Zero modal backdrops obscuring the view.
  - Generates a pass/fail diagnostic snapshot.

#### Task 5.2: Terminal & JSON Fleet Health Matrix
- Formats execution status cleanly:
  ```text
  ========================================================================
  🌐 WEB AUTOMATION FLEET HEALTH MATRIX (CANARY RUN)
  ========================================================================
  [PASS] ChatGPT       │ Auth: OK │ Composer: PASS (22ms) │ Send: PASS
  [PASS] Claude        │ Auth: OK │ Composer: PASS (45ms) │ Send: PASS
  [WARN] Gemini        │ Auth: OK │ Composer: HEALED (FP) │ Send: PASS
  [FAIL] Twitter/X     │ Auth: EXPIRED (Login Required)   │ Send: SKIP
  ========================================================================
  ```

---

## File Modification & Creation Roadmap

| Component | Target File | Action | Purpose |
| :--- | :--- | :--- | :--- |
| **Browser Core** | [`core/browser.py`](../core/browser.py) | **Enhance** | Implement N+1 Tab Invariance, Detached Windows Subprocesses, CDP auto-reconnect. |
| **Base Bot** | [`core/base_bot.py`](../core/base_bot.py) | **Enhance** | Wire Universal Obstacle Sweeper, In-Browser V8 Evaluations, and 4-tier click escalation. |
| **Remediator** | [`core/durability/autonomous_remediator.py`](../core/durability/autonomous_remediator.py) | **Enhance** | Add AI platform-specific upsell & trial popups ("Stay on free", "Upgrade"). |
| **State Machine** | [`core/engine/jobs.py`](../core/engine/jobs.py) | **Refactor** | Decouple transient UI errors from fatal stops; add Smart Quota Cooldown sleep. |
| **Locators** | [`core/locators/engine.py`](../core/locators/engine.py) | **Connect** | Connect cache vault to all bots and persist successful selectors automatically. |
| **Canary Suite** | `scripts/canary_audit.py` | **Create** | Daily 30-second multi-app preflight probe and health scorecard. |

---

## Verification & Acceptance Criteria
1. **Zero Unexpected Browser Closures:** Running a 100-chat restart loop never closes the Chromium process or throws `TargetClosedError`.
2. **Zero IPC Deadlocks:** Zero calls to `page.content()` in polling loops; memory footprint remains flat under 150 MB across 500+ generations.
3. **Autonomous Rate-Limit Handling:** When a quota limit triggers, the engine sleeps gracefully without marking a single queued job as `FAILED`.
4. **Resilient UI Adaptation:** Modifying or deleting a primary CSS selector in test fixtures triggers fallback to ARIA/fingerprint seamlessly in under 500ms.
