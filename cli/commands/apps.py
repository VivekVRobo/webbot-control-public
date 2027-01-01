"""CLI command handlers: apps."""
from __future__ import annotations

import argparse
import json
import logging
import sys
import time
from pathlib import Path

from apps.registry import registry
from cli.helpers import ROOT, copy_to_clipboard, extract_code_blocks
from core.scaffold.generator import BotScaffolder

log = logging.getLogger(__name__)

def cmd_list(args: argparse.Namespace) -> int:
    apps = registry.list_apps()
    print("=" * 70)
    print(f"📦 REGISTERED WEB APPLICATION BOTS ({len(apps)} INSTALLED)")
    print("=" * 70)
    for a in apps:
        caps = ", ".join(a["capabilities"][:4])
        print(f"  • {a['app_name']:<18} [{a['app_id']}] (Category: {a['category']})")
        print(f"    URL:  {a['default_url']}")
        print(f"    Caps: {caps}...")
        print()
    return 0


def cmd_reset_profile(args: argparse.Namespace) -> int:
    import shutil

    from core.auth.session_vault import vault
    raw_b = getattr(args, "browser", "chrome") or "chrome"
    b_choice = "edge" if raw_b == "msedge" else raw_b
    target_dir = vault.resolve_profile_dir(
        app_id=getattr(args, "app", "shared"),
        account_name=getattr(args, "account", "default"),
        shared=not getattr(args, "isolated", False),
        isolated=getattr(args, "isolated", False),
        browser_name=b_choice,
    )
    print("═" * 60)
    print("🗑️  RESETTING BROWSER PROFILE")
    print(f"   Target:  {target_dir}")
    print(f"   Browser: {b_choice.upper()}")
    print(f"   Account: {getattr(args, 'account', 'default')}")
    print("═" * 60)
    if target_dir.exists():
        shutil.rmtree(target_dir, ignore_errors=True)
        target_dir.mkdir(parents=True, exist_ok=True)
        print(f"✅ Successfully wiped and recreated fresh profile: {target_dir}")
    else:
        target_dir.mkdir(parents=True, exist_ok=True)
        print(f"✅ Created fresh profile directory: {target_dir}")
    return 0


def cmd_scaffold(args: argparse.Namespace) -> int:
    try:
        path = BotScaffolder.scaffold(
            app_id=args.app,
            category=args.category,
            app_name=args.name,
            default_url=args.url,
        )
    except FileExistsError:
        print("Adapter ID or destination already exists. Choose another ID or edit the existing files.", file=sys.stderr)
        return 1
    except (ValueError, OSError) as exc:
        print(f"Cannot scaffold adapter: {exc}", file=sys.stderr)
        return 1
    print(f"Created adapter '{path.name}' at {path}")
    print("Add matching APP_CAPABILITIES and SERVICE_POLICIES entries, then run python bot.py list.")
    return 0


def cmd_login(args: argparse.Namespace) -> int:
    from core.auth.session_vault import vault
    from core.browser import launch_native_login
    raw_b = getattr(args, "browser", "chrome") or "chrome"
    browser_choice = "edge" if raw_b == "msedge" else raw_b
    shared_mode = not getattr(args, "isolated", False)
    profile_choice = getattr(args, "profile", None)
    account_choice = getattr(args, "account", None) or "default"
    target_dir = vault.resolve_profile_dir(
        app_id="shared",
        account_name=account_choice,
        shared=shared_mode,
        isolated=getattr(args, "isolated", False),
        custom_profile=profile_choice,
        browser_name=browser_choice,
    )
    target_url = getattr(args, "url", "https://chatgpt.com")
    ok = launch_native_login(
        browser_name=browser_choice,
        profile_dir=target_dir,
        target_url=target_url,
    )
    return 0 if ok else 1


def cmd_doctor(args: argparse.Namespace) -> int:
    if getattr(args, "system", False):
        from core.browser import find_browser_executable
        from core.diagnostics.trace import recorder as trace_recorder
        from core.state.sqlite_store import SQLiteStateStore
        report: dict = {
            "browsers": {b: find_browser_executable(b) for b in ("chrome", "brave", "edge")},
            "registered_apps": len(registry.list_apps()),
            "kpis": trace_recorder.summarize_kpis(),
        }
        datr_db = ROOT / "data" / "datr_state.db"
        if datr_db.exists():
            store = SQLiteStateStore(str(datr_db))
            try:
                report["datr_stuck_before"] = store.get_stuck_counts()
                if getattr(args, "reconcile_stale", False):
                    report["datr_reconciled"] = store.reconcile_interrupted_missions(max_age_seconds=0)
                    report["datr_stuck_after"] = store.get_stuck_counts()
            finally:
                store.close()
        cg_db = ROOT / "chatgpt" / "state" / "engine.db"
        if cg_db.exists():
            import sqlite3
            if getattr(args, "reconcile_stale", False):
                try:
                    from chatgpt.config import default_config
                    from chatgpt.engine.locking import EngineLock
                    from chatgpt.engine.state import StateStore as ChatGPTStateStore
                    cfg = default_config()
                    with EngineLock(cfg.lock_path, cfg.profile_dir, "2.1.0"):
                        cg_store = ChatGPTStateStore(cfg)
                        try:
                            report["chatgpt_reconciled"] = {
                                "abandoned_leases_requeued": len(cg_store.reconcile_abandoned_leases()),
                                "abandoned_runs_interrupted": cg_store.reconcile_abandoned_runs(),
                            }
                        finally:
                            cg_store.close()
                except (sqlite3.Error, OSError, RuntimeError) as cg_err:
                    report["chatgpt_reconcile_error"] = str(cg_err)
            con = sqlite3.connect(f"file:{cg_db}?mode=ro", uri=True)
            try:
                report["chatgpt_runs"] = dict(con.execute("SELECT status, COUNT(*) FROM runs GROUP BY status").fetchall())
                report["chatgpt_jobs"] = dict(con.execute("SELECT status, COUNT(*) FROM jobs GROUP BY status").fetchall())
            finally:
                con.close()
        print(json.dumps(report, indent=2))
        return 0
    apps = registry.list_apps()
    isolated_mode = getattr(args, "isolated", False)
    shared_mode = not isolated_mode
    profile_choice = getattr(args, "profile", None)
    mode_label = ("PROFILE: " + profile_choice if profile_choice else ("ISOLATED PROFILES" if isolated_mode else "SHARED PROFILE"))
    print("=" * 70)
    print(f"🩺 HEALTH CHECK ACROSS ALL INSTALLED BOTS ({mode_label})")
    print("=" * 70)
    for a in apps:
        bot = registry.get_bot(
            a["app_id"],
            browser_name=args.browser,
            account_name=args.account,
            profile_dir=profile_choice,
            shared_profile=shared_mode,
            isolated=isolated_mode,
            headless=args.headless,
        )
        try:
            bot.start()
            health = bot.health_check()
            status_icon = "✅" if health.ok else "⚠️"
            extra = ""
            if not health.ok:
                if health.details.get("is_cloudflare"):
                    extra = " [Cloudflare Challenge - use visible mode]"
                elif health.details.get("is_guest_mode"):
                    extra = " [Guest Mode - Not Logged In]"
                elif health.details.get("is_login_page") or not health.authenticated:
                    extra = " [Not Logged In]"
            print(f"  {status_icon} {a['app_name']:<18} Authenticated: {health.authenticated!s:<5} (URL: {health.active_url}){extra}")
        except Exception as exc:  # noqa: BLE001  # boundary: isolate single broken adapter during fleet health check
            print(f"  ❌ {a['app_name']:<18} Error: {exc}")
        finally:
            bot.close()
    return 0


def cmd_run(args: argparse.Namespace) -> int:
    app_id = args.app
    action = args.action
    raw_browser = getattr(args, "browser", None) or "chrome"
    browser_choice = "edge" if raw_browser == "msedge" else raw_browser
    isolated_choice = getattr(args, "isolated", False)
    shared_mode = not isolated_choice
    profile_choice = getattr(args, "profile", None)
    account_choice = getattr(args, "account", None) or "default"
    headless_choice = getattr(args, "headless", False)
    slow_mo_choice = getattr(args, "slow_mo", 0)
    if getattr(args, "watch", False):
        slow_mo_choice = 600
        args.keep_open = True
        headless_choice = False

    bot = registry.get_bot(
        app_id,
        browser_name=browser_choice,
        account_name=account_choice,
        profile_dir=profile_choice,
        shared_profile=shared_mode,
        isolated=isolated_choice,
        headless=headless_choice,
        slow_mo=slow_mo_choice,
    )

    if action == "login":
        from core.browser import launch_native_login
        target_profile = bot.profile_dir
        target_url = getattr(bot, "default_url", "https://chatgpt.com")
        ok = launch_native_login(
            browser_name=browser_choice,
            profile_dir=target_profile,
            target_url=target_url,
        )
        return 0 if ok else 1

    try:
        bot.start()

        if action == "doctor":
            wait_s = max(0.0, float(getattr(args, "wait", 0.0) or 0.0))
            deadline = time.monotonic() + wait_s
            health = bot.health_check()
            while (
                not health.ok
                and not health.details.get("is_cloudflare")
                and not health.details.get("is_login_page")
                and time.monotonic() < deadline
            ):
                time.sleep(1.5)
                health = bot.health_check()
            print(json.dumps({
                "app_id": health.app_id,
                "ok": health.ok,
                "authenticated": health.authenticated,
                "browser_alive": health.browser_alive,
                "active_url": health.active_url,
                "details": health.details,
            }, indent=2))
            return 0 if health.ok else 1

        if action == "code-heal":
            from core.engine.code_healer import CodeHealer
            prompt = args.payload
            if not prompt:
                print("Error: No coding task prompt provided.", file=sys.stderr)
                return 2
            healer = CodeHealer()
            heal_res = healer.heal(
                bot=bot,
                task_prompt=prompt,
                language=getattr(args, "model", "python") or "python",
                output_path=getattr(args, "save_code", None),
            )
            return 0 if heal_res.success else 1

        if action in ("send", "stream"):
            prompt = args.payload
            if not prompt:
                print("Error: No message provided.", file=sys.stderr)
                return 2

            full_text = ""
            if action == "stream" or getattr(args, "stream", False):
                print("─" * 60)
                chunks = []
                for chunk in bot.stream(prompt, timeout=args.timeout, model=args.model):
                    print(chunk, end="", flush=True)
                    chunks.append(chunk)
                print("\n" + "─" * 60)
                full_text = "".join(chunks)
            else:
                res = bot.send(prompt, timeout=args.timeout, model=args.model)
                if res.success:
                    print("─" * 60)
                    print(res.text)
                    print("─" * 60)
                    full_text = res.text
                else:
                    print(f"❌ Error: {res.error}", file=sys.stderr)
                    return 1

            # Extract and handle code blocks if requested
            code_blocks = extract_code_blocks(full_text)
            if getattr(args, "copy_code", False):
                if code_blocks:
                    all_code = "\n\n".join(b["code"] for b in code_blocks)
                    copy_to_clipboard(all_code)
                    print(f"📋 Copied {len(code_blocks)} code block(s) directly to your Windows clipboard!")
                else:
                    copy_to_clipboard(full_text)
                    print("📋 Copied full response text to your Windows clipboard!")

            save_path = getattr(args, "save_code", None)
            if save_path:
                p = Path(save_path)
                p.parent.mkdir(parents=True, exist_ok=True)
                if code_blocks:
                    all_code = "\n\n".join(b["code"] for b in code_blocks)
                    p.write_text(all_code, encoding="utf-8")
                    print(f"💾 Saved {len(code_blocks)} extracted code block(s) to: {p.resolve()}")
                else:
                    p.write_text(full_text, encoding="utf-8")
                    print(f"💾 Saved response to: {p.resolve()}")

            return 0

        if action == "upload":
            file_path = args.payload
            extra_prompt = " ".join(args.extra_args).strip() if getattr(args, "extra_args", None) else ""
            prompt = extra_prompt or args.model or "Analyze this file."
            res = bot.execute_safe("upload", file_path=file_path, prompt=prompt, model=args.model)
            print(res.text if res.success else f"❌ {res.error}")
            return 0 if res.success else 1

        # Universal action dispatch (switch_model, new_chat, history, export, click, type, menu, toggle, modal, inspect, omni, etc.)
        extras = list(getattr(args, "extra_args", None) or [])
        extra_str = " ".join(extras)
        is_send_email = action in ("send_email", "compose")
        is_create_issue = action == "create_issue"
        res = bot.execute_safe(
            action,
            payload=args.payload,
            target=args.payload,
            command=f"{args.payload} {extra_str}".strip(),
            field=args.payload,
            value=extra_str if extra_str else args.payload,
            path=args.payload,
            setting=args.payload,
            query=args.payload,
            q=args.payload,
            prompt=args.payload,
            message=(extras[1] if is_send_email and len(extras) >= 2 else (extra_str if extra_str and action == "send_message" else args.payload)),
            text=(extras[1] if is_send_email and len(extras) >= 2 else (extra_str if extra_str and action == "send_message" else args.payload)),
            to=(args.payload if is_send_email else ""),
            subject=(extras[0] if is_send_email and len(extras) >= 1 else ""),
            body=(" ".join(extras[1:]) if (is_send_email or is_create_issue) and len(extras) >= 2 else ""),
            recipient=(args.payload if action in ("send_email", "compose", "send_message") else ""),
            repo=(args.payload if action in ("view_repo", "repo", "list_issues", "issues", "export_issues", "create_issue") else ""),
            title=(extras[0] if is_create_issue and len(extras) >= 1 else args.payload),
            summary=args.payload,
            enable=not ("off" in extra_str.lower() or "false" in extra_str.lower()),
            model=args.model,
            timeout=args.timeout,
        )
        if res.success:
            print("─" * 60)
            if action == "inspect" and res.data:
                data = res.data
                print("🔍 OMNI-INSPECTION INVENTORY:")
                print(f"  • Buttons ({len(data.get('buttons', []))} found):")
                for b in data.get("buttons", [])[:15]:
                    print(f"     [btn]  {b.get('label')[:40]:<40} │ {b.get('selector')}")
                print(f"  • Menus & Navigation ({len(data.get('menus', []))} found):")
                for m in data.get("menus", [])[:15]:
                    print(f"     [menu] {m.get('label')[:40]:<40} │ {m.get('role')} │ {m.get('selector')}")
                print(f"  • Settings & Controls ({len(data.get('settings', {}))} found):")
                for k, v in list(data.get("settings", {}).items())[:15]:
                    print(f"     [cfg]  {k[:40]:<40} = {v}")
                print(f"  • Modals & Dialogs ({len(data.get('modals', []))} found):")
                for md in data.get("modals", []):
                    print(f"     [modal] {md.get('label')} │ {md.get('selector')}")
            elif res.text:
                print(res.text)
            else:
                print(json.dumps(res.data, indent=2))
            print("─" * 60)
            return 0
        else:
            print(f"❌ Error: {res.error}", file=sys.stderr)
            return 1

    finally:
        if getattr(args, "keep_open", False) and not headless_choice:
            print()
            print("👀 Browser is kept open. Press Enter in this terminal to close...")
            try:
                input()
            except (KeyboardInterrupt, EOFError):
                pass
        try:
            bot.close()
        except Exception as _exc:  # noqa: BLE001  # boundary: best-effort adapter teardown on exit
            log.debug("Ignored error: %r", _exc)


