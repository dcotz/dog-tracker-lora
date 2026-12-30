# H01 · Read-only Mac bench preflight

Run from a clean checkout with Python 3.12, Git, curl, Xcode with devicectl JSON support and Android SDK Platform Tools. No Python packages, AI services, test signing or CI jobs are needed. The runner observes installed metadata and the existing service. It never starts apps, scans Bluetooth, changes GPS, submits messages or opens a Meshtastic connection.

**Current limit:** the mobile inventories cannot attest the connected BLE peers and the existing dashboard does not expose its running build. Those required rows stay **BLOCKED** even when both installed versions match. Expect exit 2 on today's bench. H01 cannot certify a walk, live sync or a particular binary's source revision.

## Configure once

Connect the paired iPhone SE by cable and the authorised Galaxy Tab A SM-T580 (Android 8.1, API 27) by USB. Leave the existing Mac dashboard running with exclusive Wi-Fi/TCP access to SARN. Keep Mesh Toolkit off that receiver.

From the repository root in Terminal:

```sh
export PATH="$HOME/Library/Android/sdk/platform-tools:$PATH"
adb devices -l
xcrun devicectl list devices
mkdir -p "$HOME/.dog-tracking"
cp -n tests/hardware/config.example.json "$HOME/.dog-tracking/h01.json"
open -e "$HOME/.dog-tracking/h01.json"
```

Keep the file outside Git. Never paste raw inventories, passwords or keys into reports or issues. Fill in:

- `tablet_serial` from the USB ADB row and `iphone_identifier` from the Xcode Identifier column. Match the exact devices, including case.
- `tiff_node` for iPhone BLE, `berry_node` for tablet BLE and `sarn_node` for the dashboard. Use three distinct lowercase mesh IDs like `!10000001`. These are expected assignments only.
- `host` and `port` for the existing dashboard on this Mac. Use its numeric private IPv4 or loopback address, without a URL scheme. `sarn_host` and `sarn_port` are the independently known radio TCP endpoint, not the dashboard. Verify against the radio configuration before changing an expectation.

## Run and read the results

```sh
python3.12 tests/hardware/preflight.py --config "$HOME/.dog-tracking/h01.json"
echo $?
```

Every invocation writes [ignored](../../.gitignore) `test-reports/hardware/<UTC>/report.txt` and `report.json`. Schema 1 records case, UTC, clean checkout SHA, status, exit code and checks with name, requirement, status and detail. Mobile evidence includes package and expected/installed version and build when available. The SHA identifies the runner checkout only. Unknown or dirty source blocks verification.

| Result | Meaning |
| --- | --- |
| PASS | Required evidence matches. Overall exit 0 requires the complete required inventory. |
| FAIL | Contradictory configuration assigns one node to different roles. Exit 1 takes priority. |
| BLOCKED | Missing, ambiguous, malformed, unsupported or mismatched evidence, including an unavailable tool, timeout or wrong build. Exit 2. |
| NOT RUN | No usable configuration or unsupported host. Required omissions block the result. Independent probes can still run with partial configuration. |
| NOT APPLICABLE | Mesh Toolkit is excluded from H01. |

Report write errors exit 3. Invalid CLI syntax exits 2 before a run. Each subprocess has an 18-second limit, devicectl has 12 seconds and the single local HTTP GET has 5 seconds. No retries. The service must return a matching connected receiver, transport and target from `/api/state`. HTTP success alone proves none of these. A token challenge blocks the check. Do not lower access controls.

## Synthetic controls

Run `python3.12 tests/hardware/controls.py -v` independently. These exercise the parsers and verdicts with fictional evidence and no connected equipment. A green control suite does not count as a physical pass. The [ordinary regression suite](../README.md) remains separate.

## H02 · Observe receiver synchronisation

Use the same private mapping and prerequisites as H01. Connect the tablet to its assigned handheld in Dog Tracking and leave **Tracking → Handheld receiver** visible with the ID and **Disconnect** on screen. Keep the tablet unlocked, the iPhone paired by cable and the existing dashboard running. From the repository root run

```sh
export PATH="$HOME/Library/Android/sdk/platform-tools:$PATH"
python3.12 tests/hardware/preflight.py --sync --config "$HOME/.dog-tracking/h01.json"
```

This is a manual, point-in-time observation of established sessions. It never taps Connect, launches an app, changes radio settings or opens a second radio client. Each observation follows the clean checkout, host and mapping checks. The tablet also needs a matching installed build. H02 keeps schema 1, case `H02`, H01's required rows and exit codes. A valid live ID contradicting its assignment is **FAIL**. Incomplete evidence is **BLOCKED**, and unmet prerequisites leave dependent checks **NOT RUN**. A single passing row cannot certify the entire bench.

- Android reads current window focus and streams one UI Automator hierarchy via ADB into memory. The app must show Connected, a unique handheld ID in a ready-only text field and an enabled Disconnect button in that section. Saved profile buttons, advertisements and names cannot establish identity. A clipped view or unsupported layout may block the check. No screen dump is saved by the runner.
- The dashboard must report the expected node and Wi-Fi/TCP endpoint, connected status, no transition and a subscription generation in one local state response. The generation stays private. This confirms the application's ready state and does not prove recent RF delivery.
- iPhone inventory confirms only device and app metadata. Xcode 16.2 devicectl cannot query the live view hierarchy. Even with a wired matching build, iPhone identity stays **BLOCKED** pending an approved, signed physical UI test reading localID with Disconnect in the Handheld receiver section of the foreground app. A saved name or Bluetooth identifier is insufficient.
- Backend build stays **BLOCKED** until independent running-revision evidence is available, for example a process-bound build manifest. The checkout SHA, configured version and HTTP success cannot establish this. Expect no overall H02 pass with these gaps.

Run the synthetic controls above for both cases. They simulate missing and contradictory evidence without accessing a device. Keep raw device and service data private.
