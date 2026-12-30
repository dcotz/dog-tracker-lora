# Dog Tracking web dashboard · 0.2.5

The frontend ships with the backend checkout. Use the same commit for both. No npm install is needed. Use the [server setup](../../backend/tracking_service/README.md) to start the dashboard. Open the printed address in a browser. Do not open index.html directly. Every browser uses the same home receiver and shared register. For a second device use the [trusted LAN setup](../../backend/tracking_service/README.md#trusted-lan-access). The address 127.0.0.1 always points to the device running the browser.

**First use** · Start the service, open the top-right gear, set the receiver password using the terminal code, then connect a radio. Register your trackers and return to Map. Check Status for the age of each reading before relying on a marker. Choose Track only for nodes whose route you want to retain.

## Settings

Open the gear at the top right on desktop or mobile. It contains receiver controls, Hybrid map settings and tracker registration.

### Unlock receiver settings

On first launch, copy the private setup code from the backend terminal. In **Settings → Home receiver**, enter it and choose a unique password (10–256 characters). On later visits enter the password and press **Unlock**. To change it while unlocked, enter both the current and new passwords. **Lock settings** immediately revokes this browser’s access. Access also expires after 15 minutes or a server restart. Locking keeps the receiver and active tracks running. Guests can view the map, measure distances, inspect routes and status, and read channel messages. Unlock to change shared settings, manage profiles, start/stop/clear routes or broadcast. Map view and imagery keys remain browser-local. All launch modes enforce this password for writes.

**Joining at home** · With the guest launcher running, scan the terminal QR for the current IP or bookmark http://dogtracker.local:8000. On Mac, keep the launcher and its Bonjour helper running. Type the full address including `http://` and port `8000`. HTTPS is unsupported. If your device appends a DNS suffix, try http://dogtracker.local.:8000 with the final dot. If your network or browser cannot resolve the name, use the QR. Scan again if the IP changes. For connection or startup errors see [guest access troubleshooting](../../backend/tracking_service/README.md#troubleshooting-guest-access). Some managed devices redirect `.local` lookups. Restart the launcher after a network or IP change. These addresses have separate browser cookies and map keys. A token prompt means the operator selected restricted access. Use only a trusted LAN. HTTP exposes traffic including credentials to network observers.

Forgot your receiver password? On the backend computer, stop the server, run `python -m backend.tracking_service --reset-password` and confirm with **RESET**. Restart and use the new terminal setup code. See [host recovery and custom data folders](../../backend/tracking_service/README.md#reset-a-forgotten-receiver-password). Browser access alone cannot reset it.

### Connect

Under **Home receiver**, choose Wi-Fi, USB serial or Bluetooth LE. Press **Refresh** to scan from the computer running the service, choose SARN or another device and press **Connect**. Wi-Fi also accepts a manual LAN address and TCP port (normally 4403). Check for **Radio connected**. If the device is unavailable the server retries until you change it or disconnect.

Switching affects everyone and clears session chat. Profiles and their latest readings remain. The server remembers the selected endpoint across restarts without receiver flags. **Disconnect** stops retries and forgets the endpoint. To verify, switch between two radios while watching a second browser, check the channel list changes, restart without flags and finally disconnect.

Open **Settings**, enter a display name, the Meshtastic ID (exclamation mark and eight hexadecimal digits), Dog, Person or Base station and a colour. Save. The node does not need to be online. Edit changes its name, category or colour while retaining readings. Remove deletes the profile, its latest reports and its saved route for everyone. To change an ID register the correct one separately. Concurrent edits use the last saved values.

## Map

Use **Hybrid** in the top-right of the map to show satellite imagery with roads and place names. Enter a [MapTiler browser key](https://cloud.maptiler.com/account/keys/) on first use. Check your plan limits and restrict the key to your dashboard origins. The key stays in this browser's local storage and goes directly to MapTiler with tile requests. Use **Settings → Hybrid map** to replace or forget it. **Street** restores the standard map. Switching preserves markers and zoom. MapTiler receives the viewed area and browser IP. Street is the default on reload.

In **Settings → Home receiver**, unlock and connect. Enter a receiver map label (up to 40 characters) and choose an icon colour. Press **Save appearance**. A blank label restores the default name. Each receiver has its own saved colour and label, shared across browsers. Blue is the default.

Choose **Receiver position** in the same section. Use **Hybrid** in the top-right of the small map for satellite imagery, or **Street** to switch back. Both maps share the browser’s MapTiler key. Changing this view keeps the main map, zoom and unsaved point unchanged. Pan and zoom the small map and tap to preview a point in Auto or Manual. Press **Save position settings** to apply the source and point. Incoming readings do not overwrite the draft. The main Map tab has no placement controls.

- **Manual only** keeps the saved point even when GPS reports arrive. Status still shows the onboard reading separately.
- **Auto** uses a recent GPS report and falls back to the saved point for missing, undated or stale reports. Without a saved point it retains the last known GPS marker if available.
- **Onboard GPS only** ignores the saved point, showing the latest GPS report or no marker if unavailable.

These settings affect the dashboard only. They never write the radio’s position or broadcast a manual point.

Each registered node with a valid position gets one coloured marker. A paw identifies a dog, a walking person identifies a hiker and an antenna identifies a base station or the home receiver. The same icons appear in the lists. A new accepted point replaces it. Choose a row to centre on a tracker or **Fit all** to frame the group.

**Measure distance** by selecting two markers or their rows, including the receiver. A dotted line follows their latest displayed positions. The label shows straight-line surface distance in metres below 1 km and kilometres to two decimals from 1 km. Elevation is excluded. “Last known” indicates a stale or undated report. Tap a selected node to deselect it, choose a third to start a new pair, or press **Clear distance**. Selection stays in this browser tab. The first fix centres automatically. Subsequent reports preserve your zoom. Unheard nodes remain listed. Dimmed markers have stale or undated reports. There is no compass.

### Track history

Press **Track** next to a node in Latest positions. Each node starts independently and collects the next accepted position packets, even with no browser open. Tracking starts off. It does not import previous fixes, cached API samples, telemetry or manually placed points. The receiver needs position packets and a source other than Manual only to collect a route. A manually placed marker can be used to measure distance, but moving that marker never records a route point.

- **Stop** freezes that route. The live marker keeps moving. Press **Track** again to begin another segment without drawing a line across the pause.
- **Clear** beside the node erases its saved route for everyone after confirmation. If recording is active, it continues with the next report. Removing the profile also deletes its route.
- **Fit all** includes the saved points. Dots and connecting lines follow the node colour. Fading shows their order, not elapsed time. The measurement tool always uses the latest displayed markers. Lines connect reported points and cannot show the exact path between them.
- **Settings → Track history** sets a shared retention limit of 1–1,000 positions per node (default 100) and toggles fading. Reducing the limit immediately discards excess points, including stopped tracks.

All viewers share saved locations. Only unlocked browsers can change tracks. Get permission before recording someone’s movements. The server saves each recording state and route locally across restarts. No positions are collected while the server is stopped. A line may span a reception gap or restart. Use Stop before a planned break and Track afterwards to separate segments. An unregistered receiver’s track is hidden while another receiver is selected and returns when that ID reconnects.

[Leaflet 1.9.4](leaflet/LICENSE) is bundled locally with its CSS and JavaScript. Standard tiles come from [OpenStreetMap](https://operations.osmfoundation.org/policies/tiles/) with attribution. Street view requires no map key. Tile requests reveal the viewed area and browser IP to the provider. Without internet, tiles may be blank while local markers, coordinates and other tabs still work. Do not bulk download tiles.

## Status

Status shows the configured receiver first and only registered trackers below it. A receiver registered as a tracker appears once. The battery icon shows the percentage inside the fill, a lightning bolt for external power or a question mark for an unknown reading. An empty battery marked 0% is a real reading. **API checked** shows when the service last read the receiver's local Meshtastic API (on connection and every minute). This reads cached values, so it cannot force a new battery sample or GPS fix. A changed cached battery without a report timestamp has unknown age.

The header distinguishes the browser losing its server from the server losing its radio. Cached positions are still visible. Check the last packet age too. A connected, quiet receiver may hear no traffic. Each row shows independent information.

- The marker keeps the last accepted position. Repeating its packet ID or GPS fix time leaves the marker and receipt age unchanged. A new fix at the same coordinates still counts. If GPS time is missing, report time or radio reception can help order packets. Neither proves a fresh GPS fix. A fully undated packet cannot replace a dated position.
- GPS fix uses the GPS solution timestamp. Report uses that or the position packet time. Radio RX uses the receiving radio's clock. Server shows when the service received a packet or sampled the local SDK cache. Unknown means the timestamp is absent or unusable. Unsynchronised clocks can affect ordering.
- A report is stale at 3 minutes for positions or 15 minutes for battery using the older available report and radio time. Neither timestamp means age unknown. Server import alone never establishes freshness. These are display thresholds, independent of transmission settings.
- Invalid coordinates, the zero pair, explicit no-fix, future clocks beyond 30 seconds, duplicate latest IDs and older comparable reports cannot displace good data. Without comparable timestamps, dating is limited. Two entirely undated reports use arrival order. Missing altitude stays unknown. External power above 100 is not a percentage. Other telemetry cannot refresh battery age. RSSI and SNR belong to each accepted packet.
- The live packet filter skips encrypted and MQTT-forwarded reports. The receiver’s local API cache is a separate source. Registration controls saved tracker readings and markers. Channel broadcasts can also come from unregistered nodes.

## Messages

Unlock Settings to write. Choose an enabled channel, confirm its name and type up to 200 UTF-8 bytes. **Send** broadcasts to the channel from the home receiver. Submitted means local SDK submission only. Verify reception on a second radio.

**Not sent** means the request was rejected before queueing. Check access, the selected channel and the message length. **Transmission unconfirmed** means the link dropped, a write returned an error or the 15-second submission deadline passed without confirmation. A lost or incomplete server acknowledgement also leaves the outcome uncertain. The message could still arrive. Check with the recipient before sending again. There is no automatic retry. You can switch receivers after the timeout. If the original radio is still busy, wait for the call to finish or reconnect it. Use **Settings → Home receiver** to change the connection.

Incoming channel text uses profile names or known short names and IDs. No direct messages. Up to 100 entries across channels are held in memory and cleared on a new receiver session or server restart.

## Field check

These are manual checks to run with real equipment. See [verification status](../../tests/README.md) for what has been simulated.

1. Launch with SARN over Wi-Fi. Open the same server on a computer and phone using the LAN instructions. Register Berry and Tiffany, check that the second device is read-only, then unlock it and edit a colour.
2. Compare two successive reports with Status. Confirm one moving marker per ID, independent battery updates and honest missing fields. Close all browsers for one update and reopen.
3. On a suitable private channel exchange a harmless test with a second radio. Confirm both browsers see it and verify actual reception separately.
4. Interrupt the receiver link. Check offline state and disabled sending, then restore and wait for reconnection. Stop and restart the server with the same data folder. Check profiles, last readings and original ages survive. Check USB and BLE separately with only one active client.
5. Set a receiver point, switch through all three sources and restart. Check that a second locked browser cannot switch radios. Compare API check age with GPS and battery ages after a minute.
6. On two disposable profiles, start both tracks and stop one. Check that the other keeps collecting. Select the pair and verify the distance follows the latest markers. Confirm the saved route survives a restart. Clear a test route and verify the other remains. Reducing the history limit affects everyone, so use a separate data folder for destructive checks.
7. With a valid MapTiler key, check Hybrid on both maps. Confirm that switching layers preserves the draft point and zoom. Remove only disposable profiles.

For maintainers, [index.html](index.html) contains the four views, [style.css](style.css) handles desktop/mobile layout and [app.js](app.js) renders snapshots and handles user input. Its native module dependency [feed.js](feed.js) owns same-origin requests, viewer login, the live socket and reconnection. It passes each complete snapshot and its local receipt time to the view. Commands are never retried automatically. Serve both files through the backend. No frontend compilation step.

## Automated dashboard verification

See the [integration instructions](../../tests/README.md#dashboard-integration) for the test environment. Run `python scripts/verification/run_tests.py --web --dashboard` from the repository root after setup. The browser checks close the live socket and verify that the page reconnects and displays a new synthetic position without a reload. Keep the physical acceptance steps separate. Status checks also verify that a recent radio receipt cannot hide a stale GPS fix.
