import json
from contextlib import closing
import sqlite3
from pathlib import Path
from unittest.mock import patch
from helpers import ProjectCase, CONFIG, Engine
from cowork_next.common import CoworkError, digest
from cowork_next.config import parse_config


class CoreTests(ProjectCase):
    def test_initialization_idempotent(self):
        pid = self.e.project_id
        self.assertFalse(Engine.initialize(self.root, CONFIG)["result"]["initialized"])
        self.assertEqual(pid, self.e.project_id)

    def test_configuration_has_no_fixed_four_agent_requirement(self):
        raw = CONFIG.split('[[agents]]')[0] + '[[agents]]\nid="solo"\nrole="writing"\n'
        self.assertEqual(parse_config(raw)["agents"][0]["id"], "solo")

    def test_reserved_user_is_not_agent(self):
        with self.assertRaises(CoworkError): parse_config(CONFIG.replace('id = "a"', 'id = "user"'))

    def test_unknown_configuration_fields_rejected(self):
        with self.assertRaises(CoworkError): parse_config(CONFIG + '\nunknown_policy = 4\n')

    def test_invalid_budget_rejected(self):
        with self.assertRaises(CoworkError): parse_config(CONFIG + '\nbatch_chars = 10\n')

    def test_unobserved_session_cannot_join(self):
        with self.assertRaises(CoworkError): self.e.join("imaginary", "a")

    def test_duplicate_agent_binding_rejected(self):
        self.e.record_hook("new-session", "SessionStart", origin="fixture")
        with self.assertRaises(CoworkError): self.e.join("new-session", "a")

    def test_explicit_handoff_revokes_old_session(self):
        self.e.record_hook("new-session", "SessionStart", origin="fixture")
        self.e.handoff("a", "s-a", "new-session", "close previous conversation")
        self.assertEqual(self.e.actor("new-session"), "a")
        with self.assertRaises(CoworkError): self.e.actor("s-a")

    def test_checkpoint_cas(self):
        with self.assertRaises(CoworkError): self.e.checkpoint("s-a", 0, {"summary": "stale"})
        self.assertEqual(self.e.checkpoint("s-a", 1, {"summary": "new"})["rev"], 2)

    def test_checkpoint_cannot_change_goal(self):
        before = (self.root / "GOAL.md").read_bytes()
        with self.assertRaises(CoworkError): self.e.checkpoint("s-a", 1, {"goal": "new target"})
        self.assertEqual(before, (self.root / "GOAL.md").read_bytes())

    def test_same_key_retry_same_result(self):
        data = {"title": "Idempotent", "scopes": ["stable"]}
        a = self.e.publish("s-a", "same-key", data)
        b = self.e.publish("s-a", "same-key", data)
        self.assertEqual(a, b)
        self.assertEqual(self.e.db.execute("SELECT count(*) FROM messages").fetchone()[0], 1)

    def test_same_key_different_payload_rejected(self):
        self.e.publish("s-a", "key", {"title": "First"})
        with self.assertRaises(CoworkError): self.e.publish("s-a", "key", {"title": "Changed"})

    def test_keys_scoped_to_author(self):
        a = self.e.publish("s-a", "key", {"title": "A"})
        b = self.e.publish("s-b", "key", {"title": "B"})
        self.assertNotEqual(a["id"], b["id"])

    def test_invalid_recipient_no_partial_delivery(self):
        with self.assertRaises(CoworkError): self.publish(to={"b": "valid", "missing": "invalid"})
        self.assertEqual(self.e.db.execute("SELECT count(*) FROM messages").fetchone()[0], 0)

    def test_insert_failure_rolls_back_entire_message(self):
        original = self.e.event
        def fail(kind, *args):
            if kind == "message.stored": raise OSError("injected storage fault")
            return original(kind, *args)
        with patch.object(self.e, "event", fail):
            with self.assertRaises(OSError): self.publish()
        for table in ("messages", "deliveries", "idempotency"):
            self.assertEqual(self.e.db.execute(f"SELECT count(*) FROM {table}").fetchone()[0], 0)

    def test_read_does_not_handle_or_accept(self):
        m = self.publish()
        self.e.open_message("s-b", m["id"])
        d = self.row(m["id"], "b")
        self.assertIsNotNone(d["read_at"])
        self.assertIsNone(d["handled_at"])

    def test_handle_requires_own_delivery_read(self):
        m = self.publish()
        with self.assertRaises(CoworkError): self.e.handle("s-b", m["id"], "considered", "review")
        self.e.open_message("s-c", m["id"])
        with self.assertRaises(CoworkError): self.e.handle("s-c", m["id"], "considered", "not a recipient")

    def test_handle_idempotent_but_conflict_rejected(self):
        m = self.publish()
        self.e.open_message("s-b", m["id"])
        self.e.handle("s-b", m["id"], "considered", "relevance assessed")
        self.assertTrue(self.e.handle("s-b", m["id"], "considered", "relevance assessed")["idempotent"])
        with self.assertRaises(CoworkError): self.e.handle("s-b", m["id"], "adopted", "changed")

    def test_control_character_and_oversize_rejected(self):
        for title in ("bad\x1b[2J", "x" * 161, "bad\u202e"):
            with self.subTest(title=repr(title[:10])):
                with self.assertRaises(CoworkError): self.publish(title=title)

    def test_proof_requires_evidence(self):
        with self.assertRaises(CoworkError): self.publish(claim="PROVED")

    def test_missing_or_escaping_evidence(self):
        for ref in ("missing.md", "../outside.md", "/tmp/outside.md"):
            with self.subTest(ref=ref):
                with self.assertRaises(CoworkError): self.publish(evidence=[ref])

    def test_symlink_evidence_rejected(self):
        (self.root / "link.md").symlink_to(self.root / "GOAL.md")
        with self.assertRaises(CoworkError): self.publish(evidence=["link.md"])

    def test_readonly_observation_does_not_write_receipts_or_events(self):
        self.publish()
        before = "\n".join(self.e.db.iterdump())
        with Engine(self.root, readonly=True, clock=self.clock) as obs:
            obs.inspect_state(); obs.events_since(); obs.doctor()
            with self.assertRaises(CoworkError): obs.checkpoint("s-a", 1, {"summary": "forbidden"})
        self.assertEqual(before, "\n".join(self.e.db.iterdump()))

    def test_configuration_edit_requires_explicit_apply(self):
        new = CONFIG + '\nfanout = 1\n'
        (self.root / "cowork/project.toml").write_text(new)
        with self.assertRaises(CoworkError): self.publish()
        self.assertTrue(self.e.preview_config(new)["normalized"]["policy"]["fanout"] == 1)
        self.e.apply_config(new, 1)
        self.assertEqual(len(self.publish()["recipients"]), 1)

    def test_configuration_stale_revision_rejected(self):
        with self.assertRaises(CoworkError): self.e.apply_config(CONFIG, 0)

    def test_backup_integrity_and_identity(self):
        m = self.publish()
        backup = self.e.backup()
        with closing(sqlite3.connect(backup["path"])) as db:
            self.assertEqual(db.execute("PRAGMA integrity_check").fetchone()[0], "ok")
            self.assertEqual(db.execute("SELECT id FROM messages").fetchone()[0], m["id"])
            self.assertEqual(dict(db.execute("SELECT * FROM meta"))["project_id"], self.e.project_id)

    def test_unknown_schema_not_automatically_repaired(self):
        self.e.db.execute("UPDATE meta SET value='999' WHERE key='schema'")
        with self.assertRaises(CoworkError): Engine(self.root)

    def test_root_alias_has_same_project_id(self):
        alias = self.root.parent / (self.root.name + "-alias")
        alias.symlink_to(self.root, target_is_directory=True)
        try:
            with Engine(alias) as e: self.assertEqual(e.project_id, self.e.project_id)
        finally: alias.unlink()

    def test_managed_state_symlink_rejected(self):
        self.e.close()
        actual = self.root / "cowork/.state/coordination.sqlite3"
        copy = self.root / "state-copy.sqlite3"
        actual.rename(copy); actual.symlink_to(copy)
        with self.assertRaises(CoworkError): Engine(self.root)

    def test_doctor_does_not_certify_fixture_events(self):
        status = self.e.doctor()
        self.assertEqual(status["adapter_status"], "unverified_degraded")
        self.assertFalse(status["errors"])
