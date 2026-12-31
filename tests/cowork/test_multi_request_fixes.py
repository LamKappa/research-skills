from pathlib import Path
import importlib.util
import json
import subprocess
import sys
from helpers import ProjectCase, ROOT
from cowork_next.common import CoworkError


class MultiRequestFixTests(ProjectCase):
    def test_aggregated_requester_receives_normal_thread_reply(self):
        request = self.request(request_key="shared-question")
        joined = self.request("b", request_key="shared-question")
        self.assertEqual(request["id"], joined["id"])
        reply = self.e.reply("s-d", self.key(), request["id"], "Same-thread clarification for all actual requesters")
        self.assertIsNotNone(self.row(reply["id"], "a"))
        self.assertIsNotNone(self.row(reply["id"], "b"))
        self.assertIsNone(self.row(reply["id"], "c"))
        self.assertIsNone(self.row(reply["id"], "b")["read_at"])

    def test_status_is_readonly_and_each_confirmation_is_independent(self):
        request = self.request(request_key="shared-status")
        self.request("b", request_key="shared-status")
        self.e.open_message("s-d", request["id"])
        answer = self.e.respond("s-d", self.key(), request["id"], "answer", "The exact rule and both required boundary conditions")
        before = "\n".join(self.e.db.iterdump())
        status = self.e.request_status(request["id"])
        self.assertEqual(status["pending_waiters"], 2)
        self.assertTrue(all(w["answer_read_at"] is None for w in status["waiters"]))
        self.assertEqual(before, "\n".join(self.e.db.iterdump()))
        with self.assertRaises(CoworkError):
            self.e.resolve("s-a", request["id"], "must read first")
        self.e.open_message("s-a", answer["reply"])
        self.e.resolve("s-a", request["id"], "my own dependency checked")
        status = self.e.request_status(request["id"], limit=1)
        self.assertEqual(status["state"], "response_proposed")
        self.assertEqual(status["pending_waiters"], 1)
        self.assertEqual(status["next_offset"], 1)
        second = self.e.request_status(request["id"], cursor=status["next_cursor"], limit=1)["waiters"][0]
        self.assertFalse(second["dependency_closed"])
        self.assertIsNone(second["answer_read_at"])
        self.e.open_message("s-b", answer["reply"])
        self.e.resolve("s-b", request["id"], "independently verified")
        self.assertEqual(self.e.request_status(request["id"])["state"], "resolved")

    def test_cli_request_status_changes_no_receipts_or_events(self):
        request = self.request()
        before = "\n".join(self.e.db.iterdump())
        result = subprocess.run([sys.executable, "-B", str(ROOT / "scripts/cowork.py"), "--root", str(self.root),
                                 "request-status", "--id", request["id"]], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertTrue(json.loads(result.stdout)["result"]["readonly"])
        self.assertEqual(before, "\n".join(self.e.db.iterdump()))

    def test_routing_moves_with_needs_instead_of_project_membership(self):
        self.e.checkpoint("s-a", 1, {"scopes": ["source"], "needs": [], "offers": ["transfer"]})
        self.e.checkpoint("s-b", 1, {"scopes": ["target-b"], "needs": ["transfer"]})
        self.e.checkpoint("s-c", 1, {"scopes": ["isolated"], "needs": []})
        self.e.checkpoint("s-d", 1, {"scopes": ["target-d"], "needs": []})
        first = self.publish(scopes=["source"], tags=["transfer"])
        self.assertEqual([r["agent"] for r in first["recipients"]], ["b"])
        self.e.checkpoint("s-b", 2, {"needs": []})
        self.e.checkpoint("s-d", 2, {"needs": ["transfer"]})
        second = self.publish(scopes=["source"], tags=["transfer"])
        self.assertEqual([r["agent"] for r in second["recipients"]], ["d"])

    def test_audit_roles_are_discovered_from_project_config(self):
        spec = importlib.util.spec_from_file_location("audit_multi", Path(__file__).resolve().parent / 'session_probe.py')
        audit = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(audit)
        (self.root / ".codex").mkdir()
        (self.root / ".codex/hooks.json").write_text("{}")
        run = self.root / "audit"
        plan = audit.initialize(run, self.root, 0, 1)
        self.assertEqual(set(plan["roles"]), set("abcd"))
        audit.checkpoint(run, "c", "test", [], "real third participant")
        self.assertEqual(audit.report(run, "c")["windows"], 1)
        with self.assertRaises(ValueError):
            audit.checkpoint(run, "../../escape", "bad", [], "no write")

    def test_audit_encodes_configured_role_in_single_filename(self):
        spec = importlib.util.spec_from_file_location("audit_role_path", Path(__file__).resolve().parent / 'session_probe.py')
        audit = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(audit)
        (self.root / ".codex").mkdir()
        (self.root / ".codex/hooks.json").write_text("{}")
        config = self.root / "cowork/project.toml"
        config.write_text(config.read_text().replace('id = "c"', 'id = "peer/group"'))
        run = self.root / "audit"
        audit.initialize(run, self.root, 0, 1)
        audit.checkpoint(run, "peer/group", "test", [], "valid configured identity")
        self.assertTrue((run / "peer%2Fgroup-windows.jsonl").is_file())
        self.assertFalse((run / "peer").exists())
