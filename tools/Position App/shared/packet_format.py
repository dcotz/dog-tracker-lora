"""Format receiver snapshots for Log and Monitor without opening a radio."""

import re

from radio.worker import coordinate

LABELS = {
    "POSITION_APP": "Position",
    "TELEMETRY_APP": "Telemetry",
    "TEXT_MESSAGE_APP": "Text message",
    "TEXT_MESSAGE_COMPRESSED_APP": "Text message",
}


def clean(value):
    """Keep untrusted radio strings on one plain-text console line."""
    return "".join(c if c.isprintable() else " " for c in value[:512]).strip()


def sender_info(packet, directory):
    number = packet.get("from")
    if not isinstance(number, int):
        source = packet.get("fromId")
        if not isinstance(source, str) or not re.fullmatch(r"![0-9a-fA-F]{8}", source):
            return "", ""
        number = int(source[1:], 16)
    name = directory.get(f"!{number:08x}")
    return f"!{number:08x}", clean(name) if isinstance(name, str) else ""


def metrics(data, fields):
    """Allow-list numeric values only, even when the SDK adds new fields."""
    return "  ".join(
        f"{key}={data[key]}{unit}" for key, unit in fields.items()
        if type(data.get(key)) in (int, float)
    )


def summary(port, decoded):
    # Decoded SDK dictionaries may contain configuration or binary data. Only
    # supported application fields belong in a user-visible packet summary.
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


def application(packet):
    """Use one classification for CSV eligibility and both display panes."""
    decoded = packet.get("decoded") or {}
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
        port = "Unknown"
    # The SDK may supply a placeholder application for an opaque packet.
    # Only the receiver's explicit encrypted flag qualifies for this filter.
    if packet.get("encrypted"):
        port = "Encrypted"
    return port


def packet_row(packet, directory, received):
    """Return sender ID, short name, application and display line for one receive callback."""
    stamp = received.astimezone().strftime("%H:%M:%S.%f")[:-3]
    node, name = sender_info(packet, directory)
    decoded = packet.get("decoded")
    if not isinstance(decoded, dict):
        decoded = {}
    port = application(packet)
    try:
        detail = summary(port, decoded)
    except (TypeError, ValueError, AttributeError, OverflowError):
        # Invalid UTF-8 or missing nested fields must not suppress the event.
        detail = ""
    sender = f"{name} ({node})" if name else node or "Unknown sender"
    metadata = metrics(packet, {"id": "", "channel": "", "rxRssi": "dBm", "rxSnr": "dB"})
    line = f"{stamp}  [{LABELS.get(port, port)}]  {sender}  {detail}  {metadata}"
    return node, name, port, line.rstrip()
