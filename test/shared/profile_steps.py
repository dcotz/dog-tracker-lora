"""Tracking profile lifecycle shared by both physical devices."""
import time

from test.shared.receiver_workflow_steps import ConnectedReceiverSteps
from test.utilities.shared.receiver import ERRORS, UnsafeSession, log, phase_launch

# The debug adapters use the same path fields: node ID, kind, name and palette key.
DOG = "1234abcd/dog/doggy/red"
PERSON = "1234abce/person/person/blue"
STATION = "1234abcf/station/station/green"


def node_id(profile):
    return int(profile.split("/")[0], 16)


def describe(profile):
    """Render the adapter path as the fields a tester sees in Tracking."""
    node, kind, name, colour = profile.split("/")
    return f"{kind} '{name}' (!{node}, {colour})"


class ProfileSteps(ConnectedReceiverSteps):
    phase_methods = (
        *ConnectedReceiverSteps.phase_methods,
        "test_04_add_dog",
        "test_05_reject_duplicate_person",
        "test_06_add_person",
        "test_07_reject_duplicate_station",
        "test_08_add_station",
        "test_09_wait_ten_seconds",
        "test_10_remove_dog",
        "test_11_remove_person",
        "test_12_remove_station",
        "test_13_disconnect_receiver",
        "test_14_close_app",
    )

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # pending tracks possible writes for cleanup. saved tracks only confirmed
        # writes and is the expected configuration for the next assertion.
        cls.pending = []
        cls.saved = []

    @classmethod
    def tearDownClass(cls):
        try:
            if cls.started and cls.pending:
                log(f"Cleanup: pending test profiles to check = {len(cls.pending)}.")
                cls.device.navigate("tracking")
                failures = []
                for profile in cls.pending:
                    try:
                        reply = cls.device.profile_request("remove", profile)
                        log(f"Cleanup for {describe(profile)} returned {reply.get('result', 'no result')}.")
                        if reply.get("result") not in ("removed", "absent"):
                            failures.append(profile)
                    except UnsafeSession:
                        raise
                    except ERRORS:
                        failures.append(profile)
                if failures:
                    raise RuntimeError(f"Check remaining test profiles: {failures}")
        except UnsafeSession:
            cls.started = False
            raise
        finally:
            super().tearDownClass()

    def test_02_launch_app(self):
        type(self).started = True
        phase_launch(self.device)
        self.device.navigate("tracking")
        self.complete_phase()

    def verify(self, reply):
        # The app returns all fields for reserved test IDs, but only IDs for
        # unrelated profiles. Compare counts too so duplicates cannot disappear.
        self.assertCountEqual(reply["profiles"], self.saved)
        self.assertCountEqual(reply["ids"], self.original + list(map(node_id, self.saved)))
        status = self.device.status()
        self.assertTrue(status["connected"], "Receiver disconnected during the profile check.")
        self.assertEqual(status["receiverID"].casefold(), self.receiver_id.casefold())
        log(f"Verified profile counts. Test profiles: {len(self.saved)}. Original IDs: {len(self.original)}.")

    def add(self, profile):
        # Even a timed-out save can have reached disk.
        log(f"Tracking: save {describe(profile)}.")
        self.pending.append(profile)
        reply = self.device.profile_request("add", profile)
        self.assertEqual(reply.get("result"), "saved", profile)
        self.saved.append(profile)
        self.verify(reply)
        self.complete_phase()

    def reject_duplicate(self, profile):
        # Change only the ID. The next step retries the same fields with a free ID.
        duplicate = DOG.split("/")[0] + "/" + profile.split("/", 1)[1]
        log(f"Try {describe(duplicate)} using the dog's existing ID.")
        reply = self.device.profile_request("add", duplicate)
        self.assertEqual(reply.get("result"), "duplicate", describe(duplicate))
        log("Duplicate rejected. Checking that the saved profiles did not change.")
        self.verify(reply)
        self.complete_phase()

    def remove(self, profile):
        log(f"Tracking: remove {describe(profile)}.")
        reply = self.device.profile_request("remove", profile)
        self.assertEqual(reply.get("result"), "removed", profile)
        self.saved.remove(profile)
        self.verify(reply)
        self.pending.remove(profile)
        self.complete_phase()

    def test_04_add_dog(self):
        self.device.navigate("tracking")
        log("Checking all three test IDs for conflicts before the first save.")
        initial = self.device.profile_request("list")
        type(self).original = initial["ids"]
        reserved = set(map(node_id, (DOG, PERSON, STATION)))
        self.assertTrue(reserved.isdisjoint(self.original), "A test ID is already configured.")
        self.verify(initial)
        self.add(DOG)

    def test_05_reject_duplicate_person(self):
        self.reject_duplicate(PERSON)

    def test_06_add_person(self):
        self.add(PERSON)

    def test_07_reject_duplicate_station(self):
        self.reject_duplicate(STATION)

    def test_08_add_station(self):
        self.add(STATION)

    def test_09_wait_ten_seconds(self):
        log("Wait 10 seconds with all three profiles saved.")
        time.sleep(10)
        self.verify(self.device.profile_request("list"))
        self.complete_phase()

    def test_10_remove_dog(self):
        self.remove(DOG)

    def test_11_remove_person(self):
        self.remove(PERSON)

    def test_12_remove_station(self):
        self.remove(STATION)

    def test_13_disconnect_receiver(self):
        self.disconnect_receiver()

    def test_14_close_app(self):
        self.close_app()
