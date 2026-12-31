"""Field regressions: reading, thread notification intent and recipient previews."""
from helpers import ProjectCase
from cowork_next.common import CoworkError, loads
from cowork_next.engine import Engine


class FieldRoutingTests(ProjectCase):
    def snapshot(self):
        return list(self.e.db.iterdump())

    def members(self, thread):
        return {r[0] for r in self.e.db.execute(
            "SELECT agent FROM thread_members WHERE thread=?", (thread,))}

    @staticmethod
    def recipients(result):
        return {r["agent"] for r in result["recipients"]}

    def configure(self, replacements):
        path = self.root / "cowork/project.toml"
        raw = path.read_text()
        for old, new in replacements:
            raw = raw.replace(old, new)
        path.write_text(raw)
        self.e.apply_config(raw, self.e.config_rev)

    def test_body_and_full_reads_do_not_change_thread_notification_members(self):
        for view in ("body", "full"):
            with self.subTest(view=view):
                message = self.publish(create_thread=True)
                before = self.members(message["thread"])
                self.e.open_message("s-b", message["id"], view=view)
                self.assertEqual(self.members(message["thread"]), before)
                self.assertIsNotNone(self.row(message["id"], "b")["read_at"])
                self.e.open_message("s-c", message["id"], view=view)
                self.assertEqual(self.members(message["thread"]), before)
                self.assertIsNone(self.row(message["id"], "c"))
                event = self.e.db.execute("SELECT data FROM events WHERE kind='message.read' AND entity=? AND actor='c'",
                                          (message["id"],)).fetchone()
                self.assertFalse(loads(event[0])["recipient"])

    def test_outsider_read_does_not_receive_next_request_thread_reply(self):
        request = self.request(author="d", target="c")
        members = self.members(request["thread"])
        self.e.open_message("s-a", request["id"])
        self.assertEqual(self.members(request["thread"]), members)
        reply = self.e.reply("s-c", self.key(), request["id"], "A result for the original requester")
        self.assertEqual(self.recipients(reply), {"d"})
        self.assertIsNone(self.row(reply["id"], "a"))

    def test_historical_read_only_member_is_not_a_subscription(self):
        request = self.request(author="d", target="c")
        self.e.open_message("s-a", request["id"])
        # Reproduce an older release's read side effect without erasing history.
        with self.e.tx():
            self.e.db.execute("INSERT INTO thread_members VALUES(?,?,?)",
                              (request["thread"], "a", self.clock()))
        reply = self.e.reply("s-c", self.key(), request["id"], "A reply after upgrading")
        self.assertEqual(self.recipients(reply), {"d"})
        self.assertIn("a", self.members(request["thread"]))
        self.assertIsNone(self.row(reply["id"], "a"))

    def test_old_accidental_reply_delivery_does_not_self_validate_membership(self):
        request = self.request(author="d", target="c")
        with self.e.tx():
            self.e.db.execute("INSERT INTO thread_members VALUES(?,?,?)",
                              (request["thread"], "a", self.clock()))
            old = self.e._insert("c", "agent", {"kind": "reply", "title": "Old reply",
                "body": "An earlier release sent this because of an outsider read",
                "thread": request["thread"], "parent": request["id"]},
                force_to={"a": "legacy implicit subscriber", "d": "requester"}, internal=True)
        reply = self.e.reply("s-c", self.key(), old["id"], "Next result")
        self.assertNotIn("a", self.recipients(reply))
        self.assertIn("d", self.recipients(reply))

    def test_explicit_root_recipient_is_a_member_before_any_read(self):
        root = self.publish(create_thread=True, to={"b": "requested discussion"})
        self.assertEqual(self.members(root["thread"]), {"a", "b"})
        self.assertIsNone(self.row(root["id"], "b")["read_at"])
        reply = self.e.reply("s-a", self.key(), root["id"], "Additional conditions for the intended peer")
        self.assertEqual(self.recipients(reply), {"b"})
        self.assertIsNone(self.row(root["id"], "b")["read_at"])

    def test_later_explicit_discovery_invitation_preserves_thread_participation(self):
        root = self.publish(create_thread=True, to={"b": "initial discussion"})
        invitation = self.publish(thread=root["thread"], to={"c": "join the existing discussion"})
        self.assertEqual(self.members(root["thread"]), {"a", "b", "c"})
        self.assertIsNone(self.row(invitation["id"], "c")["read_at"])
        reply = self.e.reply("s-a", self.key(), root["id"], "An update for the current participants")
        self.assertEqual(self.recipients(reply), {"b", "c"})
        revision = self.e.db.execute("SELECT rev FROM threads WHERE id=?", (root["thread"],)).fetchone()[0]
        through = self.e._msg(reply["id"])["seq"]
        summary = self.e.thread_summary("s-c", root["thread"], revision, through,
                                        "Summary by a deliberately invited participant")
        self.assertEqual(summary["through"], through)
        self.assertIsNone(self.row(invitation["id"], "c")["read_at"])

    def test_explicit_subscription_and_opt_out_survive_reads_and_own_replies(self):
        root = self.publish(create_thread=True, to={"b": "requested discussion"})
        self.e.thread_subscription("s-c", root["thread"], True)
        first = self.e.reply("s-a", self.key(), root["id"], "First result")
        self.assertEqual(self.recipients(first), {"b", "c"})
        self.e.thread_subscription("s-c", root["thread"], False)
        self.e.open_message("s-c", first["id"])
        self.assertNotIn("c", self.members(root["thread"]))
        own = self.e.reply("s-c", self.key(), first["id"], "One explicit reply without subscribing")
        self.assertNotIn("c", self.members(root["thread"]))
        later = self.e.reply("s-a", self.key(), own["id"], "Later ordinary reply")
        self.assertNotIn("c", self.recipients(later))
        self.e.thread_subscription("s-c", root["thread"], True)
        resumed = self.e.reply("s-a", self.key(), own["id"], "After explicit resubscription")
        self.assertIn("c", self.recipients(resumed))

    def test_subscription_is_idempotent_and_does_not_accept_or_read(self):
        request = self.request()
        self.e.thread_subscription("s-d", request["thread"], False)
        before = self.snapshot()
        result = self.e.thread_subscription("s-d", request["thread"], False)
        self.assertTrue(result["idempotent"])
        self.assertEqual(self.snapshot(), before)
        self.assertIsNone(self.row(request["id"], "d")["read_at"])
        self.assertEqual(self.e.db.execute("SELECT state FROM requests WHERE id=?", (request["id"],)).fetchone()[0], "proposed")

    def test_unsubscribe_does_not_remove_existing_typed_request_answer(self):
        request = self.request()
        self.e.thread_subscription("s-a", request["thread"], False)
        self.e.open_message("s-d", request["id"])
        answer = self.e.respond("s-d", self.key(), request["id"], "answer", "Actual answer to the existing question")
        self.assertIsNotNone(self.row(answer["reply"], "a"))
        self.e.open_message("s-a", answer["reply"])
        resolved = self.e.resolve("s-a", request["id"], "Checked the actual result")
        self.assertEqual(resolved["state"], "resolved")
        self.assertNotIn("a", self.members(request["thread"]))

    def test_read_writer_failure_leaves_receipts_and_membership_unchanged(self):
        root = self.publish(create_thread=True)
        for session in ("s-b", "s-c"):
            for view in ("body", "full"):
                with self.subTest(session=session, view=view):
                    before = self.snapshot()
                    def failed_writer(_):
                        raise BrokenPipeError("transport failure")
                    with self.assertRaises(BrokenPipeError):
                        self.e.open_message(session, root["id"], view=view, writer=failed_writer)
                    self.assertEqual(self.snapshot(), before)

    def test_historical_read_only_member_cannot_summarize_as_participant(self):
        root = self.publish(create_thread=True, to={"b": "original target"})
        with self.e.tx():
            self.e.db.execute("INSERT INTO thread_members VALUES(?,?,?)", (root["thread"], "c", self.clock()))
        through = self.e._msg(root["id"])["seq"]
        revision = self.e.db.execute("SELECT rev FROM threads WHERE id=?", (root["thread"],)).fetchone()[0]
        with self.assertRaisesRegex(CoworkError, "actual participant"):
            self.e.thread_summary("s-c", root["thread"], revision, through, "A purported discussion summary")
        self.e.thread_subscription("s-c", root["thread"], True)
        self.e.thread_summary("s-c", root["thread"], revision, through, "An explicitly subscribed discussion summary")

    def test_recipient_preview_works_readonly_and_matches_publish(self):
        data = {"title": "Scoped finding", "body": "A statement with conditions", "scopes": ["stable"],
                "create_thread": True, "transfers": {"c": "transferable technique"}}
        before = self.snapshot()
        with Engine(self.root, readonly=True, clock=self.clock) as observer:
            preview = observer.preview_publish("s-a", data)
        self.assertEqual(self.snapshot(), before)
        self.assertTrue(preview["can_publish"])
        self.assertTrue(preview["would_create_thread"])
        self.assertIsNone(preview["thread"])
        actual = self.e.publish("s-a", self.key(), data)
        self.assertEqual(self.recipients(preview), self.recipients(actual))
        self.assertEqual({(r["agent"], r["code"]) for r in preview["recipients"]},
                         {(r["agent"], r["route"]) for r in actual["recipients"]})

    def test_preview_reports_capacity_without_reserving_or_bypassing_backpressure(self):
        self.configure([('check_interval_seconds = 0', 'check_interval_seconds = 0\npending_limit = 5')])
        for _ in range(5):
            self.publish(to={"b": "bounded recipient"})
        data = {"title": "One more message", "body": "Details", "to": {"b": "same intended peer"}}
        before = self.snapshot()
        with Engine(self.root, readonly=True, clock=self.clock) as observer:
            preview = observer.preview_publish("s-a", data)
        self.assertFalse(preview["can_publish"])
        self.assertEqual(preview["recipients"][0]["capacity"], {"pending": 5, "limit": 5, "available": False})
        self.assertEqual(self.snapshot(), before)
        with self.assertRaisesRegex(CoworkError, "backpressure"):
            self.e.publish("s-a", self.key(), data)
        self.assertEqual(self.snapshot(), before)

    def test_invalid_preview_uses_same_validation_and_does_not_create_thread(self):
        data = {"title": "Invalid evidence", "body": "A proof claim", "claim": "PROVED",
                "evidence": ["absent.md"], "create_thread": True}
        before = self.snapshot()
        with Engine(self.root, readonly=True, clock=self.clock) as observer:
            with self.assertRaises(CoworkError):
                observer.preview_publish("s-a", data)
        with self.assertRaises(CoworkError):
            self.e.publish("s-a", self.key(), data)
        self.assertEqual(self.snapshot(), before)

    def test_structured_boundary_applies_to_preview_and_existing_thread_members(self):
        root = self.publish(create_thread=True, to={"b": "original peer"})
        self.e.thread_subscription("s-c", root["thread"], True)
        self.configure([('id = "a"', 'id = "a"\ncollaborators = ["c"]')])
        data = {"title": "A new result", "body": "Details", "scopes": ["stable"],
                "transfers": {"c": "allowed transfer"}}
        preview = self.e.preview_publish("s-a", data)
        self.assertEqual(self.recipients(preview), {"c"})
        reply = self.e.reply("s-a", self.key(), root["id"], "A new ordinary reply")
        self.assertEqual(self.recipients(reply), {"c"})
        with self.assertRaises(CoworkError):
            self.e.preview_publish("s-a", {**data, "to": {"b": "now outside the allowed boundary"}})

    def test_correction_reaches_old_recipient_after_collaboration_boundary_changes(self):
        root = self.publish(to={"b": "affected recipient"})
        self.configure([('id = "a"', 'id = "a"\ncollaborators = ["c"]')])
        correction = self.e.correct("s-a", self.key(), root["id"], "withdraw", "The original claim needs correction")
        self.assertIsNotNone(self.row(correction["id"], "b"))
