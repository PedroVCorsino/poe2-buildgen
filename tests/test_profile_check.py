"""Profile check: spec uptimes the build's skills/mechanics do not back up.

Run with: python -m unittest discover -s tests
"""
from __future__ import annotations

import contextlib
import copy
import io
import json
import shutil
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from buildgen.data import load_snapshot  # noqa: E402
from buildgen.optimize.profile_check import check_profile, cond_key, family_of  # noqa: E402

BENCH = json.loads((ROOT / "examples" / "benchmarks" / "cinder-anvil.json").read_text(encoding="utf-8"))
ROLLING_SLAM = "Metadata/Items/Gems/SkillGemRollingSlam"
BONESHATTER = "Metadata/Items/Gems/SkillGemBoneshatter"
INFERNAL_CRY = "Metadata/Items/Gems/SkillGemInfernalCry"
MANIFEST_WEAPON = "Metadata/Items/Gem/SkillGemAscendancyManifestWeapon"
ALLY_SMALL = "attack26"                       # 16% increased Attack Damage while you have an Ally in your Presence
LIVING_WEAPON = "AscendancyWarrior3Notable2"  # Grants Skill: Manifest Weapon
CRANIAL_IMPACT = "stun15"                     # Gain an Endurance Charge when you Heavy Stun a Rare or Unique Enemy
ALLY_KEY = "state:you_have_an_ally_in_your_presence"
ENDURANCE_KEY = "state:consumed:endurance"


def ir_with(skills=(), nodes=(), asc=()):
    return {"meta": {"name": "t", "version": 1, "lang": "en"}, "ascendancy": "Warrior3",
            "tree": {"start": {"sid": "marauder594"},
                     "nodes": [{"sid": s, "order": i + 1} for i, s in enumerate(nodes)],
                     "ascendancy": [{"sid": s, "trial": 1} for s in asc]},
            "skills": [{"id": s, "levels": [1, 100], "supports": []} for s in skills]}


def spec_with(**uptimes):
    spec = copy.deepcopy(BENCH)
    spec["profile"]["uptimes"] = {k.replace("__", ":"): v for k, v in uptimes.items()}
    return spec


class ProfileCheckTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.snap = load_snapshot()

    def mismatches(self, spec, ir):
        return {f["key"]: f for f in check_profile(spec, ir, self.snap) if f["code"] == "profile_mismatch"}

    # --- keys and families ------------------------------------------------------------------
    def test_families(self):
        self.assertEqual(family_of(ALLY_KEY), "ally")
        self.assertEqual(family_of("scope:minions"), "ally")
        self.assertEqual(family_of(ENDURANCE_KEY), "endurance")
        self.assertEqual(family_of("scope:channelling_skills"), "channelling")
        self.assertIsNone(family_of("target:enemies_in_your_presence"))   # enemies, not allies
        self.assertIsNone(family_of("target:heavy_stunned_enemies"))

    def test_cond_key_mirrors_optimizer_lookup(self):
        self.assertEqual(cond_key({"state": "you_have_an_ally_in_your_presence"}), ALLY_KEY)
        self.assertEqual(cond_key({"state": {"kind": "consumed", "what": "endurance"}}), ENDURANCE_KEY)
        self.assertEqual(cond_key({"target": "heavy_stunned_enemies"}), "target:heavy_stunned_enemies")

    # --- the Cinder Anvil case: benchmark spec inherited by a build without the mechanic -------
    def test_benchmark_endurance_without_any_endurance_source(self):
        """The benchmark spec weights 'consumed an Endurance Charge' at 0.6; a build with only Rolling Slam has none."""
        found = self.mismatches(BENCH, ir_with([ROLLING_SLAM]))
        self.assertIn(ENDURANCE_KEY, found)
        self.assertEqual(found[ENDURANCE_KEY]["source"], "spec")
        self.assertEqual(found[ENDURANCE_KEY]["value"], 0.6)
        self.assertEqual(found[ENDURANCE_KEY]["severity"], "warning")

    def test_endurance_backed_by_skills_or_passives(self):
        for ir in (ir_with([ROLLING_SLAM, BONESHATTER]),      # grants Endurance Charges on Heavy Stun
                   ir_with([ROLLING_SLAM, INFERNAL_CRY]),     # consumes them to skip its cooldown
                   ir_with([ROLLING_SLAM], nodes=[CRANIAL_IMPACT])):
            with self.subTest(ir=[s["id"] for s in ir["skills"]] + [n["sid"] for n in ir["tree"]["nodes"]]):
                self.assertNotIn(ENDURANCE_KEY, self.mismatches(BENCH, ir))

    def test_ally_weight_without_allies(self):
        found = self.mismatches(spec_with(**{ALLY_KEY.replace(":", "__"): 0.6}), ir_with([ROLLING_SLAM]))
        self.assertIn(ALLY_KEY, found)
        self.assertEqual(found[ALLY_KEY]["family"], "ally")

    def test_ally_backed_by_companion_skill_or_ascendancy(self):
        spec = spec_with(**{ALLY_KEY.replace(":", "__"): 0.6})
        self.assertNotIn(ALLY_KEY, self.mismatches(spec, ir_with([ROLLING_SLAM, MANIFEST_WEAPON])))
        self.assertNotIn(ALLY_KEY, self.mismatches(spec, ir_with([ROLLING_SLAM], asc=[LIVING_WEAPON])))

    def test_allocated_ally_passive_with_model_default(self):
        """No uptime in the spec, but an allocated ally passive still gets the model default weight."""
        found = self.mismatches(spec_with(), ir_with([ROLLING_SLAM], nodes=[ALLY_SMALL]))
        self.assertIn(ALLY_KEY, found)
        self.assertEqual(found[ALLY_KEY]["source"], "model")
        self.assertGreater(found[ALLY_KEY]["value"], 0)
        self.assertEqual(found[ALLY_KEY]["nodes"], [self.snap.nodes[ALLY_SMALL]["name"]])

    def test_zero_uptime_silences_the_warning(self):
        spec = spec_with(**{ALLY_KEY.replace(":", "__"): 0.0, ENDURANCE_KEY.replace(":", "__"): 0.0})
        self.assertEqual(self.mismatches(spec, ir_with([ROLLING_SLAM], nodes=[ALLY_SMALL])), {})

    def test_profile_allies_without_minions(self):
        spec = spec_with()
        spec["profile"]["allies"] = ["minions"]
        self.assertIn("allies", self.mismatches(spec, ir_with([ROLLING_SLAM])))
        self.assertNotIn("allies", self.mismatches(spec, ir_with([ROLLING_SLAM, MANIFEST_WEAPON])))

    def test_no_skills_yet_is_only_info(self):
        out = check_profile(BENCH, ir_with(), self.snap)
        self.assertEqual([f["severity"] for f in out], ["info"])

    def test_unrelated_uptimes_are_ignored(self):
        self.assertEqual(self.mismatches(spec_with(target__heavy_stunned_enemies=0.5), ir_with([ROLLING_SLAM])), {})


class ProfileCheckCliTest(unittest.TestCase):
    """`gems check <slug>` reports the mismatch for a workspace."""
    SLUG = "zz-test-profile-check"

    def setUp(self):
        shutil.rmtree(ROOT / "builds" / self.SLUG, ignore_errors=True)

    tearDown = setUp

    def test_gems_check_reports_profile_mismatch(self):
        from buildgen.cli import main
        spec_path = ROOT / "builds" / f"{self.SLUG}.spec.json"
        spec_path.parent.mkdir(exist_ok=True)
        try:
            spec_path.write_text(json.dumps(BENCH), encoding="utf-8")
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(main(["new", self.SLUG, "--name", "T", "--ascendancy", "Warrior3",
                                       "--spec", str(spec_path)]), 0)
        finally:
            spec_path.unlink(missing_ok=True)
        from buildgen.workspace.workspace import Workspace
        ws = Workspace(self.SLUG)
        vdir = ws.version_dir(ws.current())
        ir = json.loads((vdir / "ir.json").read_text(encoding="utf-8"))
        ir["skills"] = [{"id": ROLLING_SLAM, "levels": [1, 100], "supports": []}]
        (vdir / "ir.json").write_text(json.dumps(ir), encoding="utf-8")
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(io.StringIO()):
            main(["gems", "check", self.SLUG, "--json"])
        findings = json.loads(buf.getvalue())["findings"]
        self.assertIn(ENDURANCE_KEY, {f.get("key") for f in findings if f["code"] == "profile_mismatch"})


if __name__ == "__main__":
    unittest.main()
