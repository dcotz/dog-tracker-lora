# Mobile receiver tests

Write a scenario once against [MobileDevice](utilities/shared/mobile_device.py). The [iOS class](utilities/ios/device.py) and [Android class](utilities/android/device.py) call native tools directly. See the [interface guide](utilities/shared/README.md), [iOS setup](utilities/ios/README.md) and [Android setup](utilities/android/README.md). The scripts need Python 3.12 and the native tools described in those guides. Run from the repository root with the project environment activated.

## Offline checks

**Run All in VS Code includes both physical device workflows.** The workspace discovers tests under `test/`. Use this explicit list for offline verification:

```sh
python -m unittest \
  test.shared.test_receiver_workflow \
  test.ios.test_build_install test.ios.test_connect_receiver test.ios.test_receiver_workflow \
  test.android.test_build_install test.android.test_connect_receiver test.android.test_receiver_workflow
```

## Physical bench

Use idle, unlocked test devices with Hiking Mode stopped and permissions already granted. The iOS status export cannot independently rule out an active hike. Its disconnect operation can stop one. Android refuses to interrupt a hike or recovery. Do not interact with the devices during a run.

Keep `test/setup-parameters.json` private and ignored. Use `iphone_id` for the iPhone UDID, `android_id` for the tablet ADB serial and `receiver_id` for a shared name. Optional `ios_receiver_id` and `android_receiver_id` override the shared selector. Use the exact name or a platform-native identifier (iOS peripheral UUID or full Android Bluetooth address).

Choose one command:

```sh
python test/run_receiver_workflow.py --platform ios
python test/run_receiver_workflow.py --platform android
python test/run_receiver_workflow.py --platform both
```

Use `--config PATH` for a different private file. Single-platform runs also accept `--device` and `--receiver` overrides. Both mode validates both configurations first, then runs iOS followed by Android, stopping on the first failure. No parallel BLE sessions are started by this runner.

1. Build and install only if needed, without launching.
2. Launch Dog Tracking.
3. Check the live connection. If connected, disconnect the current handheld even if different from the configured one. Otherwise connect and verify the selected receiver.
4. Open Map and wait ten seconds.
5. Disconnect and verify.
6. Close and verify process exit.

Android build/install streams output. Other Android helpers stay quiet on success and replay captured stdout and stderr on failure or timeout.

The [scenario](utilities/shared/receiver.py) lives in one place. Each adapter owns its commands, status validation and identity checks. iOS uses app URLs and request-correlated status. Android uses the privileged debug receiver and checks the Map control. iOS checks navigation command success only. Neither test verifies map tiles or GPS accuracy.

`--connection-timeout` defaults to 60 seconds per transition. Android scanning has a separate interval with the same limit. Native commands can add time. A failure after launch triggers independent disconnect and close attempts unless unsafe. Check the bench if cleanup fails. Exit codes are 0 for success, 1 for a failed device run and 2 for invalid arguments or setup. Existing platform CLI and physical unittest commands delegate to the same scenario.
