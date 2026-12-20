"""`ascendancy --set`: the allocation order must be a connected path from the ascendancy start."""
from __future__ import annotations

import contextlib
import io
import json
import shutil
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from buildgen.cli import main  # noqa: E402
from buildgen.cli_iterate import asc_path_order  # noqa: E402
from buildgen.data import load_snapshot  # noqa: E402

SLUG = "zz-test-ascendancy"
W3 = "AscendancyWarrior3"


def run(*argv) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = main(list(argv))
    return code, out.getvalue(), err.getvalue()


class PathOrderTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.snap = load_snapshot()
        cls.smith = cls.snap.ascendancies["Warrior3"]

    def order(self, names, asc=None):
        return asc_path_order(self.snap, asc or self.smith, names)

    def test_connected_order_is_kept(self):
        order, added = self.order(["Smith's Masterwork", "Tantalum Alloy"])
        self.assertEqual(order, [f"{W3}Notable6_0", f"{W3}Notable6_1"])
        self.assertEqual(added, [])

    def test_missing_masterwork_is_filled_in(self):
        order, added = self.order(["Tantalum Alloy"])
        self.assertEqual(order, [f"{W3}Notable6_0", f"{W3}Notable6_1"])
        self.assertEqual(added, [f"{W3}Notable6_0"])

    def test_small_nodes_are_filled_in(self):
        order, added = self.order(["Forged in Flame"])
        self.assertEqual(order, [f"{W3}Small4", f"{W3}Notable4", f"{W3}Small5", f"{W3}Notable5"])
        self.assertEqual(added, order[:-1])

    def test_duplicate_name_resolves_to_the_reachable_node(self):
        order, added = self.order(["Coal Stoker", "Fire Resistance", "Forged in Flame"])
        self.assertEqual(order, [f"{W3}Small4", f"{W3}Notable4", f"{W3}Small5", f"{W3}Notable5"])
        self.assertEqual(added, [f"{W3}Small4"])

    def test_node_listed_after_it_was_filled_in_is_not_repeated(self):
        order, _ = self.order(["Tantalum Alloy", "Smith's Masterwork", "Heat of the Forge"])
        self.assertEqual(order, [f"{W3}Notable6_0", f"{W3}Notable6_1", f"{W3}Small1", f"{W3}Notable1"])

    def test_unknown_name_is_refused(self):
        with self.assertRaisesRegex(ValueError, "not a passive of Smith of Kitava"):
            self.order(["Resolute Technique"])

    def test_choice_options_are_never_used_as_path_nodes(self):
        maa = self.snap.ascendancies["Duelist1"]
        option = "AscendancyDuelist1Style3Choice1Notable1"
        order, added = self.order([option], maa)
        self.assertEqual(order[-2:], ["AscendancyDuelist1StyleSelection3", option])
        for sid in added:
            self.assertFalse(self.snap.nodes[sid].get("isMultipleChoiceOption"))

    def test_every_order_passes_the_validator_rule(self):
        """Each node in the result touches the start or an earlier node, for every ascendancy."""
        by_id = self.snap.nodes_by_id
        for asc in self.snap.ascendancies.values():
            notables = [s for s, n in self.snap.nodes.items()
                        if n.get("ascendancy") == asc["name"] and n["kind"] == "notable"
                        and not n.get("isMultipleChoiceOption")]
            for sid in notables:
                try:
                    order, _ = asc_path_order(self.snap, asc, [sid])
                except ValueError as exc:
                    self.assertIn("more than one way", str(exc))
                    continue
                seen = {asc["start"]}
                for s in order:
                    nb = {by_id[e]["sid"] for e in self.snap.nodes[s]["edges"] if e in by_id}
                    self.assertTrue(nb & seen, f"{asc['name']}: {s} disconnected in {order}")
                    seen.add(s)


class CommandTest(unittest.TestCase):
    def setUp(self):
        shutil.rmtree(ROOT / "builds" / SLUG, ignore_errors=True)
        self.assertEqual(run("new", SLUG, "--name", "Asc Test", "--ascendancy", "Warrior3")[0], 0)

    def tearDown(self):
        shutil.rmtree(ROOT / "builds" / SLUG, ignore_errors=True)

    def test_set_fills_the_path_and_renders(self):
        code, out, _ = run("ascendancy", SLUG, "--set", "Tantalum Alloy, Heat of the Forge", "--json")
        self.assertEqual(code, 0)
        res = json.loads(out)
        self.assertEqual([e["sid"] for e in res["ascendancy"]],
                         [f"{W3}Start", f"{W3}Notable6_0", f"{W3}Notable6_1", f"{W3}Small1", f"{W3}Notable1"])
        self.assertEqual(res["added"], [f"{W3}Notable6_0", f"{W3}Small1"])
        self.assertEqual(run("render", SLUG)[0], 0)

    def test_set_refuses_more_than_8_points_counting_filled_nodes(self):
        code, _, err = run("ascendancy", SLUG, "--set",
                           "Heat of the Forge, Living Weapon, Against the Anvil, Forged in Flame, Coal Stoker")
        self.assertEqual(code, 1)
        self.assertIn("max 8", err)
        self.assertIn("did not list", err)

    def test_set_refuses_unknown_name_without_writing(self):
        code, _, err = run("ascendancy", SLUG, "--set", "Tantalum Aloy")
        self.assertEqual(code, 1)
        self.assertIn("not a passive", err)


if __name__ == "__main__":
    unittest.main()
