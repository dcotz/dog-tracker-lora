# iOS device scripts

Run these commands from the repository root on macOS with Xcode installed. Installing to an iPhone requires it to be paired with Xcode, Developer Mode enabled, and valid development signing.

## Build and install

```sh
python3 test/utilities/ios/build_install.py
```

This builds the DogTracking app from the current checkout, installs it on one selected iPhone, and launches it. If no iPhone is selected or available, it builds an unsigned Simulator app and skips installation.

## Choose an iPhone

With one available iPhone, the script selects it automatically. With multiple iPhones, it prompts for a number. For non-interactive use, pass the iPhone's UDID with `--device`:

```sh
python3 test/utilities/ios/build_install.py --device 00008030-00091CCE11A3802E
```

Use the UDID shown by `xcrun devicectl list devices` (not the menu number). A wrapper script can store it once and pass it to each operation:

```sh
DEVICE_UDID="00008030-00091CCE11A3802E"
python3 test/utilities/ios/build_install.py --device "$DEVICE_UDID"
# Later, open or close the installed app without rebuilding:
python3 test/utilities/ios/launch.py --device "$DEVICE_UDID"
python3 test/utilities/ios/close.py --device "$DEVICE_UDID"
```

`build_install.py` already launches the app after installation. Use `launch.py` separately when you later want to open the installed app without rebuilding.

## Launch and close

```sh
python3 test/utilities/ios/launch.py
python3 test/utilities/ios/close.py
```

Both support the same `--device UDID` option. Launch starts the installed app without building or installing. Close terminates its running process without uninstalling it.

## Navigate to a tab

```sh
python3 test/utilities/ios/navigate.py --tab tracking --device 00008030-00091CCE11A3802E
```

Supported tab names are `map`, `compass`, `tracking`, `status`, and `messages`. The navigation script does not build or install the app. After updating the app-side URL navigation support, run `build_install.py` once for that iPhone before using `navigate.py`.
