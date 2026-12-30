"""Unified challenge & human-handoff detector (CAPTCHA, Cloudflare, passkey/WebAuthn/biometric, 2FA, login walls).

Strictly detection + evidence capture + operator handoff — never attempts to bypass challenges.
"""
from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from core.errors import DOM_PROBE_ERRORS, PLAYWRIGHT_IO_ERRORS
from core.security.redactor import redact_text

log = logging.getLogger("core.policy.challenge_detector")

_CLOUDFLARE_URL_RE = re.compile(r"(?:__cf_chl|challenges\.cloudflare\.com|/cdn-cgi/challenge-platform)", re.IGNORECASE)
_CLOUDFLARE_TEXT_RE = re.compile(
    r"(?:just a moment\.\.\.|checking your browser before accessing|cf-turnstile|verify you are human.*cloudflare|ray id:\s*[0-9a-f]{8,})",
    re.IGNORECASE,
)
_CAPTCHA_FRAME_RE = re.compile(r"(?:recaptcha|hcaptcha|funcaptcha|arkoselabs|turnstile|geetest|datadome|captcha)", re.IGNORECASE)
_CAPTCHA_TEXT_RE = re.compile(
    r"(?:i'?m not a robot|verify you are human|complete the security check|select all images with|unusual traffic from your computer|bot verification|captcha challenge)",
    re.IGNORECASE,
)
_PASSKEY_RE = re.compile(
    r"(?:use your passkey|sign in with a passkey|insert your security key|touch your security key|webauthn|"
    r"windows hello|touch id|face id|verify with biometrics|use your device to sign in|passkey verification)",
    re.IGNORECASE,
)
_TWO_FA_RE = re.compile(
    r"(?:two[- ]factor authentication|2[- ]step verification|enter (?:the )?(?:6[- ]digit |verification |security |one[- ]time )code|"
    r"authenticator app|otp code|check your phone to approve|verify it'?s you|approve sign[- ]?in)",
    re.IGNORECASE,
)
_WAF_TEXT_RE = re.compile(
    r"(?:vercel security checkpoint|incapsula incident id)",
    re.IGNORECASE,
)
_CHECKPOINT_URL_RE = re.compile(
    r"(?:/checkpoint/continue(?:\b|\?|/)|/errors/validatecaptcha\b)",
    re.IGNORECASE,
)
_CHALLENGE_EXACT_TITLES = frozenset({
    "client challenge",
    "security checkpoint",
    "vercel security checkpoint",
    "bot verification",
    "ddos-guard",
})
_AUTH_URL_RE = re.compile(r"(?:/login\b|/signin\b|/sign-in\b|accounts\.google\.com/(?:v\d+/)?signin|/oauth/authorize)", re.IGNORECASE)


@dataclass
class ChallengeDetection:
    detected: bool
    kind: str = ""          # "cloudflare" | "waf" | "captcha" | "passkey" | "2fa" | "auth"
    pause_state: str = ""   # "paused_captcha" | "paused_passkey" | "paused_2fa" | "paused_auth"
    reason: str = ""
    guidance: str = ""
    signals: list[str] = field(default_factory=list)
    url: str = ""
    screenshot_path: str = ""
    failure_stamp: str = ""
    failure_app_id: str = ""


_GUIDANCE = {
    "cloudflare": "Open the browser window, complete the Cloudflare/Turnstile check manually, then resume or approve in the Dashboard/Telegram.",
    "waf": "Open the browser window, complete the WAF / security checkpoint manually, then resume or approve in the Dashboard/Telegram.",
    "captcha": "Open the browser window, solve the CAPTCHA manually, then resume or approve in the Dashboard/Telegram.",
    "passkey": "Complete the passkey / security key / Windows Hello / biometric prompt manually on this device, then resume.",
    "2fa": "Enter the 2FA / OTP code or approve the sign-in prompt manually, then resume.",
    "auth": "Sign in to your account manually (or run `python bot.py --account <name> login --url <url>`), then resume.",
}


def detect_text_challenge(
    *,
    url: str = "",
    title: str = "",
    text: str = "",
    frame_urls: list[str] | None = None,
    has_password_input: bool = False,
    response_headers: dict[str, str] | None = None,
) -> ChallengeDetection:
    """Pure, deterministic classifier usable across sync Playwright, async Playwright, desktop UIA, and tests."""
    u = url or ""
    t = title or ""
    body = (text or "")[:6000]
    frames = " ".join(frame_urls or [])
    blob = f"{t}\n{body}"
    hdrs = {str(k).lower(): str(v).lower() for k, v in (response_headers or {}).items()}

    # 0. Explicit CDN / WAF challenge response headers (catches empty-body HTTP 202 / 429 challenges)
    if "challenge" in hdrs.get("cf-mitigated", ""):
        return ChallengeDetection(
            detected=True, kind="cloudflare", pause_state="paused_captcha",
            reason="Cloudflare challenge response header detected",
            guidance=_GUIDANCE["cloudflare"], signals=["cf_mitigated_header"], url=u,
        )
    if any(tok in hdrs.get("x-amzn-waf-action", "") for tok in ("challenge", "captcha")):
        return ChallengeDetection(
            detected=True, kind="waf", pause_state="paused_captcha",
            reason="AWS WAF anti-bot challenge detected",
            guidance=_GUIDANCE["waf"], signals=["aws_waf_header"], url=u,
        )
    if any(tok in hdrs.get("x-vercel-mitigated", "") for tok in ("challenge", "deny")):
        return ChallengeDetection(
            detected=True, kind="waf", pause_state="paused_captcha",
            reason="Vercel Security Checkpoint challenge detected",
            guidance=_GUIDANCE["waf"], signals=["vercel_mitigated_header"], url=u,
        )

    # 1. Cloudflare / Turnstile
    if _CLOUDFLARE_URL_RE.search(u) or _CLOUDFLARE_URL_RE.search(frames) or _CLOUDFLARE_TEXT_RE.search(blob):
        sigs = []
        if _CLOUDFLARE_URL_RE.search(u):
            sigs.append("cf_url_marker")
        if _CLOUDFLARE_URL_RE.search(frames):
            sigs.append("cf_frame")
        if _CLOUDFLARE_TEXT_RE.search(blob):
            sigs.append("cf_text")
        return ChallengeDetection(
            detected=True, kind="cloudflare", pause_state="paused_captcha",
            reason="Cloudflare / Turnstile anti-bot challenge detected",
            guidance=_GUIDANCE["cloudflare"], signals=sigs, url=u,
        )

    # 1b. Generic WAF / JS client checkpoints (Amazon /checkpoint/continue, Vercel Security Checkpoint, exact-title Client Challenge)
    t_norm = t.strip().lower()
    if _CHECKPOINT_URL_RE.search(u) or _WAF_TEXT_RE.search(blob) or t_norm in _CHALLENGE_EXACT_TITLES:
        sigs = []
        if _CHECKPOINT_URL_RE.search(u):
            sigs.append("checkpoint_url_marker")
        if _WAF_TEXT_RE.search(blob):
            sigs.append("waf_text")
        if t_norm in _CHALLENGE_EXACT_TITLES:
            sigs.append("waf_title")
        return ChallengeDetection(
            detected=True, kind="waf", pause_state="paused_captcha",
            reason="WAF / security checkpoint challenge detected",
            guidance=_GUIDANCE["waf"], signals=sigs, url=u,
        )

    # 2. CAPTCHA (reCAPTCHA, hCaptcha, Arkose, DataDome, generic)
    if _CAPTCHA_FRAME_RE.search(frames) or _CAPTCHA_TEXT_RE.search(blob):
        sigs = []
        if _CAPTCHA_FRAME_RE.search(frames):
            sigs.append("captcha_frame")
        if _CAPTCHA_TEXT_RE.search(blob):
            sigs.append("captcha_text")
        return ChallengeDetection(
            detected=True, kind="captcha", pause_state="paused_captcha",
            reason="CAPTCHA human verification challenge detected",
            guidance=_GUIDANCE["captcha"], signals=sigs, url=u,
        )

    # 3. Passkey / WebAuthn / Biometrics / Windows Hello / Security Key
    if _PASSKEY_RE.search(blob):
        return ChallengeDetection(
            detected=True, kind="passkey", pause_state="paused_passkey",
            reason="Passkey / WebAuthn / biometric prompt detected",
            guidance=_GUIDANCE["passkey"], signals=["passkey_text"], url=u,
        )

    # 4. 2FA / OTP / Authenticator / Device approval
    if _TWO_FA_RE.search(blob):
        return ChallengeDetection(
            detected=True, kind="2fa", pause_state="paused_2fa",
            reason="Two-factor / OTP authentication challenge detected",
            guidance=_GUIDANCE["2fa"], signals=["2fa_text"], url=u,
        )

    # 5. Auth / Login wall (only when URL strongly signals sign-in AND password input or sign-in title present)
    if _AUTH_URL_RE.search(u) and (has_password_input or re.search(r"sign in|log in|login", t, re.IGNORECASE)):
        return ChallengeDetection(
            detected=True, kind="auth", pause_state="paused_auth",
            reason="Authentication / login screen detected",
            guidance=_GUIDANCE["auth"], signals=["login_url"], url=u,
        )

    return ChallengeDetection(detected=False, url=u)


def capture_handoff_evidence(
    page: Any,
    app_id: str,
    detection: ChallengeDetection,
    *,
    failed_dir: str | Path = Path("failed"),
) -> ChallengeDetection:
    """Captures a password-masked screenshot + diagnostics.json under failed/<app>/<stamp>/ for Dashboard & Telegram."""
    try:
        safe_app = re.sub(r"[^a-zA-Z0-9_-]", "_", (app_id or "web").lower())[:40]
        stamp = datetime.now(UTC).strftime("%Y%m%d_%H%M%S_%f")[:20]
        bundle = Path(failed_dir) / safe_app / stamp
        bundle.mkdir(parents=True, exist_ok=True)
        ss_path = bundle / "screenshot.png"
        try:
            raw_ss = page.screenshot(full_page=False, timeout=4000)
            from core.autonomous.resolver import HierarchicalResolver
            from core.autonomous.som_annotator import annotate_bytes
            pw_boxes = HierarchicalResolver._collect_password_boxes(page)
            if pw_boxes:
                annotated = annotate_bytes(raw_ss, [], output_path=ss_path, mask_boxes=pw_boxes)
                detection.screenshot_path = str(annotated.png_path)
            else:
                ss_path.write_bytes(raw_ss)
                detection.screenshot_path = str(ss_path)
        except PLAYWRIGHT_IO_ERRORS as exc:
            log.debug("HANDOFF_SS_FAILED error=%r", exc)

        diag = {
            "error_type": detection.pause_state,
            "challenge_kind": detection.kind,
            "reason": detection.reason,
            "guidance": detection.guidance,
            "signals": detection.signals,
            "url": redact_text(detection.url),
            "timestamp": datetime.now(UTC).isoformat(),
        }
        (bundle / "diagnostics.json").write_text(json.dumps(diag, indent=2), encoding="utf-8")
        detection.failure_app_id = safe_app
        detection.failure_stamp = stamp
    except OSError as exc:
        log.debug("HANDOFF_EVIDENCE_FAILED error=%r", exc)
    return detection


def detect_page_challenge(page: Any, *, capture_evidence: bool = False, app_id: str = "") -> ChallengeDetection:
    """Inspects a sync Playwright Page for anti-bot, passkey, 2FA, or login walls."""
    try:
        url = str(getattr(page, "url", "") or "")
        if not url or url == "about:blank":
            return ChallengeDetection(detected=False, url=url)
        title = ""
        try:
            title = str(page.title() or "")
        except DOM_PROBE_ERRORS as _exc:
            log.debug("Ignored error: %r", _exc)
        frame_urls: list[str] = []
        try:
            frame_urls = [str(getattr(f, "url", "") or "") for f in getattr(page, "frames", [])]
        except DOM_PROBE_ERRORS as _exc:
            log.debug("Ignored error: %r", _exc)
        text = ""
        has_pw = False
        try:
            info = page.evaluate("""() => ({
                text: document.body ? (document.body.innerText || '').slice(0, 6000) : '',
                hasPw: !!document.querySelector('input[type="password"]'),
            })""")
            text = str(info.get("text", ""))
            has_pw = bool(info.get("hasPw", False))
        except DOM_PROBE_ERRORS as _exc:
            log.debug("Ignored error: %r", _exc)
        det = detect_text_challenge(url=url, title=title, text=text, frame_urls=frame_urls, has_password_input=has_pw)
        if det.detected and capture_evidence:
            inferred_app = app_id or urlparse(url).netloc.replace(".", "_") or "web"
            capture_handoff_evidence(page, inferred_app, det)
        return det
    except Exception:  # noqa: BLE001  # boundary: fail-open on unknown page-like mock/proxy objects
        return ChallengeDetection(detected=False)


async def detect_async_page_challenge(page: Any) -> ChallengeDetection:
    """Inspects an async Playwright Page for anti-bot, passkey, 2FA, or login walls."""
    try:
        url = str(getattr(page, "url", "") or "")
        if not url or url == "about:blank":
            return ChallengeDetection(detected=False, url=url)
        title = ""
        try:
            title = str(await page.title() or "")
        except DOM_PROBE_ERRORS as _exc:
            log.debug("Ignored error: %r", _exc)
        frame_urls = [str(getattr(f, "url", "") or "") for f in getattr(page, "frames", [])]
        text = ""
        has_pw = False
        try:
            info = await page.evaluate("""() => ({
                text: document.body ? (document.body.innerText || '').slice(0, 6000) : '',
                hasPw: !!document.querySelector('input[type="password"]'),
            })""")
            text = str(info.get("text", ""))
            has_pw = bool(info.get("hasPw", False))
        except DOM_PROBE_ERRORS as _exc:
            log.debug("Ignored error: %r", _exc)
        return detect_text_challenge(url=url, title=title, text=text, frame_urls=frame_urls, has_password_input=has_pw)
    except Exception:  # noqa: BLE001  # boundary: fail-open on unknown page-like mock/proxy objects
        return ChallengeDetection(detected=False)
