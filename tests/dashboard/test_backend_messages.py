"""Exercise dashboard submission through HTTP without starting a radio worker."""

import asyncio
from concurrent.futures import Future
from unittest.mock import Mock

from dashboard_host import DashboardCase, PASSWORD, SETUP
from radio.session import ReceiverSession


class MessageTests(DashboardCase):
    def setUp(self):
        super().setUp()
        self.admin = self.client()
        response = self.admin.post("/api/access", data=dict(current=SETUP, replacement=PASSWORD))
        self.assertEqual(response.status, 200)
        self.message = dict(slot=1, generation="current", text="Demo walk")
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
            self.receiver.generation = self.message["generation"]

        asyncio.run_coroutine_threadsafe(attach(), self.loop).result(timeout=3)
        self.addCleanup(self.detach)

    def detach(self):
        async def release():
            session = self.receiver.session
            session.unsubscribe(self.receiver.sub)
            session.disconnect()

        asyncio.run_coroutine_threadsafe(release(), self.loop).result(timeout=3)

    def messages(self):
        return self.admin.get("/api/state").json()["messages"]

    def test_confirmed_submission_appears_once(self):
        self.reply.set_result(None)
        response = self.admin.post("/api/messages", data=self.message)
        self.assertEqual(response.status, 200)
        self.assertEqual(response.json(), {"submitted": True})
        self.send.assert_called_once_with(1, "Demo walk")
        row, = self.messages()
        self.assertEqual((row["sent"], row["slot"], row["text"]), (True, 1, "Demo walk"))

    def test_failure_is_not_retried_or_shown_as_sent(self):
        self.reply.set_exception(ConnectionError("Submission unconfirmed"))
        response = self.admin.post("/api/messages", data=self.message)
        self.assertEqual(response.status, 409)
        self.send.assert_called_once_with(1, "Demo walk")
        self.assertEqual(self.messages(), [])

    def test_old_receiver_selection_cannot_submit(self):
        stale = dict(self.message, generation="previous")
        self.reply.set_result(None)
        self.assertEqual(self.admin.post("/api/messages", data=stale).status, 409)
        self.send.assert_not_called()
        self.assertEqual(self.messages(), [])

    def test_receiver_changes_during_submission(self):
        def switch(slot, text):
            self.receiver.generation = "replacement"
            self.reply.set_result(None)
            return self.reply

        self.send.side_effect = switch
        self.assertEqual(self.admin.post("/api/messages", data=self.message).status, 409)
        self.send.assert_called_once_with(1, "Demo walk")
        self.assertEqual(self.messages(), [])
