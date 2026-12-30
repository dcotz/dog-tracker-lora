# Dog Tracking architecture

This guide describes the current checkout. The [source checkpoints](RELEASING.md#source-checkpoints) preserve the earlier layout and versions for rollback. Start with [tracking behaviour](TRACKING_BEHAVIOUR.md) for data semantics or [verification scenarios](../tests/SCENARIOS.md) for observable outcomes.

## Connection ownership

A tracker sends packets over the mesh. A handheld or home receiver exposes packets to a client. A phone may also supply a position to its paired handheld. These are separate links. A successful client connection says nothing about whether a particular tracker was heard.

```text
                                  One client path per receiver
Meshtastic receiver ── BLE ─────► iOS MeshReceiver OR Android Ble
                    └─ USB, BLE or local TCP ─► Python radio worker
                                                  │ ordered IPC
                                             ReceiverSession
                                             ├─ state snapshots
                                             └─ subscriber queues
                                                  │
                              Mesh Toolkit OR tracking service ── WebSocket ─► browsers
                                               ▲                 HTTP commands ─┘
                                               └─ SQLite
```

The alternatives show ownership, not a radio bridge. Use separate receivers for simultaneous native clients. Browsers share the backend connection. Python managers coordinate within one application process only. Neither manager discovers ownership in another process. A registered tracker is identified by its numeric node ID. A port, network address, Bluetooth identifier or display name alone cannot establish that identity.

## Component boundaries

| Component and entry | Responsibilities | Boundary |
|---|---|---|
| [iOS](../apps/ios/README.md) · [Xcode project](../apps/ios/DogTracking.xcodeproj) | SwiftUI views, Core Bluetooth session, phone location, protected profiles and chats | [MeshReceiver](../apps/ios/DogTracking/MeshReceiver.swift) serialises writes. [HikeRecovery](../apps/ios/DogTracking/HikeRecovery.swift) decides when to retry a lost hiking connection. [MeshProtocol](../apps/ios/DogTracking/MeshProtocol.swift) decodes the wire format. [TrackingView](../apps/ios/DogTracking/TrackingView.swift) coordinates lifecycle and persistence callbacks. |
| [Android](../apps/android/README.md) · [manifest](../apps/android/app/src/main/AndroidManifest.xml) | Kotlin UI, application state, persistence, sensors, foreground hiking service | In [the Kotlin package](../apps/android/app/src/main/java/com/dcotz/dogtracking), Tracker coordinates state, [Recovery](../apps/android/app/src/main/java/com/dcotz/dogtracking/Recovery.kt) checks reconnect eligibility, Ble owns GATT, Wire decodes frames, Store persists snapshots and HikeService owns foreground execution. |
| [Mesh Toolkit](../apps/desktop/mesh_toolkit.py) | Qt tabs, diagnostics, capture and review | Uses [radio](../libraries/radio/README.md). Capture owns CSVs. Review works from saved files. Neither belongs in the transport. |
| [Web service](../backend/tracking_service/__main__.py) | Select one receiver, manage access and persist latest state and optional routes | [Receiver](../backend/tracking_service/receiver.py) consumes radio events. [Server](../backend/tracking_service/server.py) owns access policy and commands. [Snapshot delivery](../backend/tracking_service/snapshots.py) serves HTTP state and live updates. Run one foreground process per data directory. |
| [Browser](../apps/web/README.md) | Leaflet rendering, operator input and guest viewing | [View code](../apps/web/app.js) delegates same-origin HTTP and the read-only live socket to [the feed](../apps/web/feed.js). Only the server authorises writes. No direct radio access. |

## Following a packet

1. [RadioManager](../libraries/radio/manager.py) normalises the endpoint. [ReceiverSession](../libraries/radio/session.py) additionally checks the reported device ID against active sessions. A duplicate transport path can still briefly open during identification.
2. The [worker](../libraries/radio/worker.py) timestamps callbacks once and forwards ordered events and progress markers. A connected transport still needs a completed Meshtastic handshake. Fast setup can omit the remote directory.
3. Session state supplies latest readings and names. Each subscriber has a separate queue. Bounded displays count drops. Recording uses an unbounded queue to avoid silent loss. Backlog and long-run memory remain risks.
4. [Capture](../apps/desktop/position_logger/position_logger.py) drains eligible events to the stop boundary and closes files before releasing the subscription. Other tabs keep their subscriptions. On link loss, allow consumers to finalise before terminating a stuck worker.
5. The backend instead updates [latest state](../backend/tracking_service/state.py) and [routes](../backend/tracking_service/tracks.py). Browsers get replaceable snapshots. A browser refresh cannot reconstruct packets missed while the service was offline.

## State, safety and deployment

- Mobile profiles and histories live on the device. Desktop files and web records do not synchronise with them. A saved point can survive a disconnected session. Always preserve its age.
- Mobile Hiking Mode is explicit. Recovery must verify the same handheld and GPS configuration before resuming. Keep GPS consent and restoration intent separate from session readiness. See [iOS field guide](../apps/ios/USER_GUIDE.md) and [Android field guide](../apps/android/USER_GUIDE.md).
- [Web setup and recovery](../backend/tracking_service/README.md) distinguishes loopback, trusted guests and token-restricted viewing. The terminal setup code is private. HTTP is unencrypted. Never publish dashboard or radio ports to the internet.
- Map providers can receive tile locations or a requested download area. Offline overlays cover a selected area. They do not extend radio coverage.
- The [Pi directory](../deployment/raspberry_pi/README.md) documents future deployment. Firmware is external. There is no hosted cloud relay or repository-managed firmware build.

## Where to make changes

Extend existing modules first. Shared Python transport changes belong in the Qt-free library. Preserve the desktop CLI and check both Python consumers. Keep browser permissions in the backend, component settings local and UI dependencies out of shared logic. For Swift and Kotlin use the same examples and behaviour decisions, while retaining native BLE and lifecycle ownership. Introduce another module only when its responsibility and consumers are clear.

## Interpreting failures

Keep the reason separate from the outcome. Invalid input, access denial or a busy channel can reject a request before it enters the queue. Once handed off, a transport timeout or disconnect can leave delivery unknown. Never retry a broadcast automatically. A positive SDK response or handheld write confirms only that local step. For mobile location shares, read the text and position results separately.

[Mesh Toolkit](../apps/desktop/USER_GUIDE.md) and the [service](../backend/tracking_service/README.md) use the same [session exceptions](../libraries/radio/session.py). The [browser](../apps/web/feed.js) also has an HTTP boundary. Require a positive submission acknowledgement before clearing a draft. Keep storage errors distinct from transport failures. Diagnostics should identify the failing operation without message contents, coordinates, credentials or raw database errors.
