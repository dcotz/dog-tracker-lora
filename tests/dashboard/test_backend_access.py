"""Local dashboard access contracts. All credentials and sessions are disposable."""

import json
import sqlite3
from unittest.mock import patch

from websockets.exceptions import ConnectionClosedError, InvalidStatus
from websockets.sync.client import connect

from dashboard_host import DashboardCase, NODE, PASSWORD, PROFILE, SETUP


class AccessTests(DashboardCase):
    def admin(self):
        client = self.client()
        response = client.post("/api/access", data=dict(current=SETUP, replacement=PASSWORD))
        self.assertEqual(response.status, 200)
        return client

    def test_incorrect_password_leaves_guest_locked(self):
        admin = self.admin()
        guest = self.client()
        self.assertEqual(guest.post("/api/access", data=dict(current="incorrect")).status, 403)
        self.assertFalse(guest.get("/api/access").json()["unlocked"])
        self.assertEqual(guest.put("/api/profile?create=true", data=PROFILE).status, 403)

        # Only authorised writers reach storage. Do not echo SQLite details.
        failure = sqlite3.OperationalError("private database detail")
        with patch.object(self.receiver.store, "save", side_effect=failure) as save:
            url = "/api/profile?create=true"
            self.assertEqual(guest.put(url, data=PROFILE).status, 403)
            save.assert_not_called()
            with self.assertLogs("backend.tracking_service.server", level="ERROR") as log:
                response = admin.put(url, data=PROFILE)
            self.assertEqual(response.status, 500)
            self.assertIn("Storage failure", response.json()["detail"])
            self.assertIn("OperationalError", log.output[0])
            self.assertNotIn("private database detail", response.text() + str(log.output))
            self.assertNotIn(NODE, guest.get("/api/state").json()["profiles"])

    def test_grant_expires_at_fifteen_minutes_even_if_used(self):
        # Advance only the access module's clock. Networking keeps real time and
        # the client still presents its cookie, so the server must enforce expiry.
        with patch("backend.tracking_service.access.time") as clock:
            clock.monotonic.return_value = 100
            client = self.admin()
            clock.monotonic.return_value = 999
            self.assertEqual(client.put("/api/profile?create=true", data=PROFILE).status, 200)
            clock.monotonic.return_value = 1000
            self.assertEqual(client.delete("/api/profile/" + NODE).status, 403)
            self.assertFalse(client.get("/api/access").json()["unlocked"])
            self.assertIn(NODE, client.get("/api/state").json()["profiles"])

    def test_restart_keeps_changed_password_but_invalidates_grant(self):
        admin = self.admin()
        changed = "updated-demo-password"
        response = admin.post("/api/access", data=dict(current=PASSWORD, replacement=changed))
        self.assertEqual(response.status, 200)
        cookies = admin.storage_state()
        self.assertTrue(any(c["name"] == "receiver_access" for c in cookies["cookies"]))
        self.stop()
        self.start_host()
        # Browser cookies follow the loopback host across ephemeral port changes.
        restored = self.client(storage_state=cookies)
        self.assertEqual(restored.get("/api/access").json(), dict(setup=False, unlocked=False))
        self.assertEqual(restored.put("/api/profile?create=true", data=PROFILE).status, 403)
        self.assertEqual(restored.post("/api/access", data=dict(current=changed)).status, 200)
        self.assertEqual(restored.put("/api/profile?create=true", data=PROFILE).status, 200)

    def test_guest_reads_but_cannot_change_or_transmit(self):
        guest = self.client()
        self.assertEqual(guest.get("/api/state").status, 200)
        for method, path, body in [
            ("PUT", "/profile?create=true", PROFILE),
            ("DELETE", "/profile/" + NODE, None),
            ("PUT", "/route-options", dict(limit=5, fade=True)),
            ("POST", "/routes/" + NODE + "/start", None),
            ("PUT", "/pin", dict(node=NODE, mode="gps")),
            ("PUT", "/map-label", dict(node=NODE, label="Demo")),
            ("PUT", "/receiver", dict(transport="wifi", address="localhost")),
            ("DELETE", "/receiver", None),
            ("GET", "/discover/usb", None),
            ("POST", "/messages", dict(slot=1, generation="old", text="Demo")),
        ]:
            with self.subTest(path=path, method=method):
                self.assertEqual(guest.fetch("/api" + path, method=method, data=body).status, 403)
        self.assertEqual(guest.get("/api/state").json()["profiles"], {})

    def test_password_change_revokes_other_grants_and_lock_revokes_current(self):
        first, second = self.client(), self.client()
        self.assertEqual(first.post("/api/access", data=dict(current=SETUP, replacement=PASSWORD)).status, 200)
        self.assertFalse(second.get("/api/access").json()["unlocked"])
        self.assertEqual(second.post("/api/access", data=dict(current=PASSWORD)).status, 200)
        self.assertEqual(first.post("/api/access", data=dict(current=PASSWORD,
                                                            replacement="replacement-demo")).status, 200)
        path = "/api/profile?create=true"
        self.assertEqual(second.put(path, data=PROFILE).status, 403)
        self.assertEqual(first.put(path, data=PROFILE, headers={"Origin": "http://example.invalid"}).status, 403)
        self.assertEqual(first.put(path, data=PROFILE).status, 200)
        self.assertEqual(first.put(path, data=PROFILE).status, 409)
        self.assertEqual(first.delete("/api/access").status, 200)
        self.assertEqual(first.delete("/api/profile/" + NODE).status, 403)
        self.assertEqual(second.get("/api/state").json()["profiles"][NODE], PROFILE)

    def test_websocket_origin_and_read_only_contract(self):
        url = "ws://" + self.host + "/live"
        with self.assertRaises(InvalidStatus) as rejected:
            with connect(url, origin="http://example.invalid", open_timeout=3):
                self.fail("Foreign origin accepted")
        self.assertEqual(rejected.exception.response.status_code, 403)
        with connect(url, origin=self.url, open_timeout=3, close_timeout=2) as ws:
            guest = self.client()

            def check_snapshot():
                live = json.loads(ws.recv(timeout=3))
                initial = guest.get("/api/state").json()
                # The two reads are stamped independently on the server.
                for snapshot in (live, initial):
                    self.assertIsInstance(snapshot.pop("now"), (int, float))
                self.assertEqual(live, initial)
                return live["profiles"]

            self.assertEqual(check_snapshot(), {})
            admin = self.admin()
            self.assertEqual(admin.put("/api/profile?create=true", data=PROFILE).status, 200)
            self.assertEqual(check_snapshot()[NODE]["name"], PROFILE["name"])
            self.assertEqual(guest.delete("/api/profile/" + NODE).status, 403)
            ws.send("unexpected command")
            with self.assertRaises(ConnectionClosedError) as closed:
                ws.recv(timeout=3)
            self.assertEqual(closed.exception.rcvd.code, 1008)


class TokenTests(DashboardCase):
    token = "demo-viewer"

    def test_wrong_view_token_never_grants_dashboard_access(self):
        client = self.client()
        self.assertEqual(client.post("/api/login", data="incorrect").status, 401)
        self.assertEqual(client.get("/api/state").status, 401)
        self.assertEqual(client.get("/api/access").status, 401)

    def test_view_token_is_separate_from_settings(self):
        guest = self.client()
        self.assertEqual(guest.get("/api/state").status, 401)
        with self.assertRaises(InvalidStatus):
            with connect("ws://" + self.host + "/live", origin=self.url, open_timeout=3):
                self.fail("Stream opened without a viewer grant")
        self.assertEqual(guest.post("/api/login", data=self.token).status, 204)
        self.assertEqual(guest.get("/api/state").status, 200)
        self.assertEqual(guest.put("/api/profile?create=true", data=PROFILE).status, 403)
