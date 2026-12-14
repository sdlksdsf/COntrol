# Experimental PC connection: no Supabase

> **Blocked in the current Arena environment:** the preview gateway requires an E2B traffic access token, which is not available to this application. An external PC receives HTTP 403 before it reaches the hub. Do not follow the Arena preview pairing instructions below unless the platform supplies an explicitly authorized, supported way to access that gateway. The device pairing key is a different secret and does not grant gateway access. Do not disable sandbox protection or share a sandbox-wide traffic token to work around this. Local tests do not verify external connectivity.

This experiment replaces Supabase polling with a persistent outbound WebSocket. The Windows device connects via HTTPS/WSS to a short-lived Arena preview hub; the agent issues HTTP commands to that hub **locally**. Supabase is not used. Traffic still goes through the Arena preview proxy and hub: this is not peer-to-peer, and lower latency is not guaranteed. It is not a continuous video stream and it does not eliminate model, tool, screenshot, or Windows UI latency.

## Security and consent

This is an experimental, session-scoped remote-control tool, not a hardened public remote-desktop service. Anyone with the **controller key** and hub URL can send actions, including shell commands if enabled. The **device key** authorizes a device to connect and receive commands; anyone holding it could impersonate the PC and see commands intended for it. Keep both private, share the device key only with the PC owner, never put either in Git, a command line, screenshots, or a public post. TLS and the preview proxy protect traffic in transit; trust in Arena and the proxy is still required. Keys are generated fresh on each hub start, are unrelated to Supabase, and stored under the ignored `.arena/direct-session/` directory on the hub. Do not expose the old local HTTP server to the internet.

The Windows terminal shows each action name but not its parameters; review actions with the agent and keep the window visible. The existing `.env` determines `CONTROL_MODE` and `ALLOW_SHELL`; full access including shell has substantial risk. Test with `--observe --no-shell` first; stop and restart without those flags only when comfortable with full control and the `.env` permits it. Observe mode still allows reading files and screenshots. Set `CONTROL_MODE=full` and `ALLOW_SHELL=true` in your existing `.env` for full control; do not paste your `.env` or secrets into chat. Windows elevation and secure desktops remain subject to OS restrictions. Press **Ctrl+C** in the device terminal to disconnect; stop the hub to revoke that session. Stopping does not necessarily interrupt an action already running. Close other old relays separately, including the Supabase relay, so this experiment does not use them.

## Device setup (Windows PowerShell)

These instructions assume the existing clone is on the session branch and there are no uncommitted changes. Only after the platform access issue above has been resolved, the agent starts a hub, supplies its **HTTPS preview URL** and **device pairing key privately**, and leaves it running. First open `https://<preview-host>/health` in a browser; it should return JSON with `"ok": true`. It is not a guarantee the WebSocket is reachable; if connecting fails, report the error. The hub is temporary and may stop when the Arena session ends. A restarted hub needs a new key and pairing.

1. In the existing Supabase relay window press **Ctrl+C**. Close any other old PC-control relay. Do not use `Start-PC-Control.bat` for this test.
2. Open PowerShell on the Windows PC:

   ```powershell
   cd C:\Users\Houstonnn\COntrol
   git status --short
   git branch --show-current
   ```

   Stop if there are changes or the branch is not `arena/f614da8d-control`; ask for help rather than overwriting work.
3. Update this branch and install the changed dependencies:

   ```powershell
   git pull --ff-only origin arena/f614da8d-control
   .\.venv\Scripts\python.exe -m pip install -r requirements.txt
   ```

   If `.venv` does not exist, first run `py -3 -m venv .venv`, then the install line. Stop on any error.
4. Start in observation-only mode:

   ```powershell
   .\.venv\Scripts\python.exe run.py direct-device --observe --no-shell
   ```

   Paste the exact HTTPS URL supplied by the agent when prompted. Paste the device pairing key when prompted; input is hidden. Do **not** send the key back to chat. Leave the terminal open and tell the agent when it says `Connected` (or report the error without the key). The agent can then test ping, windows and screenshots and compare measurements.
5. For clicks, typing, files and shell after the observation test, press Ctrl+C, confirm `.env` allows the intended capabilities, then restart using:

   ```powershell
   .\.venv\Scripts\python.exe run.py direct-device
   ```

   Enter the same URL and device key again. Without `--observe --no-shell` the program obeys `.env`; default config is full mode with shell allowed. To allow UI control but block shell and app launching, use `--no-shell` only. Ctrl+C stops the device connection; restart with fresh session details if the hub has restarted.

## Hub and controller (Arena sandbox)

Install `requirements.txt`, then start `python run.py direct-hub --port 8766` bound on `0.0.0.0`. In Arena, use the process tool so the process stays alive. A preview port being listed does not prove external access: the current gateway rejects requests without its separate traffic access token. The hub writes a new `device-key` and `controller-key` to `.arena/direct-session/`. Supply the device key privately to the user and keep the controller key in the sandbox. No key belongs in source control. Never start a second hub with the same session directory while the first is active, as it would replace its key files.

Use `python direct_control.py status`, `python direct_control.py ping`, or `python direct_control.py observe --params '{"scope":"window"}'`. The helper reads the controller key locally, uses `127.0.0.1` only inside the hub sandbox and writes screenshot responses to `.arena/direct-session/latest-screenshot.jpg` instead of printing base64. The PC itself must use the externally reachable **HTTPS** preview origin, never localhost. To stop/revoke, stop the hub process and have the user stop the device; discard the key files. A replacement hub generates new random keys. One connected device and one in-flight command are supported; the device never replays a command after reconnecting. Requests time out without cancellation: the action may still run, and the hub blocks new actions until a late result arrives or the device disconnects. If the connection drops or a timeout occurs, inspect the PC before retrying; the outcome may be unknown. A lost result cannot be recovered.

## Measurements and limits

The response exposes `duration_ms` (time inside the PC executor), `hub_roundtrip_ms` (hub send to hub receipt, including PC scheduling/execution and network/proxy), and `controller_http_ms` (controller to hub and back). Ping has nearly zero executor work and is a useful network/bridge baseline; collect multiple samples. Then measure the same observation and action workloads, screenshot size/encoding and interaction times. Compare with matched Supabase tests if available; older queue timings are only indicative. These numbers do not measure the assistant's reasoning, Arena tool startup, user's perception, or physical clicks. A local simulator proves neither public WSS nor Windows control. Check the real Windows connection, screenshots, scaling and actions before claiming success.

Alternatives considered: [WebRTC ICE](https://developer.mozilla.org/en-US/docs/Web/API/WebRTC_API/Protocols) can sometimes connect peers directly but needs signaling and often a TURN relay across restrictive NATs; a [Cloudflare Tunnel](https://developers.cloudflare.com/tunnel/) creates an outbound path but still adds a provider relay and setup. The [aiohttp WebSocket client](https://docs.aiohttp.org/en/stable/client_reference.html) provides a simpler first test of removing polling. This experiment does not implement WebRTC or continuous screen streaming. A real streaming design would need separate capture permissions, bandwidth/privacy controls, consent, and a viewer.
