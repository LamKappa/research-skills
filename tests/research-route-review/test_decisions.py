#!/usr/bin/env python3
"""Check checkpoint rules against synthetic research records."""

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parents[2] / "skills" / "research-route-review"
sys.path.insert(0, str(SKILL / "scripts"))
import check_route
EXAMPLES = SKILL / "examples"


class DecisionReplay(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = (Path(temp.name) / "临时 project").resolve()
        self.root.mkdir()
        (self.root / "proof.md").write_text("原命题与核验范围\n另一个证人\n", encoding="utf-8")
        self.source = {"file": "proof.md", "line": 1}

    def point(self, name, previous=None, **changes):
        record = {
            "id": name, "route": "共同连通", "candidate": "版本一",
            "gap_id": "connect", "gap": "同一份返回能否同时连通所有需求？",
            "previous": f"log.md#{previous}" if previous else None,
            "effect": "unchanged", "evidence": [], "review": None,
            "next": {"kind": "test", "action": "核对同一原图的连接",
                     "if_holds": "继续核价", "if_fails": "舍去此推导"},
        }
        return dict(record, **changes)

    def evidence(self, *kinds):
        return [{"kind": kind, "scope": "当前陈述的量词", "source": self.source} for kind in kinds]

    def assess(self, *records):
        blocks = [f"```route-checkpoint\n{json.dumps(record, ensure_ascii=False)}\n```\n" for record in records]
        (self.root / "log.md").write_text("\n".join(blocks), encoding="utf-8")
        return check_route.assess(f"log.md#{records[-1]['id']}", self.root)

    def test_cli_checks_an_isolated_handoff(self):
        self.assess(self.point("scratch"))
        command = [sys.executable, "-B", check_route.__file__, "--project-root", str(self.root)]
        result = subprocess.run([*command, "log.md#scratch"], cwd=self.root.parent, check=True,
                                capture_output=True, encoding="utf-8")
        self.assertEqual(json.loads(result.stdout)["checkpoint"], "log.md#scratch")
        (self.root.parent / "outside.md").write_text("其他项目的原件\n", encoding="utf-8")
        record = self.point("bad", review={"file": "../outside.md", "line": 1})
        with self.assertRaises(ValueError):
            self.assess(record)
        failed = subprocess.run([*command, "log.md#bad"], cwd=self.root.parent,
                                capture_output=True, encoding="utf-8")
        self.assertNotEqual(failed.returncode, 0)
        self.assertIn("outside.md", failed.stderr)

    def test_external_symlink_when_supported(self):
        outside = self.root.parent / "outside.md"
        outside.write_text("其他项目的原件\n", encoding="utf-8")
        try:
            (self.root / "linked.md").symlink_to(outside)
        except (OSError, NotImplementedError):
            self.skipTest("当前环境不允许创建符号链接")
        with self.assertRaises(ValueError):
            self.assess(self.point("outside", review={"file": "linked.md", "line": 1}))

    def test_live_history_cannot_use_shipped_example_as_predecessor(self):
        installed = self.root / ".agents" / "skills" / "research-route-review"
        (installed / "scripts").mkdir(parents=True)
        script = installed / "scripts" / "check_route.py"
        shutil.copyfile(check_route.__file__, script)
        shutil.copyfile(SKILL / "scripts" / "provenance.py", script.parent / "provenance.py")
        shutil.copytree(EXAMPLES, installed / "examples")
        live = self.point("live", route="确定共同可用时段", gap_id="pairwise-suffices")
        live["previous"] = ".agents/skills/research-route-review/examples/handoff.md#baseline"
        block = "```route-checkpoint\n" + json.dumps(live, ensure_ascii=False) + "\n```\n"
        (self.root / "handoff.md").write_text(block, encoding="utf-8")
        result = subprocess.run([sys.executable, "-B", str(script), "--project-root", str(self.root), "--plan", "handoff.md#live"],
                                cwd=self.root, capture_output=True, encoding="utf-8")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("example and project", result.stderr)

    def test_refuted_gap_stops_this_inference(self):
        result = self.assess(self.point("a", effect="refuted", evidence=self.evidence("gap_refutation")))
        self.assertEqual(result["decision"], "Stop relying on the refuted inference")
        self.assertIsNone(result["target_claim"])
        self.assertIsNone(result["candidate_status"])

    def test_closed_gap_moves_to_the_next_obligation(self):
        first = self.point("a", effect="closed", evidence=self.evidence("gap_proof"))
        self.assertEqual(self.assess(first)["decision"], "The gap is reported closed. Check how the proof fits together")
        self.assertEqual(self.assess(first, self.point("b", "a", gap_id="cost"))["decision"], "Continue testing the key inference")
        self.assertNotEqual(self.assess(first, self.point("b", "a"))["decision"], "Continue testing the key inference")

    def test_conditional_result_and_external_analogy_cannot_close_gap(self):
        transfer = {"source": "原论文 §3", "mapping": "开设费对应共享物料", "limit": "尚缺联合报价"}
        for kind in ("regression", "conditional", "local_refutation"):
            with self.subTest(kind=kind), self.assertRaises(ValueError):
                self.assess(self.point("a", effect="closed", evidence=self.evidence(kind), transfer=transfer))
        coverage = {"before": "单项输入", "added": "所有森林输入", "remaining": "含环输入",
                    "derivation": self.source}
        done = self.assess(self.point("a", effect="narrowed", evidence=self.evidence("gap_proof"), coverage=coverage))
        self.assertEqual(done["effect"], "narrowed")
        self.assertIsNone(done["target_claim"])

    def test_gap_and_target_claims_must_be_consistent(self):
        for effect, kinds in (("unchanged", ["gap_refutation"]), ("refuted", ["gap_refutation", "gap_proof"]),
                              ("unchanged", ["target_refutation", "target_proof"])):
            with self.subTest(kinds=kinds), self.assertRaises(ValueError):
                self.assess(self.point("a", effect=effect, evidence=self.evidence(*kinds)))

    def test_conflicting_proof_and_refutation_survive_handoff(self):
        proof = self.point("a", effect="closed", evidence=self.evidence("gap_proof"))
        refutation = self.point("b", "a", effect="refuted", evidence=self.evidence("gap_refutation"))
        for records in ((proof, refutation), (proof, refutation, self.point("c", "b"))):
            result = self.assess(*records)
            self.assertEqual(result["decision"], "Conflicting conclusions for this inference. Check both sources")
            evidence = result["evidence"] + result["disputed_evidence"]
            self.assertEqual({item["kind"] for item in evidence}, {"gap_proof", "gap_refutation"})

    def test_stalled_test_needs_a_discriminating_reason(self):
        first, second = self.point("a"), self.point("b", "a")
        self.assertEqual(self.assess(first, second)["decision"], "Explain which decision this test can change")
        second["next"]["difference"] = "上轮只提出检验，尚未核对原边上的联合连通性"
        self.assertEqual(self.assess(first, second)["decision"], "Continue testing the key inference")

    def test_version_or_display_name_does_not_reset_stagnation(self):
        next_step = {"kind": "repeat", "action": "再换参数", "restart_if": "出现联合计价的新依据"}
        first = self.point("a")
        second = self.point("b", "a", candidate="版本二", route="新称呼", next=next_step)
        self.assertEqual(self.assess(first, second)["decision"], "Retire the stalled strategy")
        with self.assertRaises(ValueError):
            self.assess(first, dict(second, gap_id="renamed"))

    def test_archive_survives_handoffs_until_sourced_restart(self):
        first = self.point("a", effect="refuted", evidence=self.evidence("mechanism_refutation"),
                           next={"kind": "stop", "action": "结束固定宽度撤回", "restart_if": "发现成组释放见证"})
        second = self.point("b", "a", candidate="版本二")
        third = self.point("c", "b", candidate="版本三")
        stopped = self.assess(first, second, third)
        self.assertEqual(stopped["decision"], "Keep the strategy on hold until the restart condition is met")
        self.assertEqual(stopped["restart_condition"], "发现成组释放见证")
        third.update(gap_id="collective", restart={"reason": "本轮新增整组见证", "source": {"file": "proof.md", "line": 2}})
        result = self.assess(first, second, third)
        self.assertEqual(result["decision"], "Continue testing the key inference")
        self.assertEqual(result["restart_condition"], first["next"]["restart_if"])
        self.assertEqual(result["review_status"], "Awaiting review")
        third["restart"]["source"]["line"] = 3
        with self.assertRaises(ValueError):
            self.assess(first, second, third)

    def test_history_detects_indirect_cycle_and_missing_ancestor(self):
        first, second, third = self.point("a", "c"), self.point("b", "a"), self.point("c", "b")
        for ancestor in ("./log.md#c", "missing.md#a"):
            first["previous"] = ancestor
            with self.subTest(ancestor=ancestor), self.assertRaises(ValueError):
                self.assess(first, second, third)

    def test_frozen_counterexample_stays_with_its_version(self):
        first = self.point("a", evidence=self.evidence("candidate_refutation"))
        later = self.assess(first, self.point("b", "a"))
        self.assertTrue(later["candidate_status"])
        self.assertEqual(later["prior_candidate_refutations"], first["evidence"])
        self.assertIsNone(self.assess(first, self.point("b", "a", candidate="版本二"))["candidate_status"])

    def test_new_source_line_and_receipt_are_checked(self):
        first = self.point("a", evidence=self.evidence("target_proof"))
        result = self.assess(first)
        self.assertEqual(result["review_status"], "Awaiting review")
        self.assertEqual(result["decision"], "Check the claim and its quantifiers against the original goal")
        first["review"] = {"file": "proof.md", "line": 3}
        with self.assertRaises(ValueError):
            self.assess(first)
        first["review"]["line"] = 2
        self.assertIn("Review attached", self.assess(first)["review_status"])


if __name__ == "__main__":
    unittest.main()
