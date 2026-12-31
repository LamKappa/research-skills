from unittest.mock import patch

from helpers import ProjectCase
from cowork_next.common import CoworkError, loads


class FieldPresentationTests(ProjectCase):
    def emitted_ids(self, output):
        if output["batch"] is None:
            return set()
        return {r[0] for r in self.e.db.execute(
            "SELECT message FROM batch_items WHERE batch=?", (output["batch"],))}

    def change_policy(self, **values):
        path = self.root / "cowork/project.toml"
        raw = path.read_text() + "\n" + "\n".join(f"{k} = {v}" for k, v in values.items()) + "\n"
        path.write_text(raw)
        self.e.apply_config(raw, self.e.config_rev)

    def test_read_ordinary_indices_do_not_replay_at_every_restore(self):
        mid = self.publish()["id"]
        self.assertIn(mid, self.e.sync("s-b")["text"])
        self.e.open_message("s-b", mid)
        read_at = self.row(mid, "b")["read_at"]
        for _ in range(12):
            self.clock.step(30)
            self.assertNotIn(mid, self.e.sync("s-b", restore=True)["text"])
        self.assertEqual(self.row(mid, "b")["read_at"], read_at)
        self.assertIsNone(self.row(mid, "b")["handled_at"])
        self.assertIsNone(self.row(mid, "b")["disposition"])

    def test_unread_reminder_is_finite_and_not_reset_by_compaction(self):
        mid = self.publish()["id"]
        self.assertIn(mid, self.e.sync("s-b")["text"])
        self.clock.step(120 - 1)
        self.assertNotIn(mid, self.e.sync("s-b", restore=True)["text"])
        self.clock.step(4)
        self.assertIn(mid, self.e.sync("s-b", restore=True)["text"])
        self.assertIsNone(self.row(mid, "b")["read_at"])
        self.assertIsNone(self.row(mid, "b")["handled_at"])

    def test_read_reminder_uses_longer_finite_delay(self):
        mid = self.publish()["id"]
        self.assertIn(mid, self.e.sync("s-b")["text"])
        self.clock.step(30)
        self.e.open_message("s-b", mid)
        self.clock.step(600 - 1)
        self.assertNotIn(mid, self.e.sync("s-b", restore=True)["text"])
        self.clock.step(4)
        self.assertIn(mid, self.e.sync("s-b", restore=True)["text"])
        self.assertIsNone(self.row(mid, "b")["handled_at"])

    def test_direct_read_before_first_presentation_also_cools_ordinary_index(self):
        mid = self.publish()["id"]
        self.e.open_message("s-b", mid)
        self.assertNotIn(mid, self.e.sync("s-b", restore=True)["text"])
        self.clock.step(601)
        self.assertIn(mid, self.e.sync("s-b", restore=True)["text"])

    def test_fresh_discovery_and_revised_note_do_not_wait_for_old_index(self):
        old = self.publish()["id"]
        self.e.sync("s-b")
        self.e.open_message("s-b", old)
        note = self.note("b")["id"]
        self.e.sync("s-b")
        self.e.open_message("s-b", note)
        fresh = self.publish()["id"]
        revised = self.e.note(self.key(), {"title": "New advice", "body": "A new boundary condition",
            "to": {"b": "Updated user advice"}}, replaces=note)["id"]
        shown = self.emitted_ids(self.e.sync("s-b"))
        self.assertIn(fresh, shown)
        self.assertIn(revised, shown)
        self.assertNotIn(old, shown)

    def test_work_and_focus_progress_do_not_reset_ordinary_cooldown(self):
        mid = self.publish(to={"b": "Relevant result"})["id"]
        self.e.sync("s-b")
        self.e.open_message("s-b", mid)
        work = self.e._work("b")
        self.e.checkpoint("s-b", work["rev"], {"summary": "Further work on the same proof"})
        self.protect(target="b", scopes=["stable"], progress="checking the boundary case")
        self.clock.step(20)
        self.assertNotIn(mid, self.e.sync("s-b", restore=True)["text"])

    def test_accepted_and_clarification_obligations_keep_restore_reminders(self):
        self.object()
        for typ in ("collaboration", "clarification"):
            with self.subTest(typ=typ):
                rid = self.request(typ=typ, object="stable")["id"]
                self.e.open_message("s-d", rid)
                if typ == "collaboration":
                    self.e.respond("s-d", self.key(), rid, "accept", "I undertake this bounded task")
                self.e.handle("s-d", rid, "considered", "Read; the responsibility remains open")
                self.e.sync("s-d")
                for _ in range(3):
                    self.clock.step(20)
                    self.assertIn(rid, self.e.sync("s-d", restore=True)["text"])
                self.e.cancel_request("s-a", rid, "End the isolated obligation")

    def test_request_followups_and_typed_answers_remain_visible_after_read(self):
        rid = self.request()["id"]
        self.e.open_message("s-d", rid)
        self.e.respond("s-d", self.key(), rid, "accept", "Undertaking the request")
        self.e.sync("s-d")
        followup = self.e.followup("s-a", self.key(), rid, "An additional endpoint condition")["id"]
        self.e.open_message("s-d", followup)
        self.assertIn(followup, self.e.sync("s-d")["text"])
        answer = self.e.respond("s-d", self.key(), rid, "answer", "The condition holds under the stated hypothesis")["reply"]
        self.e.open_message("s-a", answer)
        self.assertIn(answer, self.e.sync("s-a")["text"])
        self.clock.step(20)
        self.assertIn(answer, self.e.sync("s-a", restore=True)["text"])
        self.assertEqual(self.e.request_status(rid)["state"], "response_proposed")

    def test_current_dependency_correction_bypasses_read_ordinary_cooldown(self):
        mid = self.publish()["id"]
        self.e.sync("s-b")
        self.e.open_message("s-b", mid)
        self.e.use("s-b", mid, "stable")
        correction = self.e.correct("s-a", self.key(), mid, "challenge", "The current proof misses a case")["id"]
        self.e.open_message("s-b", correction)
        self.assertIn(correction, self.e.sync("s-b")["text"])
        self.clock.step(20)
        self.assertIn(correction, self.e.sync("s-b", restore=True)["text"])

    def test_old_batch_receipts_need_no_new_notification_metadata(self):
        mid = self.publish()["id"]
        output = self.e.sync("s-b")
        with self.e.tx():
            self.e.db.execute("UPDATE batches SET snapshot='{}' WHERE id=?", (output["batch"],))
        self.clock.step(20)
        self.assertNotIn(mid, self.e.sync("s-b", restore=True)["text"])
        self.clock.step(121)
        self.assertIn(mid, self.e.sync("s-b", restore=True)["text"])

    def test_handoff_preserves_cooldown_but_not_colliding_epoch_counters(self):
        mid = self.publish()["id"]
        self.e.sync("s-b")  # Epoch 1.
        self.clock.step(121)
        for _ in range(self.e.policy["remind_after_checkpoints"]):
            self.e.sync("s-b")
        self.assertEqual(self.row(mid, "b")["emissions"], 2)
        self.e.record_hook("new-b", "SessionStart", origin="fixture")
        self.e.handoff("b", "s-b", "new-b", "The prior conversation has ended")
        self.assertNotIn(mid, self.e.sync("new-b")["text"])
        self.clock.step(121)
        self.assertIn(mid, self.e.sync("new-b")["text"])
        self.assertEqual(self.row(mid, "b")["last_epoch"], 1)
        self.assertEqual(self.row(mid, "b")["emissions"], 1)

    def test_read_between_prepare_and_emit_cancels_obsolete_index(self):
        mid = self.publish()["id"]
        batch = self.e.prepare("s-b", explicit=True)
        self.e.open_message("s-b", mid)
        written = []
        self.assertFalse(self.e.emit(batch["id"], written.append))
        self.assertEqual(written, [])
        self.assertIsNone(self.row(mid, "b")["handled_at"])
        self.assertNotIn(mid, self.e.sync("s-b")["text"])

    def test_failed_output_does_not_start_cooldown_and_retry_records_origin(self):
        mid = self.publish()["id"]
        batch = self.e.prepare("s-b", explicit=True, source="sync")
        with self.assertRaises(BrokenPipeError):
            self.e.emit(batch["id"], lambda _: (_ for _ in ()).throw(BrokenPipeError()))
        self.assertEqual(self.row(mid, "b")["emissions"], 0)
        self.clock.step(self.e.policy["presentation_lease_seconds"] + 1)
        retry = self.e.prepare("s-b", explicit=True, source="hook")
        self.assertEqual(retry["id"], batch["id"])
        written = []
        self.assertTrue(self.e.emit(retry["id"], written.append))
        self.assertIn(mid, "".join(written))
        event = self.e.db.execute("SELECT data FROM events WHERE kind='presentation.emitted' AND entity=?",
                                  (batch["id"],)).fetchone()
        self.assertEqual(loads(event[0])["source"], "hook")
        self.assertEqual(loads(event[0])["prepared_source"], "sync")

    def test_cancelled_prepared_batch_does_not_start_cooldown(self):
        mid = self.publish()["id"]
        batch = self.e.prepare("s-b", explicit=True)
        self.protect(target="b", scopes=["other"])
        self.assertFalse(self.e.emit(batch["id"], lambda _: self.fail("stale batch emitted")))
        self.release("b")
        self.assertIn(mid, self.e.sync("s-b")["text"])

    def test_common_decision_once_per_batch_with_invitation_semantics_preserved(self):
        mids = [self.publish()["id"] for _ in range(3)]
        ordinary = self.e.sync("s-b")["text"]
        for mid in mids:
            self.assertIn(mid, ordinary)
        self.assertEqual(ordinary.count("Read on relevance; no automatic acceptance."), 1)
        rid = self.request(target="b", scopes=["stable"])["id"]
        another = self.publish()["id"]
        mixed = self.e.sync("s-b")["text"]
        self.assertIn(rid, mixed)
        self.assertIn(another, mixed)
        self.assertIn("Assess invitation; accept/defer/decline explicitly; no automatic obligation.", mixed)
        self.assertEqual(mixed.count("Read on relevance; no automatic acceptance."), 1)
        for row in self.e.db.execute("SELECT text,char_count FROM batches WHERE status='emitted'"):
            self.assertEqual(row["char_count"], len(row["text"]))
            self.assertLessEqual(row["char_count"], self.e.policy["batch_chars"])

    def test_long_indices_use_compact_records_not_footer_only_batches(self):
        self.change_policy(batch_chars=400)
        for _ in range(3):
            self.e.sync("s-b")
        mid = self.publish(scopes=["x" * 128, "y" * 128], to={"b": "Relevant bounded metadata"})["id"]
        output = self.e.sync("s-b")
        self.assertIn(mid, output["text"])
        self.assertIn("Metadata omitted; open --view metadata.", output["text"])
        self.assertLessEqual(len(output["text"]), 400)
        self.assertIsNotNone(output["batch"])
        self.assertEqual(self.row(mid, "b")["emissions"], 1)
        self.assertIsNone(self.row(mid, "b")["read_at"])

    def test_sources_are_bounded_and_programmatic_sync_is_identified(self):
        before = "\n".join(self.e.db.iterdump())
        with self.assertRaises(CoworkError):
            self.e.prepare("s-b", source="arbitrary untrusted prompt")
        self.assertEqual("\n".join(self.e.db.iterdump()), before)
        output = self.e.sync("s-b")
        snapshot = loads(self.e.db.execute("SELECT snapshot FROM batches WHERE id=?", (output["batch"],)).fetchone()[0])
        self.assertEqual(snapshot["source"], "sync")

    def test_legacy_recovery_receipt_requires_successful_complete_output(self):
        line = "V3 history retained: legacy-pending --agent b. Historical receipts unchanged."
        with patch.object(self.e, "legacy_recovery_lines", return_value=[line], create=True), \
             patch.object(self.e, "legacy_recovery_emitted", create=True) as marked:
            batch = self.e.prepare("s-b", restore=True, explicit=True)
            self.assertIn(line, batch["text"])
            with self.assertRaises(BrokenPipeError):
                self.e.emit(batch["id"], lambda _: (_ for _ in ()).throw(BrokenPipeError()))
            marked.assert_not_called()
            self.assertTrue(self.e.emit(batch["id"], lambda _: None))
            marked.assert_called_once_with("s-b", batch["epoch"], batch["id"])

    def test_omitted_legacy_recovery_text_has_no_receipt(self):
        self.change_policy(recovery_chars=600)
        with patch.object(self.e, "legacy_recovery_lines", return_value=["V3 history " + "x" * 500], create=True), \
             patch.object(self.e, "legacy_recovery_emitted", create=True) as marked:
            batch = self.e.prepare("s-b", restore=True, explicit=True)
            self.assertNotIn("V3 history", batch["text"])
            self.assertLessEqual(len(batch["text"]), 600)
            self.assertTrue(self.e.emit(batch["id"], lambda _: None))
            marked.assert_not_called()

    def test_cooling_backlog_does_not_rehydrate_every_message(self):
        mids = [self.publish()["id"] for _ in range(20)]
        for _ in range(10):
            self.e.sync("s-b")
        self.assertTrue(all(self.row(mid, "b")["emissions"] for mid in mids))
        with patch.object(self.e, "_msg", wraps=self.e._msg) as hydrate:
            output = self.e.sync("s-b")
        self.assertEqual(output["text"], "")
        self.assertEqual(hydrate.call_count, 0)
