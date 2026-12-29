"""Local dashboard access contracts. All credentials and sessions are disposable."""

import json

from websockets.exceptions import ConnectionClosedError, InvalidStatus
from websockets.sync.client import connect

from dashboard_host import DashboardCase, NODE, PASSWORD, PROFILE, SETUP


class AccessTests(DashboardCase):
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
            self.assertEqual(json.loads(ws.recv(timeout=3))["profiles"], {})
            ws.send("unexpected command")
            with self.assertRaises(ConnectionClosedError) as closed:
                ws.recv(timeout=3)
            self.assertEqual(closed.exception.rcvd.code, 1008)


class TokenTests(DashboardCase):
    token = "demo-viewer"

    def test_view_token_is_separate_from_settings(self):
        guest = self.client()
        self.assertEqual(guest.get("/api/state").status, 401)
        with self.assertRaises(InvalidStatus):
            with connect("ws://" + self.host + "/live", origin=self.url, open_timeout=3):
                self.fail("Stream opened without a viewer grant")
        self.assertEqual(guest.post("/api/login", data=self.token).status, 204)
        self.assertEqual(guest.get("/api/state").status, 200)
        self.assertEqual(guest.put("/api/profile?create=true", data=PROFILE).status, 403)
