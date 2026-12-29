# Synthetic Meshtastic examples · format 1

Use these cases as offline input for [automated checks](../README.md) and [Android decoder tests](../android/README.md#protocol-and-recovery). The IDs are invented. Never transmit the examples or replace them with field logs. There are no radio connections, keys or personal coordinates in these files.

## Read a case

Load a JSON array, start with empty state for each case and process its steps in order. Each case references a [scenario](../SCENARIOS.md). The examples cover parts of those scenarios. Each step has an elapsed time `at` in seconds from **1700000000 UTC Unix seconds**. Use the offset for monotonic gaps and the sum for simulated import time. Use these offsets for simulated clocks. Android session tests retain the host import clock and assert the independent wire timestamps and ordering. Receiver R is `!10000001`, A is `!20000001`, B is `!20000002`. A missing field is absent from the sample. An expected JSON null is an unknown or unavailable value.

| File | Inputs and expectations |
|---|---|
| [positions.json](positions.json) | P02, P03, P06 and an equal-fix case. `point` and `altitude` describe the individual decoded sample in degrees and metres. `accepted` indicates replacement of the retained dashboard reading. A valid older sample can have a point and still be rejected. `capture` and `gapSeconds` drive [per-sender CSV checks](../test_desktop_capture.py). |
| [telemetry.json](telemetry.json) | P07 absent, empty, full and externally powered batteries. `level` is a percentage or null. `powered` is true for the 101 sentinel. Missing battery data does not replace the retained reading. |
| [messages.json](messages.json) | F03 Unicode, replay and direct text. `display` is the desktop console body. `mobileGroup` is the expected new mobile group-chat insertion on an enabled channel, also exercised by Android frame replay. |
| [connection_events.json](connection_events.json) | F04 local lifecycle inputs keyed by request. The test drives the scheduled timeout callback, late SDK reply and disconnect completion directly. It does not measure BLE, wall-clock scheduling or link detection. |

## Using the same packet across languages

Each `packet` is a JSON-safe subset of the Python SDK dictionary. The numeric `from` is the original sender. The step's unique `name` joins it to [frames.json](frames.json). Decode `fromRadioHex` into bytes and pass one complete Meshtastic FromRadio protobuf to a decoder. There is no serial prefix, BLE fragmentation or channel key. The generated inputs preserve optional zero values. Packet IDs can repeat by design. Connection events have no wire encoding.

The default offline run checks the SHA-256 pairing of each packet and frame, then exercises Python code using decoded inputs. This detects drift without installing the SDK. It does not establish that the iPhone or Android decoder passed.

## Extend or regenerate

Use the [pinned radio environment](../../libraries/radio/README.md#qt-free-install) with Meshtastic 2.7.11 for regeneration. Run from the repository root with that environment active.

1. Edit the source cases and set expected outcomes independently. Keep step names unique across files.
2. Run `python tests/build_frames.py --write` to regenerate the complete wire file using the official protobuf classes. Review the diff, including intentional duplicates and absent fields.
3. Run `python tests/build_frames.py` to compare with the SDK without writing. Then run `python run_tests.py --fixtures` and `python run_tests.py --all`. Commit source, generated frames and documentation together.

The pairing digest covers the sorted, compact, ASCII-escaped Python JSON representation of the packet, a NUL separator and the raw bytes. The SDK comparison is a separate maintainer check. The default launcher needs only Python.
