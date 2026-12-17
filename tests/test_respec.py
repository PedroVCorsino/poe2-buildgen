"""Respec eras (step 7): gold, era planning, migration, emission per era."""
from __future__ import annotations

import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from buildgen.buildfile.importer import import_build  # noqa: E402
from buildgen.data import load_snapshot  # noqa: E402
from buildgen.optimize.eras import apply_eras_to_ir, compare, gold_price, plan_eras, plan_none  # noqa: E402
from buildgen.optimize.model import points_at_level  # noqa: E402

CINDER = ROOT / "corpus" / "imported_ok" / "Cinder Anvil - Completo.build"
SPEC = ROOT / "examples" / "benchmarks" / "cinder-anvil.json"


class ErasTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.snap = load_snapshot()
        cls.spec = json.loads(SPEC.read_text(encoding="utf-8"))

    def test_gold_table(self):
        self.assertEqual(gold_price(self.snap, 1), 15)
        self.assertEqual(gold_price(self.snap, 64), 1770)

    def test_two_eras_are_consistent(self):
        spec = dict(self.spec, respec={"era_overrides": [{"defense": ["evasion"], "weapons": ["quarterstaves"]}, {}]})
        plan = plan_eras(self.snap, spec, [64], time_limit=4)
        e1, e2 = plan.eras
        self.assertEqual((e1.start, e1.end, e2.start, e2.end), (1, 63, 64, 96))
        self.assertEqual(len(e1.order), points_at_level(63))
        self.assertEqual(len(e2.order), points_at_level(96))
        held = set(e1.order)
        after = set(e2.order[:points_at_level(64)])
        self.assertEqual(set(e2.respec["refund"]), held - after)
        self.assertEqual(e2.respec["gold"], len(e2.respec["refund"]) * 1770)
        res = compare(self.snap, spec, plan_none(self.snap, spec, 3).eras[0].order, {"r": plan})
        self.assertEqual(len(res["plans"]["r"]["deltas"]), 8)

    def test_migration_keeps_era_one(self):
        ir = import_build(json.loads(CINDER.read_text(encoding="utf-8")), self.snap)
        prefix = [n["sid"] for n in ir["tree"]["nodes"] if n["level"] <= 44]
        plan = plan_eras(self.snap, self.spec, [44], time_limit=4, prefix=prefix, fixed_first_era=True)
        self.assertEqual(plan.eras[0].order, prefix)
        r = plan.eras[1].respec
        self.assertEqual(set(r["refund"]), set(prefix) - set(plan.eras[1].order[:points_at_level(44)]))

    def test_emit_per_era(self):
        from buildgen.workspace.workspace import Workspace
        tmp = Path(tempfile.mkdtemp())
        try:
            ws = Workspace.create("c", dict(self.spec, name="Cinder Anvil", lang="pt-BR"), root=tmp)
            ir = import_build(json.loads(CINDER.read_text(encoding="utf-8")), self.snap)
            plan = plan_eras(self.snap, self.spec, [64], time_limit=3)
            apply_eras_to_ir(ir, plan, self.snap, "pt-BR")
            ws.add_version(ir, "eras")
            res = ws.render()
            self.assertEqual(len(res["files"]), 4)
            self.assertTrue(all(res["ok"].values()))
            self.assertTrue(any("Era 2 lvl 64-96" in f for f in res["files"]))
            g = ws.guide()
            text = (ws.version_dir() / g["guide"]).read_text(encoding="utf-8")
            self.assertIn("### Era 1 · lvl 1–63", text)
            self.assertIn("### Respec no lvl 64", text)
        finally:
            shutil.rmtree(tmp)


if __name__ == "__main__":
    unittest.main()
