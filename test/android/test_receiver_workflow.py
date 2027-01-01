"""Offline regression controls. No adb, physical radio or Gradle required."""
import unittest
from unittest.mock import Mock, call, patch
from xml.etree.ElementTree import Element

from test.utilities.android import receiver as r
from test.utilities.android import run_receiver_workflow as w


def view(*labels):
    return r.Tracking([Element("node", text=text, **{"class": "android.widget." + (
        "Button" if text in ("Disconnect", "Cancel", "Scan for receivers") else "TextView")})
        for text in ("Handheld receiver", *labels)])


class ReceiverTests(unittest.TestCase):
    def test_device_and_receiver_precedence(self):
        params = dict(android_id="tablet", receiver_id="common")
        self.assertEqual(w.resolve_parameters(params, None, None), ("tablet", "common"))
        params["android_receiver_id"] = "other"
        self.assertEqual(w.resolve_parameters(params, None, None), ("tablet", "other"))
        self.assertEqual(w.resolve_parameters(params, "a", "b"), ("a", "b"))
        with self.assertRaises(ValueError):
            w.resolve_parameters({}, None, None)

    def test_distinguish_ready_pending_and_offline(self):
        self.assertEqual(view("Example · !12345678\n2.7", "Disconnect").state(),
                         ("Example", "!12345678"))
        self.assertEqual(view("Cancel").state(), "pending")
        self.assertIsNone(view("Scan for receivers").state())

    def test_saved_profile_cannot_prove_live_connection(self):
        with self.assertRaises(RuntimeError):
            view("Disconnect", "My dogs", "Example · !12345678").state()
        with self.assertRaises(RuntimeError):
            r.nodes("<hierarchy>")

    def test_unique_selector_and_duplicate_rejection(self):
        first = "Example_1234 · AA:12:34"
        choices = [first, "Example_5678 · BB:56:78"]
        self.assertEqual(r.choose([first], "example"), first)
        self.assertEqual(r.choose(choices, "aa:12:34"), first)
        for key in ("Example", "Missing", ""):
            with self.assertRaises((RuntimeError, ValueError)):
                r.choose(choices, key)

    def test_wrong_live_peer_rejected(self):
        tablet = Mock()
        tablet.tracking.return_value.choices = ["Example_1234 · AA:12:34"]
        tablet.tracking.return_value.buttons = {}
        tablet.tracking.return_value.state.return_value = None
        tablet.wait.return_value = ("Example", "!11115678")
        with patch.object(r.time, "sleep"), self.assertRaisesRegex(RuntimeError, "does not match"):
            r.Tablet.connect(tablet, "Example", 60)

    def execute(self, tablet):
        with patch.object(w, "install"), patch.object(w, "utility") as utility, \
                patch.object(w.time, "sleep") as sleep, patch.object(w, "log"):
            w.workflow(tablet, "Example", 60)
            self.assertEqual(sleep.call_args_list, [call(1)] * 10)
            self.assertEqual(utility.call_args_list, [call("launch.py", "test"), call("close.py", "test")])

    def test_workflow_both_branches(self):
        for connected in (True, False):
            with self.subTest(connected=connected):
                tablet = Mock(serial="test")
                tablet.running.return_value = False
                tablet.tracking.return_value = (view("A · !11111111", "Disconnect") if connected
                                                else view("Scan for receivers"))
                self.execute(tablet)
                self.assertEqual(tablet.connect.call_count, int(not connected))
                self.assertEqual(tablet.disconnect.call_count, 2 if connected else 1)
                self.assertEqual(tablet.open.call_args_list, [call(), call("map"), call()])

    def test_timeout_cleans_up_without_retry_or_false_success(self):
        tablet = Mock(serial="test")
        tablet.tracking.return_value = view("Scan for receivers")
        tablet.connect.side_effect = TimeoutError()
        tablet.running.return_value = False
        with self.assertRaises(TimeoutError):
            self.execute(tablet)
        tablet.connect.assert_called_once()
        tablet.disconnect.assert_called_once()
        tablet.running.assert_called_once()

    def test_initial_sync_uses_relative_timeout_and_accepts_either_settled_state(self):
        for result in (view("A · !11111111", "Disconnect"), view("Scan for receivers")):
            tablet = Mock()
            tablet.tracking.side_effect = [view("Cancel"), result]
            with patch.object(r.time, "monotonic", return_value=10000), patch.object(r.time, "sleep"):
                self.assertEqual(r.Tablet.settled(tablet, 60), result.state())

    def test_slow_initial_sync_times_out(self):
        tablet = Mock()
        tablet.tracking.return_value = view("Cancel")
        with patch.object(r.time, "monotonic", side_effect=[10000, 10001, 10061]), \
                patch.object(r.time, "sleep"), self.assertRaises(TimeoutError):
            r.Tablet.settled(tablet, 60)

    def test_no_build_for_matching_version_and_install_for_mismatch(self):
        tablet = Mock(serial="test", adb="adb")
        with patch.object(w.build, "ANDROID_DIR") as directory, \
                patch.object(w.build, "gradle_environment", return_value={}), \
                patch.object(w.subprocess, "run") as run, patch.object(w, "log"):
            directory.__truediv__.return_value.read_text.return_value = "versionCode 6\nversionName '0.1.5'"
            tablet.command.return_value = "versionCode=6 minSdk=27\nversionName=0.1.5"
            w.install(tablet)
            run.assert_not_called()
            tablet.command.return_value = "versionCode=5 minSdk=27\nversionName=0.1.5"
            w.install(tablet)
            self.assertEqual(run.call_count, 2)
            self.assertEqual(run.call_args.args[0][:5], ["adb", "-s", "test", "install", "-r"])
