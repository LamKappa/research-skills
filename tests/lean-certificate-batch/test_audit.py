"""Exercise audit scope and trust checks with synthetic reports. Never launch Lean."""
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

SKILL = Path(__file__).resolve().parents[2] / "skills" / "lean-certificate-batch"
sys.path.insert(0,str(SKILL/"scripts"))
import batch
import check_audit as audit


class Review(unittest.TestCase):
    def setUp(self):
        profile, _, _ = batch.standard_files()
        self.banner = "Lean (version 4.35.0, fixture, commit " + "a"*40 + ", Release)"
        self.pin = {**{k:profile[k] for k in batch.KEYS - {"selector","lean_commit"}},
                    "selector":"leanprover/lean4:v4.35.0","lean_commit":"a"*40}
        self.scope = {"schema":"certificate-scope/v1", "modules":["Proof","Consumer"],
                      "roots":["lemmaA","mainGoal"],"axiom_limits":{}}
        self.report = {"schema":"certificate-audit/v1", "permitted":batch.PERMITTED.copy(),
                       "modules":[{"name":"Proof","declarations":2},{"name":"Consumer","declarations":1}],
                       "roots":[{"name":"lemmaA","axioms":[]},{"name":"mainGoal","axioms":["propext"]}]}

    def log(self):
        return b"Proof diagnostics\nCERTIFICATE_AUDIT " + audit.canonical(self.report) + b"\n"

    def check(self, **kwargs):
        args = dict(receipt=self.pin,scope_bytes=audit.canonical(self.scope),log_bytes=self.log(),
                    exit_code=0,banner=self.banner)
        return audit.verify(**(args|kwargs))

    def test_accept_stricter_baseline_and_distinguish_each_root(self):
        first = self.check()
        self.report["roots"][1]["axioms"] = []
        new = self.check(baseline=first)
        self.assertEqual(new["baseline_sha256"],first["summary_sha256"])
        self.assertEqual(new["axioms_by_root"],{"lemmaA":[],"mainGoal":[]})

    def test_same_union_cannot_mask_wider_dependencies(self):
        before = self.check()
        self.report["roots"][0]["axioms"] = ["propext"]
        self.report["roots"][1]["axioms"] = []
        with self.assertRaisesRegex(ValueError,"widened"):
            self.check(baseline=before)

    def test_empty_limit_means_axiom_free(self):
        self.scope["axiom_limits"] = {"mainGoal":[]}
        with self.assertRaisesRegex(ValueError,"axiom limit"):
            self.check()

    def test_prohibited_or_extra_axiom_cannot_be_allowed_by_input(self):
        self.report["roots"][1]["axioms"].append("unapproved")
        with self.assertRaises(ValueError): self.check()
        self.scope["axiom_limits"] = {"mainGoal":["propext","unapproved"]}
        with self.assertRaises(ValueError): self.check()

    def test_duplicate_missing_and_additional_roots(self):
        original=deepcopy(self.report)
        for key in ("modules","roots"):
            for variant in ([],original[key][:-1],original[key][::-1],original[key]+[original[key][0]]):
                self.report=deepcopy(original)
                self.report[key]=variant
                with self.subTest(key=key), self.assertRaises(ValueError):
                    self.check()

    def test_empty_or_duplicate_predeclared_list(self):
        for names in ([],["a","a"],[""]):
            self.scope["roots"]=names
            with self.assertRaises(ValueError): self.check()

    def test_missing_failed_or_duplicate_results(self):
        for params in ({"log_bytes":b"no report"},{"log_bytes":self.log()*2},
                       {"log_bytes":self.log()[:-4]},{"exit_code":1},{"exit_code":False}):
            with self.assertRaises(ValueError): self.check(**params)

    def test_untrusted_baseline_or_scope_change(self):
        old=self.check()
        edited=deepcopy(old)
        edited["axioms_by_root"]["lemmaA"]=["Classical.choice"]
        with self.assertRaises(ValueError): self.check(baseline=edited)
        self.scope["axiom_limits"]={"lemmaA":[]}
        with self.assertRaises(ValueError): self.check(baseline=old)

    def test_unmatched_toolchain_or_audit_source(self):
        with self.assertRaises(ValueError):
            self.check(banner=self.banner.replace("a"*40,"b"*40))
        for field in ("sha256","audit_sha256","version"):
            bad=dict(self.pin)
            bad[field]="b"*64 if field!="version" else "v9"
            with self.assertRaises(ValueError):self.check(receipt=bad)

    def test_module_count_and_policy_are_checked(self):
        for count in [0,-1,True,"2"]:
            self.report["modules"][0]["declarations"]=count
            with self.assertRaises(ValueError):self.check()
        self.report["modules"][0]["declarations"]=2
        self.report["permitted"].append("extra")
        with self.assertRaises(ValueError):self.check()

    def test_check_cli_matches_engine(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            (root/"record.json").write_bytes(audit.canonical(self.pin))
            (root/"scope.json").write_bytes(audit.canonical(self.scope))
            (root/"Review.log").write_bytes(self.log())
            args=[sys.executable,"-IB",SKILL/"scripts/check_audit.py","--record","record.json",
                  "--scope","scope.json","--log","Review.log","--lean-version",self.banner,"--exit-code"]
            result=subprocess.run([*args,"0"],capture_output=True,cwd=root,check=True,timeout=10)
            self.assertEqual(json.loads(result.stdout),self.check())
            failure=subprocess.run([*args,"1"],capture_output=True,cwd=root,timeout=10)
            self.assertEqual(failure.returncode,1)
            self.assertFalse(failure.stdout)
