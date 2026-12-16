# LoRa dog tracker

## Position app

Open [tools/position_app.py](tools/position_app.py) in VS Code with the project's `.venv` interpreter and click **Run Python File**. For a fresh checkout, [install the dependencies](#set-up-the-position-logger-and-viewer) first.

- **Record** lets you select the LilyGo via USB serial or [Bluetooth LE](tools/position_logger/README.md#bluetooth-le), load nodes and start a timed or open-ended recording. For Bluetooth, click **Connect** once and use **Start logging** and **Stop** for each run. **Disconnect** releases the receiver. **Stop** sits beside **Start logging** on Record and moves to the status bar on Review. The status, timer and packet counts stay visible on both tabs.
- Both **USB serial** and **Bluetooth LE** support [recording multiple trackers](tools/position_logger/README.md#record-several-trackers-together) through one receiver. Click **Load nodes** for USB or **Connect** for Bluetooth, then pick each tracker and click **Add**. One start creates a separate CSV for each tracker. **Distance** measures from the receiver to each latest valid point.
- **Review recording** lets you open one tracker CSV from the most recent run. It becomes available when the CSV is ready. Click again to refresh the snapshot while logging or after stopping.
- **Review → Open CSV…** opens any saved recording, even without a radio connected. Switching tabs preserves the open file and the recording session. Closing the window requests a clean stop from either tab.

### Radio Monitor

Use **Radio Monitor** for a live, read-only view of packets delivered by the connected Meshtastic receiver. It does not change radio settings, send mesh messages or write a CSV.

1. Choose **USB serial** and the receiver port, or **Bluetooth LE** and a discovered receiver. Use **Refresh** to scan again. Release other clients first.
2. Click **Start monitor**. Bluetooth setup may take a minute while the receiver transfers its node database. The console starts with **All nodes**. Each line shows local callback time, application, sender and available details. The time includes any queueing delay. The monitor shows only packets the receiver delivers to the Python API.
3. Search **Sender** by short name or `!nodeid` and select a match. Check the ID beside duplicate names. You can also enter a full ID and press Enter before the first packet. **All nodes** restores the retained history without reconnecting.
4. **Stop monitor** releases only the monitor receiver. Starting again clears the console and filter. Changing tabs keeps the monitor running. Closing the app asks both Record and Radio Monitor to finish.

The last 2,000 packets stay in memory. Under heavy load the console reports dropped packets. Decoded text and coordinates can be sensitive. Unknown or encrypted traffic shows metadata only. No SDK configuration or raw payload dump is displayed.

Record and Radio Monitor can use separate ports or separate Bluetooth addresses. Release an occupied receiver before switching tabs to use it there. For an idle Bluetooth connection on Record, click **Disconnect**. Concurrent USB and Bluetooth sessions are blocked because a port and a Bluetooth address can identify the same device.

### Launch from the repository root

Windows PowerShell

```powershell
.\.venv\Scripts\python.exe .\tools\position_app.py
```

macOS

```sh
.venv/bin/python tools/position_app.py
```

## Standalone tools

- [Position logger](tools/position_logger/README.md) records live Heltec position packets via a LilyGo connected by USB or Bluetooth LE. Use the [desktop controls](tools/position_logger/README.md#desktop-controls) or the command line.
- [Position viewer](tools/position_viewer/README.md) displays CSV recordings on a map, graph and table with timing and GPS statistics.

Each guide includes installation and run commands for that tool alone.

## Set up the position logger and viewer

Install 64-bit Python 3.10 or newer. Open the cloned repository folder in VS Code and choose **Terminal → New Terminal**. Run the two lines for your system once per checkout. The first creates a virtual environment and the second installs all Python dependencies for both tools.

### Windows PowerShell

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

### macOS

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
```

If you already have this checkout's `.venv`, run only the second line. In an activated environment the same install command works on either system.

```sh
python -m pip install -r requirements.txt
```

See the [logger guide](tools/position_logger/README.md) for USB and Bluetooth setup and capture commands and the [viewer guide](tools/position_viewer/README.md) for opening CSVs and setting up optional Hybrid imagery.
