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
                # two of these imported with 10 skills: the planner accepts them, the game slots only 9
                self.assertEqual(self.codes(skills) - {"too_many_skills"}, set())

    def test_skill_limit(self):
        """More than 9 skill gems at once is an error; weapon, shield and ascendancy skills do not count."""
        def sk(name, iv=(1, 100)):
            gid = next(k for k in (f"Metadata/Items/Gems/SkillGem{name}", f"Metadata/Items/Gem/SkillGem{name}")
                       if k in self.snap.gems)
            return {"id": gid, "level_interval": list(iv)}
        nine = [sk(n) for n in ("Boneshatter", "RollingSlam", "ArmourBreaker", "LeapSlam", "Earthquake",
                                "Sunder", "Earthshatter", "InfernalCry", "MoltenForge")]
        self.assertNotIn("too_many_skills", self.codes(nine))
        free = [{"id": f"Metadata/Items/Gem/{g}", "level_interval": [1, 100]} for g in (
            "SkillGemPlayerDefault2HMace", "SkillGemParry", "SkillGemShieldBlock", "SkillGemAscendancyManifestWeapon")]
        self.assertTrue(all(s["id"] in self.snap.gems for s in free))
        self.assertNotIn("too_many_skills", self.codes(nine + free))
        tenth = sk("ResonatingShield", (14, 100))
        self.assertIn("too_many_skills", self.codes(nine + [tenth]))
        found = next(f for f in check_skills(nine + [tenth], self.snap) if f["code"] == "too_many_skills")
        self.assertEqual(found["severity"], "error")
        self.assertIn("at level 14", found["message"])
        # a skill swapped out before the next one comes in does not overlap
        swap = nine[:-1] + [sk("MoltenForge", (1, 13)), tenth]
        self.assertNotIn("too_many_skills", self.codes(swap))

    def test_skill_limit_is_a_warning_in_validate(self):
        from buildgen.validate.checks import Report, check_skills as validate_skills
        rep = Report()
        validate_skills(CINDER, self.snap, rep)
        sev = {f.severity for f in rep.findings if f.code == "too_many_skills"}
        self.assertEqual(sev, {"warning"})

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
