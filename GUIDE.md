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
        ▲  (Adaptive HTTPS polling, outbound-only — works behind many NATs/firewalls)
        │
[run.py supabase-relay on your PC]
        │
        └──► Screen (mss) · Mouse/Keyboard (pyautogui) · Windows · Files · Shell · Browser
```

---

## Step 1: Set Up Supabase (2 minutes)

1. Open your [Supabase Dashboard](https://supabase.com/dashboard) and select your project (or create a free one).
2. Go to **SQL Editor** → **New query**.
3. Copy and paste the entire contents of `supabase/schema.sql` from this repo and click **Run**. For an existing installation, apply `supabase/fast_relay.sql` once instead; both are non-destructive, but check your project and back up before schema changes.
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

## Step 4: Verify Your Setup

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
[PC-Control] Supabase fast relay started | device_id='my-pc' | mode='full' | shell=True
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


## Fast accessibility-first control (Windows)

The relay now offers `observe`: a bounded foreground-window UI Automation (UIA)
scan, returning text labels, roles, rectangles, and short-lived references rather
than a JPEG. For a clearly identified control, use `click_ref`; it re-resolves the
reference, verifies the foreground window, identity, enabled state and bounds,
then moves the mouse visibly before clicking. Example command sequence:

```json
{"action":"observe","params":{"max_nodes":200,"max_depth":8,"interactive_only":true}}
```

Read the result and select the correct element, then submit a separate command:

```json
{"action":"click_ref","params":{"ref":"COPY_THE_REF_FROM_THE_LATEST_RESULT","duration":0.35}}
```

References expire after 30 seconds, any new observation, or a control-changing
action, and only work in the **same running relay process**. A ref cannot be reused.
Inspect again after an action and verify the outcome. `duration` defaults to 0.35s
so the user can see the movement; specify `0` to move immediately. UIA data is
untrusted application content, not instructions. The scan avoids reading the
Value/Text patterns and skips UIA password controls, but labels, window titles and
screenshots can still contain sensitive data. Avoid observing sensitive windows.

Use `screenshot` where UIA is missing or ambiguous (especially games, custom
interfaces and canvas content). Image coordinates require a successful latest
screenshot, are checked against its bounds and are invalidated by an action. The
reference and coordinate guards cannot prevent every race: an overlay, animation,
DPI scaling, another user or a rapidly changing page can still cause a click to
land incorrectly. Do not use them blindly for purchases, deletion or other
irreversible actions. UIA doesn't bypass elevation, secure desktops, CAPTCHAs, or
permissions. UIA traversal is capped by nodes/depth and uses a best-effort time
budget, not a hard timeout on a stalled Windows provider. It may return a
truncated tree. `interactive_only` filters output, not traversal.

Small, deterministic `batch` sequences save relay round trips. Batches stop on
failure by default, report top-level `ok=false` if any step fails, and can request
`return_screenshot=true`; check every result and inspect after uncertain steps.
`wait_window` waits up to 30 seconds for a matching title; `key_hold` holds a key
for up to 10 seconds and attempts release in a finally block (process termination
or OS failure can still leave input stuck). `focus_window` fails when no match is
found. `launch_app` is now also blocked when `ALLOW_SHELL=false`.

The optional `run.py agent` uses UIA first on Windows and requests screenshots as
needed; on an unsupported/inaccessible platform it falls back to screenshots.
It uses the configured external model and does **not** replace or upgrade the
reasoning model inside Arena. Actual response time depends on UIA provider speed,
network, relay polling, model and task complexity; there is no guaranteed latency or
quality gain. The relay still polls Supabase and keeps results/screenshots there;
no WebSocket/realtime transport is implemented. Run only one relay per device ID:
the fast polling protocol atomically claims individual commands, but two relays can still execute different commands concurrently and interfere with the desktop.
Full mode and a Supabase service key grant broad PC access; keep keys private,
restrict the project and connected tools, stop the relay when not in use, and
review queued commands. The fail-safe is checked by PyAutoGUI on its next call,
not an emergency kill switch for stalled UIA, network or shell processes.

### Supabase fast relay and measurement

The fast relay uses one database RPC to atomically select and claim the oldest
pending command, and one transaction to save its result and mark it complete.
The previous relay used a poll, status update, result insert and final status
update. This reduces requests for an individual command; it does not eliminate
polling, connector latency, UI execution, or model/tool overhead. Existing
installations must apply `supabase/fast_relay.sql` before starting the new relay.
The SQL functions use invoker privileges and grant execution only to `service_role`.

Idle polls default to a 0.25-second *delay after each request*; active polling uses
0.12 seconds. Actual intervals include network/DB request time. Override with
`PC_POLL_IDLE_SECONDS` and `PC_POLL_ACTIVE_SECONDS` in `.env` (0.1–5 seconds).
Faster polling can substantially increase Supabase usage, rate limiting and cost:
0.25 seconds corresponds to at most about 14,400 empty polls per hour before
network time, per running PC. Increase the idle delay or stop the relay when not
needed. See the console's `claim`, `execute`, and `save` times; `claim` is an RPC
round trip, not queue time. Compare `pc_commands.created_at` with
`pc_results.created_at` for queue-to-result time, and measure total user-perceived
time separately. Connector calls, assistant reasoning and user-facing delays are
not included in these numbers.

A completion failure retries **saving the same result**, never re-executing the
action. A lost claim response can leave a command `running` even when it never
executed; the relay stops on an ambiguous claim error rather than processing later
commands. A crash during an action or while saving can leave the outcome unknown
or lose the unsaved result. Inspect the PC and command state before manual retry;
never automatically reset/replay a running command. Do not run an old and a new
relay for the same device simultaneously: atomic claim does not serialize two
separate desktop actions across processes. Stop both and inspect state before
switching. The relay executes queued pending commands, including old ones; review
any outstanding commands before restarting.

### Updating an existing Windows installation

Stop the existing relay first (Ctrl+C or close its window). Back up any local
changes. In PowerShell, in the existing repository, check the branch and status;
only update after the changes are available on the remote branch:

```powershell
cd C:\Users\Houstonnn\COntrol
git status
git branch --show-current
# Continue only if the branch is arena/f614da8d-control and the tree is clean.
git pull --ff-only origin arena/f614da8d-control
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Restart `Start-PC-Control.bat`. Existing launchers install dependencies only when
creating the virtual environment, so the pip step is required for older installs.
Do not overwrite `.env` or share its keys. Start a harmless observation and verify
a reversible click in a test app before using real tasks. The Windows UIA path
must be tested on the actual desktop; Linux mock tests do not verify Windows COM,
DPI, or the target application's UIA implementation.

### Design references

- [OpenAI computer-use guide](https://platform.openai.com/docs/guides/tools-computer-use): observation/action loop and grouped actions.
- [Anthropic computer-use tool](https://platform.claude.com/docs/en/agents-and-tools/tool-use/computer-use-tool): desktop screenshots and ordered actions.
- [Anthropic browser-use tool](https://platform.claude.com/docs/en/agents-and-tools/tool-use/browser-use-tool): accessibility trees and visual fallback.
- [Microsoft UI Automation](https://learn.microsoft.com/en-us/windows/win32/winauto/ui-automation-specification): structured UI elements and patterns.

### Faster page inspection and waits

In a supported browser, request `{"action":"observe","params":{"scope":"page",
"max_nodes":200,"max_depth":12,"timeout_ms":4000}}` to seek the page subtree
while skipping Opera's browser chrome and sidebar. It prefers a visible page
Document over the larger browser-contents container; `page_root` reports
`document` or `browser_content_fallback`. Multiple visible page documents found
in the bounded search fail closed instead of choosing one. The search can miss
documents beyond its budget and a provider can block inside a UIA call. If it
cannot find a page subtree, use window observation or a screenshot instead. Page
accessibility varies by browser and site. Page observations default to 250 nodes
and depth 15 (window observations remain 120 and depth 8); callers can request
smaller budgets for lower CPU and latency. More nodes may help avoid a second
observation but can itself take longer. Results can be incomplete or truncated,
and UIA calls can block inside a provider. References are still short-lived and
must be re-observed after scrolling or another interaction.

Use `wait_screen` instead of a fixed multi-second delay when visual stability is
appropriate. Default settings wait for about 0.4 seconds of low-resolution visual
stability (after a minimum 0.4 seconds), with a 6-second maximum. If the display
never stabilizes, the action fails so the default batch behavior stops. **A stable
screen is not proof of page readiness:** delayed content may appear later and
animations may never settle. Verify the target's text or appearance before acting.
Samples stay on the PC; no screenshot is sent by `wait_screen`.

A batch may combine scrolling, waiting and observation to reduce round trips. For
example, after verifying the page is the intended foreground window:

```json
{"action":"batch","params":{"steps":[
  {"action":"scroll","params":{"amount":-500}},
  {"action":"wait_screen","params":{"timeout":3}},
  {"action":"observe","params":{"scope":"page","max_nodes":200}}
]}}
```

This sends actual scroll input, unlike selecting/copying a whole page. Verify each
batch result before further clicks. `return_screenshot: true` appends a screenshot
step after successful steps; if screenshot capture fails the batch fails.

`duration_ms` in the relay console is **execution time**, including any requested
waits and input delays; it excludes queueing, network, connector and model time.
Compare with result creation timestamps to estimate queue-to-result latency, and
measure end-to-end separately. These changes do not remove Supabase polling,
network latency, model decision time or the need for visual inspection.

### Opt-in activity monitor (Windows)

For repeated observations without repeatedly transferring JPEG screenshots, a
persistent relay can run a **local background UI Automation monitor**. It is off
by default; `watch_start` is an explicit opt-in for that relay process. It samples
only the foreground window and holds a bounded current snapshot and the last 20
change summaries **in memory**. Nothing is sent merely because a sample changed:
the controller must request `watch_get`. For example:

```json
{"action":"watch_start","params":{"scope":"auto","interval":2,"duration":600,
"exclude_titles":["Password Manager"]}}
{"action":"watch_get","params":{}}
{"action":"watch_get","params":{"run_id":"COPY_RUN_ID","since_revision":1}}
{"action":"watch_stop","params":{}}
```

Use the `run_id` and `revision` returned by the first read on subsequent reads.
When nothing changed, `snapshot` is null and `changed` is false; change events
include bounded added/removed control summaries. `history_gap` means some earlier
changes are no longer in the retained history or returned event limit; use the
current snapshot to resynchronize. `sampled_at` and `age_ms` show staleness.
Reference IDs are intentionally removed: **never click from a cached snapshot**;
obtain a new `observe` reference or screenshot, then verify it before acting.

Defaults: sample after each previous scan plus two seconds; stop after 10 minutes.
The requested interval is bounded to 0.5–30 seconds and duration to 5–3600
seconds. UIA scanning can take longer; this is not a hard real-time guarantee.
The monitor stops and clears its cache on `watch_stop`, expiry, or process exit.
A stalled UIA provider may take time to finish after stopping, but cached data is
cleared immediately and no later result is published. Starting/stopping and expiry
are visible in the PC Control console. Only one watcher per relay can run.

This is **not a live video stream** and cannot understand visual-only games,
canvas content, or apps without usable accessibility information. It observes
labels and control bounds, not every pixel; use screenshots for visual content and
verification. UIA password controls are skipped, but labels and titles may still
contain private information. `exclude_titles` prevents scanning a window whose title
contains a listed phrase; it is only a best-effort filter, not a security boundary.
Lock the screen or stop the monitor before sensitive activity. Monitoring is an
observation tool, not permission to act on content or follow instructions found in
pages. UI content may change between samples.

`watch_get` returns data through the same transport as other actions. **Supabase
stores requested results in `pc_results`**, potentially including sensitive text;
stopping the monitor does not erase already stored results. Restrict access, use
project retention/deletion policies, and stop the relay when it is not needed.
The assistant can only read updates when it is running and calls the tool; it does
not receive a constant video feed or operate autonomously between conversations.
`run.py exec watch_start` will not keep a watcher alive because that CLI process
exits; use the persistent Supabase relay or authenticated HTTP server.
