import importlib.util
import json
from pathlib import Path
import tempfile
from unittest import mock
from helpers import ProjectCase, ROOT

spec = importlib.util.spec_from_file_location("p6_audit", Path(__file__).resolve().parent / 'session_probe.py')
audit = importlib.util.module_from_spec(spec)
spec.loader.exec_module(audit)


class P6FixTests(ProjectCase):
    def test_structured_invitation_can_be_assessed_without_body_or_receipt(self):
        rid = self.request(object="document-D", question="DO_NOT_INJECT_BODY", criteria="DO_NOT_INJECT_CRITERIA")["id"]
        output = self.e.sync("s-d")["text"]
        self.assertIn(rid, output)
        self.assertIn("request_type=collaboration object=document-D state=proposed", output)
        self.assertIn("scopes=document-D,experimental", output)
        self.assertNotIn("DO_NOT_INJECT", output)
        self.assertIsNone(self.row(rid, "d")["read_at"])
        self.assertEqual(self.e.db.execute("SELECT state FROM requests WHERE id=?", (rid,)).fetchone()[0], "proposed")

    def test_protected_invitation_hides_structured_object_as_well(self):
        self.protect()
        rid = self.request(object="secret-document-D")["id"]
        output = self.e.sync("s-d")["text"]
        self.assertNotIn(rid, output)
        self.assertNotIn("secret-document-D", output)
        self.release()
        self.assertIn("object=secret-document-D", self.e.sync("s-d")["text"])

    def test_runtime_report_cannot_pass_on_elapsed_alone_and_tampered_plan_fails(self):
        for role in ["receiver", "sender"]:
            (self.root / "goals").mkdir(exist_ok=True)
            (self.root / "goals" / (role + ".md")).write_text("Fixed goal")
        (self.root / ".codex").mkdir()
        (self.root / ".codex/hooks.json").write_text("{}")
        with tempfile.TemporaryDirectory() as temp:
            run = Path(temp) / "run"
            with mock.patch.object(audit.time, "time", return_value=1000):
                audit.initialize(run, self.root, 1200, 2)
                audit.checkpoint(run, "a", "start", [], "normal tool")
                with self.assertRaises(ValueError):
                    audit.checkpoint(run, "a", "early", [], "too soon")
            with mock.patch.object(audit.time, "time", return_value=2300):
                audit.checkpoint(run, "a", "end", [], "normal tool")
                result = audit.report(run, "a")
                self.assertTrue(result["gates"]["duration"])
                self.assertFalse(result["runtime_gates_pass"])
                self.assertFalse(result["gates"]["automatic_continuations"])
            with self.assertRaises(FileExistsError):
                audit.initialize(run, self.root, 0, 1)
            (run / "plan.json").write_text("{}")
            with self.assertRaises(ValueError):
                audit.load_plan(run)
