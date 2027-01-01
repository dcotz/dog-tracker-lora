# Android receiver workflow

Run from the repository root on macOS with Python 3.12. Follow the [existing Android setup](README.md) for the JDK, SDK, USB debugging and build instructions. Use an unlocked device with an authorised ADB connection, Bluetooth on and the app's scan permissions already granted. Android 8–11 also needs Location enabled. Stop Hiking Mode before testing. Keep the screen awake and leave the device untouched during the run.

## One command

Use the private, ignored `test/setup-parameters.json` shared with [iOS](../ios/README.md). Keep your existing values. Set `android_id` to the serial from `adb devices`. Use `receiver_id` for the common receiver name or optionally set `android_receiver_id` to select a different Android handheld. No credentials are needed. Do not commit the file.

```sh
venv/bin/python test/utilities/android/run_receiver_workflow.py
```

Override settings with `--config PATH`, `--device SERIAL`, `--receiver NAME` and `--connection-timeout 60`. Both device and receiver can be supplied directly without a default file. The timeout covers each transition, including scanning for a new connection. An ADB observation already in progress can delay reporting a timeout.

1. Compare installed version name and code with app/build.gradle. If different or absent, build the debug APK and install with adb install -r. Matching versions skip installation even if the source changed. Use the existing build_install.py to force a fresh build.
2. Launch Dog Tracking.
3. Open Tracking and let automatic reconnection settle. As on iOS, **3.1** disconnects an existing handheld, even if different from the configured one. **3.2** scans and connects the selected receiver only when initially disconnected.
4. Verify the Map controls, then wait ten seconds.
5. Return to Tracking and confirm disconnection.
6. Close the app and check its process has stopped.

A successful workflow exits 0. Failure exits nonzero and attempts cleanup after launch. If the screen locks or a permission dialog appears, inspect Tracking manually. The workflow leaves the app closed and the handheld disconnected on success. It can change the last remembered receiver.

## Individual operations

```sh
venv/bin/python test/utilities/android/check_receiver_connection.py
venv/bin/python test/utilities/android/connect_receiver.py
venv/bin/python test/utilities/android/disconnect_receiver.py
venv/bin/python -m unittest test.android.test_receiver_workflow
```

The first three accept `--device SERIAL`. Checking a stopped app leaves it stopped. A verified disconnected status is a successful observation. Connect offers a numbered choice or accepts `--receiver`. Use the advertised name, its base before an underscore and four hexadecimal digits, or the final three Bluetooth address bytes shown by Tracking. Duplicate matches fail. The script checks the synced node ID against the advertised node suffix when present, otherwise the synced name. This is UI evidence, not proof of full Bluetooth identity. Only visible controls are accessible. The script does not grant permissions or dismiss system prompts. The last command runs offline controls without a tablet.
