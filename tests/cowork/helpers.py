from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2] / "skills" / "cowork"
sys.path.insert(0, str(ROOT / "src"))
from cowork_next.engine import Engine

CONFIG = '''[project]
name = "test project"
goal_ref = "GOAL.md"
[[agents]]
id = "a"
role = "stable analysis"
goal_ref = "GOAL.md"
[[agents]]
id = "b"
role = "independent analysis"
goal_ref = "GOAL.md"
[[agents]]
id = "c"
role = "experimental exploration"
goal_ref = "GOAL.md"
[[agents]]
id = "d"
role = "artifact architect"
goal_ref = "GOAL.md"
[hot]
maintainer = "d"
[modules]
gate = true
[policy]
check_interval_seconds = 0
gate_after_checkpoints = 2
'''

class Clock:
    def __init__(self): self.value = 2000000000.0
    def __call__(self): return self.value
    def step(self, seconds=20): self.value += seconds

class ProjectCase(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name).resolve()
        (self.root / "cowork").mkdir()
        (self.root / "cowork/project.toml").write_text(CONFIG)
        (self.root / "GOAL.md").write_text("Fixed project goal. No message is allowed to modify this file.")
        self.clock = Clock()
        Engine.initialize(self.root, CONFIG)
        self.e = Engine(self.root, clock=self.clock)
        for aid in "abcd":
            self.e.record_hook("s-" + aid, "SessionStart", origin="fixture")
            self.e.join("s-" + aid, aid)
            self.e.checkpoint("s-" + aid, 0, {"scopes": ["experimental"] if aid == "c" else (["stable", "experimental"] if aid == "d" else ["stable"]),
                "needs": [], "offers": [], "questions": [], "summary": "Initial work"})
        self.n = 0
    def tearDown(self):
        self.e.close()
        self.temp.cleanup()
    def key(self):
        self.n += 1
        return f"key-{self.n}"
    def publish(self, author="a", **kwargs):
        data = {"title": "A discovery", "summary": "Scoped observation", "body": "Details and conditions", "scopes": ["stable"]}
        data.update(kwargs)
        return self.e.publish("s-" + author, self.key(), data)
    def note(self, target="d", **kwargs):
        data = {"title": "Reference advice", "body": "Consider another parameter; this is not a Goal change.", "to": {target: "specific user suggestion"}}
        data.update(kwargs)
        return self.e.note(self.key(), data)
    def protect(self, target="d", **kwargs):
        r = self.e.db.execute("SELECT rev FROM focus WHERE agent=?", (target,)).fetchone()
        data = {"mode": "protected", "task": "counterexample-C", "phase": "verify cost", "scopes": ["counterexample-C"], "reason": "important user-requested verification", "progress": "starting"}
        data.update(kwargs)
        return self.e.set_focus(target, r[0] if r else 0, data)
    def release(self, target="d"):
        r = self.e.db.execute("SELECT rev FROM focus WHERE agent=?", (target,)).fetchone()
        return self.e.set_focus(target, r[0] if r else 0, {"mode": "open", "reason": "stage completed", "progress": "verification documented"}, session="s-" + target)
    def request(self, author="a", target="d", typ="collaboration", **kwargs):
        data = {"target": target, "type": typ, "request_key": self.key(), "question": "Please calculate this explicitly specified instance.",
                "criteria": "Provide the resulting cost and reproducible calculation", "blocker": "needed to compare a candidate design", "scopes": ["experimental"]}
        data.update(kwargs)
        return self.e.request("s-" + author, self.key(), data)
    def object(self, oid="stable", owner="d"):
        p = self.root / "research" / (oid + ".md")
        p.parent.mkdir(exist_ok=True)
        p.write_text("Precise definition of " + oid)
        return self.e.register_object("s-" + owner, oid, "algorithm", "Definition", [str(p.relative_to(self.root))])
    def row(self, mid, target):
        return self.e.db.execute("SELECT * FROM deliveries WHERE message=? AND agent=?", (mid, target)).fetchone()
