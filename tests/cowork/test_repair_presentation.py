from helpers import ProjectCase, CONFIG
from cowork_next.common import loads


class PresentationRepairTests(ProjectCase):
    def drain_ordinary_budget(self):
        """Reach an unusable nonzero remainder with actual publication/sync calls."""
        self.e.sync("s-b", restore=True)
        source = self.publish()["id"]
        self.e.use("s-b", source, "stable")
        self.e.open_message("s-b", source)
        self.e.handle("s-b", source, "considered", "Recorded dependency")
        for number in range(50):
            self.publish(title=f"Result {number}")
        for _ in range(60):
            self.e.sync("s-b")
        state = self.session_state()
        remainder = self.e.policy["epoch_chars"] - self.e._action_reserve() - state["used_chars"]
        self.assertGreater(remainder, 0)
        self.assertLess(remainder, 200)
        self.assertEqual(state["critical_chars"], 0)
        return source, state

    def session_state(self):
        return dict(self.e.db.execute("SELECT * FROM sessions WHERE id='s-b'").fetchone())

    def review_receipt(self):
        row = self.e.db.execute("SELECT value FROM maintenance WHERE key='focus-review:s-b'").fetchone()
        return row[0] if row else None

    def challenge(self, source):
        return self.e.correct("s-a", self.key(), source, "challenge",
                              "The current dependency needs an additional boundary check")["id"]

    def test_critical_reserve_works_with_nonzero_unusable_ordinary_remainder(self):
        source, before = self.drain_ordinary_budget()
        correction = self.challenge(source)
        result = self.e.sync("s-b")
        self.assertIn(correction, result["text"])
        after = self.session_state()
        self.assertEqual(after["used_chars"], before["used_chars"])
        self.assertEqual(after["critical_chars"], len(result["text"]))
        batch = self.e.db.execute("SELECT critical FROM batches WHERE id=?", (result["batch"],)).fetchone()
        self.assertEqual(batch[0], 1)
        self.assertEqual(self.row(correction, "b")["emissions"], 1)
        self.assertIsNone(self.row(correction, "b")["read_at"])

    def test_reserved_batch_does_not_consume_housekeeping_or_ordinary_work(self):
        source, _ = self.drain_ordinary_budget()
        self.protect(target="b", scopes=["stable"], review_seconds=60)
        self.clock.step(61)
        peer = self.e._work("a")
        self.e.checkpoint("s-a", peer["rev"], {"summary": "A new substantive result"})
        ordinary = self.publish()["id"]
        correction = self.challenge(source)
        before = self.session_state()
        result = self.e.sync("s-b")
        self.assertIn(correction, result["text"])
        self.assertNotIn(ordinary, result["text"])
        self.assertNotIn("Your focus:", result["text"])
        self.assertNotIn("Peer a:", result["text"])
        after = self.session_state()
        self.assertEqual(after["seen_focus"], before["seen_focus"])
        self.assertEqual(loads(after["seen_work"]), loads(before["seen_work"]))
        self.assertIsNone(self.review_receipt())
        mids = [r[0] for r in self.e.db.execute("SELECT message FROM batch_items WHERE batch=?", (result["batch"],))]
        self.assertEqual(mids, [correction])

    def test_critical_budget_exhaustion_remains_bounded(self):
        source, before = self.drain_ordinary_budget()
        total = 0
        for _ in range(20):
            correction = self.challenge(source)
            result = self.e.sync("s-b")
            total += len(result["text"])
            if correction in result["text"]:
                self.e.open_message("s-b", correction)
                self.e.handle("s-b", correction, "considered", "Reviewed current dependency")
        state = self.session_state()
        self.assertGreater(total, 0)
        self.assertLessEqual(total, self.e.policy["critical_chars"])
        self.assertEqual(state["critical_chars"], total)
        self.assertEqual(state["used_chars"], before["used_chars"])
        for _ in range(10):
            self.assertEqual(self.e.sync("s-b")["text"], "")
        self.assertEqual(self.session_state()["critical_chars"], total)

    def test_minimum_reserve_can_surface_long_scoped_correction(self):
        raw = CONFIG + "critical_chars = 300\n"
        (self.root / "cowork/project.toml").write_text(raw)
        self.e.apply_config(raw, 1)
        _, before = self.drain_ordinary_budget()
        scopes = ["a" * 128, "b" * 128]
        source = self.publish(scopes=scopes, to={"b": "Used by the current proof"})["id"]
        self.e.use("s-b", source, "stable")
        correction = self.challenge(source)
        result = self.e.sync("s-b")
        self.assertIn(correction, result["text"])
        self.assertIn("CURRENT_DEPENDENCY_REVIEW", result["text"])
        self.assertLessEqual(len(result["text"]), 300)
        self.assertEqual(self.session_state()["used_chars"], before["used_chars"])

    def test_reserved_batch_rechecks_current_dependency_priority(self):
        source, before = self.drain_ordinary_budget()
        correction = self.challenge(source)
        batch = self.e.prepare("s-b", explicit=True)
        self.assertEqual(batch["critical"], 1)
        work = self.e._work("b")
        self.e.checkpoint("s-b", work["rev"], {"scopes": ["another-analysis"]})
        self.assertEqual(self.e.admission("b", self.e._msg(correction))["state"], "eligible")
        output = []
        self.assertFalse(self.e.emit(batch["id"], output.append))
        self.assertEqual(output, [])
        self.assertEqual(self.session_state()["critical_chars"], 0)
        self.assertEqual(self.session_state()["used_chars"], before["used_chars"])

    def test_reserved_output_failure_does_not_charge_budget_or_lose_retry(self):
        source, before = self.drain_ordinary_budget()
        correction = self.challenge(source)
        batch = self.e.prepare("s-b", explicit=True)
        def failed_writer(_):
            raise BrokenPipeError("closed stdout")
        with self.assertRaises(BrokenPipeError):
            self.e.emit(batch["id"], failed_writer)
        self.assertEqual(self.session_state()["critical_chars"], 0)
        self.assertEqual(self.row(correction, "b")["emissions"], 0)
        self.clock.step(self.e.policy["presentation_lease_seconds"] + 1)
        retry = self.e.prepare("s-b", explicit=True)
        self.assertEqual(retry["id"], batch["id"])
        output = []
        self.assertTrue(self.e.emit(retry["id"], output.append))
        self.assertIn(correction, output[0])
        self.assertEqual(self.session_state()["critical_chars"], len(output[0]))
        self.assertEqual(self.session_state()["used_chars"], before["used_chars"])

    def test_recovery_budget_preserves_resume_before_reserve_fallback(self):
        raw = CONFIG + "recovery_chars = 600\n"
        (self.root / "cowork/project.toml").write_text(raw)
        self.e.apply_config(raw, 1)
        source = self.publish()["id"]
        self.e.use("s-b", source, "stable")
        correction = self.challenge(source)
        first = self.e.sync("s-b", restore=True)
        self.assertIn("Cowork resume:", first["text"])
        if correction not in first["text"]:
            self.assertIn(correction, self.e.sync("s-b")["text"])

    def test_focus_review_crossing_prompts_once_without_revision_or_epoch_change(self):
        self.protect(target="b", review_seconds=60)
        initial = self.e.sync("s-b", restore=True)
        self.assertNotIn("REVIEW_DUE", initial["text"])
        before = self.session_state()
        self.clock.step(60)
        due = self.e.sync("s-b")["text"]
        self.assertIn("REVIEW_DUE (protection retained)", due)
        self.assertEqual(self.session_state()["epoch"], before["epoch"])
        self.assertEqual(self.e.db.execute("SELECT mode,rev FROM focus WHERE agent='b'").fetchone()[:], ("protected", 1))
        self.assertIsNotNone(self.review_receipt())
        for _ in range(3):
            self.assertEqual(self.e.sync("s-b")["text"], "")

    def test_focus_review_receipt_written_only_after_successful_emission(self):
        self.protect(target="b", review_seconds=60)
        self.e.sync("s-b", restore=True)
        self.clock.step(61)
        batch = self.e.prepare("s-b", explicit=True)
        self.assertIn("REVIEW_DUE", batch["text"])
        self.assertIsNone(self.review_receipt())
        def failed_writer(_):
            raise BrokenPipeError("closed stdout")
        with self.assertRaises(BrokenPipeError):
            self.e.emit(batch["id"], failed_writer)
        self.assertIsNone(self.review_receipt())
        self.clock.step(self.e.policy["presentation_lease_seconds"] + 1)
        retry = self.e.prepare("s-b", explicit=True)
        self.assertEqual(retry["id"], batch["id"])
        output = []
        self.assertTrue(self.e.emit(retry["id"], output.append))
        self.assertIn("REVIEW_DUE", output[0])
        self.assertIsNotNone(self.review_receipt())
        self.assertEqual(self.e.sync("s-b")["text"], "")

    def test_focus_change_cancels_stale_review_and_new_phase_gets_own_notice(self):
        self.protect(target="b", review_seconds=60)
        self.e.sync("s-b", restore=True)
        self.clock.step(61)
        stale = self.e.prepare("s-b", explicit=True)
        self.protect(target="b", review_seconds=60, progress="First case verified")
        output = []
        self.assertFalse(self.e.emit(stale["id"], output.append))
        self.assertEqual(output, [])
        self.assertIsNone(self.review_receipt())
        self.assertNotIn("REVIEW_DUE", self.e.sync("s-b")["text"])
        self.clock.step(61)
        self.assertIn("REVIEW_DUE", self.e.sync("s-b")["text"])
        self.assertEqual(self.e.sync("s-b")["text"], "")

    def test_budget_delayed_review_is_not_marked_seen_and_recovers(self):
        self.drain_ordinary_budget()
        self.protect(target="b", review_seconds=60)
        self.clock.step(61)
        self.assertEqual(self.e.sync("s-b")["text"], "")
        self.assertIsNone(self.review_receipt())
        self.assertEqual(self.session_state()["critical_chars"], 0)
        restored = self.e.sync("s-b", restore=True)["text"]
        self.assertIn("REVIEW_DUE", restored)
        self.assertIsNotNone(self.review_receipt())
        self.assertEqual(self.e.sync("s-b", restore=True)["text"], "")

    def test_released_focus_has_no_stale_review_notification(self):
        self.protect(target="b", review_seconds=60)
        self.e.sync("s-b", restore=True)
        self.clock.step(61)
        self.release("b")
        self.assertNotIn("REVIEW_DUE", self.e.sync("s-b")["text"])
        self.assertIsNone(self.review_receipt())
