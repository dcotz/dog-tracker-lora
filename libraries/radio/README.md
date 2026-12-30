# Shared radio sessions

This internal Python package supplies the combined app, the standalone logger HMI, the CLI and the [web tracking service](../../backend/tracking_service/README.md). It has no standalone window. The [Radio tab](../../apps/desktop/ui/README.md) provides the desktop controls. The standalone CSV viewer does not use a receiver.

## Reuse in another application

Install only the backend dependencies with `python -m pip install -r libraries/radio/requirements-py312.txt` from the repository root. Make `libraries/` importable in your launcher, then use `from radio.manager import RadioManager`. Create one manager per application inside the main guard so spawned workers can import the launcher safely. Share sessions across consumers in that process. Keep presentation, persistence and packet filtering in the consuming app. See [the manager](manager.py) and [session](session.py) for the API and the lifecycle below for cleanup.

## Qt-free install

The [radio lock](requirements-py312.txt) also constrains both Python apps during [lock generation](../../docs/BUILDS.md). Keep this environment separate from Qt.

From the repository root use a separate Python 3.12 environment. This includes the Meshtastic SDK, serial and PubSub dependencies and supports the CLI in this checkout. No desktop libraries are required.

Windows PowerShell

```powershell
py -3.12 -m venv .radio-env
.\.radio-env\Scripts\python.exe -m pip install -r libraries/radio/requirements-py312.txt
.\.radio-env\Scripts\python.exe "apps/desktop/position_logger/position_logger.py" --help
```

macOS

```sh
python3.12 -m venv .radio-env
.radio-env/bin/python -m pip install -r libraries/radio/requirements-py312.txt
.radio-env/bin/python "apps/desktop/position_logger/position_logger.py" --help
```

See the [logger guide](../../apps/desktop/position_logger/README.md) for capture arguments. Keep the checkout intact. For another app use only the backend API below.

## Install and use

Use the [Windows or macOS setup](../../apps/desktop/README.md#first-launch) to create a Python 3.12 virtual environment. From the repository root with that environment active, install and launch the combined app.

```sh
python -m pip install -r apps/desktop/requirements-py312.txt
python "apps/desktop/mesh_toolkit.py"
```

The backend uses `meshtastic` for the official API, `PyPubSub` for receive and connection callbacks, `pyserial` for serial discovery and `zeroconf` for local Wi-Fi service discovery. The SDK installs the BLE library Bleak on supported platforms. Session isolation, queues, clocks and locks come from Python’s standard library. The [logger requirements](../../apps/desktop/position_logger/requirements.txt) also cover the desktop logger. This package has no Qt dependency.

Use **Radio → Connect** for desktop access. For the CLI run `python "apps/desktop/position_logger/position_logger.py" --help` and choose one receiver with `--port` or `--ble`. Release that receiver in other applications first. A CLI process cannot reuse a session in an already running desktop process.

## File layout

| File | Responsibility |
| --- | --- |
| `manager.py` | Discover receivers and reuse one session per transport and normalised endpoint. Share a receiver ID registry across all transports. |
| `node_download.py` | Shared SDK mixin for nodes-only requests and replies on USB, BLE and Wi-Fi. Each adapter uses the same class before its SDK base. |
| `wifi.py` | Validate LAN endpoints and own the SDK TCP socket lifecycle. Browse local Meshtastic mDNS services via `zeroconf`. |
| `usb.py`, `bluetooth.py` | Discover ports or BLE devices, normalise keys and construct the Meshtastic interface. |
| `worker.py` | Own SDK callbacks in a spawned process, timestamp packets, snapshot selected fields and report nodes, status and link loss. |
| `readings.py` | Qt-free last battery and GPS samples, valid coordinates and independent receipt times. |
| `session.py` | Read worker events off the GUI thread, maintain the node directory and dispatch packets to private subscriber queues. |
| [Radio tab](../../apps/desktop/ui/radio_tab.py) | Show connections and errors, offer ready sessions to idle tabs and coordinate window close. |

## Channel broadcasts

After the session becomes ready, `session.channels()` returns a copy of enabled slot numbers mapped to names from the handshake. Unnamed slots use their role. Reconnect after changing channel settings. Keys stay inside the SDK process.

`session.send_text(slot, text)` queues a broadcast of 1–200 UTF-8 bytes and returns a concurrent Future. Before queueing, invalid text raises `InvalidMessage` (ValueError), an unavailable receiver or slot raises `SendUnavailable` (ConnectionError) and a busy sender raises `SendBusy` (RuntimeError). These exceptions live in [session.py](session.py). Poll completion outside the session thread. Success means the SDK call returned, without a delivery guarantee. Uncertain outcomes complete the future with `SubmissionUnknown` (ConnectionError). The reason is restricted to predefined descriptions. Never retry automatically. The 15-second monotonic deadline covers queueing, SDK execution and return to the session. The worker skips expired requests. An independent timer fails the Future if no result arrives in time. The SDK may still transmit. Until that single reply drains, another send or node download raises RuntimeError. A late reply releases the writer without revising the outcome. Receive subscriptions stay active. If the writer never returns, release consumers normally and reconnect.

The session thread sends commands on the reverse direction of the process pipe. A worker thread checks the selected slot and calls `sendText` independently of the receive pump. Receive snapshots include destination and PKI metadata for channel filtering. Use a normal subscription and release it before disconnect. [Messages](../../apps/desktop/ui/README.md#messages) owns its own history and display.

## Supported API and connection lifecycle

1. Call `RadioManager.discover(bluetooth)` off the UI thread. The adapter returns endpoint and display-description pairs. Preserve the endpoint exactly, including macOS UUIDs.
2. `manager.connect(port, bluetooth)` starts or reuses a session. It returns before the handshake completes. Wait for `ready` and observe `status`, `diagnostics` and `error`. The label is for display. Endpoint identity uses a normalised transport-specific key.
3. `directory()` returns a copy. `revision` advances when an ID first appears or its short name changes. A recognised position or telemetry packet can introduce an unnamed ID without erasing a known name. SDK updates can explicitly clear a name. Repeated identical entries leave the revision unchanged. `local_id` identifies the receiver. Its cached position can be missing and is independent of tracker positions.
4. Subscribe only while ready. Call `disconnect()` after all subscriptions are released. `remove_closed()` lets the frontend collect final diagnostics before dropping finished rows. The caller serialises changes to the manager registry.

## Latest readings

Call `session.readings(["!1234abcd"])` for a dictionary of immutable snapshots by lowercase node ID. Use `session.local_id` for the connected receiver. An unknown ID returns empty fields. `level` is the raw Meshtastic battery value, including zero and powered values above 100. `point` is the last valid latitude/longitude pair. `no_fix` flags a later unusable position. `fix_at` is the optional GPS timestamp. `altitude_m` is the same point’s reported integer height in metres above mean sea level (MSL). It resets to `None` for a new point without altitude or with an explicit 2D fix. `battery_at` and `position_at` are separate UTC callback times. Initial directory values have no known receipt time. Keep these snapshots within the session that produced them.

`session.packet_senders()` and `session.position_senders()` return independent copies of IDs heard since the session became ready. The first includes identifiable encrypted packets. The second requires a recognised position port and includes reports without a valid fix. Poll `session.activity_revision` for changes to either set. These are session snapshots independent of subscriber queues and cached directory entries.

`session.telemetry_senders()` returns a copy of the remote node IDs seen on the telemetry port since the session became ready. It includes reports without device metrics and excludes encrypted packets, initial directory data and the receiver itself. A new session starts empty. No packet history is stored.

The pump updates one snapshot per node after packet delivery. This API has no history, subscription or teardown and requires no Qt installation. It is intended for latest-value displays such as [Telemetry](../../apps/desktop/ui/README.md#telemetry). Continue using subscriptions for captures.

## Packet flow

Each SDK process owns one interface. This isolates global PubSub callbacks and allows a stalled Bluetooth, TCP or USB close to be bounded. The worker captures monotonic and UTC time together at callback entry. An ordered pipe carries plain events to the session thread. Status, node and error events update session state directly, outside consumer queues.

`session.subscribe()` returns a new FIFO of `(monotonic_time, utc_time, packet)` events. Treat each packet as read-only. The subscription rejects earlier arrivals still in transit. [Log](../../apps/desktop/position_logger/position_logger.py) also rejects events before the CSV start time and owns all filtering, counters, duplicate detection, file handles and summaries. Its queue has no display cap, so sustained disk stalls can increase memory use. [Monitor](../../apps/desktop/radio_monitor/radio_monitor.py) requests a 512-event queue, formats bounded batches and keeps 2,000 display rows. When full it counts dropped display events without waiting. No monitor filter affects another subscriber.

## Interpreting setup diagnostics

The worker reports elapsed setup time, the requested node download mode and recognised SDK milestones. A ten-second heartbeat continues while the SDK constructor blocks. On Wi-Fi, frame counters sample the reader thread and can differ transiently at completion. Use the session readiness flag for control decisions. Never parse progress strings to decide when to subscribe.

The session keeps the latest 100 pending diagnostic lines in a deque. Desktop consumers drain it into a separate bounded console. Report section names, counts and recognised error descriptions only. Keep SDK payloads, configuration values and channel secrets out of diagnostics. See the [operator guide](../../apps/desktop/USER_GUIDE.md#connection-diagnostics).

## Shutdown

Every consumer calls `session.unsubscribe(subscription)` when finished. Log registers cleanup before opening CSVs so the files close first. The GUI refuses to disconnect a busy receiver. On link loss, readiness clears, consumers finish, and the session waits for their release before starting the ten-second worker cleanup deadline. Explicit app exit stops the monitor and requests recording finalisation before disconnecting. The worker owns no CSV. The command-line logger owns its own session, with the same capture engine and cleanup order.

One manager supports concurrent USB, BLE and Wi-Fi sessions. Reconnecting to an existing endpoint reuses its session. For different endpoints, the pump threads atomically claim the local Meshtastic node ID before publishing `ready`. The first successful claim wins. A duplicate or invalid ID leaves the new session unready with an error and triggers its cleanup. The claim is held through subscriber release and worker shutdown. Poll `remove_closed()` for final diagnostics.

The manager can only check the ID after opening the transport. It cannot prevent hardware resets or firmware client takeover during setup. Use distinct radios and one manager per process. Short names and IDs of remote trackers are irrelevant to ownership.

## Consumer contract

Serialise manager calls on one owner thread. Use `manager.remove_closed()` to collect finished sessions and their errors. Use `manager.shutdown()` after every consumer has released its subscription, then wait for the threads outside the UI loop. A caller that forgets to unsubscribe can block shutdown indefinitely. There is deliberately no forced CSV timeout.

```python
import queue

def consume(session, stop, handle):
    """Example live display. Call off the UI thread after session.ready."""
    subscription = session.subscribe(capacity=512)
    try:
        while session.ready and not stop.is_set():
            try:
                event = subscription.events.get(timeout=0.25)
            except queue.Empty:
                continue
            handle(*event)
    finally:
        session.unsubscribe(subscription)
    return subscription.dropped
```

Use an uncapped subscription for capture. Close writers before unsubscribing, including on exceptions. A local empty queue cannot establish a cutoff. The receiver orders packet timestamps and periodic progress markers under one lock. When `session.progress >= cutoff`, all earlier packets have been dispatched to subscribers. Check the FIFO **after** reading progress. An ordered arrival at or beyond cutoff also proves the earlier prefix is complete. Markers stay outside subscriber FIFOs. On link loss drain available events and surface the failure. A crashed process cannot guarantee delivery of unsent packets.

The setup deadline is 180 seconds from worker launch for every transport, independent of status updates. Call `session.disconnect()` to cancel a pending connection. Normal cleanup gets up to ten seconds before forced worker termination. Discovery is separate from connection setup. Keep SDK adapters, pipe messages and worker internals private.

### Last packet time

Read `session.last_packet_at` as a monotonic timestamp or `None` before the first packet dispatched while ready. Check `session.ready` first. Compare with `time.monotonic()` in the same host session. This snapshot updates independently of subscriptions and filters. Setup status, directory updates and progress markers do not count. Receiver-generated telemetry delivered as a packet does count. Use sender and application filters for tracker-specific activity. Silence alone cannot establish link loss. The desktop app owns its quiet threshold and labels.

## Fast connection and node downloads

The desktop UI defaults to fast mode. The Python API keeps its existing full-download default. The optional keyword `skip_nodes=True` requests the SDK’s `noNodes` handshake on a new USB, Bluetooth LE or Wi-Fi session through either `manager.connect(..., skip_nodes=True)` or `manager.connect_wifi(..., skip_nodes=True)`. The firmware can skip the initial remote directory while sending configuration and channels. Normal readiness checks still apply. The session exposes the requested mode as `skip_nodes`. A conflicting mode on a live endpoint raises `ValueError` until disconnected. There is no automatic fallback or persistent radio change.

On any ready session call `session.download_nodes()` to request the directory asynchronously. Firmware must support PhoneAPI’s nodes-only nonce 69421. The adapter sends one ToRadio request through SDK 2.7’s private `_sendToRadio` and consumes the matching completion separately from setup. Check `session.downloading_nodes`, `diagnostics`, `ready` and `error`. Node IDs and names merge into the directory without marking senders active. Pause consumers first. The backend refuses overlaps with unbounded capture subscriptions, pending sends and other downloads. Bounded subscribers may see a pause. A stalled download closes the session after 30 seconds of inactivity or 180 seconds total.

## Local Meshtastic TCP API

During Wi-Fi setup, `SetupTrace` observes complete FromRadio frames before the SDK handler and counts normal returns. It inspects protobuf field names, slot indices and completion ID agreement without logging values or keys. The worker reports a snapshot every ten seconds and at completion or failure. A return does not guarantee that the SDK accepted the record. After setup the adapter forwards frames directly. This hook uses the Meshtastic 2.7 SDK’s private `_handleFromRadio` method. Recheck that entry point when upgrading the SDK.

Pass an optional `report` callback to receive single-line progress, service resolution outcomes, endpoint addresses and totals on the discovery thread. Keep the callback non-blocking. No raw TXT records are logged. The result format is unchanged.

Call `RadioManager.discover_wifi()` off the UI thread for a five-second IPv4 browse of `_meshtastic._tcp.local.` via `zeroconf`. It returns (host, port, label) triples for advertised LAN endpoints. An empty list means no usable advertisements were resolved. Discovery opens no radio sessions. Treat labels as unverified. Manual entry remains available if multicast or the dependency is unavailable. See the [firmware service registration](https://github.com/meshtastic/firmware/blob/develop/src/mesh/wifi/WiFiAPClient.cpp).

Call `manager.connect_wifi(host, port=4403)` with a bare hostname or private IPv4 string and an integer port (1–65535). Invalid syntax raises `ValueError`. Resolution, TCP connection and configuration run in the spawned worker. Check `ready`, `status` and `error` as for USB and BLE. The session exposes `transport` (USB, BLE or Wi-Fi) and `port` (host:port for Wi-Fi). Use the same subscription and cleanup contract. No Qt, discovery or network credentials are involved.

Names are case-normalised. Use one address per physical receiver. Different DNS aliases and raw IP addresses are separate keys. The worker checks the resolved IPv4 address against RFC 1918 and IPv4 link-local ranges and connects to that numeric destination. Use trusted local networks only. No public addresses, IPv6, remote access or port forwarding.

The [official Python API](https://python.meshtastic.org/) exposes [TCPInterface](https://github.com/meshtastic/python/blob/2.7.11/meshtastic/tcp_interface.py). The adapter uses its `hostname` and `portNumber` arguments. The SDK calls `myConnect` at startup and can call it again on EOF. The adapter allows one socket per worker, bounds TCP establishment to ten seconds and requests OS keepalive. Blocking reads allow quiet periods. Failure detection depends on the OS and network. On SDK upgrades recheck this hook and [bench checklist](../../apps/desktop/ui/README.md#bench-checklist). The overall worker setup deadline and CSV cleanup order are unchanged.

## Sharing the library across processes

The [desktop tools](../../apps/desktop/README.md) and [tracking service](../../backend/tracking_service/README.md) share source code. Session ownership and duplicate detection are process-local. Do not have both applications claim the same radio. Multiple dashboard browsers share the service's single subscription. They do not each create a Radio Manager.

The dashboard subscribes after the fast handshake, consumes live packets and releases its subscription before switching endpoints. Filtering, route retention, map pins and administrator access belong to the service. They do not change the radio configuration or desktop CSV path.

## Optional local snapshot

A ready session's `sample_local()` schedules a read of the SDK's getMyNodeInfo cache in the existing worker. Read `local_sample` for the latest (Unix check time, battery level or None, position dictionary). It starts as None. No packet is transmitted or injected into subscriptions. The caller chooses the interval. A check time is not a GPS fix or telemetry report time. Only the dashboard schedules these reads.

The service schedules this optional read when ready and every 60 seconds. It distinguishes missing battery, 0–100 percent and the external-power sentinel above 100. Cached samples are excluded from route history. Desktop clients need no changes to use their existing packet subscriptions.

## Offline regression checks

From the repository root, run `python scripts/verification/run_tests.py --radio` to check session ownership, download guards and packet fan-out. The checks also exercise sequential GPS loss and recovery, blocked sends, late replies and a fresh send after timeout. See the [test guide](../../tests/README.md) for reports and hardware coverage limits. Position and telemetry events must advance only their own receipt clocks.
