# Cross-component verification

[Mac hardware test dashboard and H01–H08 guide](hardware/README.md) covers the local, on-demand suite. Missing device, build or receiver evidence blocks acceptance.

[Cross-platform packet checks](fixtures/README.md#cross-platform-state-sequence) compare the dashboard, Android and iOS after each of 18 synthetic packets.

Use the [shared scenarios and evidence record](SCENARIOS.md) across applications. The automated checks span components. The final sections cover dashboard field checks.

See the [test effectiveness audit](mutations/README.md) for controlled faults and a separate report on explicit manual request.

## iOS

See the [iOS fault audit](ios/README.md#controlled-fault-audit) for targeted controls on committed production code.

The [iOS workflow](ios/README.md) builds the iPhone app and runs XCTest including shared FromRadio replay, disposable profile and chat storage, hiking recovery, alert rules and compass calculations on a fresh simulator. See [Product → Test](../apps/ios/README.md#simulator-checks) for an interactive run. The iOS report is separate from the Python and Android counts.

## Android

The separate [controlled fault audit](android/README.md#controlled-fault-audit) scores the JVM suite against nine temporary production changes.

The [Android workflow](android/README.md) builds the debug APK and runs JVM and simulated API 27 [protocol and recovery checks](android/README.md#protocol-and-recovery) independently of the Python runner. Its report and counts are separate. See [Gradle and Android Studio instructions](../apps/android/README.md#local-jvm-checks).

## Hosted failures and alerts

Only setup retries automatically. The [Android dependency preflight](android/README.md#dependency-preflight) and [simulator discovery](ios/README.md#simulator-discovery) stop before test execution. No assertion, suite, fault trial or whole workflow is automatically rerun by this code. Run `python tests/report_controls.py` from the repository root to inject timeouts, throttling and unrelated errors without contacting external services.

The combined CI report keeps failed rows red. The optional JSON `category` and Markdown detail distinguish these cases.

- `ASSERTION_FAILURE` requires same-commit evidence from a normal suite or an unmodified audit baseline. Look for unittest assertion IDs, JUnit assertion types with the failing test method in the stack, or named XCTest assertion failures. Missing or unreadable evidence stays incomplete. An assertion flag identifies a test failure and does not by itself prove an application bug.
- `SETUP_FAILURE` identifies a failed Android dependency preflight or exhausted simulator discovery timeout.
- `SURVIVING_FAULT` identifies a controlled mutation that escaped detection. The expected failures of deliberately altered code are never counted as normal test assertions.
- `INCOMPLETE` covers cancellations, missing or rejected evidence and other failures with no positive classification. Check the specific job for build errors, unexpected test exceptions, setup errors or skipped tests. A missing summary is also incomplete. Categories are diagnostic only and cannot turn a failure into a pass.

[GitHub Actions notifications](https://docs.github.com/en/actions/concepts/workflows-and-actions/notifications-for-workflow-runs) filter by workflow conclusion. A failed setup can still generate email. A cancellation before runner assignment cannot be fixed by code inside that job. Inspect prior attempts before manually rerunning the affected job.

For future assertion-only alerts, a separate read-only listener could validate the repository, run ID, attempt and SHA of a completed verification report, then notify once per revision and suite with `ASSERTION_FAILURE`. It must treat artifacts as untrusted data and never execute them. Keep incomplete checks visible in Actions. This listener is not installed and native subscriptions are unchanged.

## Unified verification

### Choosing a check

| Event | Check | Scope |
|---|---|---|
| Feature branch push | [Push feedback](../.github/workflows/fast.yml) | Policy controls plus 41 lightweight checks when Python is affected |
| Push to main after merge | Main sanity | Policy controls plus 41 lightweight checks when Python is affected |
| Draft PR into main marked **Ready for review** | [Candidate gate](../.github/workflows/verification.yml) | Affected ordinary suites on the proposed merge, then a live candidate check |
| Actions → Dog Tracker verification → Run workflow | Manual verification | All ordinary suites at the chosen ref. Tick **Include controlled fault audits** to request all six, without a PR receipt |

A push checks only its tip on Linux. It runs scheduling and reporting controls, plus the standard-library regression subset when Python consumers, shared files or unknown paths change. No push starts Gradle, a Mac, a browser test or a fault audit. Opening, reopening or updating a PR does not start candidate checks. The policy controls run once per workflow, including standalone manual Python checks. Only the requested candidate run can issue a receipt.

### Scope rules for candidate verification

[The planner](../scripts/verification/ci_scope.py) records the input paths, reason, head, base, Git tree and selected suites in `quick-selection.json` for pushes or the `selection` field of `verification.json` for candidates and manual runs. A push compares the previous tip with the pushed tip, or the merge base with main for a new feature branch. A candidate always compares the current base with the entire proposed merge, including earlier commits. Git reports both paths of a move. Never infer scope from the branch name or just the last commit.

- iOS and Android source, resources, build files and platform tests select their own suite.
- Desktop, web, backend and shared radio select the Python suite. Its replay tests exercise multiple consumers together and the web browser tests use the backend. The Python fault panel is available separately.
- Standalone [hardware acceptance](hardware/README.md) lives entirely under `tests/hardware/`. HIL-only changes with recognised docs run policy checks. All ordinary suites are **NOT REQUIRED**. Mixed changes retain the scope of the other files. Physical preflight and synthetic bench controls stay local. Changes to the selector itself still select all ordinary suites.
- Independent groups combine by union. Android plus desktop selects Android and Python, without iOS. Shared packet fixtures, CI and [verification scripts](../scripts/verification/README.md) and unknown paths select all ordinary platforms. A missing or empty comparison selects all ordinary suites. Missing or broken planner code blocks the gate.
- Only allowlisted documentation can omit application suites. Controls still run. Excluded ordinary suites show **NOT REQUIRED**. Audits show **NOT REQUESTED** unless explicitly selected. Requested skips, cancellations or missing proofs fail the gate.
- Audits never start automatically, including on test, fixture or release changes. Consider requesting them manually when changing coverage, audited behaviour or preparing a release. Use **Dog Tracker verification → Run workflow → Include controlled fault audits** for all six, or dispatch one audit directly. A requested audit must pass its full inventory.

### Before merging

1. Develop in a draft PR against main. Once the final push passes, click **Ready for review**. For an already open non-draft PR, convert to draft first. This transition can notify reviewers. Do not toggle repeatedly while a current run is active.
2. Wait for **Dog Tracker verification → Candidate gate** to complete successfully. Follow the run link and copy its numeric run ID. The summary prints the exact recheck command. A failed same-candidate setup can be rerun explicitly. Always inspect earlier attempts.
3. Immediately before merging, use Python 3.10+ and an authenticated GitHub CLI (`gh auth status`) from the repository root with the reviewed test inventory. Run `python tests/candidate.py PR_NUMBER RUN_ID` with both numbers substituted. This downloads only the verification artifact into temporary storage and compares it with the live PR and main. The command does not merge anything.
4. Stop on any error. A different head, base, merge SHA or tree, expired or missing evidence, unsuccessful or incomplete run, or a mismatch in the selected inventories requires investigation. Request new evidence for a changed candidate by returning to draft and marking ready again.

The receipt binds the PR number, base and head, merge commit, Git tree, run and attempt. A green historical check is a point-in-time result. Recheck if anything changes. The command cannot lock the branch between the check and the merge. Repository owners can require the **Candidate gate** status with up-to-date branches after rollout. Workflow changes alone do not enforce this policy or protect against someone editing the verifier itself. Review workflow changes independently.

Open **Actions → Dog Tracker verification → Summary**. Download the verification artifact for `verification.md` and `verification.json` and the component artifacts for detailed evidence. Each requested job must succeed and return validated evidence for the checkout SHA and expected inventory. Missing results, skipped checks, setup errors, unexpected test IDs or surviving faults fail verification. A runner cancellation can prevent the summary from being produced. Treat absent evidence as incomplete. No repository protection settings are changed. Workflow check names now include the calling job, so review any external checks that depend on exact names.

| Suite | Normal inventory | Independent audit |
| --- | ---: | ---: |
| [Python including dashboard](python-inventory.json) | 63 | [16](mutations/cases.json) |
| [Android](android/faults/inventory.txt) | 30 | [9](android/faults/cases.json) |
| [iOS](ios/faults/inventory.txt) | 45 | [8](ios/faults/cases.json) |

These are 138 distinct regression methods and 33 deliberately selected faults. They are not a line-coverage percentage. Keep the inventories and declared assertions aligned with intentional changes. [Report controls](report_controls.py) exercise rejection of false positives separately.

### Full local launch

Use a clean Git checkout, Python 3.12, JDK 17, Android SDK platform 35 and Build Tools 35.0.0. Set JAVA_HOME and ANDROID_HOME to your installed JDK and SDK. See [Android](android/README.md) and [iOS](ios/README.md) prerequisites. iOS needs a Mac with Xcode 16.2 or newer and an installed iPhone simulator runtime. Keep signing credentials out of the test environment. Allow initial network access for Python packages, Chromium, Gradle and Robolectric.

Windows PowerShell at the repository root

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r tests/dashboard/requirements.txt
.\.venv\Scripts\python.exe -m playwright install chromium
.\.venv\Scripts\python.exe scripts/verification/verify.py windows
```

macOS Terminal at the repository root

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -r tests/dashboard/requirements.txt
.venv/bin/python -m playwright install chromium
.venv/bin/python scripts/verification/verify.py full
```

After setup, double-click [Verify Windows.bat](../Verify%20Windows.bat) for Python, Android and their audits or [Verify All.command](../Verify%20All.command) for the full Mac run. Windows explicitly excludes iOS. For individual runs use the same interpreter with `scripts/verification/verify.py python`, `scripts/verification/verify.py android`, `scripts/verification/verify.py ios`, `scripts/verification/verify.py effectiveness`, `scripts/verification/verify.py android_audit` or `scripts/verification/verify.py ios_audit`. Use `scripts/verification/verify.py normal` for all three normal suites. Launchers run sequentially. Prefer hosted checks on memory-constrained Macs.

Read `test-reports/verification.md` or JSON alongside the component reports. Normal checks include local edits and display tree status. Combined runs containing audits require clean HEAD because the audits use Git archives. A missing tool fails the requested suite. The launchers never install or sign a release. No hardware, radio reception or background operation is verified.

## Automated checks

Open [Lightweight feedback](https://github.com/dcotz/dog-tracker-lora/actions/workflows/fast.yml) for per-push feedback. Push each commit separately if each needs its own report. Actions must be enabled. Fork contributions can require GitHub approval.

Create a feature branch locally and push it after the first new commit to avoid an extra run at the unchanged base SHA. When creating a remote branch through an API, point the new ref directly at the first feature commit when possible. The [macOS queues](ios/README.md#hosted-scheduling) limit simultaneous simulator work across branches without replacing earlier pending checks.

Use **Actions → Regression tests → Run workflow**, choose a branch and select **all** or one component. For an earlier run select **Re-run jobs**. Open the run summary for counts and failure details. Download the regression artifact for Markdown and JSON reports. Requested retention is 30 days, subject to repository policy. Setup failures or cancelled jobs may only have logs. The job has read-only repository access, runs on Linux with Python 3.12 and uses hosted Chrome and installs dashboard test dependencies for all, backend and web runs. It needs no credentials, AI or radio. Merge policy stays unchanged.

## Run locally

Install Python 3.12 (minimum 3.10). Double-click **Run Tests.bat** on Windows or **Run Tests.command** on macOS. For automation or single components use the terminal in the repository root. Replace `python` with `py -3.12` on Windows or `python3.12` on macOS as needed.

```sh
python scripts/verification/run_tests.py --all
python scripts/verification/run_tests.py --fixtures
python scripts/verification/run_tests.py --radio
python scripts/verification/run_tests.py --desktop
python scripts/verification/run_tests.py --backend
python scripts/verification/run_tests.py --web
```

Running without arguments selects all. Each run replaces the local ignored `test-reports/report.md` and `test-reports/report.json`. Copy them before the next run to retain them. Local results include working tree edits. The SHA identifies the checkout base, or unknown outside Git. Exit zero means selected checks passed. Failures, errors, skips and inventory mismatches return nonzero. Read the failure details and reproduce with the same component and checkout.

| Component | Automated coverage |
|---|---|
| [Fixtures](fixtures/README.md) | Paired packet and wire examples, synthetic position, telemetry, chat and send lifecycle replay |
| Radio | Scaled coordinates, unset points, [session ownership, cancellation, directory downloads, name and revision changes, snapshot isolation, subscription isolation, GPS recovery, independent battery timing and send timeouts](test_radio_sessions.py) |
| Desktop | Sender identity, console formatting and [CSV capture](test_desktop_capture.py) including RSSI/SNR values, overlapping logs, Stop, timed cutoff, link loss, overwrite protection, isolated write failures and continued logging during a stalled send |
| Backend | Position ordering including RX-only reports, queued points around Track and Resume, SQLite restart, route limits, pause/resume, cache and manual pin rules. Integration adds HTTP, credentials, grant expiry, password persistence, message outcomes and WebSocket checks. |
| Web | Asset links. Integration adds guest map updates, distance, stale GPS with recent radio receipt, battery age, registration, relocking and live stream recovery in Chromium. |

The radio and desktop suites inject events at the worker boundary. They exercise real session queues and write temporary CSVs with a controlled clock. Transport drivers, process timing and Qt are outside these checks. Android and iOS have separate reports. Desktop UI behaviour, real devices and the remaining manual scenarios are outside this report. Use the acceptance guides separately.

## Dashboard integration

The backend packet contract needs the dashboard requirements including the Meshtastic SDK. The lightweight Python checks use only the standard library. Push feedback and main sanity omit browser integration. The full Python CI suite adds `--dashboard` when selected for a merge candidate or requested manually. To reproduce the expanded run locally, activate a disposable Python 3.12 virtual environment at the repo root and run

```sh
python -m pip install -r tests/dashboard/requirements.txt
python -m playwright install chromium
python scripts/verification/run_tests.py --all --dashboard
```

Select `--backend --dashboard` for storage and API checks or `--web --dashboard` for the frontend. The backend subset needs the Python packages only. See [dashboard setup and scope](dashboard/README.md). Check the scope line in the report before comparing counts.

## Extending the suite

Add standard-library `unittest.TestCase` methods named `test_*` in `tests/test_<component>*.py` using one of the five component names. Put dependency-requiring dashboard cases in `tests/dashboard/` under the backend or web prefix. Discovery runs each matching module through the [shared runner](../scripts/verification/run_tests.py). Use synthetic data, exercise production functions and avoid real devices, network calls and user directories. Assertion details appear in artifacts and logs. Keep credentials and personal information out of test inputs. When adding a component, update the runner, workflow choices and this guide together.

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
