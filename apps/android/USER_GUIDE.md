# Dog Tracking • Android field guide

[Installation](README.md) · [Acceptance walkthrough](ACCEPTANCE.md)

## Updating the tablet

Use Android Studio **Run** for normal testing. Keep using the same signing key for updates. If Android rejects an update because the signatures differ, check the [signing guide](README.md#optional-release-signing) before uninstalling. Uninstalling removes local profiles, messages and downloaded maps. It can also leave the handheld’s onboard GPS disabled. Restore it first if the app disabled it.

## Before the first walk

Open **Tracking → Scan for receivers** with the handheld nearby and other Bluetooth clients disconnected. On Android 8.1 allow location and enable the system Location switch for scanning. Android 12 and later ask for Nearby devices. Select by name and Bluetooth suffix, accept Android pairing and wait for **Connected** plus the correct mesh ID. A BLE address is different from a mesh ID. When a scan fails, check permission in Settings → Apps → Dog Tracking and try again.

Fast connection skips remote directory records. Turn it off while disconnected for full sync. **Download node database** refreshes names on demand, with sending paused. It cannot supply fresh dog positions. Cancel stops setup. Disconnect releases the link. Retry uses the last successfully synchronised address. A fresh launch tries that address once when Bluetooth is ready.

Use **My dogs → Add dog**, **People → Add person** or **Base stations → Add base station**. Enter the local name and eight hexadecimal digits with optional !, or choose a live sender. Choosing fills only the ID. Select a colour and save. A known ID works offline. Duplicate, receiver, zero and broadcast IDs are invalid. Tap a row to select it. Edit retains readings unless the ID changes. Back or Cancel discards the draft. Deleting a profile removes its readings after confirmation.

## Map

A paw, walker or antenna identifies the category. The coloured circle matches the profile. The label gives the phone receipt age and warnings. The dark person marker is your selected source. Drag, pinch or twist. Tap a profile to select it without zooming. The dotted guide shows straight-line distance, regardless of obstacles. Fit frames visible points. A new marker can change framing. Repeated updates to an existing marker preserve your pan. The blue cone in Phone mode indicates the top of the screen and can use magnetic north.

The upper-left badge separates handheld connectivity from GPS and hike health. The upper-right style control switches Standard and Hybrid. Provide a personal MapTiler key only if you want online imagery and accept its usage limits. Long-press to change it. Map requests disclose the visible area to the provider. Standard streets need internet. Hybrid images are never downloaded for offline use.

### Save an area

Frame a small area and tap the lower-left arrow. Zoom in until both dimensions are at most 8 km. Download sends the bounds to Overpass. Keep the app open until **Area saved**. One area is retained. A failed replacement leaves the previous download intact. Try a smaller area for dense cities. Offline mode shows grey and orange roads, dashed brown paths, blue water features and a teal boundary. Grey outside the boundary means no downloaded coverage. Markers and navigation still work. Trails may be incomplete and the area never updates itself.

Use the lower-left checkmark for **Show saved area** or confirmed deletion. The top-right arrow returns online. **Use offline map** reopens the area. Check it before losing internet.

## Compass and Status

Choose any saved target on Compass. Hold the device flat and rotate until the coloured arrow points up. Numeric bearing is clockwise from true north. The arrow needs a recent, reliable rotation vector and a precise phone fix for declination, even with Receiver GPS. If the tablet lacks a suitable sensor or heading error estimate, use the numeric bearing. Do not infer a safe route. Check both **Origin** and **Target** warnings first.

Status pins the handheld above the profiles. **Show on Map** off collapses a profile and excludes it from fitting. Hidden profiles still receive reports and work in Compass. Turning the switch back on reveals the latest data. Battery 0% is valid, Powered means external power, and Unavailable means unknown. A cached handheld battery has unknown age. Heights compare matching sea level or ellipsoid references only. Above and below are relative to you.

The marker keeps the last accepted position. Repeating its packet ID or GPS fix time leaves the marker and receipt age unchanged. A new fix at the same coordinates still counts. If GPS time is missing, report time or radio reception can help order packets. Neither proves a fresh GPS fix. A fully undated packet cannot replace a dated position.

Phone RX is when the phone imported a report. Radio RX is when the handheld received it. GPS fix or Sample describes the original measurement. A new arrival may contain an old fix. Position warnings start at 90 seconds, checking GPS first, radio second and import third. An unknown time is not evidence of freshness. Battery has a separate clock. A no-fix report keeps the earlier valid position. Ages use completed seconds, minutes, hours, days, weeks and 30-day months.

## GPS and safety

**Returning to Receiver GPS** · After switching from Phone, look for **Waiting for a new receiver GPS fix** in Tracking or Status. The previous phone point cannot be used as your receiver marker. Your saved trackers remain visible. Distances, compass guidance and sharing that require your position must wait for a usable reference. Restarting the app does not bypass this check.

Give the handheld a clear view of the sky. Check its GPS mode, the tablet clock and the reported GPS timestamp if waiting continues. A receiver without GPS or without timestamped fixes may remain unavailable. Select Phone explicitly if you want to supply a phone location again.

Choose the source only in **Tracking**. Receiver is the default. Phone GPS can supply your precise location to the handheld even without a hike while the app is visible. The handheld may broadcast it. Sharing can resume on verified reconnect. A phone fix for Compass alone never enables sharing.

On verified firmware **2.7.26.54e0d8d**, selecting Phone may disable enabled onboard GPS persistently. Confirm only on your own handheld. Allow reboot and tap Retry. Already disabled or absent GPS needs no change. Fixed positions and unverified setups block changes. The app never switches to another source to conceal a missing fix. Automatic supply offers a fresh position about once a minute. Firmware controls actual broadcasts.

To end phone sharing choose Receiver. If needed, tap **Restore onboard GPS**, reconnect after reboot and verify a new fix. Only a GPS disabled by this app should be restored. Reset receivers forgets the remembered device and sharing consent, leaving pending restoration, profiles, chats, maps and Android pairings intact. Reset, disconnect and uninstall can leave GPS disabled. If restoration fails use the official Meshtastic client's Position settings to enable onboard GPS again on GPS-equipped hardware.

### If settings cannot be saved

If a GPS choice fails to save, the app sends no GPS configuration command and pauses position sharing for that receiver. Both source buttons become available on a supported connection. Hiking Mode and position broadcasts need a confirmed choice. If the connection closes during setup, check storage before reconnecting.

**A failed reset or switch to Receiver may leave Phone consent saved.** The pause lasts only in the running app. Before restarting, keep the handheld disconnected or Bluetooth off if sharing must stay off. Free space, retry **Reset receivers** if you need to clear consent, then reconnect and confirm **Receiver GPS**. Check **Restore onboard GPS** if needed. If storage verification failed, keep Bluetooth off during restart and reset consent before reconnecting. Do not clear app data or uninstall to fix a warning because that can erase the restoration record.

After a failed profile or preference edit, check the previous value and repeat the edit. A later packet save will not apply the failed change. Offline map files are separate from the preference to show them.

## Hiking Mode

Start explicitly while connected with no work pending. Phone mode needs a fresh precise fix. Check the ongoing Android service notice, then lock the phone. Receiver mode needs no background phone GPS. An active hike can have a stale dog. A degraded hike keeps running. Check for a missing or 90-second-old receiver fix, a 30-second-old phone fix or a 90-second gap since a successful phone write. The first write gets 90 seconds from Start. Manual sharing never resets it.

Temporary link loss starts up to four attempts to verify the same receiver and source. Check connection history after an interruption. Manual Disconnect, Stop, failed verification, exhausted retries or lost required permission end the session. Reopen and restart explicitly after process termination. Stop ends background operation. Foreground Phone sharing can continue. Samsung battery restrictions, force stop and disabled permissions can interrupt reception. Check the phone and verify movement on a second radio.

## Messages

Choose an enabled slot. Unread counts appear on the tab and rows. Saved profile names take precedence over radio names and IDs. Opening a conversation marks it read. Select text to copy. Back discards a draft. Text is limited to 200 UTF-8 bytes. It carries no automatic position. Sent to handheld confirms only the Bluetooth response. A failed write leaves delivery unconfirmed. An interrupted pending write shows Outcome unknown. Check with the recipient before resending either part.

Reconnecting imports available queued broadcasts. **Fetch Messages** checks remaining messages across channels. A check may time out after 20 seconds. Queues are finite. Catch-up can be incomplete. Stored sender and packet IDs suppress duplicates within each 100-message history. Missing IDs can repeat. Trash clears all local chats after confirmation. Other copies remain.

Enable **Hiking message alerts** in Tracking to allow lock-screen previews. On Android 13+ allow notification permission. Android may silence or hide alerts. Check Last hiking text and Android notification channels. A connection warning can also appear after a minute of interruption or earlier failure. Tapping a text opens its matching channel when available. Dismissing it leaves unread counts. The service notice is separate.

Tap the location arrow beside a conversation for **Share my position** or **Request assistance**. Check the channel, text, timestamp and precise coordinates. Refresh an expired preview. Cancel sends nothing. Confirmation requests a group text with a Maps link and then a native position. Check both results. A disconnect or timeout can interrupt delivery. The handheld might change its own reported location. Shared locations can remain in history. This does not contact emergency services. Arrange a backup plan before leaving.
