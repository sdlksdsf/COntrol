# PC Control — Fast Remote & Local AI Desktop Control

A fast, cross-platform (Windows, macOS, Linux) Python daemon that lets AI agents **see your screen, click, type, manage windows, browse the web, edit files, and run terminal commands** with multiple transport modes:

1. **Supabase Relay Mode (`supabase-relay`)** — Built specifically so a browser-based AI agent (like **Arena.ai** with the Supabase connector enabled) can control your local PC from the cloud using outbound polling, without port forwarding. Actual latency varies.
2. **Local / Tailscale HTTP Mode (`local-server`)** — JSON API over `127.0.0.1` or your private Tailscale network with Bearer token authentication.

3. **Experimental direct session (`direct-device`)** — Persistent outbound WebSocket via an authenticated session hub, without Supabase. This is a relay, not peer-to-peer. **External access through the current Arena preview is blocked by the sandbox gateway.** See [DIRECT-SESSION.md](DIRECT-SESSION.md).

4. **Experimental fetch session (`fetch-device`)** — An encrypted, temporary-tunnel experiment for environments with a GET-only web tool. Not yet verified end to end on Windows. See [FETCH-SESSION.md](FETCH-SESSION.md).

## Key Features
- **Fast Screen Capture** (`mss` + Pillow JPEG compression + automatic downscaling & coordinate mapping with coordinate mapping; verify scaling on each desktop configuration).
- **Opt-in Windows activity monitor** — cached accessibility snapshots and bounded change summaries, no continuous screenshot upload. See [GUIDE.md](GUIDE.md#opt-in-activity-monitor-windows).
- **Windows accessibility-first observation** (`observe`, `click_ref`): structured foreground controls with screenshot fallback. See [GUIDE.md](GUIDE.md#fast-accessibility-first-control-windows).
- **Full Mouse & Keyboard** (`click`, `move`, `drag`, `scroll`, `type` with Unicode clipboard fallback, `press`, `hotkey`).
- **Batch Actions** — Send `[click, type, press, wait, screenshot]` in a single round-trip.
- **Window Management** (`list_windows`, `focus_window`).
- **File & Shell Control** (`read_file`, `write_file`, `edit_file`, `list_dir`, `shell`).
- **Browser Control** (`open_url` + optional Playwright `browser_fetch`).
- **Built-in Safety** — `pyautogui.FAILSAFE` (slam mouse to top-left corner `(0, 0)` to trigger PyAutoGUI fail-safe on its next call), `CONTROL_MODE=observe|full`, and `ALLOW_SHELL=true|false`.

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
