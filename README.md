# dog-tracker-lora
dog tracking system using LoRa

## Tools

- [Position logger](tools/position_logger/README.md) records live Heltec position packets over LilyGo USB serial. Use the [desktop controls](tools/position_logger/README.md#desktop-controls) or the command line.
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

See the [logger guide](tools/position_logger/README.md) for USB setup and capture commands and the [viewer guide](tools/position_viewer/README.md) for opening CSVs and setting up optional Hybrid imagery.
