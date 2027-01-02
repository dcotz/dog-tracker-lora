# Shared desktop components

These are internal libraries. The application imports each module directly. There is no separate executable, radio connection or plugin installation in this folder.

## Install and use

Use the [Windows or macOS setup](../README.md#first-launch) to create a Python 3.12 virtual environment. From the repository root with that environment active, install and launch the combined app.

```sh
python -m pip install -r apps/desktop/requirements-py312.txt
python "apps/desktop/mesh_toolkit.py"
```

For a smaller installation, follow the [logger](../position_logger/README.md) or [viewer](../position_viewer/README.md) guide. Keep this folder beside both tools. The standalone viewer imports only the map and does not require the Meshtastic SDK.

| File | Used by | Dependencies and responsibility |
| --- | --- | --- |
| [position_map.py](position_map.py) | Log, Map and Review | PySide6 with Qt WebEngine, Folium and keyring. Hosts an interactive Leaflet map with numbered fixes, paths, receiver pin, distances and imagery. |
| [node_picker.py](node_picker.py) | Log, Monitor and Telemetry | PySide6. Provides an editable, case-insensitive search by part of a name or ID. |
| [packet_format.py](packet_format.py) | Log and Monitor | Python standard library, the radio coordinate helper and Meshtastic port definitions for numeric application IDs. Converts an event to safe plain text. |

## Map integration

The [Map tab](../ui/live_map.py) subclasses PositionMap for named, movable dots. It reuses the tile server, Labels and Hybrid controls. It keeps sender IDs separate from numbered capture rows and disables receiver placement, distance and track controls.

Construct `PositionMap` on the GUI thread with a Qt toolbar layout. The map adds its own checkboxes. Keep its parent window alive while browser callbacks run.

- For the Map tab, `show_map([])` opens a world view without adding a marker.
- For live data, call `reset_capture()` when starting from idle, then `begin_tracker(node, name)` for each new file. Starting the same ID again clears only its earlier points and segments. Use `append_position()` with the per-tracker CSV row number and sender ID. Missing coordinates create gaps in a track. The live widget waits for the new map before revealing it.
- For a CSV snapshot, group reception numbers by coordinate and use `show_positions()`. Connect `reception_clicked(int)` to the table (one-based row, zero clears). The embedded Qt WebChannel uses PySide6’s bundled JavaScript client and checks the current map identity before accepting clicks. Use `select_reception()` from the table to update the ring and measurement.
- Right-click to place a manual receiver. Live distance uses each tracker’s latest valid point. Review measures to the selected row or the last valid point when selection is clear. A selected row without coordinates suppresses the overlay.
- The owner calls `shutdown()` after the Qt event loop exits to close the loopback HTTP server. The server serves generated map HTML from memory. Internet access is needed for hosted map libraries and imagery. Tile providers receive requests for the viewed region.

Street tiles use OpenStreetMap. Hybrid imagery needs a [MapTiler key](https://cloud.maptiler.com/account/keys/). The map supports `MAPTILER_API_KEY` and the native Windows or macOS credential store. Keep keys out of source, screenshots and logs. A map loading error should not interrupt capture or CSV analysis.

## Sender and packet contracts

The caller supplies display labels and associates them with node IDs. Do not use the short name as a unique key. Log and Telemetry accept unlisted IDs. Call `NodePicker.highlight_senders(ids)` with a set of canonical IDs after populating the picker or when activity changes. It updates the font in both the dropdown and search suggestions without changing labels or selection. Telemetry keeps its watch list separate from capture targets. Monitor applies its own selection and filter rules.

`packet_row(packet, directory, received)` accepts the SDK packet snapshot, a sender ID-to-name dictionary and the UTC callback time. It returns sender ID, short name, application type and display line. The application type drives filtering. Never infer it by parsing translated labels. Extend the allow-list in `summary()` for new packet types. Check the [worker snapshot](../../../libraries/radio/worker.py) if a field is unavailable. Avoid displaying arbitrary dictionaries, configuration or encrypted payloads.

The Qt-free CLI and both live panes use `sender_info()` and `application()` from `packet_format.py`. Keep sender fallback, numeric port translation and encrypted classification here. CSV eligibility stays in the logger.
