# Dog Tracking for Android

Native Kotlin field preview **0.1.0 (1)**, minimum SDK 27. The reference tablet is the Samsung Galaxy Tab A SM-T580 running Android 8.1. The compatibility exercise used a separate sample application. Real radio and locked-screen acceptance of this project are pending.

[User guide](USER_GUIDE.md) · [14 field scenarios and parity notes](ACCEPTANCE.md) · [Repository layout](../../README.md)

## Build and run

1. Clone the repository or update a clean checkout. For this preview run `git fetch origin` then `git switch codex/android-field`. After merge use updated main.
2. In Android Studio Ladybug 2024.2.1 or a later compatible version, **File → Open** the directory `apps/android` containing settings.gradle. Use Gradle JDK 17 and the included wrapper. Install Android SDK Platform 35, Build Tools 34.0.0 and Platform Tools in SDK Manager. Allow the first sync to download Gradle 8.9, AGP 8.7.3 and Kotlin 2.0.21. Accept SDK licences on your machine.
3. On the tablet enable Developer options and USB debugging. Connect with a data cable, accept its debugging prompt, choose **app** and the device, then **Run**. The first screen is Map with five labelled tabs. No map key is needed to start. USB is for installation. The app uses Bluetooth LE to talk to the handheld.
4. From this directory build with `./gradlew :app:assembleDebug` on macOS/Linux or `.\gradlew.bat :app:assembleDebug` in Windows PowerShell. The debug APK appears at `app/build/outputs/apk/debug/app-debug.apk`. Debug signing is local. Keep the same debug key for upgrades that preserve data.

## Implementation

One application-scoped Tracker owns Ble, Store, Sensors and Maps. MainActivity uses Android Views and system insets. Profiles, Compass, FieldMap and Messages render the shared state. Domain holds unit and age conversions. Wire is the bounded protobuf subset. There is no desktop, Play Services, account or gateway requirement.

Ble serialises CCCD registration, ToRadio writes with response and FromRadio reads. FromNum coalesces into another drain. Closed GATT instances cannot update a later session. The link waits 45 seconds manually or 15 on retry, then setup has 45 seconds and sync 180. Commands use 69420 for fast, 69421 for names and 69422 for full. A matching completion, local ID and empty read gate remote reports. NodeInfo supplies names and handheld cache only. Queued channel texts have separate handling. Read and write failures close the session. Handheld writes do not prove mesh delivery.

Tracker permits local GPS configuration only with an identified receiver, supported firmware, non-fixed configuration and explicit confirmation. The encoder preserves unrelated raw fields. Restoration intent is saved before disabling. Neither the directory nor navigation changes a tracker. Phone fixes use elapsed-time validation and wall-clock GPS metadata. Receiver fixes never substitute phone location. HikeService runs connectedDevice and adds location only for a Phone hike on supported Android versions. The permission watchdog never generates a fix. No boot or process restoration.

State uses private no-backup AtomicFiles. The profile and chat snapshot includes location, timestamps, device identifiers and sharing preferences. Offline geometry is separate. Broadcast chat history uses the receiver ID, slot and SHA-256 fingerprint of the channel bytes. The app does not persist channel keys, pairing codes, a walker trail or the optional imagery key. The address and mesh ID pair scopes phone-sharing consent. A failed snapshot read disables replacement. Stop before clearing app storage or uninstalling and restore onboard GPS first.

## Protocol and platform references

- [Meshtastic client API](https://meshtastic.org/docs/development/device/client-api/), [firmware PhoneAPI](https://github.com/meshtastic/firmware/blob/54e0d8d0ab2ff56b3a9ce967e53f79e49af560fb/src/mesh/PhoneAPI.h) and [matching mesh, admin, config, telemetry and channel schemas](https://github.com/meshtastic/protobufs/tree/6b1ded439633cd03d4af85b44231b91d1d106278/meshtastic). See also the [iOS decoder](../ios/DogTracking/MeshProtocol.swift).
- [Android Bluetooth permissions](https://developer.android.com/develop/connectivity/bluetooth/bt-permissions), [foreground service types](https://developer.android.com/develop/background-work/services/fgs/service-types), [location](https://developer.android.com/reference/android/location/Location), [rotation vector accuracy](https://developer.android.com/reference/android/hardware/SensorEvent).
- [OpenStreetMap attribution and ODbL](https://www.openstreetmap.org/copyright), [standard tile policy](https://operations.osmfoundation.org/policies/tiles/) and [Overpass](https://wiki.openstreetmap.org/wiki/Overpass_API). Interactive Standard requests use an identifying user agent and HTTP response caching. No tile scraping or offline tile packs. The single explicit bounds query stores geometry from OSM locally. Public services have limits and no uptime guarantee.
- Optional online [MapTiler Hybrid](https://docs.maptiler.com/cloud/api/maps/) requires your own [key](https://cloud.maptiler.com/account/keys/) and an eligible plan. Check [terms](https://www.maptiler.com/cloud/terms/) and [quota](https://www.maptiler.com/cloud/pricing/) before use. Free use is limited, including restrictions on commercial use. No subscription is created. Display the supplied [MapTiler logo](https://api.maptiler.com/resources/logo.svg) with attribution while imagery is visible. Do not redistribute imagery. The wolf icon comes from this project's iOS assets.

Each component is released independently. Keep Android code, build changes and field instructions together. Never commit local SDK paths, keystores, personal map keys or field logs.
