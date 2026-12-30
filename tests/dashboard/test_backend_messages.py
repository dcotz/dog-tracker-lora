"""Exercise dashboard submission through HTTP without starting a radio worker."""

from dashboard_host import DashboardCase, PASSWORD, SETUP


class MessageTests(DashboardCase):
    def setUp(self):
        super().setUp()
        self.admin = self.client()
        response = self.admin.post("/api/access", data=dict(current=SETUP, replacement=PASSWORD))
        self.assertEqual(response.status, 200)
        self.message = dict(slot=1, generation="current", text="Demo walk")
        self.attach_sender(self.message["generation"])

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
        self.reply.set_exception(ConnectionError("private test detail"))
        response = self.admin.post("/api/messages", data=self.message)
        self.assertEqual(response.status, 409)
        self.assertEqual(response.json()["detail"], "Transmission unconfirmed. Check before resending.")
        self.send.assert_called_once_with(1, "Demo walk")
        self.assertEqual(self.messages(), [])

    def test_old_receiver_selection_cannot_submit(self):
        stale = dict(self.message, generation="previous")
        self.reply.set_result(None)
        response = self.admin.post("/api/messages", data=stale)
        self.assertEqual(response.status, 409)
        self.assertIn("Not sent", response.json()["detail"])
        self.send.assert_not_called()
        self.assertEqual(self.messages(), [])

    def test_receiver_changes_during_submission(self):
        def switch(slot, text):
            self.receiver.generation = "replacement"
            self.reply.set_result(None)
            return self.reply

        self.send.side_effect = switch
        response = self.admin.post("/api/messages", data=self.message)
        self.assertEqual(response.status, 409)
        self.assertIn("Transmission unconfirmed", response.json()["detail"])
        self.send.assert_called_once_with(1, "Demo walk")
        self.assertEqual(self.messages(), [])
