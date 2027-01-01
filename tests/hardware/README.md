# Local hardware acceptance

## Mac dashboard

Double-click **[Hardware Tests.command](Hardware%20Tests.command)** here in Finder, or run `.web-env/bin/python -B tests/hardware/dashboard.py` from the repository root. The window runs locally. No server, radio or test starts when you open it. Use a clean checkout and Python 3.12 with Tk (`.web-env/bin/python -m tkinter` opens a sample window). The launcher uses the same `.web-env/bin/python` as Start Dashboard.command and stops if the environment is missing. It never silently falls back to system Python. For H08 and Run all use the same Python environment and revision as the verified bench service with the [backend requirements](../../backend/tracking_service/requirements.txt) installed. To choose another interpreter, run `HIL_PYTHON="/path/to/venv/bin/python" "tests/hardware/Hardware Tests.command"`.

From the repository root, create the environment only if missing. The last line adds Mesh Toolkit and browser test dependencies for a combined Mac bench. Hardware tests alone do not need Playwright or Qt.

```sh
test -x .web-env/bin/python || python3.12 -m venv .web-env
.web-env/bin/python -m pip install -r backend/tracking_service/requirements.txt
.web-env/bin/python -m pip install -r apps/desktop/requirements-py312.txt playwright==1.56.0
```

Use the same interpreter for the verified bench launcher below. A normal web dashboard launch alone does not provide H08 process provenance.

**Run backend** checks for a verified instance or starts the existing trusted-LAN service after confirmation. Other devices on the trusted network may see positions. First configure the dashboard's Wi-Fi receiver in its web settings. The button checks the saved endpoint and uses the existing database and launcher mapping. It never replaces a busy service. Wait for the build, live peer and socket checks before testing. If startup cannot be confirmed, check whether the service is already running. Closing this window leaves it running. The CLI launch below remains available.

**Device discovery** runs when Bench setup opens or you press **Refresh devices**. Select a wired, paired iPhone SE, an authorised USB tablet and the Mac's local address. Trust or unlock the device and refresh if missing. The existing model and OS checks still apply. **Find Wi-Fi radios** reads local Meshtastic advertisements and fills the selected IP and port without connecting. Manual entry remains available. Discovery never changes a saved assignment by itself. Radio IDs must be confirmed independently of device names. The save destination appears below the fields.

1. **Bench setup** maps the iPhone CoreDevice UUID and Android ADB serial to expected Meshtastic node IDs. Enter three distinct IDs in `!1234abcd` format. Enter the dashboard Mac’s local IPv4 and HTTP port and the Wi-Fi radio’s IPv4 and TCP port. Save writes only the ignored `test-inputs/hardware/h01.json` in this checkout, replacing it after confirmation. It does not pair devices, change the dashboard service or modify the radios. Keep the bench launcher's mapping consistent. The report names TIFF, Berry and SARN denote the iPhone, tablet and dashboard roles respectively.
2. Connect and unlock the phones, open Dog Tracking and expand each opposite profile on Status. Use the installed signed test plan below. Start with **Observe H01–04**, leaving **Retry saved radio** unchecked for passive connections. H01 checks the installed builds and backend without opening Tracking. H02 adds live receiver checks. H03 and H04 share a listening window. Use **Run** on any row for a single verdict.
3. **Window** sets the individual observation or recording window, 6–900 seconds. It is not a total suite deadline. Choose one or both mobile targets for H06/H07. Window and target persist in ignored `console.json` after launch. Retry resets to off when the window opens.
4. For H05 or **Run all 8**, verify the private group independently and use **Message plan** to create a one-use `h05.json` valid for about 58 minutes. Follow the Keychain instructions below first. Only the Keychain command supplies the password directly to the suite through a pipe. Never renew a plan to repeat an uncertain submission. Confirm the listed live actions once at launch. They include a real message, app interruptions and temporary service downtime. Run all requires all prerequisites up front.
5. Watch **Live evidence** for timestamps, progress, fresh packet ages and check results. If prompted, unlock the device or approve automation locally. After a blocked case fix the prerequisite before rerunning. The console cannot bypass a lock or detect every OS prompt. **Stop safely** requests interruption once. Wait for cleanup and confirm restoration before closing. Do not force quit.
6. **View report** opens this run’s saved text. **All reports** opens the numbered folders in Finder. Progress alone never establishes a pass. Missing, stale or inconsistent report evidence gives an incomplete result. Keep reports private.

## Command line

Run from the repository root on the Mac with the private H01 mapping described below. Runs locally without AI or CI. The default command never transmits. The active mode below can send one private TEST message. Start with a short read-only run.

```sh
python3.12 tests/hardware/suite.py --seconds 30
python3.12 tests/hardware/suite.py H01 H02
python3.12 tests/hardware/suite.py H03 H04 --seconds 180
python3.12 tests/hardware/suite_controls.py -v
```

With no case names the launcher selects all eight. Duplicate names run once. All case runners prefer `test-inputs/hardware/h01.json` and fall back to `~/.dog-tracking/h01.json` when absent. Explicit `--config PATH` takes precedence. Unsafe local inputs stop the run. The observation window defaults to 180 seconds (6–900). Run from a clean commit. Keep the dashboard on its verified bench launcher.

### Automatic tab selection for H01–H04

From the repository root, run once after connecting both handhelds and leaving Dog Tracking in the foreground on both unlocked devices. Keep the opposite profile visible on the map so its Status row is expanded. Close dialogs and leave the screens alone during selection.

```sh
python3.12 tests/hardware/suite.py H01 H02 H03 H04 --auto-tabs --signed-ios
```

H02 selects Tracking. H03/H04 share one Status selection and observation window. The apps stay on the last tab. The tablet requires a stable five-button navigation bar. If adb is missing from PATH the runner also checks Android Studio’s default macOS SDK. For iPhone, install the updated signed Handheld test runner once and use its matching original plan. The suite sets HIL_AUTO_TABS only in a disposable plan. An older runner ignores this flag. iOS may still require Touch ID. No automatic provisioning, unlocking, reconnect, visibility changes or permission approvals.

Samsung may append ON to the visibility label. Android requires the checked switch on the assigned profile. On iOS the same switch may appear as an enabled wrapper and one enabled nested control. Independent or conflicting switches cannot qualify.

A tab tap cannot satisfy a receiver or freshness check. Missing evidence still blocks acceptance. Without --auto-tabs follow the manual tab instructions below. H05–H08 remain attended unless you explicitly arm the suite.

| Cases | What to expect |
| --- | --- |
| H01 and H02 | H01 needs no Tracking screen. For H02 show Tracking or use automatic tabs. Shared checks run once and each case receives its own verdict. |
| H03 and H04 | Show the expanded opposite profile in Status for mobile evidence. One window measures position and battery separately. Only requested outcomes count. |
| H05 | Blocked by default. See the private plan instructions below. Select one source with `H05 --source dashboard --plan PRIVATE_PATH --signed-ios`. Only the operator presses Send. |
| H06 and H07 | Blocked by default. For an attended interruption or restart append `--target tablet`, `--target dashboard` or `--target iphone --signed-ios`. This arms **both** if both are selected. |
| H08 | Checks dashboard ownership only. Use `H08 --handoff` for the attended exclusive recording procedure below. |

Prefer one attended operation at a time. A full invocation can combine those flags, covering one declared message source and lifecycle target. It does not certify every permutation. Use `--signed-ios` only after physical XCTest works. A successful runner launch alone cannot establish a live peer. For H02 and H03 together, switch the tablet from Tracking to Status when the launcher announces H03. Actions recheck their own live safety prerequisites. An incomplete attended case or invalid runner evidence stops later cases. Restore the original bench manually if confirmation is missing.

Each suite run creates one private numbered folder with `report.txt` and `report.json` plus a subfolder for each selected case. Both show per-case and individual check outcomes. The JSON `checks` map keeps the original statuses. A parallel `reasons` map gives fixed guidance for each check, also printed in both text reports. Unrecognised diagnostics use a generic hint so private device text never enters suite reports. Raw payloads, identifiers and runner details are omitted. Standalone commands below retain their detailed reports. PASS requires every selected case. FAIL means a contradiction, BLOCKED means insufficient evidence or missing opt-in, and NOT RUN identifies unselected or prevented work. Exit 0 means selected cases passed, 1 a failure, 2 incomplete or invalid arguments and 3 a report error. A read-only full run cannot pass the attended cases.

## One automatic bench run

Use only on an idle, dedicated Mac bench. This mode **sends a real private group TEST message, disconnects and restarts the two mobile apps, then temporarily stops the dashboard**. Do not use it during a hike, while editing, with pending messages or if anyone relies on the dashboard. Opening a chat can mark messages read. Keep other clients and automatic service supervisors off SARN. Do not interact with either device during a run.

1. Use one Python 3.12 environment for both the verified launcher and suite. Install the [backend requirements](../../backend/tracking_service/requirements.txt) with `python -m pip install -r backend/tracking_service/requirements.txt`. Use the same clean Git revision for both processes. Check the launcher mapping in `~/.dog-tracking/h01.json` matches the suite mapping. Follow **Backend launch evidence** below.
2. Build and install this revision of the standalone Handheld test runner once. Keep its original signed plan private. Both apps must be foreground, unlocked, already paired with the right saved handhelds, on English screens with no dialogs, profiles visible and Hiking off. Approve iOS automation when requested. An older runner cannot execute these actions.
3. Independently confirm the private channel on all three devices and create a fresh, expiring H05 plan using the example below. For automatic H05 supply the current dashboard password as one line through a pipe. For example, create a dedicated generic password in macOS Keychain Access with service `DogTracking-HIL` and your Mac username as account. Verify access once before unattended use. Do not put credentials in the plan, command line, shell history or reports. The runner does not search Keychain itself. It authenticates once through the verified local dashboard, uses its in-memory 15-minute grant and attempts logout on exit. Missing permission, a locked Keychain or an expired grant can block a run. There is no interactive fallback or automatic resend. The command below authorises one live send with no confirmation during execution. Never use shell tracing.

```sh
/usr/bin/security find-generic-password -s DogTracking-HIL -a "$USER" -w | \
  python tests/hardware/suite.py --automatic --signed-ios --connect-saved \
  --source dashboard --plan test-inputs/hardware/h05.json --target both --handoff
```

- **H02** optionally taps the saved Retry on an idle, disconnected device. The iPhone first checks the live identity. A mismatch fails immediately. After a recovery attempt the runner requires a fresh identity check. Omit `--connect-saved` to require existing connections. A missing or mismatched live ID blocks further actions. No scanning, pairing, GPS reconfiguration or lock bypass.
- **H05** selects the planned chats and requires matching peer and channel evidence before one dashboard submission. Both phones must independently show the exact token, sender and timing. A timeout is unconfirmed. Never resend an uncertain challenge. Keep the existing private one-shot reservation even if the run fails. The suite cannot verify encryption keys or prove continuous identity between snapshots.
- **H06/H07** exercise tablet then iPhone. Disconnect uses the existing UI. Restart uses Android package force-stop and explicit launch, or XCTest terminate and launch. Neither clears data. Only the saved receiver may be retried. Recovery, retention, new traffic and final restoration are checked separately. Interrupted or unproven recovery blocks further actions. The dashboard-only lifecycle variant remains attended.
- **H08** sends one termination signal to the verified standalone dashboard after ownership checks. It waits for release before recording, then attempts to restore the same source revision, database, binding and sole SARN worker. The replacement runs detached. Sessions and transient state can be lost. If restoration is unconfirmed, check the listener, database and socket ownership before manually relaunching. No script can guarantee restoration after forced process termination or power loss.

To isolate a case use e.g. `python tests/hardware/suite.py H06 --automatic --target tablet`, `python tests/hardware/suite.py H07 --automatic --signed-ios --target iphone` or `python tests/hardware/suite.py H08 --automatic --handoff`. Each command is live. For fictional tests only, use `python tests/hardware/active_controls.py`. Check the numbered report for skipped cases after a failure. Never interpret a partial run as full acceptance.

## Finding your reports

Look in `test-reports/hardware/`. For example, the first two launches on 31 December create `2026-12-31_run-001/` and `2026-12-31_run-002/`. All commands share one sequence. The date is the Mac’s local date at the start of the run. The counter resets at local midnight, even if an earlier run is still going. An interrupted run can leave an empty or partial folder. Its number stays reserved. Older timestamped and random folders remain unchanged.

Open `report.txt` for the summary. JSON includes the start time with UTC offset, local timezone and UTC timestamps. For a suite, open a selected case such as `H02/report.txt` for its individual results. Standalone H03 and H04 share one invocation and write to `H03/` and `H04/` inside it. Other standalone commands write directly in their numbered folder. Test allocation without devices using `python3.12 tests/hardware/report_controls.py`.

# H01 · Read-only Mac bench preflight

Run from a clean checkout with Python 3.12, Git, curl, Xcode with devicectl JSON support and Android SDK Platform Tools. No Python packages, AI services, signing or CI jobs are needed for the default checks. The default runner observes installed metadata and the existing service. Run `python3.12 tests/hardware/private_controls.py` for fictional Git, path and plan checks. Extra bench actions require explicit flags.

H01 passes independently when all six checks pass: clean checkout, valid mapping, macOS host, Android USB and iPhone wired build inventories, and a responding dashboard API with verified backend provenance. It does not need Bluetooth, a connected receiver or signed UI automation. A missing backend receipt still blocks H01. Run H02 to verify the Wi-Fi subscription and both live Bluetooth identities. If a receiver is disconnected, H01 can pass while H02 and the combined run remain blocked.

## Configure once

Connect the paired iPhone SE by cable and the authorised Galaxy Tab A SM-T580 (Android 8.1, API 27) by USB. Leave the existing Mac dashboard running with exclusive Wi-Fi/TCP access to SARN. Keep Mesh Toolkit off that receiver.

From the repository root in Terminal:

```sh
export PATH="$HOME/Library/Android/sdk/platform-tools:$PATH"
adb devices -l
xcrun devicectl list devices
umask 077
mkdir -p test-inputs/hardware
git check-ignore -v test-inputs/hardware/h01.json
cp -n tests/hardware/config.example.json test-inputs/hardware/h01.json
open -e test-inputs/hardware/h01.json
```

For an existing setup, copy your own mapping instead of the example. Use mode 700 on both directories and 600 on private input files. Never force-add private files. The root `/test-inputs/` rule must be active and the directory absent from both Git’s index and HEAD.

| Local path | Contents |
| --- | --- |
| `test-inputs/hardware/h01.json` | Private bench mapping |
| `test-inputs/hardware/Handheld.xctestrun` | Original trusted device plan matching the installed standalone runner |
| `test-inputs/hardware/DerivedData/` | Optional private signed build products |
| `test-inputs/hardware/work/` | Temporary plan copies, H08 scratch CSV and fictional controls, cleaned on exit |
| `test-reports/hardware/YYYY-MM-DD_run-NNN/H02/evidence/ios-*/proof.xcresult` | Private signed evidence under the observed case |
| `test-reports/hardware/` | Numbered redacted reports |

H08 binds only its isolated recorder process to its disposable work folder. The desktop app and recordings stay unchanged. Signed observations keep separate evidence bundles inside the case folder. Joint H01/H02 observations use H02. Joint H03/H04 observations use H03, or H04 when selected alone. Never share raw Xcode bundles, which can contain private screen contents. The runner checks both root ignore rules and refuses linked paths or tracked artifacts. The dashboard launcher and database retain their existing home-directory paths. Keep its mapping consistent with the local copy. H05’s one-use reservations also stay shared across checkouts to prevent accidental resends. Keep all private inputs outside version control. Never paste raw inventories, passwords or keys into reports or issues. Fill in:

- `tablet_serial` from the USB ADB row and `iphone_identifier` from the Xcode Identifier column. Match the exact devices, including case.
- `tiff_node` for iPhone BLE, `berry_node` for tablet BLE and `sarn_node` for the dashboard. Use three distinct lowercase mesh IDs like `!10000001`. These are expected assignments only.
- `host` and `port` for the existing dashboard on this Mac. Use its numeric private IPv4 or loopback address, without a URL scheme. `sarn_host` and `sarn_port` are the independently known radio TCP endpoint, not the dashboard. Verify against the radio configuration before changing an expectation.

## Run and read the results

```sh
python3.12 tests/hardware/preflight.py
echo $?
```

Standalone H01 writes [ignored](../../.gitignore) `test-reports/hardware/YYYY-MM-DD_run-NNN/report.txt` and `report.json`. Schema 1 records case, UTC, clean checkout SHA, status, exit code and checks with name, requirement, status and detail. Mobile evidence includes package and expected/installed version and build when available. The SHA identifies the runner checkout only. Unknown or dirty source blocks verification.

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
python3.12 tests/hardware/preflight.py --sync
```

Without additional flags this is a manual, point-in-time observation of established sessions. It never taps Connect, launches an app, changes radio settings or opens a second radio client. Each observation follows the clean checkout, host and mapping checks. The tablet also needs a matching installed build. H02 keeps schema 1, case `H02`, H01's required rows and exit codes. A valid live ID contradicting its assignment is **FAIL**. Incomplete evidence is **BLOCKED**, and unmet prerequisites leave dependent checks **NOT RUN**. A single passing row cannot certify the entire bench.

- Android reads current window focus and streams one UI Automator hierarchy via ADB into memory. The app must show Connected, a unique handheld ID in a ready-only text field and an enabled Disconnect button in that section. Saved profile buttons, advertisements and names cannot establish identity. A clipped view or unsupported layout may block the check. No screen dump is saved by the runner.
- The dashboard must report the expected node and Wi-Fi/TCP endpoint, connected status, no transition and a subscription generation in one local state response. The generation stays private. This confirms the application's ready state and does not prove recent RF delivery.
- For the iPhone, devicectl confirms metadata only. Use the optional signed observation below for live evidence.
- Both H01 and H02 check backend provenance separately. An ordinary dashboard launch has no bench receipt and remains **BLOCKED** even if the subscription passes.

Run the synthetic controls above for both cases. They simulate missing and contradictory evidence without accessing a device. Keep raw device and service data private.

## Optional H02 bench actions

Keep the bench attended, unlocked and idle. Confirm the saved tablet receiver is the intended device and open Tracking on both devices. Run either or both flags only when authorised.

```sh
python3.12 tests/hardware/preflight.py --sync --retry-tablet --signed-ios
```

- **--retry-tablet** taps the existing saved Retry once only when Tracking is disconnected and the enabled button has stable bounds across two observations. Do not interact during the run. It waits 12 seconds then reads the live ID. It never selects a scan result or accepts pairing. If Retry is disabled, manually connect the intended handheld in Tracking, resolve any pairing yourself and rerun without the flag. An already connected wrong peer fails.
- **--signed-ios** uses [Handheld](ios/Handheld.swift), an independent physical UI test project with no production target. With a local mapping this requires the installed runner and original plan below. Only the legacy configuration without a plan uses the app project's team to build for the configured wired destination. Xcode needs an existing development profile for `com.dcotz.DogTracking.Handheld.xctrunner` and may install its test runner. No automatic registration, trust approval or app launch. Open the connected Handheld receiver section in Tracking before testing. XCTest needs the foreground app, Connected, the local ID after the Bluetooth label and Disconnect together. Off-screen, missing, skipped or ambiguous evidence blocks verification. The wrapper requires a single matching ID digest and the named passing test in a successful run. Allow 180 seconds for Xcode. Keep private Xcode results in the numbered case evidence directory. Never share raw logs, screenshots or hashes.

### Already installed iPhone runner (Xcode 16.2)

If CoreDevice reports error 1001 about DSTROOT, use the original trusted, local Handheld build-for-testing plan matching the installed signed runner. Only use your own Xcode output. With the local mapping, supply the original device plan before using `--signed-ios`. Copy it with mode 600 to `test-inputs/hardware/Handheld.xctestrun` for automatic selection or point the environment variable below at a private original plan. Explicit plans take priority. No installation or provisioning is attempted on this path. A copied destination-only plan is invalid. File checks cannot authenticate the original build or prove the installed runner matches it. Set the variable for this invocation only.

```sh
DOG_TRACKING_INSTALLED_XCTESTRUN="/absolute/path/to/Handheld_Handheld_iphoneos18.2-arm64.xctestrun" \
  python3.12 tests/hardware/preflight.py --sync --signed-ios
```

The launcher copies the plan privately and uses Xcode’s UseDestinationArtifacts mode with test-without-building. It does not provision, install or fall back to a build if the supplied plan fails. Bundle presence cannot certify that an installed test binary matches a particular checkout.

If XCTest times out enabling automation before the test begins, check the device first. With the iPhone wired and unlocked, check Settings → Developer → Enable UI Automation if available, resolve any trust prompts yourself, then leave Dog Tracking open on Tracking with the connected handheld details visible. Keep the screen awake. Retry only after the prerequisite changes. A launch or skip alone remains BLOCKED.

### Signed XCTest evidence

Both signed launch paths require a successful xcodebuild exit and a fresh private result bundle. The wrapper reads Xcode 16.2 summary, tests and action JSON with xcresulttool. It requires exactly one passing Handheld UI test on the configured physical iPhone, no failures or skips, and the requested method's own markers. Parent log copies cannot establish a result. Missing or contradictory evidence blocks verification. A valid live identity differing from the configured receiver fails. Status, chat and lifecycle checks retain their own payload and timing rules. No console success banner is required. Run the fictional wrapper checks with `python3.12 tests/hardware/xcproof_controls.py`.

### Tracking snapshot checks

H02 and connected H06/H07 observations read two immutable accessibility snapshots. Keep the full Handheld receiver section available, from its heading through Reset receivers. Both samples must show Connected, the same Bluetooth identifier followed by one live node ID, and the Disconnect button. Saved names and unrelated profile IDs cannot substitute. Missing or changing evidence blocks acceptance. Status and Messages already use immutable snapshots.

After changing Handheld.swift, coordinate a new test-only build and installation before physical verification. Reusing an old destination plan cannot update the installed binary. To exercise the selector with fictional data on the Mac without signing or touching a phone, run from the repository root.

```sh
mkdir -p test-inputs/hardware/work
out=$(mktemp -d test-inputs/hardware/work/snapshot.XXXXXX)
xcrun swiftc tests/hardware/ios/Handheld.swift tests/hardware/ios/SnapshotControls.swift -o "$out/check" && "$out/check"
rm -f "$out/check" && rmdir "$out"
```

## Backend launch evidence

Use only on the existing trusted-LAN Mac bench. Confirm the private config host and port match the authorised LAN binding. Use the existing dashboard Python environment and default database in `~/.dog-tracking`. Stop its owning service first and ensure it cannot restart. Keep Mesh Toolkit disconnected. Never start two clients.

```sh
.web-env/bin/python -IB tests/hardware/bench_server.py launch
```

[The launcher](bench_server.py) refuses a busy listener or dirty checkout. It creates a fresh private, read-only Git snapshot of the service, radio, web and launcher files, then starts the normal backend in isolated Python with bytecode writes disabled. It uses the normal database lock, existing settings and trusted-LAN access. It does not edit the database configuration. Stop with Ctrl+C when running in the foreground. Wait for complete shutdown before restoring the original service. Each launch retains a private snapshot and receipt under `~/.dog-tracking/bench-*`.

Run H01 or H02 from another terminal. The verifier locates the listening PID, checks its working directory, open receipt, start time, executable, entry point, port and sealed files against the launch commit and current Git archive. Keep the launch commit accessible in local Git history. A different commit with identical verified files can pass and reports the actual launch revision. Missing history, stale receipts or changed source block verification. This is local evidence against accidental drift, not tamper-proof attestation against the Mac account owner. Third-party packages and the Python runtime are outside the source digest.

## H03 GPS and H04 battery telemetry

After H01 and H02, leave the same dashboard running with both owned handhelds registered as trackers. Keep its launch commit available in local Git history. Leave both mobile apps connected to their assigned radios. On the tablet open **Status**, expand the opposite tracker and keep that row and receiver header visible. Use the H01 private configuration and ADB path.

```sh
python3.12 tests/hardware/observe.py --tablet --seconds 180 --poll 5 --max-age 60
```

[The observer](observe.py) reads the existing local API. It never opens a radio, sends a packet or starts an app. Only the suite with --auto-tabs can select Status. Choose a window longer than the expected transmission intervals. Polling is 2 seconds or longer, strictly below the window of at most 3600 seconds. Maximum age is 1–90 seconds. Setup and final provenance checks are separate. In-flight bounded tool calls can finish after the observation deadline. The dashboard exposes latest state only, so intervening packets can be missed.

- Each subscription starts with a baseline. Loss, malformed snapshots, clock rollback or a new session require a new baseline and fresh observations. Reports identify successful observations during the window, not current tracker availability. A sender's packet ID must be new. Source, radio reception and import clocks must independently advance beyond baseline, within the age limit. Keep device clocks synchronised.
- H03 requires valid coordinates and a GPS fix timestamp. Stationary coordinates may repeat. A position report time or a fresh radio receipt cannot replace a missing fix. The backend filters no-fix packets, so absence alone cannot diagnose GPS lock.
- H04 uses its own telemetry sample time, radio reception and import. Zero through 100 percent and explicit powered state are supported. Missing battery or missing time stays unconfirmed. Position traffic never refreshes telemetry.
- Optional **--tablet** checks the installed tablet build and reads its foreground Status screen through ADB. It compares the connected receiver and opposite sender, new phone and radio receipts, source age and, for telemetry, the displayed value. Only second-resolution ages are usable. Matching allows two seconds of clock tolerance plus screen capture time. This corroborates timing, not exact packet identity or coordinate equality. Omission leaves a required row NOT RUN.
- Optional **--signed-ios** uses the same physical runner and local signing prerequisites as H02. Only use it with approval and an existing profile. It does not request provisioning or start the production app. Add the flag to the command above for both mobile checks. The runner selects only `testStatus` for this step and only `testLivePeer` for H02. The installed build and wired destination must match first. One XCTest runs concurrently with polling, sampling the foreground Status screen 20 times about three seconds apart. Allow up to 180 seconds for Xcode in addition to device checks. A cold build may miss a short observation window.
- The iPhone observation requires a connected TIFF header with local ID and the expanded Berry row in the same accessibility snapshot. Phone receipt, radio receipt and GPS fix or battery sample must each be in seconds and demonstrably after baseline. The battery value must match the dashboard, including powered state. H03 and H04 are independent. Saved, unknown, minute-rounded or ambiguous evidence cannot qualify. The harness emits timing and per-snapshot digests to private XCTest output. Only fixed summaries reach reports. Keep Xcode logs private.
- Both mobile checks corroborate timing against the dashboard. They cannot establish identical packet IDs or precise coordinates. A zero-second display qualifies only when the lower time bound still clears baseline and the source matches. Keep clocks synchronised. Missing requested evidence blocks the affected case. Omitting a mobile option leaves its required row NOT RUN. A successful unsigned build or synthetic test cannot certify the live UI. These observations cannot replace H02 acceptance.

One invocation writes separate schema 1 reports for H03 and H04 with role labels, timing and outcomes. No actual positions, identifiers, messages or channel data are recorded. Exit 1 indicates contradictory identity, 2 incomplete evidence including a timeout, 3 report write failure and 0 requires both complete inventories. Run `python3.12 tests/hardware/observation_controls.py -v` for isolated fictional controls without connecting to the bench.

## H05 · Supervised private group message

[H05](messages.py) checks one source and two independent recipients per run. In standalone mode the operator alone uses Send. Automatic mode uses the authenticated dashboard API once. It cannot verify channel encryption, membership or keys from a channel name. Do not arm until the owner has independently verified that all three slots refer to the same authorised private group on the owned radios. No public channel, location, assistance or emergency messages.

### Check readiness first

Leave SARN on the existing verified dashboard, the tablet on Berry and the wired iPhone on TIFF. Show **Tracking → Handheld receiver** on both. Use the H01 PATH setup and clean checkout. Run this safe check with each intended source (`dashboard`, `tablet`, `iphone`).

```sh
python3.12 tests/hardware/messages.py --source dashboard
```

Without the signed test and explicit arming this cannot release a token or pass H05. No signed test is attempted by default. The optional **--signed-ios** flag uses the existing H02 profile and project without requesting provisioning updates. All H02 prerequisites must pass. If trust, pairing, access, evidence or signing is missing, stop.

### Authorised session only

Create an owner-only file at `test-inputs/hardware/h05.json` or `~/.dog-tracking/h05.json` (mode 600). Use the same case ID across all three runs. This fictional example is intentionally inactive.

```json
{
  "case": "00000000000000000000000000000000",
  "private_verified": false,
  "expires": 0,
  "channel": "Fiction",
  "slots": {"iphone": 2, "tablet": 3, "dashboard": 1}
}
```

Use a new random case ID from `python3.12 -c 'import secrets; print(secrets.token_hex(16))'` once per approved session, the independently verified exact channel name and local slot numbers, and a Unix expiry at most one hour ahead. Set `private_verified` to true only after verification. Never include credentials or channel keys. Synchronise clocks, keep the Mac and Android in the same time zone, and ensure English UI labels. The Android parser supports English month-name dates with 12-hour US or 24-hour day-first times. Unrecognised dates block acceptance.

```sh
python3.12 tests/hardware/messages.py --plan test-inputs/hardware/h05.json --source dashboard --signed-ios --arm
```

1. Start with Tracking visible. When prompted, open the designated chat on each mobile, keep both drafts empty and select the corresponding dashboard channel. Unlock the dashboard through its normal UI. Only the browser handles credentials. Check the dashboard selector yourself because the state API exposes active slots, not the browser selection. Type READY within 90 seconds.
2. The runner checks both active chat titles and the subscribed dashboard slot and generation. A local exclusive marker under `~/.dog-tracking/h05-used` consumes this case and source before revealing a random TEST token. Never reuse or reset it, even after an interruption.
3. Only when the token appears, verify the source and private selection again and send the exact token once within 30 seconds using the designated app. Abort if anything changes. Never resend an unconfirmed message. Keep the chats foreground and the bubble visible. The receipt window is 60 seconds from token release. The final observations and bounded XCTest calls can take longer.
4. When prompted, return both devices to Tracking for identity rechecks. Review the schema 1 H05 reports. Only proceed to another approved source after reviewing the results.

One confirmed local write (Sent to handheld or the dashboard SDK-confirmed sent row) and two distinct matching inbound receipts are required. Receipt time cannot precede the submission second. Catch-up or phone-import labels, missing writes and ambiguous evidence cannot prove delivery. A contradiction or observed duplicate fails. Missing prerequisites block the case and leave unattempted rows NOT RUN. The standard exit codes apply.

The runner checks visible history and API state at observation time. It cannot prove packet-ID deduplication, continuous session identity between checks, absence of off-screen duplicates or the RF path taken. Keep terminal and Xcode output private. Reports contain only role labels and fixed outcomes. Run `python3.12 tests/hardware/message_controls.py -v` for fictional controls without using any devices.

## H06 link recovery and H07 restart

[The lifecycle runner](lifecycle.py) observes one endpoint per invocation. The standalone mode only observes. The explicitly armed suite can restart mobile processes and select the supported controls. Use only the attended private bench with the verified launcher, a numeric SARN LAN address, the original database, idle hiking and no other radio clients. Preserve the H01 environment and checkout history. Keep TIFF registered on the dashboard and tablet, and Berry on the dashboard and iPhone.

Start with a read-only rehearsal. A rehearsal never requests an interruption and cannot pass the entire case.

```sh
python3.12 tests/hardware/lifecycle.py --case H06 --target dashboard --seconds 180
python3.12 tests/hardware/lifecycle.py --case H07 --target tablet --seconds 180
```

For an authorised physical test add `--supervised` in a local interactive terminal. The operator controls all interventions and restoration. **Do not proceed unless you can restore the original session.** The iPhone target requires `--signed-ios` and working physical XCTest. The installed runner must contain the current snapshot selector. Leave this target blocked until resolved. Do not reprovision or repeat a failing launch.

1. Start mobile targets on Tracking with Hiking Mode inactive. Follow prompts between Tracking and Status, keeping the opposite profile expanded. READY advances observation only. The initial live packet and post-recovery packet each have their own 5–900 second window. Choose a window longer than the tracker interval. Each prompt allows 90 seconds. The recovery check allows 180 seconds including the restore prompt. Individual bounded tool calls may finish later.
2. Wait for explicit instructions after the baseline. **H06** uses only the selected app's Disconnect control, then reconnects the original peer. Dashboard Disconnect forgets the endpoint, so have its exact private Wi-Fi selection available first. Wait for the settled offline screen. **H07** closes the app normally or stops the verified dashboard through its existing service owner. Leave it stopped for the process check. If the OS retains the process or the service immediately relaunches, the required exit cannot be proven. Never force-stop, clear storage or change global networking.
3. Restore the same app and receiver when prompted. For the dashboard use the original service owner, binding, environment and database. Never launch another instance while the service or its worker still runs. For mobiles leave the reference dashboard untouched. The runner checks the database and lock owner, the single connected SARN worker's parent and the verified source. A new process is required only for H07. A new dashboard subscription is required after either dashboard interruption.
4. H07 checks the dashboard profile inventory and TIFF's saved position and battery records, or the expanded mobile profile and its original displayed position receipt marked Saved. If newer traffic has replaced the baseline before inspection, retention remains unproven. Both cases require a distinct GPS packet with new fix, radio and import times after recovery. Mobile receipt timing must corroborate it. This is sampled evidence, not continuous proof against an invisible intermediate reconnect. Mobile packet IDs and exact coordinates are unavailable.
5. On interruption, timeout or failure after the action prompt, follow the restoration prompt and verify the original session before leaving. The runner checks readiness again even on failed cases. If the terminal is lost or restoration is unconfirmed, restore through the original owner and rerun the read-only checks. No unattended rollback is possible.

Separate schema 1 reports retain stage outcomes without profile names, IDs, coordinates or raw process data. Exit 0 requires all six stages, including restoration. Contradictions fail, missing evidence blocks, and dependent stages remain NOT RUN. Run `python3.12 tests/hardware/lifecycle_controls.py -v` for the isolated controls.

## H08 Mesh Toolkit Wi-Fi recording

Use the Mac with a clean checkout, H01 mapping and verified H02 dashboard launcher. Run from the repository root. Start with the read-only ownership check.

```sh
python3.12 tests/hardware/toolkit.py
python3.12 tests/hardware/toolkit_controls.py -v
```

The first command should block at release (exit 2). The second uses fictional packets and the real CSV writer without hardware. For an attended capture, use a Python 3.12 environment with the [radio dependencies](../../libraries/radio/requirements.txt) installed. Confirm exclusive access, a numeric SARN address, no automatic service restart and a way to relaunch **the original dashboard revision** with its original database, port and binding. If any prerequisite is uncertain, leave it running.

```sh
python3.12 tests/hardware/toolkit.py --supervised --seconds 180
```

1. Wait for the stop prompt. Stop only the verified dashboard using its normal service controls. Confirm with READY within 90 seconds. The runner checks process exit, listener, database, lock and socket release twice before connecting. Never run another client or supervisor during this window.
2. Wait for the recording and shutdown. This uses the [desktop recorder](../../apps/desktop/position_logger/position_logger.py) with the production Wi-Fi session, not GUI automation. It checks receiver identity, deduplicated non-MQTT TIFF positions with packet IDs, row values, receipt times, gaps, closure and socket release. A stationary tracker is fine. No eligible packets means BLOCKED. This checks arrival and recording, not GPS fix freshness. Choose 5–900 seconds plus up to 120 seconds for setup and cleanup before worker termination. Temporary CSV data stays local and is removed on normal cleanup.
3. At the restore prompt relaunch the same verified dashboard, wait for SARN to connect and type READY within 90 seconds. Restoration is checked even after an interruption or failed capture. If ownership is uncertain, never launch a competing client. Check the original service manually if the terminal is lost or restoration is unconfirmed. The runner never controls dashboard processes. Ownership checks are snapshots and cannot prevent a competing external start.

Reports use the H01 directory and exit codes. Only complete evidence including verified restoration can pass. No settings, outbound mesh messages or production data files are requested or modified by the runner.
