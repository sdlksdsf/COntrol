# PC Control — Fast Remote & Local AI Desktop Control

A fast, cross-platform (Windows, macOS, Linux) Python daemon that lets AI agents **see your screen, click, type, manage windows, browse the web, edit files, and run terminal commands** with two transport modes:

1. **Supabase Relay Mode (`supabase-relay`)** — Built specifically so a browser-based AI agent (like **Arena.ai** with the Supabase connector enabled) can control your local PC from the cloud in ~200–500ms, behind any firewall/NAT, with zero port forwarding.
2. **Local / Tailscale HTTP Mode (`local-server`)** — Ultra-low-latency (~20–50ms) JSON API over `127.0.0.1` or your private Tailscale network with Bearer token authentication.

## Key Features
- **Fast Screen Capture** (`mss` + Pillow JPEG compression + automatic downscaling & coordinate mapping so clicks are pixel-accurate even on 4K/HiDPI screens).
- **Full Mouse & Keyboard** (`click`, `move`, `drag`, `scroll`, `type` with Unicode clipboard fallback, `press`, `hotkey`).
- **Batch Actions** — Send `[click, type, press, wait, screenshot]` in a single round-trip.
- **Window Management** (`list_windows`, `focus_window`).
- **File & Shell Control** (`read_file`, `write_file`, `edit_file`, `list_dir`, `shell`).
- **Browser Control** (`open_url` + optional Playwright `browser_fetch`).
- **Built-in Safety** — `pyautogui.FAILSAFE` (slam mouse to top-left corner `(0, 0)` to abort immediately), `CONTROL_MODE=observe|full`, and `ALLOW_SHELL=true|false`.

## Quick Start

See **[GUIDE.md](GUIDE.md)** for the complete step-by-step setup instructions for Windows, macOS, and Linux.

```bash
# 1. Clone and install
git clone https://github.com/sdlksdsf/COntrol.git
cd COntrol
python -m venv .venv
# Windows: .venv\Scripts\activate
# macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt

# 2. Configure .env
cp .env.example .env
# Edit .env with your SUPABASE_URL and SUPABASE_SERVICE_KEY

# 3. Verify setup
python run.py doctor
python run.py test-shot

# 4. Start the remote relay
python run.py supabase-relay
```
