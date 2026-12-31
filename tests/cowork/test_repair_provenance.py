"""Regression coverage for bounded correction notices and dependency routing."""
from helpers import ProjectCase
from cowork_next.common import CoworkError, dumps, loads


class ProvenanceRepairTests(ProjectCase):
    def family(self, count=420, **source_fields):
        source = self.publish(to={"b": "received the source result"}, **source_fields)["id"]
        children = [self.publish(to={}, depends_on=[source])["id"] for _ in range(count)]
        return source, children

    def assert_bounded_notice(self, notice, source, affected_count):
        message = self.e._msg(notice)
        self.assertEqual(message["kind"], "correction")
        self.assertEqual(message["metadata"]["affected_root"], source)
        self.assertEqual(message["metadata"]["affected_count"], affected_count)
        self.assertNotIn("affects", message["metadata"])
        self.assertLess(len(dumps(message["metadata"])), 500)
        event = self.e.db.execute(
            "SELECT data FROM events WHERE kind='dependency.review_required' AND entity=? ORDER BY seq DESC LIMIT 1",
            (source,)).fetchone()
        data = loads(event[0])
        self.assertEqual(data["affected_root"], source)
        self.assertEqual(data["affected_count"], affected_count)
        self.assertNotIn("affected", data)
        self.assertLess(len(event[0]), 500)

    def assert_affected_rows(self, cause, expected):
        actual = {r[0] for r in self.e.db.execute("SELECT target FROM alerts WHERE source=?", (cause,))}
        self.assertEqual(actual, set(expected))

    def test_withdraw_420_dependents_keeps_all_alerts_and_recipient(self):
        source, children = self.family()
        notice = self.e.correct("s-a", self.key(), source, "withdraw", "The claimed bound is incorrect")["id"]
        self.assertEqual(self.e._msg(source)["lifecycle"], "withdrawn")
        self.assert_bounded_notice(notice, source, 421)
        self.assert_affected_rows(notice, [source, *children])
        self.assertIsNotNone(self.row(notice, "b"))
        self.assertTrue(self.e._provenance(children[-1]))

    def test_challenge_420_dependents_preserves_source_and_idempotency(self):
        source, children = self.family()
        key = self.key()
        first = self.e.correct("s-c", key, source, "challenge", "A boundary case needs verification")
        count = self.e.db.execute("SELECT count(*) FROM messages").fetchone()[0]
        second = self.e.correct("s-c", key, source, "challenge", "A boundary case needs verification")
        self.assertEqual(first, second)
        self.assertEqual(count, self.e.db.execute("SELECT count(*) FROM messages").fetchone()[0])
        self.assertEqual(self.e._msg(source)["lifecycle"], "stored")
        self.assert_bounded_notice(first["id"], source, 421)
        self.assert_affected_rows(first["id"], [source, *children])

    def test_revision_420_dependents_emits_bounded_system_correction(self):
        source, children = self.family()
        revision = self.e.revise("s-a", self.key(), source, {
            "title": "Revised result", "body": "The guarantee now includes a missing hypothesis.",
            "scopes": ["stable"], "metadata": {"assumptions": "The missing hypothesis"}})
        notice = self.e.db.execute("SELECT id FROM messages WHERE kind='correction' ORDER BY seq DESC LIMIT 1").fetchone()[0]
        self.assertEqual(self.e._msg(source)["lifecycle"], "superseded")
        self.assert_bounded_notice(notice, source, 421)
        self.assert_affected_rows(revision["id"], [source, *children])
        self.assertEqual(self.e._msg(notice)["metadata"]["cause"], revision["id"])
        self.assertIsNotNone(self.row(notice, "b"))

    def test_provenance_drift_420_dependents_notifies_once(self):
        (self.root / "proof.md").write_text("Original proof")
        source, children = self.family(evidence=["proof.md"])
        (self.root / "proof.md").write_text("Changed proof")
        result = self.e.check_provenance("s-a", source, notify=True)
        notice = result["notice"]["id"]
        self.assert_bounded_notice(notice, source, 421)
        self.assert_affected_rows(notice, [source, *children])
        self.assertTrue(any(p["reason"] == "CONTENT_CHANGED" for p in result["warnings"]))
        self.assertEqual(self.e.check_provenance("s-a", source, notify=True)["notice"]["id"], notice)

    def test_transitive_current_use_is_critical_but_ordinary_recipient_is_not(self):
        source = self.publish(to={"b": "source recipient", "d": "source recipient"})["id"]
        intermediate = self.publish(to={}, depends_on=[source])["id"]
        leaf = self.publish(to={}, depends_on=[intermediate])["id"]
        self.e.use("s-b", leaf, "counterexample-C")
        self.protect("b")
        self.protect("d")
        result = self.e.correct("s-c", self.key(), source, "challenge", "Check the ancestor result")
        message = self.e._msg(result["id"])
        # The immediate publish result is evaluated before alerts are persisted.
        returned = {r["agent"]: r for r in result["recipients"]}
        self.assertEqual(returned["b"]["reason"], "CURRENT_DEPENDENCY_REVIEW")
        self.assertEqual(self.e.admission("b", message)["priority"], 0)
        self.assertEqual(self.e.admission("d", message)["state"], "deferred")
        self.assert_affected_rows(message["id"], [source, intermediate, leaf])

    def test_explicit_focus_dependency_receives_revision_correction(self):
        source = self.publish(to={})["id"]
        leaf = self.publish(to={}, depends_on=[source])["id"]
        self.protect("b", dependencies=[leaf])
        self.e.revise("s-a", self.key(), source, {
            "title": "Corrected source", "body": "Restricted domain", "scopes": ["stable"]})
        notice = self.e.db.execute("SELECT id FROM messages WHERE kind='correction' ORDER BY seq DESC LIMIT 1").fetchone()
        self.assertIsNotNone(notice)
        self.assertIsNotNone(self.row(notice[0], "b"))
        self.assertEqual(self.e.admission("b", self.e._msg(notice[0]))["priority"], 0)

    def test_user_note_revision_flags_transitive_current_use(self):
        note = self.note("b")["id"]
        intermediate = self.publish(to={}, depends_on=[note])["id"]
        leaf = self.publish(to={}, depends_on=[intermediate])["id"]
        self.e.use("s-b", leaf, "counterexample-C")
        self.protect("b")
        revision = self.e.note(self.key(), {"title": "Updated advice", "body": "Please disregard the earlier parameter.",
            "to": {"b": "same note recipient"}}, replaces=note)
        notice = self.e.db.execute("SELECT id FROM messages WHERE kind='correction' ORDER BY seq DESC LIMIT 1").fetchone()[0]
        self.assert_bounded_notice(notice, note, 3)
        self.assert_affected_rows(revision["id"], [note, intermediate, leaf])
        self.assertEqual(self.e.admission("b", self.e._msg(notice))["reason"], "CURRENT_DEPENDENCY_REVIEW")

    def test_legacy_affected_list_keeps_current_dependency_priority(self):
        source = self.publish()["id"]
        self.e.use("s-b", source, "counterexample-C")
        self.protect("b")
        # Recreate the old on-disk notice representation without changing a
        # public interface's metadata whitelist.
        with self.e.tx():
            legacy = self.e._insert("c", "agent", {"kind": "correction", "title": "Legacy correction",
                "body": "Review the existing source", "scopes": ["stable"],
                "metadata": {"affects": [source]}, "claim": "REVIEW"},
                force_to={"b": "historical registered consumer"}, internal=True)
        self.assertEqual(self.e.admission("b", self.e._msg(legacy["id"]))["priority"], 0)

    def test_ordinary_publish_and_revision_cannot_forge_impact_metadata(self):
        source = self.publish()["id"]
        for metadata in ({"affected_root": source}, {"affected_count": 500}, {"affects": [source]}):
            with self.subTest(metadata=metadata):
                before = self.e.db.execute("SELECT count(*) FROM messages").fetchone()[0]
                with self.assertRaises(CoworkError):
                    self.publish(metadata=metadata)
                with self.assertRaises(CoworkError):
                    self.e.revise("s-a", self.key(), source, {"title": "Forged correction",
                        "body": "Attempted escalation", "scopes": ["stable"], "metadata": metadata})
                self.assertEqual(before, self.e.db.execute("SELECT count(*) FROM messages").fetchone()[0])
