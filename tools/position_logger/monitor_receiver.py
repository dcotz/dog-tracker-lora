"""Receive-only Meshtastic worker. Only presentation-safe fields cross into Qt."""

import logging
import queue
import re
from contextlib import ExitStack
from datetime import datetime

from .position_logger import coordinate, open_receiver, receiver_connected

LABELS = {
    "POSITION_APP": "Position",
    "TELEMETRY_APP": "Telemetry",
    "TEXT_MESSAGE_APP": "Text message",
    "TEXT_MESSAGE_COMPRESSED_APP": "Text message",
}


def clean(value):
    """Keep untrusted radio strings on one plain-text console line."""
    return "".join(c if c.isprintable() else " " for c in value[:512]).strip()


def sender_info(packet, radio):
    number = packet.get("from")
    if not isinstance(number, int):
        source = packet.get("fromId")
        if not isinstance(source, str) or not re.fullmatch(r"![0-9a-fA-F]{8}", source):
            return "", ""
        number = int(source[1:], 16)
    info = (radio.nodesByNum or {}).get(number) or {}
    name = (info.get("user") or {}).get("shortName")
    return f"!{number:08x}", clean(name) if isinstance(name, str) else ""


def metrics(data, fields):
    """Allow-list numeric values only, even when the SDK adds new fields."""
    return "  ".join(
        f"{key}={data[key]}{unit}" for key, unit in fields.items()
        if type(data.get(key)) in (int, float)
    )


def summary(port, decoded):
    if port in ("TEXT_MESSAGE_APP", "TEXT_MESSAGE_COMPRESSED_APP"):
        text = decoded.get("text")
        if text is None and port == "TEXT_MESSAGE_APP":
            payload = decoded.get("payload")
            if isinstance(payload, bytes):
                text = payload.decode("utf-8")
        return clean(text) if isinstance(text, str) else ""
    if port == "POSITION_APP":
        pos = decoded.get("position") or {}
        return metrics({
            "lat": coordinate(pos, "latitude"), "lon": coordinate(pos, "longitude"),
            "alt": pos.get("altitude"), "sats": pos.get("satsInView"),
        }, {"lat": "", "lon": "", "alt": "m", "sats": ""})
    if port == "NODEINFO_APP":
        user = decoded.get("user") or {}
        return "  ".join(
            clean(user[key]) for key in ("longName", "hwModel", "role")
            if isinstance(user.get(key), str)
        )
    if port == "ROUTING_APP":
        result = (decoded.get("routing") or {}).get("errorReason")
        return clean(result) if isinstance(result, str) else ""
    if port == "TELEMETRY_APP":
        telemetry = decoded.get("telemetry") or {}
        for group, fields in (
            ("deviceMetrics", {"batteryLevel": "%", "voltage": "V", "channelUtilization": "%",
                               "airUtilTx": "%", "uptimeSeconds": "s"}),
            ("environmentMetrics", {"temperature": "°C", "relativeHumidity": "%",
                                    "barometricPressure": "hPa", "voltage": "V"}),
            ("airQualityMetrics", {"pm10Standard": "", "pm25Standard": "", "pm100Standard": ""}),
            ("powerMetrics", {"ch1Voltage": "V", "ch1Current": "mA"}),
            ("localStats", {"numPacketsTx": "", "numPacketsRx": "", "numOnlineNodes": ""}),
        ):
            if group in telemetry:
                return group + " " + metrics(telemetry[group], fields)
    return ""


def packet_row(packet, radio):
    """Return sender ID, short name and display line for one receive callback."""
    stamp = datetime.now().astimezone().strftime("%H:%M:%S.%f")[:-3]
    node, name = sender_info(packet, radio)
    decoded = packet.get("decoded")
    if not isinstance(decoded, dict):
        decoded = {}
    port = decoded.get("portnum", packet.get("portnum"))
    if isinstance(port, int):
        from meshtastic.protobuf.portnums_pb2 import PortNum

        try:
            port = PortNum.Name(port)
        except ValueError:
            port = f"Port {port}"
    if not isinstance(port, str) or not re.fullmatch(r"[A-Za-z0-9_ ]{1,64}", port):
        port = "Encrypted" if "encrypted" in packet else "Unknown"
    try:
        detail = summary(port, decoded)
    except (TypeError, ValueError, AttributeError, OverflowError):
        # Invalid UTF-8 or missing nested fields must not suppress the event.
        detail = ""
    sender = f"{name} ({node})" if name else node or "Unknown sender"
    metadata = metrics(packet, {"id": "", "channel": "", "rxRssi": "dBm", "rxSnr": "dB"})
    line = f"{stamp}  [{LABELS.get(port, port)}]  {sender}  {detail}  {metadata}"
    return node, name, line.rstrip()


def listen(port, bluetooth, events, stop):
    """Own one receiver in an isolated process until Stop or connection loss."""
    from pubsub import pub

    # Never forward SDK log records, exception payloads or raw dictionaries.
    logging.disable(logging.CRITICAL)
    dropped = 0

    def receive(packet, interface):
        nonlocal dropped
        if stop.is_set():
            return
        try:
            events.put_nowait(("packet", packet_row(packet, interface), dropped))
        except queue.Full:
            # Never block Meshtastic's publisher on the speed of GUI rendering.
            dropped += 1

    with ExitStack() as cleanup:
        try:
            # This process only opens one radio. Subscribe before the blocking
            # handshake so startup events are visible without replaying node data.
            pub.subscribe(receive, "meshtastic.receive")
            try:
                radio = open_receiver(port, bluetooth=bluetooth, report=lambda line: None)
                cleanup.callback(radio.close)
                if not receiver_connected(radio):
                    raise ConnectionError()
                names = {}
                for number, info in (radio.nodesByNum or {}).copy().items():
                    name = (info.get("user") or {}).get("shortName")
                    if isinstance(name, str) and name:
                        names[f"!{number:08x}"] = clean(name)
                events.put(("ready", names, dropped))
                while not stop.wait(0.25):
                    if not receiver_connected(radio):
                        raise ConnectionError()
            finally:
                pub.unsubscribe(receive, "meshtastic.receive")
        except (Exception, SystemExit) as exc:
            events.put(("error", type(exc).__name__, dropped))
        finally:
            # Notify the host before SDK cleanup, which can stall on BLE.
            events.put(("closing", None, dropped))
