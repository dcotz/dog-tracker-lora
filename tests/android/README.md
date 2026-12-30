# Android build and JVM checks

Use the [Android project instructions](../../apps/android/README.md#local-jvm-checks) to build locally. The [workflow](../../.github/workflows/android.yml) runs for affected pushes, selected merge candidates and manual dispatch. For an ad hoc run choose **Actions → Android debug and JVM tests → Run workflow** and select the branch. A PR can use a temporary merge SHA. Match the report to the commit you are reviewing.

The hosted Linux runner uses JDK 17, Android SDK 35, Build Tools 35.0.0 and the checked-in wrapper. It runs both Gradle tasks with `--continue` so independent tests can still report a failure if packaging breaks. No release signing settings or device credentials are provided. The hosted debug key is disposable. The job publishes reports only.

[report.py](report.py) is the CI reporting step. It checks the APK signature with apksigner and reads the packaged application ID, debug flag, minimum API and version with aapt. It combines Gradle's outcome with JUnit XML results. A failed build, invalid APK, missing or duplicated named tests, skips or failures fail the job. Download the Android artifact for Markdown and JSON summaries plus available XML and HTML reports. Retention is requested for 30 days. Early setup failures can leave only logs.

The [starter tests](../../apps/android/app/src/test/java/com/dcotz/dogtracking/DomainSmokeTest.kt) run production Kotlin on the host JVM. Keep framework-dependent tests and field evidence separate. Packaging for API 27 does not establish runtime compatibility, BLE recovery or locked-screen operation. See [field acceptance](../../apps/android/ACCEPTANCE.md).

## Protocol and recovery

[ProtocolBoundaryTest](../../apps/android/app/src/test/java/com/dcotz/dogtracking/ProtocolBoundaryTest.kt) runs on the JVM and checks timestamp ordering, GPS configuration encoding, signed coordinates and hike health thresholds. [TrackerFrameTest](../../apps/android/app/src/test/java/com/dcotz/dogtracking/TrackerFrameTest.kt) feeds all 19 shared [FromRadio frames](../fixtures/frames.json) through the production decoder and session. The fixtures supply GPS and radio times. Import times come from the simulated host and are compared for preservation, never against a hard-coded wall clock.

[RecoveryTest](../../apps/android/app/src/test/java/com/dcotz/dogtracking/RecoveryTest.kt) exercises loss, simulated handshake completion, changed identity or GPS mode, user cancellation, pending GPS restoration, interrupted chat and unreadable storage. The [recovery policy](../../apps/android/app/src/main/java/com/dcotz/dogtracking/Recovery.kt) checks session tokens and snapshot identity, firmware, GPS mode and approved source. A simulated handshake changes the Bluetooth address while keeping the mesh ID fixed. The identity fault still removes only the mesh ID check and must fail the original changed-node assertion. A 3D to 2D transition checks both height references after reopening storage. F07 tests temporarily block the simulated private storage path after a valid save. They exercise both GPS source changes and receiver reset, check the pause across a simulated reconnect, and reopen storage after telemetry arrives. A failed revocation leaves the previous consent on disk. The pause applies to the current process.

Robolectric runs the Android-dependent cases on a simulated API 27 framework using private temporary app storage. Test setup supplies connection state. No GATT operation, real service start or device permission is required.

Use the [normal Gradle commands](../../apps/android/README.md#local-jvm-checks) or append `--tests '*TrackerFrameTest'` to `:app:testDebugUnitTest` to isolate frame replay. Keep the device matrix separate, including hardware connection timing, actual GPS writes, failed storage on-device, background operation and notifications.

The [shared contract](../fixtures/README.md#cross-platform-state-sequence) checks both profiles and both channel histories at each step. The equal-fix, no-fix and replay faults also challenge that comparison.

## Controlled fault audit

From the repository root run `python3 tests/android/audit.py` (Windows PowerShell `py -3 tests/android/audit.py`). Use Python 3.10+, Git, JDK 17 and the SDK described above. Export ANDROID_HOME and allow Gradle and Robolectric dependency downloads. Use a clean development environment without release signing variables. The [workflow](../../.github/workflows/android-audit.yml) runs when selected for candidate verification and on manual dispatch. No device or signing credentials are needed.

The runner reads committed HEAD, excluding uncommitted changes. It expands only the Android project, shared fixtures and panel into a new temporary directory for every run. Gradle dependency caches may be shared. Build outputs and test XML are fresh. The local limit is six minutes per run and 24 minutes overall for Gradle, with a 40-minute CI job limit including the consent probe.

The clean baseline must pass all [30 named JVM tests](faults/inventory.txt). The [nine cases](faults/cases.json) independently alter fix ordering, no-fix handling, 2D height, radio time, receiver identity, GPS restoration, paused consent on reconnect, message replay and interrupted submission storage. A temporary Gradle init script allows assertion failures through to the XML scorer. Normal builds are unchanged.

- **DETECTED** requires the exact declared failing tests and Kotlin assertion statements.
- **SURVIVED** means all tests passed with the fault present.
- **INVALID** covers build or setup errors, changed test inventory, skips, missing evidence and unexpected failures. A bad baseline stops the audit.

Only a complete panel of detections passes. Review the Markdown, JSON, logs and compressed XML under `test-reports/android-audit/<run>/` or download the workflow artifact. Update inventory and assertion expectations alongside intentional test changes after reviewing the evidence. These simulated checks do not prove physical recovery or consent revocation after process restart.

### Consent diagnostics

Run `python tests/android/consent_probe.py` to execute the failed-revocation reconnect method in three fresh Git archives. The probe stops on the first error. It runs after the independent Android audit in CI and is separate from the 30-method inventory. Inspect consent logs and compressed XML beside the audit results. Unexpected JVM failures now include the exception type and available causes in the job log. Distinguish SDK download errors from assertion failures before taking action. An isolated pass cannot establish behaviour after process restart.

### Dependency preflight

Hosted Android normal and audit jobs share one non-cancelling scheduling group across refs, limiting simultaneous cold Maven requests. CI caches wrapper downloads, module artifacts, Gradle resolution metadata and Robolectric SDK artifacts by runner OS and Gradle configuration. Build outputs and test XML are never cached. No test is automatically retried.

Both jobs run [preflight.py](preflight.py) with their report directory name (`android` or `android-audit`). The [Gradle init script](preflight.gradle) resolves the JVM test classpath without running a test task. Only a Maven Central GET or HEAD reporting HTTP 429 permits a second and third setup attempt. Each has a 180-second timeout. Delays are 15 and 30 seconds plus up to 10 seconds of jitter. The preflight prints the resolved native runtime jar name and size for comparison with the former `nativeruntime-dist-compat-1.0.16.jar` download failure. An unmodified baseline assertion requires a matching test frame in `baseline.zip`. Inspect `dependencies-*.log` in the job artifact. Other errors, exhausted retries and any later failures block verification. Runtime downloads outside this classpath can still fail.
