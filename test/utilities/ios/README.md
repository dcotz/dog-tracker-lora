# iOS device commands

[IOSDevice](device.py) implements the [common device interface](../shared/README.md). The commands below delegate to its methods in the same Python process.

Run these commands from the repository root on macOS with Xcode installed. Installing to an iPhone requires it to be paired with Xcode, Developer Mode enabled, and valid development signing.

## Build and install

```sh
python3 -m test.utilities.ios.device build_install
```

This builds the DogTracking app from the current checkout, installs it on one selected iPhone, and launches it. Pass `--no-launch` to stop after installation, or `--skip-if-current` to check the project version/build first and skip both build and installation when that exact version/build is already installed. If no iPhone is selected or available, it builds an unsigned Simulator app and skips installation.

## Choose an iPhone

With one available iPhone, the script selects it automatically. With multiple iPhones, it prompts for a number. For non-interactive use, pass the iPhone's UDID with `--device`:

```sh
python3 -m test.utilities.ios.device build_install --device IPHONE_UDID
```

Use the UDID shown by `xcrun devicectl list devices` (not the menu number). A wrapper script can store it once and pass it to each operation:

```sh
DEVICE_UDID="IPHONE_UDID"
python3 -m test.utilities.ios.device build_install --device "$DEVICE_UDID"
# Later, open or close the installed app without rebuilding:
python3 -m test.utilities.ios.device launch --device "$DEVICE_UDID"
python3 -m test.utilities.ios.device close --device "$DEVICE_UDID"
```

`build_install` already launches the app after installation. Use `launch` separately when you later want to open the installed app without rebuilding.

## Launch and close

```sh
python3 -m test.utilities.ios.device launch
python3 -m test.utilities.ios.device close
```

Both support the same `--device UDID` option. Launch starts the installed app without building or installing. Close terminates its running process without uninstalling it.

## Scan for and connect to a receiver

```sh
python3 -m test.utilities.ios.device connect --device IPHONE_UDID
```

The script opens the Tracking tab directly, asks the iPhone app to scan, retrieves the results, and prompts you to choose a receiver in the terminal. It then asks the app to connect to the selected receiver. Scanning can take up to 15 seconds. The iPhone must have Bluetooth enabled and permission granted, and interactive selection needs a terminal. Pass `--receiver NAME` or a full peripheral UUID to select directly. If a receiver is already connected, disconnect it in the app before scanning. The command checks the live receiver identity before reporting success.

Install the current app build on the iPhone first:

```sh
python3 -m test.utilities.ios.device build_install --device IPHONE_UDID
```

## Disconnect from a receiver

```sh
python3 -m test.utilities.ios.device disconnect --device IPHONE_UDID
```

The updated app build must be installed first. The script opens the Tracking tab and disconnects the active receiver if one is connected. This also stops Hiking Mode, but does not clear the saved receiver, so it remains available for Retry.

## Check receiver connection

```sh
python3 -m test.utilities.ios.device check --device IPHONE_UDID
```

The script reports whether Dog Tracking is running and connected to a receiver. It does not launch the app if it is not already running. Install the updated app build first.

## Run receiver workflow test

This command uses the [shared mobile scenario](../../README.md) with the same six steps on both platforms.

```sh
python3 test/run_receiver_workflow.py --platform ios
```

By default, the workflow reads the iPhone UDID and receiver name/UUID from the private, Git-ignored `test/setup-parameters.json`. The file also has an Android device ID for Android utilities. Pass `--device` or `--receiver` to override those values. The workflow checks the project version/build before building. If that exact version/build is installed, it skips build and install, then launches the app. Otherwise, it builds and installs first. It then checks its current connection, disconnects an existing receiver or connects the requested receiver, opens Map for 10 seconds, disconnects, and closes the app. It logs each phase with timestamps and verifies connection changes. Connection wait defaults to 60 seconds and can be changed with `--connection-timeout`. A failed run attempts to disconnect and close the app.

## Run Python tests in VS Code

Open the repository root in VS Code and select `venv/bin/python` with **Python: Select Interpreter** if it is not already selected. The workspace discovers tests under `test/`. **Run All includes both physical devices.** See the [offline-only commands](../../README.md#offline-checks) to avoid hardware. To run the iOS suite including its physical test from the repository root:

```sh
venv/bin/python -m unittest discover -s test/ios -t . -p 'test_*.py' -v
```

The suite includes `test/ios/test_ios_receiver_workflow.py`, which runs the full workflow against the configured iPhone and receiver. **Running all tests performs real device actions**: it may build/install the app, connect or disconnect a receiver, navigate to Map, and close the app. It requires macOS, Xcode, a connected iPhone, and `test/setup-parameters.json`.

To run only the device-independent unit tests:

```sh
venv/bin/python -m unittest \
  test.ios.test_build_install \
  test.ios.test_connect_receiver \
  test.ios.test_receiver_workflow \
  -v
```

## Navigate to a tab

```sh
python3 -m test.utilities.ios.device navigate --tab tracking --device IPHONE_UDID
```

Supported tab names are `map`, `compass`, `tracking`, `status`, and `messages`. The navigation script does not build or install the app. After updating the app-side URL navigation support, run `build_install` once for that iPhone before using `navigate`.
