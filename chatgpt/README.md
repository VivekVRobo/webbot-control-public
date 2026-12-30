# ChatGPT Browser Automation Engine (v2.1.0 — Maintenance-Only)

> **Note:** This standalone `chatgpt/` engine is kept for legacy scripts and backwards compatibility. For new workflows, use the unified CLI: `python bot.py chatgpt send "<prompt>"` (see [root README](../README.md) and [USER_GUIDE](../docs/USER_GUIDE.md)).

Production-grade, full-capability browser automation engine for ChatGPT with native support for **Google Chrome**, **Brave**, and **Microsoft Edge**.

---

## 🌟 Highlights

- **All 3 Major Chromium Browsers Supported**: Seamlessly launch and automate on **Chrome**, **Brave**, or **Edge** via persistent browser profiles.
- **Full Human-Like ChatGPT Capabilities**:
  - 💬 **Interactive & Headless Chat**: Multi-turn conversations with real-time text streaming.
  - 🧠 **Model Switching**: Switch between GPT-4o, GPT-4o mini, o1, o3-mini, Canvas, etc.
  - 📁 **File & Document Upload**: Upload PDFs, spreadsheets, images, text, and data files with upload verification.
  - 🎨 **DALL-E Image Generation**: Generate, download, validate aspect ratios, and organize image outputs.
  - 🛠️ **Feature & Tool Control**: Toggle Web Search, Deep Research, Code Interpreter, Canvas, and Reason mode.
  - 📋 **Conversation Management**: Create new chats, navigate conversation history, rename, delete, and export full chats.
  - 🛡️ **Self-Healing Error Recovery & Challenge Handoff**: Automated recovery from rate limits, network disconnects, and UI shifts across ~70 selector strategies; detects Cloudflare/CAPTCHA/2FA prompts and pauses for manual human completion (never bypasses challenges).
  - ⚡ **Multi-Worker Concurrency**: Single primary profile instance with lightweight CDP secondary workers.

---

## 🚀 Quick Start

### 1. Browser Login & Session Setup

Before running automated workflows, authenticate your ChatGPT account once. Your cookies and session are stored locally in the gitignored `browser_profile/` directory (never commit it):

```bash
# Using Google Chrome (default)
python login.py --browser chrome

# Using Brave Browser
python login.py --browser brave

# Using Microsoft Edge
python login.py --browser edge
```
*A visible browser window will open. Complete your login and press Enter in the terminal to save your session.*

---

## 💻 CLI Usage (`chatgpt_cli.py`)

The unified production CLI provides subcommands for every capability:

### Interactive Chat Session
```bash
python chatgpt_cli.py chat
python chatgpt_cli.py chat --browser brave
python chatgpt_cli.py chat --model o1
```

### Send Message & Read Response
```bash
# Simple query
python chatgpt_cli.py send "What are the latest developments in quantum computing?"

# Stream response in real-time
python chatgpt_cli.py send "Write a Python script for web scraping" --stream

# Use a specific model
python chatgpt_cli.py send "Solve this math proof" --model o1

# Output structured JSON
python chatgpt_cli.py send "Summarize photosynthesis" --json
```

### Upload Files
```bash
# Upload document and prompt
python chatgpt_cli.py upload sales_data.csv --prompt "Analyze the quarterly revenue trend"

# Upload image for vision analysis
python chatgpt_cli.py upload diagram.png --prompt "Explain the architecture in this diagram"
```

### Image Generation
```bash
# Generate image with preset ratio
python chatgpt_cli.py image "A cyberpunk metropolis at twilight in 8K" --format 16:9

# Generate vertical mobile wallpaper (9:16)
python chatgpt_cli.py image "An astronaut floating near Saturn" --format reels
```

### Model Inspection & Switching
```bash
# List available models
python chatgpt_cli.py model --list

# Switch model
python chatgpt_cli.py model --switch GPT-4o
```

### Conversation Management
```bash
# List all conversations
python chatgpt_cli.py conversations --list

# Navigate to conversation
python chatgpt_cli.py conversations --navigate <CONVERSATION_ID>

# Export conversation to JSON
python chatgpt_cli.py conversations --export my_chat.json

# Delete conversation
python chatgpt_cli.py conversations --delete <CONVERSATION_ID>
```

### Health Check & Diagnostic
```bash
# Check engine and browser connection
python chatgpt_cli.py doctor

# Engine runtime status
python chatgpt_cli.py status
```

---

## 🐍 Python Programmatic API

You can import and control ChatGPT directly inside your own scripts:

```python
from config import default_config
from engine.controller import ChatGPTController

# Initialize controller (configure browser: 'chrome', 'brave', or 'edge')
config = default_config(browser_name="brave")
ctrl = ChatGPTController(config)

# 1. Start browser session
ctrl.start()

# 2. Send a prompt and receive structured response
result = ctrl.send("Explain quantum superposition in 2 sentences")
print(result["text"])

# 3. Stream text as it generates
for chunk in ctrl.stream("Write a haiku about artificial intelligence"):
    print(chunk, end="", flush=True)

# 4. Upload a file
upload_res = ctrl.upload_file("data.csv", prompt="Summarize this CSV")
print(upload_res.response_text)

# 5. Switch model
ctrl.switch_model("o1")

# 6. Export conversation
ctrl.export_conversation("session_export.json")

# 7. Close session
ctrl.close()
```

---

## 📁 Project Structure

```text
chatgpt/
├── chatgpt_cli.py              # Unified production CLI (10 subcommands)
├── login.py                    # Multi-browser visual authentication tool
├── config.py                   # Engine configuration & multi-browser detection
├── generate_images.py          # High-throughput batch image generator
│
├── engine/                     # Core Automation Engine
│   ├── controller.py           # Unified ChatGPT high-level facade
│   ├── browser.py              # Multi-browser Playwright controller (Chrome, Brave, Edge)
│   ├── selectors.py            # Complete ChatGPT UI selector registry (~70 strategies)
│   ├── composer.py             # Prompt composition, formatting & typing simulator
│   ├── response_reader.py      # Response text reader, streaming & code extraction
│   ├── model_switcher.py       # Model dropdown detector and switcher (GPT-4o, o1, etc.)
│   ├── file_upload.py          # File uploader with progress verification
│   ├── conversation_manager.py # Chat history, renaming, exporting & deletion
│   ├── tool_controller.py      # Web search, Deep research, Canvas & Reason toggles
│   ├── error_handler.py        # Rate-limit recovery & detect-and-pause challenge handoff
│   ├── state.py                # SQLite state and audit store
│   ├── artifacts.py            # Artifact acquisition and storage
│   ├── shared_browser.py       # CDP multi-worker coordination
│   ├── tier2/                  # Generation Intelligence (Prompt Quality, Duplicate Detector, Failure Learner)
│   └── tier3/                  # Enterprise Orchestration (Priority Queue, Scheduler, Resource Monitor, Dashboard)
│
├── models/                     # Shared typed data models
│   ├── artifact.py
│   ├── campaign.py
│   ├── events.py
│   ├── job.py
│   └── quality.py
│
└── migrations/                 # SQLite schema migration scripts
```

---

## 🛡️ Multi-Browser Detection Details

| Browser | Windows Executable Path | Launch Channel / Method |
|---|---|---|
| **Google Chrome** | `C:\Program Files\Google\Chrome\Application\chrome.exe` | Playwright `channel="chrome"` |
| **Brave** | `C:\Program Files\BraveSoftware\Brave-Browser\Application\brave.exe` | Playwright `executable_path` |
| **Microsoft Edge** | `C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe` | Playwright `channel="msedge"` |

You can specify the browser via:
- CLI flag: `--browser [chrome|brave|edge]`
- Environment variable: `CHATGPT_BROWSER=brave`
- Python code: `default_config(browser_name="brave")`
