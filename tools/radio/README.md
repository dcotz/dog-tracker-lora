# Shared radio sessions

## File layout

| File | Responsibility |
| --- | --- |
| `manager.py` | Discover receivers and reuse one session per transport and normalised endpoint. Block concurrent mixed transports. |
| `usb.py`, `bluetooth.py` | Discover ports or BLE devices, normalise keys and construct the Meshtastic interface. |
| `worker.py` | Own SDK callbacks in a spawned process, timestamp packets, snapshot selected fields and report nodes, status and link loss. |
| `session.py` | Read worker events off the GUI thread, maintain the node directory and dispatch packets to private subscriber queues. |
| [Radio tab](../radio_tab.py) | Show connections and errors, offer ready sessions to idle tabs and coordinate window close. |

## Packet flow

Each SDK process owns one interface. This isolates global PubSub callbacks and allows a stalled Bluetooth or USB close to be bounded. The worker captures monotonic and UTC time together at callback entry. An ordered pipe carries plain events to the session thread. Status, node and error events update session state directly, outside consumer queues.

`session.subscribe()` returns a new FIFO of `(monotonic_time, utc_time, packet)` events. Treat each packet as read-only. The subscription rejects earlier arrivals still in transit. [Record](../position_logger/position_logger.py) also rejects events before the CSV start time and owns all filtering, counters, duplicate detection, file handles and summaries. Its queue has no display cap, so sustained disk stalls can increase memory use. [Monitor](../radio_monitor.py) requests a 512-event queue, formats bounded batches and keeps 2,000 display rows. When full it counts dropped display events without waiting. No monitor filter affects another subscriber.

## Shutdown

Every consumer calls `session.unsubscribe(subscription)` when finished. Record registers cleanup before opening CSVs so the files close first. The GUI refuses to disconnect a busy receiver. On link loss, readiness clears, consumers finish, and the session waits for their release before starting the ten-second worker cleanup deadline. Explicit app exit stops the monitor and requests recording finalisation before disconnecting. The worker owns no CSV. The command-line logger owns its own session, with the same capture engine and cleanup order.

The manager is local to one app instance. USB paths and BLE addresses do not provide a common physical ID. Use distinct endpoints on one transport for concurrent independent receivers.
