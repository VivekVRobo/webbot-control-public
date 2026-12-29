"""
ChatGPT Browser Profile Manager / Login Tool
Connects to or launches visible Chrome, Brave, or Edge using your regular browser profile
with remote debugging enabled so you can sign in interactively as a human user.
"""
from __future__ import annotations

import argparse
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

# Ensure repo root is on sys.path when invoked directly as a script
HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from playwright.sync_api import sync_playwright

from chatgpt.engine.browser import resolve_browser_launch_args
from chatgpt.engine.selectors import ChatGPTSelectors
from chatgpt.engine.session import SessionManager

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")


def is_cdp_available(port: int = 9222) -> bool:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/json/version", timeout=1.5) as resp:
            return resp.status == 200
    except (urllib.error.URLError, OSError, TimeoutError):
        return False


def parse_args():
    parser = argparse.ArgumentParser(description="Log in to ChatGPT using regular browser profile.")
    parser.add_argument("--browser", choices=["chrome", "brave", "edge", "msedge", "chromium"], default="brave",
                        help="Browser engine to use (chrome, brave, edge). Default: brave.")
    parser.add_argument("--port", type=int, default=9222,
                        help="Remote debugging port (default: 9222).")
    parser.add_argument("--profile", type=str, default=None,
                        help="Custom path to browser profile directory (or 'system' to use regular browser profile).")
    parser.add_argument("--isolated", action="store_true",
                        help="Force using an isolated test profile instead of regular profile.")
    parser.add_argument("--url", type=str, default="https://chatgpt.com/",
                        help="Initial URL to open (default: https://chatgpt.com/).")
    return parser.parse_args()


def main():
    args = parse_args()
    browser_choice = "edge" if args.browser == "msedge" else args.browser
    port = args.port

    print("=" * 72)
    print("🚀 CHATGPT BROWSER MANAGER — REGULAR BROWSER PROFILE")
    print(f"   Browser: {browser_choice.upper()}")
    print(f"   CDP Debugging Port: {port}")
    print("=" * 72)

    # Step 1: Check if browser is already running with remote debugging port
    if not is_cdp_available(port):
        launch_kwargs = resolve_browser_launch_args(browser_choice)
        exe_path = launch_kwargs.get("executable_path")
        if not exe_path or not Path(exe_path).exists():
            candidates = [
                r"C:\Program Files\BraveSoftware\Brave-Browser\Application\brave.exe",
                r"C:\Program Files\Google\Chrome\Application\chrome.exe",
                r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
            ]
            exe_path = next((c for c in candidates if Path(c).exists()), None)

        if not exe_path:
            print(f"[ERROR] Could not find executable for browser '{browser_choice}'.")
            return 1

        print(f"[*] Launching native {browser_choice.capitalize()} directly with regular profile...")
        print(f"    Executable: {exe_path}")

        cmd = [exe_path, f"--remote-debugging-port={port}", args.url]
        if args.isolated:
            prof_dir = str(HERE / "browser_profile")
            cmd.insert(1, f"--user-data-dir={prof_dir}")
            print(f"    Profile: Isolated ({prof_dir})")
        else:
            print("    Profile: REGULAR EVERYDAY BROWSER PROFILE (Zero Automation Banner)")

        creationflags = (subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP) if sys.platform == "win32" else 0
        subprocess.Popen(cmd, creationflags=creationflags)
        print("[*] Waiting for browser to initialize...")
        for _ in range(25):
            time.sleep(0.4)
            if is_cdp_available(port):
                break
        else:
            print(f"[WARN] Port {port} did not respond yet. Please check the browser window.")

    # Step 2: Attach via CDP to verify and report status
    if is_cdp_available(port):
        print(f"\n[OK] Connected to {browser_choice.capitalize()} on port {port} via CDP!")
        with sync_playwright() as p:
            try:
                browser = p.chromium.connect_over_cdp(f"http://127.0.0.1:{port}")
                ctx = browser.contexts[0] if browser.contexts else browser.new_context()

                # Find or open ChatGPT tab
                target_page = None
                for pg in ctx.pages:
                    if "chatgpt.com" in pg.url:
                        target_page = pg
                        break

                if not target_page:
                    target_page = ctx.new_page()
                    target_page.goto(args.url)

                selectors = ChatGPTSelectors()
                session_mgr = SessionManager(selectors)

                print(f"[*] Active Page: {target_page.title()} ({target_page.url})")
                is_auth = session_mgr.is_authenticated(target_page)
                if is_auth:
                    print("\n✅ [STATUS: AUTHENTICATED] ChatGPT session is fully active and ready!")
                    print("   You do NOT need to sign in. The bot can generate images immediately.")
                else:
                    print("\n⚠️  [STATUS: ACTION NEEDED] Complete sign-in in your Brave/Chrome window.")
                    print("   Sign in manually in your open browser window.")
                    print("   Press Enter in this terminal once logged in...\n")
                    try:
                        input()
                    except KeyboardInterrupt:
                        pass
                    if session_mgr.is_authenticated(target_page):
                        print("✅ [STATUS: AUTHENTICATED] Login verified successfully!")
                    else:
                        print("[NOTE] Session saved in regular profile.")
            except Exception as exc:  # noqa: BLE001
                print(f"[NOTE] Browser is open and running: {exc}")

    print("\n[READY] Browser is running with your regular profile.")
    print("You can run image generation anytime with:")
    print(r"python chatgpt/generate_images.py --cdp 9222 --output-dir ./output --batch-path data/prompts.json --max-per-chat 30 --count 100")
    return 0


if __name__ == "__main__":
    sys.exit(main())
