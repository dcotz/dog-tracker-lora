"""Verify or regenerate offline FromRadio examples using the pinned official SDK."""

import argparse
import json

from google.protobuf.json_format import ParseDict
from meshtastic.protobuf import mesh_pb2, telemetry_pb2

from fixtures import HERE, fingerprint, packets


def encode(packet):
    """Map the decoded SDK subset to one protobuf notification, without serial framing."""
    fields = packet.copy()
    data = fields.pop("decoded")
    event = mesh_pb2.FromRadio()
    ParseDict(fields, event.packet)
    decoded = event.packet.decoded
    decoded.portnum = data["portnum"]
    if "position" in data:
        body = ParseDict(data["position"], mesh_pb2.Position())
    elif "telemetry" in data:
        body = ParseDict(data["telemetry"], telemetry_pb2.Telemetry())
    else:
        body = None
    decoded.payload = (body.SerializeToString(deterministic=True) if body is not None
                       else data["text"].encode("utf-8"))
    return event.SerializeToString(deterministic=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true", help="Replace generated frames.json")
    args = parser.parse_args()
    frames = {}
    for step in packets():
        name, packet = step["name"], step["packet"]
        if name in frames:
            raise ValueError(f"Duplicate fixture name: {name}")
        raw = encode(packet)
        frames[name] = {"fromRadioHex": raw.hex(), "sha256": fingerprint(packet, raw)}
    target = HERE / "frames.json"
    if args.write:
        target.write_text(json.dumps(frames, indent=2) + "\n", encoding="utf-8")
    elif frames != json.loads(target.read_text(encoding="utf-8")):
        raise SystemExit("Frames differ. Review the inputs before regenerating with --write.")
    print(f"{len(frames)} FromRadio frames {'written' if args.write else 'verified'}")


if __name__ == "__main__":
    main()
