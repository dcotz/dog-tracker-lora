"""Isolated SDK owner. No Qt widgets, files or consumer-specific processing."""

import logging
import queue
import signal
import time
from contextlib import ExitStack
from datetime import datetime, timezone
from threading import Event, Lock, Thread

from . import bluetooth as ble, usb, wifi
# Preserve the public coordinate import used by existing desktop and CLI callers.
from .readings import Readings, coordinate, coordinates, update


def receiver_position(radio):
    """Read the connected node's last reported coordinates without transmitting."""
    info = radio.getMyNodeInfo() or {}
    return coordinates(info.get("position") or {})


def receiver_connected(radio, transport):
    """Check SDK state and, when exposed, the underlying link.

    The SDK may only clear its flag after a blocking disconnect finishes.
    TCP can discard its socket before announcing loss. Serial uses the SDK flag.
    """
    if not radio.isConnected.is_set():
        return False
    if transport == "Wi-Fi":
        return wifi.connected(radio)
    client = getattr(getattr(radio, "client", None), "bleak_client", None)
    return getattr(client, "is_connected", True)


# Translate only known milestones. Raw Meshtastic debug records can contain
# private configuration, coordinates and entire packets. Wording varies by SDK.
CONNECTION_STEPS = {
    "Scanning for BLE devices": "Scanning for the selected receiver",
    "BLE connected": "Bluetooth link established",
    "Mesh configure starting": "Starting Meshtastic configuration download",
    "No reply to want_config": "No configuration reply yet, retrying",
    "Received myinfo:": "Receiver identity received",
    "Received device metadata:": "Device metadata received",
    "Config complete ID ": "Configuration transfer complete",
}


def open_receiver(port, *, transport, report, skip_nodes=False):
    """Report timed setup milestones and return an open receiver for the caller to close."""
    started = time.monotonic()
    adapter = {"USB": usb, "BLE": ble, "Wi-Fi": wifi}[transport]
    done = Event()
    last_step = "Opening receiver"

    def write(message):
        report(f"[{transport} +{time.monotonic() - started:.1f}s] {message}")

    trace = wifi.SetupTrace(write) if transport == "Wi-Fi" else None

    def waiting():
        while not done.wait(10):
            detail = trace.snapshot() if trace else f"Last step: {last_step}"
            write(f"Still waiting for setup. {detail}")

    def observe(logger, resources):
        original_level = logger.getEffectiveLevel()

        def milestone(record):
            nonlocal last_step
            for prefix, message in CONNECTION_STEPS.items():
                if str(record.msg).startswith(prefix):
                    last_step = message
                    write(message)
                    break
            # Keep newly enabled SDK debug traffic out of other log handlers.
            return record.levelno >= original_level

        logger.addFilter(milestone)
        resources.callback(logger.removeFilter, milestone)
        resources.callback(logger.setLevel, logger.level)
        logger.setLevel(logging.DEBUG)

    write(f"Opening receiver {port}")
    with ExitStack() as resources:
        for module in ("meshtastic.mesh_interface", "meshtastic.ble_interface"):
            observe(logging.getLogger(module), resources)
        # SDK constructors block while the radio sends its configuration.
        heartbeat = Thread(target=waiting, daemon=True)
        heartbeat.start()
        try:
            write("Node database: skip requested" if skip_nodes else "Node database: full download requested")
            if trace:
                radio = wifi.connect(port, trace=trace, skip_nodes=skip_nodes)
            else:
                radio = adapter.connect(port, skip_nodes=skip_nodes)
        except (Exception, SystemExit) as exc:
            reason = type(exc).__name__
            if trace:
                # Only expose recognised, constant SDK errors. Other exceptions
                # can contain configuration, payloads or local filesystem paths.
                write(trace.snapshot())
                if str(exc) in ("Timed out waiting for connection completion",
                                "Timed out waiting for interface config"):
                    reason += f" • {exc}"
                last_step = trace.kind if trace.frames else last_step
            write(f"Setup failed after '{last_step}' ({reason})")
            raise
        finally:
            if trace:
                trace.active = False
            done.set()
            heartbeat.join()
    if trace:
        write(trace.snapshot())
    write("Handshake complete" if radio.isConnected.is_set() else "Handshake incomplete")
    return radio


def packet_snapshot(packet):
    """Keep plain receive data, excluding SDK objects and admin/config payloads."""
    result = {k: packet[k] for k in (
        "from", "fromId", "to", "pkiEncrypted", "id", "channel", "rxTime",
        "rxRssi", "rxSnr", "viaMqtt", "portnum"
    ) if k in packet}
    if "encrypted" in packet:
        result["encrypted"] = True
    decoded = packet.get("decoded") or {}
    data = {}
    for key in ("portnum", "text", "position", "telemetry", "user", "routing"):
        value = decoded.get(key)
        if isinstance(value, dict):
            value = {k: v for k, v in value.items() if k not in ("raw", "publicKey", "privateKey")}
        if value is not None:
            data[key] = value
    if decoded.get("portnum") == "TEXT_MESSAGE_APP" and "text" not in decoded:
        data["payload"] = decoded.get("payload")
    result["decoded"] = data
    return result


def active_channels(radio):
    """Expose only enabled slot numbers and display names, never channel keys."""
    from meshtastic.protobuf.channel_pb2 import Channel

    roles = {Channel.Role.PRIMARY: "Primary", Channel.Role.SECONDARY: "Secondary"}
    return {
        item.index: item.settings.name.strip() or roles[item.role]
        for item in (getattr(getattr(radio, "localNode", None), "channels", None) or ())
        if item.role in roles
    }


def serve(port, transport, pipe, stop, *, skip_nodes=False):
    """Timestamp once at the SDK callback and serialize events from one thread."""
    from pubsub import pub

    # The CLI parent handles Ctrl-C and drains its subscription before teardown.
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    pending = queue.SimpleQueue()
    ordering = Lock()
    lost = Event()

    def enqueue_packet(packet, interface):
        # Stamp once before queueing. Both consumers see the same arrival even
        # when the GUI renders later or a different sender is being recorded.
        arrival, utc = time.monotonic(), datetime.now(timezone.utc)
        number = packet.get("from")
        if isinstance(number, int):
            info = (interface.nodesByNum or {}).get(number)
            if info:
                updated(info, interface)
        pending.put(("packet", (arrival, utc, packet_snapshot(packet))))

    def receive(packet, interface):
        # Serialize timestamp assignment through enqueue, including overlapping
        # callbacks. A later packet or progress marker proves the earlier prefix.
        with ordering:
            enqueue_packet(packet, interface)

    def updated(node, interface):
        if isinstance(node.get("num"), int):
            pending.put(("node", (node["num"], (node.get("user") or {}).get("shortName") or "")))

    def on_loss(interface):
        lost.set()

    def report(message):
        pending.put(("status", message))

    def request_nodes():
        try:
            radio.request_nodes(pending)
        except (Exception, SystemExit) as exc:
            pending.put(("error", f"Node request failed ({type(exc).__name__})"))

    def send_text(slot, name, text, deadline):
        # An SDK write can block. Keep the receive pump and link checks independent.
        try:
            if stop.is_set() or lost.is_set() or active_channels(radio).get(slot) != name:
                raise ConnectionError("Channel unavailable")
            if time.monotonic() >= deadline:
                raise TimeoutError("Stale send request")
            radio.sendText(text, channelIndex=slot, wantAck=False)
        except (Exception, SystemExit) as exc:
            pending.put(("sent", type(exc).__name__))
        else:
            pending.put(("sent", None))

    # SDK setup blocks. Keep progress flowing during the initial database transfer.
    def pump():
        next_marker = time.monotonic() + 0.25
        while True:
            # Advance even on a quiet mesh or a continuous stream of node updates.
            # The marker must follow all packets stamped before it in the FIFO.
            if time.monotonic() >= next_marker:
                with ordering:
                    now = time.monotonic()
                    pending.put(("progress", now))
                next_marker = now + 0.25
            try:
                event = pending.get(timeout=max(0, next_marker - time.monotonic()))
            except queue.Empty:
                continue
            if event is None:
                return
            pipe.send(event)

    sender = Thread(target=pump, daemon=True)
    sender.start()
    with pipe, ExitStack() as cleanup:
        try:
            # One process per receiver isolates global PubSub topics and BLE cleanup.
            with ExitStack() as listeners:
                for callback, topic in ((updated, "meshtastic.node.updated"),
                                        (receive, "meshtastic.receive"),
                                        (on_loss, "meshtastic.connection.lost")):
                    pub.subscribe(callback, topic)
                    listeners.callback(pub.unsubscribe, callback, topic)
                radio = open_receiver(
                    port, transport=transport, report=report, skip_nodes=skip_nodes
                )
                cleanup.callback(radio.close)
                if transport == "BLE":
                    report("Draining startup traffic…")
                    stop.wait(2)
                if stop.is_set():
                    return
                if not receiver_connected(radio, transport) or lost.is_set():
                    raise ConnectionError("Disconnected during setup")
                for info in (radio.nodesByNum or {}).copy().values():
                    updated(info, radio)
                    # Only allow-listed measurements cross IPC. Never use connection
                    # time as the receipt time for the SDK's cached node directory.
                    if isinstance(info.get("num"), int):
                        sample = update(Readings(), info.get("deviceMetrics"), info.get("position"))
                        if sample.level is not None or sample.point is not None:
                            pending.put(("readings", (info["num"], sample)))
                pending.put(("channels", active_channels(radio)))
                pending.put(("ready", radio.myInfo.my_node_num))
                previous = None
                while not stop.is_set():
                    if not sender.is_alive() or lost.is_set() or not receiver_connected(radio, transport):
                        raise ConnectionError("Receiver disconnected")
                    point = receiver_position(radio)
                    if point != previous:
                        pending.put(("position", point))
                        previous = point
                    # ReceiverSession allows one small outbound request at a time.
                    if pipe.poll(0.25):
                        command = pipe.recv()
                        if command == "sample_local":
                            # Never forward the full node dictionary or request a mesh broadcast.
                            info = radio.getMyNodeInfo() or {}
                            position = info.get("position") or {}
                            fields = ("latitude", "longitude", "latitudeI", "longitudeI",
                                      "altitude", "time", "timestamp", "fixType", "fixQuality")
                            pending.put(("local_sample", (
                                time.time(), (info.get("deviceMetrics") or {}).get("batteryLevel"),
                                {key: position[key] for key in fields if key in position},
                            )))
                        elif command == "download_nodes":
                            Thread(target=request_nodes, daemon=True).start()
                        else:
                            Thread(target=send_text, args=command, daemon=True).start()
        except (Exception, SystemExit) as exc:
            reason = type(exc).__name__
            if transport == "Wi-Fi":
                reason = {
                    "LocalAddressError": "Host resolves outside the private LAN",
                    "gaierror": "Cannot resolve receiver name. Try its LAN IPv4 address",
                    "ConnectionRefusedError": "TCP refused. Check Wi-Fi and the API port",
                    "TimeoutError": "Wi-Fi connection timed out",
                    "ConnectionError": "Wi-Fi link lost or handshake incomplete",
                }.get(reason, f"Wi-Fi failure ({reason})")
            with ordering:
                pending.put(("error", reason))
        finally:
            pending.put(("closing", None))
            pending.put(None)
            sender.join()
            # Signal EOF before close() in case the SDK blocks during teardown.
            pipe.close()
