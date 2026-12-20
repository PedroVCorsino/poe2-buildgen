"""promote: put a passive the model gives no value (keystone, mechanic notable) at a chosen level."""
from __future__ import annotations

import contextlib
import io
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from buildgen.cli import main  # noqa: E402
from buildgen.data import load_snapshot  # noqa: E402
from buildgen.optimize.model import points_at_level  # noqa: E402
from buildgen.optimize.promote import graph, promote_one, promote_order, shortest_path  # noqa: E402
from buildgen.optimize.sequence import plan_tree  # noqa: E402

SPEC = json.loads((ROOT / "examples" / "benchmarks" / "cinder-anvil.json").read_text(encoding="utf-8"))
SLUG = "zz-test-promote"
AOF = "passive_keystone_avatar_of_fire"

# Toy tree: S - a1 - a2 - a3 - a4 (main line), a1 - b1 - b2 - K (branch to a keystone K)
TOY = {"S": ["a1"], "a1": ["S", "a2", "b1"], "a2": ["a1", "a3"], "a3": ["a2", "a4"], "a4": ["a3"],
       "b1": ["a1", "b2"], "b2": ["b1", "K"], "K": ["b2"]}


def run(*argv) -> tuple[int, str]:
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(io.StringIO()):
        code = main(list(argv))
    return code, buf.getvalue()


def connected(adj, start, order) -> bool:
    seen = {start}
    for v in order:
        if not any(u in seen for u in adj[v]):
            return False
        seen.add(v)
    return True


class PromoteUnitTest(unittest.TestCase):
    MODEL = {"quest_points": {"mode": "regular", "table": []}, "phases": [[100, "x"]]}   # 1 point per level

    def test_moves_target_and_missing_path_to_level(self):
        order = ["a1", "a2", "a3", "a4", "b1", "b2", "K"]
        new, pr = promote_one(TOY, "S", order, "K", 5, model=self.MODEL)   # by level 5 = 4 points
        self.assertEqual(new, ["a1", "b1", "b2", "K", "a2", "a3", "a4"])
        self.assertEqual(pr.path, ["b1", "b2", "K"])
        self.assertEqual((pr.position, pr.landed, pr.added, pr.dropped), (4, 5, [], []))
        self.assertTrue(connected(TOY, "S", new))

    def test_lands_as_late_as_the_level_allows(self):
        order = ["a1", "a2", "a3", "a4", "b1", "b2", "K"]
        new, pr = promote_one(TOY, "S", order, "K", 7, model=self.MODEL)   # 6 points: only K moves… after b2
        self.assertEqual(new.index("K") + 1, 6)
        self.assertEqual(new[:3], ["a1", "a2", "a3"])

    def test_new_nodes_drop_the_last_ones(self):
        order = ["a1", "a2", "a3", "a4"]
        new, pr = promote_one(TOY, "S", order, "K", 5, model=self.MODEL)
        self.assertEqual(pr.added, ["b1", "b2", "K"])
        self.assertEqual(pr.dropped, ["a4", "a3", "a2"])
        self.assertEqual(new, ["a1", "b1", "b2", "K"])
        new, pr = promote_one(TOY, "S", order, "K", 5, budget=7, model=self.MODEL)
        self.assertEqual(pr.dropped, [])
        self.assertEqual(len(new), 7)

    def test_already_early_enough_is_a_no_op(self):
        order = ["a1", "b1", "b2", "K", "a2"]
        new, pr = promote_one(TOY, "S", order, "K", 10, model=self.MODEL)
        self.assertFalse(pr.moved)
        self.assertEqual(new, order)

    def test_fixed_prefix_is_kept_and_errors_say_the_earliest_level(self):
        order = ["a1", "a2", "a3", "a4", "b1", "b2", "K"]
        with self.assertRaises(ValueError) as cm:
            promote_one(TOY, "S", order, "K", 5, floor=4, model=self.MODEL)
        self.assertIn("earliest is level 8", str(cm.exception))

    def test_several_promotions_do_not_push_each_other(self):
        adj = dict(TOY, S=["a1", "d1"], a4=["a3", "c1"], c1=["a4"], d1=["S", "d2"], d2=["d1", "d3"], d3=["d2"])
        order = ["a1", "d1", "d2", "d3", "a2", "a3", "a4", "b1", "b2", "K", "c1"]
        res = promote_order(adj, "S", order, [("c1", 10), ("K", 5)], model=self.MODEL)
        self.assertEqual(res.warnings, [])
        self.assertEqual(res.order, ["a1", "b1", "b2", "K", "d1", "a2", "a3", "a4", "c1", "d2", "d3"])
        self.assertTrue(connected(adj, "S", res.order))

    def test_shortest_path_prefers_nodes_already_in_the_tree(self):
        adj = {"S": ["x", "y"], "x": ["S", "T"], "y": ["S", "T"], "T": ["x", "y"]}
        self.assertEqual(shortest_path(adj, {"S"}, "T", {"y"}), ["y", "T"])


class PromoteSnapshotTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.snap = load_snapshot()

    def test_plan_tree_honours_constraints_promote(self):
        spec = json.loads(json.dumps(SPEC))
        spec["constraints"]["promote"] = [{"node": "Avatar of Fire", "level": 25}]
        plan = plan_tree(self.snap, spec, time_limit=2)
        self.assertIn(AOF, plan.order)
        self.assertLessEqual(plan.order.index(AOF) + 1, points_at_level(25))
        self.assertEqual(len(plan.order), 119)
        start = self.snap.class_info(spec["class"])["start"]
        self.assertTrue(connected(graph(self.snap, start, "Smith of Kitava", extra=plan.order), start, plan.order))

    def test_graph_never_paths_through_keystones(self):
        start = self.snap.class_info("Warrior")["start"]
        adj = graph(self.snap, start, extra={AOF})
        self.assertIn(AOF, adj)
        self.assertFalse(any(self.snap.nodes[s]["kind"] == "keystone" for s in adj if s != AOF))


class PromoteCommandTest(unittest.TestCase):
    def setUp(self):
        shutil.rmtree(ROOT / "builds" / SLUG, ignore_errors=True)

    tearDown = setUp

    def test_command_writes_a_version_and_optimize_keeps_it(self):
        with tempfile.TemporaryDirectory() as d:
            spec_file = Path(d) / "spec.json"
            spec_file.write_text(json.dumps(SPEC), encoding="utf-8")
            self.assertEqual(run("new", SLUG, "--name", "Promote Test", "--ascendancy", "Warrior3",
                                 "--spec", str(spec_file))[0], 0)
        self.assertEqual(run("optimize", SLUG, "--time", "2")[0], 0)
        ws = ROOT / "builds" / SLUG
        code, out = run("promote", SLUG, "Avatar of Fire", "--at-level", "30", "--json")
        self.assertEqual(code, 0, out)
        res = json.loads(out)
        self.assertTrue(all(res["render"]["ok"].values()), res["render"])
        ir = json.loads((ws / "versions" / f"v{res['version']}" / "ir.json").read_text(encoding="utf-8"))
        nodes = {n["sid"]: n for n in ir["tree"]["nodes"]}
        self.assertLessEqual(nodes[AOF]["level"], 30)
        self.assertEqual([n["order"] for n in ir["tree"]["nodes"]], list(range(1, len(nodes) + 1)))
        spec = json.loads((ws / "spec.json").read_text(encoding="utf-8"))
        self.assertEqual(spec["constraints"]["promote"], [{"node": "Avatar of Fire", "level": 30}])
        # a later optimize keeps it at the level
        self.assertEqual(run("optimize", SLUG, "--time", "2")[0], 0)
        cur = max(int(p.name[1:]) for p in (ws / "versions").iterdir())
        ir = json.loads((ws / "versions" / f"v{cur}" / "ir.json").read_text(encoding="utf-8"))
        self.assertLessEqual(next(n["level"] for n in ir["tree"]["nodes"] if n["sid"] == AOF), 30)
        # already early enough: nothing written
        code, out = run("promote", SLUG, "Avatar of Fire", "--at-level", "40")
        self.assertEqual(code, 0)
        self.assertIn("nothing to move", out)

    def test_character_prefix_is_respected(self):
        with tempfile.TemporaryDirectory() as d:
            spec_file = Path(d) / "spec.json"
            spec_file.write_text(json.dumps(SPEC), encoding="utf-8")
            run("new", SLUG, "--name", "Promote Test", "--ascendancy", "Warrior3", "--spec", str(spec_file))
        run("optimize", SLUG, "--time", "2")
        self.assertEqual(run("character", SLUG, "--level", "40", "--version", "2")[0], 0)
        code, _ = run("promote", SLUG, "Avatar of Fire", "--at-level", "20")
        self.assertEqual(code, 2)


if __name__ == "__main__":
    unittest.main()
