# Mesh Toolkit user guide

**Version 1.10.0 · Windows and macOS**

Use the desktop app to watch Meshtastic traffic, compare battery and GPS readings, save a separate CSV for each tracker and review position and timing data. The **receiver** is the radio connected to your computer. A **tracker** is the node whose positions you want to record. The tracker can stay wireless.

[Install](#install-and-launch) · [Radio](#radio) · [Fast connection](#fast-connection-and-node-downloads) · [Diagnostics](#connection-diagnostics) · [Wi-Fi](#wi-fi-lan) · [Multiple receivers](#using-multiple-receivers) · [Monitor](#monitor) · [Messages](#messages) · [Log](#log) · [Log and Review maps](#maps-and-distance) · [Map](#map) · [Telemetry](#telemetry) · [Review](#review) · [Troubleshooting](#troubleshooting)

## Choose the right view

| What you want to check | Where to look |
| --- | --- |
| Is the computer connected to the radio? | **Radio → Connection**. **Last RX** includes traffic from the receiver itself. |
| How do I text the group? | Choose a receiver and channel in **Messages**. |
| Is my tracker sending positions? | Start **Monitor**, select the tracker’s full ID under **Sender** and choose **Position**. This shows packets delivered to this receiver while Monitor runs. |
| Where are the nodes heard by all my receivers? | **Map** shows their latest reported positions together. |
| How old is the last usable location? | **Telemetry → GPS position**. Compare **Last received** with **Last fix**. |
| Are positions reaching my file? | **Log → Unique positions saved**. Check the chosen receiver and tracker IDs. |
| Where did a long gap end? | In **Review**, click the gap chart dot. The table selects the reception that ended the interval. |

## Switching from the web dashboard

If the [dashboard](../web/README.md) uses your receiver, stop its backend with Ctrl+C to keep the saved receiver selection, or unlock **Settings → Home receiver** and disconnect to forget it. A browser tab can close while the backend still holds the radio. Finish any desktop logs before handing the receiver back.

Mesh Toolkit writes local CSV files for review. The dashboard’s Track button controls a separate rolling history in the service database. Stopping or clearing a web track does not change desktop recordings.

## First recording over Wi-Fi

Already installed? Start here. If you have only a CSV, skip directly to [Review](#review).

1. Join the receiver to your trusted Wi-Fi network. On a receiver with a display, **cycle through the radio screens until the Wi-Fi information screen shows its IP address**. If your model lacks that screen, check your router’s connected devices or DHCP leases.
2. On **Radio**, choose **Wi-Fi (LAN)**. Click **Refresh**, wait about five seconds and choose a radio in **Discovered radios**. This fills the address and port. Alternatively enter the displayed IP and TCP **4403** manually. Click **Connect**. Wait for **Connected** and check the receiver name.
3. On **Monitor**, select that receiver and click **Start monitor**. Choose **Position** to identify the tracker by its short name and full node ID.
4. On **Log**, select the same receiver and tracker. Choose a duration and click **Start all**. Watch **Unique positions saved** increase. The first saved position has no previous gap.
5. Click **Stop all** and then **Review recording**. Confirm that the table contains the expected sender. Stop Monitor separately and use **Radio → Disconnect selected** when finished.

## Install and launch

Install 64-bit [Python](https://www.python.org/downloads/) 3.12 with compatible PySide6 wheels. Clone or download the [repository](https://github.com/dcotz/dog-tracker-lora) and keep the folders together. Open its root in VS Code, where you see `requirements.txt` and `apps/`. Select **Terminal → New Terminal**.

### Windows PowerShell

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r apps/desktop/requirements-py312.txt
.\.venv\Scripts\python.exe "apps/desktop/mesh_toolkit.py"
```

### macOS Terminal

```sh
python3.12 -m venv venv
venv/bin/python -m pip install -r apps/desktop/requirements-py312.txt
PYTHONPATH="$(venv/bin/python -c 'import sysconfig; print(sysconfig.get_path("purelib"))')" \
  venv/bin/python "apps/desktop/mesh_toolkit.py"
```

Create the environment once. Repeat the install command after dependency changes. For everyday use, run only the last two lines. On macOS, keep the environment in a visible directory such as `venv`; Qt may skip plugins under hidden dot-directories. The launch command explicitly includes the environment's package directory. In VS Code choose **Python: Select Interpreter** and select the platform environment (`.venv` on Windows, `venv` on macOS). Keep the quotes around paths containing spaces.

The title shows the app version and, when available, the short Git revision. Include both when reporting a problem. The [entry-point list](README.md#entry-points) also covers the standalone viewer, logger and command line. The CLI supports USB and Bluetooth only.

### Updating an existing installation

Close the app and update your checkout. From the repository root, repeat the **pip install** and launch lines above for your operating system. Keep your existing virtual environment. Wi-Fi discovery uses `zeroconf`, included in the requirements. Check the window title for **1.8.0** and the tabs in this order — **Radio**, **Monitor**, **Messages**, **Log**, **Telemetry**, **Review**. If you see only Radio and Log, you opened the standalone logger.

## Radio

Power the receiver and tracker. Make sure the receiver can decode the tracker’s position reports. Check the radios’ region, modem preset and shared channel settings in Meshtastic. The tracker needs position reporting enabled and usable coordinates for map points. The desktop app does not configure the radios. Close other clients using the receiver before connecting.

### Fast connection and node downloads

- **Fast connection** is checked each time you launch the app. On USB serial, Bluetooth LE and Wi-Fi the app requests configuration and channels without the remote node database. Wait for live reports or enter a known node ID in Log. For a full handshake, disconnect, untick Fast connection and reconnect. The checkbox applies to the next connection and leaves existing sessions alone.
- **Download node database** loads the directory later. Stop Monitor and Log on the target radio and finish any pending send. Select its connected row in **Receiver sessions**, then click **Download node database**. Live messages and telemetry may pause. Watch **Connection diagnostics** for progress and **Node download complete** before restarting. The app merges the receiver’s IDs and names. Downloaded records do not count as live packets or restore erased records. After a database reset, let the radio hear peers again before downloading.
- If the firmware cannot serve a nodes-only request or the transfer stalls, the session may disconnect. A timeout occurs after 30 seconds without a node record or three minutes overall. Reconnect with Fast connection checked. There is no automatic retry.

### Connection diagnostics

Open **Radio → Connection diagnostics** in either desktop recording window. The console keeps the latest 500 lines in memory. Copy the relevant lines before closing the app or clearing the console. **Clear Diagnostic Console** leaves the connection and recording running.

| What you see | How to interpret it |
| --- | --- |
| `[Wi-Fi refresh +…s]` | Local discovery only. Finding a name and address tells you where to try connecting. |
| `[USB +…s]`, `[BLE +…s]` or `[Wi-Fi +…s]` | Elapsed time since that connection attempt began. The receiver row can repeat the latest milestone without another connection attempt. |
| `Node database: skip requested` | Fast connection was requested. Seeing only the receiver initially is normal. The full-download alternative reads `full download requested`. |
| `Still waiting for setup` | A progress update every ten seconds. USB and BLE show the last recognised step. Wi-Fi adds frame and completion details. The SDK can time out before the app’s three-minute setup limit. |
| `Handshake complete` | Check the session row for **Connected**. BLE also drains startup traffic before accepting live packets. |
| `Node records` and `Node download complete` | An on-demand transfer reports the first record, every 25th and a final count and duration. Records can include the receiver and previously known nodes. This count can differ from the unique node count in the table. |

**Reading a Wi-Fi timeout.** If the receiver sends configuration and the frame count then stops increasing, check the last frame age and completion status. A final `moduleConfig section: empty` line alone does not establish a fault. A snapshot with `completion=matched` and **Connected** can show one more frame than SDK returns because the SDK can signal readiness before its final handler returns. Check **Monitor** for actual live traffic.

**When reporting a problem**, include the version and revision from the window title, operating system, connection type, Fast connection setting and whether you used Refresh, Connect or Download node database. Copy from the start of that action through completion or failure. Redact private device names, network addresses and node IDs before sharing publicly. Chat content, channel keys and position CSVs are unnecessary for connection troubleshooting.

### Wi-Fi (LAN)

- **Prepare the receiver.** Use Wi-Fi-capable hardware and firmware supporting the native Meshtastic TCP API. In the Meshtastic client, open [Network configuration](https://meshtastic.org/docs/configuration/radio/network/), enter the SSID and password, enable Wi-Fi and save. Allow the radio to restart and join the network. Many ESP32 boards require 2.4 GHz. Enabling Wi-Fi disables Bluetooth on the receiver. Keep a USB data cable available for configuration.
- **Read the Connect log.** After TCP connects, look for configuration section names, channel slots and node records. While setup waits, every ten seconds **Frames** counts complete frames passed to the SDK and **SDK returned** counts handler calls that returned normally. An unchanged frame count and increasing **last** age mean no new complete frame reached that handler. A persistent gap between the counts can indicate a blocked or failed handler. **Completion** shows whether the expected configuration ID arrived. A node count alone cannot identify the stalled step. Keep the final summary and timeout line for troubleshooting. Redact device names and addresses before sharing publicly.
- **Read the refresh log.** In **Radio → Connection diagnostics**, look for `[Wi-Fi refresh +…s]`. Zero announcements means no Meshtastic advertisements were heard during the five-second window. If announcements arrive but the list stays empty, look for a resolution timeout, missing TCP port, unusable IPv4 address or withdrawal. Repeated updates can refer to one endpoint. An advertised address does not prove a TCP connection or successful Meshtastic synchronisation. Click **Connect** separately and compare the setup messages. The log includes local device names and addresses.
- **Discover receivers.** On the same local network, click **Refresh** to browse Meshtastic announcements (mDNS). The dropdown shows short name and node ID when advertised, plus IPv4 address and TCP port. Select one to fill the connection fields. Refresh leaves saved or typed addresses intact and never connects automatically. These are LAN receivers, not trackers heard over LoRa.
- **Find its address.** Check the receiver’s Wi-Fi screen first. The exact screen varies by board and firmware. If the address is blank or `0.0.0.0`, wait for the router to assign one. If necessary, look up the receiver in the router’s DHCP client list. The address can change after a restart. An optional DHCP reservation keeps it stable.
- **Enter the host.** The computer can use Ethernet or Wi-Fi on the same reachable LAN. Enter a private IPv4 address such as `192.168.1.42` (example only) or a local name resolving to a private or link-local IPv4 address. Leave out `http://`, paths and the port. The mesh ID, Bluetooth address and router gateway are different identifiers.
- **Choose the port.** Use **TCP 4403** unless your receiver service uses another port. The app remembers the host and port locally when you connect. It never needs the Wi-Fi password. Use one consistent name or address for each receiver.
- **Keep access local.** Use a trusted network. The native API uses plain TCP. Do not forward the port to the internet. Guest network isolation can prevent two devices on the same Wi-Fi from communicating.

### USB serial

Connect the receiver with a data cable. Choose **USB serial** and click **Refresh**. Select the Windows COM port or macOS serial device. If unsure, compare the list with the receiver unplugged and plugged in. Click **Connect**. A charging-only cable can power the radio without creating a port.

### Bluetooth LE

Enable Bluetooth on the computer and make sure the receiver is advertising over BLE. If Wi-Fi was enabled, disable it and restore BLE on the receiver first. Disconnect competing phone or web clients. Choose **Bluetooth LE**, allow discovery to finish, select the receiver and click **Connect**. Accept any system permission or pairing prompt. macOS may show a UUID. Fast connection still includes BLE discovery and pairing. A manual or full directory download can take a minute or more.

### Sessions and health

The **Receiver sessions** table has one row per receiver. Hover over a clipped value to read it in full.

| Column | Meaning |
| --- | --- |
| Receiver short name | Radio short name, falling back to the node ID or a dash until known. |
| Communication | USB serial, Bluetooth LE or Wi-Fi. |
| Interface | Serial port, Bluetooth address or UUID, or LAN host and TCP port. |
| Connection | Setup progress or connection state. Wait for **Connected** before using the receiver. |
| Application | Active Log and Monitor subscriptions and the sessions used by Messages and Telemetry, even if its tab is hidden. Idle means no current users. |
| Nodes | Number of known nodes, including offline ones. |
| Last RX | Time since any packet arrived. A dash means the session is not ready. |

- Select a row to target **Disconnect selected**. You can also cancel a connecting session.
- **No packets yet** means the ready session has not delivered a packet. **Last RX** shows seconds since any packet, even when Monitor and Log are stopped. **Quiet** appears after 60 seconds of silence. It does not prove a disconnection or tell you when a particular tracker last reported.
- Monitor and Log can share one receiver and stop independently. They can also use different receivers at the same time, including different connection types.
- Stop Monitor and Log if they are using the receiver you want to disconnect. Messages and Telemetry can stay open. Wait for pending sends before disconnecting. Select its row and click **Disconnect selected**. The row disappears after cleanup. Closing the window requests a clean stop and waits for CSV finalisation. Allow shutdown to complete before unplugging the receiver.
- On restart the app restores transport, endpoint and recording duration. It runs discovery for the saved transport. With Wi-Fi selected, it keeps the saved host and port while refreshing the dropdown once. Missing saved devices require a new selection. You must still connect and start recording yourself.

### Using multiple receivers

1. On **Radio**, connect the first receiver over Wi-Fi and wait for **Connected**.
2. Switch the connection selector to **USB serial**, choose the port for a different radio and click **Connect**. The first session stays open. Bluetooth LE and multiple radios on the same connection type also work with distinct node IDs.
3. In **Monitor**, select the Wi-Fi session and start monitoring. In **Log**, select the USB session and choose trackers before starting. **Telemetry** can use either receiver independently. Each tab uses one receiver at a time. Log records only from its chosen receiver.
4. To release just the Wi-Fi radio, stop Monitor, select that session on Radio and click **Disconnect selected**. Log stays on USB. If one link fails, its consumers do not switch to another radio automatically.

**Duplicate receiver** means the reported local node ID is already in use. Reuse the existing session or stop its consumers and wait for disconnection before changing interfaces. A second endpoint can briefly open before the ID is known. Avoid opening a second path to a radio during recording because some devices reset on USB open or replace a TCP client. Two radios reporting the same ID cannot be used together. This check applies within one app instance.

Selecting a row in **Radio** targets **Disconnect selected**. To change the radio supplying data, use **Connected receiver** in the relevant tab. Stop a running Monitor or Log before switching that tab. On restart, reconnect each radio individually.

## Monitor

In **Sender**, bold means the connected receiver heard at least one packet from that ID since the session became ready. This includes identifiable encrypted traffic and packets heard before starting Monitor. Changing filters or clearing the console leaves these highlights intact. Reconnect to start a new activity window.

Choose **Connected receiver** and click **Start monitor**. Leave **All nodes** selected to see all senders. Search by short name or enter a full ID such as `!1234abcd` and press Enter. IDs disambiguate identical names.

| Message filter | What it shows |
| --- | --- |
| All messages | All packet types exposed by the receiver, including readable text where decoded |
| Text message | Ordinary and compressed text packets. Message content appears only when decoded. |
| Node info | Node identity announcements |
| Routing | Routing responses, including acknowledgements and errors when exposed |
| Waypoint | Shared map waypoints |
| Traceroute | Route discovery traffic |
| Other | Missing, unknown or unrecognised application ports |
| Additional types below the separator | Individual application types from the installed Meshtastic library. Some show only metadata. |
| Telemetry | Available sensor or device measurements |
| Position | Decoded position reports, including repeated coordinates |
| Encrypted | Packets explicitly marked encrypted, with metadata only |

Sender and type filters apply together to retained and incoming lines. **All nodes** resets only the sender. Lines use local time. Monitor keeps a bounded in-memory history of up to 2,000 rows. The dropped count concerns display events and cannot establish radio packet loss. Monitor filters never control CSV recording.

**Clear Diagnostic Console** clears visible history in the current tab. In Monitor, filtered-out rows remain available. Clearing leaves incoming events, counts and recording alone. **Stop monitor** releases only this subscription. Starting Monitor again resets its filters and history.

## Messages

1. Connect on **Radio** using USB, Bluetooth LE or Wi-Fi. In **Messages**, check **Connected receiver**. You can use the same session as Monitor and Log or a different one. No Monitor start is needed.
2. Choose **Channel**. The list comes from the handheld at connection time. Slot numbers distinguish duplicate names. Unnamed channels show Primary or Secondary. If the list is empty or settings changed, check the handheld and reconnect.
3. Type a single line of up to 200 UTF-8 bytes and press **Enter** or **Send**. Check the destination first. This is a group broadcast and may be public. The app never sends your position with a text.
4. The console shows local time, sender short name when known, node ID and text. **[submitted]** means the Meshtastic software accepted the request. It does not confirm radio transmission or delivery. Ask for a reply.

**Not sent** means the request was rejected before queueing. Check access, the selected channel and the message length. **Transmission unconfirmed** means the link dropped, a write returned an error or the 15-second submission deadline passed without confirmation. The message could still arrive. Check with the recipient before sending again. There is no automatic retry. You can switch receivers after the timeout. If the original radio is still busy, wait for the call to finish or reconnect it. Receiving and logging can continue. Before disconnecting, stop Monitor and Log on that radio and let CSV files finish saving.

The selected receiver listens to all enabled channels while connected. Switch channels to read their separate histories and resume drafts. Direct messages and encrypted packets without readable text are excluded. **Clear Diagnostic Console** clears only the displayed channel. Each channel keeps up to 500 lines in memory. Changing receiver, disconnecting or closing the app clears this history and drafts. A dropped display packet may be any packet type. This console never writes a CSV.

## Log

In **Tracker**, bold means the receiver heard a position packet from that node during this connection. The packet may lack a valid GPS fix. You can still select a quiet tracker or type its ID before its first report. Bold does not select a tracker or start recording.

1. Choose **Connected receiver**. Check any restored tracker IDs. Selections belong to the receiver’s node ID. A saved tracker missing from the current directory can still be entered by ID. Verify it before recording.
2. Choose Tiffany by name or enter her full ID. Click **Add** and then **Start** on her row. For a quick start with an empty list, select a tracker and click **Start all**.
3. When Berry appears, select her in **Tracker**, click **Add** and then **Start** beside Berry. This starts a new CSV at that moment. Tiffany keeps her original file, elapsed time, sequence and map track. A position seen before Berry starts is not backfilled.
4. Use **Duration for new logs** to set 1 to 525,600 minutes (default 20) or **Run until stopped**. Change this before starting another row to mix timed and manual recordings. Each row has its own countdown or elapsed time. Keep the computer awake.
5. Click **Stop** on one row to close only its file. After it finishes, **Start** creates a fresh CSV, resets that row’s counters and replaces its previous map track. **Remove** forgets an idle row without deleting its files.
6. **Start all** starts idle rows and includes a pending selection in the picker. It skips running and closing rows. **Stop all** finishes every active recording. The receiver remains connected. Wait for all files to close before switching receivers.

The console shows all incoming positions once while any log runs. Recording trackers appear in green. **Selected packets** counts all packet types for the listed rows during their respective runs. **Unique positions saved** counts accepted CSV rows. Totals include each listed tracker’s latest run, even after it stops. Display drops affect the console only. File writing uses separate queues.

**Review recording** opens the latest file for each tracker in the current group, or the last group if all have stopped. During capture it opens a snapshot. Click again to refresh. When starting from idle the map and console reset. Older files remain available through **Open CSV…**.

### Find and protect recordings

**Open Data Folder** opens the current directory in Explorer or Finder. It creates the directory if needed. Each tracker gets its own CSV, with its own local start timestamp, optional short name and node ID. For example, `2026-01-01_10-00-00-123456_DOG1_!1234abcd_rawData.csv` is a simulated filename.

| Location relative to the repository | Contents |
| --- | --- |
| `apps/desktop/position_logger/data/` | Current automatic recordings |
| `tools/Position App/position_logger/data/` | Previous desktop recordings, left in place |
| `tools/position_logger/data/` | Older recordings, left in place |

All three folders are ignored by Git. Protect CSVs and screenshots because they can reveal locations and identifiers. Keep credentials and full configuration dumps private.

A new packet ID counts even at identical coordinates. Repeated IDs from the same sender, missing or unusable IDs, MQTT arrivals and unselected senders do not create rows. Capture uses the host callback time from the start up to, but excluding, the stop instant or deadline. A receiver failure can lose packets still inside the failed device or process.

## Maps and distance

Log shows the live map when coordinates become available. Review maps a CSV automatically. Drag to pan, use the wheel or **+ / −** to zoom, and drag panel dividers to resize. Click dots for coordinates and reception numbers. Several reports at one location can share a dot.

| Control | How to use it |
| --- | --- |
| Labels | Hide numbers to inspect crowded points. The dots remain. |
| Track | Connect consecutive valid positions in reception order. Missing coordinates break the line. Each tracker stays separate. Straight segments only approximate the route. |
| Get receiver position | During Log, place the red pin using the receiver’s latest cached coordinates. Click again to update. No valid location means no new pin. |
| Right-click | Place or move a manual receiver pin in Log or Review. This does not change the radio configuration or CSV. |
| Distance | Right-click to place a receiver. Review shows the distance automatically to the selection, or the latest valid point if nothing is selected. Untick to hide it. In Log, tick to measure to each tracker’s latest valid point. Distances use metres below 1 km and kilometres otherwise. |
| Hybrid | Switch from street tiles to satellite imagery with labels. **Change key…** replaces the imagery key. |

Street maps need no API key. For Hybrid, create a browser key in [MapTiler Cloud](https://cloud.maptiler.com/account/keys/), tick **Hybrid** and paste the key when prompted. Cancel to stay on Street. The app uses Windows Credential Manager or macOS Keychain when available. See [imagery settings](position_viewer/README.md#hybrid-checkbox) for storage issues and environment configuration.

Map backgrounds need internet access even when the receiver is on a local network. Tile requests reveal the viewed area to the provider. A missing background does not prevent CSV recording or table review.

## Map

1. Open **Map** between Log and Telemetry for a world view, even before connecting a receiver. Connect one or more receivers in **Radio** over USB, Bluetooth LE or Wi-Fi. The first live fix centres the map automatically. No sender selection, Monitor or recording is needed.
2. Wait for a valid live position. Each node gets one dot and one row on the right. **Last received (local)** is the computer's receipt time, independent of GPS fix time. The latest arrival across all receivers wins. A stationary report updates the time. A move replaces the old point.
3. Click a row to centre the map. Hover over the name in the table for the node ID. If the short name is unknown the ID appears instead. You can use **Download node database** in Radio to fill in names. Different nodes with the same name remain separate, though dots at the same coordinates overlap.
4. If the map failed to load or tiles are blank, restore internet access and click **Reload map** beside **Fit all**. It works before the first fix and fits any known positions without waiting for another packet. Receiver connections and recordings continue.
5. **Fit all** frames all known nodes. The view also fits when a new sender appears. Movement preserves your zoom. **Labels** hides or shows names. **Hybrid** uses the same MapTiler key as the other maps. Internet access is needed for the map. The table works without it.

**Check the time before relying on a dot.** Invalid fixes and cached directory entries do not refresh it. Last-known points remain after disconnect until you close the app. Map creates no recordings. Use Log to save a track.

## Telemetry

Use **Telemetry**, immediately before **Review**, to compare the connected receiver with several nodes. The display refreshes once per second from the latest reports, so values can stay unchanged while their ages increase. Monitor and Log can be running or stopped. No radio settings change and no telemetry file is created.

1. Connect over USB, Bluetooth LE or Wi-Fi on **Radio**. Open **Telemetry** and check **Connected receiver**. Choose the desired session if several are available. Its own measurements stay at the top even with no watched nodes.
2. Open **Nodes to watch**, type a short name and select the full ID, then click **Add**. All known remote nodes appear. **Bold** means the receiver heard telemetry from that node during this connection. It does not guarantee the node is still online. You can add a non-bold node or enter an unlisted eight-digit hexadecimal ID with or without `!`. Duplicate names are distinguished by node ID.
3. Click **Add all** beside **Add** to add only the bold nodes, even when a search narrows the suggestions. This keeps your current list and skips duplicates, the pinned receiver, cached-only entries and nodes heard only through position packets. Sensor telemetry counts even without a battery reading. Monitor filters have no effect.
4. Click **Add all** again to include later arrivals. Reconnecting starts a fresh sender history. The watch list stays in memory, so a previously watched node can still appear while waiting for new data.
5. Click a row and **Remove selected** to stop watching it. Selections stay in memory while the app runs and are independent of Log and Monitor. Changing receivers keeps your watch list but replaces all readings with those from the chosen session. Disconnecting clears the display.

| Field | Meaning |
| --- | --- |
| Battery / power | A filled battery shows the reported percentage (0–100%). A lightning bolt means external power was reported instead of a percentage (Meshtastic value above 100). A percentage alone cannot confirm a cable is unplugged. A question mark means no reading. Hover for text. |
| Battery received | Local receipt time and age of the battery report, independent of GPS. **Cached** means receipt time is unknown for a directory value. |
| GPS position | Latitude, longitude and altitude in metres above mean sea level (MSL). A dash means altitude is unavailable, including for a 2D fix. **Waiting** means no report yet. **No fix** keeps any earlier point marked last known. |
| ↳ Last received | Local time and age of the last valid position report. Repeated coordinates refresh the age. Cached points have no known receipt time. |
| ↳ Last fix | GPS timestamp supplied with that point, shown in local time. **Unavailable** means the device did not supply a usable fix time. |

**Which time should I use?** Last received tells you when the computer received the valid position. Last fix tells you when the tracker says it obtained the point. A recent packet can carry an older fix. The Radio tab’s Last RX can refer to any sender or packet type. A battery update alone leaves both position times unchanged.

A quiet node can retain old readings. Check the ages before relying on them. If a field remains empty, check the selected radio and node ID, then use Monitor to see whether the receiver supplies decoded position or device telemetry. This tab never requests a transmission.

### Why the receiver sends extra telemetry

Connecting a client can make the receiver’s own reports appear more often. For example, [Meshtastic firmware 2.7.26](https://github.com/meshtastic/firmware/blob/v2.7.26.54e0d8d/src/modules/Telemetry/DeviceTelemetry.cpp#L34-L46) can send device metrics directly to a connected client between mesh broadcasts. Its [local intervals](https://github.com/meshtastic/firmware/blob/v2.7.26.54e0d8d/src/modules/Telemetry/DeviceTelemetry.h#L51-L52) are one minute for device metrics and 15 minutes for local statistics. Actual delivery depends on firmware, mesh broadcasts and queue availability. Client-only reports use no LoRa airtime.

To check the source, start **Monitor** on the same receiver, choose **Telemetry** and compare the sender ID with the pinned receiver ID in the Telemetry tab. Select the tracker’s ID to isolate its reports. A receiver report can reset **Last RX** while the tracker’s position keeps ageing.

Three things happen at different times:

- **Connection** loads the radio’s directory. A cached battery level or position can appear immediately with unknown receipt time.
- **Packet arrival** updates the relevant live readings. A local statistics report can appear in Monitor without changing battery or GPS values.
- **Screen refresh** reads those values once per second. It sends no telemetry requests to the receiver or trackers.

## Review

Click **Open CSV…** and select one tracker file. No radio is required. Review reads a snapshot and leaves the file unchanged. Open another file to inspect a different tracker. The graph, map and table share reception numbers.

- Click a dot on the gap chart to see where the interval ended. For example, dot 12 represents the time from reception 11 to 12. It selects row 12, highlights its map point and updates the receiver distance if available. A missing position still lets you inspect the row.
- Click a map dot to select its row and scroll it into view. For repeated coordinates, the most recent reception there is selected first. Click a numbered button in the popup for another reception. Click empty map space to clear the selection and measure to the latest valid point. A selected row without coordinates hides the distance line.
- Select a row or use the arrow keys to highlight its location and gap in orange. Missing values have no corresponding highlight. The first row has no preceding gap.
- **Timing** uses `gap_s`, measured on the host’s monotonic clock. The graph shows consecutive intervals and the histogram counts gaps by range. Compare the median, mean, extremes and standard deviation with the tracker’s configured broadcast interval. A long gap alone cannot prove a missed transmission. Check for computer sleep or queued arrivals.
- **Position** uses the mean latitude and longitude and the RMS radius around that centre. For a stationary tracker, a smaller spread means better repeatability. To measure absolute accuracy compare with an independently known location. Movement also increases spread.
- **Raw data** includes host callback time in UTC, sender, packet ID, coordinates, altitude, satellite and precision fields, RSSI and SNR when supplied. `receiver_rx_utc` is the radio’s reported receive time when available. It depends on the radio clock. `NA` means missing. Review requires `received_utc` and `gap_s` and accepts older files without the receiver timestamp.

## Troubleshooting

| Symptom | Next step |
| --- | --- |
| Telemetry tab missing | Launch `apps/desktop/mesh_toolkit.py`. The Telemetry filter in Monitor only selects packet types. |
| Wi-Fi option missing | Check the title for version 1.1.0 or later and launch the combined app from the intended checkout. |
| Only one node after connecting | With Fast connection enabled this is expected. Wait for live traffic or [download the node database](#fast-connection-and-node-downloads). |
| Download button unavailable | Select a connected receiver row in Radio. Wait for an existing download to finish. Stop Monitor and Log on that receiver and let pending messages finish before requesting a download. |
| Download stalls or disconnects | Reconnect with Fast connection checked. Keep the [diagnostic lines](#connection-diagnostics) showing the last count and error. The receiver can still be used with live reports if setup succeeds. |
| No Wi-Fi radios found | Reinstall the app requirements for `zeroconf`, allow local network access and try Refresh again. Some firmware, hotspots and routers do not support or pass mDNS. Try the displayed IP directly. |
| Wi-Fi connection refused or times out | Recheck the radio’s IP screen, port, local network permissions, client isolation and other connected clients. Try the numeric address instead of a name. |
| Last RX is recent but the tracker looks stale | [Check which node sent the telemetry](#why-the-receiver-sends-extra-telemetry). Compare the same receiver and sender ID across tabs. |
| Duplicate receiver | Reuse the existing session or wait for it to disconnect. [Check both receiver IDs](#using-multiple-receivers) before connecting again. |
| Connected but no saved positions | Start Monitor with All nodes and Position. Check the sender ID, shared channel, tracker broadcast settings and the Log selection. Encrypted traffic alone cannot provide decoded coordinates. |
| Review is missing recent rows | Review opens a snapshot. Click **Review recording** in Log again or reopen the CSV. |
| CSV rows but no dots | Check the latitude and longitude columns. A position message can arrive without a valid fix. |
| Recording interrupted | Wait for cleanup, inspect the last saved rows, reconnect manually and start a fresh recording. A silent TCP failure can take time to detect. |
| Disconnect blocked | Stop Monitor and Log for that receiver, then select its row again. |

For more detail see [Radio](ui/README.md), [Monitor](radio_monitor/README.md), [Log and CLI](position_logger/README.md) and [Review](position_viewer/README.md).
