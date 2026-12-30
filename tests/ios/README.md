# iPhone simulator verification

The [iOS workflow](../../.github/workflows/ios.yml) runs on affected pushes, selected merge candidates and manual dispatch. For an ad hoc check, choose **Actions → iOS simulator and XCTest → Run workflow** and select the branch. Review the SHA in the summary. A PR can test a temporary merge commit.

### Hosted scheduling

The normal simulator job and the [fault audit](../../.github/workflows/ios-audit.yml) each have a separate repository-wide concurrency group. One of each can run together. Manual runs and reusable workflow calls use the same groups across branches. A queued check still needs its own runner and its own result for the requested SHA.

GitHub’s [concurrency rules](https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-syntax#jobsjob_idconcurrency) allow up to 100 waiting jobs per group with `queue: max`. A newer job does not replace older pending work within that limit. This does not reserve a hosted runner or prevent service cancellations. Inspect the job and runner assignment before rerunning an abandoned job on the same revision. Existing runs keep the scheduling rules from their own revision.

### Simulator discovery

Both iOS jobs use the same read-only device listing before creating a simulator. On a 90-second listing timeout, wait 5–10 seconds and list once more. Each timeout writes a `simctl-*.log` in the report folder. A second timeout stops setup. Creation, XCTest, fault trials and cleanup are never retried. No existing simulator is reset or removed by this setup check. A failed clean audit baseline uses `baseline/summary.json` to identify named assertion failures separately from intentional mutations.

### Local simulator

On a Mac with Git, Python 3, Xcode 16.2 or newer and an installed iOS simulator runtime, select full Xcode as the developer directory. Check `xcodebuild -version` and `xcrun simctl list devices available`. At least one eligible iPhone simulator must be listed. From the repository root run

```sh
python3 tests/ios/run.py
```

[The runner](run.py) builds the app and runs the shared DogTracking scheme in Debug. It chooses a compatible installed device type and runtime and creates a fresh simulator for isolation. It removes only that simulator at shutdown. No personal signing team or attached phone is needed. The hosted runner uses its selected Xcode and records the actual version. Local runs include working tree changes and identify the checkout's base commit.

Find each result in `test-reports/ios/run-*/` or download the iOS Actions artifact. Read report.md or report.json for the outcome, simulator, app identity, version and minimum OS. Open Tests.xcresult in Xcode for individual assertions and diagnostics. summary.json contains Xcode's test counts when available. Missing results, any mismatch against the named inventory, failed or skipped checks and unexpected app identity or minimum OS fail the run. The build has an 18-minute local timeout. Simulator shutdown and deletion are separately bounded. Early setup failures can leave only logs. Artifact retention is requested for 30 days.

[DomainSmokeTests](../../apps/ios/DogTrackingTests/DomainSmokeTests.swift) imports the app module. It checks elapsed labels, timestamp validity, receiver warning timing and position ordering with fixed clocks. A simulator pass cannot verify BLE, GPS, locked-screen behaviour, signing on a physical phone or compatibility with every supported OS. Use the [device checklist](../../apps/ios/README.md#physical-acceptance-checklist) separately.

## Expected inventory

Expect 45 passes and zero skips. Four timing checks run alongside 12 [packet tests](../../apps/ios/DogTrackingTests/PacketReplayTests.swift). Compare the report count with this inventory when reviewing a run. The Xcode test bundle reads all 19 [shared frames](../fixtures/frames.json) from the repository. Only the test target copies the file.

| Group | Methods | Expected result |
| --- | ---: | --- |
| [Shared contract](../fixtures/README.md#cross-platform-state-sequence) | 1 | Compare both profiles and both channels after each of 18 frames |
| Parser | 1 | Reject truncated and malformed datagrams, then decode a valid frame |
| Ordering | 3 | Separate histories by sender, reject duplicate IDs and older, equal or undated replacements, accept a new stationary fix |
| Coordinates | 2 | Distinguish no fix from malformed envelopes, recover a valid point, clear height for 2D and retain real zero |
| Clocks | 2 | Separate GPS, radio and import ages, reject future clocks and keep fallback report time distinct |
| Other events | 3 | Preserve missing/zero/powered battery semantics, isolate group text from direct messages and distinguish local from remote positions |

The suite calls MeshProtocol.decode, ReportTiming and MeshReceiver.Reading.warning directly. Sender history is supplied by the test. BLE routing, UI transitions and actual notification delivery require separate checks.

### Storage and recovery

[RecoveryTests](../../apps/ios/DogTrackingTests/RecoveryTests.swift) contributes another 16 methods.

| Group | Methods | Expected result |
| --- | ---: | --- |
| Profiles | 4 | Selection and visibility survive reload, legacy dogs remain readable, duplicate identities are rejected, changing ID drops readings, newer 2D fixes clear heights and battery timestamps remain independent |
| Storage faults | 3 | Corrupt bytes survive, failed writes do not publish, a deferred snapshot flushes on simulated unlock |
| Retry scheduling | 2 | Check immediate and 3/6/9 second delays, exclusive access, stopped or stale callbacks and radio changes during backoff. Actual dispatch timing and Bluetooth callbacks require a device. |
| GPS and recovery | 5 | Scope consent to both identifiers, restore only owned GPS changes, consume matching setup completions once, reject mismatched recovery state and cancel pending retries |
| Hiking health | 2 | Distinguish phone fix (30 s), write and receiver (90 s) thresholds, disconnected, inactive and reconnecting states |

Each store test uses a unique temporary directory. Both the pre-write guard and the error handler consult the same availability closure. The deferred-save check requires that no snapshot reaches disk before simulated unlock. The app defaults still use Application Support and the system protection flag. Tests exercise decisions and a cancelled work item directly. They do not drive CoreBluetooth callbacks, confirm a firmware write, prove actual file protection or verify suspended background execution.

### Messaging and Compass

[ChatCompassTests](../../apps/ios/DogTrackingTests/ChatCompassTests.swift) adds 13 methods.

| Group | Methods | Expected result |
| --- | ---: | --- |
| Chat and alerts | 8 | Restore read state, suppress sender/packet repeats while retained, separate channel fingerprints and receivers, reject oversized writes, preserve unknown outcomes and skip ineligible alerts |
| Compass | 5 | True bearings across the date line, direction wrap, heading freshness and accuracy, distance units and profile colour |

Duplicate suppression is bounded by the last 100 messages per channel. An evicted ID or a missing ID can alert again. Tests use disposable transcripts and pure alert decisions. No notification is posted. Interruption text and restart outcomes are checked directly. Verify the actual 15-second timer, late callbacks, lock-screen presentation, heading sensor and rendered arrow on a physical phone.

## Controlled fault audit

Use **Actions → iOS fault audit** during full candidate verification or manual dispatch, or run `python3 tests/ios/audit.py` from the repository root on macOS with Git, Python 3.10+, Xcode 16 and a compatible iPhone simulator runtime. Prefer hosted runs on slower Macs. The audit uses committed HEAD. Keep the checkout clean so the runner and scheme match the commit.

The [workflow](../../.github/workflows/ios-audit.yml) runs the complete [45-method baseline](faults/inventory.txt) followed by one declared method for each of [eight faults](faults/cases.json). Each run gets separate source, derived data and XCTest evidence on one disposable simulator. Each fault changes one production expression temporarily. No fault is applied to your checkout.

- **DETECTED** requires the named test and expected assertion failure with its specific diagnostic.
- **SURVIVED** means the targeted test passed despite the change.
- **INVALID** includes skips, inventory drift, compilation or infrastructure errors, timeouts and unrelated failures. A failed baseline stops the audit.

Inspect replay order, no-fix, 2D altitude, deferred writes, restore ownership, receiver identity, repeat alerts and heading expiry separately. Only a complete set of detections passes. Update the inventory and markers when intentionally changing tests. Local evidence under `test-reports/ios-audit/<run>/` includes full XCTest bundles. CI retains Markdown, logs, summary and test-tree JSON including the exact failed assertions. Targeted faults suppress expensive system diagnostics. Unexpected audit failures upload available bundles separately for seven days. Allow up to 15 minutes for the baseline and eight per fault within a 36-minute execution budget and 42-minute CI limit. A cancelled runner or missing report provides no passing evidence. This is a targeted assessment, not hardware or exhaustive fault coverage.
