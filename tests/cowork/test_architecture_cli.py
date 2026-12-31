"""End-to-end CLI wiring for the collaboration lifecycle interfaces."""
from contextlib import redirect_stdout
from io import StringIO
import json

from helpers import ProjectCase
from cowork_next import cli


class ArchitectureCLITests(ProjectCase):
    def command(self, *args):
        stream = StringIO()
        with redirect_stdout(stream):
            code = cli.main(["--root", str(self.root), *args])
        self.assertEqual(code, 0, stream.getvalue())
        return json.loads(stream.getvalue())["result"]

    def test_answer_and_reply_cli_keep_declared_sources_in_metadata(self):
        source = self.publish(to={"b": "discussion participant"}, create_thread=True)["id"]
        rid = self.request("b", target="d")["id"]
        self.e.open_message("s-d", rid)
        answer = self.command("respond", "--session", "s-d", "--key", "cli-answer",
                              "--id", rid, "--action", "answer", "--body", "Use the declared premise.",
                              "--depends-on", source, "--depends-on", source)["reply"]
        reply = self.command("reply", "--session", "s-a", "--key", "cli-reply",
                             "--parent", source, "--body", "The conclusion uses this premise.",
                             "--depends-on", source)["id"]
        for mid in (answer, reply):
            metadata = self.command("open", "--session", "s-b", "--id", mid, "--view", "metadata")
            self.assertEqual(metadata["depends_on"], [source])
        self.assertIsNone(self.row(answer, "b")["read_at"])
        self.assertEqual(self.e.db.execute("SELECT state FROM requests WHERE id=?", (rid,)).fetchone()[0],
                         "response_proposed")

    def test_current_usage_cli_can_list_then_release_without_changing_other_users(self):
        source = self.publish(to={})["id"]
        self.e.use("s-b", source, "stable")
        self.e.use("s-c", source, "stable")
        before = "\n".join(self.e.db.iterdump())
        page = self.command("uses", "--agent", "b", "--scope", "stable", "--budget", "2000")
        self.assertEqual([item["message"] for item in page["items"]], [source])
        self.assertEqual("\n".join(self.e.db.iterdump()), before)
        released = self.command("unuse", "--session", "s-b", "--id", source, "--scope", "stable")
        self.assertTrue(released["released"])
        self.assertFalse(self.command("uses", "--agent", "b")["items"])
        self.assertEqual(self.command("uses", "--agent", "c")["items"][0]["message"], source)
        self.assertFalse(self.command("unuse", "--session", "s-b", "--id", source,
                                      "--scope", "stable")["released"])

    def test_console_overview_does_not_consume_research_state(self):
        self.request("b", target="d")
        before = "\n".join(self.e.db.iterdump())
        result = self.command("overview", "--cohort", "native", "--budget", "6000")
        self.assertEqual(result["requests"]["open"], 1)
        self.assertEqual(result["open_request_sample"]["omitted"], 0)
        self.assertEqual("\n".join(self.e.db.iterdump()), before)
