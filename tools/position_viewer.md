# Position CSV viewer

Open the repository folder in VS Code and choose **Terminal → New Terminal**. Use 64-bit Python 3.10 or newer. If you already have the logger's virtual environment in this checkout, skip the first command for your platform.

## Windows PowerShell

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install "matplotlib>=3.6,<4" "folium>=0.16,<1" "PySide6>=6.6,<7"
.\.venv\Scripts\python.exe .\tools\position_viewer.py
```

## macOS

```sh
python3 -m venv .venv
.venv/bin/python -m pip install 'matplotlib>=3.6,<4' 'folium>=0.16,<1' 'PySide6>=6.6,<7'
.venv/bin/python tools/position_viewer.py
```

If you already installed the viewer, repeat the pip install command above to add PySide6, including Qt WebEngine for the embedded map. For later launches, repeat only the last command.

## Inspect a capture

Click **Open CSV…** and select a file saved by the [position logger](https://github.com/dcotz/dog-tracker-lora/pull/3). The viewer reads a local snapshot. Reopen the file to refresh it after more receptions. You can use the viewer without connecting either radio.

- The graph plots seconds since the previous reception against the reception number in file order. Point 2 measures the interval from row 1 to row 2. The vertical scale follows the measured intervals in each capture.
- The summary uses measured intervals only. The first reception has no preceding interval. Blank or NA gaps break the line. A file with fewer than two receptions still shows its raw rows.
- Select a table row or use the up and down arrow keys. Orange rings highlight its measured gap and GPS location. The map keeps its zoom and pans when needed. A label identifies the selected reception even when several share a dot. A missing gap or coordinate clears the corresponding highlight. The first reception can have a map highlight only.
- Match the graph's reception number to the first table column. All subsequent columns come from the CSV. Scroll horizontally for signal readings or drag the divider to enlarge the table.

The viewer uses the logger's monotonic gap_s values and requires received_utc and gap_s headers. A long gap alone cannot establish whether the sender transmitted. Coordinates are visible in the table, so keep screenshots private.

## Read the bottom-right statistics

Drag the divider beside the raw table to resize the panel. Each CSV loads a fresh summary.

- **Mean lat/lon** is the spherical average of all valid coordinates. A dot representing five receptions contributes five readings.
- **GPS spread** is the root-mean-square horizontal distance in metres from that centre. Larger deviations have more influence. For a stationary tracker this describes repeatability. A moving capture includes actual movement, and absolute accuracy requires a known reference position.
- **Mean gap** is the average recorded interval. **Std dev** is the population standard deviation in seconds across the measured gaps in this capture.
- **Histogram** bars count intervals in each range of seconds. Compare the main cluster with the broadcast interval configured for that run. Longer intervals may appear as a separate group.

The position and gap calculations independently skip missing values. Each spread needs at least two valid readings of its kind. The first reception has no preceding gap.

## Map reported GPS positions

Opening a capture with valid coordinates automatically displays a street map beside the interval graph, above the raw table. Zoom with the mouse wheel or +/− controls and drag to pan. Drag the divider to resize the map. Opening another CSV resets the map. Zoom in to separate nearby readings and use the scale bar to estimate their spread. The blue dots mark the reported locations. The numbers above them match the reception numbers in the table and graph.

- Click a dot to see its latitude, longitude and all reception numbers at that location. For example, **7 +3** means reception 7 and three more readings shared exactly the same coordinates.
- The count beside the filename shows how many rows have usable coordinates. Missing, nonnumeric or out-of-range values stay in the table and are skipped on the map. If no valid pairs are available, the graph uses the full width above the table.
- For a stationary tracker, the spread shows repeatability. To evaluate absolute accuracy, compare readings with an independently known location. Several readings can cluster tightly away from the true position. Radio coordinate resolution can also hide small movements.

### Satellite and Hybrid

Street opens by default. Choose **Points only** in the top-right layer selector for a plain background, including when a tile service is unavailable.

1. Get a browser API key from [MapTiler Cloud](https://cloud.maptiler.com/account/keys/). Check your plan's usage allowance for raster tile requests.
2. Click **Imagery key…**, paste the key and confirm. The viewer reloads the current map. Alternatively, the viewer reads the MAPTILER_API_KEY environment variable at startup.
3. In the top-right selector, choose **Satellite** for imagery or **Hybrid** for imagery with road and place labels. Switching backgrounds keeps the current zoom, position and reception highlight.

The dialog sets the key for this session. Submit a blank value to disable imagery. Keep the key out of CSVs and source files. The embedded page uses it in MapTiler requests. For a restricted browser key, allow the viewer's loopback origin (127.0.0.1 with a variable port). If imagery fails, check key restrictions and quota or switch back to Street.

Imagery resolution and alignment vary by location. Zooming past the available detail enlarges existing pixels.

The viewer serves the current map from memory on this computer only. The embedded web view uses a local HTTP address to send its origin under the [OpenStreetMap tile policy](https://operations.osmfoundation.org/policies/tiles/). Opening the map requires internet access for map libraries and street tiles. Tile requests reveal the viewed area to the provider. The graph and table work offline.
