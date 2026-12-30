# Dog Tracking for iPhone

See [unified verification](../../tests/README.md#unified-verification) for the iOS checks, setup and combined evidence.

[Cross-platform packet checks](../../tests/fixtures/README.md#cross-platform-state-sequence) compare the dashboard, Android and iOS after each of 18 synthetic packets.

**1.3.1 (build 41)** · Installation and technical guide · iPhone running iOS 16 or later

**[Read the Dog Tracking user manual](USER_GUIDE.md)** · [Quick start](USER_GUIDE.md#quick-start) · [Handheld connection](USER_GUIDE.md#handheld-connection) · [Position and age](USER_GUIDE.md#position-and-age) · [Troubleshooting](USER_GUIDE.md#troubleshooting)

The iPhone connects to a handheld receiver via Bluetooth LE. The handheld receives position and battery reports over the Meshtastic mesh. The app opens on **Map** with the last saved positions. Open **Tracking** to connect and manage dogs, people and base stations. [Status](USER_GUIDE.md#status) compares all saved profiles with the position source selected in Tracking. The Mac is needed for installation only.

## Freshness and hiking health

[ReportTiming.swift](DogTracking/ReportTiming.swift) keeps optional source and radio dates alongside the existing phone receipt date. Older protected profiles decode with missing timing. MeshProtocol reads fixed32 Position.timestamp (7), Telemetry.time (1) and MeshPacket.rx_time (7). Position.time (4) is a device clock, not evidence of a GPS fix. Reject clocks before 2020 or over 30 seconds ahead of import. A plausible but wrong clock can still mislead.

Remote positions follow the [shared ordering rules](../../docs/TRACKING_BEHAVIOUR.md#remote-position-ordering). Optional report time and packet ID fields preserve compatibility with older profiles. Check the selected live position and saved profile before publishing. Startup replay remains excluded. Battery reports have no position timeout.

Tracking and Map evaluate HikingHealth when displayed. No background polling is added. The last successful automatic phone supply is retained separately from the 60-second rate gate. Invalid or missing fixes cannot erase that acknowledgement. The 90-second overdue warning allows 30 seconds beyond the nominal interval. A new hike can use the current connection's last write. A source change or disconnect resets that history. Receiver health depends on its own timestamp and fix, independent of mesh traffic.

### Reading the warnings across platforms

Use the same decision order on Map, Compass and Status. Show **Stale GPS fix** first, then **Stale radio report**, then **Stale report** for phone receipt. Each threshold is inclusive at 90 seconds. If none applies and GPS time is missing, show **Fix time unknown**. For example, a five-second-old phone receipt with an eight-minute-old fix must keep its five-second receipt label and warn immediately. Measure the receiver origin separately. A current origin and a stale target can coexist with a healthy hike.

For Android parity, keep these decisions independent of screen redraws and the operating system’s background scheduling. Compare the same input times and source selection on both platforms. The first automatic phone write has a 90-second grace period if this connection has no previous success. Manual position shares do not reset the automatic feed clock.

### Build 39 device checks

- Upgrade a build 38 profile, relaunch and verify retained dates and unknown fields. Compare Status with Map and Compass for a recent import of an old fix, an unchanged fix, a missing timestamp and an out-of-order report. Check that battery updates remain independent.
- Let a receiver fix reach 90 seconds. Confirm navigation warnings and recovery on the next current fix. Check an undated receiver and a quiet mesh separately.
- With iPhone GPS, compare automatic Bluetooth write age and fix age. Confirm degradation on fix loss or an overdue write and recovery on fresh data. Lock and unlock, then stop and disconnect. Confirm no automatic restart. Use another node to check actual mesh reception.

## Hiking Mode

See the [field instructions](USER_GUIDE.md#hiking-mode) and [implementation notes](#locked-screen-operation). Start each session explicitly. Receiver GPS and iPhone GPS have different battery and privacy implications.

## 1.0.0 milestone

The app now manages the connected handheld’s GPS mode and can supply its mesh position. Source selection moved from Map and Compass to Tracking. See the [upgrade notes](USER_GUIDE.md#upgrading-to-100) for consent, reboot and recovery. The 1.0.0 version change preserves the foreground GPS implementation from build 30.

## Open in Xcode 16.2

The shared scheme uses Apple frameworks with no external package restore. Record the exact Xcode build and SDK using the [build guide](../../docs/BUILDS.md) before comparing device results.

Use a Mac with Xcode 16.2 and the iOS platform installed. The deployment target is iOS 16.0. For a device run use an iPhone running iOS 16 or later that your Xcode installation supports.

For a fresh checkout, run in Terminal

```sh
git clone https://github.com/dcotz/dog-tracker-lora.git
cd dog-tracker-lora
open apps/ios/DogTracking.xcodeproj
```

In an existing checkout with the new layout, run the same `open` command from the repository root. You can also double-click **DogTracking.xcodeproj** in Finder. No project generator or workspace is required.

## Simulator checks

For the separate [controlled fault audit](../../tests/ios/README.md#controlled-fault-audit) use `python3 tests/ios/audit.py` on a Mac with Xcode 16 and an available iPhone simulator runtime.

Open `DogTracking.xcodeproj`, select the shared **DogTracking** scheme and an iPhone Simulator, then choose **Product → Test** (⌘U). Inspect DogTrackingTests in the Test navigator or open the Report navigator for a failed run. Select a simulator with disposable app state. The tests use the app as their host. No physical handheld is required. Chat and recovery tests use temporary directories and synthetic receiver state. Alert eligibility and compass calculations run without posting notifications or reading a physical heading. They exercise configuration decisions without writing to a handheld. Keep the repository layout intact because the test target bundles [shared synthetic packets](../../tests/fixtures/frames.json) for [replay checks](../../tests/ios/README.md).

To run the same scripted checks as GitHub Actions, use `python3 tests/ios/run.py` from the repository root on a Mac. See [simulator setup and results](../../tests/ios/README.md). The test bundle is excluded from normal Run and Archive actions. Keep the device checks below separate.

## Sign and run

1. In **Xcode → Settings → Accounts**, sign in with your Apple Account if needed.
2. Connect and unlock the iPhone. Accept the trust prompt. If prompted, enable **Settings → Privacy & Security → Developer Mode** on the phone, restart it and confirm.
3. In the project navigator, click the blue **DogTracking** project. Under **Targets**, select **DogTracking → Signing & Capabilities**.
4. Leave **Automatically manage signing** checked and select your **Personal Team**. Check the selected team after opening the project. The merged device project already includes a signing team. If Apple reports that `com.dcotz.DogTracking` is unavailable, choose a unique bundle identifier locally. Keep personal team and signing changes out of commits.
5. Select the shared **DogTracking** scheme and your iPhone as the run destination. Press **⌘R**. Allow Xcode to finish device preparation. If iOS asks you to trust the developer, follow the prompt under **Settings → General → VPN & Device Management**, then run again.
6. Allow Bluetooth when prompted. If access was denied, enable Dog Tracking in **Settings → Privacy & Security → Bluetooth**. Location access is optional and requested when you choose iPhone on the map or open a position sharing preview. Use a physical iPhone for the BLE check.

## Saved dogs

The same controls also manage [people and base stations](USER_GUIDE.md#people-and-base-stations) below My dogs. Each remote node ID can belong to one profile across all three sections. The local profile category only affects presentation. All categories share one BLE session and the same position and battery streams. The snapshot keeps its original `dogs` key and treats missing categories as dogs.


1. Under **My dogs**, tap **Add dog**. Enter a name such as Tiffany and choose a display colour. Under **Meshtastic node ID**, tap **Choose a position sender** and select the short name and ID. This fills only the ID field. The menu is disabled until a position arrives and updates while the form is open. You can always type the eight hexadecimal digits with or without `!`. The dot beside each colour name previews the matching paw colour. The name is local and can differ from the radio short name. No receiver connection is needed to create a profile.
2. Tap **Save** to select the dog. Add another profile for Berry using a different node ID. Tap a saved row to switch. A checkmark, coloured paw and node ID identify the selection. Selection controls the distance line on Map. All saved profiles can update on Map.
3. **Edit** opens the selected row’s details. Saving selects that dog. Changing a name or colour preserves the last fix. Changing the node ID discards the old ID’s saved coordinates. **Cancel** leaves the profile unchanged. **Delete profile** asks for confirmation and removes the profile and its saved fix from the app.

Each saved profile keeps only its latest valid position and the time the phone received it. A no-fix message never overwrites that point. The timestamp uses the phone’s local date and time. After a restart the last selected saved profile returns independently of the handheld reconnection attempt. A previous reading is labelled historical or **Saved position** until another valid report arrives. Its age continues from the original reception time.

Profiles contain sensitive location information. They are stored in a protected file in this app’s Application Support directory, excluded from backup. Saving profiles does not change radio settings. GPS switching is a separate operation. Deleting the app removes this local data. If a storage warning appears, unlock the phone, check free space and retry. A live reading may be newer than the last successful save.

## Receive a position

1. Use an already configured receiver with BLE enabled. On a Wi-Fi-enabled ESP32 receiver such as Silver, first restore Bluetooth availability using your usual Meshtastic client. Disconnect the desktop app and other clients using the receiver. Confirm the handheld can decode the tracker’s position channel and that the tracker has a fix. Note the tracker's eight-digit hexadecimal ID.
2. On first use, open **Dog Tracking**, switch to **Tracking** and tap **Scan for receivers**. Tap the handheld name to connect. The short identifier beside the name is part of the iPhone’s Bluetooth identifier. It is not a mesh node ID. Scanning stops after 15 seconds. Repeat if necessary.
3. Accept the iOS pairing prompt if shown. Use the PIN shown or configured on the receiver. Wait for **Connected** and check the handheld mesh ID. A manual connection has up to 45 seconds, service discovery and pairing another 45 seconds, and radio synchronisation up to 180 seconds. Large node directories take longer to load. Cancel or scan again to retry.
4. Select a saved dog under **My dogs**. For a new dog, use **Add dog** to type its ID or choose a live position sender by short name and full ID. Check the ID if names match. Only senders heard after sync appear. Save the profile and wait for its next report.
5. Keep the app visible. Check the marker on **Map** and the receipt time and age in **Status**. A new report at the same location still refreshes the age.
6. A position becomes stale when the fix, radio reception or phone receipt reaches 90 seconds. This fixed threshold is a first bench setting. Longer configured broadcast intervals can cross it normally. Age starts at iPhone receipt and cannot establish GPS fix age, transmission time or direct radio range. Mesh relays and buffered packets can add delay.
7. **Disconnect** ends the session. A prior fix stays labelled as historical and continues ageing. Tap **Retry** or scan again to reconnect. The app clears the live reading when connecting and retains the selected profile’s last saved fix. The receiver cannot track itself.

## Fast connection and node downloads

**Tracking → Handheld receiver** offers [Fast connection and Download node database](USER_GUIDE.md#fast-connection-and-node-downloads). Fast mode starts on each launch. Disconnect to change mode for the next connection. The manual download refreshes names in memory without reconnecting. Reports and message delivery may pause while the radio serves the directory.

## Reconnect a handheld

After the first successful sync, the app remembers the handheld name and its iOS Bluetooth identifier in a protected local file excluded from backup. No PIN is saved by the app. A successful sync with another handheld replaces this preference. Failed attempts leave the previous choice intact.

On a fresh launch, once Bluetooth is ready, the app tries that identifier once. It waits up to 15 seconds for the Bluetooth link before offering **Retry** and **Scan for receivers**. If iOS no longer recognises the identifier, scan to select the radio again. Matching names alone never trigger a connection.

Use **Cancel** during setup or **Disconnect** when connected to choose another radio. Neither action forgets the preference. **Tracking → Handheld receiver → Reset receivers…** asks for confirmation, removes only `last-receiver.json`, cancels the launch retry and ends discovery or the active link. A removal error leaves the session intact. The next successful sync saves a new choice. See [Reset receivers](USER_GUIDE.md#reset-receivers) for iOS naming limits. Outside Hiking Mode, returning from the background, switching tabs or losing the link does not start another automatic attempt.

## Map

The app starts on **Map**, with **Compass** second and **Tracking** third. The compact upper-left badge shows whether the handheld is offline, connecting or connected, even with iPhone location selected. Two buttons on the right control map style and Fit map. The source is shown in the badge.

1. Map restores each visible profile with a valid last position, even before Bluetooth connects. Each marker uses the saved colour with a white paw for dogs, walker for people or antenna for stations. New valid reports update the matching profile, including profiles outside the current selection. The age above the marker measures time since iPhone receipt. Check that the age resets when another report arrives while Map stays open. Map, Status and Compass show compact ages. At 90 seconds the receipt label still reads **1min ago**. A separate warning may appear earlier if the underlying fix or radio reception is older. Saved, disconnected and no-fix labels identify historical reports.
2. **Receiver GPS** is the default for a new handheld. Change source only under Tracking → Handheld receiver. Check that your marker has no visible text in either mode. In Receiver mode the person symbol uses the handheld’s own reported coordinates, which may be cached, fixed or supplied by another device. Compare the displayed GPS time with the current time. If the receiver omits the timestamp, freshness is unknown. If it provides no usable position or disconnects, the symbol disappears.
3. When prompted, allow location while using the app. Enable Precise Location for the best available estimate. Check the accuracy estimate in metres. Denying permission should leave the dog visible. Restore access in **Settings → Privacy & Security → Location Services → Dog Tracking**. Switching sources never silently substitutes the other source.
4. Tap the top map or globe button to switch between **Standard** for streets and **Hybrid** for Apple Maps satellite imagery with road and place labels. No API key is required. Check that switching views keeps the same zoom, selected source and dog age. Imagery coverage and detail vary by location.
5. Pan or zoom and tap the bottom viewfinder button (**Fit map**) to bring all visible profiles with positions and your available position back into view. Check both sources outdoors against a known landmark. Apple Maps may require network access for map imagery. Viewing Map alone never sends your iPhone location to the radio.
6. Tap a dog, walker or antenna icon to select that profile without changing zoom. With your position and the selected profile’s position available, check the dotted line and straight-line distance. The label shows rounded metres below 1 km and kilometres with two decimals from 1 km. For close markers the label moves away from the icons. The distance uses the displayed coordinates, including saved or stale positions. It does not measure walking distance.
7. Select **iPhone**, hold the phone flat and turn outdoors. The blue cone follows the direction the top of the screen faces, even when stationary. Rotate the map and check the cone against a landmark. It uses true north when available, otherwise magnetic north. The cone hides without a usable compass reading or iPhone position and in receiver mode. Magnetic interference can affect the heading.

[TrackerMap](DogTracking/TrackerMap.swift) uses MapKit. [PhoneLocation](DogTracking/PhoneLocation.swift) supplies one foreground fix to Map and Status when iPhone is selected. Heading runs on Map in iPhone mode and on Compass with either reference. All tabs share one BLE session and profile store.

## Offline map

Use the [field guide](USER_GUIDE.md#offline-map) for download and removal. The lower-left button takes a snapshot of the visible map rectangle. Keep both sides within 8 km. A single foreground POST sends its bounding box to the public [Overpass API](https://overpass-api.de/) on explicit request. This personal field build has no key, bulk tile fetch, automatic refresh or retry loop. The service can throttle or reject requests. Review the [public instance guidelines](https://dev.overpass-api.de/overpass-doc/en/preface/commons.html) before distributing the app at scale.

[OfflineMaps](DogTracking/OfflineMaps.swift) stores one validated response, bounds, date and enabled flag in a protected Application Support file excluded from backups. Atomic replacement keeps the last usable download if a new request fails. [WalkOverlay](DogTracking/WalkOverlay.swift) decodes geometries off the main queue. A world-sized opaque [MapKit overlay](https://developer.apple.com/documentation/mapkit/mkoverlay/canreplacemapcontent()) draws the downloaded vectors and grey beyond the area. The existing MapKit camera, annotations, distance guide and compass remain in use. No Apple imagery is copied. Data © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright), ODbL.

## GPS source and local position feed

Read the [switching and recovery steps](USER_GUIDE.md#gps-source) before a field test. The implementation targets [firmware 2.7.26.54e0d8d](https://github.com/meshtastic/firmware/tree/54e0d8d0ab2ff56b3a9ce967e53f79e49af560fb) and its [pinned protobufs](https://github.com/meshtastic/protobufs/tree/6b1ded439633cd03d4af85b44231b91d1d106278/meshtastic). Only a connected handheld reporting that version, a usable local identity and non-fixed PositionConfig can switch. Managed devices may reject a write.

- A source change uses the position configuration from this connection. The encoder preserves all other wire fields and replaces only gps_mode (13). Never edit settings concurrently. The local ADMIN_APP set_config can reboot the device. Wait for a fresh handshake before supplying a phone fix. Retry manually after reboot. A Bluetooth response alone cannot verify configuration.
- Sharing consent and the restore flag are keyed by Bluetooth identifier and mesh ID. A reported disabled or absent mode requires no write to start feeding. Only a GPS this app disabled is restored. Clearing receivers cancels consent but preserves any pending hardware restore. If the app is removed while GPS is off, use the official client to recover.
- A five-second foreground tick checks for a phone sample under 30 seconds old. Offer one about every 60 seconds via POSITION_APP with LOC_EXTERNAL addressed to the local node ID. Router::sendLocal handles it locally. The radio controls subsequent mesh broadcasts and precision. Verify reception separately. Bluetooth writes share one queue with chat and directory operations. Allow 11 seconds between client position writes for the firmware rate limit.
- Outside Hiking Mode the phone feed is foreground-only. Compass may request phone location to determine true heading with Receiver selected. This does not start phone sharing.

## Compass

[TrackerCompass](DogTracking/TrackerCompass.swift) shares the selected profile, reference, distance and height formatting with Map and Status. The Tracking selector controls Compass and Map. Try both settings and check that Map and Status follow each change. The arrow reads the selected profile’s map colour on every update, including for stale positions. The age warning stays orange. It calculates an initial great-circle bearing from the selected origin to the latest report. Core Location needs foreground location for true north even with a receiver origin. The arrow uses screen orientation and true heading only, with a ten-second sample lifetime and a maximum estimated heading error of 30°. Map keeps its existing magnetic fallback. Switching away from Compass restores the usual foreground sensor policy. Compass heading is foreground-only.

## Status

[ElapsedAge](DogTracking/ElapsedAge.swift) formats whole seconds without UI or radio dependencies. Position, battery and location-sharing preview labels use the largest completed unit (60 seconds, 60 minutes, 24 hours, 7 days or 30 days). Longer spans stay in 30-day months. The views handle missing values, independent report timestamps, warning thresholds and preview expiry before formatting.

Each saved profile has a **Show on Map** switch. The optional `hiddenOnMap` field defaults to visible for existing profiles. TrackerMap filters pins before building annotations, fitting the view or drawing the selected distance guide. TrackerStatus uses the same visibility flag to collapse battery, position, warnings, distance and height while keeping the profile header and switch visible. Hidden profiles still receive updates and remain selectable in Tracking. The handheld reference stays separate.

[TrackingView](DogTracking/TrackingView.swift) owns the tab selection and location manager. MeshReceiver owns source selection. [TrackerStatus](DogTracking/TrackerStatus.swift) shares the reference and horizontal distance calculation with Map. The selected reference is never substituted. A cached receiver position can be used with its original time or an unknown-time warning.

Only decoded live TELEMETRY_APP (port 67) device metrics with a present battery field update saved profiles. The pinned receiver header also accepts the local NodeInfo device metrics or startup telemetry as cached, with unknown age. Local live telemetry replaces that value. Receiver readings clear on disconnect and never update remote profiles. No polling occurs. Optional battery and height fields keep existing profile files readable. Battery has its own receipt time. Editing a name or colour preserves it, changing node ID clears it.

Position field 3 is signed int32 metres above mean sea level. Field 9 is zigzag sint32 ellipsoid height. Compare matching fields from the two fixes, preferring MSL. Explicit 2D reports do not supply height. Core Location must supply positive finite vertical accuracy and a finite altitude for that datum. No previous report fills a missing height.

[Device metrics](https://github.com/meshtastic/protobufs/blob/43c8ac7b11aca842fb0d350f9959bbad46a22393/meshtastic/telemetry.proto) · [Firmware battery](https://github.com/meshtastic/firmware/blob/db5feaffb08dbf57033c4277bf9e130bea38e258/src/modules/Telemetry/DeviceTelemetry.cpp) · [Firmware height selection](https://github.com/meshtastic/firmware/blob/db5feaffb08dbf57033c4277bf9e130bea38e258/src/modules/PositionModule.cpp) · [Apple vertical accuracy](https://developer.apple.com/documentation/corelocation/cllocation/verticalaccuracy) · [MSL](https://developer.apple.com/documentation/corelocation/cllocation/altitude) · [Ellipsoid](https://developer.apple.com/documentation/corelocation/cllocation/ellipsoidalaltitude)

## Messages

TrackerProfiles.chatLabel resolves incoming sender IDs against all saved profiles, then the handheld short name, then the ID alone. Conversations observe profile edits and resolve stored IDs at display time. TrackingView supplies the same lookup for new hiking notifications. Names stay local to the iPhone. No directory transfer or transcript migration is needed.

Follow [channel messaging](USER_GUIDE.md#messages) after connecting. [MessagesView](DogTracking/MessagesView.swift) lists enabled channels by slot. [ChannelChat](DogTracking/ChannelChat.swift) keeps the last 100 messages and read state per receiver node ID, slot and SHA-256 fingerprint of the reported channel frame. Changes to the encoded settings can start a separate history. Protected JSON files in Application Support/ChannelHistory are excluded from backup. No channel settings or keys are archived. Clear all history removes these files for all receivers. Session and channel UUIDs keep drafts separate across reconnects and slot changes. The existing BLE session serialises text writes after setup. An unanswered write blocks further sends until a response or reconnect, leaving tracking active.

[Position sharing](USER_GUIDE.md#share-your-position-or-request-assistance) uses the chosen source and requires a GPS timestamp less than 30 seconds old. Both packets use the same frozen fix and requested channel. The text goes first. A Bluetooth completion, including an explicit write failure, lets the native write proceed. A timeout, disconnect or channel change stops the pending second write. Firmware can block or redirect native coordinates. See [PhoneAPI](https://github.com/meshtastic/firmware/blob/master/src/mesh/PhoneAPI.cpp) and [Position](https://github.com/meshtastic/protobufs/blob/master/meshtastic/mesh.proto).

During normal setup the receiver sends its identity and channel list before draining queued packets. Accept decoded channel broadcasts during that drain, while keeping the live position gate unchanged. Use [MeshPacket.rx_time](https://github.com/meshtastic/protobufs/blob/master/meshtastic/mesh.proto) when it falls between 2020 and five minutes ahead of the phone clock. Otherwise label the phone import time. Deduplicate incoming sender and nonzero packet ID pairs within retained history. Packets without an ID can repeat. The [firmware queue](https://github.com/meshtastic/firmware/blob/master/src/mesh/MeshService.cpp) is finite. No history request, background BLE mode or automatic resend is added.

**Fetch Messages** joins the existing FromRadio drain or starts a read on the connected handheld. The first empty response with no outstanding notification ends the check. Count only newly accepted channel texts. A 20-second timeout ends the progress indication without cancelling the shared reader. Starting a directory download clears the check.

## Physical acceptance checklist

- Record original GPS settings. On a private test mesh check both a GPS-less receiver and a GPS-equipped receiver. Cancel first, then confirm iPhone GPS. Verify any required reboot, retry and disabled mode. Confirm a second node sees movement under the handheld ID. Switch back, retry and verify onboard mode and all unrelated settings. Check Bluetooth loss, lock, denied location, switching receivers, missing timestamps and manual sharing.

- Outdoors, select a distant known landmark tracker and compare Compass with Map and Status for each reference. Turn 90° and check the arrow compensates while the bearing stays fixed. Check portrait and landscape, a hidden profile, an old report, a missing height and a disconnected handheld. Deny phone location to check the missing-heading state with a valid receiver origin.

- Select Berry with a distant fix and keep Tiffany visible. Hide Berry in Status. Check that the marker and line disappear, Fit map excludes Berry and Status collapses to the profile header and switch. Receive another report while hidden. Relaunch and show Berry again. Check the latest fix, selection and line with a valid reference. Repeat with all profiles hidden and on a saved offline map.

- Tap **Fetch Messages** while connected. Check the result and time. Repeat on an empty queue and verify no duplicate or unread increase. Confirm live tracking continues and the button disables on disconnect.

- Launch with a remembered receiver and confirm fast setup, channels and a fresh tracker report. In Tracking tap **Download node database**. Check progress, completion, names, preserved chat and unchanged saved fix timestamps for quiet profiles. Confirm sends resume and new positions still arrive.
- Disconnect during a download, reconnect and retry. Disconnect again, turn Fast connection off and check full setup. Relaunch to check the default returns. Check that the download button is unavailable during a pending send.

- Tap each profile icon in turn on Standard, Hybrid and offline maps. Check the dotted line and distance change without resetting zoom. Verify Tracking selects the same profile. Without your own fix, confirm selection still works and the line appears when the fix returns.

- On a private test channel with a briefed partner using the standard Meshtastic client, cancel a preview and confirm silence. Let another preview expire after 30 seconds and refresh. Check both share actions, the coordinate text and fix time, and the handheld’s native map position. Repeat on a second slot. Verify ordinary text has no location, and disconnect mid-share to check partial status and no replay. Never send a test distress message to an unsuspecting group.

- Use two radios on two shared channels. Compare names and slots, including an unnamed primary. Send a different short text each way on each channel. Verify the channel, sender, unread count and continued position updates. Check an accented message above 127 bytes and the 200-byte send cap. Confirm direct messages stay out of channel chats.
- Keep the radio powered while disconnected. Send a channel text from another node. Reconnect in Fast and full modes, check available queued texts and timestamp labels. Relaunch before opening the channel, check unread state, open it and reconnect to verify no duplicate or renewed badge. Check another receiver with the same slot remains separate. Only on a disposable test history, confirm clearing all history.
- Disconnect while composing. Check that sending is disabled, then reconnect and verify the same channel restores history without restoring a draft or retrying sends. Confirm receipt on the other radio independently.


- Download a small known trail area. Confirm the offline badge, features and boundary. Try a failed replacement and verify the original remains available.
- Disable Wi-Fi and cellular, keep Bluetooth and Location Services on and quit the app. Launch from the home screen. Check the saved area after a cold start, zoom, switch source, receive a new dog fix and compare Map with Status.
- Pan beyond coverage, tap Show saved area, return online and re-enable offline mode. Delete the area and confirm dog profiles and BLE are unaffected.

- Scroll Status with several dogs and with none. Confirm the handheld summary stays visible. Check battery age, GPS time, iPhone mode, disconnect and switching radios without carrying over old readings.

- Upgrade without deleting the app. Check an older fix still has coordinates and no invented height. Add a never-heard profile and verify it remains listed.
- With Berry and Tiffy, compare each selected Map distance with Status. Switch between iPhone and receiver, check both rows and the reference label, and verify that leaving Map for Status keeps the iPhone fix. Check missing and incompatible heights, true zero and signed differences where available.
- Watch independent battery and position ages. Check absent battery, powered and 0% reports when available. Disconnect and relaunch to verify saved ages, stale positions and unavailable receiver distances.

- Rename a handheld and scan alongside another with a similar name. Compare Bluetooth ID prefixes before and after connecting. Check the synced short name and mesh ID. Cancel a reset, then confirm one. Relaunch before reconnecting and check there is no Retry or automatic connection. Verify saved dog positions and offline maps remain.
- Connect a handheld, wait for **Connected**, quit and relaunch with the radio nearby. Verify the same handheld mesh ID. Repeat with it switched off. Check **Retry** after powering it up, then **Cancel** and scan for a different radio. Verify only a completed sync changes the next launch choice.
- Open **Add dog** before a position arrives. When a sender appears, select it and confirm only the draft ID changes. Cancel and check the active tracker is unchanged. Repeat and save, then verify the saved ID.
- Upgrade over an installation with saved dogs. Confirm their colours, selection and positions survive. Add a person and a base station, check duplicate IDs are blocked, and wait for both reports. Compare the paw, walker and antenna markers with Status. Switch the selected profile, check the distance and relaunch offline.
- Save two dogs with different colours and IDs. Receive a position for each in turn. Switch between them and check the names, map markers and original timestamps in Status. Relaunch and confirm the last dog returns with historical data until a new report arrives.
- Check duplicate ID rejection, a colour edit, Cancel and confirmed deletion using a disposable profile.
- Check that directory entries alone do not populate the position sender menu. Confirm a known sender shows its short name and full ID after a live report, and an unnamed sender still works by ID.
- Confirm the expected receiver identity and select a different saved dog. Check that the distance line follows it. Verify a report from another saved dog moves only its own marker. Relaunch offline and check both positions, their original ages and the handheld badge.
- With the intended ID selected, compare a new report against a known location. Check the map marker and watch the age reset on a subsequent report, including when stationary.
- If a no-fix report is available, confirm it does not replace or refresh an older valid reading. Silence alone should produce **Stale** after 90 seconds when a valid reading exists.
- Turn off the handheld or leave BLE range. Confirm **Disconnected**, then reconnect manually. Check that cached directory positions are not presented as new fixes.
- If no data arrives, check the tracker ID, actual broadcast interval, GPS reception, BLE permissions and whether another client occupies the handheld. The app cannot decode encrypted payloads itself.

- On Map, switch between Standard and Hybrid and change source in Tracking. Verify the badge with Bluetooth disconnected, the distance for the selected dog, compass rotation and Fit map with several markers. Check that the age changes to whole minutes at 60 seconds and becomes stale at 90 seconds.

Screen-lock behaviour and a field walk still need device verification. Hiking Mode relies on iOS event delivery and cannot guarantee updates after suspension or termination.

## Implementation and protocol

- [DogTrackingApp.swift](DogTracking/DogTrackingApp.swift) launches [TrackingView](DogTracking/TrackingView.swift). The shared DogTracking scheme still uses the existing wolf icon and automatic signing.
- [ProfileControls](DogTracking/ProfileControls.swift) handles selection and editing. [TrackerProfiles](DogTracking/TrackerProfiles.swift) validates IDs and atomically saves a local JSON snapshot. Bluetooth access is required for live reports. iPhone location is optional.
- [MeshReceiver](DogTracking/MeshReceiver.swift) owns discovery, connection, notification subscription and serialised reads on the main queue. It publishes receiver and tracker state independently of SwiftUI. No third-party packages or build generators are required.
- [MeshProtocol](DogTracking/MeshProtocol.swift) handles a narrow protobuf subset using Foundation. Setup writes `ToRadio.want_config_id` with nonce 69420 for fast setup or 69422 for full setup. Manual directory transfers use 69421 on the same connection. See [firmware PhoneAPI constants](https://github.com/meshtastic/firmware/blob/v2.7.26.54e0d8d/src/mesh/PhoneAPI.h). The transfer shares the BLE write characteristic with chat. It requires both a successful write response and matching completion. Directory records can refresh names but never inject live position or battery events. The app reads short names from NodeInfo and live NODEINFO_APP announcements. Startup packet replay is drained before the receiver becomes ready. FromRadio.channel supplies the slot, role and display name. Explicit sends write ToRadio.packet on TEXT_MESSAGE_APP. Confirmed location shares also write POSITION_APP. The encoder uses the reported LoRa hop limit or three when absent. Firmware assigns the packet ID and handles channel encryption. Only the confirmed GPS mode transition changes settings. No channel keys are retained. The chat accepts decoded group texts after startup, excluding direct, PKI and MQTT traffic. Bluetooth completion does not confirm radio transmission or group receipt. Only the local receiver ID can supply a map position from NodeInfo during sync or from its own decoded position packets. Remote directory coordinates never update a dog.
- The app waits for receiver identity, matching completion and an empty FromRadio read before accepting live frames. FromNum notifications trigger another drain. It uses the sender in MeshPacket, decoded port 3, and signed fixed-width coordinates scaled by 10⁷. It excludes MQTT, encrypted frames, missing axes, invalid ranges, explicit no-fix type and the zero pair. Firmware versions may differ in their startup replay timing. Verify delivery with the actual receiver firmware.

### Official references

[Client API](https://meshtastic.org/docs/development/device/client-api/) · [BLE UUIDs](https://github.com/meshtastic/firmware/blob/4a8598314d4abc541f21f5481d331ce0dbeedd4f/src/BluetoothCommon.h) · [Handshake constants](https://github.com/meshtastic/firmware/blob/4a8598314d4abc541f21f5481d331ce0dbeedd4f/src/mesh/PhoneAPI.h) · [Firmware sync and replay](https://github.com/meshtastic/firmware/blob/4a8598314d4abc541f21f5481d331ce0dbeedd4f/src/mesh/PhoneAPI.cpp) · [Packet definitions](https://github.com/meshtastic/protobufs/blob/43c8ac7b11aca842fb0d350f9959bbad46a22393/meshtastic/mesh.proto) · [Port numbers](https://github.com/meshtastic/protobufs/blob/43c8ac7b11aca842fb0d350f9959bbad46a22393/meshtastic/portnums.proto)

## Previous field reference · Build 38

[Build 38 source](https://github.com/dcotz/dog-tracker-lora/tree/e6e6691036da63963558465e688aac31bb183543/AppleApp/DogTracking) · [Walk checklist](USER_GUIDE.md#before-you-pocket-the-phone)

Davide observed incoming channel notifications both while locked and with another app in front during this development cycle. He also confirmed the saved-name behaviour in build 38. The app requests alert and sound permissions only. Unread counts belong to the Messages tab and channel rows. Keep the directory download manual.

For a repeatable comparison, start with Fast connection and no directory download. Compare a saved sender, an unsaved sender with a known short name and an ID-only sender. Rename the saved profile and check retained chat labels. With either GPS source, compare the processing time in Tracking against the lock interval, then open the matching conversation. Verify silence for foreground use, history imports, manual fetch and after Stop. With phone GPS, confirm movement independently on another radio. A radio transmitting telemetry alone cannot establish that phone fixes continued.

## Locked-screen operation

**Hiking alerts** are optional. DogTrackingApp registers the local UserNotifications delegate at launch. MeshReceiver submits an immediate alert only for a newly accepted remote channel text during a connected, backgrounded hike, outside manual fetch. Existing packet-ID deduplication applies within retained history. Missing IDs or delayed packets can still produce repeats or late alerts. The decision uses UIApplication state at receipt, with scene background or protected data unavailable as supporting evidence during inactive transitions. Tracking shows the latest decision and local processing time in memory. A successful submission does not confirm presentation. No push entitlement, polling or extra GPS use is required.

TrackingView resolves taps against the same receiver, channel slot and settings fingerprint used by ChannelChat after connection. A mismatch leaves Messages at the list. Clearing chat history also clears pending and delivered chat alerts, preserving connection warnings. Check both GPS modes with the phone locked, tap through to a secondary channel, and repeat with permission denied and after Stop.

The target merges HikingInfo.plist with generated Info.plist settings for location and bluetooth-central. The same When In Use permission applies. There is no Always permission, extra signing team, route recording or GPX export.

- TrackingView coordinates scene activity, session state and the shared PhoneLocation manager. A foreground start with iPhone GPS enables background delivery, a visible location indicator and fitness activity. The foreground timer is not a wake source. Fresh callbacks enter the existing age, source, write and rate gates. No missed fixes are replayed.
- Receiver GPS keeps BLE only while locked. Heading is suspended for both sources. MeshReceiver keeps one verified link, one read drain and one write path. Normal idle sessions suspend FromNum notifications in the background and drain on return. Manual Disconnect ends a hike. Unexpected interruptions follow the recovery policy below.
- Profiles and chats keep complete file protection. When protected storage is unavailable the latest profile snapshot and bounded chats stay in memory until unlock. Process termination can discard those unsaved changes.

### Bluetooth recovery in build 40

[HikeRecovery](DogTracking/HikeRecovery.swift) decides when to schedule a retry and whether a delayed callback still belongs to the current session. A stale callback leaves newer queued work alone. A current callback releases its slot even if the radio became unavailable. MeshReceiver remains the sole Bluetooth owner and schedules work on the main queue.

MeshReceiver retains the hike start time and a volatile HikeRecovery snapshot across BLE errors and automatic position write failures or timeouts. One Core Bluetooth request can wait for range indefinitely. Failed attempts retry after 3, 6 and 9 seconds when iOS permits execution. Discovery and sync retain their 45 and 180 second deadlines. An outstanding teardown must complete within 10 seconds of app execution. A fresh sync must match the Bluetooth identifier, mesh ID, firmware, GPS mode, fixed flag and selected source. Missing verification data ends the hike. No interrupted messages or position writes are replayed.

HikingAlerts schedules a local warning at interruption for delivery after 60 seconds and cancels it on successful recovery or Stop. HikeHistory saves 80 recent UTC events under Application Support/HikeDiagnostics, excluded from backup and accessible after first unlock. Consent to resume is in memory only. There is no process restoration after termination.

### Field check

Compare the tagged 1.0.0 baseline and build 40 over the same route and duration with cellular data off. Repeat for each source. Use another node to record arrival times and movement, compare phone and handheld battery loss per hour, and record gaps. Lock for at least ten minutes. Check marker ages, telemetry, queued chats and saved state after unlocking. Test Stop, loss of signal, revoked location and relaunch. Verify no background phone feed after Stop. Distinguish an older position repeated by the radio from a new phone fix. Keep actual coordinates out of Git.

For each source, enable alerts and power the handheld off briefly while locked. Restore it and check **Connection history**, fresh reports and chat continuity. Repeat for more than 60 seconds and tap the warning. Stop during recovery and confirm no automatic restart. Check manual Disconnect, app relaunch, unavailable Bluetooth and rejected GPS settings on a controlled bench. Verify a new phone position independently on a second radio.

See [Apple location delivery](https://developer.apple.com/documentation/corelocation/cllocationmanager/allowsbackgroundlocationupdates) and [Core Bluetooth background processing](https://developer.apple.com/library/archive/documentation/NetworkingInternetWeb/Conceptual/CoreBluetooth_concepts/CoreBluetoothBackgroundProcessingForIOSApps/PerformingTasksWhileYourAppIsInTheBackground.html).
