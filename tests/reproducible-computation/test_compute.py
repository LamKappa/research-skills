from argparse import Namespace
from pathlib import Path
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

SKILL = Path(__file__).resolve().parents[2] / "skills/reproducible-computation"
sys.path.insert(0, str(SKILL / "scripts"))
import compute


class Computation(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.docs = self.base / "code and input"
        shutil.copytree(SKILL / "examples", self.docs)
        self.out = self.base / "实验结果"
        self.args = Namespace(program=self.docs / "squares.py", checker=self.docs / "check_squares.py",
                              input=self.docs / "input.json", out=self.out, start=1, stop=1001,
                              size=300, combine="sum-int", timeout=8, limit=None, resume=False)

    def run_job(self, **kwargs):
        return compute.calculate(Namespace(**(vars(self.args) | kwargs)))

    def test_resume_reuses_prefix_and_checks_tail(self):
        partial = self.run_job(limit=2)
        self.assertEqual(partial["next_start"], 601)
        files = [self.out / f"block-{i:05d}.json" for i in range(2)]
        self.assertFalse((self.out / "result.json").exists())
        before = [(f.stat().st_mtime_ns, f.read_bytes()) for f in files]
        report = self.run_job(resume=True)
        self.assertEqual(report["plan"], partial["plan"])
        self.assertEqual(report["result"], 333833500)
        self.assertEqual(report["check"], "passed")
        self.assertEqual(report, self.run_job(resume=True))
        self.assertEqual(before, [(f.stat().st_mtime_ns, f.read_bytes()) for f in files])
        self.assertEqual(report, compute.describe(*compute.scan(self.out, report["plan"])))
        with self.assertRaises(compute.Invalid):
            compute.scan(self.out, "0" * 64)

    def test_changed_program_input_checker_or_bounds_are_rejected(self):
        self.run_job(limit=1)
        for file in (self.args.program, self.args.input, self.args.checker):
            previous = file.read_bytes()
            file.write_bytes(previous + b"\n")
            with self.subTest(file=file.name), self.assertRaises(compute.Invalid):
                self.run_job(resume=True)
            file.write_bytes(previous)
        for kwargs in ({"start":0}, {"size":500}, {"checker":None}, {"stop":999}, {"combine":"collect"}):
            with self.subTest(kwargs=kwargs), self.assertRaises(compute.Invalid):
                self.run_job(resume=True, **kwargs)
        self.assertEqual(len(list(self.out.glob("block-*"))), 1)

    def test_checker_failure_never_yields_a_result(self):
        self.args.checker.write_text('print(1)')
        with self.assertRaisesRegex(compute.Invalid, "true"):
            self.run_job()
        self.assertFalse((self.out / "result.json").exists())
        self.assertEqual(compute.describe(*compute.scan(self.out))["status"], "partial")

    def test_wrong_block_bounds_or_gap(self):
        self.run_job()
        second = self.out / "block-00001.json"
        old = json.loads(second.read_bytes())
        old["block"]["start"] -= 1
        old["digest"] = compute.digest(compute.encode(old["block"]))
        second.write_bytes(compute.encode(old))
        with self.assertRaisesRegex(compute.Invalid, "bounds"):
            compute.scan(self.out)
        second.unlink()
        with self.assertRaisesRegex(compute.Invalid, "gap"):
            self.run_job(resume=True)

    def test_changed_result_or_extra_file(self):
        self.run_job()
        file = self.out / "result.json"
        body = json.loads(file.read_bytes())
        body["summary"]["result"] += 1
        file.write_bytes(compute.encode(body))
        with self.assertRaisesRegex(compute.Invalid, "does not match"):
            compute.scan(self.out)
        (self.out / "block-99999.json").write_text("bad")
        with self.assertRaisesRegex(compute.Invalid, "unexpected"):
            compute.scan(self.out)

    def test_verify_never_executes_or_requires_program(self):
        self.run_job()
        self.args.program.unlink()
        self.args.checker.unlink()
        self.args.input.unlink()
        before = {p.name:p.read_bytes() for p in self.out.iterdir()}
        proc = subprocess.run([sys.executable, "-B", SKILL / "scripts/compute.py", "verify", "--out", self.out],
                              capture_output=True, check=True)
        self.assertEqual(json.loads(proc.stdout)["result"], 333833500)
        self.assertEqual(before, {p.name:p.read_bytes() for p in self.out.iterdir()})

    def test_reject_inexact_and_boolean(self):
        for value in (1.0, True, "3", [0]):
            with self.subTest(value=value), self.assertRaises(compute.Invalid):
                compute.combine_values([value], "sum-int")
        for invalid in (b'{"x":1,"x":2}', b'Infinity', b'NaN', b'1e800'):
            with self.assertRaises(ValueError):
                compute.decode(invalid)

    def test_rational_reduction_and_ordered_collection(self):
        self.args.program.write_text("""import json,sys
v=json.load(sys.stdin)
print(json.dumps(str(v["stop"]-v["start"])+"/6"))""")
        result = self.run_job(checker=None, stop=8, size=3, combine="sum-rational")
        self.assertEqual(result["result"], "7/6")
        self.assertEqual(result["check"], "not_run")
        self.assertEqual(self.run_job(checker=None, stop=8, size=3, combine="collect",
                                      out=self.base / "other")["result"], ["3/6","3/6","1/6"])
        for item in ("0.3", "2/0", 0.5, "1/-2"):
            with self.assertRaises(compute.Invalid):
                compute.fraction(item)

    def test_timed_out_block_does_not_commit(self):
        self.args.program.write_text("import time\ntime.sleep(5)\nprint(1)\n")
        with self.assertRaisesRegex(compute.Invalid, "timed out"):
            self.run_job(timeout=0.05)
        self.assertEqual(set(f.name for f in self.out.iterdir()), {"plan.json"})

    def test_symlink_and_writer_lock(self):
        self.run_job(limit=1)
        with compute.writer(self.out), self.assertRaises(OSError):
            self.run_job(resume=True)
        entry = self.out / "block-00000.json"
        copy = self.base / "copy"
        entry.rename(copy)
        entry.symlink_to(copy)
        with self.assertRaises(compute.Invalid):
            self.run_job(resume=True)

    def test_empty_range_and_negative_size(self):
        for kwargs in ({"start": 1001}, {"size": -1}, {"limit":0}, {"timeout":float("nan")}):
            with self.assertRaises(compute.Invalid):
                self.run_job(**kwargs)
            self.assertFalse(self.out.exists())

    def test_small_negative_interval_matches_closed_form(self):
        self.assertEqual(self.run_job(start=-3, stop=3, size=4)["result"], 19)
