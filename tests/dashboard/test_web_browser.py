"""Exercise the actual dashboard, Leaflet and WebSocket in an isolated browser."""

import os
import time
from unittest.mock import patch

from playwright.sync_api import expect

from dashboard_host import DashboardCase, NODE, PASSWORD, PROFILE, SETUP


class BrowserCase(DashboardCase):
    def setUp(self):
        super().setUp()
        browser = self.playwright.chromium.launch(channel=os.getenv("DASHBOARD_BROWSER") or None)
        self.addCleanup(browser.close)
        self.page = browser.new_page()
        self.page.set_default_timeout(6000)
        self.errors = []
        self.page.on("pageerror", lambda error: self.errors.append(str(error)))
        # Render Leaflet locally without contacting imagery providers.
        self.page.route("**/*", lambda route: route.continue_()
                        if route.request.url.startswith(self.url + "/") else route.abort())
        # Observe real browser connections without exposing the feed as app state.
        self.page.add_init_script("""
            window.liveSockets = [];
            window.WebSocket = class extends WebSocket {
                constructor(...args) {
                    super(...args);
                    if (new URL(this.url).pathname === "/live") window.liveSockets.push(this);
                }
            };
        """)

    def unlock(self):
        self.page.locator("#settingsButton").click()
        self.page.locator("#current").fill(SETUP)
        self.page.locator("#next").fill(PASSWORD)
        self.page.locator("#authorize").click()
        expect(self.page.locator("#profile")).to_be_visible()

    def connected(self, count=1):
        expect(self.page.locator("#health")).to_have_text("Radio offline", timeout=10000)
        self.assertEqual(self.page.evaluate("liveSockets.length"), count)


class BrowserTests(BrowserCase):
    def setUp(self):
        super().setUp()
        self.page.goto(self.url)
        expect(self.page.locator("#link")).to_contain_text("No receiver configured")

    def test_mobile_registration_and_relock(self):
        page = self.page
        page.set_viewport_size(dict(width=390, height=844))
        page.locator("#settingsButton").click()
        expect(page.locator("#profile")).to_be_hidden()
        page.locator("#current").fill(SETUP)
        page.locator("#next").fill(PASSWORD)
        page.locator("#authorize").click()
        page.locator("#name").fill("Demo & Co")
        page.locator("#node").fill(NODE)
        page.locator("#profile button.primary").click()
        expect(page.locator("#registered")).to_contain_text("Demo & Co")
        page.locator("#lock").click()
        expect(page.locator("#profile")).to_be_hidden()
        page.get_by_role("button", name="Messages", exact=True).click()
        expect(page.locator("#readOnly")).to_be_visible()
        expect(page.locator("#compose")).to_be_hidden()
        page.get_by_role("button", name="Map", exact=True).click()
        expect(page.locator("#nearby")).to_contain_text("Demo & Co")
        self.assertEqual(self.errors, [])

    def test_guest_live_markers_distance_and_independent_battery_age(self):
        # A separate administrator session changes the data under an open guest page.
        admin = self.client()
        self.assertEqual(admin.post("/api/access", data=dict(current=SETUP, replacement=PASSWORD)).status, 200)
        other = "!20000002"
        for profile in (PROFILE, dict(PROFILE, node=other, name="Second", kind="Person")):
            self.assertEqual(admin.put("/api/profile?create=true", data=profile).status, 200)
        now = int(time.time())

        def position(node, number, lon, timestamp):
            sample = dict(latitude=0, longitude=lon, timestamp=timestamp)
            self.inject(dict(fromId=node, id=number, decoded=dict(portnum=3, position=sample)), now)

        position(NODE, 1, 1, now - 2)
        position(other, 2, 1.001, now - 1)
        page = self.page
        markers = page.locator("#canvas .leaflet-marker-icon")
        expect(markers).to_have_count(2)
        for name in ("Demo", "Second"):
            page.locator("#nearby button").filter(has_text=name).click()
        expect(page.locator("#distance")).to_contain_text("111 m")
        position(other, 3, 1.02, now)
        expect(page.locator("#distance")).to_contain_text("2.22 km")
        expect(markers).to_have_count(2)
        metrics = dict(time=now - 901, deviceMetrics=dict(batteryLevel=0))
        self.inject(dict(fromId=NODE, id=4, decoded=dict(portnum=67, telemetry=metrics)), now)
        page.get_by_role("button", name="Status", exact=True).click()
        demo = page.locator("#reports article").filter(has_text="Demo")
        expect(demo).to_contain_text("Battery · Stale")
        expect(demo).to_contain_text("Position · Recent report")
        expect(demo.get_by_role("img", name="Battery 0%", exact=True)).to_be_visible()
        expect(page.locator("#reports article")).to_have_count(2)
        self.assertEqual(self.errors, [])

    def test_interrupted_stream_reconnects_and_receives_new_updates(self):
        page = self.page
        admin = self.client()
        self.assertEqual(admin.post("/api/access", data=dict(current=SETUP, replacement=PASSWORD)).status, 200)
        self.assertEqual(admin.put("/api/profile?create=true", data=PROFILE).status, 200)
        nearby = page.locator("#nearby")
        expect(nearby).to_contain_text("Awaiting position")
        # Close only the live socket. Leave recovery to the production retry loop.
        page.evaluate("() => window.liveSockets[0].close()")
        expect(page.locator("#health")).to_contain_text("Server offline")
        expect(nearby).to_contain_text("Demo")
        expect(page.locator("#health")).to_have_text("Radio offline", timeout=10000)
        # Send after reconnect so the initial HTTP snapshot cannot satisfy this check.
        now = int(time.time())
        position = dict(latitude=0, longitude=1, timestamp=now)
        self.inject(dict(fromId=NODE, id=1, decoded=dict(portnum=3, position=position)), now)
        expect(nearby).to_contain_text("Recent report")
        self.assertEqual(page.evaluate("() => window.liveSockets.length"), 2)
        expect(page.locator("#canvas .leaflet-marker-icon")).to_have_count(1)
        self.assertEqual(self.errors, [])

    def test_stale_position_with_recent_rx(self):
        admin = self.client()
        self.assertEqual(admin.post("/api/access", data=dict(current=SETUP, replacement=PASSWORD)).status, 200)
        self.assertEqual(admin.put("/api/profile?create=true", data=PROFILE).status, 200)
        self.page.get_by_role("button", name="Status", exact=True).click()
        card = self.page.locator("#reports article").filter(has_text="Demo")
        now = int(time.time())

        def deliver(number, fix):
            sample = dict(latitude=0, longitude=1, timestamp=fix)
            packet = dict(fromId=NODE, id=number, rxTime=now - 10,
                          decoded=dict(portnum=3, position=sample))
            self.inject(packet, now)

        # A recently delivered, four-minute-old fix already exceeds the web limit.
        deliver(91, now - 240)
        expect(card).to_contain_text("Position · Stale")
        deliver(92, now - 12)
        expect(card).to_contain_text("Position · Recent report")
        self.assertEqual(self.errors, [])


class FeedTests(BrowserCase):
    def test_silent_socket_timeout(self):
        page = self.page
        # Drive the production watchdog at either side of the exact boundary.
        # Let the first real frame through, then suppress further delivery.
        page.add_init_script("""
            window.elapsed = 0;
            performance.now = () => window.elapsed;
            const schedule = window.setInterval;
            window.setInterval = (callback, ms, ...args) => {
                if (ms === 3000) { window.checkFeed = callback; return 0; }
                return schedule(callback, ms, ...args);
            };
        """)
        page.goto(self.url)
        self.connected()
        page.evaluate("""() => {
            liveSockets[0].onmessage = null;
            window.elapsed = 19999;
            checkFeed();
        }""")
        self.assertEqual(page.evaluate("liveSockets[0].readyState"), 1)
        page.evaluate("() => { window.elapsed = 20000; checkFeed(); }")
        expect(page.locator("#health")).to_contain_text("Server offline")
        self.assertNotEqual(page.evaluate("liveSockets[0].readyState"), 1)
        self.connected(2)
        admin = self.client()
        self.assertEqual(admin.post("/api/access", data=dict(current=SETUP, replacement=PASSWORD)).status, 200)
        self.assertEqual(admin.put("/api/profile?create=true", data=PROFILE).status, 200)
        expect(page.locator("#nearby")).to_contain_text("Demo")
        self.assertEqual(page.evaluate("liveSockets.length"), 2)

    def test_initial_state_unavailable(self):
        page = self.page
        requests = []
        page.on("request", lambda req: requests.append(req.url) if req.url.endswith("/api/state") else None)
        page.route("**/api/state", lambda route: route.abort(), times=1)
        with page.expect_event("requestfailed", predicate=lambda req: req.url.endswith("/api/state")):
            page.goto(self.url)
        self.assertEqual(page.evaluate("liveSockets.length"), 0)
        self.connected()
        self.assertEqual(len(requests), 2)
        expect(page.locator("#link")).to_contain_text("No receiver configured")

    def test_admin_expiry_relocks_view(self):
        page = self.page
        page.add_init_script("""
            const schedule = window.setInterval;
            window.setInterval = (callback, ms, ...args) => {
                if (ms === 10000) { window.refreshGrant = callback; return 0; }
                return schedule(callback, ms, ...args);
            };
        """)
        with patch("backend.tracking_service.access.time") as clock:
            clock.monotonic.return_value = 1000
            page.goto(self.url)
            self.connected()
            self.unlock()
            client = page.context.request
            url = self.url + "/api/profile?create=true"
            headers = {"Origin": self.url}
            self.assertEqual(client.put(url, data=PROFILE, headers=headers).status, 200)
            clock.monotonic.return_value = 1900
            page.evaluate("refreshGrant()")
            expect(page.locator("#profile")).to_be_hidden()
            expect(page.locator("#authorize")).to_have_text("Unlock")
            self.assertEqual(client.delete(self.url + "/api/profile/" + NODE, headers=headers).status, 403)
            self.assertIn(NODE, self.client().get("/api/state").json()["profiles"])
            self.connected()

    def test_unconfirmed_message_across_reconnect(self):
        self.attach_sender("current")
        page = self.page
        posts = []
        page.on("request", lambda req: posts.append(req.post_data) if
                req.method == "POST" and req.url.endswith("/api/messages") else None)
        page.goto(self.url)
        self.unlock()
        page.get_by_role("button", name="Messages", exact=True).click()
        page.locator("#channel").select_option("1")
        page.locator("#text").fill("Demo walk")
        # Exercise response handling before allowing a real request through.
        for code, body, expected in (
            (200, {"submitted": False}, "Transmission unconfirmed"),
            (403, {}, "Not sent"),
            (422, {"detail": []}, "Invalid input"),
        ):
            with self.subTest(code=code):
                page.route("**/api/messages", lambda route: route.fulfill(status=code, json=body), times=1)
                page.locator("#send").click()
                expect(page.locator("#result")).to_contain_text(expected)
                expect(page.locator("#text")).to_have_value("Demo walk")
                expect(page.locator("#history")).to_have_text("No messages this session.")
                self.send.assert_not_called()
        self.assertEqual(len(posts), 3)
        posts.clear()
        with page.expect_request("**/api/messages"):
            page.locator("#send").click()
        page.evaluate("liveSockets[0].close()")
        expect(page.locator("#health")).to_contain_text("Server offline")
        self.reply.set_exception(ConnectionError("Transmission unconfirmed"))
        expect(page.locator("#result")).to_contain_text("Transmission unconfirmed")
        expect(page.locator("#health")).to_have_text("Radio connected", timeout=10000)
        expect(page.locator("#history")).to_have_text("No messages this session.")
        self.assertEqual(page.evaluate("liveSockets.length"), 2)
        self.assertEqual(len(posts), 1)
        self.send.assert_called_once_with(1, "Demo walk")
        self.assertEqual(self.client().get("/api/state").json()["messages"], [])


class ViewerTests(BrowserCase):
    token = "demo-viewer"

    def test_viewer_login_controls_live_socket(self):
        page = self.page
        page.goto(self.url)
        login = page.locator("#login")
        expect(login).to_be_visible()
        endpoint = self.url + "/api/state"
        for token, expected in (("wrong", 401), (self.token, 204)):
            page.locator("#token").fill(token)
            with page.expect_response("**/api/login") as response:
                login.locator("button").click()
            self.assertEqual(response.value.status, expected)
            if expected == 401:
                expect(login).to_be_visible()
                self.assertEqual(page.context.request.get(endpoint).status, 401)
                self.assertEqual(page.evaluate("liveSockets.length"), 0)
        self.connected()
        self.assertEqual(page.context.request.get(endpoint).status, 200)
        self.assertEqual(page.evaluate("liveSockets[0].readyState"), 1)
