# Tracking behaviour

This document describes the [source checkpoints](RELEASING.md#source-checkpoints). Items marked **Proposed** need a separate decision and implementation. [Shared scenarios](../tests/SCENARIOS.md) distinguish current behaviour from desired outcomes.

## Identity and time

Use the original sender ID, displayed as `!` followed by eight hexadecimal digits. A relay does not become the tracker. Names can change or collide. A profile name or short name is presentation metadata. Keep the receiver separate from tracked nodes.

| Clock | Meaning | Do not infer |
|---|---|---|
| GPS timestamp | Time of the actual solution when supplied | A new fix from an unchanged or newly imported position |
| Position report time | Sender's report clock, if present | A GPS measurement at that time |
| Telemetry sample time | Time of the telemetry report | A new position or a new battery reading from unrelated metrics |
| Radio RX | When the receiver heard a packet, according to its clock | When the UI displayed it |
| Import | When the client received or sampled data | When the remote node transmitted |
| Monotonic arrival | Local elapsed time used for capture gaps and cutoffs | A portable calendar timestamp |

Absent, implausible and future dates require explicit treatment. Mobile report validation permits up to 30 seconds of future skew and can discard a bad timestamp while retaining a coordinate. The web service rejects a report with a clock beyond that tolerance. Chat has separate rules. Never label an unknown fix as a fresh GPS measurement.

## Interpretation by consumer

| Consumer | Current behaviour | Source |
|---|---|---|
| iPhone | Compares unequal known fix clocks first, then comparable radio clocks. Warns at 90 seconds for old fix, RX or import. Missing fix time can remain unknown. | [ReportTiming](../apps/ios/DogTracking/ReportTiming.swift) |
| Android | Similar comparison and 90-second position warning. No-fix state can coexist with a retained last point. | [Domain](../apps/android/app/src/main/java/com/dcotz/dogtracking/Domain.kt) |
| Web | Rejects a repeated latest packet ID. For two known source times requires a strictly newer one. Uses GPS timestamp or falls back to position report time. Uses the older available source and RX clock for age. Position stale at 180 seconds, battery at 900 seconds. | [Store](../backend/tracking_service/state.py) and [browser](../apps/web/app.js) |
| Desktop | Latest telemetry and map readings are diagnostic. CSV capture counts distinct eligible packet IDs per sender even at identical coordinates. It does not impose the web replacement rule. | [Readings](../libraries/radio/readings.py) and [logger](../apps/desktop/position_logger/position_logger.py) |

The desktop recorder uses the half-open interval `start <= arrival < cutoff`. Stop or the deadline ends eligibility. Progress markers distinguish a drained queue from a packet still in transit. Missing packet IDs cannot establish uniqueness. The first gap is unavailable. A long gap alone cannot prove radio silence. Display filtering must leave capture independent.

## Position, battery and distance

- Validate latitude within ±90° and longitude within ±180°. Reject the zero pair. Either axis can legitimately be zero. Do not invent missing coordinates. An explicit no-fix indication must not advance the age of an old good fix.
- Distinguish missing altitude from zero. Suppress unusable 2D heights. For a signed height difference subtract reference from target using compatible vertical datums and valid measurements from those fixes. No mixing ellipsoid and mean sea level.
- Straight-line map distance is horizontal. A route connects reported points. Neither describes terrain or the exact path walked. Recalculate when either endpoint changes.
- A reported battery level of 0 is real. Values through 100 are percentages. Above 100 indicates external power, with percentage unknown. Missing means unknown. Keep battery and position timestamps independent.
- Web receiver API checks sample the SDK cache about once per minute. A check does not establish a new radio receipt. Auto can fall back to a manual pin. GPS only never substitutes a pin. Manual only excludes receiver GPS from the displayed route. The pin does not configure the radio.
- Web tracking is opt-in per node. A new track starts with subsequent accepted live reports. Stop retains points, restart starts a new segment and Clear preserves the active flag. The shared limit is 1–1,000 points per node, default 100. Lowering it trims retained history.

## Mobile GPS and messaging

Phone supply and Hiking Mode are distinct. Selecting the phone can change the handheld GPS configuration on supported firmware `2.7.26.54e0d8d` under the checks in [Swift](../apps/ios/DogTracking/MeshReceiver.swift) and [Kotlin](../apps/android/app/src/main/java/com/dcotz/dogtracking/Tracker.kt). Preserve unrelated settings and record restoration intent before disabling onboard GPS. Do not assume that another receiver needs restoration. Never use a different source silently.

A fresh phone fix must be under 30 seconds old. Automatic offers are rate-limited to about one minute and depend on usable callbacks and link state. Firmware and mesh conditions determine over-air behaviour. A successful BLE write cannot guarantee reception. Starting a hike enables background operation subject to OS constraints. Stopping a hike ends that background intent. Foreground phone supply can continue. A fresh launch does not start a hike.

Group chat excludes direct messages. Sharing coordinates is an explicit action with separate text and position packets. Either can fail. The text may reveal precise coordinates. Submission is not delivery. A help message does not contact emergency services.

## Remote position ordering

iOS 1.3.1 (41), Android 0.1.2 (3) and web 0.2.2 address D2 and the ordering part of D3. Apply these rules per remote sender to valid coordinates before replacing the marker or its receipt time.

1. Ignore a repeat of the retained nonzero packet ID. This is a latest-point check, not a permanent ID history.
2. Use GPS timestamp, falling back to Position.time for ordering only. If both reports have such a clock, require a strict increase even if radio RX advanced.
3. Otherwise compare each report using its available source or radio RX. A radio-only candidate must also beat the previous RX when available. With no prior usable clock, accept by arrival. Never replace a dated point with a fully undated one.
4. Ignore pre-2020 clocks. Reject a remote report if the GPS, fallback used for ordering or radio RX clock is more than 30 seconds ahead. Import time cannot establish a fresh fix. Unsynchronised clocks can still misorder observations.

Warnings remain at 90 seconds on mobile and 180 on web. Handheld GPS restoration, battery comparisons and desktop raw capture retain their own rules. See [manual checks](../tests/SCENARIOS.md).

## Changes after the baseline

Android 0.1.3 (4) addresses D5 with verified settings commits before GPS commands. Failed changes pause sharing in process. Restart uses durable consent, which may predate a failed reset or revocation. See [recovery instructions](../apps/android/USER_GUIDE.md#if-settings-cannot-be-saved). Device verification remains pending.

Mesh Toolkit 1.9.2 and web 0.2.1 address D4. The shared session bounds submission to 15 seconds including SDK execution. A late reply can release the sender but cannot change the unconfirmed outcome. See [F04](../tests/SCENARIOS.md). Stalled hardware verification remains pending.

Android 0.1.1 (2) implements D1 for cached and live handheld reports. Unlike the iOS first-fix gate, Android retains the cutoff after a successful fix, so a later undated report cannot replace it. See [Android GPS handling](../apps/android/README.md) and [F01](../tests/SCENARIOS.md). Physical verification remains pending.

## Decisions for the next milestone

| ID | Observed gap | Proposed acceptance rule |
|---|---|---|
| D1 | iOS rejects externally sourced handheld fixes and guards restoration with a cutoff. Android 0.1.0 lacked equivalent filtering. | After switching back, require evidence of a post-switch receiver fix. Reject replayed external coordinates, including after reconnect. |
| D2 | Mobile comparisons can admit a fully undated replacement for a dated report. Web ordering is stricter. | Preserve the dated point when neither new source nor RX time supports replacement. Show the uncertain report separately if useful. Keep raw logger evidence. |
| D3 | Mobile and web use different ages and differ on equal source times. | Keep current thresholds until explicitly decided. Separate evidence of a new packet from evidence of a new fix. |
| D4 | Python checks the send deadline before entering the SDK. A blocked call can outlive that deadline. | Bound the full operation, surface unconfirmed delivery and recover safely without replay or truncating active CSVs. |
| D5 | Android can change in-memory consent before a failed save. | On persistence failure, keep a coherent recovery state, block ambiguous supply and issue no configuration write. |

These are review items. No application behaviour changes with this document.
