import hashlib
from pathlib import Path
from unittest.mock import patch

from helpers import ProjectCase
from cowork_next.common import dumps


class ProvenanceCostTests(ProjectCase):
    def count_reads(self, action):
        opened = []
        original = Path.open

        def counted(path, mode="r", *args, **kwargs):
            if mode == "rb":
                opened.append(path)
            return original(path, mode, *args, **kwargs)

        with patch.object(Path, "open", counted):
            result = action()
        return result, opened

    def shared_sources(self):
        path = self.root / "proof.md"
        path.write_text("The shared evidence")
        refs = [f"proof.md#claim-{i}" for i in range(16)]
        self.e.register_object("s-d", "shared", "definition", "Shared definition", refs)
        root = self.publish(to={}, scopes=["shared"], evidence=refs, body="a" * 64000)["id"]
        child = self.publish(to={}, scopes=["shared"], evidence=refs,
                             depends_on=[root], body="b" * 64000)["id"]
        return path, refs, root, child

    def test_one_hash_for_anchors_ancestors_and_objects_without_bodies(self):
        path, _, _, child = self.shared_sources()
        statements = []
        self.e.db.set_trace_callback(statements.append)
        try:
            warnings, opened = self.count_reads(lambda: self.e._provenance(child))
        finally:
            self.e.db.set_trace_callback(None)
        self.assertEqual(warnings, [])
        self.assertEqual(opened, [path])
        queries = [sql for sql in statements if "FROM messages" in sql]
        self.assertEqual(len(queries), 2)
        self.assertTrue(all("body" not in sql and "SELECT *" not in sql for sql in queries))

    def test_drift_retains_each_anchor_and_owner_warning_and_rechecks_next_call(self):
        path, refs, root, child = self.shared_sources()
        warnings, opened = self.count_reads(lambda: self.e._provenance(child))
        self.assertEqual(warnings, [])
        self.assertEqual(opened, [path])
        path.write_text("Changed shared evidence")
        warnings, opened = self.count_reads(lambda: self.e._provenance(child))
        self.assertEqual(opened, [path])
        expected = {(owner, identity, ref) for owner, identity in
                    (("message", root), ("message", child), ("object", "shared")) for ref in refs}
        actual = {(owner, warning[owner], warning["ref"]) for warning in warnings
                  for owner in ("message", "object") if owner in warning}
        self.assertEqual(actual, expected)
        self.assertEqual(len(warnings), 48)
        self.assertTrue(all(warning["reason"] == "CONTENT_CHANGED" for warning in warnings))

    def test_each_reference_compares_its_own_expected_digest(self):
        path = self.root / "proof.md"
        path.write_text("Original evidence")
        mid = self.publish(to={}, evidence=["proof.md#old", "proof.md#new"])["id"]
        manifest = self.e._msg(mid, metadata_only=True)["evidence"]
        changed = b"Later evidence"
        manifest[1]["sha256"] = hashlib.sha256(changed).hexdigest()
        manifest[1]["size"] = len(changed)
        # Represent two historical expectations of one physical file.
        self.e.db.execute("UPDATE messages SET evidence=? WHERE id=?", (dumps(manifest), mid))
        path.write_bytes(changed)
        warnings, opened = self.count_reads(lambda: self.e._provenance(mid))
        self.assertEqual(opened, [path])
        self.assertEqual(warnings, [{"message": mid, "ref": "proof.md#old", "reason": "CONTENT_CHANGED"}])
        path.write_text("Original evidence")
        warnings, opened = self.count_reads(lambda: self.e._provenance(mid))
        self.assertEqual(opened, [path])
        self.assertEqual(warnings, [{"message": mid, "ref": "proof.md#new", "reason": "CONTENT_CHANGED"}])

    def test_cached_path_still_rejects_intervening_change(self):
        path = self.root / "proof.md"
        path.write_text("Original evidence")
        mid = self.publish(to={}, evidence=["proof.md#first", "proof.md#second"])["id"]
        capture = self.e._capture_evidence
        calls = 0

        def change_between_references(refs, **kwargs):
            nonlocal calls
            result = capture(refs, **kwargs)
            calls += 1
            if calls == 1:
                path.write_text("Changed between references")
            return result

        with patch.object(self.e, "_capture_evidence", side_effect=change_between_references):
            warnings, opened = self.count_reads(lambda: self.e._provenance(mid))
        self.assertEqual(opened, [path])
        self.assertEqual(len(warnings), 1)
        self.assertEqual(warnings[0]["ref"], "proof.md#second")
        self.assertEqual(warnings[0]["reason"], "SOURCE_UNAVAILABLE")
        self.assertIn("changed while reading", warnings[0]["detail"])

    def test_hashing_still_checks_file_state_after_read(self):
        path = self.root / "proof.md"
        path.write_text("Original evidence")
        mid = self.publish(to={}, evidence=["proof.md"])["id"]
        original_open = Path.open

        class ChangingFile:
            def __init__(self, stream):
                self.stream = stream
                self.changed = False

            def __enter__(self):
                self.stream.__enter__()
                return self

            def __exit__(self, *args):
                return self.stream.__exit__(*args)

            def read(self, size):
                chunk = self.stream.read(size)
                if chunk and not self.changed:
                    self.changed = True
                    path.write_text("Changed while the file is being read")
                return chunk

        def changing_open(target, mode="r", *args, **kwargs):
            stream = original_open(target, mode, *args, **kwargs)
            return ChangingFile(stream) if target == path and mode == "rb" else stream

        with patch.object(Path, "open", changing_open):
            warnings = self.e._provenance(mid)
        self.assertEqual(len(warnings), 1)
        self.assertEqual(warnings[0]["reason"], "SOURCE_UNAVAILABLE")
        self.assertIn("changed while reading", warnings[0]["detail"])

    def test_shared_digest_does_not_bypass_symlink_validation(self):
        path = self.root / "proof.md"
        link = self.root / "alias.md"
        path.write_text("Original evidence")
        link.write_text("Original evidence")
        mid = self.publish(to={}, evidence=["proof.md#valid", "alias.md#invalid"])["id"]
        link.unlink()
        link.symlink_to(path)
        warnings, opened = self.count_reads(lambda: self.e._provenance(mid))
        self.assertEqual(opened, [path])
        self.assertEqual(len(warnings), 1)
        self.assertEqual(warnings[0]["ref"], "alias.md#invalid")
        self.assertEqual(warnings[0]["reason"], "SOURCE_UNAVAILABLE")
        self.assertIn("symlink not allowed", warnings[0]["detail"])

    def test_metadata_projection_can_include_summary_without_body(self):
        mid = self.publish(to={}, summary="The short summary", body="The longer body")["id"]
        metadata = self.e._msg(mid, metadata_only=True)
        self.assertNotIn("body", metadata)
        self.assertNotIn("summary", metadata)
        summary = self.e._msg(mid, metadata_only=True, include_summary=True)
        self.assertEqual(summary["summary"], "The short summary")
        self.assertNotIn("body", summary)
        self.assertEqual(self.e._msg(mid)["body"], "The longer body")
