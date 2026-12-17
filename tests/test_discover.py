"""Discovery (step 9): catalog, question policy, confirmation lock, recommendation."""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from buildgen.discover import engine as E  # noqa: E402
from buildgen.discover.catalog import catalog  # noqa: E402


class DiscoverTest(unittest.TestCase):
    def test_catalog_covers_every_class(self):
        classes = {c["class"] for c in catalog()}
        self.assertGreaterEqual(len(classes), 10)
        rs = next(c for c in catalog() if c["id"] == "Warrior3:SkillGemRollingSlam")
        self.assertEqual(rs["weapons"], ["mace"])
        self.assertEqual(rs["curated"][0]["label"], "F")

    def test_lock_and_recommend(self):
        p = E.blank_preferences("tank")
        p["weights"]["tank"] = {"w": 2, "status": "stated"}
        with self.assertRaises(PermissionError):
            E.recommend(p)
        p["confirmed"] = True
        top = E.recommend(p)["top"]
        self.assertEqual(top[0]["class"], "Warrior")
        self.assertEqual(len({t["ascendancy"] for t in top}), len(top))

    def test_hard_constraints_filter(self):
        p = E.blank_preferences()
        p["constraints"]["ban_mechanics"] = ["minion"]
        p["weights"]["minion"] = {"w": 2, "status": "stated"}
        p["confirmed"] = True
        self.assertTrue(all("minion" not in t["weapons"] for t in E.recommend(p)["top"]))

    def test_question_budget_and_cases(self):
        cases = json.loads((ROOT / "knowledge" / "discovery_cases.json").read_text(encoding="utf-8"))["cases"]
        for case in cases:
            r = E.simulate(case)
            self.assertLessEqual(r["n_questions"], E.MAX_QUESTIONS, case["id"])
            self.assertEqual(len(r["top"]), 5)
        tank = E.simulate(next(c for c in cases if c["id"] == "tank-hits-hard"))
        self.assertEqual({t["class"] for t in tank["top"][:3]}, {"Warrior"})
        archer = E.simulate(next(c for c in cases if c["id"] == "screen-clearing-archer"))
        self.assertTrue(all("bow" in t["weapons"] for t in archer["top"][:3]))

    def test_answers_are_deterministic(self):
        p = E.blank_preferences()
        E.answer(p, {"range": "b", "element": "a"})
        self.assertEqual(p["weights"]["range"], {"w": -2, "status": "stated"})
        self.assertEqual(p["elements"]["fire"], 2)
        self.assertFalse(p["confirmed"])


if __name__ == "__main__":
    unittest.main()
