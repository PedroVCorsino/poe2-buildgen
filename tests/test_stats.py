"""Classifier and coverage tests. Run with: python -m unittest discover -s tests"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from buildgen.data import load_snapshot  # noqa: E402
from buildgen.stats.classify import classify_line  # noqa: E402
from buildgen.stats.coverage import coverage, node_lines, region_nodes, totals  # noqa: E402
from buildgen.buildfile.importer import import_build  # noqa: E402

CINDER_FULL = ROOT / "examples" / "cinder-anvil" / "Cinder Anvil - Completo.build"

# line -> (op, stat, value, tags, cond, scope)
GOLDEN = {
    "15% increased Armour": ("inc", "armour", 15, [], [], None),
    "10% reduced Attack Speed": ("inc", "attack_speed", -10, [], [], None),
    "20% more Damage against Heavy Stunned Enemies with Maces":
        ("more", "damage", 20, [], [{"target": "heavy_stunned_enemies"}, {"weapon": "maces"}], None),
    "40% increased Damage with Two Handed Weapons": ("inc", "damage", 40, [], [{"weapon": "two_handed_weapons"}], None),
    "12% increased Melee Physical Damage": ("inc", "damage", 12, ["melee", "physical"], [], None),
    "+5 to Strength": ("flat", "str", 5, [], [], None),
    "+15% to Fire Resistance": ("flat", "res_fire", 15, [], [], None),
    "Gain 12% of Physical Damage as Extra Fire Damage": ("extra_as", "extra_as", 12, ["fire"], [], None),
    "Minions deal 15% increased Damage": ("inc", "damage", 15, [], [], "minions"),
    "Damage Penetrates 6% Fire Resistance": ("penetration", "penetration", 6, ["fire"], [], None),
    "12% increased Area of Effect for Attacks": ("inc", "aoe", 12, [], [{"tag": "attacks"}], None),
    "80% increased Armour from Equipped Body Armour": ("inc", "armour", 80, [], [{"source": "equipped_body_armour"}], None),
    "Regenerate 0.5% of maximum Life per second": ("regen_pct", "regen_pct_life", 0.5, [], [], None),
    "20% Surpassing chance for Mace Slam Skills you use yourself to cause an Aftershock":
        ("chance", "cause_an_aftershock", 20, [], [{"tag": "mace_slam_skills"}], None),
}


class ClassifierTest(unittest.TestCase):
    def test_golden_lines(self):
        for line, (op, stat, value, tags, cond, scope) in GOLDEN.items():
            with self.subTest(line=line):
                m = classify_line(line)[0]
                self.assertEqual(m["status"], "modeled")
                self.assertEqual((m["op"], m["stat"], m["value"], m["tags"], m["cond"]), (op, stat, value, tags, cond))
                self.assertEqual((m.get("scope") or {}).get("name"), scope)

    def test_compound_subject_splits(self):
        stats = [m["stat"] for m in classify_line("20% increased Armour and Evasion Rating")]
        self.assertEqual(stats, ["armour", "evasion"])

    def test_flag_and_unknown(self):
        self.assertEqual(classify_line("Energy Shield does not Recharge")[0]["status"], "flag")
        self.assertEqual(classify_line("Carry a Chest which adds 3 Inventory Slots")[0]["status"], "unknown")


class CoverageTest(unittest.TestCase):
    def test_warrior_shadow_region_at_least_95(self):
        snap = load_snapshot()
        rep = coverage(node_lines(snap, region_nodes(snap, ["Warrior", "Shadow"], 22)), top=0)
        self.assertGreaterEqual(rep["understood_percent"], 95.0)

    def test_cinder_totals_match_hand_made_guide(self):
        """Numbers from 'Cinder Anvil - guia.md' (final phase), computed by hand in an earlier session."""
        import json
        snap = load_snapshot()
        ir = import_build(json.loads(CINDER_FULL.read_text(encoding="utf-8")), snap)
        rows = totals(snap, [n["sid"] for n in ir["tree"]["nodes"]])

        def total(stat, cond_filter=lambda c: True, op="inc"):
            return sum(r["value"] for r in rows if r["stat"] == stat and r["op"] == op and cond_filter(r["cond"]))

        self.assertEqual(total("armour", lambda c: not c), 271)            # "Armour 271% (+80% body)"
        self.assertEqual(total("armour", lambda c: bool(c)), 80)
        self.assertEqual(total("stun_buildup"), 233)                        # "Stun 233%"
        self.assertEqual(total("cause_an_aftershock", op="chance"), 49)     # "Aftershock (slams) 49%"


if __name__ == "__main__":
    unittest.main()
