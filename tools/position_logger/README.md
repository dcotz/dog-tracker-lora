# Record tracker positions with a LilyGo receiver

For recording and analysis in one window, use the [combined position app](../../README.md#position-app) with the repository's root requirements file.

## Purpose

Measure how often the LilyGo receives unique position packets from one or more trackers, even when coordinates repeat. Save each tracker’s readings to a separate local CSV for the [position viewer](../position_viewer/README.md).

Use the [desktop controls](#desktop-controls) or the command line on [macOS](#install-dependencies-on-macos) or [Windows](#windows-in-vs-code). Connect the LilyGo CLIENT by USB data cable or [Bluetooth LE](#bluetooth-le). The proposed bench has a stationary, battery-powered Heltec V4 TRACKER with L76K outdoors about 5 m away. The proposed settings are firmware 2.7.26 on both nodes, MediumFast, a shared private secondary channel, a 30 s position broadcast interval, 10 s GPS updates, and Smart Position off. The logger does not configure either radio or require flashing.

## Desktop controls

Install the dependencies once using the [macOS](#install-dependencies-on-macos) or [Windows](#install-python-and-dependencies) section below. If you already installed the command-line logger, repeat the pip install command below to install the HMI and map dependencies.

1. Open the repository in VS Code with the Microsoft Python extension. From **Python: Select Interpreter** choose the project's `.venv` interpreter.
2. Open [position_logger_hmi.py](position_logger_hmi.py) and click **Run Python File** (▶). This opens the logger window.
3. Choose **USB serial** (default) or [**Bluetooth LE**](#bluetooth-le) under **Connection**, then select the LilyGo under **Receiver**. For USB, close other serial monitors. If several ports appear, unplug the board, click **Refresh**, then reconnect it and refresh again. Choose the port that appeared.
4. Click **Connect** for Bluetooth or **Load nodes** for USB. Under **Tracker**, choose a device by short name and ID (for example, `DOG1 - !1234abcd`). You can also type the ID directly with or without the leading `!`. Choose a duration in minutes (default 20) or check **Run until stopped** for field recording. Click **Start logging**.
5. Wait for **Logging**. Green lines identify packets from any selected tracker, including duplicates and other packet types. Only lines marked **saved** produce CSV rows.
6. Click **Stop** to finish early or let the timer expire. Closing the window also requests a clean stop. If the board is still connecting, allow the handshake to finish or time out.

**Run until stopped** disables the minutes field and shows elapsed hours, minutes and seconds from the start of capture. Click **Stop** to finish and close the CSV. Uncheck the box to restore the previous duration. Keep the computer awake and the receiver connection active throughout the run.

For timed recordings, the time bar starts at 100% once logging begins and counts down to 0% alongside hours, minutes and seconds remaining. Stopping early freezes the time left. **Selected packets** counts every live packet from all selected senders, including repeated IDs and other packet types. **Unique positions saved** counts CSV data rows. Both totals reset on Start and remain visible after capture.

For a single tracker the window shows the CSV path. For multiple trackers it shows the number of CSVs and their folder, `tools/position_logger/data/`. The diagnostics list each path. Open a file in the [viewer](../position_viewer/README.md) once logging finishes. On error, read the last diagnostic line, check the selected connection, close competing clients and refresh the list before trying again.

### Record several trackers together

Both connection types support simultaneous logging. The computer connects to one LilyGo. Berry and Tiffany send positions to it over LoRa.

| Connection | Before selecting trackers | After Stop |
| --- | --- | --- |
| USB serial | Select the LilyGo COM port on Windows or serial device on macOS. Click **Load nodes**. The app releases the port after lookup and reopens it once for all trackers when recording starts. | The port closes. Leave the cable connected for another run. |
| Bluetooth LE | Select the advertising LilyGo, click **Connect** and wait for **BLE connected**. | The link stays open. Use **Disconnect** when finished. |

1. Choose Berry in **Tracker** and click **Add**. Repeat for Tiffany. You can also add full node IDs. The list ignores duplicate IDs. Select a row and click **Remove** to drop it.
2. Click **Start logging** once. A pending tracker in the search box is also included. To record just one tracker with an empty list, select it and start directly.
3. Watch the saved count beside each added tracker. The top counters total all selected trackers. **Stop** or the timer ends all files together. Each file has the same start timestamp, its own short name when known and its own node ID. A tracker with no arrivals gets a header-only CSV. A file write failure stops the shared run.
4. In the combined app, use **Review recording** to choose a file from the latest run. Review shows one tracker at a time. Use **Open CSV…** for older runs.

Packet IDs, reception numbers, summaries and gaps are independent for each sender. Live points and tracks use separate colours. **Track** never joins different trackers. **Distance** labels each tracker with a valid position using its short name or ID. A line stays at the last valid position even if a tracker stops reporting.

#### Command-line examples

Run from the repository root after installing the dependencies. Replace the sample receiver and both tracker IDs. For Bluetooth use the address or UUID shown under **Receiver** and disconnect the desktop app before running the CLI.

Windows PowerShell with USB serial

```powershell
.\.venv\Scripts\python.exe .\tools\position_logger\position_logger.py --port COM5 --node '!1234abcd' --node '!5678ef90' --minutes 20
```

macOS with USB serial

```sh
.venv/bin/python tools/position_logger/position_logger.py --port /dev/cu.usbmodem1234 --node '!1234abcd' --node '!5678ef90' --minutes 20
```

For Bluetooth on either platform, replace the entire `--port` option and its value with `--ble 'AA:BB:CC:DD:EE:FF'` on Windows or `--ble '12345678-1234-1234-1234-123456789abc'` on macOS. Keep both tracker arguments, for example `--node '!1234abcd' --node '!5678ef90'`. Use automatic filenames for multiple trackers. The explicit `--output` option applies to one tracker only.

### Bluetooth LE

The combined app's **Record** tab and the standalone logger use the same controls. The normal requirements install includes BLE support through Meshtastic. No firmware flash is needed.

1. Enable Bluetooth on the computer. The LilyGo must be powered and advertising Meshtastic BLE. Disconnect phone or web clients using it. The Heltec still sends its packets over LoRa.
2. Select **Bluetooth LE**. Allow about ten seconds for discovery. On macOS, grant Bluetooth access to the launching application in **System Settings → Privacy & Security → Bluetooth** if prompted. On Windows, accept any pairing prompt for your receiver. Use the receiver's pairing PIN if requested.
3. Check the name and address under **Receiver**. Use **Refresh** if missing. The address on macOS is a UUID. Select the LilyGo here and the Heltec under **Tracker**.
4. Click **Connect** once. The SDK scans again and downloads the database. The status shows the elapsed time and node count. After setup the app allows two seconds for queued traffic to arrive before showing **BLE connected**. Large databases can still take a minute or more.
5. Choose one tracker or add several, then click **Start logging**. **Stop** or the timer closes all CSVs for that run. Start another recording with the same or a different tracker without another scan or download. Each run resets counters, the duplicate filter and the map. Packets delivered while idle are ignored.
6. Click **Disconnect** when finished or before switching receivers. Closing the window from either tab stops recording before disconnecting. Closing during discovery or connection waits for setup. If the link drops, check the last saved row and click **Connect** again once the receiver is available.

For the CLI, replace `--port COM5` or the macOS port argument with `--ble 'AA:BB:CC:DD:EE:FF'`, substituting the exact address or UUID shown in **Receiver**. Choose only one connection. If BLE drops, check the last saved row and restart manually. The logger does not reconnect automatically.

### Find a node by short name

Open **Tracker** to see all loaded devices. Type any part of a short name or node ID to narrow the list. For example, typing `dog` matches `DOG1 - !1234abcd`. Click a match or use the arrow keys and Enter. Reopen the dropdown to start a new search.

If two devices share a short name, use the displayed ID to choose the right one. Recording uses the selected ID. You can also type a complete node ID even if the device is absent from the list.

During **Connect** or **Load nodes**, the status shows elapsed seconds, including time spent connecting. The counter advances on distinct remote node updates from the receiver. It can stay at zero during Bluetooth discovery and pairing. Elapsed time alone does not confirm data transfer. The final count comes from the completed receiver database.

The live pane keeps the last 3,000 lines across discovery, lookup and recording. Look for elapsed seconds beside each connection step. A “Still waiting” line every ten seconds means setup is pending. It does not confirm radio traffic. A Bluetooth link can be up while Meshtastic is still downloading configuration. Exact milestones depend on the installed Meshtastic version. Share the last few lines when troubleshooting, after removing device identifiers and local paths. No extra log file is created.

The desktop app gives Bluetooth up to 10 seconds to disconnect when releasing the receiver. If the SDK stalls, the app ends only the Bluetooth worker and keeps the returned list or closed CSV. The timeout does not limit discovery, node transfer or recording. Allow the receiver to advertise again before reconnecting. The command-line logger uses a direct connection.

### Which nodes are listed?

**Connect** keeps the Bluetooth receiver open. USB **Load nodes** releases the port after lookup. The saved node list excludes the LilyGo itself and labels missing short names as **Unnamed**. The list may include offline nodes. Check the ID when names match. Only live packets from the selected ID contribute to its counters and only unique positions are saved.

Disconnect and reconnect Bluetooth or click **Load nodes** again on USB to refresh the list. If the tracker is missing, type its ID directly or wait for the LilyGo to receive its node information. Switching receivers clears the list. During recording, stop before changing the target.

## Live map

After **Start logging**, the right pane opens when the first valid tracker position arrives or you request an available receiver position. Drag the divider to resize it. Zoom with the wheel or +/− controls. The map pans when a new point falls outside the visible area and keeps your zoom.

- **Red pin** marks the receiver's last known position. The logger reads the local Meshtastic node record only when you click **Get receiver position** during recording. The map centres on the result. Click again to update the pin. Click the pin to see its coordinates. This reads the latest available report without forcing a GPS fix or transmitting a position request. If no valid position is available, the map stays as it was. Starting a new capture clears the pin.
- **Manual receiver** — right-click the live map to place or move the red pin. Click the pin to check the source and coordinates. **Get receiver position** replaces it when a valid radio position is available. You can also right-click a saved capture in Review for indoor testing. Manual placement affects only that map and never writes to the radio or CSV.
- **Distance** draws a dashed line from the receiver to each tracker’s most recent valid point. The checkbox beside **Get receiver position** stays greyed out until the red pin appears. If the tracker has no valid fix yet, the line appears once one arrives. Each distance label updates when either position changes and uses two decimals, for example `853.42 m` or `1.25 km` from 1,000 metres onward. It measures horizontal separation using the last known positions, independently of **Track** and **Labels**.
- **Blue dots** represent the selected tracker. Only tracker readings contribute to the CSV, numbered points, track and position statistics. The red pin is live-only.
- **Labels** shows CSV reception numbers. Click a dot to see coordinates and every reception recorded at that location. For example, **4 +2** groups reception 4 with two later readings.
- **Track** connects consecutive valid fixes in recording order. A saved row without usable coordinates keeps its CSV number and breaks the line. The selected node's other packet types and duplicate IDs do not add points.
- **Hybrid** uses the [viewer's imagery settings](../position_viewer/README.md#hybrid-checkbox), including its saved MapTiler key. Street is the default.

The map remains available after Stop and resets at the next Start. The shared map module lives at `tools/position_map.py`. Keep both tool folders in the checkout. The map downloads online libraries and requests tiles for the viewed area. CSV capture and diagnostics run independently of map loading. If the map is offline, open the CSV in the viewer once connectivity returns.

## Install dependencies on macOS

Open the repository folder in VS Code. Choose **Terminal → New Terminal** and run `python3 --version`. If Python is missing or older than 3.10, download the [Python 3 macOS installer](https://www.python.org/downloads/macos/), run the installer, then open a fresh terminal and check the version again.

From the repository root, create a private Python environment once and install the logger dependencies.

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r tools/position_logger/requirements.txt
```

Meshtastic provides the radio API, PyPubSub supplies the `pubsub` event listener, and pyserial provides `serial` for USB communication and port discovery. Pip installs their dependencies automatically.

Check the installation before connecting the radio:

```sh
python -m pip check
python -c "from meshtastic.serial_interface import SerialInterface; from pubsub import pub; import serial; print('Logger imports OK')"
python tools/position_logger/position_logger.py --help
```

Expect no broken requirements, `Logger imports OK`, and the command options. If an import fails, run `python -m pip --version` and check that its path includes this project's `.venv`. Reactivate the environment and repeat the install command if needed.

## Run the logger on macOS

In each new VS Code terminal, run `source .venv/bin/activate` from the repository root. If using the VS Code Python extension, choose **Python: Select Interpreter** in the Command Palette and select `.venv/bin/python`.

```sh
python -m serial.tools.list_ports -v
```

Identify the LilyGo port by comparing the port list with the cable disconnected and connected. Substitute the actual port and Heltec node ID below. Keep the ID in single quotes for the Mac shell.

```sh
python tools/position_logger/position_logger.py --port /dev/cu.usbmodem1234 \
  --node '!1234abcd' --minutes 20
```

## Windows in VS Code

Open the repository folder in VS Code. Choose **Terminal → New Terminal** and select **PowerShell** from the terminal profile menu. Run all commands from the repository root, where you can see the `tools` folder.

### Install Python and dependencies

Run `py -3 --version`. If Python is missing or older than 3.10, install [Python for Windows](https://www.python.org/downloads/windows/), restart VS Code and check again. If only `python --version` works and reports Python 3.10 or newer, use `python` in place of `py -3` below.

Create the Windows virtual environment once. These commands call its Python interpreter directly, so you can skip PowerShell activation.

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r tools/position_logger/requirements.txt
```

With the Microsoft Python extension installed, press **Ctrl+Shift+P**, choose **Python: Select Interpreter** and select `.venv\Scripts\python.exe`.

Check the dependencies and command options before connecting the LilyGo.

```powershell
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -c "from meshtastic.serial_interface import SerialInterface; from pubsub import pub; import serial; print('Logger imports OK')"
.\.venv\Scripts\python.exe .\tools\position_logger\position_logger.py --help
```

Expect no broken requirements, `Logger imports OK` and the logger's command options.

### Find the COM port and start logging

Run this once with the LilyGo unplugged and again after connecting its USB data cable.

```powershell
.\.venv\Scripts\python.exe -m serial.tools.list_ports -v
```

Use the newly listed port. You can also check **Device Manager → Ports (COM & LPT)**. Close any serial monitor using that port. Replace `COM5` and `!1234abcd` with the LilyGo port and the Heltec node ID.

```powershell
.\.venv\Scripts\python.exe .\tools\position_logger\position_logger.py --port COM5 --node '!1234abcd' --minutes 20
```

To find the CSV, open `tools/position_logger/data/` in the repository.

## Capture options on both platforms

The default duration is 20 minutes. For field recording, replace `--minutes 20` in either command above with `--until-stopped` and press Ctrl-C to finish. Use only one duration option. The HMI and CLI automatically create `data/` beside the logger scripts. Git ignores this folder. Filenames use local recording start time after connection, including microseconds, followed by the short name, sender ID and `_rawData.csv`. For example, `2026-01-01_10-00-00-123456_DOG1_!1234abcd_rawData.csv`. Spaces and filename-unsafe characters become underscores. When the short name is unavailable, the timestamp is followed directly by the ID. The CSV timestamps remain UTC.

To override the filename in the CLI, use `--output` with a path in the data folder or outside the repository. An explicit path overwrites any existing file after connection. Keep the CSV private. Press Ctrl-C to finish early. On USB connection failure check the USB data cable, selected device and competing serial clients. After a disconnect, restart the logger.

## Live terminal diagnostics

The same commands enable diagnostics automatically. Look for the `[USB]` or `[BLE]` connection message followed by the listening line. Every 10 seconds, the status line shows the Meshtastic API connection state, total packet events, time since the last packet and unique positions saved. The connection state comes from the API's local flag. A quiet radio can still show connected.

If the packet count rises while unique positions stay at zero, compare the sender and type on the RX lines with your Heltec ID and `POSITION_APP`. Ignored packets appear only in the terminal. The logger prints metadata without message contents or coordinates and creates one position CSV per tracker.

### Simulated terminal excerpt

```text
[USB +0.0s] Opening receiver COM5
[USB] Meshtastic connected on COM5
Listening for !1234abcd on COM5. CSV: C:\dog-tracker-lora\tools\position_logger\data\2026-01-01_10-00-00-123456_DOG1_!1234abcd_rawData.csv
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

The original `received_utc` marks delivery to the Python callback. The appended `receiver_rx_utc` column records the receiver's `rxTime` in UTC at one-second resolution, or `NA` when unavailable. It depends on the receiver clock and does not indicate the GPS fix time. Compare it with host delivery time to investigate buffered arrivals. The initial pause cannot guarantee that all buffered packets have drained. The viewer accepts CSVs with or without this column. Gaps use the computer's monotonic clock. CSV columns include coordinates in degrees, altitude in metres, satellites in view, position precision bits (coordinate resolution), RSSI in dBm and SNR in dB. `NA` means unavailable, including the first gap. Packet fields and link metrics depend on what the radios and API report.

About 40 unique arrivals in 20 minutes, with a median gap near 30 s, is a nominal expectation. Gaps above 45 s are flagged for inspection. This heuristic can highlight delayed or possibly missed updates. A gap alone cannot distinguish transmitter scheduling, radio loss, relay timing, USB or Bluetooth buffering or host delays. The capture measures neither time of transmission nor GPS fix freshness. Startup and shutdown can cut through a broadcast interval. With fewer than two unique arrivals no interarrival statistic is available.

API references include [BLEInterface](https://python.meshtastic.org/ble_interface.html), [SerialInterface](https://python.meshtastic.org/serial_interface.html) and [mesh packet events](https://python.meshtastic.org/mesh_interface.html).
