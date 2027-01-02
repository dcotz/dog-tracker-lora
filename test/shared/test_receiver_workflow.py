"""Offline contract checks. No device discovery, USB operations or real sleeps."""
import unittest
from unittest.mock import Mock, call, create_autospec, patch

from test.utilities.shared import receiver as scenario
from test.utilities.ios.device import IOSDevice
from test.utilities.android.device import AndroidDevice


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
        with patch("test.utilities.ios.device.IOSDevice.response",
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
                patch("test.utilities.ios.device.IOSDevice"), \
                patch("test.utilities.android.device.AndroidDevice") as tablet, \
                patch.object(scenario, "workflow", side_effect=TimeoutError()), patch.object(scenario, "log"):
            self.assertEqual(scenario.main(), 1)
            tablet.assert_not_called()


class NativeDeviceTests(unittest.TestCase):
    """Check the device methods without launching an interpreter or a real device."""

    def test_ios_launch_navigation_and_close_use_native_commands(self):
        phone = object.__new__(IOSDevice)
        phone.identifier = "example"
        with patch("test.utilities.ios.device.app_process_id", side_effect=[123, None]), \
                patch("test.utilities.ios.device.run") as run:
            phone.launch()
            phone.navigate("map")
            phone.close()
        commands = [entry.args[0] for entry in run.call_args_list]
        self.assertEqual([cmd[:2] for cmd in commands], [["xcrun", "devicectl"]] * 3)
        self.assertIn("dogtracking://tab/map", commands[1])
        self.assertEqual(commands[2][-2:], ["--pid", "123"])

    def test_ios_response_ignores_stale_request(self):
        import json
        from pathlib import Path

        phone = object.__new__(IOSDevice)
        phone.identifier = "example"
        phone.launch = Mock()
        replies = iter(["old", "new"])

        def copy(command, **kwargs):
            path = Path(command[command.index("--destination") + 1])
            path.write_text(json.dumps({"requestID": next(replies), "connected": False}))
            return Mock(returncode=0)

        with patch("test.utilities.ios.device.uuid.uuid4", return_value="new"), \
                patch("test.utilities.ios.device.subprocess.run", side_effect=copy), \
                patch("test.utilities.ios.device.time.sleep"):
            self.assertEqual(phone.status()["requestID"], "new")
        phone.launch.assert_called_once_with("dogtracking://connection-status?request=new")

    def test_android_launch_navigation_and_close_use_adb(self):
        tablet = object.__new__(AndroidDevice)
        tablet.serial, tablet.adb = "example", "adb"
        tablet.command = Mock(return_value="package:example")
        tablet.foreground, tablet.safe = Mock(), Mock()
        tablet.running = Mock(side_effect=[True, False])
        with patch("test.utilities.android.device.run_adb") as run, \
                patch("test.utilities.android.device.time.sleep"):
            tablet.launch()
            tablet.navigate("tracking")
            tablet.close()
        commands = [entry.args[1] for entry in run.call_args_list]
        self.assertEqual([cmd[:3] for cmd in commands], [["adb", "-s", "example"]] * 3)
        self.assertEqual(commands[1][-3:], ["--es", "tab", "tracking"])
        self.assertIn("force-stop", commands[2])
        tablet.safe.assert_called_once()

    def test_device_selection_never_substitutes_another_device(self):
        from test.utilities.shared.mobile_device import select_device

        devices = ["first", "second"]
        self.assertEqual(select_device(devices, "second", str, str), "second")
        self.assertEqual(select_device(["only"], None, str, str), "only")
        with self.assertRaises(ValueError):
            select_device(["other"], "missing", str, str)
        with patch("sys.stdin.isatty", return_value=False), self.assertRaises(ValueError):
            select_device(devices, None, str, str)
