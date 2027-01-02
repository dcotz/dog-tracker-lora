# Real-hardware mobile receiver test

The discovered suite contains six ordered physical workflow phases under each platform. The iOS and Android classes use the same phase implementations from [receiver_workflow_steps.py](shared/receiver_workflow_steps.py), the [shared MobileDevice contract](utilities/shared/mobile_device.py), and each platform's native adapter. No mocks, simulators, or offline substitutes are used by the test suite.

Run from the repository root with the project environment activated:

```sh
venv/bin/python -m unittest discover -s test -t . -p 'test_*.py' -v
```

In VS Code, run the **iOS test class** or **Android test class** to see each phase and its result. Each class requires only its own configured, connected, authorized, unlocked device. The phase methods are ordered; run the class from the first phase. Selecting a later phase alone marks it skipped when its prerequisites have not passed.

Run one platform's six phases from a terminal:

```sh
venv/bin/python -m unittest test.ios.test_ios_receiver_workflow -v
venv/bin/python -m unittest test.android.test_android_receiver_workflow -v
```

For one combined run that preflights both devices first:

```sh
venv/bin/python test/run_receiver_workflow.py --platform both
```

Keep `test/setup-parameters.json` private and ignored. Set `iphone_id` to the iPhone UDID and `android_id` to the tablet ADB serial. Set `ios_receiver_id` and `android_receiver_id` independently to the exact advertised receiver name; use the same name on both when it is advertised identically. If names differ or are ambiguous, use the platform-native identifier (iOS peripheral UUID or full Android Bluetooth address). There is no shared `receiver_id` fallback.

Use idle test devices with Hiking Mode stopped and permissions already granted. The iOS status export cannot independently detect an active hike, and disconnecting can stop one. Android refuses to interrupt a hike or recovery. Do not interact with either device during a run.

The phase tests call the same shared phase functions used by [test/run_receiver_workflow.py](run_receiver_workflow.py). To run both platforms as one combined command, use `--platform both`; it preflights both devices before running iOS followed by Android. Each platform run builds/installs only if needed, launches the app, and checks the live receiver state. It keeps the configured receiver if already connected; otherwise it disconnects a different receiver and connects the configured one. It then visits Map for ten seconds, disconnects, and verifies app closure. Failure cleanup attempts disconnect and close unless the session is unsafe.

The physical bench must also have native tools configured as described in the [iOS setup](utilities/ios/README.md) and [Android setup](utilities/android/README.md). `--connection-timeout` defaults to 60 seconds per transition; Android scanning has a separate interval with the same limit. Neither platform test verifies map tiles or GPS accuracy.
