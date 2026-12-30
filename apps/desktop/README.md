# Mesh Toolkit

**[Open the user guide](USER_GUIDE.md)** for setup, all seven tabs, maps and troubleshooting. To connect over Wi-Fi, choose **Radio → Wi-Fi (LAN) → Refresh**, select a result and click **Connect**. For manual entry, [find the IP on the receiver display](USER_GUIDE.md#wi-fi-lan) and use **Radio → Wi-Fi (LAN)** with TCP port **4403**.

[Back to the repository](../../README.md) · [Combined launcher](mesh_toolkit.py)

Use the combined desktop app for live monitoring, channel messages, telemetry, logging and reviewing recordings. See [which view to use](USER_GUIDE.md#choose-the-right-view) and [how to distinguish receiver reports from tracker traffic](USER_GUIDE.md#why-the-receiver-sends-extra-telemetry). For a stalled send during capture see [Messages](USER_GUIDE.md#messages). The CLI, standalone logger window and standalone viewer are also supported. Keep the whole checkout together. A standalone tool has its own entry point but still imports sibling packages.

## Using the same hardware as the dashboard

The [web service](../../backend/tracking_service/README.md) and Mesh Toolkit import the same [radio library](../../libraries/radio/README.md). Each process owns its own sessions. To use the dashboard receiver in Mesh Toolkit, disconnect it in the dashboard or stop the service first. Closing the browser alone leaves the service connected. Use a second receiver for simultaneous comparison.

## First launch

Use 64-bit Python 3.12 with compatible PySide6 wheels. Open the **repository root** in VS Code. In **Terminal → New Terminal**, run the block for your platform. If the platform-specific environment already exists (`.venv` on Windows or `venv` on macOS), skip its creation. After setup choose **Python: Select Interpreter** and select that environment. Use a visible directory name on macOS: Qt may ignore platform plugins installed inside hidden dot-directories. The macOS launch command also sets the environment's package path explicitly.

### Windows PowerShell

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r apps/desktop/requirements-py312.txt
.\.venv\Scripts\python.exe "apps/desktop/mesh_toolkit.py"
```

### macOS

```sh
python3.12 -m venv venv
venv/bin/python -m pip install -r apps/desktop/requirements-py312.txt
PYTHONPATH="$(venv/bin/python -c 'import sysconfig; print(sysconfig.get_path("purelib"))')" \
  venv/bin/python "apps/desktop/mesh_toolkit.py"
```

## Entry points

Use the same interpreter as above with these paths. In an activated environment use `python`.

| Goal | Command from the repository root | Needs a radio |
| --- | --- | --- |
| Radio, Monitor, Messages, Log, Map, Telemetry and Review | `python "apps/desktop/mesh_toolkit.py"` | Only for live work |
| Radio and Log only | `python "apps/desktop/position_logger/position_logger_hmi.py"` | To record |
| CLI options | `python "apps/desktop/position_logger/position_logger.py" --help` | Only to record |
| Open saved recordings | `python "apps/desktop/position_viewer/position_viewer.py"` | No |

## Troubleshoot a receiver

Use [Connection diagnostics](USER_GUIDE.md#connection-diagnostics) to distinguish receiver discovery, SDK setup, an optional node download and live traffic. The same Radio console is available in both desktop recording windows. For a useful comparison keep the receiver and transport fixed and change only **Fast connection** between attempts. Save the relevant console lines before reconnecting. Check channel names in Messages, live reports in Monitor and the saved position counter in Log separately.

## Where to make changes

| Location | Role | Entry point or integration |
| --- | --- | --- |
| [mesh_toolkit.py](mesh_toolkit.py) | Creates the Qt window, tab order, recording menu and Review handoff | Main launcher |
| [radio/](../../libraries/radio/README.md) | Endpoint identity, USB, BLE and Wi-Fi TCP adapters, SDK worker, subscriptions and shutdown | Internal backend used by desktop and CLI |
| [ui/](ui/README.md) | Radio tab, discovery controls, receiver selection and close coordination | Embedded in both desktop recording apps |
| [ui/live_map.py](ui/live_map.py) | Latest position per sender across all ready sessions, labelled markers and local receipt times |
| [ui/telemetry.py](ui/telemetry.py) | Pinned receiver and watched nodes with battery/power icons, separate battery age and grouped GPS coordinates, altitude and times | Telemetry, immediately before Review |
| [ui/messages.py](ui/README.md#messages) | Channel selector, per-channel console and text composer | Messages tab in the main app |
| [radio_monitor/](radio_monitor/README.md) | Packet console, history, sender and type filters | Monitor tab in the main app |
| [position_logger/](position_logger/README.md) | Capture clock, duplicate handling, CSV schema, counters, live map controls | Log tab, standalone HMI and CLI |
| [position_viewer/](position_viewer/README.md) | CSV validation, statistics, table and plots | Review tab and standalone viewer |
| [shared/](shared/README.md) | Node picker, packet text and embedded map | Imported by the tabs that use each component |

The [Python 3.12 lock](requirements-py312.txt) pins the combined app and shared radio packages. For other Python versions see [build guidance](../../docs/BUILDS.md). The [root requirements file](../../requirements.txt) includes the [logger](position_logger/requirements.txt) and [viewer](position_viewer/requirements.txt) dependency lists. Install once for the combined app. When upgrading, rerun the pip command above in the same environment to pick up `zeroconf` for Wi-Fi discovery. These folders are built-in Python packages. There is no plugin installer or registration step.

## Independent tracker logs

Both desktop logging windows support [independent rows](USER_GUIDE.md#log) on one receiver. Start Tiffany, add Berry while recording and start Berry for a shorter interval. Confirm each file starts with its own first reception. After Berry stops, restart her and verify Tiffany’s timer, map and CSV continue. Use **Stop all**, then verify **Review recording** and the earlier files in the data folder. Also check closing the window while both rows are active.

## Follow one packet

1. **Radio** opens a session. The table shows one row per receiver. Selecting a row targets Disconnect without changing the other tabs’ receiver choices. A spawned worker timestamps each Meshtastic receive callback. The session owns the node directory and private subscriber queues.
2. Bold dropdown entries identify senders heard since the session became ready. Monitor counts any packet, Log counts position packets and Telemetry counts telemetry packets. **Monitor** formats packets and filters its bounded local display. **Log** shows all received positions, but writes only selected, eligible positions. Changing the Monitor filter cannot change the CSV.
3. **Log** flushes each file header before it announces the paths to the main window. The review menu opens a snapshot of one selected file. Reopen to include later packets. In Review, clicks on map or gap chart dots select CSV rows and the optional receiver distance follows the selection.
4. **Telemetry** reads the selected session’s latest battery and position snapshots once per second. It needs no Monitor or Log subscription and creates no CSV.
5. **Messages** uses a separate bounded subscription to receive channel text. Explicit sends go through the selected session. See [channel messaging](USER_GUIDE.md#messages).
6. **Stop** ends one row. **Stop all** ends the active Log rows. **Disconnect selected** releases an idle session. Window close waits for file finalisation before the receiver cleanup timeout starts.

## Maintenance notes

- The launchers establish `apps/desktop/` for local imports and add `libraries/` for live radio access. Keep window creation inside the main guard because multiprocessing imports the entry module in child processes. Keep package initialisers free of device and GUI work.
- When changing a packet field, check the worker snapshot, shared formatter, CSV writer and viewer reader. Older logs may lack optional columns. Keep receive time, GPS time and host interarrival gaps distinct.
- Keep recordings in the ignored `apps/desktop/position_logger/data/` folder. Never commit location histories, radio credentials or imagery keys. Use simulated IDs and data in examples.
- If an import fails, check the VS Code interpreter, run `python -m pip check` inside the environment and confirm the sibling folders are present. For a busy serial port, BLE pairing problem or LAN connection failure, start with the [Radio guide](ui/README.md).

## Dependency baseline

These earlier startup observations predate Wi-Fi discovery. Use the Python 3.12 lock above for installation. Two fresh Linux environments used CPython 3.12.16, Meshtastic 2.7.11, Bleak 3.1.0, PyPubSub 4.0.7, pyserial 3.5 and protobuf 7.37.0. The [Qt-free environment](../../libraries/radio/README.md#qt-free-install) displayed CLI help. The full install added PySide6 6.12.1, folium 0.20.0, keyring 25.7.0 and Matplotlib 3.11.2. The combined window stayed open offscreen for seven seconds with software rendering and cloud device-access warnings. These are installation and startup observations only. Dependency ranges remain in requirements files. Windows, macOS, map rendering and radio operation require separate checks.

## Smoke checklist

- Open Map with two connected receivers. Check that one sender heard by both produces one dot and row, a repeated coordinate advances the time, and a move leaves no old dot. Check Fit all, row centring and last-known data after disconnect.

- Connect a receiver and open [Telemetry](USER_GUIDE.md#telemetry) without starting a capture. Confirm a directory-only node changes from regular to bold after sending telemetry. Add a quiet node and an unlisted ID, then click **Add all** twice. Verify that only remote telemetry senders from this session are appended and no rows repeat. Check independent ages, remove one and switch or disconnect the receiver. Confirm no previous session values remain. Repeat during Monitor and Log.

1. On Windows and macOS follow First launch in a clean environment. Open Review without a receiver. In a separate Qt-free environment run CLI help.
2. Repeat separately with USB, BLE and Wi-Fi. Cancel a connecting session with **Disconnect selected**. Try an unavailable receiver and confirm failure or the 180-second setup deadline, followed by cleanup and a successful reconnect.
3. Run Monitor and Log together on one receiver. Compare two senders, change Monitor filters and stop each tab independently. Verify only unique eligible positions reach the selected CSVs. Then [connect a second receiver](USER_GUIDE.md#using-multiple-receivers) on another interface. Use one for Monitor and the other for Log. Stop Monitor, disconnect its radio and check Log continues on the original receiver.
4. Try manual Stop, a timed end and window close while packets arrive. Compare callback times at the boundary, reopen the final rows in Review and reconnect. Confirm link loss reports a failure.
5. For one tracker add `--output` pointing to a disposable existing CSV outside the checkout. Confirm refusal and unchanged contents. Repeat with `--overwrite` only on that disposable file. Verify automatic captures always get fresh files.

6. Send different short texts on two enabled channels and reply from a second radio. Verify timestamps, sender IDs, channel isolation, and switching receivers while Log and Monitor are running. Stop Log and Monitor before disconnecting.

## Separate follow-ups

- Backlog visibility. Measure queue depth and oldest event age before choosing warnings.
- Long runs. Profile packet-ID history, gap samples, map points and memory during disk stalls. Keep recording uncapped until a lossless alternative exists.
- Standalone distribution can wait for a second backend consumer.

## Desktop preferences

The combined app and standalone logger use per-user Qt settings under `dog-tracker-lora/position-app`. These local preferences contain the last transport, one endpoint per transport, tracker IDs per receiver node ID, minutes and manual duration mode. The endpoint may be a USB port, Bluetooth address, UUID or local Wi-Fi host and TCP port. This store contains no packet history, credentials or coordinates. Review keeps its existing folder settings separately.

At launch, the selected USB or BLE transport starts discovery. If Wi-Fi was selected, startup restores the host and port and refreshes the LAN discovery list once without connecting. An unavailable saved endpoint leaves the picker unselected even if another device is present. Choose a replacement explicitly or refresh. After you connect, Log restores the selected receiver’s IDs using fresh short names. Verify any IDs absent from the directory. No connection, monitoring or capture starts automatically.

The title shows the software version and an optional short Git HEAD. This identifies the checkout at launch and does not detect uncommitted edits. Shared control and console styling lives in [ui/desktop.py](ui/desktop.py).

### Desktop acceptance checks

1. Choose a receiver, add two trackers and set a timed duration. Close normally and reopen. Check the version, duration and receiver. Connect manually and check the IDs. Repeat with manual duration and a single tracker without Add.
2. Restart with the receiver missing. Check that another port is not substituted. Reconnect and check missing IDs before recording.
3. Watch Radio before the first packet, after reception, after a quiet minute and after disconnect. Confirm an unfiltered packet resets the age even if Monitor is stopped.
4. Open the data folder and compare it with the displayed path. Clear each console while recording. Verify fresh messages, increasing counts, saved rows and uninterrupted connection. Check all five tabs at normal and maximised sizes.

In 1.6.0, [Monitor](radio_monitor/README.md) can filter by Text message, Node info, Routing, Waypoint, Traceroute and the remaining application types defined by the installed Meshtastic library. Other covers unknown ports.

[Fast connection](USER_GUIDE.md#fast-connection-and-node-downloads) is the desktop default for USB, Bluetooth LE and Wi-Fi. Repeat this check on each transport. Verify live traffic before fetching the directory. Stop Monitor and Log, select the receiver row and click **Download node database**. Verify the completion count, returned names and unchanged channel list, then restart Monitor and Log.

For Wi-Fi discovery, follow the [LAN guide](ui/README.md#wi-fi-on-a-local-network). Both desktop windows show Wi-Fi refresh and connection setup progress in **Radio → Connection diagnostics**. The command-line recorder still accepts USB or BLE only.

## Offline regression checks

From the repository root, run `python scripts/verification/run_tests.py --desktop` to check console formatting and CSV recording. The checks include recording during a stalled send and a simulated write error affecting one independent CSV. See the [test guide](../../tests/README.md) for reports and hardware coverage limits.
