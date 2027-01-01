"""Offline contract checks. No device discovery, USB operations or real sleeps."""
import unittest
from unittest.mock import Mock, call, create_autospec, patch

from test.utilities.shared import receiver as scenario
from test.utilities.ios.run_receiver_workflow import IOSDevice
from test.utilities.android.run_receiver_workflow import AndroidDevice


class ScenarioTests(unittest.TestCase):
    def execute(self, device):
        clock = Mock()
        scenario.workflow(device, "example", 30, report=Mock(), sleep=clock)
        return clock

    def test_same_sequence_for_both_adapters_and_both_initial_states(self):
        for adapter in (IOSDevice, AndroidDevice):
            for initial in (True, False):
                with self.subTest(adapter=adapter.__name__, connected=initial):
                    device = create_autospec(adapter, instance=True, spec_set=True)
                    device.connected.return_value = initial
                    clock = self.execute(device)
                    self.assertEqual(device.method_calls, [
                        call.build_install(no_launch=True, skip_if_current=True),
                        call.launch(), call.connected(30),
                        call.disconnect(30) if initial else call.connect("example", 30),
                        call.navigate("map"), call.disconnect(30), call.close(),
                    ])
                    self.assertEqual(clock.call_args_list, [call(1)] * 10)

    def test_timeout_preserved_when_both_cleanup_actions_fail(self):
        device = create_autospec(scenario.MobileDevice, instance=True)
        device.connected.return_value = False
        device.connect.side_effect = TimeoutError("sync")
        device.disconnect.side_effect = RuntimeError("disconnect")
        device.close.side_effect = RuntimeError("close")
        with self.assertRaisesRegex(TimeoutError, "sync"):
            self.execute(device)
        device.connect.assert_called_once()
        device.navigate.assert_not_called()
        self.assertEqual(device.method_calls[-2:], [call.disconnect(15), call.close()])

    def test_malformed_state_never_connects(self):
        device = Mock()
        device.connected.return_value = 1
        with self.assertRaisesRegex(RuntimeError, "Invalid connection"):
            self.execute(device)
        device.connect.assert_not_called()
        device.close.assert_called_once()

    def test_hiking_protection_survives_cleanup(self):
        device = Mock()
        device.disconnect.side_effect = scenario.UnsafeSession()
        scenario.cleanup(device, Mock())
        device.close.assert_not_called()

    def test_failed_install_or_launch_never_opens_a_receiver(self):
        for name in ("build_install", "launch"):
            device = Mock()
            getattr(device, name).side_effect = RuntimeError("startup")
            with self.assertRaisesRegex(RuntimeError, "startup"):
                self.execute(device)
            device.disconnect.assert_not_called()
            device.connect.assert_not_called()

    def test_failed_final_verification_does_not_pass(self):
        for name in ("disconnect", "close"):
            device = Mock()
            device.connected.return_value = False
            getattr(device, name).side_effect = [RuntimeError("unconfirmed"), None]
            with self.assertRaisesRegex(RuntimeError, "unconfirmed"):
                self.execute(device)
            device.connect.assert_called_once()

    def test_ios_rejects_wrong_live_receiver(self):
        phone = object.__new__(IOSDevice)
        phone.status = Mock(return_value={"connected": True, "receiverName": "Other"})
        with self.assertRaisesRegex(RuntimeError, "different receiver"):
            phone.wait(True, 5, "example")

    def test_ios_timeout_omits_native_diagnostics(self):
        phone = object.__new__(IOSDevice)
        phone.identifier = "example"
        with patch("test.utilities.ios.run_receiver_workflow.request_connection_status",
                   side_effect=TimeoutError("private device detail")), self.assertRaises(TimeoutError) as failure:
            phone.status()
        self.assertNotIn("private", str(failure.exception))

    def test_platform_settings_and_overrides(self):
        config = dict(iphone_id="phone", android_id="tablet", android_receiver_id="second",
                      receiver_id="first")
        self.assertEqual(scenario.resolve("ios", config, None, None), ("phone", "first"))
        self.assertEqual(scenario.resolve("android", config, None, None), ("tablet", "second"))
        self.assertEqual(scenario.resolve("ios", config, "a", "b"), ("a", "b"))

    def test_both_stops_before_second_device_on_failure(self):
        with patch("sys.argv", ["run", "--platform", "both"]), \
                patch.object(scenario, "resolve", return_value=("device", "example")), \
                patch.object(scenario, "load_parameters", return_value={}), \
                patch("test.utilities.ios.run_receiver_workflow.IOSDevice"), \
                patch("test.utilities.android.run_receiver_workflow.Tablet") as tablet, \
                patch.object(scenario, "workflow", side_effect=TimeoutError()), patch.object(scenario, "log"):
            self.assertEqual(scenario.main(), 1)
            tablet.assert_not_called()
