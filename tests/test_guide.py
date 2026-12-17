"""Guide renderer (S9), prose lint and review flow (S10)."""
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
from buildgen.guide.lint import lint_prose  # noqa: E402
from buildgen.guide.render import GuideInput, load_prose, render_guide, strip_markup  # noqa: E402
from buildgen.guide.review import validate_review  # noqa: E402

CINDER = ROOT / "corpus" / "imported_ok" / "Cinder Anvil - Completo.build"
PROSE = ROOT / "examples" / "cinder-anvil" / "prose"


class GuideTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.snap = load_snapshot()
        cls.ir = import_build(json.loads(CINDER.read_text(encoding="utf-8")), cls.snap)
        cls.prose = load_prose(PROSE)

    def gi(self, prose=None):
        return GuideInput(self.ir, self.snap, "pt-BR", self.prose if prose is None else prose)

    def codes(self, prose):
        return [(f.slot, f.code) for f in lint_prose(self.gi(prose))]

    def test_markup(self):
        self.assertEqual(strip_markup("<b>{Set 1: <red>{martelo}} x"), "**Set 1: martelo** x")

    def test_missing_prose_is_visible_and_fails_lint(self):
        text = render_guide(self.gi({}))
        self.assertIn("**TODO (summary)**", text)
        errs = {slot for slot, code in self.codes({}) if code == "missing_slot"}
        self.assertEqual(errs, {"summary", "how_it_works", "rotation", "risks"})

    def test_generated_parts_match_the_build(self):
        text = render_guide(self.gi())
        self.assertIn("| Final (lvl ~96) | 119 | Presence Present → Unexpected Finesse → Cruel Methods |", text)
        self.assertIn("| inc armour | 45% | 115% | 160% | 160% | 196% | 226% | 271% |", text)
        self.assertIn("Escolhas de atributo: 27× +5 Str.", text)
        self.assertIn("| **LT+Y** | **Hammer of the Gods** | 52+ |", text)
        self.assertIn("| 119 | 96 | **Cruel Methods** |", text)
        self.assertIn("## 2. Ascendancy — Smith of Kitava", text)
        self.assertNotIn("⚠ |", text)   # no attribute deficit in any phase

    def test_example_prose_is_clean(self):
        self.assertEqual([f.to_dict() for f in lint_prose(self.gi())], [])

    def test_lint_catches_problems(self):
        bad = dict(self.prose)
        bad["how_it_works"] = self.prose["how_it_works"] + "\n- Este nó dá 37% de dano extra."
        bad["risks"] = self.prose["risks"] + "\nTODO revisar"
        bad["rotation"] = self.prose["rotation"] + "\n- Use Lightning Arrow no boss."
        bad["tree"] = "Some 12 linhas (F) e 55% de armour aqui. **I**"
        found = self.codes(bad)
        self.assertIn(("how_it_works", "unbacked_number"), found)
        self.assertIn(("risks", "placeholder"), found)
        self.assertIn(("rotation", "unknown_gem"), found)
        self.assertNotIn(("tree", "unbacked_number"), found)   # labelled line
        bad2 = {**self.prose, "tree": "Armour total de 271% na árvore."}
        self.assertNotIn(("tree", "unbacked_number"), self.codes(bad2))   # backed by the sums table
        bad3 = {**self.prose, "tree": "Armour total de 270% na árvore."}
        self.assertIn(("tree", "unbacked_number"), self.codes(bad3))


    def test_removed_passive_in_prose_is_an_error(self):
        flare = next(sid for sid, n in self.snap.nodes.items() if n["name"] == "Flare" and n["kind"] == "notable")
        ir = json.loads(json.dumps(self.ir))
        ir["tree"]["nodes"] = [n for n in ir["tree"]["nodes"] if n["sid"] != flare]
        gi = GuideInput(ir, self.snap, "pt-BR", self.prose, removed={flare})
        codes = {(f.slot, f.code) for f in lint_prose(gi)}
        self.assertIn(("summary", "removed_node"), codes)
        self.assertIn(("ir:skills", "stale_note"), codes)


class ReviewTest(unittest.TestCase):
    def test_schema(self):
        ok = {"verdict": "pass", "findings": []}
        self.assertEqual(validate_review(ok), [])
        self.assertTrue(validate_review({"verdict": "maybe", "findings": []}))
        major = {"severity": "major", "area": "gems", "where": "x", "problem": "p", "evidence": "e"}
        self.assertTrue(validate_review({"verdict": "pass", "findings": [major]}))
        self.assertEqual(validate_review({"verdict": "changes", "findings": [major]}), [])
        self.assertTrue(validate_review({"verdict": "changes", "findings": [{**major, "area": "vibes"}]}))

    def test_workspace_flow(self):
        from buildgen.workspace.workspace import Workspace
        tmp = Path(tempfile.mkdtemp())
        try:
            snap = load_snapshot()
            ir = import_build(json.loads(CINDER.read_text(encoding="utf-8")), snap)
            ws = Workspace.create("cinder", {"name": "Cinder Anvil", "lang": "pt-BR"}, root=tmp)
            ws.add_version(ir, "import")
            ws.render()
            res = ws.guide()
            self.assertEqual(res["errors"], 4)
            shutil.copytree(PROSE, ws.version_dir() / "prose", dirs_exist_ok=True)
            res = ws.guide()
            self.assertEqual(res["errors"], 0)
            packet = ws.review_packet().read_text(encoding="utf-8")
            self.assertIn("Role: poe2-reviewer", packet)
            self.assertIn("119 · 96 · Cruel Methods", packet)
            ws.record_review({"verdict": "pass", "findings": []})
            v2 = ws.bump("next")
            self.assertTrue((ws.version_dir(v2) / "prose" / "summary.md").exists())
        finally:
            shutil.rmtree(tmp)


if __name__ == "__main__":
    unittest.main()
