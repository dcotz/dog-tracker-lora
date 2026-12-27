# Dog Tracking web dashboard · 0.1.0

Use the [server setup](../../backend/tracking_service/README.md) to start the dashboard. Open the printed address in a browser. Do not open index.html directly. Every browser uses the same home receiver and shared register.

## Tracking

Under **Home receiver**, choose Wi-Fi, USB serial or Bluetooth LE. Press **Refresh** to scan from the computer running the service, choose SARN or another device and press **Connect**. Wi-Fi also accepts a manual LAN address and TCP port (normally 4403). Check for **Radio connected**. If the device is unavailable the server retries until you change it or disconnect.

Switching affects everyone and clears session chat. Profiles and their latest readings remain. The server remembers the selected endpoint across restarts without receiver flags. **Disconnect** stops retries and forgets the endpoint. To verify, switch between two radios while watching a second browser, check the channel list changes, restart without flags and finally disconnect.

Select **Tracking**, enter a display name, the Meshtastic ID (exclamation mark and eight hexadecimal digits), Dog, Person or Base station and a colour. Save. The node does not need to be online. Edit changes its name, category or colour while retaining readings. Remove deletes that profile and its latest reports for everyone. To change an ID register the correct one separately. Concurrent edits use the last saved values.

## Map

Each registered node with a valid position gets one coloured marker. A new accepted point replaces it. Choose a row to centre on a tracker or **Fit all** to frame the group. The first fix centres automatically. Subsequent reports preserve your zoom. Unheard nodes remain listed. Dimmed markers have stale or undated reports. There is no trail or compass.

[Leaflet 1.9.4](leaflet/LICENSE) is bundled locally with its CSS and JavaScript. Standard tiles come from [OpenStreetMap](https://operations.osmfoundation.org/policies/tiles/) with attribution. This small personal dashboard requires no map key. Tile requests reveal the viewed area and browser IP to the provider. Without internet, tiles may be blank while local markers, coordinates and other tabs still work. Do not bulk download tiles.

## Status

The header distinguishes the browser losing its server from the server losing its radio. Cached positions are still visible. Check the last packet age too. A connected, quiet receiver may hear no traffic. Each row shows independent information.

- GPS fix uses the GPS solution timestamp. Report uses that or the position packet time. Radio RX uses the receiving radio's clock. Server shows when the SDK delivered it. Unknown means the timestamp is absent or unusable. Unsynchronised clocks can affect ordering.
- A report is stale at 3 minutes for positions or 15 minutes for battery using the older available report and radio time. Neither timestamp means age unknown. Server import alone never establishes freshness. These are display thresholds, independent of transmission settings.
- Invalid coordinates, the zero pair, explicit no-fix, future clocks beyond 30 seconds, duplicate latest IDs and older comparable reports cannot displace good data. Without comparable timestamps, dating is limited. Two entirely undated reports use arrival order. Missing altitude stays unknown. External power above 100 is not a percentage. Other telemetry cannot refresh battery age. RSSI and SNR belong to each accepted packet.
- Only decoded non-MQTT radio reports update readings. Registration filters positions and battery, not channel chat.

## Messages

Choose an enabled channel, confirm its name and type up to 200 UTF-8 bytes. **Send** broadcasts to the channel from the home receiver. Submitted means local SDK submission only. Verify reception on a second radio. If uncertain, check before resending. No automatic retransmission by the dashboard. Incoming channel text uses profile names or known short names and IDs. No direct messages. Up to 100 entries across channels are held in memory and cleared on a new receiver session or server restart.

## Field check

1. Launch with SARN over Wi-Fi. Open the same server on a computer and phone using the LAN instructions. Register Berry and Tiffany, then edit a colour on the other device.
2. Compare two successive reports with Status. Confirm one moving marker per ID, independent battery updates and honest missing fields. Close all browsers for one update and reopen.
3. On a suitable private channel exchange a harmless test with a second radio. Confirm both browsers see it and verify actual reception separately.
4. Interrupt the receiver link. Check offline state and disabled sending, then restore and wait for reconnection. Stop and restart the server with the same data folder. Check profiles, last readings and original ages survive. Check USB and BLE separately with only one active client.
5. On a disposable test profile check removal propagates. Avoid deleting a real profile to test this.

For maintainers, [index.html](index.html) contains the four views, [style.css](style.css) handles desktop/mobile layout and [app.js](app.js) renders snapshots and sends commands. No frontend compilation step.
