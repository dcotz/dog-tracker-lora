"""Nonphysical checks for armed flows. Never open devices, HTTP or a live process."""
import argparse
import unittest
from unittest.mock import Mock, patch
from contextlib import ExitStack
from pathlib import Path
import tempfile

import active
import handoff
import lifecycle as life
import messages
import suite
import toolkit
from controls import CONFIG
from message_controls import PLAN, T, TOKEN, state, ios, xml
from preflight import PASS, BLOCKED, FAIL, Missing, probe
from suite_controls import SHA, evidence
from observation_controls import packet


class Armed(unittest.TestCase):
    def setUp(self):
        token = active.enabled.set(True)
        self.addCleanup(active.enabled.reset, token)

    def test_saved_iphone_live_match_and_mismatch_are_final(self):
        for result in (PASS, FAIL):
            with patch("mobile.iphone", return_value=(result, "peer")), patch("active.phone_control") as action:
                self.assertEqual(active.saved_phone(CONFIG)[0], result)
                action.assert_not_called()

    def test_saved_iphone_control_uses_same_mapping_and_rechecks_identity(self):
        for result in (PASS, FAIL):
            with patch("mobile.iphone", side_effect=[Missing("offline"), (result, "peer")]) as verify, \
                    patch("mobile.physical_test") as run, patch("xcproof.payload", return_value="HIL_ACTION_resume"):
                self.assertEqual(active.saved_phone(CONFIG)[0], result)
                run.assert_called_once_with(CONFIG, "testBenchControl")
                self.assertEqual(verify.call_count, 2)

    def test_unconfirmed_iphone_resume_is_blocked(self):
        with patch("mobile.iphone", side_effect=Missing("offline")), patch("mobile.physical_test"), \
                patch("xcproof.payload", return_value="HIL_ACTION_launch"):
            self.assertEqual(probe(lambda: active.saved_phone(CONFIG))[0], BLOCKED)

    def test_explicit_scopes(self):
        with patch("sys.stderr"):
            for args in (["--automatic"], ["H05", "--automatic", "--signed-ios"],
                         ["H06", "--automatic", "--target", "dashboard"], ["H08", "--automatic"],
                         ["H07", "--target", "both", "--signed-ios"]):
                with self.assertRaises(SystemExit):
                    suite.options(args)
        args = suite.options(["--automatic", "--source", "dashboard", "--signed-ios",
                              "--plan", "fiction", "--target", "both", "--handoff"])
        self.assertTrue(args.auto_tabs)
        self.assertEqual(len(args.cases), 8)

    def test_concurrent_active_run_excluded(self):
        args = argparse.Namespace(automatic=True, cases=["H07"])
        with tempfile.TemporaryDirectory(dir=active.private_paths.work()) as root, \
                patch.object(active.private_paths, "work", return_value=Path(root)):
            with active.session(args, CONFIG):
                with self.assertRaises(BlockingIOError), active.session(args, CONFIG):
                    self.fail("overlapping active runs")
            with active.session(args, CONFIG):
                self.assertTrue(active.enabled.get())

    def test_one_exact_post_no_redirect_no_retry(self):
        client = Mock()
        grant = active.grant.set((client, "http://localhost", PLAN, "session"))
        self.addCleanup(active.grant.reset, grant)
        with patch("active.time.time", return_value=T):
            for spec, token in [(dict(PLAN, channel="Other"), TOKEN), (PLAN, "help")]:
                with self.assertRaises(Missing):
                    active.broadcast(spec, "session", token)
            client.request.assert_not_called()
            client.request.return_value = {"submitted": False}
            with self.assertRaises(Missing):
                active.broadcast(PLAN, "session", TOKEN)
            client.request.assert_called_once()
            client.request.assert_called_once_with("POST", "/api/messages",
                                                   dict(slot=1, generation="session", text=TOKEN))

    def test_no_prompt_or_login_during_setup(self):
        client = active.Dashboard(dict(host="127.0.0.1", port=8000), "http://127.0.0.1:8000")
        with patch("bench_server.listener"), patch("bench_server.verify"), patch("active.supplied_password") as secret, \
                patch.object(client, "request", return_value={"setup": True}) as request:
            with self.assertRaises(Missing):
                client.__enter__()
            secret.assert_not_called()
            request.assert_called_once_with("GET", "/api/access")

    def test_one_line_pipe_only(self):
        import os
        for data in (b"example\n", b"", b"a\nb"):
            r, w = os.pipe()
            with os.fdopen(w,"wb") as stream:
                stream.write(data)
            with os.fdopen(r) as stream, patch("sys.stdin",stream):
                if data.startswith(b"example"):
                    self.assertEqual(active.supplied_password(),"example")
                else:
                    with self.assertRaises(Missing):
                        active.supplied_password()

    def test_wrong_generation_is_not_sent(self):
        client = Mock()
        grant = active.grant.set((client, "http://localhost", PLAN, "approved"))
        self.addCleanup(active.grant.reset, grant)
        with patch("active.time.time", return_value=T), self.assertRaises(Missing):
            active.broadcast(PLAN, "replaced", TOKEN)
        client.request.assert_not_called()

    def test_no_retry_after_wrong_peer(self):
        import mobile
        with patch.object(life.h, "foreground"), patch.object(life.h, "screen", return_value="fixture"), \
                patch.object(life.h, "tablet_screen", return_value=(FAIL, "changed")), patch.object(life.h, "run") as call:
            self.assertEqual(mobile.retry(CONFIG)[0], FAIL)
            call.assert_not_called()

    def test_never_stop_a_replaced_or_unverified_mobile(self):
        b = Mock(target="tablet", config=CONFIG)
        with patch.object(life, "app_pid", return_value=42), patch.object(life.h, "run") as adb:
            with self.assertRaises(Missing):
                active.interrupt(b, "H07", 41)
            b.connected.return_value = False
            with self.assertRaises(Missing):
                active.interrupt(b, "H07", 42)
            adb.assert_not_called()

    def test_stale_grant(self):
        client = Mock()
        grant = active.grant.set((client, "http://localhost", PLAN, "session"))
        self.addCleanup(active.grant.reset, grant)
        with patch("active.time.time", return_value=PLAN["expires"]), self.assertRaises(Missing):
            active.broadcast(PLAN, "session", TOKEN)
        client.request.assert_not_called()

    def test_one_shot_message_delivery(self):
        grant = active.grant.set((Mock(), "http://localhost", PLAN, "session"))
        self.addCleanup(active.grant.reset, grant)
        empty = dict(state(), messages=[])
        for outcome in ("pass", "unknown", "changed"):
            third = empty if outcome != "changed" else state()
            with ExitStack() as stack:
                def fake(name, **kwargs):
                    return stack.enter_context(patch(name, **kwargs))
                fake("messages.prompt", side_effect=AssertionError)
                fake("messages.h.read_state", side_effect=[empty, empty, third, state()])
                fake("active.chat")
                fake("navigation.select")
                fake("messages.mobile.physical_test", side_effect=[
                    messages.mobile.xcproof.Observation("testChannel", ios().splitlines()[0]),
                    messages.mobile.xcproof.Observation("testChannel", ios())])
                fake("messages.h.foreground")
                fake("messages.h.screen", side_effect=[xml().replace(TOKEN, "old"), xml()])
                fake("messages.mobile.iphone", return_value=(PASS, "ready"))
                fake("messages.h.tablet_sync", return_value=(PASS, "ready"))
                fake("messages.time.time", return_value=T)
                fake("messages.time.sleep")
                fake("messages.secrets.token_hex", return_value="a"*24)
                reserve = fake("messages.reserve")
                send = fake("active.broadcast", side_effect=TimeoutError if outcome == "unknown" else None)
                status, result = probe(lambda: messages.exercise(CONFIG, PLAN, "dashboard"))
                self.assertEqual(status, PASS if outcome == "pass" else BLOCKED)
                self.assertEqual(send.call_count, int(outcome != "changed"))
                reserve.assert_called_once()
                if outcome == "pass":
                    self.assertEqual([x[0] for x in result.values()], [PASS]*3)

    def test_both_targets_required_and_first_failure_stops(self):
        for blocked in (True, False):
            def run(args, collect):
                target = args[args.index("--target")+1]
                rows = evidence("H07", argparse.Namespace(target=target))
                if blocked:
                    rows[0]["status"] = BLOCKED
                return collect("H07", rows, BLOCKED if blocked else PASS, 2 if blocked else 0)
            with patch.object(life, "main", side_effect=run) as invoke, patch.object(life.h, "checkout", return_value=(PASS, SHA)):
                result = suite.paired("H07", [], lambda name, rows, status, code: (status, code))
                self.assertEqual(result, (BLOCKED, 2) if blocked else (PASS, 0))
                self.assertEqual(invoke.call_count, 1 if blocked else 2)

    def test_lifecycle_actions_and_interrupted_restore(self):
        for case in ("H06", "H07"):
            for interrupted in (True, False):
                b = Mock(mobile=True, target="tablet", role="tiff")
                old = (11, None)
                new = (11 if case == "H06" else 12, None)
                b.session.side_effect = [old, old, old, new, new]
                b.window.accepted = {("tiff","position"): packet(1, 1)}
                b.profile.return_value = b.fresh.return_value = life.Profile("tag", "clock", True)
                with patch("active.tracking"), patch("active.recover") as recover, \
                        patch("active.interrupt", side_effect=KeyboardInterrupt if interrupted else None), \
                        patch("lifecycle.prompt", side_effect=AssertionError), patch("lifecycle.time.time", return_value=b.window.accepted["tiff","position"]["fix"]+1):
                    stages = life.run_case(b, case, True)
                recover.assert_called_once()
                self.assertEqual(stages["restoration"][0], PASS)
                self.assertEqual(life.verdict(stages)[0], BLOCKED if interrupted else PASS)

    def test_changed_process_no_stop(self):
        b = Mock(original=82)
        with patch.object(handoff.bench, "listener", return_value=82), \
                patch.object(handoff.bench, "process", return_value={"start":"new"}), \
                patch("handoff.os.kill") as stop:
            with self.assertRaises(life.Contradiction):
                handoff.release(b, {"start":"old"})
            stop.assert_not_called()

    def test_never_open_a_second_receiver(self):
        b = Mock()
        b.absent.return_value = True
        with patch.object(life, "ownership", side_effect=life.Contradiction("busy")), \
                patch.object(handoff.subprocess, "Popen") as start:
            with self.assertRaises(life.Contradiction):
                handoff.resume(b)
            start.assert_not_called()

    def test_csv_interrupt_restores_without_prompt(self):
        b = Mock()
        b.session.return_value = (12, 1)
        b.absent.return_value = True
        rows = {}
        with patch.object(toolkit, "binding", return_value=("local",)), patch.object(toolkit, "socket_check"), patch.object(life.bench, "listener", return_value=12), \
                patch.object(life, "prompt", side_effect=AssertionError), patch.object(life, "ownership"), \
                patch.object(handoff, "prepare"), patch.object(handoff, "release"), \
                patch.object(handoff, "resume") as resume, patch.object(toolkit, "bounded", side_effect=KeyboardInterrupt), \
                patch.dict("sys.modules", {"meshtastic": Mock(), "meshtastic.tcp_interface": Mock()}):
            with self.assertRaises(KeyboardInterrupt):
                toolkit.execute(b, True, rows)
            resume.assert_called_once()
            self.assertEqual(rows["restoration"][0], PASS)


if __name__ == "__main__":
    unittest.main()
