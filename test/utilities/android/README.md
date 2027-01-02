# Android device commands

[AndroidDevice](device.py) implements the [common device interface](../shared/README.md). The commands below delegate to its methods in the same Python process.

Run from the repository root using Python 3.12 and an unlocked USB tablet with USB debugging authorised. See [Android setup](../../../apps/android/README.md) for JDK, SDK 35 and Platform Tools. The utilities find adb in common SDK locations. Keep Bluetooth, Location (Android 8–11) and the required permissions enabled. Leave the app untouched during testing. Use a dedicated bench with Hiking Mode stopped.

## Build and install

```sh
python3 -m test.utilities.android.device build_install
python3 -m test.utilities.android.device build_install --device SERIAL --no-launch --skip-if-current
```

The first command builds the debug APK, installs in place and launches. With no connected device and no explicit serial it builds only. Close Dog Tracking before replacing a build. Check for an active hike first. Installation uses adb install -r and requires a compatible signing key. No uninstall or data clearing is performed.

`--no-launch` skips launch. `--skip-if-current` compares versionName and versionCode and checks for the debug receiver interface. A matching build launches unless suppressed. Rebuild without the skip flag when sources change within a version.

## Choose an Android device

Use `adb devices -l` locally. One ready device is automatic. With multiple devices select a number or pass `--device SERIAL` to any command. Use the private serial in place of SERIAL.

## Launch and close

```sh
python3 -m test.utilities.android.device launch --device SERIAL
python3 -m test.utilities.android.device close --device SERIAL
```

Launch opens the installed app without building. Close force-stops it without uninstalling. Close checks Hiking Mode before stopping a running app and requires the debug interface. Use only on an idle bench.

## Scan for and connect to a receiver

```sh
python3 -m test.utilities.android.device connect --device SERIAL
python3 -m test.utilities.android.device connect --device SERIAL --receiver NAME
```

Start disconnected. Tracking performs its normal 15-second scan. Select a number, or q to cancel. Interactive terminals display each name and full Bluetooth address. Redirected and unattended output uses numbered placeholders. For automation use the complete advertised name (including any suffix) or the full Bluetooth address. Matching ignores case. A saved short name can differ from the advertised name. Duplicate names require an address. The script verifies the live Bluetooth address after synchronisation.

## Disconnect from a receiver

```sh
python3 -m test.utilities.android.device disconnect --device SERIAL
```

Opens Tracking, requests disconnection and checks the result. The bench interface refuses to interrupt a hike or its recovery.

## Check receiver connection

```sh
python3 -m test.utilities.android.device check --device SERIAL
```

Reports stopped, disconnected, connecting or connected without intentionally launching a stopped app. A verified disconnected state is a successful observation. Receiver scripts accept `--connection-timeout` in seconds for waits (default 60). A single ADB call may take up to 12 more seconds. Status is a snapshot. A local interactive terminal shows the connected name and full address. Redirected or unattended output omits both.

The Android implementation in `device.py` handles ADB transport, response validation and device selection for the same commands as iOS. The debug APK alone contains ReceiverBench. An explicit ordered ADB broadcast requires Android's privileged DUMP permission. Replies carry unique request IDs and scan selection is bound to the original in-memory list for up to two minutes. No second BLE client, exported files or radio configuration are required. The scripts compare full Android Bluetooth addresses instead of iOS peripheral UUIDs. Keep the authorised computer trusted. Only the Map check uses the UI hierarchy.

Successful helper commands other than build/install stay quiet; build/install output remains streamed. If a captured helper fails or times out, its stdout and stderr are replayed before the failure is reported, so diagnostics remain available in VS Code. Receiver identities stay masked in non-interactive output.

## Run receiver workflow test

This command uses the [shared mobile scenario](../../README.md) with the same six steps on both platforms.

```sh
python3 test/run_receiver_workflow.py --platform android
```

Use the ignored `test/setup-parameters.json` shared with [iOS](../ios/README.md). Set `android_id` to the ADB serial and `android_receiver_id` to the exact advertised receiver name or full Bluetooth address. The iOS and Android selectors are independent; use the same exact advertised name on both if available. Never commit the file. Options are `--config PATH`, `--device SERIAL`, `--receiver NAME` and `--connection-timeout 60`. CLI overrides take precedence.

1. Build and install with both skip flags.
2. Launch.
3. Check connection after any automatic startup sync. Keep the receiver if it matches `android_receiver_id`; otherwise disconnect the existing receiver and connect the configured target.
4. Verify Map controls and wait ten seconds.
5. Disconnect and verify.
6. Close and verify process exit.

Success exits 0, workflow failure 1 and invalid parameters 2. After launch, a failure triggers separate disconnect and close attempts. An active hike or inability to verify safe closure requires manual inspection. The app can remember the selected handheld. No test messages are sent.

## Run the real-hardware test

Run the six ordered real-hardware Android workflow phases from the repository root:

```sh
venv/bin/python -m unittest test.android.test_android_receiver_workflow -v
```

This only requires the configured, connected Android tablet. The phases may build/install the debug APK, connect or disconnect a handheld, and close the app. Use an idle, unlocked tablet with Hiking Mode stopped. Android verifies the receiver identity against the configured advertised name or full Bluetooth address.

## Navigate to a tab

```sh
python3 -m test.utilities.android.device navigate --tab compass
```

Use map, compass, tracking, status or messages. Navigation opens the app if needed without building.
