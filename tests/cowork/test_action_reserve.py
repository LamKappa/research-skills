"""First actionable dependency changes retain part of the existing epoch budget."""

import json
from unittest.mock import patch

from helpers import ProjectCase, CONFIG
from cowork_next.common import CoworkError, loads, dumps
from cowork_next.config import DEFAULTS, parse_config


class ActionReserveTests(ProjectCase):
    def state(self, agent="a"):
        return dict(self.e.db.execute("SELECT * FROM sessions WHERE id=?", ("s-" + agent,)).fetchone())

    def pool(self, result):
        row = self.e.db.execute("SELECT snapshot FROM batches WHERE id=?", (result["batch"],)).fetchone()
        return loads(row[0])["pool"]

    def selected(self, result):
        return {r[0] for r in self.e.db.execute("SELECT message FROM batch_items WHERE batch=?",
                                               (result["batch"],))} if result["batch"] else set()

    def configure(self, **values):
        raw = CONFIG + "\n" + "\n".join(f"{key} = {value}" for key, value in values.items()) + "\n"
        (self.root / "cowork/project.toml").write_text(raw)
        self.e.apply_config(raw, self.e.config_rev)

    def waiting_request(self, *, requester="a", target="b"):
        rid = self.request(author=requester, target=target, scopes=["stable"])["id"]
        self.e.open_message("s-" + target, rid)
        self.e.respond("s-" + target, self.key(), rid, "accept", "I will check the existing question")
        return rid

    def answer(self, rid, *, target="b"):
        return self.e.respond("s-" + target, self.key(), rid, "answer", "A substantive answer with conditions")["reply"]

    def drain_ordinary(self, agent="a"):
        self.e.sync("s-" + agent, restore=True)
        author = "b" if agent == "a" else "a"
        for number in range(55):
            self.publish(author=author, title=f"New ordinary result {number}",
                         to={agent: "Applicable background information"})
        for _ in range(60):
            self.e.sync("s-" + agent)
        state = self.state(agent)
        remainder = self.e.policy["epoch_chars"] - self.e._action_reserve() - state["used_chars"]
        self.assertGreaterEqual(remainder, 0)
        self.assertLess(remainder, 200)
        self.assertEqual(state["critical_chars"], 0)
        self.assertIsNone(self.e.sync("s-" + agent)["batch"])
        return state

    def prepare_action(self, agent="a"):
        batch = self.e.prepare("s-" + agent, explicit=True)
        self.assertIsNotNone(batch)
        self.assertEqual(loads(batch["snapshot"])["pool"], "action")
        return batch

    def test_late_answer_fits_same_epoch_without_expanding_total_or_consuming_critical(self):
        rid = self.waiting_request()
        before = self.drain_ordinary()
        answer = self.answer(rid)
        result = self.e.sync("s-a")
        self.assertEqual(self.selected(result), {answer})
        self.assertEqual(self.pool(result), "action")
        self.assertIn("logical_request=" + rid, result["text"])
        self.assertIn("next=review_answer", result["text"])
        after = self.state()
        self.assertEqual(after["epoch"], before["epoch"])
        self.assertEqual(after["used_chars"], before["used_chars"] + len(result["text"]))
        self.assertLessEqual(after["used_chars"], self.e.policy["epoch_chars"])
        self.assertEqual(after["critical_chars"], 0)
        self.assertIsNone(self.row(answer, "a")["read_at"])
        self.assertEqual(self.e.request_status(rid)["state"], "response_proposed")

    def test_existing_answer_index_and_body_read_do_not_requalify(self):
        rid = self.waiting_request()
        old = self.answer(rid)
        self.assertIn(old, self.selected(self.e.sync("s-a")))
        self.drain_ordinary()
        self.clock.step(601)
        for _ in range(12):
            self.assertIsNone(self.e.sync("s-a")["batch"])
        revised = self.answer(rid)
        self.e.open_message("s-a", revised)
        self.assertIsNone(self.e.sync("s-a")["batch"])

    def test_only_current_answer_qualifies_and_revisions_are_new_messages(self):
        rid = self.waiting_request()
        self.drain_ordinary()
        superseded = self.answer(rid)
        current = self.answer(rid)
        result = self.e.sync("s-a")
        self.assertEqual(self.selected(result), {current})
        self.assertNotIn(superseded, result["text"])
        self.assertEqual(self.row(superseded, "a")["emissions"], 0)

    def test_invitation_accept_defer_and_long_accepted_reminders_cannot_use_reserve(self):
        rid = self.waiting_request()
        self.drain_ordinary()
        self.request(author="b", target="a", scopes=["stable"])
        self.e.respond("s-b", self.key(), rid, "defer", "Checking later", defer_seconds=120)
        self.clock.step(121)
        for _ in range(12):
            self.assertIsNone(self.e.sync("s-a")["batch"])

        target_before = self.drain_ordinary("b")
        self.clock.step(601)
        for _ in range(12):
            self.assertIsNone(self.e.sync("s-b")["batch"])
        self.assertEqual(self.state("b")["used_chars"], target_before["used_chars"])

    def test_current_need_more_and_decline_are_actionable_but_prior_response_is_not(self):
        rid = self.waiting_request()
        self.drain_ordinary()
        old = self.e.respond("s-b", self.key(), rid, "need_more", "Need the exact boundary")["reply"]
        current = self.e.respond("s-b", self.key(), rid, "need_more", "Need the revised boundary")["reply"]
        result = self.e.sync("s-a")
        self.assertEqual(self.selected(result), {current})
        self.assertNotIn(old, result["text"])
        self.assertIn("next=provide_information", result["text"])
        declined = self.e.respond("s-b", self.key(), rid, "decline", "Cannot undertake the question")["reply"]
        result = self.e.sync("s-a")
        self.assertEqual(self.selected(result), {declined})
        self.assertIn("next=review_decline", result["text"])

    def test_necessary_clarification_and_accepted_followup_can_use_reserve(self):
        self.object(owner="b")
        self.drain_ordinary("b")
        clarification = self.request(target="b", typ="clarification", object="stable", scopes=["stable"])["id"]
        result = self.e.sync("s-b")
        self.assertEqual(self.selected(result), {clarification})
        self.assertIn("next=clarify", result["text"])
        self.e.open_message("s-b", clarification)
        self.e.respond("s-b", self.key(), clarification, "answer", "The maintained definition says X")
        rid = self.waiting_request()
        followup = self.e.followup("s-a", self.key(), rid, "An additional condition for the accepted work")["id"]
        result = self.e.sync("s-b")
        self.assertEqual(self.selected(result), {followup})
        self.assertIn("next=review_followup", result["text"])

    def test_focus_and_finite_deferral_still_apply_to_first_actionable_followup(self):
        rid = self.waiting_request()
        self.drain_ordinary("b")
        self.e.respond("s-b", self.key(), rid, "defer", "Current proof needs focus", defer_seconds=120)
        followup = self.e.followup("s-a", self.key(), rid, "Supplement without changing the commitment")["id"]
        self.assertIsNone(self.e.sync("s-b")["batch"])
        self.clock.step(121)
        self.assertIsNone(self.e.sync("s-b")["batch"])
        self.e.respond("s-b", self.key(), rid, "accept", "Available again")
        self.protect(target="b", scopes=["stable"])
        self.assertIsNone(self.e.sync("s-b")["batch"])
        self.release("b")
        self.assertIn(followup, self.selected(self.e.sync("s-b")))

    def test_emit_cancels_if_answer_is_revised_read_or_waiter_closed(self):
        rid = self.waiting_request()
        self.drain_ordinary()
        original = self.answer(rid)
        stale = self.prepare_action()
        current = self.answer(rid)
        output = []
        self.assertFalse(self.e.emit(stale["id"], output.append))
        self.assertEqual(output, [])
        self.assertEqual(self.row(original, "a")["emissions"], 0)
        fresh = self.prepare_action()
        self.e.open_message("s-a", current)
        self.assertFalse(self.e.emit(fresh["id"], output.append))
        unread = self.answer(rid)
        closed = self.prepare_action()
        self.e.cancel_request("s-a", rid, "This dependency is no longer needed")
        self.assertFalse(self.e.emit(closed["id"], output.append))
        self.assertEqual(output, [])
        self.assertEqual(self.row(unread, "a")["emissions"], 0)

    def test_failed_output_preserves_first_notice_eligibility_and_budget(self):
        rid = self.waiting_request()
        before = self.drain_ordinary()
        answer = self.answer(rid)
        batch = self.prepare_action()
        def failed_writer(_):
            raise BrokenPipeError("output not delivered")
        with self.assertRaises(BrokenPipeError):
            self.e.emit(batch["id"], failed_writer)
        self.assertEqual(self.state()["used_chars"], before["used_chars"])
        self.assertEqual(self.row(answer, "a")["emissions"], 0)
        self.clock.step(self.e.policy["presentation_lease_seconds"] + 1)
        retry = self.prepare_action()
        self.assertEqual(retry["id"], batch["id"])
        out = []
        self.assertTrue(self.e.emit(retry["id"], out.append))
        self.assertEqual(len(out), 1)

    def test_current_dependency_correction_precedes_action_and_keeps_its_own_pool(self):
        source = self.publish(author="b", to={"a": "Current proof dependency"})["id"]
        self.e.use("s-a", source, "stable")
        self.e.open_message("s-a", source)
        self.e.handle("s-a", source, "considered", "Recorded as a dependency")
        rid = self.waiting_request()
        before = self.drain_ordinary()
        answer = self.answer(rid)
        correction = self.e.correct("s-b", self.key(), source, "challenge", "A necessary condition is missing")["id"]
        result = self.e.sync("s-a")
        self.assertEqual(self.selected(result), {correction})
        self.assertEqual(self.pool(result), "critical")
        self.assertEqual(self.state()["used_chars"], before["used_chars"])
        self.assertEqual(self.state()["critical_chars"], len(result["text"]))
        follow = self.e.sync("s-a")
        self.assertEqual(self.selected(follow), {answer})
        self.assertEqual(self.pool(follow), "action")

    def test_exhausted_critical_pool_cannot_block_an_answer_with_action_budget_left(self):
        source = self.publish(author="b", to={"a": "Current proof dependency"})["id"]
        self.e.use("s-a", source, "stable")
        self.e.open_message("s-a", source)
        self.e.handle("s-a", source, "considered", "Recorded as a dependency")
        rid = self.waiting_request()
        self.drain_ordinary()
        self.e.db.execute("UPDATE sessions SET critical_chars=? WHERE id='s-a'",
                          (self.e.policy["critical_chars"],))
        before = self.state()
        correction = self.e.correct("s-b", self.key(), source, "challenge", "A necessary condition is missing")["id"]
        answer = self.answer(rid)
        self.assertEqual(self.e.admission("a", self.e._msg(correction))["priority"], 0)
        result = self.e.sync("s-a")
        self.assertEqual(self.selected(result), {answer})
        self.assertEqual(self.pool(result), "action")
        self.assertNotIn(correction, result["text"])
        self.assertEqual(self.row(correction, "a")["emissions"], 0)
        after = self.state()
        self.assertEqual(after["used_chars"], before["used_chars"] + len(result["text"]))
        self.assertEqual(after["critical_chars"], before["critical_chars"])
        self.assertEqual(after["epoch"], before["epoch"])
        self.assertLessEqual(after["used_chars"], self.e.policy["epoch_chars"])

    def test_small_epoch_and_disabled_reserve_respect_existing_limits(self):
        self.configure(epoch_chars=1000, batch_chars=400)
        self.assertEqual(self.e._action_reserve(), 400)
        rid = self.waiting_request()
        self.drain_ordinary()
        answer = self.answer(rid)
        result = self.e.sync("s-a")
        self.assertEqual(self.selected(result), {answer})
        self.assertLessEqual(len(result["text"]), 400)
        self.assertLessEqual(self.state()["used_chars"], 1000)
        self.configure(epoch_chars=1000, batch_chars=400, action_reserve_chars=0)
        self.assertEqual(self.e._action_reserve(), 0)

    def test_exhausted_old_epoch_does_not_refill_or_use_critical_for_an_answer(self):
        rid = self.waiting_request()
        self.e.sync("s-a", restore=True)
        self.e.db.execute("UPDATE sessions SET used_chars=? WHERE id='s-a'", (self.e.policy["epoch_chars"],))
        before = self.state()
        self.answer(rid)
        for _ in range(3):
            self.assertIsNone(self.e.sync("s-a")["batch"])
        self.assertEqual(self.state()["epoch"], before["epoch"])
        self.assertEqual(self.state()["used_chars"], before["used_chars"])
        self.assertEqual(self.state()["critical_chars"], 0)

    def test_old_prepared_batch_cannot_spend_new_partition(self):
        self.e.sync("s-a", restore=True)
        self.e.db.execute("UPDATE sessions SET used_chars=4900 WHERE id='s-a'")
        self.publish(author="b", to={"a": "A late ordinary result"})
        # Build the batch under the old version's unpartitioned ceiling.
        with patch.object(self.e, "_action_reserve", return_value=0):
            batch = self.e.prepare("s-a", explicit=True)
        self.assertIsNotNone(batch)
        snapshot = loads(batch["snapshot"])
        snapshot.pop("pool")
        self.e.db.execute("UPDATE batches SET snapshot=? WHERE id=?", (dumps(snapshot), batch["id"]))
        out = []
        self.assertFalse(self.e.emit(batch["id"], out.append))
        self.assertEqual(out, [])
        self.assertEqual(self.state()["used_chars"], 4900)

    def test_optional_default_applies_without_rewriting_old_normalized_config(self):
        row = self.e.db.execute("SELECT normalized FROM configs WHERE rev=1").fetchone()
        old = json.loads(row[0])
        old["policy"].pop("action_reserve_chars")
        encoded = dumps(old)
        self.e.db.execute("UPDATE configs SET normalized=? WHERE rev=1", (encoded,))
        self.e.refresh_config()
        self.assertEqual(self.e.policy["action_reserve_chars"], DEFAULTS["action_reserve_chars"])
        self.assertEqual(self.e.db.execute("SELECT normalized FROM configs WHERE rev=1").fetchone()[0], encoded)
        self.assertEqual(parse_config(CONFIG + "action_reserve_chars = 0\n")["policy"]["action_reserve_chars"], 0)
        with self.assertRaises(CoworkError):
            parse_config(CONFIG + "action_reserve_chars = -1\n")

    def test_burst_of_real_answer_revisions_cannot_exceed_original_epoch_total(self):
        rid = self.waiting_request()
        before = self.drain_ordinary()
        shown = 0
        for _ in range(30):
            answer = self.answer(rid)
            result = self.e.sync("s-a")
            if result["batch"]:
                shown += 1
                self.assertEqual(self.selected(result), {answer})
                self.assertEqual(self.pool(result), "action")
        self.assertGreater(shown, 0)
        self.assertLess(shown, 30)
        after = self.state()
        self.assertEqual(after["epoch"], before["epoch"])
        self.assertLessEqual(after["used_chars"], self.e.policy["epoch_chars"])
        self.assertEqual(after["critical_chars"], 0)
        for _ in range(12):
            self.assertIsNone(self.e.sync("s-a")["batch"])

    def test_small_budget_complete_recovery_fits_long_session_identity(self):
        self.configure(epoch_chars=1000, batch_chars=400)
        old = "s-a"
        current = "s" * 180
        self.e.record_hook(current, "SessionStart", origin="fixture")
        self.e.handoff("a", old, current, "Fixture for maximum session identifier")
        result = self.e.sync(current, restore=True)
        self.assertIn("Cowork resume:", result["text"])
        self.assertIn("session=" + current, result["text"])
        self.assertIn("Do not reload all history.", result["text"])
        self.assertLessEqual(len(result["text"]), 600)
