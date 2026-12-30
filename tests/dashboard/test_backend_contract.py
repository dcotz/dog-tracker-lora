"""Replay the mobile wire contract through the dashboard's actual packet handler."""

import unittest

from google.protobuf.json_format import MessageToDict
from meshtastic.protobuf import mesh_pb2, telemetry_pb2

from backend.tracking_service.receiver import Receiver
from backend.tracking_service.state import Store
from fixtures import scenarios
from radio.session import ReceiverSession


def sdk_packet(raw):
    """Translate official protobuf objects to the SDK dictionary boundary, without transport."""
    packet = mesh_pb2.FromRadio.FromString(raw).packet
    result = MessageToDict(packet)
    decoded = result["decoded"]
    body = packet.decoded.payload
    if decoded["portnum"] == "POSITION_APP":
        decoded["position"] = MessageToDict(mesh_pb2.Position.FromString(body))
    elif decoded["portnum"] == "TELEMETRY_APP":
        decoded["telemetry"] = MessageToDict(telemetry_pb2.Telemetry.FromString(body))
    else:
        decoded["payload"] = body
    return result


def position(profile):
    point = profile.get("position")
    if point:
        return [point["id"], round(point["lat"] * 1e7), round(point["lon"] * 1e7),
                point["alt"], point["fix"], point["rx"]]


class SharedContract(unittest.TestCase):
    def test_step_by_step(self):
        contract = scenarios("contract")
        frames = {key: entry["fromRadioHex"] for key, entry in scenarios("frames").items()}
        frames.update(contract["extra"])
        store = Store(":memory:")
        self.addCleanup(store.db.close)
        receiver = Receiver(store, None)
        receiver.session = ReceiverSession("fictional", "USB")
        self.addCleanup(receiver.session.disconnect)
        receiver.session._handle("ready", 0x10000001)
        receiver.session._handle("channels", {1: "One", 2: "Two"})
        a, b = "!20000001", "!20000002"
        for node in (a, b):
            store.save({"node": node})

        self.assertEqual(len(contract["steps"]), 18)
        for index, step in enumerate(contract["steps"]):
            name = step["frame"]
            receiver.receive(sdk_packet(bytes.fromhex(frames[name])), 1_700_000_100 + index)
            for key, node in (("a", a), ("b", b)):
                self.assertEqual(position(store.profiles[node]), contract["positions"].get(step[key]), name)
            cell = store.profiles[a].get("battery")
            actual = None if not cell else [
                101 if cell["powered"] else cell["level"], cell["source"], cell["rx"]]
            self.assertEqual(actual, contract["batteries"].get(step["battery"]), name)
            self.assertNotIn("battery", store.profiles[b])
            # The backend currently displays repeated broadcasts. Keep this divergence explicit.
            counts = step.get("backendChannels", step["channels"])
            expected = [(slot, a, contract["text"]) for slot, count in enumerate(counts, 1)
                        for _ in range(count)]
            self.assertCountEqual([(m["slot"], m["node"], m["text"]) for m in receiver.messages],
                                  expected, name)
