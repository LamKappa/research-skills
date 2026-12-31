import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

SRC = Path(__file__).resolve().parents[2] / "skills" / "method-cards" / "scripts"
sys.path.insert(0, str(SRC))
import cards


class Cards(unittest.TestCase):
    def setUp(self):
        tree = tempfile.TemporaryDirectory()
        self.addCleanup(tree.cleanup)
        self.temp = Path(tree.name).resolve()
        self.root = self.temp / "any name 可任取"
        self.root.mkdir()
        self.secret = self.temp / "outside.md"
        self.secret.write_text("# DO-NOT-READ", encoding="utf-8")
        self.paper = self.root / "one card.md"
        self.paper.write_text("# 方法甲\n\n固定端点，再判断。", encoding="utf-8")
        self.other = self.root / "b.md"
        self.other.write_text("# 方法乙\n\n反例反例反例", encoding="utf-8")
        self.index = self.root / "sub" / "any.md"
        self.index.parent.mkdir()
        self.index.write_text("# 索引\n- [甲](../one%20card.md#x)\n", encoding="utf-8")

    def run_cli(self, *args):
        return subprocess.run([sys.executable, "-B", SRC / "cards.py", *args],
                              text=True, capture_output=True, cwd=self.temp, timeout=10)

    def test_unknown_library_and_missing_scope_never_fall_back(self):
        for args in ([], ["--library", "missing"], ["--library", ""],
                     ["--library", self.root, "--index", "missing.md"]):
            result = self.run_cli(*args, "--term", "DO-NOT-READ")
            self.assertEqual(result.returncode, 2)
            self.assertEqual(result.stdout, "")

    def test_explicit_root_and_demo_are_disjoint(self):
        data = json.loads(self.run_cli("--library", self.root, "--term", "DO-NOT-READ").stdout)
        self.assertEqual(data["matched"], 0)
        demo = self.run_cli("--demo", "--term", "common time")
        self.assertEqual(demo.returncode, 0)
        self.assertEqual(json.loads(demo.stdout)["matched"], 2)
        self.assertNotIn(str(self.temp), demo.stdout)

    def test_search_and_digest_recheck(self):
        result = cards.lookup(self.root, ["方法", "固定端点", "方法"], limit=1)
        self.assertEqual(result["matched"], 2)
        self.assertTrue(result["more"])
        [hit] = result["hits"]
        self.assertEqual(hit["file"], "one card.md")
        self.assertEqual(cards.lookup(self.root, [], card=hit["file"], expected=hit["sha256"])["text"],
                         self.paper.read_text())
        self.paper.write_text("replacement", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "changed"):
            cards.lookup(self.root, [], card=hit["file"], expected=hit["sha256"])

    def test_two_indexes_and_scoped_open(self):
        second = self.root / "additional.md"
        second.write_text("- [乙](b.md)\n- [甲](<one card.md>)\n", encoding="utf-8")
        one = ["sub/any.md"]
        self.assertEqual(cards.lookup(self.root, ["方法"], one)["scanned"], 1)
        with self.assertRaises(ValueError):
            cards.lookup(self.root, [], one, "b.md")
        self.assertEqual(cards.lookup(self.root, ["方法"], one + [second.name])["scanned"], 2)

    def test_index_cannot_escape_or_expand_via_a_card(self):
        self.index.write_text("\n".join("- [test](" + x + ")" for x in [
            "../one%20card.md", "../../outside.md", "https://example.org", "//example.org/b.md",
            "%2e%2e/%2e%2e/outside.md", "../../x/../outside.md", "file:///outside.md", "missing.md"]))
        self.paper.write_text("# 资料\n- [another](b.md)", encoding="utf-8")
        original = cards.load
        with patch.object(cards, "load", wraps=original) as reader:
            hit = cards.lookup(self.root, ["资料"], ["sub/any.md"])
        self.assertEqual([item.args[0] for item in reader.call_args_list], [self.index, self.paper])
        self.assertEqual(hit["scanned"], 1)
        self.assertFalse(hit["complete"])

    def test_skip_hidden_oversized_and_links(self):
        (self.root / ".hidden.md").write_text("DO-NOT-READ")
        (self.root / "too big.md").write_bytes(b"x" * (cards.MAX_FILE + 1))
        (self.root / "link.md").symlink_to(self.secret)
        (self.root / "dirlink").symlink_to(self.temp, target_is_directory=True)
        result = cards.lookup(self.root, ["DO-NOT-READ"])
        self.assertEqual(result["matched"], 0)
        self.assertEqual(result["skipped"], 3)
        for name in ["link.md", ".hidden.md", "dirlink/outside.md", "../outside.md", str(self.secret)]:
            with self.subTest(name=name), self.assertRaises(ValueError):
                cards.lookup(self.root, [], card=name)

    def test_partial_results_are_explicit(self):
        (self.root / "bad.md").write_bytes(b"\xff\xfd\xfe")
        result = self.run_cli("--library", self.root, "--term", "方法")
        self.assertEqual(result.returncode, 2)
        out = json.loads(result.stdout)
        self.assertEqual(out["matched"], 2)
        self.assertFalse(out["complete"])


class WriteCards(unittest.TestCase):
    def setUp(self):
        tree = tempfile.TemporaryDirectory()
        self.addCleanup(tree.cleanup)
        self.temp = Path(tree.name).resolve()
        self.root = self.temp / "空白 library"
        self.root.mkdir()
        self.draft = self.temp / "draft.md"
        self.draft.write_text("# 示例\n\n取最晚左端点，可得共同选择。\n", encoding="utf-8")

    def invoke(self, *args, name="example.md", root=None, rc=0):
        run = subprocess.run([sys.executable, "-B", SRC / "write_card.py", "--library", root or self.root,
                              "--draft", self.draft, "--file", name, *args], capture_output=True,
                             text=True, timeout=10, cwd=self.temp)
        self.assertEqual(run.returncode, rc, run.stderr)
        if rc:
            self.assertNotIn("Traceback", run.stderr)
            return run.stderr
        return json.loads(run.stdout)

    def test_new_library_save_and_retrieve_two_ways(self):
        plan = self.invoke()
        self.assertFalse(plan["saved"])
        self.assertEqual(list(self.root.iterdir()), [])
        self.assertTrue(self.invoke("--apply", plan["plan"])["saved"])
        self.assertEqual((self.root / "example.md").read_bytes(), self.draft.read_bytes())
        for query in ("左端点", "共同选择"):
            self.assertEqual(cards.lookup(self.root, [query])["hits"][0]["file"], "example.md")
        self.invoke("--apply", plan["plan"], rc=2)
        self.assertEqual(len(list(self.root.iterdir())), 1)

    def test_revision_bound_to_prior_and_to_draft(self):
        old = self.root / "example.md"
        old.write_text("# 原卡\n\n旧说明\n")
        sha = cards.load(old)[1]
        self.invoke(rc=2)
        plan = self.invoke("--replace", sha)
        self.draft.write_text("# 修订\n\n更新范围\n")
        self.invoke("--replace", sha, "--apply", plan["plan"], rc=2)
        self.assertEqual(cards.load(old)[1], sha)
        plan = self.invoke("--replace", sha)
        old.write_text("someone else edited")
        self.invoke("--replace", sha, "--apply", plan["plan"], rc=2)
        self.assertEqual(old.read_text(), "someone else edited")
        sha = cards.load(old)[1]
        plan = self.invoke("--replace", sha)
        result = self.invoke("--replace", sha, "--apply", plan["plan"])
        self.assertEqual(result["action"], "revise")
        self.assertEqual(old.read_bytes(), self.draft.read_bytes())

    def test_invalid_targets_and_draft(self):
        (self.root / "outside").symlink_to(self.temp, target_is_directory=True)
        for name in ("../new.md", ".secret.md", "a.txt", "outside/new.md", "missing/new.md", str(self.draft)):
            self.invoke(name=name, rc=2)
        self.invoke(root=cards.SAMPLE, rc=2)
        self.draft.write_text("No heading")
        self.invoke(rc=2)
        self.assertFalse((self.temp / "new.md").exists())

    def test_plan_is_specific_to_root_and_path(self):
        other = self.temp / "other"
        other.mkdir()
        plan = self.invoke()["plan"]
        self.invoke("--apply", plan, root=other, rc=2)
        self.invoke("--apply", plan, name="other.md", rc=2)
        self.assertEqual(list(other.iterdir()), [])
        self.assertEqual(list(self.root.iterdir()), [])

    def test_empty_heading_does_not_consume_the_following_line(self):
        self.draft.write_text("#\nnot a title\nbody\n", encoding="utf-8")
        self.invoke(rc=2)

    def test_literal_backslash_zero_round_trips_but_binary_nul_is_rejected(self):
        body = "# Escape sequence\n\nUse `\\0` in the syntax.\n"
        self.draft.write_text(body, encoding="utf-8")
        new = self.invoke()
        self.invoke("--apply", new["plan"])
        self.assertEqual(cards.lookup(self.root, [], card="example.md")["text"], body)
        (self.root/"binary.md").write_bytes(b"# text\n\none\x00two")
        with self.assertRaises(ValueError):
            cards.lookup(self.root, [], card="binary.md")
        self.assertFalse(cards.lookup(self.root, ["text"])["complete"])
