"""H06/H07 fictional controls. No device, radio, service or process actions."""
import json
from unittest import TestCase, main
from unittest.mock import Mock, patch

from controls import CONFIG
import lifecycle as l
from observation_controls import state, packet, T
from preflight import PASS, BLOCKED, FAIL, SKIP, Missing


class Lifecycle(TestCase):
    def flow(self, case, loss=None, recovery=None, final=None, retained=None, supervised=True):
        old = (11, "a")
        new = (11 if case == "H06" else 12, "b")
        profile = l.Profile("private-marker", {"position": packet(1, 1)}, True)
        b = Mock(mobile=False, role="tiff")
        b.window.accepted = {("tiff","position"): packet(1, 1)}
        b.session.side_effect = [old, old, old, recovery or new, final or new]
        b.fresh.return_value = profile
        b.profile.return_value = retained or profile
        b.loss.side_effect = loss
        with patch("lifecycle.prompt") as ask, patch("lifecycle.time.time", return_value=T+2):
            stages = l.run_case(b, case, supervised)
        self.assertNotIn("private-marker", json.dumps(stages))
        self.assertNotIn("12.34", json.dumps(stages))
        if not supervised:
            ask.assert_not_called()
            b.loss.assert_not_called()
        return stages

    def test_distinct_case_sequences_and_missing_evidence(self):
        for case in ("H06", "H07"):
            stages = self.flow(case)
            self.assertEqual(l.verdict(stages), (PASS, 0))
            del stages["interruption"]
            self.assertEqual(l.verdict(stages), (BLOCKED, 2))
            self.assertEqual(self.flow(case, supervised=False)["interruption"][0], SKIP)

    def test_never_offline_and_error_still_check_restoration(self):
        for exc, result in [(l.Contradiction("still ready"),FAIL), (Missing("lost evidence"),BLOCKED),
                            (KeyboardInterrupt(), BLOCKED)]:
            stages = self.flow("H06", loss=exc)
            self.assertEqual(stages["interruption"][0], result)
            self.assertEqual(stages["restoration"][0], PASS)
            self.assertEqual(stages["fresh traffic"][0], SKIP)

    def test_failed_restore_wrong_process_and_additional_retry(self):
        for case, bad in [("H06",(11,"a")), ("H06",(12,"b")), ("H07",(11,"b")), ("H07",(12,"a"))]:
            self.assertEqual(self.flow(case, recovery=bad)["recovery"][0], FAIL)
        with patch("lifecycle.sys.stderr"):
            self.assertEqual(self.flow("H06", final=(11,"c"))["restoration"][0], FAIL)
            self.assertEqual(self.flow("H07", final=Missing("offline"))["restoration"][0], BLOCKED)

    def test_saved_clocks_cannot_be_refreshed_by_restart(self):
        for profile in [l.Profile("changed",{},True), l.Profile("private-marker",{},True),
                        l.Profile("private-marker",{"position":packet(1, 20)},True)]:
            self.assertEqual(self.flow("H07", retained=profile)["retention"][0], FAIL)
        new = l.Profile("private-marker",{"position":packet(2, 20)},True)
        self.assertEqual(self.flow("H07", retained=new)["retention"][0], BLOCKED)
        original = l.Profile("identity","date",False)
        with self.assertRaises(l.Contradiction):
            l.persisted(original, original, True)
        l.persisted(original, l.Profile("identity","date",True), True)

    def test_actual_state_requires_exact_peer_and_profile(self):
        b = l.Bench(CONFIG,"dashboard",10)
        s = state(0)
        with patch("lifecycle.h.read_state", return_value=s), patch("lifecycle.time.time", return_value=T), \
                patch("lifecycle.ownership"), patch("lifecycle.bench.listener",return_value=11):
            b.state()
            with self.assertRaises(l.Contradiction):
                b.loss("H06",11)
            s["receiver"]["node"] = CONFIG["berry_node"]
            with self.assertRaises(l.Contradiction):
                b.state()
            s["profiles"].clear()
            with self.assertRaises(l.Contradiction):
                b.profile(s)

    def test_listener_loss_alone_does_not_prove_restart(self):
        b = l.Bench(CONFIG, "dashboard", 10)
        with patch.object(b, "absent", return_value=True), patch("lifecycle.ownership") as ownership, \
                patch("lifecycle.subprocess.run") as ps:
            ps.return_value = Mock(returncode=0, stdout=b"11", stderr=b"")
            with self.assertRaises(l.Contradiction):
                b.loss("H07", 11)
            ownership.assert_not_called()
            ps.return_value = Mock(returncode=1, stdout=b"", stderr=b"")
            b.loss("H07", 11)
            ownership.assert_called_once_with(CONFIG, None)

    def test_blocked_baseline_never_requests_intervention(self):
        b = Mock(mobile=False)
        b.fresh.side_effect = Missing("no fresh packet")
        with patch("lifecycle.prompt") as ask:
            stages = l.run_case(b, "H07", True)
            self.assertEqual(stages["baseline"][0], BLOCKED)
            b.loss.assert_not_called()
            ask.assert_not_called()

    def test_single_radio_worker_required(self):
        cfg = dict(CONFIG, sarn_host="192.168.1.1")
        for owners, parent in [({2,3},"1"), ({2},"4"), (set(),"1"), ({2},"1")]:
            with patch("lifecycle.owners", side_effect=[{1},{1},owners]), \
                    patch("lifecycle.bench.command", side_effect=[parent,"multiprocessing.spawn"]):
                status, _ = l.checked(lambda: (PASS,l.ownership(cfg,1)))
                self.assertEqual(status, PASS if owners == {2} and parent == "1" else FAIL)

    def test_new_packet_after_recovery_only(self):
        b = l.Bench(CONFIG,"dashboard",10)
        b.window.seen.add(("tiff",9))
        for item in [packet(9, 4),packet(8, 1, fix=T-10),packet(7,4,fix=None),
                     packet(6,4,rx=T-2),packet(5,4)]:
            b.state = Mock(side_effect=[state(0,position=packet()),state(5,position=item)])
            b.profile = Mock(return_value="fresh")
            with patch("lifecycle.time.monotonic",side_effect=[0,0,0,5,5,10]), \
                    patch("lifecycle.time.time",side_effect=[T,T+5]), patch("lifecycle.time.sleep"):
                if item["id"] == 5:
                    self.assertEqual(b.fresh((1,"a"*24)), "fresh")
                else:
                    with self.assertRaises(Missing):
                        b.fresh((1,"a"*24))
                    b.profile.assert_not_called()

    def test_tablet_idle_and_disconnected(self):
        def node(text, kind):
            return f'<node package="{l.h.ANDROID}" class="android.widget.{kind}" text="{text}"/>'
        raw = ("<hierarchy>" + node("Start Hiking Mode","Button") + node("Handheld receiver","TextView")
               + node("Disconnected","TextView") + node("Scan for receivers","Button") + "</hierarchy>")
        self.assertFalse(l.tracking(raw, CONFIG["berry_node"]))
        with self.assertRaises(l.Contradiction):
            l.tracking(raw.replace("Start","Stop"), CONFIG["berry_node"])
        with self.assertRaises(Missing):
            l.tracking(raw.replace("Disconnected","Reconnecting"), CONFIG["berry_node"])

    def test_iphone_scope_and_receipt(self):
        stamp = str((T+10)*1000)
        peer = l.digest(stamp + CONFIG["tiff_node"])
        sender = l.digest(stamp + CONFIG["berry_node"])
        row = "|".join([stamp,peer,sender,"1s,3s,2s","-","a"*64,"b"*64,"current",stamp])
        w = Mock(start=T, max_age=60, accepted={("berry","position"): packet(4,7)})
        def parse(rows):
            return l.iphone_profile(rows, CONFIG,w,T,T+11,False)
        self.assertFalse(parse([row]).saved)
        with self.assertRaises(l.Contradiction):
            parse([row.replace(peer,sender)])
        for rows in [[], [row,row], [row.replace("current","saved")], [row.replace("3s","1min")]]:
            with self.assertRaises(Missing):
                parse(rows)


if __name__ == "__main__":
    main()
