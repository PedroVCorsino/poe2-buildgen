"""Controller buttons: the ``skills[].button`` IR field, the in-game note, locks, feedback and the guide layout."""
from __future__ import annotations

import copy
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from buildgen.buildfile.emitter import emit_build  # noqa: E402
from buildgen.buildfile.importer import import_build  # noqa: E402
from buildgen.data import load_snapshot  # noqa: E402
from buildgen.guide.render import GuideInput, render_guide  # noqa: E402
from buildgen.iterate.feedback import apply_effects_to_ir  # noqa: E402
from buildgen.iterate.locks import check_locks, make_lock  # noqa: E402
from buildgen.model.ir import (button_conflicts, gamepad_combo, normalize_button, note_with_button,  # noqa: E402
                               skill_button, validate_ir)

CINDER = ROOT / "corpus" / "imported_ok" / "Cinder Anvil - Completo.build"
GEM = "Metadata/Items/Gems/SkillGem"


def sk(name: str, button=..., levels=(1, 100), note: str | None = None) -> dict:
    s = {"id": GEM + name, "levels": list(levels), "supports": []}
    if button is not ...:
        s["button"] = button
    if note is not None:
        s["note"] = note
    return s


class ButtonFieldTest(unittest.TestCase):
    def test_field_wins_over_note_and_note_is_the_fallback(self):
        self.assertEqual(skill_button(sk("X", "RT", note="<b>{[RB] old}")), "RT")
        self.assertEqual(skill_button(sk("X", note="<b>{[LT+A] Heavy Stun.} rest")), "LT+A")
        self.assertIsNone(skill_button(sk("X", None, note="<b>{[RB] old}")))   # explicit: no button
        self.assertIsNone(skill_button(sk("X", note="plain note")))

    def test_gamepad_combo(self):
        self.assertEqual(gamepad_combo("lt + rt"), ("LT", "RT"))
        self.assertEqual(normalize_button(" lt+a "), "LT+A")
        self.assertIsNone(gamepad_combo("teste"))
        self.assertIsNone(gamepad_combo("LT+LT"))
        self.assertEqual(normalize_button("teste"), "teste")

    def test_validate(self):
        base = {"ir_version": 1, "meta": {"name": "x", "version": 1}, "tree": {"nodes": []}}
        ok = dict(base, skills=[sk("A", "LT+RT"), sk("B", None), sk("C")])
        self.assertEqual(validate_ir(ok), [])
        bad = dict(base, skills=[sk("A", ""), sk("B", "[RT]"), sk("C", 3)])
        self.assertEqual(len(validate_ir(bad)), 3)

    def test_conflicts_only_for_gamepad_buttons_with_overlapping_levels(self):
        skills = [sk("A", "LT+RT", (14, 30)), sk("B", "lt+rt", (31, 100)), sk("C", "LT+RT", (41, 100)),
                  sk("D", "teste"), sk("E", "teste")]
        self.assertEqual(button_conflicts(skills), [("LT+RT", 1, 2, 41)])

    def test_note_with_button(self):
        self.assertEqual(note_with_button("<b>{[RB] Quebra.} x", "LT+A"), "<b>{[LT+A] Quebra.} x")
        self.assertEqual(note_with_button("[RB] x", "A"), "[A] x")
        self.assertEqual(note_with_button("Quebra.", "A"), "<b>{[A]} Quebra.")
        self.assertEqual(note_with_button("", "A"), "<b>{[A]}")


class ButtonBuildTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.snap = load_snapshot()
        cls.ir = import_build(json.loads(CINDER.read_text(encoding="utf-8")), cls.snap)

    def skill(self, ir, suffix):
        return next(s for s in ir["skills"] if s["id"].endswith(suffix))

    def test_emitter_writes_the_button_into_the_in_game_note(self):
        ir = copy.deepcopy(self.ir)
        self.skill(ir, "RollingSlam")["button"] = "RB"
        out = {s["id"]: s for s in emit_build(ir)["skills"] if isinstance(s, dict)}
        self.assertTrue(out[GEM + "RollingSlam"]["additional_text"].startswith("<b>{[RB] "))
        # skills without the field keep their note untouched (imported builds round-trip)
        orig = {s["id"]: s for s in emit_build(self.ir)["skills"] if isinstance(s, dict)}
        self.assertEqual(out[GEM + "Boneshatter"], orig[GEM + "Boneshatter"])

    def test_feedback_button_action_sets_the_field(self):
        ir = copy.deepcopy(self.ir)
        apply_effects_to_ir(ir, [{"type": "skill", "action": "button", "gem": "Rolling Slam", "button": "lt+rb"}],
                            self.snap)
        s = self.skill(ir, "RollingSlam")
        self.assertEqual(s["button"], "LT+RB")
        self.assertTrue(s["note"].startswith("<b>{[LT+RB] "))   # legacy tag kept in sync
        apply_effects_to_ir(ir, [{"type": "skill", "action": "add", "gem": "Sunder", "button": "Y",
                                  "levels": [31, 100]}], self.snap)
        self.assertEqual(self.skill(ir, "Sunder")["button"], "Y")

    def test_button_lock_reads_the_field(self):
        locks = []
        make_lock(self.snap, locks, "button", "Rolling Slam", value="rt")
        ir = copy.deepcopy(self.ir)
        self.assertEqual(check_locks(ir, locks, self.snap), [])
        self.skill(ir, "RollingSlam")["button"] = "RT"
        self.assertEqual(check_locks(ir, locks, self.snap), [])
        self.skill(ir, "RollingSlam")["button"] = "RB"
        self.assertEqual(len(check_locks(ir, locks, self.snap)), 1)

    def test_guide_controller_layout(self):
        ir = copy.deepcopy(self.ir)
        self.skill(ir, "Boneshatter")["button"] = "LT+A"
        self.skill(ir, "RollingSlam")["button"] = "LT+RT"     # now clashes with Perfect Strike/Supercharged Slam
        text = render_guide(GuideInput(ir, self.snap, "pt-BR", {}))
        part = text.split("<!-- GEN:controls -->")[1].split("<!-- /GEN -->")[0]
        rows = [r for r in part.strip().splitlines() if r.startswith("| **")]
        self.assertEqual([r.split("|")[1].strip() for r in rows],
                         ["**X**", "**Y**", "**RB**", "**LT+A**", "**LT+B**", "**LT+X**", "**LT+Y**", "**LT+RT**",
                          "**LT+LB**", "**sem botão**"])   # legacy "[sem botão]" note tag = a label
        self.assertIn("| **LT+B** | Leap Slam (22–51) → livre (52+) |", part)
        self.assertIn("| **LT+Y** | Hammer of the Gods (52+) |", part)
        self.assertIn("| **LT+RT** | Rolling Slam (1+) ⚠ → Perfect Strike (14–40) ⚠ → Supercharged Slam (41+) ⚠ |",
                      part)
        self.assertIn("| **sem botão** | Herald of Ash (10+) |", part)
        self.assertIn("⚠ = duas skills no mesmo botão", part)
        self.assertIn("| **LT+A** | **Boneshatter** | 1+ |", text)   # skills table uses the field too

    def test_guide_gap_between_skills_and_english(self):
        ir = copy.deepcopy(self.ir)
        ir["skills"] = [sk("MoltenBlast", "X", (14, 21)), sk("VolcanicFissure", "X", (31, 100)),
                        sk("Boneshatter", "teste", (1, 40)), sk("HeraldOfAsh", None, (10, 100))]
        ir["skills"][0]["id"] = "Metadata/Items/Gem/SkillGemMoltenBlast"   # (sic) the snapshot's id
        text = render_guide(GuideInput(ir, self.snap, "en", {}))
        self.assertIn("### Controller layout", text)
        self.assertIn("| **X** | Molten Blast (14–21) → free (22–30) → Volcanic Fissure (31+) |", text)
        self.assertIn("| **teste** | Boneshatter (1–40) |", text)   # labels: no "free", listed after gamepad rows
        self.assertIn("| no button | Herald of Ash (10+) |", text)   # button: null
        self.assertNotIn("⚠ = two skills", text)

    def test_no_buttons_no_layout(self):
        ir = copy.deepcopy(self.ir)
        for s in ir["skills"]:
            s["button"] = None
        self.assertNotIn("GEN:controls", render_guide(GuideInput(ir, self.snap, "en", {})))


if __name__ == "__main__":
    unittest.main()
