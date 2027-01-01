# Field acceptance • Android 0.1.5 (6)

[Agreed specification](https://chatgpt.com/space/page_35aa5b4c61d88191afbb57ac3e5ba2df) · [Build 39](https://github.com/dcotz/dog-tracker-lora/tree/25ceb24c6e9047e1c7b203651af1ffaf64180d6a/AppleApp/DogTracking) · [Build 40](https://github.com/dcotz/dog-tracker-lora/tree/681ea5ebabb9e20d4976d6d9d461c0da658f3340/apps/ios) · [User guide](USER_GUIDE.md)

The [testing reset](../../docs/TESTING.md) is in progress. This document retains the manual acceptance checklist; record observed device results separately from automated coverage.

## Build 6 toolchain check

Build the exact candidate using the [Android build instructions](README.md#build-and-run). The packaged minimum API check alone cannot establish that the app runs on the tablet.

Sync from a clean checkout with JDK 17 and SDK 35. Build Debug, upgrade over build 5 with the same signing key and verify saved profiles, connection and map on API 27.

## Settings failure checks for build 4

Verify failed GPS consent, revocation and reset writes using disposable state. Check that the latest 2D fix clears both saved heights, and on the tablet verify the displayed altitude difference becomes unavailable after a 3D to 2D transition.

Use a disposable installation for the failed-settings-write checks. Check profile editing, visibility and selection after a failed write. Confirm a later incoming report cannot commit the rejected edits. Upgrade from build 3 and check saved profiles, remembered receiver and pending restoration. Verify successful Phone and Receiver changes through radio reboot and app restart.

## Decisions against the pinned version

- Build 3 aligns remote position ordering with iPhone build 41 and web 0.2.2. Check the [remote position ordering rules](../../docs/TRACKING_BEHAVIOUR.md#remote-position-ordering), including older, equal, duplicate and undated reports, before and after restarting with saved profiles.

- The five tabs, explicit GPS change, permissions, independent clocks, chat limits and thresholds follow iPhone 1.2.0 build 39.
- Adopted three changes from iPhone 1.3.0 build 40. A paw replaces the dog dot. Hidden profiles collapse in Status. An unexpected Bluetooth interruption during a user-started hike attempts the same device up to four times, verifying the mesh identity, firmware and GPS configuration before resuming. Stop cancels retries. An interrupted message is never resent. The Android link attempt has a 15-second deadline, so a long outage can require a manual restart sooner than on iPhone. Connection history stores up to 80 local events. The alert switch also covers unresolved interruptions.
- Android uses native Views, Android pairing and platform emoji inside coloured circles. The phone source is named Phone even on tablets. Screen orientation changes recreate the activity and may discard open drafts or reset the viewport. The running session and saved selection belong to the application.
- Android requires an ongoing hiking service notification. Chat permission and alerts are independent. Launcher dots are disabled in the channels but OEM controls may vary. True direction depends on a rotation sensor that reports angular uncertainty. Missing sensors or unreliable headings hide the arrow. Phone ellipsoid heights need reported vertical accuracy. Android 14+ can supply an additional MSL height.
- Standard uses online OSM streets. Hybrid uses optional MapTiler credentials. The local OSM download draws roads, trails and water geometry. It does not include Apple imagery, place labels or railways. Test another area if a dense download exceeds the size guard.

## Validation status

The original preview (`5653627`) assembled on Linux with JDK 17, Gradle 8.9 and a temporary dependency mirror. Its manifest declared minimum 27 and target 35. Commits `842180d` and `7549540` subsequently updated the toolchain and added [optional release signing](README.md#optional-release-signing). The earlier build check does not validate these changes.

Davide reported that the Android application ran on the SM-T580 and generally worked as expected. The precise build revision, signing variant and individual field outcomes were not recorded. All 14 rows remain pending until checked individually. Record the build variant and verify the release certificate separately if distributing an APK. Use a private group and never transmit a false distress request.

| Scenario | Implementation to inspect | Device result |
|---|---|---|
| 1 Launch | MainActivity, Profiles | Pending |
| 2 Pairing | Ble, Tracker, Wire | Pending |
| 3 Profiles | Profiles, Store | Pending |
| 4 Group | FieldMap, Tracker | Pending |
| 5 Heading | Sensors, Compass | Pending |
| 6 Boundaries | Domain, Wire | Pending |
| 7 Recovery | Tracker, Store | Pending |
| 8 Offline | Cartography, FieldMap | Pending |
| 9 Channels | Messages, Tracker | Pending |
| 10 Dual broadcast | Messages, Wire, Ble | Pending |
| 11 GPS restoration | Tracker, Wire | Pending |
| 12 Locked hike | HikeService, Sensors, Tracker | Pending |
| 13 Alerts | HikeService, Messages | Pending |
| 14 Handoff | README, guide, device observations | Pending |

## Manual scenarios

1. **Clean launch** — Verify tab order, empty state and pinned receiver header. Decline phone location and confirm handheld tracking remains usable where Android permissions allow. Check permission recovery and readable warning states.
2. **Connect** — Scan, pair and sync. Cancel and retry. Compare fast setup with full setup. Download names on demand and confirm directory entries cannot supply fresh remote positions. Rename a handheld, reset remembered receivers and confirm profiles, offline area and chats survive.
3. **Add Berry and Tiffy** — Enter one ID manually and choose the other from the sender menu. Give them different colours. Try an invalid and duplicate ID. Cancel an edit and verify no changes.
4. **Track the group** — Add a person and a station. Select Berry and receive Tiffy’s update. Check independent ages and stationary and no-fix reports. Tap a marker without changing zoom. Hide Berry, fit the remaining points and relaunch. Restore her marker and check the latest report. Hide all profiles and check the empty state.
5. **Orient outdoors** — Compare Standard and Hybrid. Change Phone and Receiver only in Tracking and check Map, Compass and Status. Rotate the phone 90° and check arrow compensation, steady true bearing, heading loss, source loss and the cone. Change a profile colour and check the arrow matches it even with an orange stale warning.
6. **Check boundaries** — Compare 59/60 and 89/90 seconds, 59/60 minutes, 23/24 hours, 6/7 days and 29/30 days. Check 999 m versus 1.00 km, zero and powered battery, independent timestamps, negative and incompatible heights and never-heard profiles. Try a five-second phone receipt with an eight-minute GPS fix. Expect the five-second label plus an immediate stale fix warning. Repeat with an old radio timestamp, missing times, older out-of-order data and an unknown or stale origin.
7. **Recover** — Disconnect and scroll Status. Check the pinned receiver clears its readings while the dogs retain theirs. Relaunch offline and verify original ages. Power up the handheld, retry and confirm one automatic attempt on the next launch. Switch to another handheld and verify its readings stay separate.
8. **Offline map** — Download a small area. Disable internet while keeping Bluetooth on. Relaunch, pan beyond the boundary, return to the saved area and receive a position. Verify a failed replacement preserves the prior area.
9. **Chat** — With two radios and two channels, verify sender, slot isolation, Unicode byte limit, unread badges and no direct messages. Disconnect, send numbered group texts from the other radio, reconnect and check available catch-up. Fetch again, reopen the app and verify retained IDs are not duplicated. Check a different receiver using the same slot stays separate.
10. **Sharing** — With a briefed partner on a private channel, cancel and expire previews before confirming a routine share. Verify both text and native position on a compatible client. Check the assistance preview without broadcasting a false emergency. Disconnect mid-send and verify partial status and no automatic retry.
11. **GPS recovery** — On an authorised private setup, test cancellation, reboot and Retry, a GPS-less handheld, an unavailable source, switching back and restoring only a previously enabled GPS. Confirm unchanged unrelated settings.
    - On a GPS-equipped handheld, supply a phone position, return to Receiver and reconnect indoors before the first onboard fix. Check that the old phone location does not appear on Map, Status, Compass or in a new share preview. Continue receiving a remote tracker normally.
    - Restart the app while waiting. Verify the same guard with Fast connection on and off. A second handheld must have independent state. After a valid post-switch fix outdoors, check the origin, time, distance and bearing. Repeat a switch, then restore the original settings.
    - For packet review, compare external source 3, missing timestamp, fix equal to cutoff and a later valid onboard fix. Only the last qualifies after switching. Check both cached NodeInfo and live POSITION_APP.
12. **Pocket walk** — Try each source with mobile data off. Verify the timer, Map indicator and incoming updates while locked. For Phone GPS, walk and confirm changing coordinates on a second radio. Compare processing times against unlock. Test Stop, permission loss and disconnect. Record time and battery use for each source separately. Verify the first-write grace period, 30-second phone fix expiry, 90-second write and receiver deadlines, automatic recovery and a quiet healthy link. Confirm a stale dog alone does not degrade the hike.
13. **Alerts and names** — Without downloading nodes, check a saved sender, a short name and an unknown ID. Rename a profile. Test a secondary channel while locked and with another app visible. Tap through, reply, then verify silence after Stop, during manual fetch and with alerts disabled.
14. **Handoff** — Record Android version, device, receiver firmware and build commit. Separate observed results from unrun checks. Davide handles physical radio testing and decides when to merge. Update user and developer documentation alongside implementation changes.

For scenario 12, also power-cycle briefly with the screen locked and confirm verified resumption. Repeat with the radio off past the retry window. Check the warning, manual Stop during retry, no automatic hike after termination and no resumed feed to another handheld.

Record the exact Git revision with `git rev-parse HEAD`, phone model and Android version, firmware, GPS source, elapsed time, remaining battery and observed result per row. Keep positions, private messages and credentials out of Git.
