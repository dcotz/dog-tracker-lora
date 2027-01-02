# Real-hardware mobile receiver test

Each platform has three workflows covering receiver connection (6 steps), node visibility (7 steps) and profile management (14 steps). The iOS and Android classes use the same phase implementations from [receiver_workflow_steps.py](shared/receiver_workflow_steps.py), the [shared MobileDevice contract](utilities/shared/mobile_device.py), and each platform's native adapter. No mocks, simulators, or offline substitutes are used by the test suite.

Every workflow first compares the installed version and build number with the local project. A match skips installation. A missing or mismatched app triggers a debug build and installation, followed by another version check. Close the Android app before replacing an older build.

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

## Add and remove profiles

Run the whole class on an idle device with Hiking Mode off. Use one device at a time for a shared receiver.

```sh
venv/bin/python -m unittest -v test.android.test_android_profiles test.ios.test_ios_profiles
```

[ProfileSteps](shared/profile_steps.py) opens Tracking and connects to the configured receiver. It reserves three IDs and stops before editing if any are in use.

| Profile | Name | Colour | Saved ID |
| --- | --- | --- | --- |
| Dog | doggy | Red | `!1234abcd` |
| Person | person | Blue | `!1234abce` |
| Base station | station | Green | `!1234abcf` |

Both the person and station first attempt the dog's ID. Each attempt must return a duplicate result and leave the saved entries unchanged. After ten seconds the test checks all three entries again, removes them in table order, verifies the original ID list, disconnects and closes the app.

The debug commands exercise the profile configuration logic while Tracking is open. They preserve the selected target and do not automate keyboard input or picker gestures. Failure cleanup attempts to remove only test entries created in this app session.

## Disable node

Start with the app closed, Hiking Mode stopped, and at least one configured profile. Every profile must have Show on Map enabled and a live or saved position. Run the entire class on the desired device.

```sh
venv/bin/python -m unittest test.ios.test_ios_disable_node -v
venv/bin/python -m unittest test.android.test_android_disable_node -v
```

After the version check, this workflow connects to the configured receiver and checks the initial Map markers. It disables each node from Status and checks the exact remaining marker IDs after every change, down to an empty set. It restores the switches, verifies the full set, disconnects and closes the app. A failed check also triggers an attempt to restore changed nodes unless the session is unsafe.

Android uses the Status switch and the map's drawn marker IDs. iOS uses the Status toggle binding and MapKit annotations. The owner marker is excluded. These checks do not verify screen pixels or whether pins are within the current viewport.

## Receiver workflow

For one combined run of the original receiver workflow that preflights both devices first:

```sh
venv/bin/python test/run_receiver_workflow.py --platform both
```

Keep `test/setup-parameters.json` private and ignored. Set `iphone_id` to the iPhone UDID and `android_id` to the tablet ADB serial. Set `ios_receiver_id` and `android_receiver_id` independently to the exact advertised receiver name; use the same name on both when it is advertised identically. If names differ or are ambiguous, use the platform-native identifier (iOS peripheral UUID or full Android Bluetooth address). There is no shared `receiver_id` fallback.

Use idle test devices with Hiking Mode stopped and permissions already granted. The iOS status export cannot independently detect an active hike, and disconnecting can stop one. Android refuses to interrupt a hike or recovery. Do not interact with either device during a run.

The phase tests call the same shared phase functions used by [test/run_receiver_workflow.py](run_receiver_workflow.py). To run both platforms as one combined command, use `--platform both`; it preflights both devices before running iOS followed by Android. Each platform run builds/installs only if needed, launches the app, and checks the live receiver state. It keeps the configured receiver if already connected; otherwise it disconnects a different receiver and connects the configured one. It then visits Map for ten seconds, disconnects, and verifies app closure. Failure cleanup attempts disconnect and close unless the session is unsafe.

The physical bench must also have native tools configured as described in the [iOS setup](utilities/ios/README.md) and [Android setup](utilities/android/README.md). `--connection-timeout` defaults to 60 seconds per transition; Android scanning has a separate interval with the same limit. Neither platform test verifies map tiles or GPS accuracy.
