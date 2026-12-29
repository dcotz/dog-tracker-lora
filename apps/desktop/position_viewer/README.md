# Position CSV viewer

For recording and analysis in one window, use the [Mesh Toolkit](../../../README.md#mesh-toolkit) with the repository's root requirements file.

## Purpose

Inspect a saved position CSV in one window. Compare reception intervals, locate readings on the map and review GPS spread alongside raw packet data.

## Module guide

[Position viewer](position_viewer.py) runs on its own or supplies the **Review** tab of the combined app. It reads a file without connecting to a radio and does not modify the source CSV. Keep [shared/](../shared/README.md) beside the viewer for the map.

The [viewer requirements](requirements.txt) install Matplotlib for plots, PySide6 for the window and Qt WebEngine, Folium for Leaflet map generation and keyring for optional imagery credentials. CSV parsing and statistics use the Python standard library. The standalone viewer needs neither Meshtastic nor a USB driver.

## Installation and launch

Run the commands below from the repository root. Open the repository folder in VS Code and choose **Terminal → New Terminal**. Use 64-bit Python 3.12. If you already have the platform-specific environment (`.venv` on Windows or `venv` on macOS) in this checkout, skip the first command.

## Windows PowerShell

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -c apps/desktop/requirements-py312.txt -r "apps/desktop/position_viewer/requirements.txt"
.\.venv\Scripts\python.exe ".\apps\desktop\position_viewer\position_viewer.py"
```

## macOS

```sh
python3.12 -m venv venv
venv/bin/python -m pip install -c apps/desktop/requirements-py312.txt -r "apps/desktop/position_viewer/requirements.txt"
venv/bin/python "apps/desktop/position_viewer/position_viewer.py"
```

For later launches, repeat only the last command.

## Review a multi-tracker run

The [logger](../position_logger/README.md#record-several-trackers-together) creates one CSV per tracker for USB, Bluetooth and Wi-Fi recordings. Files from the same run share a start timestamp. For example, a simulated run might produce these files in `apps/desktop/position_logger/data/`.

```text
2026-01-01_10-00-00-123456_BERY_!1234abcd_rawData.csv
2026-01-01_10-00-00-123456_TIFF_!5678ef90_rawData.csv
```

Use **Log → Review recording** in the combined app to pick a tracker from the latest run. For an earlier run or the standalone viewer, click **Open CSV…** and choose a file by timestamp and node ID. Each graph, table, map and summary covers the selected file. Open the other file to switch trackers. The **Log** tab shows both live tracks and their distances together.

## Inspect a capture

Click **Open CSV…** and select a file saved by the [position logger](../position_logger/README.md). The picker opens the logger’s `apps/desktop/position_logger/data/` folder when available and remembers custom folders. It falls back to your home folder before the first recording. The viewer reads a local snapshot. Reopen the file to refresh it after more receptions. You can use the viewer without connecting either radio.

- The graph plots seconds since the previous reception against the reception number in file order. Point 2 measures the interval from row 1 to row 2. The vertical scale follows the measured intervals in each capture.
- The summary uses measured intervals only. The first reception has no preceding interval. Blank or NA gaps break the line. A file with fewer than two receptions still shows its raw rows.
- Click a measured dot on the gap chart to select the reception at the end of that interval. The table scrolls to the row and the map highlights its coordinates when available. Clicking away from the dots leaves the selection unchanged.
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

- Click a dot to scroll to its row and highlight its gap. The popup shows coordinates. If several receptions share a dot, the latest is selected first and each number in the popup selects that row. For example, **7 +3** means reception 7 and three more readings shared exactly the same coordinates.
- The count beside the filename shows how many rows have usable coordinates. Missing, nonnumeric or out-of-range values stay in the table and are skipped on the map. If no valid pairs are available, the graph uses the full width above the table.
- For a stationary tracker, the spread shows repeatability. To evaluate absolute accuracy, compare readings with an independently known location. Several readings can cluster tightly away from the true position. Radio coordinate resolution can also hide small movements.

### Measure from a manual receiver

Right-click the map to place a red receiver pin. Right-click again to move it. **Distance** starts checked. It measures to the reception selected on the map or in the table. Rows without coordinates hide the line. Click empty map space to clear the selection and return to the last valid point in CSV order. Untick **Distance** to hide the measurement. The manual pin belongs to this snapshot and clears when another capture loads. This works without a connected radio.

### Labels and Track

Use the checkboxes beside **Hybrid** on either background. Both settings carry over when opening another CSV.

- **Labels** starts on. Clear it to hide reception numbers while keeping the GPS dots, selection ring and clickable details.
- **Track** starts off. Check it to connect consecutive positions in CSV order, including return visits to a shared dot. The line breaks at missing coordinates. It is disabled without two consecutive valid readings. Straight segments show the order of reported fixes, and the actual route between readings can differ.

### Hybrid checkbox

Leave **Hybrid** unchecked for Street. Check it for satellite imagery with road and place labels. Switching keeps the zoom, map position and reception highlight. The selection carries over when opening another CSV.

The first time you check Hybrid, enter a browser API key from [MapTiler Cloud](https://cloud.maptiler.com/account/keys/). Cancel to stay on Street. The viewer saves the entered key in Windows Credential Manager or macOS Keychain and retrieves it when you enable Hybrid on subsequent runs. If saving fails, the key works for this session only. Choose **Change key…** to replace a revoked or mistyped key. MAPTILER_API_KEY takes priority when set at startup. Update that variable directly if you use it. Keep the key out of CSVs and source files. If imagery fails, uncheck Hybrid and check the key's quota and loopback origin restrictions.

Imagery resolution and alignment vary by location. Zooming past the available detail enlarges existing pixels.

The viewer serves the current map from memory on this computer only. The embedded web view uses a local HTTP address to send its origin under the [OpenStreetMap tile policy](https://operations.osmfoundation.org/policies/tiles/). Opening the map requires internet access for map libraries and street tiles. Tile requests reveal the viewed area to the provider. The graph and table work offline.


## Developer notes

1. `Viewer.open_csv()` remembers the last successful folder with Qt settings. When that folder is unavailable it looks for the logger’s `data/` folder and falls back to the home folder.
2. `read_capture()` validates the header and row widths. Required columns are `received_utc` and `gap_s`. Additional columns remain available in the raw table. Preserve file order and the original monotonic gaps. Missing gaps must never become zero.
3. `group_positions()` maps each valid coordinate to one or more reception numbers. Keep the one-based reception number consistent across table, graph and [map](../shared/position_map.py). The first reception has no preceding gap.
4. `load_capture()` reads a snapshot. The combined app can open a file while Log is writing it. Reopen to include later rows. Invalid input should leave the last successfully loaded view intact.
5. The histogram and timing statistics use valid gaps. The map can be unavailable while the table and graph still work. Adjust map behaviour in the shared component and keep plotting logic in the viewer.

The standalone and embedded viewer share [desktop control styling](../ui/desktop.py) with the other tabs. Keep the app’s `ui/` folder alongside the viewer. Review still opens local CSVs without connecting a receiver.
