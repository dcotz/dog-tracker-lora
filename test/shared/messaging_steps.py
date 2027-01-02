"""Two real broadcasts on Meshtastic channel slot 1, with no automatic retries."""
from datetime import datetime, timezone
import queue
import re
import time

from libraries.radio.manager import RadioManager
from libraries.radio.readings import packet_sender
from test.shared.receiver_workflow_steps import ConnectedReceiverSteps
from test.utilities.shared.receiver import DEFAULT_CONFIG, load_parameters, log

# The number displayed in Messages is the radio slot, even if some slots are disabled.
SLOT = 1
RECEIVE_SECONDS = 30
PLATFORM_LABELS = {"android": "Android", "ios": "iOS"}


def message_timestamp():
    """Use one clock for both radios. Keep the UTC value safe for URL and ADB paths."""
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def broadcast_text(packet, sender):
    """Ignore unrelated traffic before comparing the expected message body."""
    # 0xffffffff is the broadcast destination. A direct message or MQTT copy
    # would not demonstrate that the two radios exchanged a channel broadcast.
    data = packet.get("decoded") or {}
    if (packet_sender(packet) != sender or packet.get("channel") != SLOT
            or packet.get("to") != 0xffffffff or packet.get("viaMqtt")
            or packet.get("encrypted") or packet.get("pkiEncrypted")
            or data.get("portnum") not in ("TEXT_MESSAGE_APP", 1)):
        return None
    if "text" in data:
        return data["text"]
    # Some SDK versions provide bytes without the decoded text field.
    payload = data.get("payload")
    return payload.decode("utf8", errors="replace") if isinstance(payload, bytes) else None


class MessagingSteps(ConnectedReceiverSteps):
    """The phone controls the handheld over Bluetooth. Python controls the station over Wi-Fi.

    Each send and receive is a separate step. A successful send means the local
    software accepted the text. Only the other radio can confirm delivery.
    """

    phase_methods = (
        *ConnectedReceiverSteps.phase_methods,
        "test_04_open_channel_1",
        "test_05_connect_home_station",
        "test_06_send_from_station",
        "test_07_receive_on_app",
        "test_08_send_from_app",
        "test_09_receive_on_station",
        "test_10_disconnect_receiver",
        "test_11_disconnect_station",
        "test_12_close_app",
    )

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.station = cls.subscription = None
        cls.home = load_parameters(DEFAULT_CONFIG).get("home_base_station")
        if (not isinstance(cls.home, dict) or not cls.home.get("host")
                or not re.fullmatch(r"![0-9a-f]{8}", cls.home.get("node_id", ""))):
            raise ValueError("Configure home_base_station with host, port and node_id.")

    @classmethod
    def release_station(cls):
        if cls.station is None:
            return
        # RadioManager refuses to close a session while consumers still own it.
        log("Releasing the Wi-Fi session with the home station.")
        if cls.subscription is not None:
            cls.station.unsubscribe(cls.subscription)
            cls.subscription = None
        cls.station.disconnect()
        cls.station.join(20)
        if cls.station.is_alive():
            raise TimeoutError("Home station did not disconnect.")
        cls.station = None
        log("Home station disconnected and receiver worker stopped.")

    @classmethod
    def tearDownClass(cls):
        try:
            cls.release_station()
        finally:
            super().tearDownClass()

    def test_04_open_channel_1(self):
        log(f"Opening Messages and selecting channel slot {SLOT}.")
        self.device.navigate("messages")
        chat = self.device.chat_request("open")
        self.assertTrue(chat.get("channel"), "Channel 1 unavailable on handheld.")
        type(self).channel = chat["channel"].strip()
        type(self).handheld = f"!{chat['local']:08x}"
        self.complete_phase()

    def test_05_connect_home_station(self):
        manager = RadioManager()
        host, port = self.home["host"], self.home.get("port", 4403)
        # A DHCP lease can move. Prefer an unambiguous advertisement, then
        # verify the node ID reported by the radio before allowing a broadcast.
        log("Searching Wi-Fi for the configured home station.")
        matches = [(ip, tcp) for ip, tcp, name in manager.discover_wifi()
                   if self.home["node_id"] in name.lower()]
        if len(matches) == 1:
            host, port = matches[0]
            log("Found one matching station. Connecting to its advertised endpoint.")
        else:
            log(f"Found {len(matches)} matches. Trying the saved Wi-Fi endpoint.")
        type(self).station = manager.connect_wifi(host, port, skip_nodes=True)
        deadline = time.monotonic() + self.timeout
        while not self.station.ready:
            if self.station.error or not self.station.is_alive():
                self.fail(self.station.error or "Home station connection closed.")
            if time.monotonic() >= deadline:
                self.fail("Timed out connecting to home station.")
            time.sleep(0.2)
        self.assertEqual(self.station.local_id, self.home["node_id"])
        self.assertNotEqual(self.handheld, self.station.local_id)
        self.assertEqual(self.station.channels().get(SLOT), self.channel,
                         "Channel 1 labels differ or slot is disabled.")
        log(f"Verified the home station, a separate handheld and matching channel {SLOT} labels.")
        self.complete_phase()

    def chat(self, action):
        """Check the conversation on every poll in case the handheld reconnected."""
        response = self.device.chat_request(action)
        self.assertEqual(response.get("channel", "").strip(), self.channel)
        self.assertEqual(response.get("local"), int(self.handheld[1:], 16))
        return response

    def test_06_send_from_station(self):
        # Save the exact expected text across unittest steps. The app builds its
        # own copy from its native platform label and the supplied UTC timestamp.
        stamp = message_timestamp()
        type(self).to_app = f"Test Message for base station to [{PLATFORM_LABELS[self.platform]}] [{stamp}]"
        log("Recording existing messages so old broadcasts cannot satisfy this run.")
        armed = self.chat(f"arm/{self.station.local_id[1:]}/{stamp}")
        self.assertEqual(armed.get("expected"), self.to_app, "App expected a different test message.")
        log(f"Base station sending on channel {SLOT}: {self.to_app}")
        self.station.send_text(SLOT, self.to_app).result(timeout=16)
        type(self).deadline = time.monotonic() + RECEIVE_SECONDS
        self.complete_phase()

    def test_07_receive_on_app(self):
        log(f"Waiting up to {RECEIVE_SECONDS}s for the app to receive a new station message.")
        while time.monotonic() < self.deadline:
            text = self.chat("read").get("received")
            if text is not None and time.monotonic() <= self.deadline:
                self.assertEqual(text, self.to_app)
                log(f"App received on channel 1: {text}")
                self.complete_phase()
                return
            time.sleep(0.4)
        self.fail(f"App did not receive {self.to_app!r} within 30 seconds.")

    def test_08_send_from_app(self):
        # Subscribe before submission so a fast reply cannot be lost.
        type(self).subscription = self.station.subscribe()
        stamp = message_timestamp()
        type(self).to_station = f"Test Message from [{PLATFORM_LABELS[self.platform]}] to base station [{stamp}]"
        log(f"App sending on channel {SLOT}: {self.to_station}")
        self.assertIs(self.chat(f"reply/{stamp}").get("submitted"), True)
        type(self).deadline = time.monotonic() + RECEIVE_SECONDS
        self.complete_phase()

    def test_09_receive_on_station(self):
        log(f"Waiting up to {RECEIVE_SECONDS}s for the station to receive the handheld reply.")
        # Unrelated packets must never restart the timeout.
        while (remaining := self.deadline - time.monotonic()) > 0:
            try:
                received, _, packet = self.subscription.events.get(timeout=remaining)
            except queue.Empty:
                break
            text = broadcast_text(packet, self.handheld)
            if received <= self.deadline and text == self.to_station:
                log(f"Base station received on channel 1: {text}")
                self.complete_phase()
                return
        self.fail(f"Base station did not receive {self.to_station!r} within 30 seconds.")

    def test_10_disconnect_receiver(self):
        self.disconnect_receiver()

    def test_11_disconnect_station(self):
        self.release_station()
        self.complete_phase()

    def test_12_close_app(self):
        self.close_app()
