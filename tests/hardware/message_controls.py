"""Fictional local H05 controls. No physical interfaces, accounts or application sessions."""
from datetime import datetime
import json
from pathlib import Path
import tempfile
from private_paths import work
import unittest
from unittest.mock import patch

from controls import CONFIG
import messages as m
from preflight import PASS, FAIL, BLOCKED, SKIP, probe

TOKEN = "TEST H05 " + "A"*24
T = 1800000000
PLAN = dict(case="b"*32, channel="Fiction", private_verified=True, expires=T+500,
            slots=dict(iphone=2, tablet=3, dashboard=1))
SENDER = m.digest(CONFIG["sarn_node"])


def capture(source):
    sender = m.digest(CONFIG[m.KEY[source]])
    return {role: (PASS, [("sent" if role == source else sender, T+2, True)]) for role in m.ROLES}


def signed_chat(log, spec, token):
    return m.iphone(m.mobile.xcproof.Observation("testChannel", log), spec, token)


def ios():
    return ("H05_CHAT_" + m.digest("#2 · Fiction") + "\nH05_ITEM_" + m.digest(TOKEN) +
            f"|{SENDER}|{T+2}")


def xml():
    date = datetime.fromtimestamp(T+2).strftime("%b %d, %Y, %I:%M:%S %p")
    nodes = [("Button", "‹  3 · Fiction"), ("TextView", "0 / 200 UTF-8 bytes • Group broadcast"),
             ("TextView", f"Label · {CONFIG['sarn_node']}&#10;{TOKEN}&#10;{date} • Radio RX")]
    return "<hierarchy>" + "".join(
        f'<node package="{m.h.ANDROID}" class="android.widget.{kind}" text="{text}"/>' for kind, text in nodes
    ) + "</hierarchy>"


def state():
    target = dict(transport="wifi", address=CONFIG["sarn_host"], port=4403)
    return dict(receiver=dict(target=target, node=CONFIG["sarn_node"], connected=True, switching=False,
                              status="Connected", generation="b"*24, channels={"1": "Fiction"}),
                messages=[dict(sent=True, slot=1, text=TOKEN, at=T+1)], now=T)


class MessageControls(unittest.TestCase):
    def test_all_sources_and_independent_receipts(self):
        for source in m.ROLES:
            data = capture(source)
            for role in m.ROLES:
                expected = "sent" if role == source else m.digest(CONFIG[m.KEY[source]])
                self.assertEqual(data[role][1][0][0], expected)
            result = m.score(source, CONFIG, data, T, T+60)
            self.assertEqual([r[0] for r in result.values()], [PASS]*3)
            remote = next(r for r in m.ROLES if r != source)
            data.pop(remote)
            result = m.score(source, CONFIG, data, T, T+60)
            self.assertEqual(result[source][0], PASS)
            self.assertEqual(result[remote][0], BLOCKED)

    def test_unconfirmed_source_cannot_prove_delivery(self):
        for items in [[], [("unknown", T+1, True)], [("sent", T-1, True)],
                      [("sent", T+31, True)], [("sent", T+2, True)]*2]:
            data = capture("tablet")
            data["tablet"] = PASS, items
            result = m.score("tablet", CONFIG, data, T, T+60)
            self.assertNotEqual(result["tablet"][0], PASS)
            self.assertEqual(result["iphone"][0], SKIP)
            self.assertEqual(result["dashboard"][0], SKIP)

    def test_duplicates_wrong_node_channel_time_and_direction(self):
        for item in [(SENDER, T+1, True), (SENDER, T+61, True), (SENDER, T+3, False),
                     ("sent", T+3, True), ("other", T+3, True), (SENDER, None, True),
                     (SENDER, float("nan"), True)]:
            data = capture("dashboard")
            data["iphone"] = PASS, [item]
            data["tablet"][1].append(data["tablet"][1][0])
            result = m.score("dashboard", CONFIG, data, T, T+60)
            self.assertNotEqual(result["iphone"][0], PASS)
            self.assertEqual(result["tablet"][0], FAIL)

    def test_production_bubble_formats_and_redaction(self):
        data = dict(iphone=(PASS, signed_chat(ios(), PLAN, TOKEN)), tablet=(PASS, m.tablet(xml(), PLAN, TOKEN)),
                    dashboard=(PASS, m.dashboard(state(), CONFIG, PLAN, TOKEN)[1]))
        result = m.score("dashboard", CONFIG, data, T, T+60)
        self.assertTrue(all(row[0] == PASS for row in result.values()))
        for secret in (TOKEN, SENDER, CONFIG["sarn_node"], PLAN["channel"]):
            self.assertNotIn(secret, json.dumps(result))

    def test_incomplete_or_ambiguous_ios(self):
        log = ios()
        for bad in ["", log.replace("H05_CHAT_", "other"),
                    log + "\n" + log, log.replace(m.digest("#2 · Fiction"), "bad")]:
            self.assertEqual(probe(lambda: signed_chat(bad, PLAN, TOKEN))[0], BLOCKED)
        self.assertFalse(signed_chat(log, PLAN, TOKEN+"X"))
        self.assertEqual(len(signed_chat(log+"\n"+log.splitlines()[1], PLAN, TOKEN)), 2)

    def test_android_unavailable_catchup_and_wrong_channel(self):
        raw = xml()
        for bad in [raw.replace("Fiction", "Elsewhere"), raw.replace("Group broadcast", "Offline"),
                    raw.replace(m.h.ANDROID, "other"), raw[:-4]]:
            self.assertEqual(probe(lambda: m.tablet(bad, PLAN, TOKEN))[0], BLOCKED)
        self.assertFalse(m.tablet(raw, PLAN, TOKEN+"X"))
        for label in ("Catch-up • Radio RX", "Phone import", "Sending…"):
            rows = m.tablet(raw.replace("Radio RX", label), PLAN, TOKEN)
            self.assertEqual(m.classify(rows, SENDER, T, T+60)[0], BLOCKED)

    def test_dashboard_connected_unique_slot_and_exact_token(self):
        for change in [dict(connected=False), dict(switching=True), dict(node=CONFIG["tiff_node"]),
                       dict(channels={"2":"Fiction"}), dict(channels={"1":"Fiction", "2":"Fiction"})]:
            page = state()
            page["receiver"].update(change)
            self.assertEqual(probe(lambda: m.dashboard(page, CONFIG, PLAN, TOKEN))[0], BLOCKED)
        self.assertFalse(m.dashboard(state(), CONFIG, PLAN, TOKEN+"X")[1])

    def test_operator_sequence_and_preflight_replay_guard(self):
        # All device/API calls are intercepted. No real challenge, terminal or reservation.
        empty = dict(state(), messages=[])
        for replay in (True, False):
            first = state() if replay else empty
            with patch("messages.h.read_state", side_effect=[first, empty, state()]), \
                    patch("messages.mobile.physical_test", side_effect=[
                        m.mobile.xcproof.Observation("testChannel", ios().splitlines()[0]),
                        m.mobile.xcproof.Observation("testChannel", ios())]), \
                    patch("messages.mobile.iphone", return_value=(PASS, "ready")), \
                    patch("messages.h.tablet_sync", return_value=(PASS, "ready")), \
                    patch("messages.h.foreground"), patch("messages.h.screen", side_effect=[xml().replace(TOKEN, "older"), xml()]), \
                    patch("messages.prompt"), patch("messages.reserve") as reserve, \
                    patch("messages.time.time", return_value=T), patch("messages.time.sleep"), \
                    patch("messages.secrets.token_hex", return_value="a"*24), patch("builtins.print") as show:
                status, result = probe(lambda: m.exercise(CONFIG, PLAN, "dashboard"))
                if replay:
                    self.assertEqual(status, BLOCKED)
                    reserve.assert_not_called()
                    show.assert_not_called()
                else:
                    self.assertEqual(status, PASS)
                    self.assertEqual([r[0] for r in result.values()], [PASS]*3)
                    reserve.assert_called_once()
                    show.assert_called_once()

    def test_private_plan_and_durable_one_shot(self):
        with tempfile.TemporaryDirectory(dir=work()) as folder, patch("messages.time.time", return_value=T), patch.object(m.h, "ROOT", Path(folder)/"fixture-repo"):
            path = Path(folder)/"plan.json"
            for change in [{}, dict(private_verified=False), dict(expires=T), dict(channel="LongFast"),
                           dict(slots={}), dict(unexpected="value")]:
                path.write_text(json.dumps(dict(PLAN, **change)))
                path.chmod(0o600)
                status = probe(lambda: (PASS, m.plan(path)))[0]
                self.assertEqual(status, BLOCKED if change else PASS)
            used = Path(folder)/"used"
            m.reserve(used, PLAN["case"], "tablet")
            self.assertEqual(probe(lambda: m.reserve(used, PLAN["case"], "tablet"))[0], BLOCKED)
            m.reserve(used, PLAN["case"], "iphone")


if __name__ == "__main__":
    unittest.main()
