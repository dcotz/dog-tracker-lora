# Shared verification scenarios

[Cross-platform packet checks](fixtures/README.md#cross-platform-state-sequence) compare the dashboard, Android and iOS after each of 18 synthetic packets.

Use alongside the [behaviour reference](../docs/TRACKING_BEHAVIOUR.md), [Android acceptance matrix](../apps/android/ACCEPTANCE.md), [iPhone guide](../apps/ios/README.md), [Mesh Toolkit guide](../apps/desktop/USER_GUIDE.md) and [web field check](../apps/web/README.md#field-check). These are manual review cases. The [automated report](README.md) covers a subset of related logic. Keep device evidence separate.

[SQLite checks](test_backend_history.py) exercise portions of P06, P06a, P10 and F08. [Dashboard integration](dashboard/README.md) covers portions of F06, P04 and P07 with synthetic traffic and a loopback server. The integration suite also checks password persistence across a service restart, Settings expiry, rejected credentials, interrupted browser streams and message submission with a simulated radio. Use the field scenarios for actual network access, restart with hardware, device rendering and delivery.

The [effectiveness audit](mutations/README.md) challenges specific assertions, including independent telemetry clocks, RX-only ordering, and the Track start boundary. It uses disposable copies of committed files.

The [Android checks](android/README.md#protocol-and-recovery) cover the Kotlin warning boundary in P04 and P05 plus parts of P02, P03, P06, P06a, P07 F03 and F07 through wire replay, domain checks and simulated storage failures. Screen rendering, receipt over BLE and operation on API 27 remain device checks.

The [iOS simulator checks](ios/README.md) exercise production packet decoding, receiver warning timing and remote position ordering in P05 and P06a. They also exercise profile reloads, deferred storage, GPS ownership, recovery decisions, chat retention, alert eligibility and compass calculations. Verify actual notification presentation and physical orientation separately. Confirm actual lock protection, Bluetooth callback ordering, GPS changes and screen behaviour on hardware.

## Repeatable inputs

See [synthetic packets and connection events](fixtures/README.md) for executable subsets of P02, P03, P06, P07, F03 and F04. A passing fixture run covers only the assertions in [test_fixtures.py](test_fixtures.py).

The [desktop checks](test_desktop_capture.py) verify P02 against CSV rows. They also cover overlapping recordings and independent Stop from F05 alongside the [session checks](test_radio_sessions.py). For P03 the session checks retain the last valid coordinates and timestamps through invalid reports and clear the warning on recovery. For F04 they check overlap rejection, no retry in the session command queue and successful resubmission of a distinct message after the late reply. Desktop checks read flushed CSV rows while a send is pending and after timeout. They also inject a write error into one independent recording and check the other CSV and Monitor queue. An actual full volume may affect every file on it. Transport behaviour, UI filtering, window close and Review still require the manual walkthrough.

Use a disposable data folder or test installation. For a desk review, follow the inputs through each applicable decoder and state transition. For a bench run, use consenting devices and a private test channel. Never transmit the example positions on a live public network. Keep real coordinates and credentials out of evidence.

Use synthetic receiver R = `!10000001`, tracker A = `!20000001`, tracker B = `!20000002`. Let T be the observation instant in UTC. All offsets are seconds. Use A at (0°, 1°) and B at (0°, 1.001°). Unless stated otherwise, clocks are valid, the session is ready, fixes are 3D and packets have different IDs. Reset between cases.

## Data and display

| ID | Applies to | Stimulus | Expected observation |
|---|---|---|---|
| P01 | All | A and B have the same short name. A arrives via a relay. | Keep their IDs distinct. The relay never replaces the source. |
| P02 | Desktop capture | A sends IDs 11, 11, 12 at elapsed 0, 5, 30 with identical coordinates. B also sends 11. | Two A rows with gaps unavailable and 30 s. One B row if selected. |
| P03 | Tracking displays | Supply (0, 1), then (0, 0), latitude 91 and a no-fix report. | Accept the equator point. None of the later inputs establishes a new valid point. Raw capture can retain diagnostic rows. |
| P04 | Mobile and web | Fix T−240, radio T−10, import T. | Old fix remains stale. Recent import cannot make it live. |
| P05 | Mobile and web | All position clocks equal. Compare ages 89, 90, 179 and 180. | Mobile first warns at 90. Web first marks stale at 180. Record the difference under D3. |
| P06 | Mobile and web | Fix T−20 followed by T−60, then an undated packet. | Reject both replacements. Preserve coordinates and original receipt age. Repeat after restart. |
| P06a | Mobile and web | Repeat the latest ID with a later clock, then send a new ID with equal fix time and later RX. Finally send a fresh fix at identical coordinates with a new ID. | Only the last updates receipt and any enabled web route. Repeat with RX-only input older than the previous RX, then newer than both previous clocks. Only the latter is eligible and GPS time stays unknown. |
| P07 | Status and telemetry | Deliver missing battery, 0, 100 and 101 in separate samples. Follow with position only. | Unknown, 0%, 100%, external power. Position does not refresh battery age. Web battery becomes stale at 900 seconds. |
| P08 | Mobile Status | Reference 80 m MSL, target 95 m MSL, then 65 m. Repeat with only an incompatible height or a 2D target. | +15 m, −15 m, then unavailable. Never reuse the previous height. |
| P09 | Maps with distance | Select the two example points, then move B to (0°, 1.01°). | Approximately 111 m then 1.11 km. The measurement follows the latest eligible endpoint. |
| P10 | Web | Enable A history with limit 3. Feed four accepted reports. Stop, receive another, resume and receive one. Clear while active. | Keep newest three, exclude stopped interval, break the line on resume, then empty points with tracking still active. |

## Physical and operational checks

| ID | Applies to | Action | Expected observation |
|---|---|---|---|
| F01 | Mobile | Record the original GPS mode. On an approved receiver switch to phone, supply a fix, restore onboard GPS and reconnect before a new satellite fix. | Check D1. A cached phone fix must not be presented as onboard. Record Android separately. Verify the original configuration at the end. |
| F02 | Mobile | Start a hike in each supported source mode. Lock the screen, interrupt the link briefly, then restore the same receiver. Stop during a second interruption. | Recovery checks identity and GPS settings. Stop cancels further recovery. Verify phone supply and actual mesh receipt separately. |
| F03 | Mobile | Receive a group text while locked with alerts enabled. Reopen, fetch and compare with a direct message. | Check alert, attribution and duplicate handling. Direct text must not appear in the group. Record OS and permission state. |
| F04 | Python clients | With a controlled stalled SDK submission, observe whether sending and receiver selection recover. | At 15 seconds expect unconfirmed status, receiver switching available and continuous desktop CSV capture. No automatic retry or second send while blocked. Release the stall and verify no late success appears, then submit a distinct message. Repeat with disconnect instead of a late reply. Mark unrun if the condition cannot be safely reproduced. |
| F05 | Desktop | For USB, BLE and Wi-Fi independently, run Monitor with A and B logging. Filter Monitor, stop A, then close with B active. | Filtering leaves files independent. A finalises first, B continues. Reopen both CSVs in Review and check their final eligible rows. |
| F06 | Web | Launch with guests. Use a second browser, scan the numeric QR and separately try the HTTP bookmark. Unlock, relock and repeat protected actions. | Guests can read. Only unlocked sessions can edit, control routes or broadcast. Record name resolution separately from IP access. |
| F07 | Android | Review the failure path for a failed save during a GPS source change using disposable state. | Check both source directions, reset and reconnect. No GPS command on save failure. Sharing stays paused through in-process reconnect until a successful choice. Check that a later packet save retains the previous settings. Restart with Bluetooth off and check durable consent and pending restoration before reconnecting. Never fill a personal device to provoke this. |
| F08 | Web | Stop and restart with the same disposable database and the receiver temporarily unavailable. | Profiles and saved routes survive. Old ages remain honest. Session messages clear. Reconnect without duplicating the receiver. |

## Evidence record

**Device launch check at [PR #67 main](https://github.com/dcotz/dog-tracker-lora/commit/028863f4f7d4f3895395f14595f90bc47fb5e65f)** — Android 0.1.4 (5) and iOS 1.3.1 (41) built, installed and launched on the Galaxy Tab A and iPhone respectively. Davide reported normal initial operation. This check covers startup only. Record Bluetooth recovery, locked-screen tracking and field behaviour separately.

Record one result per scenario and platform. Use **passed**, **failed**, **blocked**, **not run** or **not applicable**. A desk review cannot establish a physical pass. D1 is implemented in Android 0.1.1 and awaits device verification. D2–D5 remain proposals. Record observed behaviour separately from the target.

```text
Scenario / platform / build / full commit
Method (source review, simulation or physical)
Device / OS / receiver firmware / transport / GPS source
Preconditions / input / expected / observed
Result / limitation / follow-up / configuration restored
```
