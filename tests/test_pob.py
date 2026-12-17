"""PoB headless (optional): runs only when lupa and POB_PATH are available."""
from __future__ import annotations

import json
import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from buildgen.pob.headless import spearman  # noqa: E402


class SpearmanTest(unittest.TestCase):
    def test_spearman(self):
        self.assertAlmostEqual(spearman([1, 2, 3, 4], [10, 20, 30, 40]), 1.0)
        self.assertAlmostEqual(spearman([1, 2, 3, 4], [4, 3, 2, 1]), -1.0)


@unittest.skipUnless(os.environ.get("POB_PATH"), "POB_PATH not set")
class PobTest(unittest.TestCase):
    def test_evaluates_cinder(self):
        from buildgen.buildfile.importer import import_build
        from buildgen.data import load_snapshot
        from buildgen.pob.headless import PobHeadless, gem_lines
        snap = load_snapshot()
        ir = import_build(json.loads((ROOT / "corpus/imported_ok/Cinder Anvil - Completo.build").read_text("utf-8")), snap)
        pob = PobHeadless()
        sk = next(s for s in ir["skills"] if s["id"].endswith("Boneshatter"))
        pob.setup(90, gem_lines(sk, snap, 90), {"Weapon 1": "Giant Maul"})
        ids = [snap.nodes[n["sid"]]["id"] for n in ir["tree"]["nodes"] + ir["tree"]["ascendancy"]]
        r = pob.evaluate("Smith of Kitava", ids, 90)
        self.assertGreater(r["dps"], 0)
        self.assertGreater(r["ehp"], 0)


if __name__ == "__main__":
    unittest.main()
