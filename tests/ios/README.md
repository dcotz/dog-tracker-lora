# iPhone simulator verification

The [iOS workflow](../../.github/workflows/ios.yml) runs for branch push tips, pull requests and manual dispatch. For an ad hoc check, choose **Actions → iOS simulator and XCTest → Run workflow** and select the branch. Review the SHA in the summary. A PR can test a temporary merge commit.

On a Mac with Git, Python 3, Xcode 16.2 or newer and an installed iOS simulator runtime, select full Xcode as the developer directory. Check `xcodebuild -version` and `xcrun simctl list devices available`. At least one eligible iPhone simulator must be listed. From the repository root run

```sh
python3 tests/ios/run.py
```

[The runner](run.py) builds the app and runs the shared DogTracking scheme in Debug. It chooses a compatible installed device type and runtime and creates a fresh simulator for isolation. It removes only that simulator at shutdown. No personal signing team or attached phone is needed. The hosted runner uses its selected Xcode and records the actual version. Local runs include working tree changes and identify the checkout's base commit.

Find each result in `test-reports/ios/run-*/` or download the iOS Actions artifact. Read report.md or report.json for the outcome, simulator, app identity, version and minimum OS. Open Tests.xcresult in Xcode for individual assertions and diagnostics. summary.json contains Xcode's test counts when available. Missing results, zero tests, failed or skipped checks and unexpected app identity or minimum OS fail the run. Early setup failures can leave only logs. Artifact retention is requested for 30 days.

[DomainSmokeTests](../../apps/ios/DogTrackingTests/DomainSmokeTests.swift) imports the app module. It checks elapsed labels, timestamp validity, receiver warning timing and position ordering with fixed clocks. A simulator pass cannot verify BLE, GPS, locked-screen behaviour, signing on a physical phone or compatibility with every supported OS. Use the [device checklist](../../apps/ios/README.md#physical-acceptance-checklist) separately.
