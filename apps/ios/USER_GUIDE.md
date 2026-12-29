# Dog Tracking for iPhone
**User manual · Version 1.3.1 · Build 41**
iOS 16 or later · Meshtastic handheld receiver · Optional Hiking Mode

Use Dog Tracking to see where each dog was last reported, how long ago the report arrived and how far the selected profile is from you.

> **Before following a marker, check its age.** A marker can remain on the map after the handheld disconnects. **Handheld connected** confirms the link to your receiver. Only a new position report refreshes a dog’s location.

[Quick start](#quick-start) · [Hiking Mode](#hiking-mode) · [Equipment and setup](#equipment-and-setup) · [Handheld connection](#handheld-connection) · [My dogs](#my-dogs) · [People and base stations](#people-and-base-stations) · [Map controls](#map-controls) · [Compass](#compass) · [Offline map](#offline-map) · [Status](#status) · [Messages](#messages) · [Position and age](#position-and-age) · [Field checklist](#field-checklist) · [Troubleshooting](#troubleshooting) · [Privacy and storage](#privacy-and-storage)

## Upgrading to 1.0.0

**Choosing iPhone GPS can now share your location over the mesh.** The old Map and Compass switches are gone. Use **Tracking → Handheld receiver → GPS source** for all tabs, including manual position shares. New handhelds default to Receiver GPS.

Before confirming iPhone GPS, check who can see your radio’s position. A GPS-equipped receiver may reboot and remain without onboard GPS even after the phone disconnects. Tap **Retry** after reboot. The app remembers sharing consent for that receiver and can resume supplying fixes on reconnect.

**Outside Hiking Mode**, locking stops fresh phone updates. The radio may still advertise an older position. Before finishing your walk, switch back to Receiver GPS, reconnect if needed and check for a fresh onboard fix on GPS-equipped hardware. See [GPS source and recovery](#gps-source).

## Hiking Mode

1. Connect your handheld in **Tracking**. Check the receiver name and **GPS source**. Finish any node download or pending send. Choose the source before starting.
2. With **Receiver GPS**, the phone listens for Bluetooth updates while locked. The hike does not run phone GPS in the background. With **iPhone GPS**, allow location while using the app, wait for a fresh fix outdoors and check who can see your radio’s mesh broadcasts.
3. Tap **Start Hiking Mode** at the top of Tracking. Check the timer, source and **Hiking active** or **Hiking degraded** indicator on Map. With iPhone GPS, check the Bluetooth write time and ask a second radio to confirm movement before you pocket the phone. iOS can show a location indicator. Battery use increases.
4. Lock the phone. The app can receive tracker positions, battery reports and channel texts when iOS delivers Bluetooth events. Phone fixes are offered roughly once a minute when fresh location callbacks arrive. Your handheld controls the actual broadcast schedule. Check timestamps after unlocking. Coverage can be interrupted.
5. Tap **Stop Hiking Mode** in Tracking. This ends locked-screen operation. **It does not turn off ordinary foreground sharing.** To stop feeding phone coordinates, select Receiver GPS and follow the reboot and recovery steps under [GPS source](#gps-source). Pending writes and previously supplied positions may still appear on the mesh.

### Hiking health

Look at Map for a quick check. Open **Tracking → Hiking Mode** for the reason and elapsed time. The timer continues while degraded.

| Display | What to do |
|---|---|
| Hiking active | Check the selected GPS source. With iPhone GPS, wait for the first Bluetooth write before relying on the feed. |
| Hiking degraded · Receiver GPS | The handheld has no position, no usable fix time, or its fix is at least 90 seconds old. Check sky view and GPS settings. A fixed station or a device that omits timestamps can stay degraded. |
| Hiking degraded · iPhone GPS | The phone lacks a usable fix under 30 seconds old, or 90 seconds have elapsed since the last successful automatic Bluetooth write (since Start if none). Check the phone fix and the Bluetooth write age separately. |
| Hiking • Reconnecting | Keep the same handheld nearby and powered on. Check the elapsed outage and attempt number. |
| Inactive or disconnected | If recovery has ended, reconnect, verify GPS and start a new hike. |

A degraded hike can recover automatically while connected. A quiet mesh alone does not trigger a warning. The Bluetooth time confirms the handheld acknowledged a write. Ask another radio to confirm the position reached the mesh.

### Is it safe to follow the arrow?

**Hiking active** describes your own GPS and phone feed. A dog’s position can still be old. Before following the arrow, check **Compass** for warnings about **Origin** (your starting point) and **Target** (the selected dog, person or station).

- **Stale GPS fix** means the coordinates were measured at least 90 seconds ago, even if they just arrived.
- **Stale radio report** means the handheld received the packet at least 90 seconds ago.
- **Stale report** means the iPhone received the last usable report at least 90 seconds ago.
- **Fix time unknown** means the coordinates are available but their measurement time cannot be verified.

If several clocks are old, the app shows the first applicable warning in that order. Open **Status** to compare the times. If your origin is stale, wait for a fresh handheld fix. If the target is stale, treat the marker as the last reported location.

### Before you pocket the phone

- **Check the handheld.** Confirm its name and the source in Tracking. With Receiver GPS, check its own fix. With iPhone GPS, verify a changing location on a second radio. The phone’s roughly one-minute update to the handheld and the handheld’s mesh broadcasts run independently.
- **Check the group.** Save the node IDs for your dogs, people and stations. Check their report ages in Status. A directory download is optional and stays manual. Stop the hike first if you need to refresh names.
- **Check the channel.** With a partner, agree on a fallback plan. Enable alerts, start the hike and lock the phone. Ask for an ordinary test text. Tap the alert and verify the channel before replying. Repeat with the phone unlocked and another app visible.
- **Check again after a disconnect.** Check whether Hiking Mode resumed and verify fresh data. If it ended, reconnect and start a new hike.

### Bluetooth recovery

If the link drops or a phone position write fails during a hike, the timer continues. The app waits for the same handheld and makes up to four connection attempts. A single attempt can wait indefinitely for range. Keep Bluetooth enabled. iOS may delay recovery while locked.

The phone keeps requesting location during an iPhone GPS hike while waiting. No phone fixes reach the disconnected handheld. Receiver GPS mode leaves phone GPS off while locked. After reconnection the app checks the handheld identity, firmware and GPS settings before resuming. Check for fresh reports and a new Bluetooth write when using phone GPS. Interrupted messages are never automatically resent.

Tap **Stop Hiking Mode** to cancel recovery. Manual Disconnect or Cancel also ends the hike. If verification fails, attempts run out or iOS terminates the app, check the source and start again manually. Ordinary foreground sharing can still run when connected.

Open **Tracking → Hiking Mode → Connection history** to see the last 80 events, newest first in UTC. Look for a link loss, attempts and a verified resume. A new app session indicates a launch. The log stays on the phone without coordinates, names, node IDs or message content. Use **Clear connection history** to erase it.

### Hiking alerts

In **Tracking → Hiking Mode**, turn on **Hiking alerts** and allow notifications. The switch defaults to off and keeps your previous Hiking message alerts choice. It now also warns after 60 seconds of interruption or sooner if recovery fails. Tap a connection warning to open Tracking. Recovery or Stop cancels a pending warning. Start a hike with either GPS source. Lock the phone and have another hiker send a test text on your agreed channel. No internet connection is needed.

- New incoming channel texts received in the background can show the sender, channel and a preview. Saved profile names and IDs can appear on the lock screen. Tap the alert to open Messages and reply in the matching chat. If disconnected, reconnect to the same handheld. Check the channel before sending.
- Foreground use, setup history, manual fetch, outgoing messages, positions and telemetry stay quiet. Stopping a hike stops new alerts. A delayed radio text can still arrive late.
- In **Settings → Notifications → Dog Tracking**, enable Lock Screen and Sounds. Choose **Show Previews → When Unlocked** to protect private messages and shared coordinates. Notification Centre can retain previews. Clearing all chat history removes the app’s alerts too.
- While Dog Tracking is in the foreground, check **Messages** for unread counts. There is no Home Screen count. Dismissing a banner leaves the chat unread until you open it. Start-up history and manual fetches stay silent.
- If an alert is missing, open **Tracking → Hiking Mode** and check **Last hiking text**. This shows the phone’s local processing time for the latest new incoming channel text during a hike. **Skipped outside background** can mean the app only processed it on unlock. **Accepted by iOS** confirms submission only. Check Notification Centre and your alert settings. For **Failed**, note the error code. The line resets on app restart or clearing chat history.
- Focus, silent mode, haptic settings and scheduled delivery can silence or delay alerts. A lost link, app termination or missed Bluetooth event can prevent them entirely. Always agree on a backup plan.

**If interrupted**, check the link, location access and fix age. Check [Bluetooth recovery](#bluetooth-recovery) before restarting. A terminated app does not restore a hike. Unlock before force-quitting so protected readings can be saved. Switching sources and downloading nodes require stopping first. Never rely on a hike session for emergency delivery.

## Quick start

If the app is already installed and your radios are configured, start here.

1. Turn on the handheld and the dog’s tracker. Take the tracker outdoors with a clear view of the sky.
2. Open **Dog Tracking** and allow Bluetooth. The app opens on **Map**. An empty map is normal before the first report.
3. Tap **Tracking → Scan for receivers**. Choose the radio you carry. Pair if prompted and wait for **Connected**.
4. Under **My dogs**, tap **Add dog**. Enter the dog’s name and pick a colour. Choose a position sender or enter the tracker’s node ID. Tap **Save**.
5. Keep the app visible. Wait for the next valid report. Check the marker on **Map** and the receipt time in **Status**.
6. Under **Tracking → Handheld receiver**, review [GPS source](#gps-source) before changing it. Return to Map to check the marker, source and fix time.

**First successful setup** — You should see your dog’s name, coloured paw marker and report age. With your own position available, you should also see a person symbol and a distance. A second valid report resets the age even if the marker stays still.

## Equipment and setup

| Item | Purpose | What to prepare |
|---|---|---|
| Dog tracker | Sends positions over the Meshtastic mesh | Charge it, enable position reports, note the broadcast interval and record its full node ID. Repeat for each dog. |
| Handheld receiver | Receives tracker reports and passes them to the phone over Bluetooth Low Energy (BLE) | Enable Bluetooth. Check that the handheld can receive and decode the tracker’s position reports. |
| iPhone | Displays the positions and optionally supplies your location and direction | Install the app, enable Bluetooth and start Hiking Mode before locking for a walk. |
| Mac with Xcode 16.2 | Installs this development build | Follow [Open in Xcode](README.md#open-in-xcode-162) and [Sign and run](README.md#sign-and-run). The Mac is unnecessary during a walk. |

**How the radios work together**

```text
Tiffany’s tracker ─┐
                   ├── Meshtastic mesh ──► Handheld ── Bluetooth ──► iPhone
Berry’s tracker ───┘
```

Connect the phone to the handheld. Add each tracker by its **mesh node ID**. The app uses one handheld at a time and can show dogs, people and base stations together.

Use your usual Meshtastic client to configure radios before opening Dog Tracking. Check region, modem preset and compatible channel settings, including channel keys and position sharing. On some ESP32 receivers, enabling Wi-Fi disables Bluetooth. Disconnect other clients from the handheld after setup. Changing GPS source can write the handheld’s GPS mode. Check which channels allow positions and who can see them before enabling iPhone GPS.

### Permissions

- **Bluetooth** is required for new radio reports. If denied, open **Settings → Privacy & Security → Bluetooth** and enable Dog Tracking.
- **Location** is optional. Choose iPhone GPS in Tracking or open Compass, then allow access **While Using the App**. For better precision enable **Precise Location** under **Settings → Privacy & Security → Location Services → Dog Tracking**. You can still see dog reports without granting phone location.
- Apple Maps imagery may need mobile data or Wi-Fi. The Bluetooth link does not require internet access. Download a local map before you leave coverage.

## Handheld connection

The upper-left map badge shows the state of the handheld. Open **Tracking → Handheld receiver** for details.

| Map badge | What it means | What to do |
|---|---|---|
| **Handheld offline** | No active handheld link. A scan may still be running. | Open Tracking to scan, retry or read the error. |
| **Handheld connecting…** | The phone is connecting, pairing or synchronising. | Accept any iOS prompt and wait. Use **Cancel** to stop. |
| **Handheld connected** | The app has completed radio synchronisation. | Verify the handheld’s mesh ID in Tracking, then check each dog’s report age. |

### First connection

1. Tap **Scan for receivers**. The scan lasts up to 15 seconds. **Stop scan** ends it early.
2. Tap a receiver name. The characters after **Connect** identify the Bluetooth device on this iPhone. They are different from the dog’s mesh node ID.
3. During **Pair if prompted…**, enter the PIN displayed or configured on the handheld if iOS asks. The app does not save the PIN.
4. During **Synchronising receiver…** or **Synchronising receiver and node names…**, leave the receiver nearby. A large node directory can take time. A manual link attempt allows 45 seconds, setup and pairing another 45 seconds, and synchronisation up to three minutes.
5. Once connected, check the handheld ID. A successful connection alone does not populate the dog list.

### Fast connection and node downloads

**Fast connection** starts on each app launch, including automatic reconnect. It requests the handheld identity, settings and channels without waiting for the remote node database. Saved profiles still work by node ID. Some names may appear as **Unknown** until the node announces itself or you download the directory.

1. Open **Tracking → Handheld receiver**. Wait for **Connected** and finish any pending message or position share.
2. Tap **Download node database**. Keep the phone nearby and the app open. The record count includes the handheld if reported. Live updates can pause and the app temporarily disables sending. If you need to send immediately, avoid starting a download.
3. Wait for **Download complete**. Check sender names in Messages or **Choose a position sender**. That picker still lists only live position senders. A directory entry cannot add a profile or refresh a saved position. Names last for this connection. The app cannot restore records erased on the handheld.

To load the directory at startup instead, disconnect, switch **Fast connection** off and reconnect. The setting lasts until you change it or relaunch the app. If a download stalls for 30 seconds without a node record or reaches three minutes overall, the app disconnects. Retry in fast mode. If the receiver restarts setup instead of returning just nodes, try full setup.

### Next time and changing receivers

On a fresh launch, the app tries the last successfully synchronised handheld once when Bluetooth becomes available. It allows up to 15 seconds to establish that link. Pairing and synchronisation may still take longer.

- **Retry** attempts the saved Bluetooth identifier again.
- **Cancel** ends a connection attempt. **Disconnect** ends an established session. Both preserve the saved choice.
- To switch radios, cancel or disconnect, scan and select another handheld. Only a successful sync replaces the previous choice.
- Outside Hiking Mode after link loss, use **Retry** or scan manually. Switching tabs or returning from the background does not trigger a new attempt.

### Reset receivers

If both handhelds show the same name after a rename, first check the eight characters beside **Connect**. These identify the Bluetooth device on this iPhone. The app remembers only the last successfully synced handheld.

1. Open **Tracking → Handheld receiver → Reset receivers…**. Choose **Cancel** to keep everything as it is, or **Reset receivers** to disconnect, stop scanning and clear the saved receiver and scan results.
2. Tap **Scan for receivers**. If both still show the same name, power on just the intended handheld and scan again. iOS may retain a Bluetooth name independently of the app.
3. Connect and compare **Bluetooth ID** with the scan result. After sync, check the handheld’s Meshtastic node ID. The app uses the handheld’s Meshtastic short name when supplied. This can differ from the Bluetooth name.
4. The next successful sync saves the receiver for future launches. To leave automatic reconnect off, stop after resetting.

Reset keeps all profiles, their last saved positions, downloaded map and iOS Bluetooth pairings. It does not rename or reconfigure either radio.

## My dogs

Go to **Tracking → My dogs**. Each profile links a local dog name and display colour to one unique tracker ID.

| Field | Example | Meaning |
|---|---|---|
| Dog name | Tiffany | Your name for the dog. It can differ from the radio name. |
| Meshtastic short name | TIFF | A label supplied by the mesh. Names may be duplicated or shown as **Unknown**. |
| Meshtastic node ID | `!1234abcd` | Eight hexadecimal digits, with an optional leading `!`. Use the tracker’s ID. |
| Display colour | Purple | Colour of the paw in Tracking and the circle behind the white paw on Map. |

*The examples are illustrative. Use the identifiers on your own radios.*

### Add a dog

Tap **Add dog**. Enter a name, choose a display colour and supply the ID in either of these ways.

- **Choose a position sender** lists senders heard since the current connection finished synchronising. A row such as `TIFF - !1234abcd` fills the ID field. Check the full ID before saving. The menu can update while the form is open.
- **Type the ID** if you already know it. You can create the profile before connecting. Hexadecimal digits are 0–9 and A–F. Preserve leading zeros.

Tap **Save** and wait for the next valid position. The report that made a sender appear in the menu may have arrived before its profile existed. **Cancel** discards your draft.

### Select, edit or remove a dog

Tap a saved row to select it. A checkmark identifies the dog used for the distance line on Map. Other saved dogs continue to update. For example, with Tiffany selected, a new report from Berry updates Berry’s marker without moving Tiffany’s line.

Tap **Edit** to change a profile. Saving selects that dog. A new name or colour preserves its position. **Changing the node ID clears the old position** so it cannot be attributed to another tracker. To remove a dog, tap **Delete profile** and confirm **Delete**. This removes its saved position from the phone and leaves the radio unchanged.

## People and base stations

In **Tracking**, scroll below **My dogs**. Ask companions before saving their shared locations.

1. Choose **People → Add person** for a hiking companion or **Base stations → Add base station** for a fixed radio.
2. Enter a local name and choose a colour. Use **Choose a position sender** or enter the full mesh node ID. Each ID can appear only once across all sections. Your connected handheld already has its own marker.
3. Tap **Save**. Check **Status** for the new row. Wait for the next valid position, then tap **Fit map**. A walker marks a person and an antenna marks a station. A paw marks a dog. Each symbol appears in white inside the profile’s coloured circle. Your own marker has no text label.
4. Tap a dog, walker or antenna icon on Map or any saved row in Tracking to move the distance line to that profile. All other markers keep updating. Use **Edit** to rename or remove a profile.

A station without GPS can appear if its radio broadcasts a configured fixed position. A node that only relays messages can remain in Status without a map marker. Meshtastic handles relaying according to the radios’ settings. Adding a profile neither enables forwarding nor confirms which nodes carried a packet.

## Map controls

Map opens first and restores the last saved positions before the handheld connects. A profile without a valid position has no marker yet. Drag to pan and pinch to zoom. Tap a coloured icon to select that profile without changing zoom. The dotted line and distance follow your selection when your own position is available. If icons overlap, zoom in or select the exact row in Tracking.

### Two buttons on the right

| Button | Symbol | Tap to |
|---|---|---|
| Top · Map style | Map or globe | Switch between **Standard** streets and **Hybrid** satellite imagery with road and place labels. No API key is required. |
| Bottom · Fit map | Viewfinder | Frame all visible markers and your position. The button is dimmed when there are no points to frame. |

Choose the source in **Tracking → Handheld receiver**. Map and Compass display that choice. The map style starts on Standard unless a saved offline area is enabled.

### What the symbols mean

| Symbol | How to read it |
|---|---|
| Paw in a coloured circle | A dog’s latest valid reported location. The label shows its name, age and any position warning. |
| Walker in a coloured circle | A tracked person’s last reported position. |
| Antenna in a coloured circle | A base station’s last reported position. |
| Person in a dark circle | Your position from the selected source. VoiceOver identifies the source. The marker disappears if the selected source is unavailable. |
| Thin dotted line | Straight-line separation between your position and the selected profile. It can use an old reading. It gives no information about paths, obstacles or safe crossings. |
| Distance label | Rounded metres below 1 km, such as **345 m**. From 1 km, kilometres with two decimal places, such as **1.25 km**. The label moves aside when markers are close. |
| Translucent blue cone | The direction the top of the iPhone screen faces. The cone can turn while you stand still. It appears only in iPhone mode with a position and usable compass heading. |

### GPS source

Connect a handheld, then go to **Tracking → Handheld receiver → GPS source**. This one choice applies to Map, Compass, Status and deliberate position shares. Each handheld starts with Receiver GPS. The app remembers iPhone sharing for that Bluetooth device and mesh ID. Switching requires firmware **2.7.26.54e0d8d**, readable settings and fixed position off.

**Before choosing iPhone GPS**, check location permission and your radio’s position channels, precision and broadcast interval. The handheld can distribute your location to others. A reboot can interrupt chat. Do not change position settings with another client during this operation.

1. Select **iPhone GPS** and confirm. If onboard GPS is enabled, the app requests a persistent disable. Wait for reboot and tap **Retry**. The app checks the reported mode before feeding the handheld. If the radio reports no GPS or GPS already off, the app skips the configuration write.
2. Keep the phone unlocked and the app active. Allow Precise Location. A fresh fix is offered within about five seconds and then about once a minute across tabs. Start Hiking Mode before locking if you need the phone feed to continue. Sharing resumes when active and connected, including a later reconnect. A Bluetooth write time confirms only the transfer to the handheld. Check another node for actual broadcasts.
3. Select **Receiver GPS** and confirm to stop phone updates. If this app disabled GPS, wait for reboot, tap **Retry** and allow time for a new outdoor fix. After switching back, the app waits for a valid GPS timestamp newer than the switch. If firmware omits timestamps, the marker can remain unavailable. Use **Restore onboard GPS** if it remains disabled. Hardware that originally reported GPS absent or disabled is left that way. No automatic fallback occurs.

**If the phone disconnects or loses power**, onboard GPS can remain disabled and an old position may remain on the radio or other maps. Switch back before finishing. Reset receivers clears sharing consent without restoring hardware settings. If necessary, use the official Meshtastic client to re-enable GPS on a GPS-equipped handheld. Never enable absent hardware.

**Receiver** uses the handheld’s reported position. Check **Receiver fix** for the GPS timestamp. **Fix time unknown** means the handheld supplied coordinates without a GPS timestamp. They could be cached, fixed or supplied by another device. **Receiver has no reported position** means the phone has no usable coordinates for the handheld. Switch to iPhone if necessary.

**iPhone** uses the phone’s location while active and during an explicit hike. A reading such as **iPhone • ±8 m** gives the estimated horizontal uncertainty of the phone’s location. It says nothing about the dog’s GPS accuracy. The app removes an old phone fix after about 30 seconds without a recent sample. It does not switch sources automatically.

Compare the chosen source with a known outdoor landmark. Hold the iPhone flat away from magnets and metal to check heading.

## Compass

1. Choose the source in **Tracking → Handheld receiver**, then open **Compass**. In Receiver mode carry the handheld with you and check its fix time. An old or fixed position can give a misleading direction.
2. Tap the name at the top to choose a dog, person or base station. This also selects the profile on Map and in Tracking. A profile hidden in Status stays hidden on Map.
3. Allow location access while using the app. Hold the phone flat, away from metal and magnets. Turn until the arrow points to the top of the screen. The arrow points toward the last reported position. It cannot account for later movement, obstacles or safe crossings.
4. Read the distance and bearing. For example, **NE · 45° true** means northeast measured clockwise from true north. The bearing stays steady as you turn in place. Positive height means above the chosen origin. Incompatible or missing heights show **Unavailable**.

The arrow matches the profile’s map colour. Switching profiles or editing the colour updates the arrow immediately.

**Check the age before following the arrow.** Orange status text indicates a saved, disconnected, no-fix or stale reading. Check both **Origin** and **Target** warnings. You can still see a direction and distance to a last-known point when either fix is old or undated. With iPhone as your source you can still use a saved target after losing Bluetooth. With Receiver selected the app waits for a connected handheld with a position.

The phone needs foreground location for true north even in Receiver mode. The receiver remains the origin for distance and direction. If heading is missing, old or uncertain, the arrow disappears. You can still read the true bearing with two distinct positions. At effectively the same point there is no useful direction. Allow for GPS error, especially over short distances.

## Offline map

**Prepare the area inside Dog Tracking while you still have internet access.** An area saved in the separate Apple Maps app is not imported. The offline view uses [OpenStreetMap](https://www.openstreetmap.org/copyright) roads, trails, rail lines, water features and named places. Apple satellite imagery and the Standard street style require the online view.

### Before leaving home

1. On **Map**, pan to your walk and zoom until the entire route and a safety margin are visible. Keep each side within 8 km. A smaller area works better in dense towns.
2. Tap the **download arrow at the lower left**. Check the width and height in kilometres. If either is too large, tap **Done**, zoom in and reopen the sheet.
3. Tap **Download visible area**. Keep the app open until it says **Area saved**. Tap **Done**. The map switches to offline mode and the arrow becomes a checkmark.
4. Look for roads in grey and orange, trails and tracks in dashed brown, and water in blue. The teal boundary marks the download. Grey outside it has no local detail. Zoom in and inspect the paths you need. Mapped paths may be incomplete or private.
5. Turn off cellular data and Wi-Fi, leave Bluetooth on and reopen the app from a cold start. Confirm **Offline map** appears, your route is visible and a fresh dog report arrives. Keep Location Services on if using the phone GPS. A first GPS fix can take longer without a network.

### During a walk

The downloaded area stays available when you close and reopen the app. The handheld still supplies remote positions over Bluetooth. The selected source, compass, distance line, report ages and Status work independently of the map download. **Handheld offline** means the radio is disconnected. **Offline map** means you are using local map data. They are separate indicators.

Tap **Fit map** to find all visible markers. If a marker moves beyond the saved boundary it can still update over Bluetooth, but the background there stays grey. Tap the lower-left checkmark and **Show saved area** to return to the downloaded region. The top-right network button returns to online maps.

### Manage the download

- **Use offline map** reopens the existing area without another download. **Return to online maps** keeps the saved area on the phone.
- One area is stored at a time. To update or replace it, go online, frame the new area, open the lower-left control and confirm **Replace saved area**. A failed transfer leaves the prior area intact. If the service is busy, try later. If the response is too large or lacks paths, choose another extent.
- **Delete saved area** requires confirmation. It leaves saved profiles and receiver settings alone. The local map does not refresh automatically.

## Status

**Choose who appears on Map.** Find Berry in **Status** and turn off **Show on Map** when she stays home. Her marker and distance line disappear. Automatic framing and **Fit map** ignore her position. The switch works for dogs, people and base stations, and your iPhone remembers it between walks.

Hidden profiles still receive reports. Status keeps the icon, name, node ID and switch visible. Turn **Show on Map** back on to see the latest battery, position, warnings, distance and height again. Hiding Berry leaves the current selection unchanged. Tap Tiffany on Map to see her distance line. To bring Berry back, turn her switch on again. Her latest available position appears, even if it is old. Check its age. On a saved offline map, tap **Fit map** to reframe the visible points.

Open **Status**, the fourth tab, to compare all saved profiles, even before their first report. A coloured paw, walker or antenna identifies each category alongside the name and node ID.

The **handheld receiver** stays at the top while you scroll, even with no profiles saved. Check its name, mesh ID and connection state here. When connected, **Last battery** shows the handheld’s own reading. **Cached • age unknown** means the receiver supplied a value during setup without a reliable measurement time. A new battery report shows its receipt age instead. **Last GPS fix** shows the receiver’s reported fix time, **Time unknown** for coordinates without a timestamp or **Unavailable** without coordinates. Disconnecting clears the receiver readings.

With iPhone selected and both positions available, **From iPhone** shows the distance to the handheld and its height relative to the phone. This measurement is omitted when the handheld itself is the reference.

**Reference** shows **iPhone** or **Receiver**. To change it, use Tracking → Handheld receiver → GPS source. All rows use the new source. The iPhone keeps its location fix between Map and Status. The heading sensor runs on Compass and in Map’s iPhone mode. If the chosen source has no coordinates, both measurements are unavailable. For the handheld, check the last fix time or the unknown-time warning.

| Reading | How to interpret it |
|---|---|
| Last battery | The tracker’s latest battery report and its own age. **0%** is a reported zero. **Powered** means external power was reported without a usable percentage. **Unavailable** means no battery report has been saved. |
| Last position | Local date and time when this phone received the last valid position, plus its age. **Never received** means the profile has no saved fix. |
| Distance | Straight-line horizontal distance from the selected source to the remote node’s last position. Compare it with Map by selecting that profile in Tracking. |
| Height difference | **+25 m above** means the remote node’s reported point is higher than the reference. **−12 m below** means lower. **0 m** means the difference rounds to zero. |

Battery reports can be much less frequent than positions. A new position never refreshes battery age. **Saved** marks a reading from before the current connection or while disconnected. **Stale** applies to positions from 90 seconds onward. A recent report does not prove that a dog is still in range.

A distance can be available without a height difference. Both fixes must include compatible heights measured from the same surface. A 2D fix, an old profile without altitude, missing phone vertical accuracy or incompatible height references can leave height unavailable. GPS heights are estimates. The app never borrows a previous height.

## Messages

**Agree on a channel, a meeting point and a fallback plan before leaving.** A radio message may be delayed or lost. For optional locked-screen alerts, see [Hiking alerts](#hiking-alerts). This feature does not provide emergency dispatch.

1. Connect the handheld in **Tracking**. Open **Messages**, the fifth tab. Each enabled channel has its own conversation. The number is the slot on your handheld. An unnamed channel shows **Primary** or **Secondary**. If the list is empty, check the handheld configuration and reconnect.
2. Check that everyone has compatible radio and channel settings. Confirm the intended channel before sharing anything sensitive. Everyone with access to that channel may read a broadcast. Matching names alone do not guarantee that two radios can communicate.
3. Tap the channel, type a short message and tap the up arrow. The counter shows UTF-8 bytes out of 200. Emoji and accented letters can take several bytes. Ordinary typed messages do not attach your location.
4. **Sent to handheld** confirms a Bluetooth write only. Ask someone to reply before relying on the message. If a write fails or remains unconfirmed, check the link and reconnect if necessary. Check with the group before resending to avoid duplicates. There is no automatic resend by the app.
5. The tab and channel badges count unread messages. Incoming messages show the saved dog, person or base station name beside the node ID, for example **Berry · !1234abcd**. This works with Fast connection even for profiles hidden on Map. Other senders show their radio short name and ID when known, otherwise just the ID. Renaming a profile updates earlier messages too. These labels stay on your phone. Opening a conversation marks its messages read. Times use the iPhone’s local time zone. Direct messages are excluded.

### Message history and privacy

**To check now**, open **Messages** and tap **Fetch Messages** at the top left. The result below the receiver name shows the check time and how many new channel texts arrived across all channels. **No new messages** means the check added none. The app normally reads messages automatically, so check the conversations too. This button cannot recover messages already removed from the radio.

If the button is dimmed, connect in **Tracking** or wait for the current send, node download or check to finish. If the check times out, try again or reconnect. No background polling is required.

Leave the handheld powered and in radio range. When you return, open the app and check **Tracking**. Reconnect if necessary, then open **Messages**. The app automatically accepts channel texts the handheld still has queued. You do not need **Download node database**. That button refreshes names.

- **Catch-up** means the phone imported the message during connection setup. It can be old.
- **Radio receipt** uses the handheld’s reported reception time. Its clock can be wrong. **Phone import time** means the radio timestamp was missing or implausible. It tells you when the app read the message. Outgoing times show the send attempt.
- The handheld has limited space. Messages can be lost when the queue fills, another client reads them or the radio restarts. Never rely on catch-up for urgent communication.

The iPhone keeps the last 100 messages per receiver and channel, including unread state and any locations shared in text. After disconnecting, you can still read the current chats. After relaunch, reconnect to the same handheld with the same channel settings to restore them. A changed channel configuration can open a fresh conversation. A repeated sender and packet ID is ignored while retained. Messages without an ID may repeat.

To erase saved chats for **all handhelds** on this phone, tap the trash icon in **Messages** and confirm **Clear all history**. Resetting receivers leaves saved chats intact. Clearing history does not erase the radio queue or other people’s copies. If a storage warning appears, unlock the phone, check available space and reconnect. Unsaved messages may be lost.

### Share your position or request assistance

**Both actions broadcast precise coordinates to the group.** The text can reveal more detail than your radio’s normal position settings allow. Use a trusted channel. This does not call emergency services.

1. Open **Messages**, select the intended channel and tap the location arrow beside the text box.
2. Choose **Share my position** for a routine update or **Request assistance** to include “I need assistance. Please reply.”
3. Check the channel, source, message, coordinates, UTC fix time, age and available accuracy. Both packets use the configured source. Receiver GPS needs a timestamped fix less than 30 seconds old. Tap **Refresh position** for the latest available sample. If the radio recently received a position, wait a few seconds for the rate limit or send ordinary text.
4. Tap the send button to confirm or **Cancel** to leave without sending. The app requests two broadcasts on the selected channel. First comes text with coordinates and a Google Maps link. Then a native position lets compatible clients update the handheld’s marker. It may replace the receiver’s own reported location. Firmware can reroute or block the native packet. The text can still arrive. Reading coordinates works offline, but opening the link may require internet.
5. Check each Bluetooth result in the conversation. Either packet may be lost. If the link drops or the text write times out, the second packet may never leave the phone. There is no automatic retry. Seek a reply and use your backup plan if help is needed.

## Position and age

Open **Status** to check the receipt time and age for each saved profile. Open **Map** to see where each report placed the marker.

**The main age measures time since the iPhone received the accepted report.** Status separates the clocks for each saved node.

| Label | What it measures |
|---|---|
| Phone RX | When the app processed the report. This can be much later than the fix. |
| Radio RX | When the handheld reports receiving the packet, if available. |
| GPS fix or Sample | When the tracker obtained the coordinates or dated its battery report. These are independent. |

For example, **Phone RX 5s ago** and **GPS fix 8min ago** mean the point is already stale. The marker keeps the last accepted position. Repeating its packet ID or GPS fix time leaves the marker and receipt age unchanged. A new fix at the same coordinates still counts. If GPS time is missing, report time or radio reception can help order packets. Neither proves a fresh GPS fix. A fully undated packet cannot replace a dated position. Missing or invalid times, including those absent in older saved data, stay unknown. Switching profiles or restarting preserves saved receipt times.

| Time since receipt | Display | Interpretation |
|---|---|---|
| 45 seconds | **45s ago** | Whole seconds below one minute. |
| 60–89 seconds | **1min ago** | Completed minutes only. |
| 90–119 seconds | **1min ago** plus a stale warning | Older fix or radio timestamps can trigger the warning sooner. |
| 12 minutes | **12min ago** | Hours begin at 60 minutes. |
| 10 hours | **10hrs ago** | One hour reads **1hr**. |
| 3 days | **3d ago** | A day is 24 hours. |
| 2 weeks | **2wk ago** | A week is seven days. |
| 90 days | **3mo ago** | Each month is 30 days. Longer ages stay in months. |

Map, Compass and Status show the largest completed unit without rounding up. At 29 days you see **4wk**, then **1mo** at 30 days. The longer examples show the age alone. Positions still carry the stale warning. Battery reports have their own clock and do not trigger the position warning. A missing timestamp stays unknown.

### Status reference

| Message | Meaning |
|---|---|
| **Never received** | This profile has no saved position yet. |
| **Saved** | A stored reading. Map also uses **Saved** for profiles outside the current selection, even if they just updated. Check the age. |
| **No fix** | The selected tracker sent a position message without usable coordinates. The earlier valid point, if any, keeps its original age. |
| **Stale** | The GPS fix, radio reception or phone receipt is at least 90 seconds old. A longer broadcast interval can cause this during normal operation. |
| **Disconnected** | New reports cannot arrive over the current link. Previously saved markers can remain visible. |

## Field checklist

**Before leaving**

- Charge the iPhone, handheld and each tracker. Check that the selected profile IDs match the devices fitted to the dogs.
- Confirm **Handheld connected**. Wait for a new report from each dog and check the positions against your starting location.
- Choose your own position source. Confirm the person marker is in the expected place. Tap **Fit map** and check the distance line goes to the intended dog.

**During a walk** check Hiking health before locking and the selected target’s age before following the arrow. Keep the app visible for ordinary foreground use. Check the handheld badge and report ages after any interruption. If a location seems wrong, verify the timestamps, selected dog and position source before acting on it.

**After a walk** use **Tracking → Disconnect** to release the handheld for another client. Latest positions remain on this phone. The app does not record a route for playback.

## Troubleshooting

| Symptom | Action |
|---|---|
| No handheld in the scan | Check power, Bluetooth permission and receiver BLE mode. Move closer, disconnect other clients and scan again. |
| **Saved receiver unknown to iOS** | Scan and select the handheld again. Verify its mesh ID after sync. |
| Pairing, service or sync timeout | Keep the handheld nearby. Confirm the selected device is a Meshtastic receiver and accept the pairing prompt. Cancel and retry. If the receiver restarted, scan again. |
| **Choose a position sender** is disabled | Wait for a position packet after sync. A known node in the receiver directory alone will not appear. Alternatively enter its ID manually. |
| **Save** is disabled | Enter a name and a valid unique tracker ID. Check for a duplicate profile, a missing leading zero or the connected handheld’s own ID. |
| Connected but no dog marker | Verify the dog’s full ID, outdoor GPS fix and broadcast interval. Check that the handheld actually receives and decodes that tracker’s position channel. The app cannot decrypt encrypted payloads itself. |
| A marker stops moving | Check the age. If it resets, new reports may contain the same coordinates. If it rises, check radio range, power and reporting interval. A gap alone cannot identify where delivery stopped. |
| Missing distance | Check **Show on Map** in Status. Tap a profile icon or select a profile in **Tracking**. Check that both you and the selected node have coordinates and tap **Fit map**. At the same point there may be no visible line length. |
| Missing person or cone | Check the source. For iPhone, check location permission and go outdoors. Move away from magnetic interference. Receiver mode has no cone. |
| Map imagery is blank | Check the network and try Standard. Check receipt time and distance in **Status** while imagery loads. |
| Storage warning | Unlock the phone and check available space. Verify that changes persist after a successful save. The displayed live fix may be newer than the stored one. |

## Privacy and storage

Profile categories, names, colours, tracker IDs, last valid coordinates and available heights, latest reported battery, separate receipt times and the selected profile are saved locally. The app separately remembers the last successfully synced handheld’s name and iOS Bluetooth identifier. The app uses protected files excluded from backup. Deleting the app removes this local data.

Downloading an area sends the map bounds to Overpass and saves that area locally, excluded from backup. The request contains no dog names, node IDs or marker coordinates. The bounds can reveal where you plan to walk. iPhone GPS supplies coordinates automatically while active. Confirmed chat shares additionally send the selected coordinates in plain text within the channel. The text is kept in local message history and recipients may retain or forward it. The app does not save a GPS trail or synchronise profiles to the cloud. Apple Maps may use the network for imagery. Keep screenshots containing coordinates or device identifiers private.

**Need installation help?** See the [iPhone setup and technical guide](README.md). When reporting a problem, include the app version and build, iPhone and iOS version, receiver firmware, exact status text and the last action you took. Omit PINs, channel keys and private coordinates.
