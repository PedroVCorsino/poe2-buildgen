"""Gem rules tests (S2). Run with: python -m unittest discover -s tests"""
from __future__ import annotations

import copy
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from buildgen.data import load_snapshot  # noqa: E402
from buildgen.gems.profile import requirements_from_gems  # noqa: E402
from buildgen.gems.rank import rank_supports  # noqa: E402
from buildgen.gems.rules import check_skills, type_expression_match, unlock_level  # noqa: E402

CORPUS = sorted((ROOT / "corpus" / "imported_ok").glob("*.build"))
CINDER = json.loads((ROOT / "corpus" / "imported_ok" / "Cinder Anvil - Completo.build").read_text(encoding="utf-8"))
BONESHATTER = "Metadata/Items/Gems/SkillGemBoneshatter"


class GemRulesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.snap = load_snapshot()

    def codes(self, skills, **kw):
        return {f["code"] for f in check_skills(skills, self.snap, **kw) if f["severity"] != "info"}

    def test_type_expressions(self):
        self.assertTrue(type_expression_match(["Attack", "Bow", "AND", "Hit", "AND"], {"Attack", "Bow", "Hit"}))
        self.assertFalse(type_expression_match(["Attack", "Bow", "AND"], {"Attack"}))
        self.assertTrue(type_expression_match(["Spell", "Attack", "OR"], {"Attack"}))
        self.assertTrue(type_expression_match(["Totem", "NOT"], {"Attack"}))

    def test_known_good_builds_pass(self):
        """Every gem choice in the builds confirmed in game is compatible and unlocked in time."""
        for f in CORPUS:
            with self.subTest(file=f.name):
                skills = json.loads(f.read_text(encoding="utf-8"))["skills"]
                self.assertEqual(self.codes(skills), set())

    def test_mutations(self):
        skills = copy.deepcopy(CINDER["skills"])
        bone = next(s for s in skills if s["id"] == BONESHATTER)
        bone["support_skills"].append({"id": "Metadata/Items/Gems/SupportGemAftershockTwo", "level_interval": [10, 100]})
        self.assertIn("support_incompatible", self.codes(skills))        # Aftershock needs a Slam

        skills = copy.deepcopy(CINDER["skills"])
        sup = next(s for s in skills if s["id"].endswith("SkillGemSuperchargedSlam"))
        sup["level_interval"] = [5, 100]
        self.assertIn("gem_too_early", self.codes(skills))               # tier 11 -> level 41

        skills = copy.deepcopy(CINDER["skills"]) + [
            {"id": "Metadata/Items/Gems/SkillGemHeraldOfThunder", "level_interval": [10, 100]}]
        self.assertIn("spirit_over", self.codes(skills))                 # 60 Spirit at level 10

        self.assertIn("weapon_mismatch", self.codes(CINDER["skills"], weapons=["dagger"]))

    def test_unlock_table(self):
        g = self.snap.gems
        self.assertEqual(unlock_level(g["Metadata/Items/Gems/SkillGemSuperchargedSlam"], self.snap), 41)
        self.assertEqual(unlock_level(g[BONESHATTER], self.snap), 1)

    def test_requirements_match_guide(self):
        req = dict((lv, v) for lv, v in requirements_from_gems(CINDER["skills"], self.snap)["str"])
        self.assertEqual(req[90], 157)     # Cinder Anvil guide: "gemas nível 20 (157)"

    def test_ranker_lists_only_compatible(self):
        rows = rank_supports(BONESHATTER, self.snap, level=40)
        names = {r["name"] for r in rows}
        self.assertNotIn("Aftershock II", names)
        self.assertIn("Heavy Swing", names)


if __name__ == "__main__":
    unittest.main()
