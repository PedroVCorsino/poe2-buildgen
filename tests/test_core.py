"""Run with: python -m unittest discover -s tests"""
from __future__ import annotations

import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from buildgen.buildfile.emitter import emit_build  # noqa: E402
from buildgen.buildfile.importer import import_build  # noqa: E402
from buildgen.data import load_snapshot  # noqa: E402
from buildgen.ingest.lua_table import FUNCTION, Call, Ref, iter_assignments, parse_return  # noqa: E402
from buildgen.model.ir import validate_ir  # noqa: E402
from buildgen.validate.checks import validate_build  # noqa: E402
from buildgen.workspace.workspace import Workspace  # noqa: E402

EXAMPLES = sorted((ROOT / "examples").rglob("*.build")) + sorted((ROOT / "corpus" / "imported_ok").glob("*.build"))
CINDER = ROOT / "examples" / "cinder-anvil" / "Cinder Anvil - Por Nivel.build"


class LuaParserTest(unittest.TestCase):
    def test_literals_refs_calls_functions(self):
        src = '''-- comment
        return { a = 1, ["b c"] = "x\\ty", [3] = -2.5, list = { 1, 2, 3 },
                 t = SkillType.Slam, m = mod("Speed", "INC", 20, nil), f = function(a) if a then return 1 end end,
                 long = [[raw
text]], e = 1 + 2 }'''
        v = parse_return(src)
        self.assertEqual(v["a"], 1)
        self.assertEqual(v["b c"], "x\ty")
        self.assertEqual(v[3], -2.5)
        self.assertEqual(v["list"], [1, 2, 3])
        self.assertEqual(v["t"], Ref("SkillType.Slam"))
        self.assertIsInstance(v["m"], Call)
        self.assertIs(v["f"], FUNCTION)
        self.assertEqual(v["long"], "raw\ntext")

    def test_assignments(self):
        src = 'return function(skills) skills["A"] = { name = "x" } local y = 2 skills["B"] = { n = 1 } end'
        self.assertEqual(dict(iter_assignments(src, "skills")), {"A": {"name": "x"}, "B": {"n": 1}})


class RoundTripTest(unittest.TestCase):
    def test_examples_reemit_identically(self):
        snap = load_snapshot()
        self.assertTrue(EXAMPLES)
        for f in EXAMPLES:
            with self.subTest(file=f.name):
                b = json.loads(f.read_text(encoding="utf-8"))
                ir = import_build(b, snap)
                self.assertEqual(validate_ir(ir), [])
                self.assertEqual(emit_build(ir, ir["meta"]["imported_variant"]), b)

    def test_canonical_matches_cinder_format(self):
        snap = load_snapshot()
        b = json.loads(CINDER.read_text(encoding="utf-8"))
        ir = import_build(b, snap)
        ir["meta"]["text_mode"] = "canonical"
        self.assertEqual(emit_build(ir, "by_level")["passives"], b["passives"])

    def test_full_to_by_level_matches_original(self):
        snap = load_snapshot()
        full = json.loads((ROOT / "examples" / "cinder-anvil" / "Cinder Anvil - Completo.build").read_text(encoding="utf-8"))
        by_level = json.loads(CINDER.read_text(encoding="utf-8"))
        self.assertEqual(emit_build(import_build(full, snap), "by_level"), by_level)

    def test_edit_regenerates_only_that_text(self):
        snap = load_snapshot()
        b = json.loads(CINDER.read_text(encoding="utf-8"))
        ir = import_build(b, snap)
        ir["tree"]["nodes"][0]["note"] = "edited"
        out = emit_build(ir, "by_level")
        self.assertIn("edited", out["passives"][1]["additional_text"])
        self.assertEqual(out["passives"][2], b["passives"][2])


class ValidatorTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.snap = load_snapshot()
        cls.base = json.loads(CINDER.read_text(encoding="utf-8"))

    def codes(self, b):
        # points_over: the hand-made builds counted 24 weapon set points as regular points (known issue)
        # too_many_skills: this build lists 10 skills at level 100 (one over the in-game limit of 9; a warning here)
        return {f.code for f in validate_build(b, self.snap).findings
                if f.severity != "info" and f.code not in ("points_over", "too_many_skills")}

    def test_clean(self):
        self.assertEqual(self.codes(self.base), set())

    def test_mutations(self):
        cases = []
        b = copy.deepcopy(self.base); b["passives"][1]["id"] = "nope"; cases.append((b, "unknown_passive"))
        b = copy.deepcopy(self.base); p = b["passives"]; p[2], p[40] = p[40], p[2]; cases.append((b, "out_of_order"))
        b = copy.deepcopy(self.base); b["passives"].insert(5, {"id": "lightning14"}); cases.append((b, "disconnected"))
        b = copy.deepcopy(self.base); b["ascendancy"] = "Witch1"; cases.append((b, "wrong_ascendancy"))
        b = copy.deepcopy(self.base); b["passives"][3]["weapon_set"] = 5; cases.append((b, "bad_weapon_set"))
        b = copy.deepcopy(self.base)
        b["skills"][0]["support_skills"].append({"id": "Metadata/Items/Gem/SupportGemEnduringImpactTwo",
                                                 "level_interval": [5, 100]})
        cases.append((b, "same_family"))
        b = copy.deepcopy(self.base); b["skills"][0]["id"] = "Metadata/Items/Gems/SupportGemFireInfusion"
        cases.append((b, "support_as_skill"))
        b = copy.deepcopy(self.base); b["inventory_slots"][0]["inventory_id"] = "Weapon9"; cases.append((b, "unknown_slot"))
        b = copy.deepcopy(self.base); b["foo"] = 1; cases.append((b, "unknown_field"))
        b = copy.deepcopy(self.base)
        b["skills"][1]["support_skills"] += [{"id": "Metadata/Items/Gems/SupportGemPierce"},
                                             {"id": "Metadata/Items/Gems/SupportGemMartialTempo"}]
        cases.append((b, "too_many_supports"))
        for build, code in cases:
            with self.subTest(code=code):
                self.assertIn(code, self.codes(build))


class WorkspaceTest(unittest.TestCase):
    def test_import_render_bump_cache_diff(self):
        snap = load_snapshot()
        with tempfile.TemporaryDirectory() as tmp:
            ws = Workspace.create("t", {"name": "t"}, root=Path(tmp))
            ir = import_build(json.loads(CINDER.read_text(encoding="utf-8")), snap)
            ws.add_version(ir, "import")
            r1 = ws.render()
            self.assertTrue(r1["emitted"] and all(r1["ok"].values()))
            self.assertFalse(ws.render()["emitted"], "second render must hit the cache")
            v2 = ws.bump("edit")
            irp = ws.version_dir(v2) / "ir.json"
            ir2 = json.loads(irp.read_text(encoding="utf-8"))
            ir2["skills"][0]["supports"].pop()
            irp.write_text(json.dumps(ir2), encoding="utf-8")
            r2 = ws.render()
            self.assertTrue(r2["emitted"])
            self.assertTrue(all("v2" in f for f in r2["files"]))
            self.assertIn("Boneshatter", (ws.version_dir(v2) / "diff.md").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
