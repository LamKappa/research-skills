from helpers import ProjectCase, CONFIG
from cowork_next.common import CoworkError


class RequestsNotesTests(ProjectCase):
    def test_clarification_requires_real_object_maintainer(self):
        with self.assertRaises(CoworkError): self.request(typ="clarification", object="stable")
        self.object()
        with self.assertRaises(CoworkError): self.request(target="b", typ="clarification", object="stable")
        self.assertTrue(self.request(typ="clarification", object="stable")["id"])

    def test_invitation_does_not_create_commitment(self):
        self.request()
        self.assertEqual(self.e.db.execute("SELECT count(*) FROM commitments").fetchone()[0], 0)

    def test_duplicate_shared_question_merges_waiters(self):
        self.object()
        x = self.request(typ="clarification", object="stable", request_key="step4")
        y = self.request("b", typ="clarification", object="stable", request_key="step4")
        self.assertEqual(x["id"], y["id"])
        self.assertEqual(self.e.db.execute("SELECT count(*) FROM request_waiters").fetchone()[0], 2)
        self.assertEqual(self.e.db.execute("SELECT count(*) FROM deliveries").fetchone()[0], 1)

    def test_same_question_key_different_criteria_is_conflict(self):
        self.request(request_key="same-question")
        with self.assertRaises(CoworkError): self.request("b", request_key="same-question", criteria="something else")

    def test_handle_request_does_not_resolve_or_accept(self):
        r = self.request()
        self.e.open_message("s-d", r["id"])
        self.e.handle("s-d", r["id"], "considered", "assessed scope")
        self.assertEqual(self.e.db.execute("SELECT state FROM requests WHERE id=?", (r["id"],)).fetchone()[0], "proposed")

    def test_respond_requires_read_and_correct_identity(self):
        r = self.request()
        with self.assertRaises(CoworkError): self.e.respond("s-d", self.key(), r["id"], "answer", "answer")
        self.e.open_message("s-c", r["id"])
        with self.assertRaises(CoworkError): self.e.respond("s-c", self.key(), r["id"], "answer", "answer")

    def test_answer_not_automatically_resolved(self):
        r = self.request()
        self.e.open_message("s-d", r["id"])
        ans = self.e.respond("s-d", self.key(), r["id"], "answer", "Computed value and explanation")
        self.assertEqual(ans["state"], "response_proposed")
        with self.assertRaises(CoworkError): self.e.resolve("s-a", r["id"], "satisfied")
        self.e.open_message("s-a", ans["reply"])
        self.assertEqual(self.e.resolve("s-a", r["id"], "checked answer against criteria")["state"], "resolved")

    def test_each_waiter_resolves_its_own_dependency(self):
        r = self.request(request_key="shared")
        self.request("b", request_key="shared")
        self.e.open_message("s-d", r["id"])
        ans = self.e.respond("s-d", self.key(), r["id"], "answer", "Full reproducible answer")
        for a in "ab": self.e.open_message("s-" + a, ans["reply"])
        first = self.e.resolve("s-a", r["id"], "my part is satisfied")
        self.assertEqual(first["remaining_waiters"], 1)
        last = self.e.resolve("s-b", r["id"], "independently checked")
        self.assertEqual(last["state"], "resolved")

    def test_received_is_not_an_answer(self):
        r = self.request()
        self.e.open_message("s-d", r["id"])
        self.e.respond("s-d", self.key(), r["id"], "accept", "I will check the data")
        with self.assertRaises(CoworkError): self.e.resolve("s-a", r["id"], "just received acknowledgement")

    def test_deferral_needs_reason_and_finite_review(self):
        r = self.request()
        self.e.open_message("s-d", r["id"])
        with self.assertRaises(CoworkError): self.e.respond("s-d", self.key(), r["id"], "defer", "busy")
        self.e.respond("s-d", self.key(), r["id"], "defer", "Finish current validation stage", defer_seconds=120)
        self.assertEqual(self.e.explain(r["id"], "d")["admission"]["state"], "deferred")
        self.clock.step(150)
        self.assertEqual(self.e.explain(r["id"], "d")["admission"]["state"], "eligible")

    def test_gate_blocks_only_eligible_unanswered_clarification(self):
        self.object()
        r = self.request(typ="clarification", object="stable")
        for _ in range(3): self.e.sync("s-d")
        self.assertFalse(self.e.gate("s-d")["allowed"])
        self.protect()
        self.assertTrue(self.e.gate("s-d")["allowed"])
        self.release()
        self.e.open_message("s-d", r["id"])
        self.e.respond("s-d", self.key(), r["id"], "answer", "Rule confirmed from definition")
        self.assertTrue(self.e.gate("s-d")["allowed"])

    def test_gate_does_not_escalate_ordinary_collaboration(self):
        self.request()
        for _ in range(5): self.e.sync("s-d")
        self.assertTrue(self.e.gate("s-d")["allowed"])

    def test_followup_stays_in_thread_and_reopens_answer(self):
        r = self.request()
        self.e.open_message("s-d", r["id"])
        self.e.respond("s-d", self.key(), r["id"], "answer", "First partial answer")
        f = self.e.followup("s-a", self.key(), r["id"], "Please specify the tie-breaking rule too")
        self.assertEqual(f["thread"], r["thread"])
        self.assertEqual(self.e.db.execute("SELECT state FROM requests WHERE id=?", (r["id"],)).fetchone()[0], "accepted")

    def test_request_cycles_reported_not_scheduled_away(self):
        a = self.request("a", "d")
        b = self.request("b", "c")
        self.e.request_link("s-a", a["id"], b["id"])
        self.assertTrue(self.e.request_link("s-b", b["id"], a["id"])["cycle"])
        self.assertTrue(any(r["cycle"] for r in self.e.inspect_state()["open_requests"]))

    def test_user_note_not_a_fifth_agent(self):
        n = self.note()
        self.assertEqual(len(self.e.team()), 4)
        self.assertEqual(self.e._msg(n["id"])["sender_kind"], "user")
        self.assertIsNone(self.e.db.execute("SELECT * FROM agents WHERE id='user'").fetchone())

    def test_note_revision_is_immutable_and_traceable(self):
        n = self.note()
        before = self.e._msg(n["id"])["body"]
        new = self.e.note(self.key(), {"title": "Revised advice", "body": "Different optional parameter", "to": {"d": "revision"}}, replaces=n["id"])
        self.assertEqual(self.e._msg(n["id"])["body"], before)
        self.assertEqual(self.e._msg(n["id"])["lifecycle"], "superseded")
        self.assertEqual(self.e._msg(new["id"])["replaces"], n["id"])

    def test_note_handling_requires_only_relevance_assessment(self):
        n = self.note()
        msg = self.e.open_message("s-d", n["id"])
        self.assertIn("Assess relevance", msg["note_contract"])
        self.e.handle("s-d", n["id"], "deferred", "Not suitable for this proof; kept as a candidate")
        self.clock.step(500)
        self.assertNotIn(n["id"], self.e.sync("s-d", restore=True)["text"])

    def test_note_withdrawal_never_targets_user_as_research_recipient(self):
        n = self.note()
        result = self.e.correct(None, self.key(), n["id"], "withdraw", "No longer applicable")
        recipients = {r[0] for r in self.e.db.execute("SELECT agent FROM deliveries WHERE message=?", (result["id"],))}
        self.assertNotIn("user", recipients)
        self.assertEqual(self.e._msg(n["id"])["lifecycle"], "withdrawn")

    def test_user_cannot_withdraw_peer_result(self):
        m = self.publish()
        with self.assertRaises(CoworkError): self.e.correct(None, self.key(), m["id"], "withdraw", "I dislike it")

    def test_user_notes_do_not_change_goal_or_enter_hot(self):
        before = (self.root / "GOAL.md").read_bytes()
        n = self.note()
        with self.assertRaises(CoworkError): self.e.hot_select("s-d", n["id"], "auto-promote")
        self.assertEqual(before, (self.root / "GOAL.md").read_bytes())
