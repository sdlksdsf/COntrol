# Complete Setup & Usage Guide

This guide walks you through setting up **PC Control** so that an AI agent (including **Arena.ai** in your browser) can see your screen and control your PC fast and reliably.

---

## Architecture: How a Browser AI Controls Your PC

Because a browser-based AI agent runs in a cloud sandbox and cannot directly reach your home PC, **PC Control** uses a **Supabase Relay** (already connected in your Arena.ai session):

```
[Arena.ai Agent (Browser/Cloud)]
        │  (Supabase connector: inserts command, reads result + screenshot)
        ▼
[Your Private Supabase Project]  (pc_commands & pc_results tables, RLS locked)
        ▲  (Adaptive 150ms HTTPS polling, outbound-only — works behind any NAT/firewall)
        │
[run.py supabase-relay on your PC]
        │
        └──► Screen (mss) · Mouse/Keyboard (pyautogui) · Windows · Files · Shell · Browser
```

---

## Step 1: Set Up Supabase (2 minutes)

1. Open your [Supabase Dashboard](https://supabase.com/dashboard) and select your project (or create a free one).
2. Go to **SQL Editor** → **New query**.
3. Copy and paste the entire contents of `supabase/schema.sql` from this repo and click **Run**.
4. Go to **Project Settings → API** and copy:
   - **Project URL** (`https://xxxxx.supabase.co`)
   - **`service_role` secret key** (keep this private — never commit `.env` to Git!).

---

## Step 2: Install on Your PC (Windows / macOS / Linux)

### Prerequisites
- **Python 3.10+** installed ([python.org](https://www.python.org/downloads/)). On Windows, check **"Add Python to PATH"** during install.

### Install Commands

**Windows (PowerShell):**
```powershell
git clone https://github.com/sdlksdsf/COntrol.git
cd COntrol
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
```

**macOS / Linux:**
```bash
git clone https://github.com/sdlksdsf/COntrol.git
cd COntrol
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

> **macOS Permissions:** Go to **System Settings → Privacy & Security** and grant your Terminal app both **Screen Recording** and **Accessibility** permissions.

> **Optional Browser Automation (Playwright):**
> ```bash
> pip install -r requirements-browser.txt
> playwright install chromium
> ```

---

## Step 3: Configure `.env`

Open `.env` in Notepad / VS Code and fill in your Supabase details:

```env
SUPABASE_URL=https://YOUR_PROJECT_REF.supabase.co
SUPABASE_SERVICE_KEY=your_service_role_key_here
DEVICE_ID=my-pc
SCREEN_MAX_WIDTH=1280
SCREEN_JPEG_QUALITY=70
CONTROL_MODE=full
ALLOW_SHELL=true
```

---

## Step 4: Verify Everything Works (Zero Errors)

Run the built-in health check and test screenshot:

```bash
python run.py doctor
python run.py test-shot
```

- `doctor` should show `OK` for `mss`, `PIL`, `pyautogui`, `requests`, `dotenv`, `pyperclip`, and `supabase_configured`.
- `test-shot` saves `screenshots/test.jpg` and prints your screen resolution and scale factors.

---

## Step 5: Start Controlling Your PC

Start the relay daemon on your PC:

```bash
python run.py supabase-relay
```

Once it prints:
```
[PC-Control] Supabase Relay started | device_id='my-pc' | mode='full' | shell=true
```

Come back to **Arena.ai** and tell the agent:
> *"My PC Control relay is running on device `my-pc`. Take a screenshot and tell me what's on my screen."*

The agent can then insert commands into `pc_commands` via the Supabase connector and read results + screenshots from `pc_results`.

---

## Supported Actions Reference

| Action | Params | Description |
|---|---|---|
| `ping` | `{}` | Check if PC is online |
| `system_info` | `{}` | OS, Python version, screen size, cursor position |
| `screenshot` | `{"monitor": 1, "max_width": 1280, "quality": 70}` | Capture JPEG screenshot + scale metadata |
| `click` | `{"x": 500, "y": 300, "button": "left", "clicks": 1, "coord_space": "image"}` | Click at desktop or screenshot coordinates |
| `move` | `{"x": 500, "y": 300, "coord_space": "image"}` | Move mouse cursor |
| `drag` | `{"start_x": 100, "start_y": 100, "end_x": 400, "end_y": 400, "coord_space": "image"}` | Click and drag |
| `scroll` | `{"amount": -500, "x": 500, "y": 300}` | Scroll up (+) or down (-) |
| `type` | `{"text": "Hello!", "use_clipboard": false}` | Type text (auto-uses clipboard for Unicode) |
| `press` | `{"key": "enter", "presses": 1}` | Press a single key |
| `hotkey` | `{"keys": ["ctrl", "c"]}` | Press a keyboard shortcut |
| `wait` | `{"seconds": 1.0}` | Pause between steps |
| `list_windows` | `{}` | List all open windows |
| `focus_window` | `{"title": "Chrome"}` | Bring matching window to front |
| `open_url` | `{"url": "https://google.com"}` | Open URL in default browser |
| `browser_fetch` | `{"url": "https://example.com"}` | Headless Playwright page text fetch |
| `read_file` | `{"path": "C:/Users/you/notes.txt"}` | Read a text file |
| `write_file` | `{"path": "C:/Users/you/notes.txt", "content": "..."}` | Create/overwrite a file |
| `edit_file` | `{"path": "...", "old_text": "...", "new_text": "..."}` | Replace text in a file |
| `list_dir` | `{"path": "."}` | List files and folders |
| `shell` | `{"command": "dir", "cwd": ".", "timeout": 30}` | Run a terminal command |
| `batch` | `{"steps": [{"action": "...", "params": {...}}, ...]}` | Run multiple actions in 1 round-trip |

---

## Emergency Stop & Security

- **Instant Kill Switch:** Slam your mouse cursor to the **top-left corner `(0, 0)`** of your screen to abort any mouse/keyboard action immediately, or press **Ctrl+C** in the terminal.
- **Read-Only Mode:** Set `CONTROL_MODE=observe` in `.env` if you only want the AI to view screenshots and read files without clicking or editing.
- **Never commit `.env`:** `.gitignore` already excludes `.env`, so your `SUPABASE_SERVICE_KEY` stays strictly on your PC even though this repo is public.
