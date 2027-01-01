# LoRa dog tracker

[Verification scripts](scripts/verification/README.md) · The desktop shortcuts stay at the repository root.

[Mac hardware test dashboard and H01–H08 guide](tests/hardware/README.md) covers the local, on-demand suite. Missing device, build or receiver evidence blocks acceptance. Keep local test inputs in ignored `test-inputs/` and results in ignored `test-reports/`. Hardware mappings belong in `test-inputs/hardware/`. Never commit private inputs or captured evidence.

[Before merging](tests/README.md#before-merging) · Pushes run Linux-only lightweight checks. Mark a draft PR into main ready for review to run affected ordinary suites. Fault audits require a separate manual request. Recheck the candidate receipt before merging.

[Cross-platform packet checks](tests/fixtures/README.md#cross-platform-state-sequence) compare the dashboard, Android and iOS after each of 18 synthetic packets.

[Architecture](docs/ARCHITECTURE.md) · [Tracking behaviour](docs/TRACKING_BEHAVIOUR.md) · [Releases and rollback](docs/RELEASING.md) · [Unified verification and platform launchers](tests/README.md#unified-verification) · [iOS simulator, replay, recovery, messaging and compass](tests/ios/README.md) · [Android build, packet replay and recovery checks](tests/android/README.md) · [iOS fault audit](tests/ios/README.md#controlled-fault-audit) · [Android fault audit](tests/android/README.md#controlled-fault-audit) · [Test effectiveness](tests/mutations/README.md) · [Dashboard integration](tests/README.md#dashboard-integration) · [Synthetic packets](tests/fixtures/README.md) · [Shared verification scenarios](tests/SCENARIOS.md)

## Repository layout

See the [migration guide](docs/MIGRATION.md) for old and new paths. Each component owns its build, dependencies, documentation and release version. Use the [reproducible build guide](docs/BUILDS.md) for pinned installations. The root requirements file remains a flexible desktop shortcut.

| Component | Start here |
|---|---|
| Android 8.1+ · 0.1.5 (6) | [GPS source and restoration](apps/android/USER_GUIDE.md#gps-and-safety) · [Failed saves](apps/android/USER_GUIDE.md#if-settings-cannot-be-saved) · [Android Studio setup](apps/android/README.md#build-and-run) · [Release signing](apps/android/README.md#optional-release-signing) · [User guide](apps/android/USER_GUIDE.md) · [Field checklist](apps/android/ACCEPTANCE.md) |
| iPhone | [Xcode project and signing](apps/ios/README.md) |
| Desktop | [Mesh Toolkit and standalone commands](apps/desktop/README.md) |
| Web dashboard 0.2.5 | [Server setup](backend/tracking_service/README.md) · [Receiver password recovery](backend/tracking_service/README.md#reset-a-forgotten-receiver-password) · [Maps, optional route history and receiver settings](apps/web/README.md) |
| Python library | [Radio without Qt](libraries/radio/README.md) |

## Local web dashboard

Use [Dog Tracking v0.2.5](apps/web/README.md) for a shared home map. Start the [tracking service](backend/tracking_service/README.md#first-launch) on a PC or Mac and open http://127.0.0.1:8000. In **⚙ Settings → Home receiver**, use the terminal setup code to set the receiver password. Select one Wi-Fi, USB or Bluetooth LE radio.

The host collects reports while browsers are closed. Map, Status and Messages share the receiver. SQLite retains the latest registered readings. [Track history](apps/web/README.md#track-history) is optional and off by default. Each enabled node keeps up to 100 points at the default setting. Mesh Toolkit’s independent CSV recordings stay separate.

Use [trusted LAN access](backend/tracking_service/README.md#trusted-lan-access) for a second device. After first setup, stop the local server with Ctrl+C. Double-click **Start Dashboard.bat** (Windows) or **Start Dashboard.command** (Mac) for guest viewing. Try http://dogtracker.local:8000 on devices with local name resolution. On Mac the launcher uses Bonjour. The terminal QR uses the current IP for clients that cannot resolve `.local`. Anyone with network access can read locations, saved tracks and messages. Unlock Settings to change shared data or broadcast. HTTP is unencrypted. Keep the service private. [Pi deployment and remote access](deployment/raspberry_pi/README.md) remain future work.

See the [acceptance checklist](tests/README.md) for the distinction between simulated and physical checks.

## Dog Tracking for iPhone

**[User manual](apps/ios/USER_GUIDE.md)** · [Quick start](apps/ios/USER_GUIDE.md#quick-start) · [Map controls](apps/ios/USER_GUIDE.md#map-controls) · [Troubleshooting](apps/ios/USER_GUIDE.md#troubleshooting)

[Fast connection](apps/ios/USER_GUIDE.md#fast-connection-and-node-downloads) skips the remote directory by default. In **Tracking → Handheld receiver**, tap **Download node database** to load names on demand.

**1.3.2 (build 42) · Message interruption diagnostics**

[Status](apps/ios/USER_GUIDE.md#position-and-age) separates iPhone receipt, handheld reception and GPS or battery sample times. Map and Compass warn about old or undated fixes. [Hiking health](apps/ios/USER_GUIDE.md#hiking-health) shows when the selected source or Bluetooth feed needs attention. A Bluetooth write cannot confirm reception on another radio. Even during a healthy hike, [check the origin and target warnings](apps/ios/USER_GUIDE.md#is-it-safe-to-follow-the-arrow) before following the compass.

The iPhone can now supply the handheld’s mesh location and change its onboard GPS mode. Read the [upgrade notes](apps/ios/USER_GUIDE.md#upgrading-to-100) before switching sources. Start [Hiking Mode](apps/ios/USER_GUIDE.md#hiking-mode) in Tracking to request Bluetooth reception while locked. With iPhone GPS selected, the phone also continues supplying fresh fixes for mesh sharing. Stop returns to normal foreground behaviour. During a hike the app tries to recover the same handheld and verifies its GPS settings before resuming. See [Bluetooth recovery](apps/ios/USER_GUIDE.md#bluetooth-recovery). Enable [Hiking alerts](apps/ios/USER_GUIDE.md#hiking-alerts) in Tracking for channel notifications and connection warnings. Tap a text alert for Messages or a connection warning for Tracking. Delivery is best effort. Check **Last hiking text** in Tracking for the latest alert decision.

The app opens on Map with last reported positions for dogs, hiking companions and base stations and the handheld connection status. Each profile’s coloured circle contains a white paw, walker or antenna. In **Status**, turn off **Show on Map** for any profile to collapse its Status details and exclude it from markers and map framing while continuing to receive reports. Open [Compass](apps/ios/USER_GUIDE.md#compass) for an arrow in the selected profile’s map colour, true bearing, straight-line distance, relative height and report age for the selected profile. Choose [GPS source](apps/ios/USER_GUIDE.md#gps-source) in Tracking for all tabs. On firmware 2.7.26.54e0d8d, confirming iPhone GPS can disable onboard GPS persistently and reboot the handheld. Reconnect to verify. Foreground phone fixes can then be broadcast over the mesh. The unlabelled person marker shows your position. Tap a dog, walker or station icon to select it and see the distance from your position. Use **Tracking** to connect a Meshtastic handheld over Bluetooth LE, [add profiles](apps/ios/USER_GUIDE.md#people-and-base-stations) and select one for the distance line on Map. After renaming a handheld, use [Reset receivers](apps/ios/USER_GUIDE.md#reset-receivers) to forget the saved connection and scan again. Open [Status](apps/ios/USER_GUIDE.md#status) for a pinned handheld summary and every saved profile’s last battery report, position time, distance and relative height using the source chosen in Tracking. Verify live reports before locking the phone. Compact [position and battery ages](apps/ios/USER_GUIDE.md#position-and-age) such as `45s`, `12min` and `10hrs` use each report’s own iPhone receipt time.

**[Messages](apps/ios/USER_GUIDE.md#messages)** — Open one group chat per enabled channel on the connected handheld. Saved profile names appear beside incoming node IDs without a directory download. Use [Share my position or Request assistance](apps/ios/USER_GUIDE.md#share-your-position-or-request-assistance) to broadcast the selected location as both text and a native Meshtastic position. On reconnect the app imports available queued channel texts and restores up to 100 messages per channel with unread counts. See [message history and privacy](apps/ios/USER_GUIDE.md#message-history-and-privacy). Use **Fetch Messages** at the top left of Messages to check the connected handheld’s queue. Catch-up is best effort. A successful Bluetooth write does not confirm delivery to another hiker. Always arrange a backup plan.

**[Offline walks](apps/ios/USER_GUIDE.md#offline-map)** — Download the visible area in Dog Tracking before leaving coverage. One local OpenStreetMap road and trail map works alongside Bluetooth and GPS. Standard and Hybrid use Apple Maps online.

For installation, follow [Open in Xcode 16.2](apps/ios/README.md#open-in-xcode-162) and [Sign and run](apps/ios/README.md#sign-and-run). Use a physical iPhone running iOS 16 or later. The [device checklist](apps/ios/README.md#physical-acceptance-checklist) covers reconnection, multiple dogs and map behaviour.

For a walk, follow the [pre-departure checks](apps/ios/USER_GUIDE.md#before-you-pocket-the-phone). Hiking alerts work with either GPS source. Unread counts stay inside Messages. The phone icon has no unread counter.

## Mesh Toolkit

**[Mesh Toolkit 1.9.4 user guide](apps/desktop/USER_GUIDE.md)** · [Connection diagnostics](apps/desktop/USER_GUIDE.md#connection-diagnostics) · [First recording over Wi-Fi](apps/desktop/USER_GUIDE.md#first-recording-over-wi-fi) · [Troubleshooting](apps/desktop/USER_GUIDE.md#troubleshooting)

Open [apps/desktop/mesh_toolkit.py](apps/desktop/mesh_toolkit.py) in VS Code and select the project's virtual-environment interpreter (`.venv` on Windows, `venv` on macOS). For a fresh checkout, [install the dependencies](#set-up-the-position-logger-and-viewer) first. On macOS, launch from the terminal using the command below.

- **Radio** lists each receiver in a table with its short name, communication type, interface, connection state, active applications, known nodes and last packet age. Choose **USB serial** and a port, [**Bluetooth LE**](apps/desktop/position_logger/README.md#bluetooth-le) and a discovered device, or [**Wi-Fi (LAN)**](apps/desktop/ui/README.md#wi-fi-on-a-local-network) and a discovered receiver or manual host on TCP 4403. Click **Connect** and wait for **Connected**. Sessions use `type-interface-shortName`, for example `USB-COM6-SLVR`. If the receiver has no short name, its ID is used when available. The first ready receiver is offered to **Monitor**, **Messages**, **Log** and **Telemetry**. Each tab has its own receiver selector.
- [**Messages**](apps/desktop/USER_GUIDE.md#messages) lets you choose a connected receiver and enabled channel, read timestamped group text and broadcast a reply with **Send** or Enter. Submission does not confirm delivery. No chat history is written to disk by the app.
- **Log** and **Monitor** can run together on that one connection, in either start order. Start or stop each independently. To [record multiple trackers](apps/desktop/position_logger/README.md#record-several-trackers-together), click **Add** and **Start** for each tracker, even while others are recording. **Start all** starts idle rows. **Stop all** closes all active files. Each tracker has its own start time, CSV, counters and distance line.
- Recording status, progress, time, counters and controls stay on **Log**. Switching tabs leaves capture running. Return to **Log** to stop it.
- **Log → Review recording** lets you open one tracker CSV from the most recent run. It becomes available when the CSV is ready. Click again to refresh the snapshot while logging or after stopping.
- **[Map](apps/desktop/USER_GUIDE.md#map)** shows one last-known dot per node across all connected receivers. Click a row to centre on its position. No recording is required.
- **[Telemetry](apps/desktop/USER_GUIDE.md#telemetry)** sits immediately before **Review**, the last tab. Choose a connected receiver, then add any remote node by name or ID. **Add all** adds only bold nodes, which sent telemetry during this connection. Compare battery or external power icons and GPS coordinates with altitude, receipt time and fix time. The receiver stays above the list. No recording is required.
- **Review → Open CSV…** opens any saved recording, even without a radio connected. Click a map dot or a gap chart dot to select and scroll to its CSV row. Right-click to place a receiver and measure to the selected point, or to the latest valid point when nothing is selected. Switching tabs preserves the open file and the recording session. Closing the window requests a clean stop from any tab.

### Monitor

Bold names in the sender dropdown indicate any packet heard on this connection. In **Log → Tracker**, bold indicates a position packet. In **Telemetry**, bold indicates a telemetry packet. Quiet nodes remain selectable.

Use **Monitor** for a live, read-only view of packets delivered by the connected Meshtastic receiver. It does not change radio settings, send mesh messages or write a CSV.

1. Connect on **Radio**. On **Monitor**, check **Connected receiver**. With multiple devices you can choose a different connected receiver for each idle tab.
2. Click **Start monitor**. The console starts with **All nodes**. Each line shows local callback time, application, sender and available details. The timestamp includes time spent waiting for delivery to the callback. [Receiver-local reports](apps/desktop/USER_GUIDE.md#why-the-receiver-sends-extra-telemetry) can appear alongside mesh traffic. The monitor shows only packets the receiver delivers to the Python API.
3. Choose **All messages**, **Text message**, **Telemetry**, **Position**, **Encrypted** or another Meshtastic application type to filter retained and incoming packets. This combines with the sender filter. While recording, Log shows all incoming positions in the same format. Selected trackers appear in green. Other senders appear in light grey and do not affect CSVs, counters or map tracks. Search **Sender** by short name or `!nodeid` and select a match. Check the ID beside duplicate names. You can also enter a full ID and press Enter before the first packet. **All nodes** restores the retained history without reconnecting.
4. **Stop monitor** ends only the display subscription. Recording continues. Starting the monitor again clears its history and filter. Changing tabs keeps both consumers running.

The last 2,000 packets stay in memory. Under heavy load the console reports dropped packets. Decoded text and coordinates can be sensitive. Unknown or encrypted traffic shows metadata only. **Encrypted** selects packets the receiver delivers as encrypted. Messages already decoded by the receiver keep their application type. No SDK configuration or raw payload dump is displayed.

### Disconnecting and switching receivers

- In Log, **Stop** finalises one CSV and **Stop all** finalises all active CSVs. The receiver stays connected on all three transports. To release the radio, stop its consumers, select the session on **Radio** and click **Disconnect selected**. Once cleanup finishes, the session disappears from the list. Connection diagnostics retain the disconnect message and any errors. Closing the app also finalises recording before releasing receivers.
- Connect distinct receivers over any combination of USB serial, Bluetooth LE and Wi-Fi. Each live tab uses one receiver at a time. Follow the [two-radio walkthrough](apps/desktop/USER_GUIDE.md#using-multiple-receivers). The first session to claim a Meshtastic node ID keeps it.
- The receiver selector locks while its tab is running. Stop that tab before switching. If a link drops, check the connection diagnostics on **Radio**, reconnect and restart the affected consumers manually. A new recording creates new files.

See [the radio package guide](libraries/radio/README.md) for ownership, packet flow and cleanup.

### Launch from the repository root

Windows PowerShell

```powershell
.\.venv\Scripts\python.exe ".\apps\desktop\mesh_toolkit.py"
```

macOS

```sh
PYTHONPATH="$(venv/bin/python -c 'import sysconfig; print(sysconfig.get_path("purelib"))')" \
  venv/bin/python "apps/desktop/mesh_toolkit.py"
```

## Code and module guides

Start with the [Python tools guide](docs/README.md) for entry points, dependencies, data flow and the files to edit for each feature. The [Radio backend](libraries/radio/README.md) and [Radio tab](apps/desktop/ui/README.md) have separate responsibilities. [Monitor](apps/desktop/radio_monitor/README.md), [Log](apps/desktop/position_logger/README.md) and [Review](apps/desktop/position_viewer/README.md) use the [shared components](apps/desktop/shared/README.md).

## Standalone tools

- [Position logger](apps/desktop/position_logger/README.md) records live Heltec position packets via a LilyGo connected by USB, Bluetooth LE or local Wi-Fi (desktop). Use the [desktop controls](apps/desktop/position_logger/README.md#desktop-controls) or the command line.
- [Position viewer](apps/desktop/position_viewer/README.md) displays CSV recordings on a map, graph and table with timing and GPS statistics.

Each guide includes installation and run commands for that tool alone.

## Set up the position logger and viewer

Install 64-bit Python 3.12. Open the cloned repository folder in VS Code and choose **Terminal → New Terminal**. Run the two lines for your system once per checkout. The first creates a virtual environment and the second installs all Python dependencies for both tools.

### Windows PowerShell

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r apps/desktop/requirements-py312.txt
```

### macOS

```sh
python3.12 -m venv venv
venv/bin/python -m pip install -r apps/desktop/requirements-py312.txt
```

If you already have this checkout's Python 3.12 environment, run only the install command for your platform. On macOS, use a visible directory name such as `venv`: Qt may ignore platform plugins installed inside a hidden dot-directory.

```sh
python -m pip install -r apps/desktop/requirements-py312.txt
```

See the [logger guide](apps/desktop/position_logger/README.md) for USB and Bluetooth setup and capture commands and the [viewer guide](apps/desktop/position_viewer/README.md) for opening CSVs and setting up optional Hybrid imagery.

### Recording safety and headless use

The [radio-only setup](libraries/radio/README.md#qt-free-install) also runs the CLI without Qt. For the full app see the [Windows and macOS launch commands](apps/desktop/README.md#first-launch) and [smoke checklist](apps/desktop/README.md#smoke-checklist).

New recordings use `apps/desktop/position_logger/data/`. Older recordings remain in `tools/Position App/position_logger/data/` or `tools/position_logger/data/`. All three are ignored by Git. Open either location in Review. There is no automatic migration. An existing CLI output is protected unless you deliberately supply both `--output` and `--overwrite`. Stop waits for eligible packets already in transit before closing the CSVs.

### Resuming Mesh Toolkit

The title shows the app version and, when available, the checkout revision. If Wi-Fi was selected at exit, the next launch refreshes local radio discovery automatically. On restart, check the remembered port, BLE device or LAN endpoint and click **Connect**. Log restores tracker IDs for that receiver and remembers timed or manual duration. Check the selection before starting. Startup discovers USB or BLE devices or restores the LAN fields without scanning the network.

**Radio** shows packet age for each connection. **Quiet** means at least 60 seconds since the last packet on a connected session. **Log → Open Data Folder** opens the current recordings directory. **Clear Diagnostic Console** affects only the visible history in its tab. See [desktop preferences](apps/desktop/README.md#desktop-preferences) for storage and fallback behaviour.

### Local Wi-Fi receiver

If you installed the app before Wi-Fi discovery was added, rerun the [dependency installation](#set-up-the-position-logger-and-viewer) for `zeroconf`. In Mesh Toolkit, choose **Radio → Wi-Fi (LAN) → Refresh**, select a discovered Meshtastic receiver and click **Connect**. Check **Connection diagnostics** for Wi-Fi refresh timings and advertised endpoints. After Connect, the same console reports SDK setup progress and configuration completion. USB serial, Bluetooth LE and Wi-Fi all start with [Fast connection](apps/desktop/USER_GUIDE.md#fast-connection-and-node-downloads) enabled. To fetch saved node names later, stop Monitor and Log on that receiver, select its row and click **Download node database**. If discovery is unavailable, use manual entry. After enabling Wi-Fi, cycle through the receiver’s display screens to find its assigned IP address. If your firmware has no Wi-Fi screen, check the router’s DHCP list. In **Radio → Wi-Fi (LAN)** enter that address, leave TCP at **4403** and click **Connect**. This normally disables BLE on that node. Use a trusted LAN only. Never forward TCP 4403 to the internet. See the [configuration and bench checklist](apps/desktop/ui/README.md#wi-fi-on-a-local-network). No extra Python packages are required.

## Automatic branch cleanup

GitHub deletes merged PR branches when **Automatically delete head branches** is enabled in the repository settings. To enable local cleanup, run this once from the root of each clone.

```sh
./scripts/setup-git.sh
```

The installer copies the [hooks](.githooks/) into the clone's Git hooks directory and enables `remote.origin.prune`. Switching branches cannot change the installed scripts. To update them, review any differences, move the old copies aside and rerun the installer.

After merging a PR, run `git switch main` and `git pull --ff-only`. Fetching prunes stale references to branches on origin. Switching to main or completing a merge or fast-forward on main runs [local cleanup](.githooks/cleanup-branches.sh). A fetch alone does not delete local branches.

Cleanup uses `git branch -d` only for branches merged into `origin/main` whose same-name upstream on origin is missing. It skips main and branches checked out in any worktree. Squash and rebase merges can leave local branches for manual review.
