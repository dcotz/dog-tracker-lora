# Dog Tracking service 0.2.5

[Cross-platform packet checks](../../tests/fixtures/README.md#cross-platform-state-sequence) compare the dashboard, Android and iOS after each of 18 synthetic packets.

One foreground Python process collects the latest readings even when every browser is closed. Keep the computer awake, the process running and the receiver connected. Closing the terminal, sleep or a power loss interrupts collection. No automatic replay. See the [browser guide and acceptance walk](../../apps/web/README.md).

The [shared radio session](../../libraries/radio/README.md) bounds message submission to 15 seconds. An unconfirmed submission returns HTTP 409 and releases the service’s receiver switch guard. Only confirmed SDK submissions enter outgoing history. A blocked SDK call may still transmit, so never retry automatically.

## First launch

Use a checkout containing the dashboard launchers. For a new checkout run `git clone https://github.com/dcotz/dog-tracker-lora.git` and `cd dog-tracker-lora`. Use Python 3.12 from the repository root. No Qt, Node.js, Pi or separate web server. Start without a receiver flag and use **Settings → Home receiver** to choose or switch radios. A fresh installation starts disconnected. Subsequent launches restore the saved choice. Stop with Ctrl+C to change server binding.

Windows PowerShell

```powershell
py -3.12 -m venv .web-env
.\.web-env\Scripts\python.exe -m pip install -r backend/tracking_service/requirements-py312.txt
.\.web-env\Scripts\python.exe -m backend.tracking_service
```

macOS or Linux

```sh
python3.12 -m venv .web-env
.web-env/bin/python -m pip install -r backend/tracking_service/requirements-py312.txt
.web-env/bin/python -m backend.tracking_service
```

Open http://127.0.0.1:8000 on that computer. Use the exact numeric address printed by the server. Default loopback mode rejects host aliases including localhost. For the examples below use the same environment's Python executable in place of `python`, or activate the environment first.

## Receiver administration

The first launch prints a private **Receiver setup code** to the host terminal. Use it under Settings in the dashboard to set a separate password (10–256 characters). Keep terminal output private. Until configured, restarting generates a new code. SQLite retains a random salt and PBKDF2-SHA256 verifier (600,000 iterations). The server keeps 15-minute grants in memory with HttpOnly SameSite browser cookies. Changing the password invalidates other grants. Lock revokes the current browser grant. Host CLI flags remain available to the operator.

GET /api/access reports setup and lock state. POST verifies the current secret and optionally replaces it. DELETE locks. Discovery, receiver selection and disconnection, PUT /api/map-label and PUT /api/pin require the additional grant. The same grant is required to create, edit or delete profiles, change route options, start, stop or clear tracks, and send channel messages. The optional viewing token alone cannot authorise these operations. Map labels and icon colours are stored by node ID in map_labels and shared with connected browsers. Imagery keys stay in the browser. Pins use the actual Meshtastic ID and persist mode and coordinates in SQLite separately from GPS reports. No fixed-position command is sent.

Once configured, the launcher prints the password protection status and recovery command without revealing the password. Use the unlocked Settings mini-map to save receiver positions.

## Reset a forgotten receiver password

Use a terminal on the backend computer as the account running the service. Anyone with shell access and write permission to this data folder can reset the password. There is no browser reset route. Protect the host account and terminal output.

1. Stop the backend with Ctrl+C. This interrupts collection and clears temporary chat.
2. From the repository root, using the same Python environment, run `python -m backend.tracking_service --reset-password`. If you normally use `--data-dir`, pass the same folder here and when restarting.
3. Check the displayed database path. Type **RESET** exactly to confirm. Any other input cancels. Only the receiver administrator record is removed. Profiles, saved readings, routes and recording flags, pins, appearance, receiver selection and the separate LAN token are unaffected.
4. Restart normally. Use the private setup code printed in the terminal under **Settings → Home receiver** to choose a new password. Reload the page if necessary.

The launcher holds a SQLite lock on a separate dashboard.lock file while running or resetting. The file can remain after exit. Leave it in place. If the folder is busy, stop the other process first. A missing database is never created by reset.

## Optional command-line receiver override

Close other clients using the radio. Run discovery once with `python -m backend.tracking_service --discover wifi` (or `usb`, `ble`). Discovery prints available endpoints and exits. Choose **one** launch command and replace the example address with your actual endpoint.

```sh
python -m backend.tracking_service --wifi 192.168.1.50
python -m backend.tracking_service --usb COM6
python -m backend.tracking_service --usb /dev/cu.usbmodem1234
python -m backend.tracking_service --ble AA:BB:CC:DD:EE:FF
```

For SARN use its Wi-Fi screen or discovery result. The host and radio must be on the same accessible LAN with Meshtastic TCP enabled (default 4403, override with `--wifi-port`). mDNS may be blocked even when manual addressing works. For USB use a data cable and the correct serial driver. For BLE grant OS Bluetooth access, pair if required and use the exact discovery identifier (often a UUID on Mac). Fast connection skips the remote node database. An observed reading can populate a newly registered profile. The local radio also supplies cached readings through the SDK. Only accepted position packets can add route points. Failed sessions retry after cleanup plus 10 seconds. Settings and Status show the configured link. Explicit launch flags override the saved selection for that launch. Omit them on future starts to use the browser selection. Disconnect clears the saved choice. The receiver table stores only transport, address and port. USB and BLE selections use host discovery, Wi-Fi accepts manual LAN targets too. The service releases its subscription and waits for worker shutdown before opening a replacement. A pending send blocks switching.

## Trusted LAN access

### One-click guest viewing

1. Run the first two setup commands under **First launch** once. If you already have .web-env, repeat the pip install command to update dependencies. Stop any running server.
2. On trusted home Wi-Fi only, double-click [Start Dashboard.bat](../../Start%20Dashboard.bat) on Windows or [Start Dashboard.command](../../Start%20Dashboard.command) on Mac in the repository root. If needed, run `chmod +x "Start Dashboard.command"` on Mac. Choose your home adapter if prompted. The launcher opens the direct IP in your browser. Keep the terminal open.
3. Set the password before showing anyone the terminal. Share only the QR or http://dogtracker.local:8000. Everyone who can reach the server can see locations, routes, receiver details and messages. Use the existing receiver password to edit or transmit. HTTP is unencrypted. Never forward the port. Restrict inbound TCP 8000 to your trusted subnet and allow local multicast UDP 5353 for mDNS.
4. Stop with Ctrl+C. Restart after an IP or network change to re-advertise the current address. Run one advertiser per LAN. If multicast or .local resolution fails, use the printed IP. Isolated guests may be unable to reach either address.

The launchers use `python -m backend.tracking_service --trusted-lan` in .web-env. [LAN helper](lan.py) lists private IPv4 addresses with ifaddr, encodes the current numeric HTTP address and port in the QR and advertises the HTTP service on the selected interface. On macOS the system Bonjour helper (`/usr/bin/dns-sd -P`) registers both the hostname and the service for the lifetime of the launcher. Stop with Ctrl+C to release both. This leaves the Mac’s computer name unchanged. If the helper cannot start or exits during startup, the service tries Python zeroconf, also used on Windows. Both dogtracker.local and dogtracker.local. are accepted when advertised, each with its own same-origin checks. Multicast restrictions can still prevent discovery. To specify the adapter append `--bind 192.168.1.20` using your computer's own address. Guest mode refuses a nonempty DOG_TRACKER_TOKEN. Remove it only if you intend guest viewing.

### Troubleshooting guest access

- **Missing qrcode or ifaddr** — Rerun the pip install command in [First launch](#first-launch) with the repository’s `.web-env` Python, then reopen the launcher.
- **Only 127.0.0.1 works** — Stop the local process with Ctrl+C and use the guest launcher. In LAN mode use the printed LAN address even on the host computer.
- **IP works but the name fails** — Enter `http://dogtracker.local:8000` including HTTP and the port. HTTPS is unsupported. A successful lookup on the host cannot confirm discovery on another device. Use the numeric QR if the client cannot resolve the name.
- **Neither address works** — Check the process is running, the selected adapter belongs to your home network and the client can reach the host. Guest Wi-Fi isolation can block connections even on the same network. Avoid changing managed security policies.

### Token-restricted viewing

Default access is loopback only. To open on a second device, bind to the **computer's** private IPv4 address, not the radio's. Use a unique random token of 16+ characters. Example addresses below are placeholders. Allow inbound TCP 8000 only on your trusted local subnet. Use `--port` for another browser port.

PowerShell

```powershell
$env:DOG_TRACKER_TOKEN = [guid]::NewGuid().ToString("N")
$env:DOG_TRACKER_TOKEN
.\.web-env\Scripts\python.exe -m backend.tracking_service --bind 192.168.1.20
```

macOS/Linux

```sh
export DOG_TRACKER_TOKEN="$(openssl rand -hex 24)"
echo "$DOG_TRACKER_TOKEN"
.web-env/bin/python -m backend.tracking_service --bind 192.168.1.20
```

The token examples generate a new value each time you run them. The host address and token environment variable apply to the server process. Use the same terminal for launch and keep the token out of Git. The browser connects to the computer on port 8000. Only the computer connects to the radio on its own endpoint, typically TCP 4403 for Wi-Fi.

Visit http://192.168.1.20:8000 from each device and enter that token. Keep it private. The token grants viewing. All shared changes and broadcasts also require the settings password. Use a unique password because LAN HTTP also exposes it to network observers. The token can also protect loopback. Restart invalidates session cookies. Reload and sign in again. HTTP and WebSocket traffic, including credentials, is **unencrypted**. Only use a trusted network. Never port-forward or expose this service publicly. No third-party hosting, remote VPN or automatic Pi startup is configured.

## Architecture and data

- [Launcher](__main__.py) owns endpoint selection and one Uvicorn process. [Receiver](receiver.py) attaches one lossless subscription to the [shared Radio Manager](../../libraries/radio/README.md), consumes FIFO packet snapshots and releases before shutdown. No radio setting writes. The service requests a read-only SDK snapshot on connection and every 60 seconds. getMyNodeInfo() reads the SDK cache, without a mesh request or guarantee of new sensor data. The API check timestamp is independent of packet arrival and GPS time. Unregistered reports remain in memory for registration. Only registered profiles and the selected receiver contribute readings to browser snapshots. Do not run multiple workers against one radio or database.
- [Position ordering](../../docs/TRACKING_BEHAVIOUR.md#remote-position-ordering) also gates route updates. A repeated latest packet or equal source time cannot append a point. Battery ordering stays independent.
- [Store](state.py) validates each registered sender on the event loop. SQLite holds one JSON record per node in `~/.dog-tracking/dashboard.sqlite3` (Windows user home too). Use `--data-dir` to choose another private folder outside the repo. Data is plaintext. Stop before backing up. The [route store](tracks.py) retains opt-in routes and recording flags by node ID in SQLite. The global limit defaults to 100 positions per node (1–1,000). Lowering it immediately trims stopped and active routes. Stop keeps existing points. Clear deletes points without changing the recording flag. The active receiver in Manual only mode does not append GPS points. Cached reads never append points. Chat stays in memory. POST /api/routes/{node}/{start|stop|clear} controls each route. PUT /api/route-options sets the shared limit and fade preference. Snapshots include routes for registered trackers and the current receiver. All viewers can read tracks. Control requires a settings grant. Protect access to the data folder and network. Profile removal deletes the current record and route, without guaranteeing forensic erasure.
- [Snapshot delivery](snapshots.py) builds the same state for GET /api/state and the read-only /live socket. The HTTP middleware protects the first read. The socket checks origin and viewer access before accepting the upgrade. Each client receives changes or a heartbeat after ten seconds.
- [HTTP service](server.py) serves [static browser assets](../../apps/web/README.md), GET /api/state, GET /api/discover/{wifi|usb|ble}, PUT /api/receiver (transport, address, port), DELETE /api/receiver, PUT /api/profile?create=true (omit flag for edits), DELETE /api/profile/{node} and POST /api/messages (slot, text, generation). Session access via POST /api/login using a raw token and HttpOnly SameSite cookie when enabled. Mutations and sockets require the exact same origin.
- Compared to [Atlas's master design](https://chatgpt.com/space/page_f080d6c201b08191a81618dd63ee8de1), this first deployment uses a PC or Mac with one selectable transport rather than fixed Pi/BLE. WebSocket /live replaces SSE by agreement. It sends full snapshots on change plus a 10-second heartbeat. Slow or resumed browsers resynchronise with current state. REST adds channel submission. Local shared access precedes VPN deployment. Browsers have no locked-screen guarantees.

The [Python 3.12 lock](requirements-py312.txt) includes Meshtastic 2.7.11, FastAPI 0.170.1, Uvicorn 0.58.0 and websockets 15.0.1. See [build guidance](../../docs/BUILDS.md) for updates. See [verification status and physical acceptance](../../tests/README.md).

## Automated dashboard verification

See the [integration instructions](../../tests/README.md#dashboard-integration) for the test environment. Run `python scripts/verification/run_tests.py --backend --dashboard` from the repository root after setup. The temporary server checks credentials, 15-minute grant expiry, password persistence and message submission with simulated success, failure and receiver changes. Keep the physical acceptance steps separate. SQLite checks cover RX-only ordering and queued positions from before Track or Resume.

### Failed requests

HTTP 422 covers invalid message data. HTTP 409 covers receiver conflicts and uncertain submission. Check the detail before resending. HTTP database errors retain status 500 with a storage warning. Check free space and database permissions on the host. The service logs the SQLite exception class without database contents.
