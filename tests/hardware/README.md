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
