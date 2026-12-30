# Record tracker positions with a LilyGo receiver

For recording and analysis in one window, use the [Mesh Toolkit](../../../README.md#mesh-toolkit) with the repository's root requirements file.

## Purpose

Measure how often the LilyGo receives unique position packets from one or more trackers, even when coordinates repeat. Save each tracker’s readings to a separate local CSV for the [position viewer](../position_viewer/README.md).

Use the [desktop controls](#desktop-controls) or the command line on [macOS](#install-dependencies-on-macos) or [Windows](#windows-in-vs-code). Connect the LilyGo CLIENT by USB data cable or [Bluetooth LE](#bluetooth-le). The desktop logger also supports [Wi-Fi on the LAN](../ui/README.md#wi-fi-on-a-local-network). The proposed bench has a stationary, battery-powered Heltec V4 TRACKER with L76K outdoors about 5 m away. The proposed settings are firmware 2.7.26 on both nodes, MediumFast, a shared private secondary channel, a 30 s position broadcast interval, 10 s GPS updates, and Smart Position off. The logger does not configure either radio or require flashing.

## Module guide

Use this folder as the **Log** tab of the [combined app](../README.md), as a standalone desktop window with Radio and Log, or as a command-line recorder. Keep `shared/` and `ui/` beside it and the backend at `libraries/radio/`. The logger does not require Matplotlib when used on its own.

| File | Responsibility |
| --- | --- |
| [position_logger.py](position_logger.py) | CLI argument parsing, session subscription, capture interval, per-tracker files, statistics and callbacks. |
| [position_logger_hmi.py](position_logger_hmi.py) | Qt controls, per-tracker capture threads, live map and status. The standalone entry point creates the [Radio window](../ui/radio_tab.py). |
| [requirements.txt](requirements.txt) | Meshtastic, PyPubSub and pyserial for receivers, plus zeroconf for desktop Wi-Fi discovery. PySide6, Folium and keyring for the interface, map and credentials. |

Run the commands below from the repository root. For the combined app use the root requirements. For the logger alone use the [macOS](#install-dependencies-on-macos) or [Windows](#install-python-and-dependencies) commands in this guide.

## Desktop controls

With **Radio → Fast connection** enabled by default, the tracker picker may initially be empty. Enter the full tracker ID, wait for live packets or use **Download node database** on the selected receiver row before recording. See [Fast connection and node downloads](../USER_GUIDE.md#fast-connection-and-node-downloads).

Bold entries in **Tracker** have sent a position packet during the current connection. Quiet nodes remain selectable. A bold entry does not guarantee a GPS fix or a saved CSV row.

Install the dependencies once using the [macOS](#install-dependencies-on-macos) or [Windows](#install-python-and-dependencies) section below. If you already installed the command-line logger, repeat the pip install command below to install the HMI and map dependencies.

1. Open the repository in VS Code with the Microsoft Python extension. From **Python: Select Interpreter** choose the project's environment (`.venv` on Windows, `venv` on macOS).
2. Open [position_logger_hmi.py](position_logger_hmi.py) and click **Run Python File** (▶). This opens the logger window.
3. On **Radio**, choose **USB serial**, [**Bluetooth LE**](#bluetooth-le) or **Wi-Fi (LAN)**, select the receiver or enter its LAN host and port and click **Connect**. For USB, close other serial monitors. If several ports appear, compare the **Refresh** results with the cable unplugged and plugged in.
4. Wait for **Connected**, then open **Log** and check **Connected receiver**. Under **Tracker**, choose a device by short name and ID (for example, `DOG1 - !1234abcd`). You can also type the ID directly with or without the leading `!`. Choose a duration in minutes (default 20) or check **Run until stopped** for field recording. Click **Start all**.
5. Wait for **Logging**. The live pane shows every incoming position in Monitor format. Recording trackers appear in green and other senders in light grey. Only recording trackers contribute to the CSVs, counters and map. Raw arrivals include duplicates, MQTT packets and packets without IDs. The CSV still excludes these. Use the saved counters to check how many rows were written.
6. Click **Stop** for one row or **Stop all** to finish early or let the timer expire. The receiver stays connected for another recording. To release it, stop any active monitor for that receiver and use **Radio → Disconnect selected**.

**Run until stopped** disables the minutes field and shows elapsed hours, minutes and seconds from the start of capture. Click **Stop** to finish and close the CSV. Uncheck the box to restore the previous duration. Keep the computer awake and the receiver connection active throughout the run.

Each running row shows its own countdown or elapsed time, packet count and saved positions. **Selected packets** totals all packet types received from the listed trackers during their respective runs. **Unique positions saved** totals the latest CSV row counts. A stopped row retains its totals until removed or restarted.

For a single tracker the window shows the CSV path. For multiple trackers it shows the number of CSVs and their folder, `apps/desktop/position_logger/data/`. Open a file in the [viewer](../position_viewer/README.md) once logging finishes. On error, check the Log status and Radio diagnostics, check the selected connection, close competing clients and refresh the list before trying again.

### Record several trackers together

Log uses one receiver for all selected trackers. Other tabs can use separate radios on different interfaces. In this example Log uses one LilyGo. Berry and Tiffany send positions to it over LoRa.

| Connection | Before selecting trackers | After Stop |
| --- | --- | --- |
| USB serial | Choose the COM port on Windows or serial device on macOS and click **Connect**. | The port stays open until **Disconnect selected** or app exit. |
| Wi-Fi (LAN) | Click **Refresh** and select a discovered receiver or use the [IP shown on the receiver’s Wi-Fi screen](../USER_GUIDE.md#wi-fi-lan) and TCP port 4403, then connect. | Stop Log and any active Monitor on that receiver before disconnecting. Telemetry can stay open. |
| Bluetooth LE | Select the advertising LilyGo, click **Connect** and wait for **Connected**. | The link stays open. Use **Disconnect selected** when finished. |

1. Select Tiffany and click **Add**. Set **Duration for new logs** or choose **Run until stopped**, then click **Start** on her row.
2. While Tiffany records, add Berry. Change the duration if needed and start Berry. The tracker list continues to refresh. A repeated ID selects the existing row. One row’s timeout, Stop or file error leaves other captures running.
3. **Start all** includes a pending tracker in the picker and starts every idle row with the current duration. Each file gets its own timestamp. A tracker without arrivals has a header-only CSV. **Stop all** lets every worker drain eligible packets and close its file. Only idle rows can be removed.
4. In the combined app, **Review recording** offers the latest CSV per tracker since the last start from idle. Restarting one tracker replaces its menu entry and live track without deleting the previous CSV. Use **Open CSV…** for older runs.

Packet IDs, reception numbers, summaries and gaps are independent for each sender. Live points and tracks use separate colours. **Track** never joins different trackers. **Distance** labels each tracker with a valid position using its short name or ID. A line stays at the last valid position even if a tracker stops reporting.

#### Command-line examples

Run from the repository root after installing the dependencies. Replace the sample receiver and both tracker IDs. Release the receiver in the desktop app before launching the CLI. For Bluetooth use the address or UUID shown on **Radio**.

Windows PowerShell with USB serial

```powershell
.\.venv\Scripts\python.exe ".\apps\desktop\position_logger\position_logger.py" --port COM5 --node '!1234abcd' --node '!5678ef90' --minutes 20
```

macOS with USB serial

```sh
.venv/bin/python "apps/desktop/position_logger/position_logger.py" --port /dev/cu.usbmodem1234 --node '!1234abcd' --node '!5678ef90' --minutes 20
```

For Bluetooth on either platform, replace the entire `--port` option and its value with `--ble 'AA:BB:CC:DD:EE:FF'` on Windows or `--ble '12345678-1234-1234-1234-123456789abc'` on macOS. Keep both tracker arguments, for example `--node '!1234abcd' --node '!5678ef90'`. Use automatic filenames for multiple trackers. The explicit `--output` option applies to one tracker only.

### Bluetooth LE

The combined app's **Log** tab and the standalone logger use the same controls. The normal requirements install includes BLE support through Meshtastic. No firmware flash is needed.

1. Enable Bluetooth on the computer. The LilyGo must be powered and advertising Meshtastic BLE. Disconnect phone or web clients using it. The Heltec still sends its packets over LoRa.
2. Select **Bluetooth LE**. Allow about ten seconds for discovery. On macOS, grant Bluetooth access to the launching application in **System Settings → Privacy & Security → Bluetooth** if prompted. On Windows, accept any pairing prompt for your receiver. Use the receiver's pairing PIN if requested.
3. Verify the receiver name and address under **Radio**. Use **Refresh** if missing. The address on macOS is a UUID.
4. Click **Connect** once. Allow time for the handshake. Untick Fast connection before connecting if you also want the initial node database. The diagnostics show milestones and the receiver table shows the connection state and known-node count. Bluetooth LE setup includes a two-second pause to drain queued traffic. USB and Wi-Fi skip this pause. Choose a tracker on **Log** after the session says **Connected**.
5. Add trackers and use their individual **Start** and **Stop** controls or **Start all** and **Stop all**. When all rows are idle the next start begins a new map and console.
6. Use **Radio → Disconnect selected** to release the receiver after stopping both consumers. If the link drops, check the last saved row and reconnect manually.

For the CLI, replace `--port COM5` or the macOS port argument with `--ble 'AA:BB:CC:DD:EE:FF'`, substituting the exact address or UUID shown on **Radio**. Choose only one connection. If BLE drops, check the last saved row and restart manually. The logger does not reconnect automatically.

### Find a node by short name

Open **Tracker** to see all loaded devices. Type any part of a short name or node ID to narrow the list. For example, typing `dog` matches `DOG1 - !1234abcd`. Click a match or use the arrow keys and Enter. Reopen the dropdown to start a new search.

If two devices share a short name, use the displayed ID to choose the right one. Recording uses the selected ID. You can also type a complete node ID even if the device is absent from the list.

The **Radio** tab shows setup progress. The node count includes known devices, even offline nodes. Discovery and pairing can take several seconds before any nodes appear. A session is ready when it says **Connected**.

Radio keeps 500 diagnostic lines. Log keeps up to 3,000 position lines for the current run. The desktop counters update live without periodic status lines. The command-line logger still prints a status line every 10 seconds. Look for elapsed seconds beside each connection step. A “Still waiting” line every ten seconds means setup is pending. It does not confirm radio traffic. A Bluetooth link can be up while Meshtastic is still downloading configuration. Exact milestones depend on the installed Meshtastic version. Share the last few lines when troubleshooting, after removing device identifiers and local paths. No extra log file is created.

A disconnect request during active recording or monitoring is refused. Closing the window stops all consumers, finalises all CSVs and then releases the receiver. The app gives each receiver worker up to 10 seconds to shut down after consumers finish. A discovery already in progress finishes independently. The CLI owns its own session and releases it on exit.

### Which nodes are listed?

The saved node list excludes the LilyGo itself and labels missing short names as **Unnamed**. The list may include offline nodes. Check the ID when names match. Only live packets from the selected ID contribute to its counters and only unique positions are saved.

The node directory updates from the connected receiver. If the tracker is missing, type its ID directly. Switching receivers saves the outgoing selection and loads the new receiver’s own saved IDs. Stop recording before switching receivers or changing trackers.

## Live map

After starting a log, the right pane opens when the first valid tracker position arrives or you request an available receiver position. Drag the divider to resize it. Zoom with the wheel or +/− controls. The map pans when a new point falls outside the visible area and keeps your zoom.

- **Red pin** marks the receiver's last known position. The map uses the latest cached local position only when you click **Get receiver position** during recording. The map centres on the result. Click again to update the pin. Click the pin to see its coordinates. This reads the latest available report without forcing a GPS fix or transmitting a position request. If no valid position is available, the map stays as it was. Starting a new capture clears the pin.
- **Manual receiver** — right-click the live map to place or move the red pin. Click the pin to check the source and coordinates. **Get receiver position** replaces it when a valid radio position is available. You can also right-click a saved capture in Review for indoor testing. Manual placement affects only that map and never writes to the radio or CSV.
- **Distance** draws a dashed line from the receiver to each tracker’s most recent valid point. The checkbox beside **Get receiver position** stays greyed out until the red pin appears. If the tracker has no valid fix yet, the line appears once one arrives. Each distance label updates when either position changes and uses two decimals, for example `853.42 m` or `1.25 km` from 1,000 metres onward. It measures horizontal separation using the last known positions, independently of **Track** and **Labels**.
- **Blue dots** represent the selected tracker. Only tracker readings contribute to the CSV, numbered points, track and position statistics. The red pin is live-only.
- **Labels** shows CSV reception numbers. Click a dot to see coordinates and every reception recorded at that location. For example, **4 +2** groups reception 4 with two later readings.
- **Track** connects consecutive valid fixes in recording order. A saved row without usable coordinates keeps its CSV number and breaks the line. The selected node's other packet types and duplicate IDs do not add points.
- **Hybrid** uses the [viewer's imagery settings](../position_viewer/README.md#hybrid-checkbox), including its saved MapTiler key. Street is the default.

The map stays available after Stop. Starting from idle resets it. Restarting one tracker while another runs replaces only that tracker’s track. The shared map module lives at `apps/desktop/shared/position_map.py`. Keep the [shared package](../shared/README.md) in the checkout. The map downloads online libraries and requests tiles for the viewed area. CSV capture and diagnostics run independently of map loading. If the map is offline, open the CSV in the viewer once connectivity returns.

## Install dependencies on macOS

Open the repository folder in VS Code. Choose **Terminal → New Terminal** and run `python3.12 --version`. If Python is missing or a different minor version, download the [Python 3 macOS installer](https://www.python.org/downloads/macos/), run the installer, then open a fresh terminal and check the version again.

From the repository root, create a private Python environment once and install the logger dependencies.

```sh
python3.12 -m venv venv
source venv/bin/activate
python -m pip install -c apps/desktop/requirements-py312.txt -r "apps/desktop/position_logger/requirements.txt"
```

Meshtastic provides the radio API, PyPubSub supplies the `pubsub` event listener, and pyserial provides `serial` for USB communication and port discovery. Pip installs their dependencies automatically.

Check the installation before connecting the radio:

```sh
python -m pip check
python -c "from meshtastic.serial_interface import SerialInterface; from pubsub import pub; import serial; print('Logger imports OK')"
python "apps/desktop/position_logger/position_logger.py" --help
```

Expect no broken requirements, `Logger imports OK`, and the command options. If an import fails, run `python -m pip --version` and check that its path includes this project's `venv`. Reactivate the environment and repeat the install command if needed.

## Run the logger on macOS

In each new VS Code terminal, run `source venv/bin/activate` from the repository root. If using the VS Code Python extension, choose **Python: Select Interpreter** in the Command Palette and select `venv/bin/python`.

```sh
python -m serial.tools.list_ports -v
```

Identify the LilyGo port by comparing the port list with the cable disconnected and connected. Substitute the actual port and Heltec node ID below. Keep the ID in single quotes for the Mac shell.

```sh
python "apps/desktop/position_logger/position_logger.py" --port /dev/cu.usbmodem1234 \
  --node '!1234abcd' --minutes 20
```

## Windows in VS Code

Open the repository folder in VS Code. Choose **Terminal → New Terminal** and select **PowerShell** from the terminal profile menu. Run all commands from the repository root, where you can see the `apps` folder.

### Install Python and dependencies

Run `py -3.12 --version`. If Python is missing or a different minor version, install [Python for Windows](https://www.python.org/downloads/windows/), restart VS Code and check again. If only `python --version` works and reports Python 3.12, use `python` in place of `py -3.12` below.

Create the Windows virtual environment once. These commands call its Python interpreter directly, so you can skip PowerShell activation.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -c apps/desktop/requirements-py312.txt -r "apps/desktop/position_logger/requirements.txt"
```

With the Microsoft Python extension installed, press **Ctrl+Shift+P**, choose **Python: Select Interpreter** and select `.venv\Scripts\python.exe`.

Check the dependencies and command options before connecting the LilyGo.

```powershell
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -c "from meshtastic.serial_interface import SerialInterface; from pubsub import pub; import serial; print('Logger imports OK')"
.\.venv\Scripts\python.exe ".\apps\desktop\position_logger\position_logger.py" --help
```

Expect no broken requirements, `Logger imports OK` and the logger's command options.

### Find the COM port and start logging

Run this once with the LilyGo unplugged and again after connecting its USB data cable.

```powershell
.\.venv\Scripts\python.exe -m serial.tools.list_ports -v
```

Use the newly listed port. You can also check **Device Manager → Ports (COM & LPT)**. Close any serial monitor using that port. Replace `COM5` and `!1234abcd` with the LilyGo port and the Heltec node ID.

```powershell
.\.venv\Scripts\python.exe ".\apps\desktop\position_logger\position_logger.py" --port COM5 --node '!1234abcd' --minutes 20
```

To find the CSV, open `apps/desktop/position_logger/data/` in the repository.

## Capture options on both platforms

The default duration is 20 minutes. For field recording, replace `--minutes 20` in either command above with `--until-stopped` and press Ctrl-C to finish. Use only one duration option. The HMI and CLI automatically create `data/` beside the logger scripts. Git ignores this folder. Filenames use local recording start time after connection, including microseconds, followed by the short name, sender ID and `_rawData.csv`. For example, `2026-01-01_10-00-00-123456_DOG1_!1234abcd_rawData.csv`. Spaces and filename-unsafe characters become underscores. When the short name is unavailable, the timestamp is followed directly by the ID. The CSV timestamps remain UTC.

To override the filename in the CLI, use `--output` with a path in the data folder or outside the repository. Existing paths are refused before connecting. Creation is exclusive even if another process creates the file during setup. To deliberately replace a disposable file, pass `--output "path/to/example.csv" --overwrite` for one tracker. Automatic names always use exclusive creation. The overwrite flag requires an explicit path. Keep the CSV private. Press Ctrl-C to finish early. On USB connection failure check the USB data cable, selected device and competing serial clients. After a disconnect, restart the logger.

## Live terminal diagnostics

The same commands enable diagnostics automatically. Look for the `[USB]` or `[BLE]` connection message followed by the listening line. Every 10 seconds, the status line shows the Meshtastic API connection state, total packet events, time since the last packet and unique positions saved. The connection state comes from the API's local flag. A quiet radio can still show connected.

If the packet count rises while unique positions stay at zero, compare the sender and type on the RX lines with your Heltec ID and `POSITION_APP`. Ignored packets appear only in the terminal. The logger prints metadata without message contents or coordinates and creates one position CSV per tracker.

### Simulated terminal excerpt

```text
[USB +0.0s] Opening receiver COM5
[USB] Meshtastic connected on COM5
Listening for !1234abcd on COM5. CSV: C:\dog-tracker-lora\apps\desktop\position_logger\data\2026-01-01_10-00-00-123456_DOG1_!1234abcd_rawData.csv
[STATUS +10s] API connected | packets=0 | last RX=none yet | unique positions=0
2026-01-01T10:00:12.000+00:00 [RX] from=!abcdef12 type=TELEMETRY_APP id=201 ignored (outside filter)
2026-01-01T10:00:15.000+00:00 [RX] from=!1234abcd type=POSITION_APP id=4191 saved #1 gap_s=NA
[STATUS +20s] API connected | packets=2 | last RX=5.0s ago | unique positions=1
...
2026-01-01T10:00:45.200+00:00 [RX] from=!1234abcd type=POSITION_APP id=9123 saved #2 gap_s=30.200
...
Unique=2  elapsed_s=60.0  duplicates=0  missing_id=0
Gap seconds: median=30.20  min=30.20  max=30.20  over_45s=0
Seconds since last arrival (or start): 14.8
```

## Reading the results

Each CSV row is the first live position event for one mesh packet ID from the selected sender in this run. Equal coordinates count again with a new ID. Missing IDs are excluded and tallied. Node database entries, other packet types and packets marked as MQTT arrivals are excluded. This captures decoded positions across channels, including relayed packets. RSSI and SNR describe the receiving hop when supplied.

The original `received_utc` marks delivery to the Python callback. The appended `receiver_rx_utc` column records the receiver's `rxTime` in UTC at one-second resolution, or `NA` when unavailable. It depends on the receiver clock and does not indicate the GPS fix time. Compare it with host delivery time to investigate buffered arrivals. The Bluetooth LE startup pause cannot guarantee that all buffered packets have drained. The viewer accepts CSVs with or without this column. Gaps use the computer's monotonic clock. CSV columns include coordinates in degrees, altitude in metres, satellites in view, position precision bits (coordinate resolution), RSSI in dBm and SNR in dB. `NA` means unavailable, including the first gap. Packet fields and link metrics depend on what the radios and API report.

About 40 unique arrivals in 20 minutes, with a median gap near 30 s, is a nominal expectation. Gaps above 45 s are flagged for inspection. This heuristic can highlight delayed or possibly missed updates. A gap alone cannot distinguish transmitter scheduling, radio loss, relay timing, USB, Bluetooth or TCP buffering or host delays. The capture measures neither time of transmission nor GPS fix freshness. Startup and shutdown can cut through a broadcast interval. With fewer than two unique arrivals no interarrival statistic is available.

API references include [BLEInterface](https://python.meshtastic.org/ble_interface.html), [SerialInterface](https://python.meshtastic.org/serial_interface.html) and [mesh packet events](https://python.meshtastic.org/mesh_interface.html).


## Developer notes

- `run_logger()` uses the caller’s ready session when supplied. The CLI creates and releases its own session. The HMI runs one single-node `CaptureThread` per active row. Each calls `run_logger()` with the shared receiver and owns its own stop cutoff and subscription. A single bounded display subscription prevents duplicate console output. The CLI continues to use one capture with a common duration for its specified nodes.
- Each start gets a new subscription. The capture clock begins once the CSV headers are flushed. `on_ready` exposes the files to the Review menu. The desktop console uses a separate subscription to show incoming positions once across all active logs. Display drops do not affect recording.
- `TrackerLog` owns the writer, seen packet IDs, gaps and previous arrival for one sender. Equal packet IDs on different senders must remain independent. Headers come from `FIELDS`. Keep the [viewer reader](../position_viewer/position_viewer.py) compatible with older files.
- All selected files share the same run interval. Each accepted position is flushed before the GUI receives its saved-row callback. During shutdown the context stack closes files before the session subscription is released. Preserve that order when adding outputs.
- For a connection problem inspect [Radio](../../../libraries/radio/README.md). For an incorrect line of text inspect [packet formatting](../shared/packet_format.py). For a wrong row count inspect the filtering and duplicate checks in `capture()`.

## Capture boundary and existing recordings

For the CLI alone follow [Qt-free setup](../../../libraries/radio/README.md#qt-free-install). New automatic files go to `apps/desktop/position_logger/data/`. Older recordings stay in `tools/Position App/position_logger/data/` or `tools/position_logger/data/`. Open them directly in Review. No recordings are moved.

Capture starts after the CSV headers are flushed. Include callback timestamps at or after start and strictly before the earliest of the timed deadline, Stop, window close requesting Stop or CLI Ctrl-C. Use the host monotonic clock, independent of GPS and radio time. The logger drains earlier events through the worker and subscription before closing files. A busy queue can extend finalisation beyond the displayed duration. A link failure is reported after draining delivered data. A failed worker may have unsent events.

Monitor and Log use the same sender and application rules. Numeric `from` takes priority over a valid hexadecimal `fromId`. A decoded port takes priority over a top-level port. Numeric port IDs use Meshtastic names. Encrypted packets are never saved as decoded positions. The selected sender, MQTT, missing-ID and duplicate checks still apply.

## Resuming and finding files

On normal close the desktop logger remembers the minutes, **Run until stopped** and tracker IDs, including a single complete ID in the picker. Names are looked up again after manual connection. An absent ID remains usable like a manually entered ID. Verify it or remove it before Start. A different receiver on the same port has its own tracker list. The CLI does not use desktop settings.

**Open Data Folder** creates the current data directory if needed and asks the system file manager to open it. This leaves existing files untouched. **Clear Diagnostic Console** clears only the Log text. New messages continue, including while recording. Counts, map points and CSV rows are preserved.

Wi-Fi is available in the desktop Radio tab only. CLI connection arguments remain `--port` and `--ble`. Monitor and Log can share one connection or [use different receivers](../USER_GUIDE.md#using-multiple-receivers). The same packet filters, recording boundaries and per-tracker CSV format apply on all transports.

## Offline regression checks

From the repository root, run `python scripts/verification/run_tests.py --desktop` to check independent captures, arrival cutoffs, file protection and cleanup on link loss. The checks include recording during a stalled send and a simulated write error affecting one independent CSV. See the [test guide](../../../tests/README.md) for reports and hardware coverage limits. CSV checks distinguish negative and zero signal measurements from missing RSSI and SNR.
