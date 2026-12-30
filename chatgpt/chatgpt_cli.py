"""
ChatGPT Full-Capability Engine — Production CLI

Command-line interface for ALL ChatGPT automation capabilities.
Replaces the old image-only generate_images.py with a unified CLI.

Usage Examples:

    # Interactive chat session
    python chatgpt_cli.py chat

    # Send a single message and print response
    python chatgpt_cli.py send "What is quantum computing?"

    # Send with specific model
    python chatgpt_cli.py send "Explain relativity" --model o1

    # Multi-turn conversation from file
    python chatgpt_cli.py batch --input prompts.txt

    # Upload file and ask about it
    python chatgpt_cli.py upload data.csv --prompt "Analyze this data"

    # Generate image (backward compatible)
    python chatgpt_cli.py image "A sunset over mountains in 8K"

    # Switch model
    python chatgpt_cli.py model --switch GPT-4o

    # List available models
    python chatgpt_cli.py model --list

    # List conversations
    python chatgpt_cli.py conversations --list

    # Export conversation
    python chatgpt_cli.py conversations --export output.json

    # Health check
    python chatgpt_cli.py doctor

    # Status
    python chatgpt_cli.py status

    # Login (manual browser login)
    python chatgpt_cli.py login
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from chatgpt.engine.controller import ChatGPTController

# Ensure repo root is on sys.path when invoked directly as a script
ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# Ensure UTF-8 output on Windows
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="chatgpt_cli",
        description="ChatGPT Full-Capability Browser Automation Engine v2.1.0",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  chatgpt_cli.py chat                                    Interactive chat
  chatgpt_cli.py send "Hello ChatGPT"                    Single message
  chatgpt_cli.py send "Explain X" --model o1             With model
  chatgpt_cli.py upload data.csv --prompt "Analyze"      File + prompt
  chatgpt_cli.py image "A cat in space" --format 16:9    Image generation
  chatgpt_cli.py model --list                             List models
  chatgpt_cli.py conversations --list                     List chats
  chatgpt_cli.py doctor                                   Health check
        """,
    )

    sub = p.add_subparsers(dest="command", help="Available commands")

    # ── send: Single message ──────────────────────────────────────────────
    send_p = sub.add_parser("send", help="Send a message and print the response")
    send_p.add_argument("message", help="Message to send to ChatGPT")
    send_p.add_argument("--model", help="Model to use (e.g., GPT-4o, o1, o3)")
    send_p.add_argument("--timeout", type=float, default=300.0, help="Response timeout in seconds")
    send_p.add_argument("--stream", action="store_true", help="Stream response in real-time")
    send_p.add_argument("--json", dest="as_json", action="store_true", help="Output as JSON")
    send_p.add_argument("--new-chat", action="store_true", help="Start a new conversation first")

    # ── chat: Interactive session ─────────────────────────────────────────
    chat_p = sub.add_parser("chat", help="Start an interactive chat session")
    chat_p.add_argument("--model", help="Model to use")
    chat_p.add_argument("--new-chat", action="store_true", default=True, help="Start fresh (default)")

    # ── batch: Multi-turn from file ───────────────────────────────────────
    batch_p = sub.add_parser("batch", help="Send multiple messages from a file")
    batch_p.add_argument("--input", required=True, help="Path to file with messages (one per line, or JSON)")
    batch_p.add_argument("--output", help="Path to save responses")
    batch_p.add_argument("--model", help="Model to use")
    batch_p.add_argument("--delay", type=float, default=3.0, help="Delay between messages")

    # ── upload: File upload ───────────────────────────────────────────────
    upload_p = sub.add_parser("upload", help="Upload a file to ChatGPT")
    upload_p.add_argument("file", help="File path to upload")
    upload_p.add_argument("--prompt", help="Optional prompt to send after upload")
    upload_p.add_argument("--model", help="Model to use")

    # ── image: Image generation (backward compatible) ─────────────────────
    image_p = sub.add_parser("image", help="Generate an image via ChatGPT")
    image_p.add_argument("prompt", help="Image generation prompt")
    image_p.add_argument("--format", help="Format preset (feed, reels, square, wallpaper)")
    image_p.add_argument("--output", help="Output directory for downloaded image")
    image_p.add_argument("--model", help="Model to use (default: GPT-4o)")

    # ── model: Model management ───────────────────────────────────────────
    model_p = sub.add_parser("model", help="Model detection and switching")
    model_p.add_argument("--list", action="store_true", help="List available models")
    model_p.add_argument("--switch", help="Switch to a specific model")
    model_p.add_argument("--current", action="store_true", help="Show current model")
    model_p.add_argument("--capabilities", action="store_true", help="Show current model capabilities")

    # ── conversations: Conversation management ────────────────────────────
    conv_p = sub.add_parser("conversations", help="Manage conversations")
    conv_p.add_argument("--list", action="store_true", help="List conversations")
    conv_p.add_argument("--new", action="store_true", help="Create new conversation")
    conv_p.add_argument("--navigate", help="Navigate to conversation (ID, URL, or title)")
    conv_p.add_argument("--rename", nargs=2, metavar=("ID", "TITLE"), help="Rename a conversation")
    conv_p.add_argument("--delete", help="Delete a conversation by ID")
    conv_p.add_argument("--export", help="Export current conversation to JSON file")
    conv_p.add_argument("--read", action="store_true", help="Read current conversation")

    # ── login: Manual login ───────────────────────────────────────────────
    sub.add_parser("login", help="Open browser for manual ChatGPT login")

    # ── doctor: Health check ──────────────────────────────────────────────
    sub.add_parser("doctor", help="Run full health check")

    # ── status: Engine status ─────────────────────────────────────────────
    sub.add_parser("status", help="Show current engine status")

    # ── Global options
    p.add_argument("--browser", choices=["chrome", "brave", "edge", "msedge"], default=None,
                   help="Browser engine to use (chrome, brave, edge). Default: chrome.")
    p.add_argument("--shared", action="store_true", help="Connect to existing browser via CDP (worker 2+)")
    p.add_argument("--worker-id", help="Worker ID for multi-worker mode")
    p.add_argument("--verbose", "-v", action="store_true", help="Enable verbose logging")
    p.add_argument("--debug", action="store_true", help="Enable debug logging")

    return p


def setup_logging(verbose: bool = False, debug: bool = False) -> None:
    level = logging.DEBUG if debug else (logging.INFO if verbose else logging.WARNING)
    logging.basicConfig(
        level=level,
        format="%(asctime)s │ %(name)-35s │ %(levelname)-8s │ %(message)s",
        datefmt="%H:%M:%S",
    )


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()

    if not args.command:
        parser.print_help()
        return 0

    setup_logging(
        verbose=getattr(args, "verbose", False),
        debug=getattr(args, "debug", False),
    )

    from chatgpt.config import default_config
    from chatgpt.engine.controller import ChatGPTController

    config_kwargs = {}
    if getattr(args, "browser", None):
        config_kwargs["browser_name"] = "edge" if args.browser == "msedge" else args.browser

    config = default_config(**config_kwargs)
    ctrl = ChatGPTController(config, worker_id=getattr(args, "worker_id", None))

    try:
        # ── Login ─────────────────────────────────────────────────────────
        if args.command == "login":
            return _cmd_login(ctrl, args)

        # ── Start the controller ──────────────────────────────────────────
        ctrl.start(shared=getattr(args, "shared", False))
        ctrl.login(manual=True)

        # ── Route to command handler ──────────────────────────────────────
        if args.command == "send":
            return _cmd_send(ctrl, args)
        elif args.command == "chat":
            return _cmd_chat(ctrl, args)
        elif args.command == "batch":
            return _cmd_batch(ctrl, args)
        elif args.command == "upload":
            return _cmd_upload(ctrl, args)
        elif args.command == "image":
            return _cmd_image(ctrl, args)
        elif args.command == "model":
            return _cmd_model(ctrl, args)
        elif args.command == "conversations":
            return _cmd_conversations(ctrl, args)
        elif args.command == "doctor":
            return _cmd_doctor(ctrl, args)
        elif args.command == "status":
            return _cmd_status(ctrl, args)
        else:
            parser.print_help()
            return 0

    except KeyboardInterrupt:
        print("\n⏹ Interrupted by user")
        return 130
    except Exception as exc:
        print(f"❌ Error: {exc}", file=sys.stderr)
        logging.getLogger().debug("Unhandled exception", exc_info=True)
        return 1
    finally:
        ctrl.close()


# ═══════════════════════════════════════════════════════════════════════════
# Command Handlers
# ═══════════════════════════════════════════════════════════════════════════

def _cmd_login(ctrl: ChatGPTController, args) -> int:
    """Opens browser for manual login."""
    from chatgpt.login import main as login_main
    login_main()
    return 0


def _cmd_send(ctrl: ChatGPTController, args) -> int:
    """Sends a single message."""
    if getattr(args, "new_chat", False):
        ctrl.new_conversation()

    if args.stream:
        print("─" * 60)
        for chunk in ctrl.stream(args.message, timeout=args.timeout):
            print(chunk, end="", flush=True)
        print("\n" + "─" * 60)
    else:
        response = ctrl.send(args.message, timeout=args.timeout, model=args.model)
        if args.as_json:
            print(json.dumps(response, indent=2, ensure_ascii=False))
        else:
            print("─" * 60)
            print(response["text"])
            print("─" * 60)
            if response.get("code_blocks"):
                print(f"\n📝 {len(response['code_blocks'])} code block(s) detected")
            if response.get("has_image"):
                print("🖼️  Image generated in response")
            if response.get("is_thinking"):
                print("🧠 Model used reasoning/thinking")
    return 0


def _cmd_chat(ctrl: ChatGPTController, args) -> int:
    """Interactive chat session."""
    if getattr(args, "model", None):
        result = ctrl.switch_model(args.model)
        if result.success:
            print(f"✅ Switched to {result.actual_model}")
        else:
            print(f"⚠️ Could not switch model: {result.error}")

    if getattr(args, "new_chat", True):
        ctrl.new_conversation()

    print("═" * 60)
    print("  ChatGPT Interactive Session")
    print("  Type your message and press Enter. Commands:")
    print("    /new     — Start new conversation")
    print("    /model X — Switch model")
    print("    /export  — Export conversation")
    print("    /status  — Show status")
    print("    /quit    — Exit")
    print("═" * 60)

    while True:
        try:
            user_input = input("\n🧑 You: ").strip()
            if not user_input:
                continue

            # Slash commands
            if user_input.startswith("/"):
                cmd = user_input.lower().split()
                if cmd[0] == "/quit" or cmd[0] == "/exit":
                    print("👋 Goodbye!")
                    break
                elif cmd[0] == "/new":
                    ctrl.new_conversation()
                    print("✅ New conversation started")
                    continue
                elif cmd[0] == "/model" and len(cmd) > 1:
                    result = ctrl.switch_model(cmd[1])
                    print(f"{'✅' if result.success else '❌'} {result.actual_model}")
                    continue
                elif cmd[0] == "/export":
                    path = cmd[1] if len(cmd) > 1 else "conversation_export.json"
                    ctrl.export_conversation(path)
                    print(f"✅ Exported to {path}")
                    continue
                elif cmd[0] == "/status":
                    status = ctrl.status()
                    print(json.dumps({
                        "model": status.current_model,
                        "conversation": status.current_conversation,
                        "messages": status.messages_in_chat,
                        "authenticated": status.is_authenticated,
                    }, indent=2))
                    continue

            print("\n🤖 ChatGPT: ", end="", flush=True)
            for chunk in ctrl.stream(user_input):
                print(chunk, end="", flush=True)
            print()

        except (KeyboardInterrupt, EOFError):
            print("\n👋 Goodbye!")
            break

    return 0


def _cmd_batch(ctrl: ChatGPTController, args) -> int:
    """Send multiple messages from a file."""
    input_path = Path(args.input)
    if not input_path.exists():
        print(f"❌ File not found: {input_path}", file=sys.stderr)
        return 1

    content = input_path.read_text(encoding="utf-8")

    # Detect format: JSON array or plain text (one per line)
    try:
        messages = json.loads(content)
        if isinstance(messages, list):
            messages = [str(m) if isinstance(m, str) else m.get("message", str(m)) for m in messages]
        else:
            messages = content.strip().splitlines()
    except json.JSONDecodeError:
        messages = [line.strip() for line in content.splitlines() if line.strip()]

    print(f"📋 Loaded {len(messages)} messages from {input_path.name}")

    if getattr(args, "model", None):
        ctrl.switch_model(args.model)

    responses = ctrl.multi_turn(messages, delay=args.delay)

    # Save responses
    output_data = []
    for i, (msg, resp) in enumerate(zip(messages, responses)):
        print(f"\n{'─' * 40} Turn {i+1} {'─' * 40}")
        print(f"🧑 {msg[:100]}...")
        print(f"🤖 {resp['text'][:200]}...")
        output_data.append({"input": msg, "response": resp})

    if args.output:
        out_path = Path(args.output)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(output_data, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"\n✅ Responses saved to {out_path}")

    return 0


def _cmd_upload(ctrl: ChatGPTController, args) -> int:
    """Upload a file."""
    if getattr(args, "model", None):
        ctrl.switch_model(args.model)

    result = ctrl.upload_file(args.file)
    if result.success:
        print(f"✅ Uploaded: {result.file_name} ({result.file_size} bytes) via {result.strategy}")
        if args.prompt:
            response = ctrl.send(args.prompt)
            print(f"\n🤖 {response['text']}")
    else:
        print(f"❌ Upload failed: {result.error}")
        return 1
    return 0


def _cmd_image(ctrl: ChatGPTController, args) -> int:
    """Generate an image."""
    model = args.model or "GPT-4o"
    ctrl.switch_model(model)
    ctrl.new_conversation()

    prompt = args.prompt
    if getattr(args, "format", None):
        prompt = f"Generate an image in {args.format} format: {prompt}"

    response = ctrl.send(prompt, timeout=180.0)

    if response.get("has_image"):
        print("✅ Image generated successfully!")
        print(f"📝 Response: {response['text'][:200]}")
    else:
        print("⚠️ No image detected in response")
        print(f"📝 Response: {response['text'][:300]}")
    return 0


def _cmd_model(ctrl: ChatGPTController, args) -> int:
    """Model management."""
    if getattr(args, "list", False):
        models = ctrl.list_models()
        current = ctrl.get_model()
        print("📋 Available Models:")
        for m in models:
            marker = " ← current" if m.lower() in current.lower() else ""
            print(f"  • {m}{marker}")
        if not models:
            print(f"  Current: {current}")
        return 0

    if getattr(args, "switch", None):
        result = ctrl.switch_model(args.switch)
        if result.success:
            print(f"✅ Switched: {result.previous_model} → {result.actual_model}")
        else:
            print(f"❌ Switch failed: {result.error}")
            return 1
        return 0

    if getattr(args, "capabilities", False):
        caps = ctrl.get_capabilities()
        print(json.dumps({
            "family": caps.family.value,
            "display_name": caps.display_name,
            "images": caps.supports_images,
            "files": caps.supports_files,
            "code_interpreter": caps.supports_code_interpreter,
            "web_browsing": caps.supports_web_browsing,
            "canvas": caps.supports_canvas,
            "thinking": caps.supports_thinking,
        }, indent=2))
        return 0

    # Default: show current
    print(f"🤖 Current model: {ctrl.get_model()}")
    return 0


def _cmd_conversations(ctrl: ChatGPTController, args) -> int:
    """Conversation management."""
    if getattr(args, "list", False):
        convs = ctrl.list_conversations()
        print(f"📋 {len(convs)} Conversations:")
        for c in convs:
            marker = " ← current" if c.is_current else ""
            print(f"  [{c.conversation_id[:8] or '---'}] {c.title[:50]}{marker}")
        return 0

    if getattr(args, "new", False):
        result = ctrl.new_conversation()
        print(f"{'✅' if result.success else '❌'} {result.title}")
        return 0

    if getattr(args, "navigate", None):
        result = ctrl.navigate_to(args.navigate)
        print(f"{'✅' if result.success else '❌'} {result.title or result.error}")
        return 0

    if getattr(args, "rename", None):
        result = ctrl.rename_conversation(args.rename[0], args.rename[1])
        print(f"{'✅' if result.success else '❌'} {result.title or result.error}")
        return 0

    if getattr(args, "delete", None):
        result = ctrl.delete_conversation(args.delete)
        print(f"{'✅' if result.success else '❌'} Deleted" if result.success else f"❌ {result.error}")
        return 0

    if getattr(args, "export", None):
        exported = ctrl.export_conversation(args.export)
        print(f"✅ Exported {exported.total_turns} turns to {args.export}")
        return 0

    if getattr(args, "read", False):
        snapshot = ctrl.read_conversation()
        for msg in snapshot.messages:
            role_icon = "🧑" if msg.role == "user" else "🤖"
            text_preview = msg.text[:200].replace("\n", " ")
            print(f"  {role_icon} [{msg.turn_index}] {text_preview}...")
        return 0

    # Default: show current
    info = ctrl.current_conversation()
    print(f"📍 Current: {info.title} ({info.conversation_id[:8] if info.conversation_id else 'new'})")
    return 0


def _cmd_doctor(ctrl: ChatGPTController, args) -> int:
    """Health check."""
    health = ctrl.health_check()
    print(json.dumps(health, indent=2))
    return 0 if health.get("ok") else 2


def _cmd_status(ctrl: ChatGPTController, args) -> int:
    """Engine status."""
    status = ctrl.status()
    print(json.dumps({
        "running": status.is_running,
        "authenticated": status.is_authenticated,
        "model": status.current_model,
        "conversation": status.current_conversation,
        "url": status.current_url,
        "response_state": status.response_state,
        "active_tools": status.active_tools,
        "messages_in_chat": status.messages_in_chat,
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
