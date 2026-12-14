# Experimental fetch-based connection (no Supabase)

**Status: local integration tests only; real Windows and Cloudflare end-to-end connectivity is not yet verified.** This experiment uses the agent's web-fetch tool to send encrypted, authenticated requests through a temporary Cloudflare Quick Tunnel to a server listening only on the PC's loopback interface. It does not use Supabase, the blocked Arena preview, or polling. It is not peer-to-peer or a persistent WebSocket, and is not a continuous screen stream. Each operation requires a separate web-fetch tool call and manual transfer of its encrypted response to the controller; latency and large screenshot support are unmeasured.

## Security

- A 256-bit random pairing key authenticates and encrypts commands and responses with AES-GCM, using independent request/response keys and fresh random nonces. Never put the key in a URL, shell command, source control, screenshot, or public post. Start with `--observe --no-shell`; observe mode can still read files and take screenshots. Full mode is powerful and subject to OS limits.
- The agent's web-fetch tool only supports GET. Every prepared URL is therefore an **encrypted, short-lived capability for one particular operation**. Anyone who captures it can replay that same prepared operation during its validity window if it has not already executed; do not share or click it. The server caches duplicate responses, and refuses to repeat an operation even if the response cache is evicted. Replays after a restart are rejected by a new session ID. Do not rely on generic browser prefetching for control.
- The random Quick Tunnel URL is publicly reachable; it is not an authentication mechanism. Invalid requests are rejected. Tunnel/web-fetch providers see connection metadata, ciphertext, timing and sizes; the pairing key is not transmitted to them. This is experimental, not independently audited or hardened against denial-of-service. Use only for a supervised short-lived session, and stop both processes when finished.
- The server serializes actions and will not auto-retry. On timeout, disconnect or an error, the action may already have run. Inspect the PC before retrying. The server will stop accepting new operations after 10,000 IDs; restart with a new session. Only a few recent results are cached and results may be lost.

## Windows setup

First stop the previous relay and do not start `Start-PC-Control.bat`. These commands assume the existing checkout is on `arena/f614da8d-control` with no uncommitted changes:

```powershell
cd C:\Users\Houstonnn\COntrol
git status --short
git branch --show-current
```

Stop if the branch differs or files have changed. Then update and install dependencies:

```powershell
git pull --ff-only origin arena/f614da8d-control
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

If the virtual environment does not exist, first run `py -3 -m venv .venv`. In the same terminal start the loopback-only bridge in observation mode:

```powershell
.\.venv\Scripts\python.exe run.py fetch-device --observe --no-shell
```

Enter the pairing key privately supplied by the agent when prompted (input is hidden). Keep that terminal open. The endpoint is not public until the tunnel is started. In a **second PowerShell window**, install Cloudflare's `cloudflared` if needed, per [Cloudflare's Windows installation documentation](https://developers.cloudflare.com/tunnel/downloads/):

```powershell
winget install --id Cloudflare.cloudflared --exact
```

If `cloudflared` is not found after installation, open a fresh PowerShell window and check `cloudflared --version`. Then start the temporary tunnel:

```powershell
cloudflared tunnel --url http://127.0.0.1:8877
```

Send the agent the resulting `https://....trycloudflare.com` URL, **not the key**. Leave both windows open. The agent first tests `/health` and an encrypted ping. Tell the agent if either program reports an error, omitting the key. Ctrl+C in the cloudflared window disconnects the tunnel; Ctrl+C in the bridge window stops the bridge. An already executing operation may still finish. The tunnel hostname changes each time it restarts. A bridge restart creates a new session ID and old operation URLs no longer work. The device and agent clocks must be roughly synchronized (within two minutes).

Once observation is verified, UI or shell access requires stopping the bridge and explicitly restarting without `--observe` (and without `--no-shell` to allow shell). The existing `.env` controls mode and shell when those flags are absent; defaults are full control and shell allowed. Do not expose the older unauthenticated local HTTP server through a tunnel.

## Agent controller

Use `.arena/fetch-session/key` for the key (ignored by git). Fetch the user's tunnel `/health` with the web tool and extract `boot`. Run `python fetch_control.py prepare <origin> <boot> ping`, then use **only the first output line** with `fetch_page`. Copy the returned JSON to an ignored file and run `python fetch_control.py result <file>` to authenticate and decrypt. Never send the pairing key to `fetch_page`. Screenshots are extracted into `.arena/fetch-session/latest-screenshot.jpg`; large response size, web-fetch truncation and tool latency are limitations to test, not guaranteed capabilities. For other actions use `--params` JSON and the existing dispatcher. Keep user data and encrypted request URLs out of public files. The session directory and its key must remain private.
