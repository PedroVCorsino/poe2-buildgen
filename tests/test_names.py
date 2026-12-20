"""Translated names in the guide (guide --names): name tables, renderer, lint and workspace option."""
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
from buildgen.guide.names import KINDS, NAMES_DIR, Names, NamesError, available_name_languages  # noqa: E402
from buildgen.guide.render import GuideInput, load_prose, render_guide  # noqa: E402

CINDER = ROOT / "corpus" / "imported_ok" / "Cinder Anvil - Completo.build"
PROSE = ROOT / "examples" / "cinder-anvil" / "prose"
# Cinder Anvil names used by the tests (overrides written to a temporary workspace table)
OVERRIDES = {"gems": {"Hammer of the Gods": "Martelo dos Deuses"}, "passives": {"Cruel Methods": "Métodos Cruéis"}}


class NameTableTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.snap = load_snapshot()

    def test_pt_br_is_available(self):
        self.assertIn("pt-BR", available_name_languages())
        self.assertIn("en", available_name_languages())

    def test_builtin_tables_use_english_names_from_the_snapshot(self):
        """Every key must be a real English name, or the entry can never match (typos, renamed gems)."""
        known = {
            "classes": {a.get("class") for a in self.snap.ascendancies.values()},
            "ascendancies": {a.get("name") for a in self.snap.ascendancies.values()},
            "gems": {g.get("name") for g in self.snap.gems.values()},
            "passives": {n.get("name") for n in self.snap.nodes.values()},
        }
        for path in NAMES_DIR.glob("*.json"):
            data = json.loads(path.read_text(encoding="utf-8"))
            self.assertLessEqual(set(data) - {"_source"}, set(KINDS), path.name)
            for kind in KINDS:
                for en, local in data.get(kind, {}).items():
                    self.assertIn(en, known[kind], f"{path.name}: {kind} '{en}' is not in the snapshot")
                    self.assertTrue(local.strip(), f"{path.name}: {kind} '{en}' has an empty name")

    def test_known_pt_br_names(self):
        n = Names("pt-BR")
        self.assertEqual(n.cls("Monk"), "Monge")
        self.assertEqual(n.ascendancy("Martial Artist"), "Artista Marcial")
        self.assertEqual(n.gem("Killing Palm"), "Palma Mortal")
        self.assertEqual(n.passive("Hollow Palm Technique"), "Técnica da Palma Côncava")
        self.assertFalse(any(n.missing.values()))

    def test_missing_names_stay_english_and_are_recorded(self):
        n = Names("pt-BR")
        self.assertEqual(n.gem("No Such Gem"), "No Such Gem")
        self.assertEqual(n.missing["gems"], {"No Such Gem"})

    def test_english_is_identity(self):
        n = Names("en")
        self.assertFalse(n.active)
        self.assertEqual(n.gem("Killing Palm"), "Killing Palm")
        self.assertFalse(any(n.missing.values()))

    def test_unknown_language_fails(self):
        with self.assertRaises(NamesError):
            Names("xx")

    def test_workspace_table_wins(self):
        tmp = Path(tempfile.mkdtemp())
        try:
            (tmp / "names.pt-BR.json").write_text(json.dumps({"gems": {"Killing Palm": "Outra Palma"}}),
                                                  encoding="utf-8")
            n = Names("pt-BR", tmp)
            self.assertEqual(n.gem("Killing Palm"), "Outra Palma")
            self.assertEqual(n.cls("Monk"), "Monge")        # built-in entries still apply
        finally:
            shutil.rmtree(tmp)


class GuideNamesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.snap = load_snapshot()
        cls.ir = import_build(json.loads(CINDER.read_text(encoding="utf-8")), cls.snap)
        cls.prose = load_prose(PROSE)
        cls.tmp = Path(tempfile.mkdtemp())
        (cls.tmp / "names.pt-BR.json").write_text(json.dumps(OVERRIDES), encoding="utf-8")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp)

    def gi(self, names="en", prose=None):
        return GuideInput(self.ir, self.snap, "pt-BR", self.prose if prose is None else prose,
                          names=names, names_dir=self.tmp)

    def test_default_keeps_english_names(self):
        text = render_guide(self.gi())
        self.assertIn("| **LT+Y** | **Hammer of the Gods** | 52+ |", text)
        self.assertIn("## 2. Ascendancy — Smith of Kitava", text)
        self.assertNotIn("Ferreiro de Kitava", text)

    def test_pt_br_names_in_generated_parts(self):
        text = render_guide(self.gi("pt-BR"))
        self.assertIn("— Guerreiro Ferreiro de Kitava ·", text.splitlines()[0])
        self.assertIn("## 2. Ascendancy — Ferreiro de Kitava", text)
        self.assertIn("| **LT+Y** | **Martelo dos Deuses** | 52+ |", text)
        self.assertIn("| 119 | 96 | **Métodos Cruéis** |", text)
        self.assertIn("Presence Present → Unexpected Finesse → Métodos Cruéis", text)   # untranslated stay English
        self.assertIn("cliente do jogo em pt-BR", text)                                  # the note says so

    def test_lint_reports_untranslated_names(self):
        findings = lint_prose(self.gi("pt-BR"))
        missing = [f for f in findings if f.code == "untranslated_name"]
        self.assertTrue(missing)
        self.assertTrue(all(f.severity == "warning" for f in missing))
        excerpts = " ".join(f.excerpt for f in missing)
        self.assertIn("Unexpected Finesse", excerpts)
        self.assertNotIn("Cruel Methods", excerpts)
        self.assertFalse([f for f in lint_prose(self.gi()) if f.code in ("untranslated_name", "english_name")])

    def test_lint_flags_english_names_in_prose(self):
        prose = dict(self.prose)
        prose["rotation"] = "Use o Hammer of the Gods no boss."
        hits = [f for f in lint_prose(self.gi("pt-BR", prose)) if f.code == "english_name" and f.slot == "rotation"]
        self.assertEqual(len(hits), 1)
        self.assertIn("Martelo dos Deuses", hits[0].message)
        prose["rotation"] = "Use o Martelo dos Deuses no boss."
        self.assertFalse([f for f in lint_prose(self.gi("pt-BR", prose))
                          if f.code == "english_name" and f.slot == "rotation"])

    def test_example_prose_stays_clean_of_errors(self):
        errs = [f for f in lint_prose(self.gi("pt-BR")) if f.severity == "error"]
        self.assertEqual(errs, [])


class WorkspaceNamesTest(unittest.TestCase):
    def test_guide_names_option(self):
        from buildgen.workspace.workspace import Workspace
        tmp = Path(tempfile.mkdtemp())
        try:
            snap = load_snapshot()
            ir = import_build(json.loads(CINDER.read_text(encoding="utf-8")), snap)
            ws = Workspace.create("cinder", {"name": "Cinder Anvil", "lang": "pt-BR"}, root=tmp)
            ws.add_version(ir, "import")
            ws.render()
            builds = {p.name: p.read_bytes() for p in ws.version_dir().glob("*.build")}
            shutil.copytree(PROSE, ws.version_dir() / "prose", dirs_exist_ok=True)
            (ws.path / "locales").mkdir(exist_ok=True)
            (ws.path / "locales" / "names.pt-BR.json").write_text(json.dumps(OVERRIDES), encoding="utf-8")

            res = ws.guide(names="pt-BR")
            self.assertEqual(res["errors"], 0)
            guide = (ws.version_dir() / res["guide"]).read_text(encoding="utf-8")
            self.assertIn("**Martelo dos Deuses**", guide)          # workspace table is used
            self.assertIn("Ferreiro de Kitava", guide)              # built-in table too
            self.assertEqual(ws.ir()["meta"]["names"], "pt-BR")

            # the choice is kept: a plain re-render and a new version keep the names
            res = ws.guide()
            self.assertIn("Ferreiro de Kitava", (ws.version_dir() / res["guide"]).read_text(encoding="utf-8"))
            v2 = ws.bump("next")
            self.assertEqual(ws.ir(v2)["meta"]["names"], "pt-BR")

            # .build files do not change
            ws.render(1, force=True)
            self.assertEqual({p.name: p.read_bytes() for p in ws.version_dir(1).glob("*.build")}, builds)

            # back to English removes the field
            ws.guide(names="en")
            self.assertNotIn("names", ws.ir()["meta"])
            with self.assertRaises(NamesError):
                ws.guide(names="xx")
        finally:
            shutil.rmtree(tmp)


if __name__ == "__main__":
    unittest.main()
