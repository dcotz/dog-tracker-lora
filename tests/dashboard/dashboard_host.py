"""Serve the production app on an ephemeral loopback socket with a disposable database."""

import asyncio
from concurrent.futures import Future
from pathlib import Path
import socket
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from unittest.mock import Mock
from unittest.mock import patch

from playwright.sync_api import sync_playwright
import uvicorn

from backend.tracking_service import server

NODE = "!20000001"
PROFILE = dict(node=NODE, name="Demo", kind="Dog", color="#228844")
SETUP = "synthetic-setup"
PASSWORD = "synthetic-password"


class DashboardCase(unittest.TestCase):
    token = ""

    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "test.sqlite"
        self.addCleanup(self.stop)
        self.start_host()
        self.playwright = sync_playwright().start()
        self.addCleanup(self.playwright.stop)

    def start_host(self):
        """Start a new app instance, retaining only this test's SQLite file."""
        self.sock = socket.socket()
        self.sock.bind(("127.0.0.1", 0))
        self.host = "127.0.0.1:" + str(self.sock.getsockname()[1])
        self.url = "http://" + self.host
        self.started = Future()
        self.thread = Thread(target=self.serve, daemon=True)
        self.thread.start()
        self.started.result(timeout=10)

    def serve(self):
        # Create SQLite on its owning server thread. Replace only the receiver
        # loop so even a test failure cannot start discovery or a transmitter.
        async def idle(receiver):
            async def no_discovery(transport):
                raise AssertionError("Unexpected device discovery")

            receiver.selection.discover = no_discovery
            self.receiver = receiver
            self.loop = asyncio.get_running_loop()
            await asyncio.Event().wait()

        class TestServer(uvicorn.Server):
            async def startup(inner, sockets=None):
                await super().startup(sockets=sockets)
                self.started.set_result(None)

        try:
            with patch.object(server.Receiver, "run", idle):
                with patch("backend.tracking_service.access.secrets.token_urlsafe", return_value=SETUP):
                    app = server.create_app(self.path, self.host, self.token, None)
                config = uvicorn.Config(app, log_level="error", lifespan="on", timeout_graceful_shutdown=2)
                self.server = TestServer(config)
                self.server.run(sockets=[self.sock])
        except BaseException as exc:
            if self.started.done():
                raise
            self.started.set_exception(exc)

    def stop(self):
        if hasattr(self, "server"):
            self.server.should_exit = True
        self.thread.join(timeout=6)
        self.sock.close()
        self.assertFalse(self.thread.is_alive(), "Loopback dashboard did not stop")

    def inject(self, packet, receipt):
        """Route an invented decoded packet through the real receive and SQLite paths."""
        async def deliver():
            self.receiver.receive(packet, receipt)

        asyncio.run_coroutine_threadsafe(deliver(), self.loop).result(timeout=3)

    def client(self, *, storage_state=None):
        client = self.playwright.request.new_context(
            base_url=self.url, storage_state=storage_state, extra_http_headers={"Origin": self.url}, timeout=5000)
        self.addCleanup(client.dispose)
        return client

    def attach_sender(self, generation):
        """Use a real session with a controllable final radio submission."""
        from radio.session import ReceiverSession

        self.reply = Future()
        self.send = Mock(return_value=self.reply)

        async def attach():
            # Keep the real Receiver.send, channel state and snapshot. Only the
            # handoff to the transport is replaced by a controlled SDK outcome.
            session = ReceiverSession("synthetic", "USB")
            session._handle("ready", 0x10000001)
            session._handle("channels", {1: "Example"})
            session.send_text = self.send
            self.receiver.session = session
            self.receiver.sub = session.subscribe()
            self.receiver.generation = generation

        asyncio.run_coroutine_threadsafe(attach(), self.loop).result(timeout=3)
        self.addCleanup(self.detach_sender)

    def detach_sender(self):
        async def release():
            session = self.receiver.session
            session.unsubscribe(self.receiver.sub)
            session.disconnect()

        asyncio.run_coroutine_threadsafe(release(), self.loop).result(timeout=3)
