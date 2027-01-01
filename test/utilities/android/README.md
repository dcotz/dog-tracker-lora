# Android device scripts

Run these commands from the repository root with Python 3 installed. Android build/install also needs JDK 17, Android SDK 35, and Android SDK Platform Tools (`adb`). The scripts can find the SDK in common locations when `ANDROID_HOME` is not set.

## Build and install

```sh
python3 test/utilities/android/build_install.py
```

This builds the debug APK from the current checkout, installs it on one connected device, and launches the app. If no device is connected, it builds the APK without installing it.

## Choose a device

With one ready device, the script selects it automatically. With multiple devices, it prompts for a number. For non-interactive use, pass the device's `adb` serial with `--device`:

```sh
python3 test/utilities/android/build_install.py --device SERIAL
```

Find serials with `adb devices -l`. A wrapper script can store the serial once and pass it to each operation:

```sh
DEVICE_SERIAL="5203a16e4d64c3d3"
python3 test/utilities/android/build_install.py --device "$DEVICE_SERIAL"
# Later, open or close the installed app without rebuilding:
python3 test/utilities/android/launch.py --device "$DEVICE_SERIAL"
python3 test/utilities/android/close.py --device "$DEVICE_SERIAL"
```

`build_install.py` already launches the app after installation. Use `launch.py` separately when you later want to open the installed app without rebuilding.

## Launch and close

```sh
python3 test/utilities/android/launch.py
python3 test/utilities/android/close.py
```

Both support the same `--device SERIAL` option. Launch starts the installed app without building or installing. Close stops the app process without uninstalling it.

## Navigate to a tab

```sh
python3 test/utilities/android/navigate.py --tab compass
```

Supported tab names are `map`, `compass`, `tracking`, `status`, and `messages`. Add `--device SERIAL` to select a device without a prompt. Navigation opens the app if needed, but does not build or install it; run `build_install.py` after updating the app's navigation support.
