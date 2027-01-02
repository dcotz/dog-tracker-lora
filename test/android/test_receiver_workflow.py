import base64
import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import Mock, call, patch

from test.utilities.android import receiver as r
from test.utilities.android import run_receiver_workflow as w
from test.utilities.android.receiver import Tablet, decode, select_receiver, validate_devices, validate_status

from test.utilities.android.run_receiver_workflow import (
    load_parameters,
    receiver_matches,
    resolve_parameters,
)


class ReceiverMatchTests(unittest.TestCase):
    """Test receiver matching and private-config/CLI parameter handling."""

    def test_matches_receiver_name_without_case_sensitivity(self) -> None:
        """Match a receiver name regardless of capitalization."""
        self.assertTrue(receiver_matches({"receiverName": "Handheld"}, "handheld"))

    def test_matches_bluetooth_address_without_case_sensitivity(self) -> None:
        """Match a Bluetooth receiver ID regardless of capitalization."""
        self.assertTrue(receiver_matches({"receiverID": "02:00:00:00:AB:CD"}, "02:00:00:00:ab:cd"))

    def test_rejects_a_different_receiver(self) -> None:
        """Reject a connected receiver that does not match the requested one."""
        self.assertFalse(receiver_matches({"receiverName": "Handheld"}, "Other receiver"))

    def test_reads_parameters_and_accepts_cli_overrides(self) -> None:
        """Load parameters from JSON and prefer a CLI device override."""
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "setup-parameters.json"
            path.write_text(
                json.dumps({"unused_id": "phone", "android_id": "tablet", "receiver_id": "Example"}),
                encoding="utf-8",
            )
            parameters = load_parameters(path)

        self.assertEqual(
            resolve_parameters(parameters, "override-tablet", None),
            ("override-tablet", "Example"),
        )


class ProtocolTests(unittest.TestCase):
    def test_correlated_scan_and_status_only(self):
        def response(data):
            encoded = base64.b64encode(json.dumps(data).encode()).decode()
            return f'Broadcast completed: result=1, data="{encoded}"\n'
        data = {"requestID": "current", "scanID": "scan"}
        record = response(data)
        self.assertEqual(decode(record, "current", "scan"), data)
        for raw in ("", record * 2, response([]), response(dict(data, requestID="old")),
                    response(dict(data, scanID="other")), response(dict(data, error="failed"))):
            with self.assertRaises(RuntimeError):
                decode(raw, "current", "scan")

    def test_status_rejects_partial_or_stale_identity(self):
        good = dict(connected=True, pending=False, hiking=False, receiverName="Test",
                    receiverID="02:00:00:00:AB:CD")
        self.assertEqual(validate_status(good), good)
        for change in [dict(connected=False), dict(connected=1), dict(pending=True), dict(receiverID="00:AB:CD")]:
            with self.assertRaises(RuntimeError):
                validate_status(dict(good, **change))

    def test_duplicate_name_requires_full_identity(self):
        a = dict(name="Test", id="02:00:00:00:AA:AA")
        b = dict(name="Test", id="02:01:00:00:AA:AA")
        self.assertEqual(select_receiver([a, b], b["id"].lower()), b)
        for key in ["Test", "00:AA:AA", "Missing", ""]:
            with self.assertRaises(RuntimeError):
                select_receiver([a, b], key)
        for invalid in ([], [a, a], [None], [dict(a, id="00:AA:AA")]):
            with self.assertRaises(RuntimeError):
                validate_devices(invalid)

    def test_wrong_live_peer_rejected(self):
        t = Mock()
        t.safe.return_value = dict(connected=True, pending=False, receiverID="02:00:00:00:01:02")
        with self.assertRaisesRegex(RuntimeError, "different receiver"):
            Tablet.wait(t, 60, True, "02:01:00:00:01:02")

    def test_initial_sync_and_timeout(self):
        t = Mock()
        t.safe.side_effect = [dict(pending=True), dict(pending=False, connected=False)]
        with patch.object(r.time, "monotonic", return_value=10000), patch.object(r.time, "sleep"):
            self.assertFalse(r.Tablet.wait(t, 60)["connected"])
        with patch.object(r.time, "monotonic", side_effect=[10000, 10061]), self.assertRaises(TimeoutError):
            r.Tablet.wait(t, 60)

    def test_private_override(self):
        params = dict(android_id="tablet", receiver_id="shared", android_receiver_id="local")
        self.assertEqual(resolve_parameters(params, None, None), ("tablet", "local"))
        self.assertEqual(resolve_parameters(params, "other", "choice"), ("other", "choice"))
        with self.assertRaises(ValueError):
            resolve_parameters({}, None, None)


class UtilityLoggingTests(unittest.TestCase):
    def test_failed_utility_replays_child_output(self):
        result = Mock(returncode=1, stdout="launch detail\n", stderr="ADB error")
        stdout, stderr = io.StringIO(), io.StringIO()
        with (
            patch.object(r.subprocess, "run", return_value=result),
            redirect_stdout(stdout),
            redirect_stderr(stderr),
        ):
            with self.assertRaisesRegex(RuntimeError, "launch.py failed with exit 1"):
                r.utility("launch.py", "tablet")
        self.assertEqual(stdout.getvalue(), "launch detail\n")
        self.assertEqual(stderr.getvalue(), "ADB error\n")

    def test_successful_utility_keeps_child_output_quiet(self):
        result = Mock(returncode=0, stdout="success detail\n", stderr="")
        stdout, stderr = io.StringIO(), io.StringIO()
        with (
            patch.object(r.subprocess, "run", return_value=result),
            redirect_stdout(stdout),
            redirect_stderr(stderr),
        ):
            r.utility("launch.py", "tablet")
        self.assertEqual(stdout.getvalue(), "")
        self.assertEqual(stderr.getvalue(), "")

    def test_timed_out_utility_replays_partial_output(self):
        error = r.subprocess.TimeoutExpired(
            "launch.py", 40, output=b"partial output", stderr=b"partial error"
        )
        stdout, stderr = io.StringIO(), io.StringIO()
        with (
            patch.object(r.subprocess, "run", side_effect=error),
            redirect_stdout(stdout),
            redirect_stderr(stderr),
        ):
            with self.assertRaises(r.subprocess.TimeoutExpired):
                r.utility("launch.py", "tablet")
        self.assertEqual(stdout.getvalue(), "partial output\n")
        self.assertEqual(stderr.getvalue(), "partial error\n")


class WorkflowTests(unittest.TestCase):
    def test_workflow_both_branches(self):
        for connected in (True, False):
            t = Mock(serial="tablet")
            t.running.side_effect = [False, True, False]
            t.wait.return_value = dict(connected=connected)
            with patch.object(w, "utility") as run, patch.object(w.time, "sleep") as sleep, patch.object(w, "log"):
                w.workflow(t, "Test", 60)
                self.assertEqual(sleep.call_args_list, [call(1)] * 10)
                self.assertEqual(run.call_args_list, [
                    call("build_install.py", "tablet", "--no-launch", "--skip-if-current"),
                    call("launch.py", "tablet"), call("close.py", "tablet")])
                self.assertEqual(t.connect.call_count, int(not connected))
                self.assertEqual(t.disconnect.call_count, 2 if connected else 1)
                self.assertEqual(t.open.call_args_list, [call(), call("map")])

    def test_failed_disconnect_still_attempts_close(self):
        t = Mock()
        t.disconnect.side_effect = TimeoutError()
        with patch.object(w, "close") as close, patch.object(w, "log"):
            w.cleanup(t)
            close.assert_called_once_with(t)

    def test_active_hike_is_untouched(self):
        t = Mock()
        t.safe.side_effect = w.HikingActive()
        with patch.object(w, "utility") as run, patch.object(w, "log"), self.assertRaises(w.HikingActive):
            w.workflow(t, "Test", 60)
        self.assertEqual(run.call_count, 1)
        t.disconnect.assert_not_called()

    def test_timeout_cleanup_never_resends(self):
        t = Mock()
        t.wait.return_value = dict(connected=False)
        t.connect.side_effect = TimeoutError()
        with patch.object(w, "close") as close, patch.object(w, "utility"), patch.object(w, "log"), self.assertRaises(TimeoutError):
            w.workflow(t, "Test", 60)
        t.connect.assert_called_once()
        t.disconnect.assert_called_once_with(15)
        close.assert_called_once()


if __name__ == "__main__":
    unittest.main()
