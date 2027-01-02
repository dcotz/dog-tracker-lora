# Radio, Messages, Map and Telemetry controls

[radio_tab.py](radio_tab.py) provides receiver controls for [the combined app](../mesh_toolkit.py) and the [standalone logger](../position_logger/position_logger_hmi.py). It is an embedded Qt frontend with no direct launch command. The [radio package](../../../libraries/radio/README.md) owns all SDK connections.

## Install and run

Use the [Windows or macOS setup](../README.md#first-launch) to create a Python 3.12 virtual environment. From the repository root with that environment active, install and launch the combined app.

```sh
python -m pip install -r apps/desktop/requirements-py312.txt
python "apps/desktop/mesh_toolkit.py"
```

For the smaller Radio and Log window, install `python -m pip install -c apps/desktop/requirements-py312.txt -r "apps/desktop/position_logger/requirements.txt"` and launch `python "apps/desktop/position_logger/position_logger_hmi.py"`. The controls use PySide6. Device access uses Meshtastic, PyPubSub and pyserial through the backend. Wi-Fi discovery uses `zeroconf`, included through the radio requirements. The logger also needs the shared map dependencies.

## Choose a receiver

1. **USB serial** lists available ports. Use a data cable, close serial monitors and use **Refresh** to compare the list before and after plugging in the board.
2. **Bluetooth LE** discovers advertising Meshtastic devices. Enable Bluetooth and allow the launching application to use it. Disconnect competing clients and accept the operating system pairing prompt if needed. macOS can display a UUID instead of a MAC address.
3. For [Wi-Fi (LAN)](#wi-fi-on-a-local-network), click **Refresh** and select a receiver or enter its host and TCP port manually. For USB or BLE, select the endpoint and click **Connect**. Watch the node count and setup messages. When Fast connection is unchecked the SDK also downloads the node directory, which can take a minute for a large mesh. A waiting message alone does not confirm packet reception.
4. The receiver table separates short name, transport, interface, connection, application, node count and packet age. The label in the other tabs combines transport, endpoint and the receiver’s own short name, for example `USB-COM6-SLVR`. The receiver ID is the fallback when available. Choose the active session in **Monitor**, **Messages**, **Log** or **Telemetry**.
5. Connect another receiver using any transport without releasing the first. Each live tab selects one session. Use **Stop all** in Log or stop Monitor before changing the corresponding receiver. While Log workers are active, keep the receiver fixed and refresh the tracker picker so newly heard nodes can be added. Duplicate local node IDs are refused during setup. See [using multiple receivers](../USER_GUIDE.md#using-multiple-receivers).

Select a session row with no running Log or Monitor subscription (Messages and Telemetry can stay open) and click **Disconnect selected**. The row disappears after cleanup. Errors remain in diagnostics. If a link drops, check the cable or advertising state, reconnect and restart the affected consumers.

**Fast connection** starts checked on each launch of the combined app and standalone logger. It skips the remote directory on new USB, Bluetooth LE and Wi-Fi connections. **Download node database** targets the selected receiver row, independently of the connection controls. Stop Monitor and Log first. During transfer, Messages pauses sends and the session table shows download status. Refresh still only discovers receivers.

## Messages

[Messages](messages.py) is a combined-app widget using the setup above. [Choose a receiver and channel](../USER_GUIDE.md#messages) before sending. RadioTab offers ready sessions and releases the Messages subscription before disconnect and window close. The widget polls a bounded FIFO and a send future without waiting on Qt. The radio session owns the 15-second timeout. Release preserves a warning for an unresolved send while clearing drafts. It keeps drafts and up to 500 plain-text rows per slot on the selected receiver. Only decoded text addressed to broadcast is eligible. Absent channel means slot zero.

## Map

[LiveMap](live_map.py) runs inside the combined launcher with the existing Qt WebEngine and Folium dependencies. Open Map for a world view even before connecting receivers in Radio. The first live position centres the map. Click a row to pan to the node or use Fit all. Reload map retries loading after an outage using retained positions and receipt times. See the [user guide](../USER_GUIDE.md#map).

Every 500 ms the widget samples ready sessions via position_senders(), readings() and directory(). It keeps one timestamped point per canonical sender ID for this app run. Rapid arrivals can coalesce. It creates no subscriptions, CSV files or extra radio traffic. StationMap loads the shared map on first visible use with data, replays current points after page load and moves dots by ID. The launcher shuts down its loopback server on exit.

## Telemetry

Both tables use the same battery delegate and GPS cell formatter. Hover over a cell for its text, including any details clipped on narrow screens.

[telemetry.py](telemetry.py) is embedded only in the combined app immediately before the final Review tab. Use the same installation above and follow the [user guide](../USER_GUIDE.md#telemetry). No additional packages are needed.

Monitor, Log and Telemetry share `NodePicker.highlight_senders()` for the bold style. The Telemetry picker checks `telemetry_senders()` independently of directory revisions. The full remote directory stays searchable. Bold entries have sent telemetry this session. **Add** also accepts quiet nodes and unlisted IDs. **Add all** appends only telemetry senders missing from the watch list. It never enables automatic watching or changes the Log selection.

RadioTab offers ready sessions through the existing receiver selector. Telemetry uses the shared NodePicker and polls immutable session readings once per second. It never opens a radio or holds a subscription that could block Disconnect. Keep the receiver separate from the scrollable watch list. Never carry samples across receivers or infer a charging state from voltage.

## Diagnostic console

The Radio console retains up to 500 lines. Discovery progress arrives via a queued Qt signal. `sync()` drains per-session diagnostic queues and reports changes to receiver state and active applications. A summary can repeat the latest setup milestone with the receiver label and node count. Keep the detailed milestones available for [connection troubleshooting](../USER_GUIDE.md#connection-diagnostics). Clearing this widget does not clear pending events or close a session.

## Code responsibilities

| Component | Behaviour |
| --- | --- |
| `Discovery` | Runs discovery off the GUI thread. Wi-Fi discovery runs on Refresh and when the app starts with Wi-Fi selected. |
| `RadioTab.open_radio()` | Passes the endpoint to the manager, which reuses an existing session for the same key. |
| `sync()` and `offer()` | Update status, diagnostics and idle receiver selectors. Preserve a surviving selection when another session disappears. |
| `users()` and `disconnect_selected()` | Guard active tabs and give the user a reason for a rejected disconnect. The backend also guards subscriptions. |
| `request_close()` | Releases Messages, stops Monitor, requests CSV finalisation, then releases workers. Qt can retry the close while cleanup completes. |
| `RadioWindow` | Hosts Radio and Log when running the standalone logger HMI. |

Keep transport-specific work in the adapters. Keep tab construction and the Review menu in the combined launcher. A change to this module affects both desktop recording windows.

Select a connecting row and use **Disconnect selected** to cancel USB, BLE or Wi-Fi setup. A handshake that never completes times out after 180 seconds. Allow up to ten more seconds for worker cleanup before reconnecting. Discovery runs separately. Closing during capture waits for the logger to drain and close its files first.

## Preferences and health

Radio remembers USB, BLE or Wi-Fi and the last selected endpoint for each transport via QSettings. Device discovery may take time. Missing saved endpoints require a new choice or Refresh. Restoring Wi-Fi triggers the same background discovery as Refresh once at startup. Switching to Wi-Fi manually still uses the Refresh button. Restoration never invokes Connect. On close, save logger preferences before shutdown can clear the receiver selection.

Read the session row for connection state. **No packets yet** means no live packet has reached this ready session. **Last RX** measures seconds from the most recent callback for any sender or application. Receiver-local packets count, even if a tracker has stopped reporting. **Quiet** starts at 60 seconds and is informational. It never triggers a disconnect. When the final session is removed the heading reads **Disconnected**. **Clear Diagnostic Console** clears rendered diagnostics only. Queued messages still appear.

[desktop.py](desktop.py) contains the app version, shared layout spacing, colours and controls. Call `configure(app)` once before building the window. `build_label()` optionally adds the Git revision. Git is optional. `console_header(label, console, clear=None)` styles the console and returns a row with a clear button. Supply a display-only callback for views backed by history. This module needs only PySide6 and the standard library.

## Wi-Fi on a local network

After Connect, the worker sends Wi-Fi handshake summaries through the existing session diagnostics. See [the user guide](../USER_GUIDE.md#wi-fi-lan) for frame counts and timeout interpretation.

Both startup and manual Wi-Fi refreshes send elapsed-time messages from the discovery thread to **Connection diagnostics** through a queued Qt signal. Check the final unique endpoint count against the dropdown. A missing dependency or browser failure appears in the same console. Refresh leaves manual entries and live sessions alone.

1. Use a receiver with Wi-Fi hardware and Meshtastic firmware supporting the TCP API. Follow the official [Network configuration](https://meshtastic.org/docs/configuration/radio/network/) to join your trusted LAN. Use a supported band (typically 2.4 GHz on ESP32). Enabling Wi-Fi disables Bluetooth on that receiver. The desktop app never configures the radio or asks for Wi-Fi credentials.
2. **Cycle through the receiver’s display screens until the Wi-Fi information screen shows its IP address.** This worked on Silver after enabling Wi-Fi. If your board has no display or the firmware lacks this screen, check the router’s connected devices or DHCP leases. If the IP is blank or `0.0.0.0`, wait for the radio to join the network. See the [user guide](../USER_GUIDE.md#wi-fi-lan). The computer can use Ethernet or Wi-Fi on the same reachable LAN. Guest network isolation, firewall rules and competing API clients can block access. Keep the native TCP API private. It is a plain TCP connection. Do not expose or forward it to the internet.
3. Select **Radio → Wi-Fi (LAN)**. Click **Refresh** to run discovery in the existing worker thread. Choose a result to populate the host and port, then click **Connect**. If multicast is blocked, use manual entry. Enter a local hostname or private IPv4 address without a URL, credentials or port suffix. A hostname must resolve to a private or link-local IPv4 address. Use the IP directly if local DNS fails. Leave **TCP 4403** unless the receiver service uses a different port. This is the native API, separate from the web interface.
4. Click **Connect**. The app saves host and port locally and waits for the Meshtastic handshake. It does not scan the LAN. Check the receiver identity before choosing a tracker. Use one consistent address per radio, since a name and its IP are different endpoint keys.
5. On failure check power, the current DHCP address, API availability and LAN access. **Quiet** describes packet age. A lost network path may take time for TCP to detect. After a failure, wait for the row to disappear, reconnect and restart consumers manually. Each new recording gets a new CSV.

### Bench checklist

- Start with the desktop launcher. Restart with Wi-Fi selected. Confirm the saved fields remain intact, one automatic refresh populates the picker and no connection starts. Check that a malformed address is refused and an offline receiver never reaches Connected.
- Connect to your Wi-Fi receiver. Start Monitor and Log on the same session. Observe a live tracker position, confirm the saved count and open the CSV in Review. Stop either tab and verify the other continues.
- Stop both, disconnect and reconnect. Interrupt the receiver link during a disposable capture. Confirm loss is reported, the CSV remains readable and manual reconnect starts a fresh session.
- Leave Wi-Fi connected while opening a different USB or BLE receiver. Confirm each tab keeps its chosen session. Disconnect an idle radio and check the other continues.
