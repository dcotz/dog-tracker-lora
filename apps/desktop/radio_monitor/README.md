# Monitor tab

[RadioMonitor](radio_monitor.py) is a built-in widget of the combined app. It has no separate launcher. It reads a session supplied by [Radio](../ui/README.md) and can run alongside [Log](../position_logger/README.md).

Bold sender entries indicate any identifiable packet during this connection, including encrypted traffic. Filters and Monitor restarts do not reset this session activity.

To isolate tracker telemetry, select the receiver, start Monitor, then choose the tracker ID and **Telemetry**. The receiver can also deliver its own `deviceMetrics` and `localStats` over the client connection. [Check the sender before interpreting packet intervals](../USER_GUIDE.md#why-the-receiver-sends-extra-telemetry).

Stop Monitor before using **Download node database** on its USB, Bluetooth LE or Wi-Fi session. Wait for the completion line in Radio before restarting Monitor.

## Install and open

Use the [Windows or macOS setup](../README.md#first-launch) to create a Python 3.12 virtual environment. From the repository root with that environment active, install and launch the combined app.

```sh
python -m pip install -r apps/desktop/requirements-py312.txt
python "apps/desktop/mesh_toolkit.py"
```

PySide6 provides the widgets and timer. The receiver uses Meshtastic, PyPubSub and pyserial. Python’s standard library supplies the queue interface, regular expressions and bounded history. The [shared package](../shared/README.md) provides the picker and packet formatter. The combined app also loads the map and plotting dependencies.

## Use

1. On **Radio** choose a USB port, a discovered Bluetooth LE receiver or a [Wi-Fi receiver via Refresh or manual host and TCP port](../ui/README.md#wi-fi-on-a-local-network). Click **Connect** and wait for **Connected**.
2. Open **Monitor**. Check **Connected receiver** and click **Start monitor**. With the same receiver on Log, both tabs use one connection. You can also [monitor a different receiver](../USER_GUIDE.md#using-multiple-receivers), such as a Wi-Fi radio while Log records over USB.
3. Leave **All nodes** selected, choose a short name and ID, or type the complete ID such as `!1234abcd` and press Enter. IDs distinguish senders with identical names.
4. Choose **All messages**, **Text message**, **Telemetry**, **Position**, **Encrypted** or another Meshtastic application type. **Text message** includes ordinary and compressed text. Node info, Routing, Waypoint and Traceroute are listed directly. The remaining SDK types appear alphabetically below the separator. **Other** groups missing and unknown ports. The sender and message filters apply together to history and incoming lines. **All nodes** resets just the sender filter.
5. Click **Stop monitor** to unsubscribe. Starting again clears this tab’s history and filters. Disconnect the receiver on Radio once its consumers have stopped.

## Reading the console

A simulated line might look like this.

```text
10:16:42.123  [Position]  BERY (!1234abcd)  lat=45.0  lon=11.0  id=123
```

The time is local host delivery time. A receiver can buffer packets. Decoded text and location data are private. Encrypted entries are packets the API still marks encrypted. Decoded messages keep their application label. This console has no send button, packet export or default log file.

## Implementation and troubleshooting

- `begin()` requests a new 512-event subscription. The Qt timer drains batches of up to 128 events per tick. The display history retains the latest 2,000 entries.
- `poll()` uses the session directory and [packet_row](../shared/packet_format.py). `matches()` applies the same filters to new arrivals and history. The widget maps the application identifier through FILTER_KEYS, with shared display groups from LABELS and the remaining ports from PortNum.keys(). Displaying a new type does not enable new payload decoding.
- An increasing dropped count indicates display backlog. It measures neither LoRa packet loss nor logger drops. Log has a separate queue and independent duplicate checks.
- If the console is empty, check receiver status and both filters. Only packets delivered by the receiver appear. Cached node names alone produce no packet rows. After link loss reconnect on Radio and start again.

**Clear Diagnostic Console** removes currently matching rows from the display history. Rows hidden by filters remain available. Changing filters cannot bring cleared rows back. Packet and dropped-event counts, the sender list, current filters, pending events and subscriptions all continue unchanged.

The **Telemetry** filter shows telemetry packets in the console. For battery and GPS readings together, open the [Telemetry tab](../USER_GUIDE.md#telemetry). Its watch list and selected receiver are independent of Monitor filters.
