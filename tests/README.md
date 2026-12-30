# Cross-component verification

[Cross-platform packet checks](fixtures/README.md#cross-platform-state-sequence) compare the dashboard, Android and iOS after each of 18 synthetic packets.

Use the [shared scenarios and evidence record](SCENARIOS.md) across applications. The automated checks span components. The final sections cover dashboard field checks.

See the [test effectiveness audit](mutations/README.md) for controlled faults and a separate report on branch pushes.

## iOS

See the [iOS fault audit](ios/README.md#controlled-fault-audit) for targeted controls on committed production code.

The [iOS workflow](ios/README.md) builds the iPhone app and runs XCTest including shared FromRadio replay, disposable profile and chat storage, hiking recovery, alert rules and compass calculations on a fresh simulator. See [Product → Test](../apps/ios/README.md#simulator-checks) for an interactive run. The iOS report is separate from the Python and Android counts.

## Android

The separate [controlled fault audit](android/README.md#controlled-fault-audit) scores the JVM suite against nine temporary production changes.

The [Android workflow](android/README.md) builds the debug APK and runs JVM and simulated API 27 [protocol and recovery checks](android/README.md#protocol-and-recovery) independently of the Python runner. Its report and counts are separate. See [Gradle and Android Studio instructions](../apps/android/README.md#local-jvm-checks).

## Automated checks

Open [Regression tests](https://github.com/dcotz/dog-tracker-lora/actions/workflows/regression.yml) in GitHub Actions. The [workflow](../.github/workflows/regression.yml) runs on branch pushes, PR opening, updates, reopening and marking ready. A push checks its tip. Push each commit separately if each needs its own report. The PR job checks GitHub’s proposed merge commit, so its SHA can differ from the branch run. Merging triggers another push check on main. Actions must be enabled. Fork contributions can require GitHub approval.

Use **Actions → Regression tests → Run workflow**, choose a branch and select **all** or one component. For an earlier run select **Re-run jobs**. Open the run summary for counts and failure details. Download the regression artifact for Markdown and JSON reports. Requested retention is 30 days, subject to repository policy. Setup failures or cancelled jobs may only have logs. The job has read-only repository access, runs on Linux with Python 3.12 and uses hosted Chrome and installs dashboard test dependencies for all, backend and web runs. It needs no credentials, AI or radio. Merge policy stays unchanged.

## Run locally

Install Python 3.12 (minimum 3.10). Double-click **Run Tests.bat** on Windows or **Run Tests.command** on macOS. For automation or single components use the terminal in the repository root. Replace `python` with `py -3.12` on Windows or `python3.12` on macOS as needed.

```sh
python run_tests.py --all
python run_tests.py --fixtures
python run_tests.py --radio
python run_tests.py --desktop
python run_tests.py --backend
python run_tests.py --web
```

Running without arguments selects all. Each run replaces the local ignored `test-reports/report.md` and `test-reports/report.json`. Copy them before the next run to retain them. Local results include working tree edits. The SHA identifies the checkout base, or unknown outside Git. Exit zero means selected checks passed. Failures, errors and empty or entirely skipped components return nonzero. Read the failure details and reproduce with the same component and checkout.

| Component | Automated coverage |
|---|---|
| [Fixtures](fixtures/README.md) | Paired packet and wire examples, synthetic position, telemetry, chat and send lifecycle replay |
| Radio | Scaled coordinates, unset points, [session ownership, cancellation, directory downloads, subscription isolation, GPS recovery, independent battery timing and send timeouts](test_radio_sessions.py) |
| Desktop | Sender identity, console formatting and [CSV capture](test_desktop_capture.py) including RSSI/SNR values, overlapping logs, Stop, timed cutoff, link loss, overwrite protection, isolated write failures and continued logging during a stalled send |
| Backend | Position ordering including RX-only reports, queued points around Track and Resume, SQLite restart, route limits, pause/resume, cache and manual pin rules. Integration adds HTTP, credentials, grant expiry, password persistence, message outcomes and WebSocket checks. |
| Web | Asset links. Integration adds guest map updates, distance, stale GPS with recent radio receipt, battery age, registration, relocking and live stream recovery in Chromium. |

The radio and desktop suites inject events at the worker boundary. They exercise real session queues and write temporary CSVs with a controlled clock. Transport drivers, process timing and Qt are outside these checks. Android and iOS have separate reports. Desktop UI behaviour, real devices and the remaining manual scenarios are outside this report. Use the acceptance guides separately.

## Dashboard integration

The backend packet contract needs the dashboard requirements including the Meshtastic SDK. The default local commands and double-click launchers remain dependency-free. CI adds `--dashboard` automatically. To reproduce the expanded run locally, activate a disposable Python 3.12 virtual environment at the repo root and run

```sh
python -m pip install -r tests/dashboard/requirements.txt
python -m playwright install chromium
python run_tests.py --all --dashboard
```

Select `--backend --dashboard` for storage and API checks or `--web --dashboard` for the frontend. The backend subset needs the Python packages only. See [dashboard setup and scope](dashboard/README.md). Check the scope line in the report before comparing counts.

## Extending the suite

Add standard-library `unittest.TestCase` methods named `test_*` in `tests/test_<component>*.py` using one of the five component names. Put dependency-requiring dashboard cases in `tests/dashboard/` under the backend or web prefix. Discovery runs each matching module through the [shared runner](../run_tests.py). Use synthetic data, exercise production functions and avoid real devices, network calls and user directories. Assertion details appear in artifacts and logs. Keep credentials and personal information out of test inputs. When adding a component, update the runner, workflow choices and this guide together.

## Web dashboard 0.2.0 guest access

**Checks so far** · On macOS the dashboard responded through its LAN IP and hostname. A temporary Bonjour name also worked after 125 seconds. The numeric QR payload was checked separately. Some clients have reported intermittent hostname failures despite working IP access. Cross-device reliability remains unconfirmed.

**Manual checks** · On Windows and macOS launch from the repository root with the documented shortcuts. Scan the QR on another device and verify the numeric HTTP address. On that device try both `http://dogtracker.local:8000` and `http://dogtracker.local.:8000`. Record each result separately. Close the phone browser and reopen the bookmark after at least three minutes without browsing for services. Stop with Ctrl+C and check that the Mac’s dashboard Bonjour helper exits. Restart after an address change and try the bookmark again. Verify guest viewing, blocked edits and sending, unlocked edits, relocking, and token-restricted launch separately. These LAN checks require a real private network.

## Web dashboard 0.1.0

This checklist records the scope of [PR #40](https://github.com/dcotz/dog-tracker-lora/pull/40). It is a manual acceptance guide.

### Checked in development

- The Linux Python launcher and Chromium sessions at desktop and mobile widths exercised shared profiles, live marker updates and SQLite persistence.
- Simulated packets and receiver sessions exercised stale or invalid readings, zero values, channel submission, link loss and retry, receiver switching and local cache sampling. SDK submission cannot confirm over-the-air delivery.
- Temporary databases covered receiver password setup, locking, reset and retention. Simulated map tiles covered layer switching and fallback. Sample positions covered manual placement, two-node distance, independent route controls, trimming, pause segments and restoration after restart.

### Physical acceptance still to record

1. Follow [host setup](../backend/tracking_service/README.md) on Windows and macOS. Check SARN Wi-Fi discovery and manual addressing, then test USB and BLE separately. Use one client per receiver.
2. Run the [browser field check](../apps/web/README.md#field-check) with a real phone or tablet on the LAN, two consenting test trackers, live imagery and a second radio to confirm delivery. Check powered and battery readings, quiet periods and receiver recovery. Compare the latest marker with a stopped track.
3. Stop the service and run the [Mesh Toolkit smoke checklist](../apps/desktop/README.md#smoke-checklist) with the same hardware. Check node download, simultaneous Monitor and Log, Telemetry, channel messaging and clean reconnect. Verify CSV playback separately.

Record the commit, host OS, receiver firmware, transport and observed result for each run. Keep credentials, private messages and real location traces out of Git. A merged change or simulated check does not establish hardware acceptance.
