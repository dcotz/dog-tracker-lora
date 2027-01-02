# Rebuilding a known checkout

Start from the repository root at the commit you intend to run. Record `git rev-parse HEAD`, OS, CPU architecture and toolchain versions with any results. Use the same commit for each app and its libraries. For rollback see [release checkpoints](RELEASING.md).

## Python 3.12

Use 64-bit CPython 3.12 and a fresh environment per row. The linked setup guides include Windows PowerShell and macOS commands. With the appropriate environment active, use the commands below.

| Component | Install | Launch |
|---|---|---|
| [Mesh Toolkit](../apps/desktop/README.md#first-launch) | `python -m pip install -r apps/desktop/requirements-py312.txt` | `python apps/desktop/mesh_toolkit.py` |
| [Dashboard](../backend/tracking_service/README.md#first-launch) | `python -m pip install -r backend/tracking_service/requirements-py312.txt` | `python -m backend.tracking_service` |
| [Radio and CLI](../libraries/radio/README.md#qt-free-install) | `python -m pip install -r libraries/radio/requirements-py312.txt` | `python apps/desktop/position_logger/position_logger.py --help` |

Check `python --version`, `python -m pip --version` and `python -m pip check`. If the Python minor version changed, create a new environment. Preserve existing recordings and settings. Name environments according to local workflow and activate or select the environment explicitly. On macOS, Qt may ignore platform plugins inside hidden directories, so a visible desktop environment directory is preferable.

The three files pin direct and transitive package versions, including platform-specific Bluetooth packages. Each is usable independently. The [logger](../apps/desktop/position_logger/README.md) and [viewer](../apps/desktop/position_viewer/README.md) can use the desktop lock as a pip constraint to install only their own dependencies. The root `requirements.txt` and component `requirements.txt` files retain flexible inputs for development and other compatible interpreters. Their resolutions can change. Do not mix the two installation methods in one environment.

These are version pins. Wheels, OS libraries, drivers, online map services and package availability can vary. There are no artifact hashes or offline mirrors. If a wheel is missing, verify OS, CPU and interpreter compatibility before changing a pin. The [browser](../apps/web/README.md) uses checked-in Leaflet 1.9.4 and its [licence](../apps/web/leaflet/LICENSE). Keep JS, CSS and licence together on upgrades. Desktop Folium maps can still request external assets.

### Updating the pins

Use a separate maintainer environment with `python -m pip install uv==0.13.15`. Review the input ranges first. Generate the radio lock before both consumers so the SDK and Bluetooth dependencies agree. From the repository root run

```sh
uv pip compile --universal --python-version 3.12 --no-annotate libraries/radio/requirements.txt -o libraries/radio/requirements-py312.txt
uv pip compile --universal --python-version 3.12 --no-annotate -c libraries/radio/requirements-py312.txt apps/desktop/requirements.txt -o apps/desktop/requirements-py312.txt
uv pip compile --universal --python-version 3.12 --no-annotate -c libraries/radio/requirements-py312.txt backend/tracking_service/requirements.txt -o backend/tracking_service/requirements-py312.txt
```

By default uv prefers existing pins. Use `--upgrade-package NAME` on the owning command to deliberately refresh a dependency, then regenerate dependent locks. Review the diff, including Windows and macOS markers. In clean environments repeat the three installs, pip checks and launches above. Check real discovery and connectivity separately before releasing a radio update.

## Mobile toolchains

- [Android](../apps/android/README.md#build-compatibility) uses JDK 17, Gradle 8.13 with a distribution checksum, AGP 8.13.2, Kotlin 2.3.21, SDK 35 and Build Tools 35.0.0. Minimum device API remains 27. In `apps/android` check `javac -version` and `./gradlew --version`, then run `./gradlew :app:assembleDebug` (Windows PowerShell `.\gradlew.bat :app:assembleDebug`). Gradle task listing alone does not build an APK. Check plugin compatibility against [Kotlin](https://kotlinlang.org/docs/gradle-configure-project.html) and [Android](https://developer.android.com/build/kotlin-support) before upgrading. Keep local SDK paths and signing material out of Git.
- [iOS](../apps/ios/README.md#open-in-xcode-162) uses Xcode 16.2, the shared DogTracking scheme and iOS 16.0 minimum. On macOS record `xcodebuild -version` and `xcrun --sdk iphoneos --show-sdk-version`. Open `apps/ios/DogTracking.xcodeproj`. For an unsigned simulator build from the repository root run `xcodebuild -project apps/ios/DogTracking.xcodeproj -scheme DogTracking -destination 'generic/platform=iOS Simulator' CODE_SIGNING_ALLOWED=NO build`. Use the device guide for signing and radio checks.

### Build and install one mobile app

Run the platform-specific script from the repository root. Each builds from the current checkout without switching branches or fetching changes.

- Android: `python3 -m test.utilities.android.device build_install`
- iOS: `python3 -m test.utilities.ios.device build_install`

See the platform-specific [Android command README](../test/utilities/android/README.md) and [iOS command README](../test/utilities/ios/README.md) for all available operations and device-selection examples.

Each script installs to one available device. If multiple devices are available, it prompts for a selection; non-interactive runs can specify `--device SERIAL` for Android or `--device UDID` for iOS. If no device is available, Android still builds its debug APK and iOS builds an unsigned Simulator app, then skips installation.

Android installation needs Android SDK Platform Tools, an authorized device with USB debugging enabled, and the Android build prerequisites above. The Android script passes a detected SDK directory to Gradle as `ANDROID_HOME` when the variable is missing. iPhone installation needs macOS with Xcode, a trusted device with Developer Mode enabled, and working Xcode development signing for the selected device. After successful installation, each script launches its app on the selected device. Android build output remains at `apps/android/app/build/outputs/apk/debug/app-debug.apk`; Xcode build products are kept at `~/Library/Developer/Xcode/DerivedData/DogTrackingBuildInstall`, outside the checkout.

To launch an app that is already installed without building or reinstalling:

- Android: `python3 -m test.utilities.android.device launch`
- iOS: `python3 -m test.utilities.ios.device launch`

These launch the installed version as-is and do not compare it with the version in the checkout. They prompt if multiple devices are available; use the same `--device` options above for non-interactive runs. The app must already be installed on the selected device.

To close the app without uninstalling it:

- Android: `python3 -m test.utilities.android.device close`
- iOS: `python3 -m test.utilities.ios.device close`

These stop only the app process on the selected device; they do not build, install, or uninstall it. They prompt if multiple devices are available; pass `--device SERIAL` for Android or `--device UDID` for iOS in non-interactive runs. If the iOS app is not running, the script reports that and exits without terminating another process.

To open a specific tab in the installed app:

- Android: `python3 -m test.utilities.android.device navigate --tab compass`
- iOS: `python3 -m test.utilities.ios.device navigate --tab compass`

Replace `compass` with `map`, `tracking`, `status`, or `messages`. These scripts do not build or install the app; run the corresponding `build_install` once to install the app-side navigation support, then use `navigate` as often as needed.
