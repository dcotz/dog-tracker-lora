# Real-hardware mobile receiver test

The discovered unittest is a physical integration test. It runs the same receiver scenario on the configured iPhone and Android tablet, sequentially, using the [shared MobileDevice contract](utilities/shared/mobile_device.py) and the native [iOS adapter](utilities/ios/device.py) and [Android adapter](utilities/android/device.py). No mocks, simulators, or offline substitutes are used by the test suite.

Run from the repository root with the project environment activated:

```sh
venv/bin/python -m unittest discover -s test -t . -p 'test_*.py' -v
```

VS Code **Run All** also runs this physical test. Both devices must be connected, authorized, unlocked, and configured before starting. The runner checks that both targets are available before running either workflow; if one is unavailable, neither device is modified.

Keep `test/setup-parameters.json` private and ignored. Set `iphone_id` to the iPhone UDID and `android_id` to the tablet ADB serial. Set `ios_receiver_id` and `android_receiver_id` independently to the exact advertised receiver name; use the same name on both when it is advertised identically. If names differ or are ambiguous, use the platform-native identifier (iOS peripheral UUID or full Android Bluetooth address). There is no shared `receiver_id` fallback.

Use idle test devices with Hiking Mode stopped and permissions already granted. The iOS status export cannot independently detect an active hike, and disconnecting can stop one. Android refuses to interrupt a hike or recovery. Do not interact with either device during a run.

The physical test calls [test/run_receiver_workflow.py](run_receiver_workflow.py) with `--platform both`. The runner preflights both devices, then runs iOS followed by Android, stopping on the first failure. Each run builds/installs only if needed, launches the app, and checks the live receiver state. It keeps the configured receiver if already connected; otherwise it disconnects a different receiver and connects the configured one. It then visits Map for ten seconds, disconnects, and verifies app closure. Failure cleanup attempts disconnect and close unless the session is unsafe.

The physical bench must also have native tools configured as described in the [iOS setup](utilities/ios/README.md) and [Android setup](utilities/android/README.md). `--connection-timeout` defaults to 60 seconds per transition; Android scanning has a separate interval with the same limit. Neither platform test verifies map tiles or GPS accuracy.
