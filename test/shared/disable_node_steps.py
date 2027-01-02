"""Verify every configured profile against the markers drawn by the app."""
import time

from test.shared.receiver_workflow_steps import SharedReceiverSteps
from test.utilities.shared.mobile_device import UnsafeSession
from test.utilities.shared.receiver import ERRORS, log


class DisableNodeSteps(SharedReceiverSteps):
    phase_methods = (
        *SharedReceiverSteps.phase_methods,
        "test_05_disable_nodes",
        "test_06_disconnect_receiver",
        "test_07_close_app",
    )

    def check_map(self, configured=None, expected=None):
        """Wait for rendered markers while keeping the configured profile IDs fixed.

        On the first visit every configured node must have a marker. Later
        visits can legitimately have no markers while all profiles still exist.
        """
        deadline = time.monotonic() + 10
        while True:
            snapshot = self.device.map_nodes()
            # Validate before converting to sets, which would hide duplicate IDs.
            for key in ("configured", "markers"):
                ids = snapshot.get(key)
                if (not isinstance(ids, list) or any(type(i) is not int for i in ids)
                        or len(set(ids)) != len(ids)):
                    self.fail(f"Invalid {key} in Map response: {ids!r}")
            nodes = set(snapshot["configured"])
            self.assertTrue(nodes, "Configure at least one node before running this test.")
            if configured is None:
                configured = nodes
                expected = nodes
            self.assertEqual(nodes, configured, "Configured nodes changed during the test.")
            actual = set(snapshot["markers"])
            if actual == expected:
                break
            # Native rendering may lag behind the saved switch value.
            if time.monotonic() >= deadline:
                self.assertEqual(actual, expected, "Unexpected node markers on Map.")
            time.sleep(0.5)
        status = self.device.status()
        self.assertTrue(status["connected"], "Receiver disconnected during the Map check.")
        self.assertEqual(status["receiverID"].casefold(), self.receiver_id.casefold())
        markers = ", ".join(f"!{node:08x}" for node in sorted(actual)) or "none"
        log(f"Map shows {len(actual)}/{len(nodes)} configured nodes. Visible IDs: {markers}.")
        return nodes

    def test_05_disable_nodes(self):
        try:
            self.disable_and_restore()
        except UnsafeSession:
            # Leave an active hike alone, including during class teardown.
            type(self).started = False
            raise
        self.complete_phase()

    def disable_and_restore(self):
        log("Checking that every configured node has a marker before changing visibility.")
        nodes = self.check_map()
        remaining = nodes.copy()
        changed = []
        try:
            for node in sorted(nodes):
                self.device.navigate("status")
                log(f"Status: turn off Show on Map for !{node:08x}.")
                # A lost acknowledgement can still mean the setting was saved.
                changed.append(node)
                self.device.set_node_visible(node, False)
                remaining.remove(node)
                self.device.navigate("map")
                log(f"Expect {len(remaining)} markers after hiding !{node:08x}.")
                self.check_map(nodes, remaining)
        except UnsafeSession:
            log("Session unsafe. Stopping visibility changes and leaving the app open.")
            changed.clear()
            raise
        finally:
            if changed:
                self.restore_nodes(changed)
        self.device.navigate("map")
        log("Checking that all original markers have returned.")
        self.check_map(nodes, nodes)

    def restore_nodes(self, changed):
        # Try every changed node even if an earlier restoration fails.
        log(f"Restoring Show on Map for {len(changed)} nodes.")
        failed = []
        for node in changed:
            try:
                self.device.navigate("status")
                self.device.set_node_visible(node, True)
                log(f"Status confirmed Show on Map for !{node:08x}.")
            except UnsafeSession:
                raise
            except ERRORS as error:
                failed.append((node, str(error)))
        self.assertFalse(failed, f"Could not restore Show on Map: {failed}")

    def test_06_disconnect_receiver(self):
        self.disconnect_receiver()

    def test_07_close_app(self):
        self.close_app()
