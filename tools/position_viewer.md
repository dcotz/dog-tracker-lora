# Position CSV viewer

Open the repository folder in VS Code and choose **Terminal → New Terminal**. Use Python 3.10 or newer with Tkinter. The Python installers for [Windows](https://www.python.org/downloads/windows/) and [macOS](https://www.python.org/downloads/macos/) include Tk support. If you already have the logger's virtual environment in this checkout, skip the first command for your platform.

## Windows PowerShell

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install "matplotlib>=3.6,<4" "folium>=0.16,<1"
.\.venv\Scripts\python.exe .\tools\position_viewer.py
```

## macOS

```sh
python3 -m venv .venv
.venv/bin/python -m pip install 'matplotlib>=3.6,<4' 'folium>=0.16,<1'
.venv/bin/python tools/position_viewer.py
```

If you already installed the viewer, repeat the pip install command above to add Folium. For later launches, repeat only the last command. If Python reports a missing tkinter or _tkinter module, use a Python installation with Tcl/Tk enabled and create the virtual environment with that interpreter.

## Inspect a capture

Click **Open CSV…** and select a file saved by the [position logger](https://github.com/dcotz/dog-tracker-lora/pull/3). The viewer reads a local snapshot. Reopen the file to refresh it after more receptions. You can use the viewer without connecting either radio.

- The graph plots seconds since the previous reception against the reception number in file order. Point 2 measures the interval from row 1 to row 2. The dashed 30-second line is a reference for the proposed bench setup.
- The summary uses measured intervals only. The first reception has no preceding interval. Blank or NA gaps break the line. A file with fewer than two receptions still shows its raw rows.
- Match the graph's reception number to the first table column. All subsequent columns come from the CSV. Scroll horizontally for signal readings or drag the divider to enlarge the table.

The viewer uses the logger's monotonic gap_s values and requires received_utc and gap_s headers. A long gap alone cannot establish whether the sender transmitted. Coordinates are visible in the table, so keep screenshots private.

## Map reported GPS positions

After opening a capture, click **Open map** to launch a street map in your default browser. Zoom in to separate nearby readings and use the scale bar to estimate their spread. The blue dots mark the reported locations. The numbers above them match the reception numbers in the table and graph.

- Click a dot to see its latitude, longitude and all reception numbers at that location. For example, **7 +3** means reception 7 and three more readings shared exactly the same coordinates.
- The count beside the filename shows how many rows have usable coordinates. Missing, nonnumeric or out-of-range values stay in the table and are skipped on the map. The button is disabled if no coordinate pairs are available.
- For a stationary tracker, the spread shows repeatability. To evaluate absolute accuracy, compare readings with an independently known location. Several readings can cluster tightly away from the true position. Radio coordinate resolution can also hide small movements.

If the background shows **403 Access blocked**, close any old file-based map tab and click **Open map** in the updated viewer. The new address starts with `http://127.0.0.1:`. If tiles are still unavailable, clear **Street map** in the upper-right corner to inspect numbered dots against a plain background with the scale bar.

The viewer serves generated map pages from memory on this computer only. Keep the viewer open to reload a tab. The local HTTP address lets the browser send its origin under the [OpenStreetMap tile policy](https://operations.osmfoundation.org/policies/tiles/). The browser needs internet access for map libraries and OpenStreetMap tiles. Tile requests reveal the viewed area to the provider. The graph and table work offline.
