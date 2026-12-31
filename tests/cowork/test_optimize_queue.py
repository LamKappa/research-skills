from unittest import mock

from helpers import ProjectCase


class OptimizeQueueTests(ProjectCase):
    def set_pending_limit(self, limit):
        config = self.root / "cowork/project.toml"
        raw = config.read_text().replace("gate_after_checkpoints = 2",
                                         f"gate_after_checkpoints = 2\npending_limit = {limit}")
        config.write_text(raw)
        self.e.apply_config(raw, self.e.config_rev)

    def answer(self, rid):
        self.e.open_message("s-d", rid)
        return self.e.respond("s-d", self.key(), rid, "answer", "The requested rule and conditions")["reply"]

    def close(self, rid, answer, agent="a"):
        self.e.open_message("s-" + agent, answer)
        return self.e.resolve("s-" + agent, rid, "The answer closes my own dependency")

    def test_completed_cycles_release_capacity_without_fabricating_handles(self):
        self.set_pending_limit(5)
        history = []
        for _ in range(8):
            rid = self.request()["id"]
            answer = self.answer(rid)
            self.assertEqual(self.close(rid, answer)["state"], "resolved")
            history.extend(((rid, "d"), (answer, "a")))
            self.assertEqual(self.e._pending_count("d"), 0)
            self.assertEqual(self.e._pending_count("a"), 0)
        for agent in ("a", "d"):
            output = self.e.sync("s-" + agent)["text"]
            for mid, recipient in history:
                if recipient == agent:
                    self.assertNotIn(mid, output)
        for mid, recipient in history:
            delivery = self.row(mid, recipient)
            self.assertIsNotNone(delivery["read_at"])
            self.assertIsNone(delivery["handled_at"])
            self.assertIsNone(delivery["disposition"])
            self.assertEqual(self.e._msg(mid)["lifecycle"], "stored")
        self.assertEqual(self.e.db.execute("SELECT count(*) FROM requests WHERE state='resolved'").fetchone()[0], 8)

    def test_waiter_resolution_retires_only_its_own_typed_responses(self):
        rid = self.request(request_key="independent-closures")["id"]
        self.request("b", request_key="independent-closures")
        self.e.open_message("s-d", rid)
        replies = [self.e.respond("s-d", self.key(), rid, action, "Substantive response")["reply"]
                   for action in ("accept", "need_more", "answer")]
        self.close(rid, replies[-1])
        before = {mid: dict(self.row(mid, "a")) for mid in replies}
        self.assertEqual(self.e._pending_count("a"), 0)
        self.assertEqual(self.e._pending_count("b"), len(replies))
        self.assertEqual(self.e.request_status(rid)["state"], "response_proposed")
        output_a = self.e.sync("s-a")["text"]
        output_b = self.e.sync("s-b")["text"]
        snapshot = "\n".join(self.e.db.iterdump())
        observed = {m["id"]: {r["agent"]: r for r in m["recipients"]}
                    for m in self.e.inspect_state()["messages"]}
        self.assertEqual(snapshot, "\n".join(self.e.db.iterdump()))
        for mid in replies:
            self.assertNotIn(mid, output_a)
            self.assertIn(mid, output_b)
            self.assertEqual(self.e.explain(mid, "a")["admission"]["reason"], "REQUEST_DEPENDENCY_CLOSED")
            self.assertEqual(self.e.explain(mid, "b")["admission"]["state"], "eligible")
            self.assertEqual(observed[mid]["a"]["reason"], "REQUEST_DEPENDENCY_CLOSED")
            self.assertEqual(observed[mid]["b"]["state"], "eligible")
            self.assertEqual(dict(self.row(mid, "a")), before[mid])
        self.close(rid, replies[-1], "b")
        self.assertEqual(self.e._pending_count("d"), 0)
        self.assertEqual(self.e._pending_count("b"), 0)
        # Closing a dependency preserves explicit access to all its history.
        self.assertEqual(self.e.open_message("s-a", replies[0])["id"], replies[0])

    def test_decline_remains_visible_until_each_waiter_closes(self):
        rid = self.request(request_key="decline-notification")["id"]
        self.request("b", request_key="decline-notification")
        self.e.open_message("s-d", rid)
        reply = self.e.respond("s-d", self.key(), rid, "decline", "This invitation is outside my work")["reply"]
        self.e.cancel_request("s-a", rid, "My dependency is no longer needed")
        self.assertEqual(self.e._pending_count("d"), 0)
        self.assertEqual(self.e._pending_count("a"), 0)
        self.assertEqual(self.e._pending_count("b"), 1)
        self.assertNotIn(reply, self.e.sync("s-a")["text"])
        self.assertIn(reply, self.e.sync("s-b")["text"])
        self.assertEqual(self.e.explain(reply, "b")["admission"]["state"], "eligible")
        self.e.cancel_request("s-b", rid, "I have noted the decline")
        self.assertEqual(self.e._pending_count("b"), 0)
        self.assertIsNone(self.row(reply, "b")["read_at"])
        self.assertIsNone(self.row(reply, "b")["handled_at"])

    def test_ordinary_thread_reply_survives_closed_request(self):
        rid = self.request(request_key="thread-survives")["id"]
        self.request("b", request_key="thread-survives")
        answer = self.answer(rid)
        self.close(rid, answer)
        self.close(rid, answer, "b")
        reply = self.e.reply("s-d", self.key(), rid, "A separate discussion point, after the answer")["id"]
        for agent in ("a", "b"):
            self.assertEqual(self.e._pending_count(agent), 1)
            output = self.e.sync("s-" + agent)["text"]
            self.assertIn(reply, output)
            self.assertNotIn(answer, output)
            self.assertEqual(self.e.explain(reply, agent)["admission"]["state"], "eligible")

    def test_emit_rechecks_independent_closure_after_prepare(self):
        for action in ("resolve", "cancel"):
            with self.subTest(action=action):
                rid = self.request(request_key="prepared-" + action)["id"]
                self.request("b", request_key="prepared-" + action)
                answer = self.answer(rid)
                batch_a = self.e.prepare("s-a", explicit=True)
                batch_b = self.e.prepare("s-b", explicit=True)
                self.assertIn(answer, batch_a["text"])
                self.assertIn(answer, batch_b["text"])
                if action == "resolve":
                    self.close(rid, answer)
                else:
                    self.e.cancel_request("s-a", rid, "The dependency has changed")
                emitted_a, emitted_b = [], []
                self.assertFalse(self.e.emit(batch_a["id"], emitted_a.append))
                self.assertEqual(emitted_a, [])
                self.assertTrue(self.e.emit(batch_b["id"], emitted_b.append))
                self.assertIn(answer, "".join(emitted_b))
                self.assertIsNone(self.row(answer, "a")["handled_at"])
                self.assertIsNone(self.row(answer, "b")["read_at"])
                self.e.cancel_request("s-b", rid, "End this isolated scenario")

    def test_handled_clarification_and_accepted_followups_keep_obligations(self):
        self.object()
        for typ in ("clarification", "collaboration"):
            with self.subTest(typ=typ):
                rid = self.request(typ=typ, object="stable")["id"]
                self.e.open_message("s-d", rid)
                if typ == "collaboration":
                    self.e.respond("s-d", self.key(), rid, "accept", "I undertake this work")
                self.e.handle("s-d", rid, "considered", "Read; the obligation is still open")
                followup = self.e.followup("s-a", self.key(), rid, "An additional boundary condition")["id"]
                self.e.open_message("s-d", followup)
                self.e.handle("s-d", followup, "considered", "Read; still investigating")
                output = self.e.sync("s-d")["text"]
                self.assertIn(followup, output)
                self.assertIn("logical_request=" + rid, output)
                self.assertEqual(self.e.explain(followup, "d")["admission"]["state"], "eligible")
                self.e.cancel_request("s-a", rid, "End this isolated scenario")

    def test_deferred_obligation_still_passes_through_admission(self):
        self.object()
        rid = self.request(typ="clarification", object="stable")["id"]
        self.e.open_message("s-d", rid)
        self.e.respond("s-d", self.key(), rid, "defer", "Review after the active stage", defer_seconds=60)
        self.e.handle("s-d", rid, "considered", "The clarification remains owed")
        self.assertNotIn(rid, self.e.sync("s-d")["text"])
        self.clock.step(61)
        self.assertIn(rid, self.e.sync("s-d")["text"])

    def test_waiting_for_requester_does_not_hydrate_originals_or_followups(self):
        history = []
        for action in ("need_more", "answer"):
            rid = self.request()["id"]
            self.e.open_message("s-d", rid)
            followup = self.e.followup("s-a", self.key(), rid, "Further context before the response")["id"]
            self.e.respond("s-d", self.key(), rid, action, "Response requiring requester review")
            history.extend((rid, followup))
        with mock.patch.object(self.e, "_msg", wraps=self.e._msg) as hydrate:
            output = self.e.sync("s-d")["text"]
        self.assertEqual(hydrate.call_count, 0)
        for mid in history:
            self.assertNotIn(mid, output)

    def test_closed_followups_release_capacity_but_unmapped_legacy_messages_remain(self):
        rid = self.request()["id"]
        followup = self.e.followup("s-a", self.key(), rid, "Additional question")["id"]
        self.assertEqual(self.e._pending_count("d"), 2)
        self.e.cancel_request("s-a", rid, "The shared question ended")
        self.assertEqual(self.e._pending_count("d"), 0)
        with self.e.tx():
            # A direct request remains identified by its row, including older
            # metadata. An unassociated historical message must remain visible.
            self.e.db.execute("UPDATE messages SET metadata='{}' WHERE id=?", (rid,))
            legacy = self.e._insert("a", "agent", {"kind": "request", "title": "Legacy discussion",
                "body": "No typed logical-request association", "parent": rid,
                "thread": self.e._msg(rid)["thread"], "metadata": {}},
                force_to={"d": "existing discussion participant"}, internal=True)["id"]
        self.assertEqual(self.e._pending_count("d"), 1)
        output = self.e.sync("s-d")["text"]
        self.assertIn(legacy, output)
        self.assertNotIn(followup, output)
        self.assertNotIn(rid, output)

    def test_large_closed_history_is_filtered_before_message_hydration(self):
        rid = self.request()["id"]
        self.e.open_message("s-d", rid)
        self.e.handle("s-d", rid, "considered", "Read before cancellation")
        self.e.cancel_request("s-a", rid, "Question closed")
        seed = {table: dict(self.e.db.execute(f"SELECT * FROM {table} WHERE {key}=?", (rid,)).fetchone())
                for table, key in (("messages", "id"), ("deliveries", "message"),
                                   ("requests", "id"), ("request_waiters", "request"))}
        self.e.sync("s-d")  # Consume only initial peer-card changes before measuring.
        with self.e.tx():
            for i in range(1, 5000):
                mid = f"m_closed_history_{i}"
                for table, key in (("messages", "id"), ("deliveries", "message"),
                                   ("requests", "id"), ("request_waiters", "request")):
                    row = {**seed[table], key: mid}
                    if table == "messages":
                        row.pop("seq")
                    if table == "deliveries" and i % 2:
                        row["handled_at"] = row["disposition"] = row["note"] = None
                    self.e.db.execute(f"INSERT INTO {table}({','.join(row)}) VALUES({','.join('?' for _ in row)})",
                                      tuple(row.values()))
        statements = []
        self.e.db.set_trace_callback(statements.append)
        try:
            with mock.patch.object(self.e, "_msg", wraps=self.e._msg) as hydrate:
                result = self.e.sync("s-d")
        finally:
            self.e.db.set_trace_callback(None)
        self.assertEqual(hydrate.call_count, 0)
        self.assertEqual(result["text"], "")
        self.assertEqual(self.e._pending_count("d"), 0)
        self.assertLessEqual(sum(s.lstrip().upper().startswith("SELECT") for s in statements), 25)
        self.assertEqual(self.e.db.execute("SELECT count(*) FROM requests").fetchone()[0], 5000)
        self.assertEqual(self.e.db.execute("SELECT count(*) FROM deliveries WHERE handled_at IS NULL").fetchone()[0], 2500)
