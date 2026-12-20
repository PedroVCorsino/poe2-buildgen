"""Optimizer tests (S4/S5). Run with: python -m unittest discover -s tests"""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from buildgen.data import load_snapshot  # noqa: E402
from buildgen.optimize.model import (Evaluator, Profile, level_for_point, points_at_level,  # noqa: E402
                                     weapon_set_points_at_level)
from buildgen.optimize.search import build_space, is_connected, optimize, totals_of  # noqa: E402
from buildgen.optimize.sequence import plan_tree  # noqa: E402

SPEC = json.loads((ROOT / "examples" / "benchmarks" / "cinder-anvil.json").read_text(encoding="utf-8"))


class WeaponSetTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.snap = load_snapshot()

    def test_weapon_set_pass_shares_the_pool(self):
        spec = json.loads((ROOT / "examples" / "benchmarks" / "cinder-anvil.json").read_text(encoding="utf-8"))
        spec["weapon_set_allocation"] = {"1": 6, "2": 4}
        plan = plan_tree(self.snap, spec, alpha=0.6, time_limit=2)
        self.assertEqual(len(plan.order), 119 - 6)
        self.assertEqual(len(plan.weapon_sets[1]), 6)
        self.assertEqual(len(plan.weapon_sets[2]), 4)
        for nodes in plan.weapon_sets.values():
            self.assertFalse(set(nodes) & set(plan.order))
            self.assertFalse({self.snap.nodes[s]["kind"] for s in nodes} & {"keystone", "jewel"})


class ScheduleTest(unittest.TestCase):
    def test_points(self):
        self.assertEqual(points_at_level(1), 0)
        self.assertEqual(points_at_level(96), 119)      # 95 level-ups + 24 campaign quest points
        self.assertEqual(level_for_point(119), 96)
        self.assertEqual(level_for_point(11), 10)       # 9 level points + 2 quest points at level 10
        self.assertEqual(weapon_set_points_at_level(96), 24)   # weapon set nodes cap per set
        self.assertEqual(weapon_set_points_at_level(10), 2)


class OptimizerTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.snap = load_snapshot()
        cls.prof = Profile.from_dict(SPEC["profile"])
        cls.space = build_space(cls.snap, "Warrior", cls.prof, "Smith of Kitava", banned_mechanics=["totem"])

    def test_tree_is_valid_and_deterministic(self):
        ev = Evaluator(self.snap, self.prof, "Warrior", 0.5)
        a = optimize(self.space, ev, 119, 96, time_limit=3)
        b = optimize(self.space, ev, 119, 96, time_limit=3)
        self.assertEqual(len(a), 120)                   # start + 119 points
        self.assertTrue(is_connected(self.space, a))
        self.assertEqual(ev.attribute_deficit(totals_of(self.space, a), 96), 0)
        self.assertEqual(a, b)

    def test_beats_manual_route_in_both_proxies(self):
        manual = json.loads((ROOT / SPEC["benchmark"]["manual"]).read_text(encoding="utf-8"))
        M = {p["id"] for p in manual["passives"] if not self.snap.nodes[p["id"]].get("ascendancy")}
        tm = totals_of(self.space, M)
        ev = Evaluator(self.snap, self.prof, "Warrior", 0.5)
        dm, em = ev.damage(tm), ev.survival(tm, 96)
        dominated = False
        for alpha in (0.5, 0.6, 0.7):
            ev = Evaluator(self.snap, self.prof, "Warrior", alpha)
            to = totals_of(self.space, optimize(self.space, ev, len(M) - 1, 96, time_limit=3))
            dominated |= ev.damage(to) >= dm and ev.survival(to, 96) >= em
        self.assertTrue(dominated, "no point of the optimizer's frontier beats the manual route in both proxies")

    def test_plan_orders_connected_and_covers_attributes(self):
        plan = plan_tree(self.snap, SPEC, time_limit=3)
        self.assertEqual(len(plan.order), 119)
        self.assertEqual(plan.weapon_sets, {})
        allocated = {self.space.start}
        for sid in plan.order:
            self.assertTrue(any(n in allocated for n in self.space.adj[sid]), sid)
            allocated.add(sid)
        for row in plan.attribute_rows:
            self.assertGreaterEqual(row["str"]["have"], row["str"]["need"], row)
        self.assertTrue(all(v in ("Strength", "Dexterity", "Intelligence") for v in plan.attrs.values()))


if __name__ == "__main__":
    unittest.main()


class RequiredNodesTest(unittest.TestCase):
    """required_nodes accepts names as well as ids and never drops an entry silently."""

    @classmethod
    def setUpClass(cls):
        cls.snap = load_snapshot()
        cls.prof = Profile.from_dict(SPEC["profile"])

    def space(self, required, **kw):
        return build_space(self.snap, "Warrior", self.prof, "Smith of Kitava", banned_mechanics=["totem"],
                           required=required, **kw)

    def spec_with(self, required, **cons):
        spec = json.loads(json.dumps(SPEC))
        spec["constraints"] = {**spec.get("constraints", {}), "required_nodes": required, **cons}
        return spec

    def test_name_resolves_to_id(self):
        self.assertEqual(self.space(["Fulmination"]).required, ["fire40"])
        self.assertEqual(self.space(["fulmination", "fire40", "armour35"]).required, ["fire40", "armour35"])

    def test_unknown_name_is_an_error(self):
        with self.assertRaises(ValueError) as cm:
            self.space(["Fulminaton"])
        self.assertIn("Fulminaton", str(cm.exception))

    def test_required_but_banned_is_an_error(self):
        with self.assertRaises(ValueError) as cm:
            self.space(["Fulmination"], banned=["fire40"])
        self.assertIn("fire40", str(cm.exception))
        self.assertIn("banned_nodes", str(cm.exception))

    def test_required_keystone_not_allowed_is_an_error(self):
        with self.assertRaises(ValueError) as cm:
            self.space(["Giant's Blood"])
        self.assertIn("allow_keystones", str(cm.exception))
        self.assertTrue(self.space(["Giant's Blood"], allow_keystones=["Giant's Blood"]).required)

    def test_plan_keeps_required_node_given_by_name(self):
        plan = plan_tree(self.snap, self.spec_with(["Fulmination"]), time_limit=2)
        self.assertIn("fire40", plan.order)
        self.assertEqual(len(plan.order), 119)

    def test_warm_start_with_full_budget_makes_room(self):
        sp0 = self.space([])
        ev = Evaluator(self.snap, self.prof, "Warrior", 0.5)
        prior = optimize(sp0, ev, 119, 96, time_limit=2)
        self.assertNotIn("fire40", prior)
        sp = self.space(["Fulmination"])
        S = optimize(sp, ev, 119, 96, time_limit=2, warm_start=prior)
        self.assertIn("fire40", S)
        self.assertEqual(len(S), 120)
        self.assertTrue(is_connected(sp, S))

    def test_unreachable_in_budget_is_an_error(self):
        with self.assertRaises(ValueError) as cm:
            plan_tree(self.snap, self.spec_with(["dagger17"]), budget=20, time_limit=1)
        self.assertIn("dagger17", str(cm.exception))
