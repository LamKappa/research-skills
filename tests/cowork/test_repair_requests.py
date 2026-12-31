"""Request follow-ups preserve recipient consent, availability, and waiter history."""
from helpers import ProjectCase
from cowork_next.common import CoworkError


class RequestFollowupRepairTests(ProjectCase):
    def request_row(self, rid):
        return dict(self.e.db.execute("SELECT * FROM requests WHERE id=?", (rid,)).fetchone())

    def commitments(self, rid):
        return [dict(row) for row in self.e.db.execute("SELECT * FROM commitments WHERE request=?", (rid,))]

    def respond(self, rid, action, **kwargs):
        self.e.open_message("s-d", rid)
        return self.e.respond("s-d", self.key(), rid, action, "Concrete recipient decision: " + action, **kwargs)

    def followup(self, rid, author="a"):
        return self.e.followup("s-" + author, self.key(), rid, "Additional information for the same question")

    def assert_receipt_matches_admission(self, result):
        actual = self.e.explain(result["id"], "d")["admission"]
        self.assertEqual(result["recipients"][0]["state"], actual["state"])
        self.assertEqual(result["recipients"][0]["reason"], actual["reason"])
        return actual

    def test_unread_proposal_stays_optional_after_followup(self):
        rid = self.request()["id"]
        result = self.followup(rid)
        self.assertEqual(self.e.request_status(rid)["state"], "proposed")
        self.assertEqual(self.commitments(rid), [])
        self.assertIsNone(self.row(rid, "d")["read_at"])
        self.assertIsNone(self.row(result["id"], "d")["read_at"])
        self.assertEqual(self.assert_receipt_matches_admission(result)["state"], "eligible")

    def test_unaccepted_deferral_survives_repeated_information(self):
        rid = self.request()["id"]
        self.respond(rid, "defer", defer_seconds=3600)
        deadline = self.request_row(rid)["defer_until"]
        for _ in range(2):
            result = self.followup(rid)
            self.assertEqual(self.request_row(rid)["state"], "deferred")
            self.assertEqual(self.request_row(rid)["defer_until"], deadline)
            self.assertEqual(self.assert_receipt_matches_admission(result)["reason"], "EXPLICIT_DEFERRAL")
        self.assertEqual(self.commitments(rid), [])
        self.assertNotIn(result["id"], self.e.sync("s-d")["text"])

    def test_accepted_then_deferred_keeps_recipient_commitment_and_deadline(self):
        rid = self.request()["id"]
        self.respond(rid, "accept")
        self.respond(rid, "defer", defer_seconds=3600)
        before = self.commitments(rid)
        deadline = self.request_row(rid)["defer_until"]
        result = self.followup(rid)
        self.assertEqual(self.request_row(rid)["state"], "deferred")
        self.assertEqual(self.request_row(rid)["defer_until"], deadline)
        self.assertEqual(self.commitments(rid), before)
        self.assertEqual(self.assert_receipt_matches_admission(result)["reason"], "EXPLICIT_DEFERRAL")

    def test_elapsed_deferral_does_not_fabricate_acceptance(self):
        rid = self.request()["id"]
        self.respond(rid, "defer", defer_seconds=60)
        self.clock.step(61)
        result = self.followup(rid)
        self.assertEqual(self.request_row(rid)["state"], "deferred")
        self.assertEqual(self.commitments(rid), [])
        self.assertEqual(self.assert_receipt_matches_admission(result)["state"], "eligible")

    def test_accepted_request_remains_accepted_without_rewriting_consent(self):
        rid = self.request()["id"]
        self.respond(rid, "accept")
        before = self.commitments(rid)
        self.clock.step()
        self.followup(rid)
        self.assertEqual(self.request_row(rid)["state"], "accepted")
        self.assertEqual(self.commitments(rid), before)

    def test_missing_information_before_acceptance_returns_to_proposed(self):
        rid = self.request()["id"]
        self.respond(rid, "need_more")
        self.assertEqual(self.request_row(rid)["state"], "needs_information")
        result = self.followup(rid)
        self.assertEqual(self.request_row(rid)["state"], "proposed")
        self.assertEqual(self.commitments(rid), [])
        self.assertEqual(self.assert_receipt_matches_admission(result)["state"], "eligible")

    def test_missing_information_after_acceptance_resumes_existing_work(self):
        rid = self.request()["id"]
        self.respond(rid, "accept")
        self.respond(rid, "need_more")
        before = self.commitments(rid)
        self.followup(rid)
        self.assertEqual(self.request_row(rid)["state"], "accepted")
        self.assertEqual(self.commitments(rid), before)

    def test_need_more_and_followup_preserve_live_deferral_with_or_without_acceptance(self):
        for accepted in (False, True):
            with self.subTest(accepted=accepted):
                rid = self.request()["id"]
                if accepted:
                    self.respond(rid, "accept")
                self.respond(rid, "defer", defer_seconds=3600)
                deadline = self.request_row(rid)["defer_until"]
                self.respond(rid, "need_more")
                self.assertEqual(self.request_row(rid)["defer_until"], deadline)
                before = self.commitments(rid)
                result = self.followup(rid)
                self.assertEqual(self.request_row(rid)["state"], "deferred")
                self.assertEqual(self.request_row(rid)["defer_until"], deadline)
                self.assertEqual(self.commitments(rid), before)
                self.assertEqual(self.assert_receipt_matches_admission(result)["reason"], "EXPLICIT_DEFERRAL")

    def test_recipient_can_explicitly_end_deferral(self):
        for decision in ("accept", "answer"):
            with self.subTest(decision=decision):
                rid = self.request()["id"]
                self.respond(rid, "defer", defer_seconds=3600)
                self.respond(rid, "need_more")
                self.followup(rid)
                self.respond(rid, decision)
                self.assertIsNone(self.request_row(rid)["defer_until"])
                self.assertEqual(self.request_row(rid)["state"],
                                 "accepted" if decision == "accept" else "response_proposed")

    def test_answer_followup_keeps_history_and_requires_new_answer(self):
        rid = self.request()["id"]
        answer = self.respond(rid, "answer")["reply"]
        original_answer = self.e._msg(answer)
        before = self.commitments(rid)
        self.e.open_message("s-a", answer)
        result = self.followup(rid)
        self.assertEqual(self.request_row(rid)["state"], "accepted")
        self.assertIsNone(self.request_row(rid)["response_message"])
        self.assertEqual(self.e._msg(result["id"])["metadata"]["previous_answer"], answer)
        self.assertEqual(self.e._msg(answer), original_answer)
        self.assertEqual(self.commitments(rid), before)
        with self.assertRaisesRegex(CoworkError, "substantive answer"):
            self.e.resolve("s-a", rid, "An old answer is insufficient after this follow-up")

    def test_one_waiter_followup_does_not_reopen_another_waiter(self):
        rid = self.request(request_key="shared-followup-repair")["id"]
        self.request("b", request_key="shared-followup-repair")
        answer = self.respond(rid, "answer")["reply"]
        self.e.open_message("s-a", answer)
        self.e.resolve("s-a", rid, "My dependency was satisfied")
        before_a = dict(self.e.db.execute("SELECT * FROM request_waiters WHERE request=? AND agent='a'", (rid,)).fetchone())
        self.followup(rid, author="b")
        after_a = dict(self.e.db.execute("SELECT * FROM request_waiters WHERE request=? AND agent='a'", (rid,)).fetchone())
        self.assertEqual(before_a, after_a)
        self.assertEqual(self.e.request_status(rid)["pending_waiters"], 1)
        with self.assertRaisesRegex(CoworkError, "not an active requester"):
            self.followup(rid)
        revised = self.respond(rid, "answer")["reply"]
        self.assertIsNone(self.row(revised, "a"))
        self.e.open_message("s-b", revised)
        self.assertEqual(self.e.resolve("s-b", rid, "I checked the revised answer")["state"], "resolved")

    def test_closed_requests_reject_followup_without_writes(self):
        for closed in ("declined", "cancelled", "resolved"):
            with self.subTest(closed=closed):
                rid = self.request()["id"]
                if closed == "declined":
                    self.respond(rid, "decline")
                elif closed == "cancelled":
                    self.e.cancel_request("s-a", rid, "No longer needed")
                else:
                    answer = self.respond(rid, "answer")["reply"]
                    self.e.open_message("s-a", answer)
                    self.e.resolve("s-a", rid, "Verified the answer")
                before = "\n".join(self.e.db.iterdump())
                with self.assertRaisesRegex(CoworkError, "not an active requester"):
                    self.followup(rid)
                self.assertEqual("\n".join(self.e.db.iterdump()), before)

    def test_retry_old_followup_does_not_override_new_recipient_decision(self):
        rid = self.request()["id"]
        key = self.key()
        first = self.e.followup("s-a", key, rid, "Initial extra detail")
        self.respond(rid, "defer", defer_seconds=3600)
        before = "\n".join(self.e.db.iterdump())
        repeated = self.e.followup("s-a", key, rid, "Initial extra detail")
        self.assertEqual(repeated, first)
        self.assertEqual("\n".join(self.e.db.iterdump()), before)
        self.assertEqual(self.request_row(rid)["state"], "deferred")

    def test_backpressure_rolls_back_reopening_and_answer_pointer(self):
        rid = self.request()["id"]
        self.respond(rid, "answer")
        config = self.root / "cowork/project.toml"
        raw = config.read_text().replace("gate_after_checkpoints = 2", "gate_after_checkpoints = 2\npending_limit = 5")
        config.write_text(raw)
        self.e.apply_config(raw, 1)
        for _ in range(4):
            self.publish(to={"d": "Relevant additional result"})
        before = "\n".join(self.e.db.iterdump())
        with self.assertRaisesRegex(CoworkError, "backpressure"):
            self.followup(rid)
        self.assertEqual("\n".join(self.e.db.iterdump()), before)
