# Shared radio sessions

This internal Python package supplies the combined app, the standalone logger HMI and the CLI. It has no standalone window. The [Radio tab](../Position%20App/ui/README.md) provides the desktop controls. The standalone CSV viewer does not use a receiver.

## Reuse in another application

Install only the backend dependencies with `python -m pip install -r "tools/Position App/radio/requirements.txt"` from the repository root. Make `tools/` importable in your launcher, then use `from radio.manager import RadioManager`. Create one manager per application inside the main guard so spawned workers can import the launcher safely. Share sessions across consumers in that process. Keep presentation, persistence and packet filtering in the consuming app. See [the manager](manager.py) and [session](session.py) for the API and the lifecycle below for cleanup.

## Install and use

Use the [Windows or macOS setup](../Position%20App/README.md#first-launch) to create a Python 3.10+ virtual environment. From the repository root with that environment active, install and launch the combined app.

```sh
python -m pip install -r requirements.txt
python "tools/Position App/position_app.py"
```

The backend uses `meshtastic` for the official API, `PyPubSub` for receive and connection callbacks, and `pyserial` for serial discovery. The SDK installs the BLE library Bleak on supported platforms. Session isolation, queues, clocks and locks come from Python’s standard library. The [logger requirements](../Position%20App/position_logger/requirements.txt) also cover the desktop logger. This package has no Qt dependency.

Use **Radio → Connect** for desktop access. For the CLI run `python "tools/Position App/position_logger/position_logger.py" --help` and choose one receiver with `--port` or `--ble`. Release that receiver in other applications first. A CLI process cannot reuse a session in an already running desktop process.

## File layout

| File | Responsibility |
| --- | --- |
| `manager.py` | Discover receivers and reuse one session per transport and normalised endpoint. Block concurrent mixed transports. |
| `usb.py`, `bluetooth.py` | Discover ports or BLE devices, normalise keys and construct the Meshtastic interface. |
| `worker.py` | Own SDK callbacks in a spawned process, timestamp packets, snapshot selected fields and report nodes, status and link loss. |
| `session.py` | Read worker events off the GUI thread, maintain the node directory and dispatch packets to private subscriber queues. |
| [Radio tab](../Position%20App/ui/radio_tab.py) | Show connections and errors, offer ready sessions to idle tabs and coordinate window close. |

## Connection lifecycle

1. Call `RadioManager.discover(bluetooth)` off the UI thread. The adapter returns endpoint and display-description pairs. Preserve the endpoint exactly, including macOS UUIDs.
2. `manager.connect(port, bluetooth)` starts or reuses a session. It returns before the handshake completes. Wait for `ready` and observe `status`, `diagnostics` and `error`. The label is for display. Endpoint identity uses a normalised transport-specific key.
3. `directory()` returns a copy. A changed `revision` indicates the cached names need refreshing. `local_id` identifies the receiver. Its cached position can be missing and is independent of tracker positions.
4. Subscribe only while ready. Call `disconnect()` after all subscriptions are released. `remove_closed()` lets the frontend collect final diagnostics before dropping finished rows. The caller serialises changes to the manager registry.

## Packet flow

Each SDK process owns one interface. This isolates global PubSub callbacks and allows a stalled Bluetooth or USB close to be bounded. The worker captures monotonic and UTC time together at callback entry. An ordered pipe carries plain events to the session thread. Status, node and error events update session state directly, outside consumer queues.

`session.subscribe()` returns a new FIFO of `(monotonic_time, utc_time, packet)` events. Treat each packet as read-only. The subscription rejects earlier arrivals still in transit. [Log](../Position%20App/position_logger/position_logger.py) also rejects events before the CSV start time and owns all filtering, counters, duplicate detection, file handles and summaries. Its queue has no display cap, so sustained disk stalls can increase memory use. [Monitor](../Position%20App/radio_monitor/radio_monitor.py) requests a 512-event queue, formats bounded batches and keeps 2,000 display rows. When full it counts dropped display events without waiting. No monitor filter affects another subscriber.

## Shutdown

Every consumer calls `session.unsubscribe(subscription)` when finished. Log registers cleanup before opening CSVs so the files close first. The GUI refuses to disconnect a busy receiver. On link loss, readiness clears, consumers finish, and the session waits for their release before starting the ten-second worker cleanup deadline. Explicit app exit stops the monitor and requests recording finalisation before disconnecting. The worker owns no CSV. The command-line logger owns its own session, with the same capture engine and cleanup order.

The manager is local to one app instance. USB paths and BLE addresses do not provide a common physical ID. Use distinct endpoints on one transport for concurrent independent receivers.
