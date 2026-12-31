import json
from pathlib import Path
import subprocess
import sys
import unittest

SKILL = Path(__file__).resolve().parents[2] / "skills" / "research-route-review"
sys.path.insert(0, str(SKILL / "scripts"))
import check_route


class Sample(unittest.TestCase):
    def inspect(self, key, *flags):
        result = subprocess.run([sys.executable, "-B", SKILL / "scripts/check_route.py", "--project-root",
                                 SKILL / "examples", "handoff.md#" + key, *flags],
                                text=True, encoding="utf-8", capture_output=True, check=True, timeout=10)
        return result.stdout if "--plan" in flags else json.loads(result.stdout)

    def test_the_example_rejects_only_the_mechanism(self):
        first = self.inspect("sets")
        self.assertEqual(first["action"], "redirect")
        self.assertIsNone(first["target_claim"])
        self.assertEqual(first["effect"], "refuted")
        later = self.inspect("intervals")
        self.assertEqual(later["action"], "continue")
        self.assertEqual(later["effect"], "narrowed")
        self.assertIn("Disconnected", later["coverage"]["remaining"])
        self.assertIn("evidence.md line 7–9", self.inspect("intervals", "--plan"))

    def test_legacy_keys_round_trip(self):
        for args in ([], ["--brief"]):
            now = self.inspect("intervals", *args)
            prior = self.inspect("intervals", "--legacy-keys", *args)
            self.assertTrue(set(now) <= check_route.LEGACY_FIELDS.keys())
            self.assertEqual(prior, {check_route.LEGACY_FIELDS[k]: v for k, v in now.items()})
            self.assertEqual(prior["建议动作"], "continue")
            self.assertEqual(prior["关键缺口影响"], "narrowed")
