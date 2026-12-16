# Radio tab and standalone window

[radio_tab.py](radio_tab.py) provides receiver controls for [the combined app](../position_app.py) and the [standalone logger](../position_logger/position_logger_hmi.py). It is an embedded Qt frontend with no direct launch command. The [radio package](../../radio/README.md) owns all SDK connections.

## Install and run

Use the [Windows or macOS setup](../README.md#first-launch) to create a Python 3.10+ virtual environment. From the repository root with that environment active, install and launch the combined app.

```sh
python -m pip install -r requirements.txt
python "tools/Position App/position_app.py"
```

For the smaller Radio and Log window, install `python -m pip install -r "tools/Position App/position_logger/requirements.txt"` and launch `python "tools/Position App/position_logger/position_logger_hmi.py"`. The controls use PySide6. Device access uses Meshtastic, PyPubSub and pyserial through the backend. The logger also needs the shared map dependencies.

## Choose a receiver

1. **USB serial** lists available ports. Use a data cable, close serial monitors and use **Refresh** to compare the list before and after plugging in the board.
2. **Bluetooth LE** discovers advertising Meshtastic devices. Enable Bluetooth and allow the launching application to use it. Disconnect competing clients and accept the operating system pairing prompt if needed. macOS can display a UUID instead of a MAC address.
3. Select the endpoint and click **Connect**. Watch the node count and setup messages. The SDK downloads the node directory, which can take a minute for a large mesh. A waiting message alone does not confirm packet reception.
4. The label combines transport, endpoint and the receiver’s own short name, for example `USB-COM6-SLVR`. The receiver ID is the fallback when available. Choose the active session in **Monitor** or **Log**.
5. Two distinct USB ports or two BLE addresses can run together. Mixed transports are blocked because they can identify the same radio. Stop a consumer before changing its receiver.

Select an idle session row and click **Disconnect selected**. The row disappears after cleanup. Errors remain in diagnostics. If a link drops, check the cable or advertising state, reconnect and restart the affected consumers.

## Code responsibilities

| Component | Behaviour |
| --- | --- |
| `Discovery` | Calls the manager off the GUI thread so a BLE scan does not freeze the window. |
| `RadioTab.open_radio()` | Passes the endpoint to the manager, which reuses an existing session for the same key. |
| `sync()` and `offer()` | Update status, diagnostics and idle receiver selectors. Preserve a surviving selection when another session disappears. |
| `users()` and `disconnect_selected()` | Guard active tabs and give the user a reason for a rejected disconnect. The backend also guards subscriptions. |
| `request_close()` | Stops Monitor, requests CSV finalisation, then releases workers. Qt can retry the close while cleanup completes. |
| `RadioWindow` | Hosts Radio and Log when running the standalone logger HMI. |

Keep transport-specific work in the adapters. Keep tab construction and the Review menu in the combined launcher. A change to this module affects both desktop recording windows.

Select a connecting row and use **Disconnect selected** to cancel USB or BLE setup. A handshake that never completes times out after 180 seconds. Allow up to ten more seconds for worker cleanup before reconnecting. Discovery runs separately. Closing during capture waits for the logger to drain and close its files first.

## Preferences and health

Radio remembers USB or BLE and the last selected endpoint for each transport via QSettings. Device discovery may take time. Missing saved endpoints require a new choice or Refresh. Restoration never invokes Connect. On close, save logger preferences before shutdown can clear the receiver selection.

Read the session row for connection state. **No packets yet** means no live packet has reached this ready session. **Last RX** measures seconds from the most recent callback for any sender or application. **Quiet** starts at 60 seconds and is informational. It never triggers a disconnect. When the final session is removed the heading reads **Disconnected**. **Clear Diagnostic Console** clears rendered diagnostics only. Queued messages still appear.

[desktop.py](desktop.py) contains the app version, shared layout spacing, colours and controls. Call `configure(app)` once before building the window. `build_label()` optionally adds the Git revision. Git is optional. `console_header(label, console, clear=None)` styles the console and returns a row with a clear button. Supply a display-only callback for views backed by history. This module needs only PySide6 and the standard library.
