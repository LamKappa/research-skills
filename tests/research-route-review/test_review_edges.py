"""Independent policy checks against an unmodified or staged release, with synthetic files only."""

from pathlib import Path
import json, os, sys, unittest, tempfile, io, subprocess, contextlib
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "skills" / "research-route-review" / "scripts"))
import check_route as audit

SCRIPTS = Path(audit.__file__).resolve().parent


class RouteCases(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.r = Path(tmp.name).resolve()
        (self.r / "proof.md").write_text(
            "已验证第一组。\n第二组另有构造。\n第三组反例。\n实测回执。\n", encoding="utf-8"
        )

    def row(self, key, prior=None, **more):
        r = dict(
            id=key,
            previous=("case.md#" + prior if prior else None),
            route="共同见证",
            candidate="A",
            gap_id="first",
            gap="是否存在统一选择？",
            effect="unchanged",
            evidence=[],
            review=None,
            next=dict(kind="test", action="核对选取与代价", if_holds="继续验证", if_fails="更换路线"),
        )
        r.update(more)
        return r

    def ref(self, line, **other):
        return dict(file="proof.md", line=line, **other)

    def ev(self, kind, line, **kwargs):
        return dict(kind=kind, scope="合成输入限定范围", source=self.ref(line, **kwargs))

    def log(self, *rows, path="case.md", sep="\n", bom=False):
        file = self.r / path
        file.parent.mkdir(exist_ok=True, parents=True)
        text = "".join(
            "```route-checkpoint\n" + json.dumps(row, ensure_ascii=False) + "\n```\n" for row in rows
        )
        file.write_bytes((b"\xef\xbb\xbf" if bom else b"") + text.replace("\n", sep).encode())
        return file

    def check(self, key="a"):
        return audit.assess("case.md#" + key, self.r)

    def test_crlf_sibling_is_not_invisible(self):
        self.log(self.row("a"))
        self.log(self.row("b"), path="peer.md", sep="\r\n")
        self.assertEqual(self.check()["建议动作"], "review")

    def test_utf8_bom_first_checkpoint(self):
        self.log(self.row("a"), sep="\r\n", bom=True)
        self.assertEqual(self.check()["建议动作"], "continue")

    def test_duplicate_fields_cannot_release_work(self):
        p = self.log(self.row("a"))
        p.write_text(p.read_text().replace('"kind": "test"', '"kind":"stop", "kind": "test"'))
        with self.assertRaises(ValueError):
            self.check()

    def test_duplicate_evidence_key_rejected(self):
        p = self.log(self.row("a", evidence=[self.ev("regression", 1)]))
        p.write_text(p.read_text().replace('"line": 1', '"line":3,"line":1'))
        with self.assertRaises(ValueError):
            self.check()

    def test_final_line_of_range_shown_in_plan(self):
        self.log(
            self.row(
                "a",
                evidence=[self.ev("gap_proof", 1, end_line=2)],
                effect="narrowed",
                coverage={"before": "H", "added": "K", "remaining": "Q", "derivation": self.ref(2)},
                review=self.ref(4),
            )
        )
        text = io.StringIO()
        with contextlib.redirect_stdout(text):
            audit.print_plan(self.check())
        self.assertIn("1–2", text.getvalue())
        self.assertIn("新增推导", text.getvalue())
        self.assertIn("剩余", text.getvalue())

    def test_candidate_all_prior_counterexamples_kept(self):
        self.log(
            self.row("a", evidence=[self.ev("candidate_refutation", 1)]),
            self.row("b", "a", evidence=[self.ev("candidate_refutation", 2)]),
            self.row("c", "b"),
        )
        self.assertEqual([r["source"]["line"] for r in self.check("c")["沿用的候选反证"]], [1, 2])

    def test_candidate_change_not_poisoned(self):
        self.log(
            self.row("a", evidence=[self.ev("candidate_refutation", 1)]), self.row("b", "a", candidate="B")
        )
        self.assertIsNone(self.check("b")["冻结候选处置"])

    def test_padded_kind_cannot_credit_recycled_proof(self):
        self.log(
            self.row("a", evidence=[self.ev("conditional", 1)]),
            self.row("b", "a", effect="closed", evidence=[self.ev(" gap_proof ", 1)], review=self.ref(4)),
        )
        result = self.check("b")
        self.assertEqual(result["关键缺口影响"], "unchanged")
        self.assertNotEqual(result["建议动作"], "continue")

    def test_opposing_target_claims_kept_separate_from_gap(self):
        self.log(
            self.row("a", evidence=[self.ev("target_proof", 1)]),
            self.row("b", "a", evidence=[self.ev("target_refutation", 3)]),
            self.row(
                "c",
                "b",
                next=dict(
                    kind="test",
                    action="只换新推导",
                    difference="改测试对象",
                    if_holds="可用",
                    if_fails="弃用",
                ),
            ),
        )
        for key in ("b", "c"):
            x = self.check(key)
            self.assertEqual(x["建议动作"], "review")
            self.assertIn("冲突", x["原命题主张"])
            self.assertEqual(
                {r["kind"] for r in x["本轮证据"] + x["前序争议证据"]}, {"target_proof", "target_refutation"}
            )

    def test_unchanged_claims_do_not_turn_into_target_refutation(self):
        self.log(self.row("a", effect="refuted", evidence=[self.ev("gap_refutation", 3)]))
        self.assertIsNone(self.check()["原命题主张"])

    def test_gap_conflict_retains_both_refutations(self):
        self.log(
            self.row("a", effect="closed", evidence=[self.ev("gap_proof", 1)]),
            self.row("b", "a", effect="refuted", evidence=[self.ev("gap_refutation", 2)]),
            self.row("c", "b", effect="refuted", evidence=[self.ev("gap_refutation", 3)]),
            self.row("d", "c"),
        )
        d = self.check("d")
        self.assertEqual(sorted(i["source"]["line"] for i in d["前序争议证据"]), [1, 2, 3])

    def test_nested_project_markdown_not_ignored(self):
        self.log(self.row("a"))
        self.log(self.row("b"), path="working/sub/peer.md")
        self.assertEqual(self.check()["建议动作"], "review")

    def test_truncation_not_silent(self):
        self.log(self.row("a"))
        (self.r / "truncated.md").write_text('```route-checkpoint\n{"id":"b"')
        x = self.check()
        self.assertEqual(x["建议动作"], "review")
        self.assertIn("truncated.md", " ".join(x["待核原因"]))

    def test_revisit_after_edit_must_reread(self):
        self.log(self.row("a", evidence=[self.ev("conditional", 1)]))
        d = self.check()["本次快照"]
        (self.r / "proof.md").write_text("实际修订第一组。\n")
        self.assertNotEqual(self.check()["本次快照"], d)

    def test_unreadable_directory_does_not_prove_no_peer(self):
        self.log(self.row("a"))
        blocked = self.r / "more"
        blocked.mkdir()
        real = os.scandir

        def unavailable(path):
            if Path(path) == blocked:
                raise PermissionError(13, "denied", str(path))
            return real(path)

        with patch.object(os, "scandir", side_effect=unavailable):
            result = self.check()
            self.assertEqual(result["建议动作"], "review")
            self.assertIn("more", " ".join(result["待核原因"]))

    def test_blank_difference_is_not_evidence(self):
        self.log(
            self.row(
                "a", next=dict(kind="test", action="test", if_holds="保持 不变", if_fails="保持   不变")
            )
        )
        with self.assertRaises(ValueError):
            self.check()

    def test_brief_preserves_actions_and_original_claims(self):
        self.log(
            self.row(
                "a",
                effect="narrowed",
                evidence=[self.ev("gap_proof", 1, end_line=2)],
                coverage={"before": "H", "added": "K", "remaining": "Q", "derivation": self.ref(2)},
            )
        )
        cmd = [sys.executable, "-B", SCRIPTS / "check_route.py", "--project-root", str(self.r), "case.md#a"]

        def call(*opts):
            return subprocess.run([*cmd, *opts], cwd=self.r, capture_output=True, check=True, timeout=20)

        full = call()
        short = call("--brief")
        a = json.loads(full.stdout)
        b = json.loads(short.stdout)
        self.assertEqual({k: v for k, v in a.items() if v is not None and v != [] and v != ""}, b)
        self.assertLess(len(short.stdout), len(full.stdout))

    def test_snapshot_rejects_in_call_changes(self):
        self.log(self.row("a", evidence=[self.ev("conditional", 1)]))
        engine = audit
        real = engine.route_decision

        def changing(*args):
            (self.r / "proof.md").write_text("材料在本轮中被替换。\n")
            return real(*args)

        with patch.object(engine, "route_decision", side_effect=changing):
            with self.assertRaisesRegex(ValueError, "原件"):
                self.check()

    def test_split_utf8_fence_across_read_buffer(self):
        self.log(self.row("a"))
        p = self.log(self.row("b"), path="peer.md")
        p.write_bytes(b"x" * ((1 << 20) - 7) + b"\n" + p.read_bytes())
        self.assertEqual(self.check()["建议动作"], "review")

    def test_evidence_memo_scoped_to_call(self):
        self.log(self.row("a", evidence=[self.ev("conditional", 1), self.ev("regression", 1)]))
        called = []
        old = Path.open

        def probe(p, *args, **kw):
            if p == self.r / "proof.md" and kw.get("encoding") == "utf-8":
                called.append(str(p))
            return old(p, *args, **kw)

        with patch.object(Path, "open", probe):
            self.check()
            self.check()
        self.assertEqual(len(called), 2)

    def test_shared_sibling_cannot_advance_on_copy(self):
        a = self.row("a")
        first = self.row("p", "a", effect="closed", evidence=[self.ev("gap_proof", 1)])
        sibling = self.row(
            "s",
            "a",
            effect="narrowed",
            evidence=[self.ev("gap_proof", 1)],
            coverage={"before": "empty", "added": "copied", "remaining": "Q", "derivation": self.ref(1)},
        )
        self.log(a, first, sibling)
        r = self.check("s")
        self.assertEqual(r["关键缺口影响"], "unchanged")
        self.assertEqual(r["建议动作"], "review")
        sibling["coverage"]["derivation"] = self.ref(2)
        self.log(a, first, sibling)
        self.assertEqual(self.check("s")["关键缺口影响"], "narrowed")


if __name__ == "__main__":
    unittest.main(verbosity=2)
