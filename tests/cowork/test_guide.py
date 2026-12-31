"""Exercise the published English guide as data in the offline fixture."""
import json
from pathlib import Path
import re
import tempfile
import unittest

from helpers import Engine, ROOT


class GuideTest(unittest.TestCase):
    def test_work_card_finding_and_question_are_usable(self):
        text = (ROOT / "references/CLI.md").read_text(encoding="utf-8")
        work, finding, question, focus = map(json.loads, re.findall(r"```json\n(.*?)\n```", text, re.S))
        config = (ROOT / "examples/pair.toml").read_text(encoding="utf-8")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            (root / "cowork").mkdir()
            (root / "cowork/project.toml").write_text(config, encoding="utf-8")
            (root / "GOAL.md").write_text("Choose a day.")
            Engine.initialize(root, config)
            with Engine(root) as engine:
                for name in ("author", "reviewer"):
                    engine.record_hook("fixture-" + name, "SessionStart", origin="fixture")
                    engine.join("fixture-" + name, name)
                session = "fixture-author"
                self.assertTrue(engine.checkpoint(session, 0, work)["changed"])
                self.assertTrue(engine.preview_publish(session, finding)["can_publish"])
                message = engine.publish(session, "witness-01", finding)
                self.assertEqual(message["recipients"][0]["agent"], "reviewer")
                request = engine.request(session, "question-01", question)
                self.assertTrue(request["id"])
                self.assertEqual(engine.set_focus("author", 0, focus, session=session)["rev"], 1)
