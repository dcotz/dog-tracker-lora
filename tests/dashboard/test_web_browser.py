"""Exercise the actual dashboard, Leaflet and WebSocket in an isolated browser."""

import os
import time

from playwright.sync_api import expect

from dashboard_host import DashboardCase, NODE, PASSWORD, PROFILE, SETUP


class BrowserTests(DashboardCase):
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
