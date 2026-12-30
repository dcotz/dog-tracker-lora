# Dog Tracking for Android

See [unified verification](../../tests/README.md#unified-verification) for the Android checks, setup and combined evidence.

[Cross-platform packet checks](../../tests/fixtures/README.md#cross-platform-state-sequence) compare the dashboard, Android and iOS after each of 18 synthetic packets.

Native Kotlin field preview **0.1.5 (6)**, minimum SDK 27. The reference tablet is the Samsung Galaxy Tab A SM-T580 running Android 8.1. Davide reported a successful initial run of Dog Tracking on the tablet. See the field checklist for the outstanding device checks.

[User guide](USER_GUIDE.md) · [14 field scenarios and parity notes](ACCEPTANCE.md) · [Repository layout](../../README.md)

## Build and run

1. Clone the repository or update a clean checkout of `main` with `git pull --ff-only origin main` while on `main`.
2. In Android Studio Narwhal 3 Feature Drop 2025.1.3 or another version supporting Android Gradle Plugin 8.13, **File → Open** the directory `apps/android` containing settings.gradle. Use Gradle JDK 17 and the included wrapper. Install Android SDK Platform 35, Build Tools 35.0.0 and Platform Tools in SDK Manager. Allow the first sync to download Gradle 8.13, AGP 8.13.2 and Kotlin 2.3.21. Accept SDK licences on your machine.
3. On the tablet enable Developer options and USB debugging. Connect with a data cable, accept its debugging prompt, choose **app** and the device, then **Run**. The first screen is Map with five labelled tabs. No map key is needed to start. USB is for installation. The app uses Bluetooth LE to talk to the handheld.
4. From this directory build with `./gradlew :app:assembleDebug` on macOS/Linux or `.\gradlew.bat :app:assembleDebug` in Windows PowerShell. The debug APK appears at `app/build/outputs/apk/debug/app-debug.apk`. Debug signing is local. Keep the same debug key for upgrades that preserve data.

### Build compatibility

The [Android Studio compatibility table](https://developer.android.com/build/releases/about-agp) and [AGP 8.13 requirements](https://developer.android.com/build/releases/agp-8-13-0-release-notes) describe the development machine. The tablet still needs only Android 8.1 or later. The project compiles and targets API 35 with a minimum of 27.

Kotlin 2.3.21 supports the pinned Gradle and AGP versions in the [Kotlin compatibility matrix](https://kotlinlang.org/docs/gradle-configure-project.html). Use a full JDK 17 with `javac` installed. Check `./gradlew --version` and the IDE Gradle JDK separately. The [wrapper](gradle/wrapper/gradle-wrapper.properties) verifies its distribution checksum. See [build guidance](../../docs/BUILDS.md) before upgrading plugins.

## Local JVM checks

For a separate test effectiveness check, run `python3 tests/android/audit.py` at the repository root. See the [fault panel and prerequisites](../../tests/android/README.md#controlled-fault-audit).

Use the toolchain above. In Android Studio select the debug variant, open [DomainSmokeTest](app/src/test/java/com/dcotz/dogtracking/DomainSmokeTest.kt) and run the class using the gutter icon. No tablet is required. Run the full test package to include protocol and recovery checks. Gradle resolves JUnit 4.13.2 and Robolectric 4.14.1 for tests only. Allow Maven Central access on the first run for the simulated API 27 framework. Keep the repository layout intact so the shared fixture resources resolve. See [coverage and limitations](../../tests/android/README.md#protocol-and-recovery).

To reproduce the build and JVM tasks in a terminal, start in `apps/android`.

**Windows PowerShell**

```powershell
.\gradlew.bat --continue :app:assembleDebug :app:testDebugUnitTest
```

**macOS or Linux**

```sh
./gradlew --continue :app:assembleDebug :app:testDebugUnitTest
```

Open `app/build/reports/tests/testDebugUnitTest/index.html` for per-test results. XML is in `app/build/test-results/testDebugUnitTest/`. The [Android CI job](../../tests/android/README.md) also inspects the packaged debug APK. Follow [field acceptance](ACCEPTANCE.md) on the tablet separately.

## Optional release signing

**For everyday tablet testing, use Run or assembleDebug.** No release credentials are required. Android requires the same signing certificate to update an installed package in place. A release signed with a different key cannot update the debug installation. Before uninstalling, restore onboard GPS if necessary and account for the loss of local profiles, chats and maps.

1. For a first release, follow [Android’s signing guide](https://developer.android.com/studio/publish/app-signing) to create a private keystore. For updates, use the existing release key. Keep secure backups. Never share passwords or commit the keystore or signing properties. The repository does not ignore every possible properties filename.
2. Keep a Java properties file **outside the checkout**, readable only by the owner. It must contain four entries, one per line in `name=value` format. Use `storeFile` for the absolute keystore path, `storePassword` for its password, `keyAlias` for the signing key alias and `keyPassword` for the key password. Follow Java properties escaping rules. Use forward slashes in Windows paths and omit surrounding quotes.
3. Point Gradle to that file. The Gradle property `dogTrackingSigningFile` takes precedence over the environment variable `DOG_TRACKING_SIGNING_FILE`. Both the properties path and the inner `storeFile` path resolve relative to `apps/android/app/` if relative. Use absolute paths for both. Passing the path only for the release command keeps it out of ordinary sync.

From `apps/android`, replace the example path with your private file location.

**macOS or Linux**

```sh
./gradlew "-PdogTrackingSigningFile=$HOME/.dogtracking/release.properties" :app:assembleRelease
```

**Windows PowerShell**

```powershell
.\gradlew.bat "-PdogTrackingSigningFile=$HOME/.dogtracking/release.properties" :app:assembleRelease
```

4. Look in `app/build/outputs/apk/release/`. Use the SDK Build Tools [apksigner](https://developer.android.com/tools/apksigner) to verify the actual APK before distributing it. With Build Tools on PATH, run `apksigner verify --verbose --print-certs app/build/outputs/apk/release/app-release.apk` and compare the certificate SHA-256 digest with the intended release certificate.

**Troubleshooting.** If the path is unset or points to a missing file, this build script skips release signing and may produce an unsigned APK. A successful build alone does not confirm signing. If the file exists, Gradle reads it during configuration. An unreadable or malformed file can break IDE sync or debug builds. Unset the variable and remove any local property override, then sync again. Check all four entries locally before retrying. Never paste the file into a bug report.

## Implementation

One application-scoped Tracker owns Ble, Store, Sensors and Maps. [Recovery](app/src/main/java/com/dcotz/dogtracking/Recovery.kt) checks whether a queued retry belongs to the original session and whether the returning handheld matches the interrupted hike. Tracker retains the main-thread callbacks, retry timing, consent calculation and storage writes. MainActivity uses Android Views and system insets. Profiles, Compass, FieldMap and Messages render the shared state. Domain holds unit and age conversions. Wire is the bounded protobuf subset. There is no desktop, Play Services, account or gateway requirement.

Ble serialises CCCD registration, ToRadio writes with response and FromRadio reads. FromNum coalesces into another drain. Closed GATT instances cannot update a later session. The link waits 45 seconds manually or 15 on retry, then setup has 45 seconds and sync 180. Commands use 69420 for fast, 69421 for names and 69422 for full. A matching completion, local ID and empty read gate remote reports. NodeInfo supplies names and handheld cache only. Queued channel texts have separate handling. Read and write failures close the session. Handheld writes do not prove mesh delivery.

Tracker permits local GPS configuration only with an identified receiver, supported firmware, non-fixed configuration and explicit confirmation. The encoder preserves unrelated raw fields. Restoration intent is saved before disabling. Neither the directory nor navigation changes a tracker. Phone fixes use elapsed-time validation and wall-clock GPS metadata. Receiver fixes never substitute phone location. HikeService runs connectedDevice and adds location only for a Phone hike on supported Android versions. The permission watchdog never generates a fix. No boot or process restoration.

Remote positions follow the [shared ordering rules](../../docs/TRACKING_BEHAVIOUR.md#remote-position-ordering). Optional report time and packet ID fields preserve compatibility with older profiles.

**Receiver fix policy since 0.1.1** · Tracker applies one check to local NodeInfo and live position packets. Wire reads Position.location_source (5). External (3) cannot supply the receiver marker. Store saves a Unix-second cutoff per Bluetooth address and mesh ID before a return to Receiver GPS. After that switch the fix timestamp (7) must be credible and strictly later than the cutoff. The cutoff stays in the snapshot across restarts to reject later replay, even if a reboot strips the source flag. Radio reception and import times cannot satisfy this check. Remote profiles follow the existing rules.

Older version-1 snapshots open without a migration. A pending restoration without a saved cutoff gets a conservative boundary when reconnecting in receiver mode. A completed switch made entirely on an older build cannot be dated retroactively. Reset preserves pending safeguards. See [field check 11](ACCEPTANCE.md) before relying on this build outdoors.

State uses private no-backup AtomicFiles. The profile and chat snapshot includes location, timestamps, device identifiers and sharing preferences. Offline geometry is separate. Broadcast chat history uses the receiver ID, slot and SHA-256 fingerprint of the channel bytes. The app does not persist channel keys, pairing codes, a walker trail or the optional imagery key. The address and mesh ID pair scopes phone-sharing consent. A failed snapshot read disables replacement. Stop before clearing app storage or uninstalling and restore onboard GPS first.

### Settings and recovery in 0.1.3

[Store.commitSettings](app/src/main/java/com/dcotz/dogtracking/Store.kt) stages edits on the main thread using a separate settings copy. Replace profile entries when editing them. Live reading objects remain shared. The version-1 JSON layout is unchanged. Settings writes sync the file and verify the bytes after AtomicFile finishes before publishing the copy. An unverifiable result blocks further writes in this process to protect the on-disk state. Ordinary chat and reading saves skip the extra read.

[Tracker](app/src/main/java/com/dcotz/dogtracking/Tracker.kt) prepares a GPS command before committing consent, restoration responsibility and the receiver cutoff together. It issues the command only after success. A pending restoration survives until the matching receiver reports enabled GPS and that update saves. A failed connection snapshot closes the link. A failed source change suspends the affected identity across reconnects in this process. A failed reset disconnects and pauses previously consenting identities. A process restart reads the last durable state. See [failed saves](USER_GUIDE.md#if-settings-cannot-be-saved) and [F07](../../tests/SCENARIOS.md).

## Protocol and platform references

- [Meshtastic client API](https://meshtastic.org/docs/development/device/client-api/), [firmware PhoneAPI](https://github.com/meshtastic/firmware/blob/54e0d8d0ab2ff56b3a9ce967e53f79e49af560fb/src/mesh/PhoneAPI.h) and [matching mesh, admin, config, telemetry and channel schemas](https://github.com/meshtastic/protobufs/tree/6b1ded439633cd03d4af85b44231b91d1d106278/meshtastic). See also the [iOS decoder](../ios/DogTracking/MeshProtocol.swift).
- [Android Bluetooth permissions](https://developer.android.com/develop/connectivity/bluetooth/bt-permissions), [foreground service types](https://developer.android.com/develop/background-work/services/fgs/service-types), [location](https://developer.android.com/reference/android/location/Location), [rotation vector accuracy](https://developer.android.com/reference/android/hardware/SensorEvent).
- [OpenStreetMap attribution and ODbL](https://www.openstreetmap.org/copyright), [standard tile policy](https://operations.osmfoundation.org/policies/tiles/) and [Overpass](https://wiki.openstreetmap.org/wiki/Overpass_API). Interactive Standard requests use an identifying user agent and HTTP response caching. No tile scraping or offline tile packs. The single explicit bounds query stores geometry from OSM locally. Public services have limits and no uptime guarantee.
- Optional online [MapTiler Hybrid](https://docs.maptiler.com/cloud/api/maps/) requires your own [key](https://cloud.maptiler.com/account/keys/) and an eligible plan. Check [terms](https://www.maptiler.com/cloud/terms/) and [quota](https://www.maptiler.com/cloud/pricing/) before use. Free use is limited, including restrictions on commercial use. No subscription is created. Display the supplied [MapTiler logo](https://api.maptiler.com/resources/logo.svg) with attribution while imagery is visible. Do not redistribute imagery. The wolf icon comes from this project's iOS assets.

Each component is released independently. Keep Android code, build changes and field instructions together. Never commit local SDK paths, keystores, personal map keys or field logs.
