from helpers import ProjectCase, CONFIG
from cowork_next.common import CoworkError


class FocusRoutingTests(ProjectCase):
    def test_stable_and_experimental_work_form_dynamic_groups(self):
        stable = self.publish()
        self.assertEqual({r["agent"] for r in stable["recipients"]}, {"b", "d"})
        experiment = self.publish("c", scopes=["experimental"])
        self.assertEqual({r["agent"] for r in experiment["recipients"]}, {"d"})

    def test_no_shared_object_does_not_broadcast(self):
        m = self.publish(scopes=["unrelated"])
        self.assertEqual(m["recipients"], [])

    def test_explicit_rationale_and_fanout_limit(self):
        with self.assertRaises(CoworkError): self.publish(to={"b": ""})
        with self.assertRaises(CoworkError): self.publish(to={"b": "reason", "c": "reason", "d": "reason"})

    def test_protected_request_saved_but_not_presented(self):
        self.protect()
        r = self.request("c")
        self.assertEqual(r["recipients"][0]["state"], "deferred")
        out = self.e.sync("s-d", restore=True)["text"]
        self.assertNotIn(r["id"], out)
        self.assertNotIn("Please calculate", out)
        self.assertIsNone(self.row(r["id"], "d")["read_at"])
        self.assertEqual(self.e.explain(r["id"], "d")["admission"]["reason"], "FOCUS_PROTECTED_NEW_WORK")

    def test_protection_blocks_even_same_topic_new_work(self):
        self.protect(scopes=["experimental"])
        r = self.request("c")
        self.assertEqual(r["recipients"][0]["state"], "deferred")

    def test_user_advice_is_not_automatically_high_priority(self):
        self.protect()
        n = self.note(scopes=["counterexample-C"])
        self.assertEqual(n["recipients"][0]["state"], "deferred")
        self.assertNotIn(n["id"], self.e.sync("s-d", restore=True)["text"])

    def test_related_evidence_can_enter_protected_focus(self):
        self.protect()
        m = self.publish("c", scopes=["counterexample-C"], to={"d": "independent verification of the active case"})
        self.assertEqual(m["recipients"][0]["state"], "eligible")
        self.assertIn(m["id"], self.e.sync("s-d", restore=True)["text"])

    def test_current_dependency_correction_bypasses_unrelated_scope_filter(self):
        m = self.publish()
        self.e.use("s-d", m["id"], "counterexample-C")
        self.protect()
        c = self.e.correct("s-a", self.key(), m["id"], "withdraw", "Found a gap")
        self.assertEqual(self.e.explain(c["id"], "d")["admission"]["reason"], "CURRENT_DEPENDENCY_REVIEW")
        self.assertIn(c["id"], self.e.sync("s-d", restore=True)["text"])

    def test_unrelated_challenge_does_not_claim_preemption(self):
        m = self.publish()
        self.protect()
        c = self.e.correct("s-b", self.key(), m["id"], "challenge", "Unrelated argument needs review")
        self.assertEqual(self.e.explain(c["id"], "d")["admission"]["state"], "deferred")

    def test_senders_cannot_set_urgent_priority_or_impacts(self):
        with self.assertRaises(CoworkError): self.publish(priority="urgent")
        with self.assertRaises(CoworkError): self.publish(metadata={"affects": ["everything"]})

    def test_release_focus_rechecks_and_releases_limited_backlog(self):
        self.protect()
        pending = [self.note(title=f"Advice {i}")["id"] for i in range(7)]
        self.assertFalse(any(mid in self.e.sync("s-d")["text"] for mid in pending))
        self.release()
        out = self.e.sync("s-d")["text"]
        shown = sum(mid in out for mid in pending)
        self.assertGreater(shown, 0)
        self.assertLessEqual(shown, self.e.policy["batch_items"])

    def test_cancelled_delayed_request_not_replayed(self):
        self.protect()
        r = self.request("c")
        self.e.cancel_request("s-c", r["id"], "computed locally")
        self.release()
        self.assertNotIn(r["id"], self.e.sync("s-d", restore=True)["text"])

    def test_focus_renewal_requires_substantive_change(self):
        self.protect()
        self.clock.step(100)
        with self.assertRaises(CoworkError): self.protect()
        self.protect(progress="completed the first inequality")

    def test_stale_focus_is_not_implicitly_released(self):
        self.protect(review_seconds=60)
        self.clock.step(10000)
        r = self.request("c")
        self.assertEqual(r["recipients"][0]["state"], "deferred")
        f = [p for p in self.e.team() if p["id"] == "d"][0]["focus"]
        self.assertEqual(f["effective_mode"], "stale_protected")

    def test_cannot_set_peer_focus_as_agent(self):
        with self.assertRaises(CoworkError):
            self.e.set_focus("d", 0, {"mode": "open", "reason": "I demand your time"}, session="s-c")

    def test_pending_batch_cancelled_when_focus_changes(self):
        r = self.request("c")
        b = self.e.prepare("s-d", explicit=True)
        self.assertIn(r["id"], b["text"])
        self.protect()
        out = []
        self.assertFalse(self.e.emit(b["id"], out.append))
        self.assertFalse(out)

    def test_hot_cannot_bypass_focus_protection(self):
        m = self.publish("c", scopes=["experimental"])
        self.e.hot_select("s-d", m["id"], "interesting candidate")
        self.protect()
        self.assertEqual(self.e.hot_view("s-d"), [])
        self.assertTrue(self.e.hot_view())

    def test_transfer_preserves_parameterized_reasoning(self):
        self.e.checkpoint("s-a", 1, {"scopes": ["offline-model"], "offers": ["parameterized-bound"]})
        self.e.checkpoint("s-b", 1, {"scopes": ["online-model"], "needs": ["parameterized-bound"]})
        m = self.publish(scopes=["offline-model"], tags=["parameterized-bound"],
                         body="Synthetic example. choose p to minimize a model-dependent expression.",
                         metadata={"parameters": "p in [1,5]", "information_model": "offline", "assumptions": "Reprove information availability for the online model"})
        b = next(r for r in m["recipients"] if r["agent"] == "b")
        self.assertEqual(b["route"], "NEED_MATCH_TRANSFER")
        content = self.e.open_message("s-b", m["id"], view="full")
        self.assertIn("Reprove", content["metadata"]["assumptions"])
        self.assertEqual(self.e._work("b")["scopes"], ["online-model"])

    def test_work_scope_change_does_not_reuse_old_applies_to(self):
        m = self.publish()
        self.e.checkpoint("s-b", 1, {"scopes": ["another-version"]})
        self.assertEqual(self.e.explain(m["id"], "b")["admission"]["reason"], "WORK_SCOPE_CHANGED")

    def test_negative_feedback_has_bounded_cooldown(self):
        m = self.publish(tags=["technique"])
        self.e.open_message("s-b", m["id"])
        self.e.handle("s-b", m["id"], "not_relevant", "does not help this proof")
        self.assertNotIn("b", [r["agent"] for r in self.publish(tags=["technique"])["recipients"]])
        self.clock.step(10000)
        self.assertIn("b", [r["agent"] for r in self.publish(tags=["technique"])["recipients"]])

    def test_backpressure_is_explicit_and_atomic(self):
        raw = CONFIG + '\npending_limit = 5\n'
        (self.root / "cowork/project.toml").write_text(raw)
        self.e.apply_config(raw, 1)
        for _ in range(5): self.publish(to={"d": "targeted"})
        before = self.e.db.execute("SELECT count(*) FROM messages").fetchone()[0]
        with self.assertRaises(CoworkError): self.publish(to={"b": "also relevant", "d": "already full"})
        self.assertEqual(before, self.e.db.execute("SELECT count(*) FROM messages").fetchone()[0])
