"""Iteration (S11): stability, character prefix, feedback, locks, bisect, diff, lint after a change."""
from __future__ import annotations

import copy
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
from buildgen.iterate import bisect as B  # noqa: E402
from buildgen.iterate.character import allocated_prefix, check_prefix, make_character  # noqa: E402
from buildgen.iterate.feedback import validate_entry  # noqa: E402
from buildgen.iterate.locks import check_locks, make_lock  # noqa: E402
from buildgen.optimize.sequence import STABILITY, affected_nodes, plan_tree  # noqa: E402

CINDER = ROOT / "corpus" / "imported_ok" / "Cinder Anvil - Completo.build"
SPEC = ROOT / "examples" / "benchmarks" / "cinder-anvil.json"


class StabilityTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.snap = load_snapshot()
        cls.ir = import_build(json.loads(CINDER.read_text(encoding="utf-8")), cls.snap)
        cls.spec = json.loads(SPEC.read_text(encoding="utf-8"))
        nodes = cls.ir["tree"]["nodes"]
        cls.prior = {"order": [n["sid"] for n in nodes], "attrs": {n["sid"]: n["attr"] for n in nodes if n.get("attr")}}

    def test_no_change_keeps_the_tree(self):
        plan = plan_tree(self.snap, self.spec, prior=self.prior, mu=STABILITY["high"], time_limit=3)
        self.assertEqual(plan.order, self.prior["order"])
        self.assertEqual(plan.attrs, self.prior["attrs"])

    def test_feedback_frees_only_what_it_touched_and_keeps_the_prefix(self):
        new = copy.deepcopy(self.spec)
        new["profile"]["uptimes"]["state:consumed:endurance"] = 0.0
        aff = affected_nodes(self.snap, self.spec, new, self.prior["order"])
        self.assertEqual(sorted(self.snap.nodes[x]["name"] for x in aff),
                         ["Fire Damage if Consumed Endurance Charge", "Fire Damage if Consumed Endurance Charge", "Flare"])
        nodes = self.ir["tree"]["nodes"]
        prefix = [n["sid"] for n in nodes if n["level"] <= 44]
        plan = plan_tree(self.snap, new, prior=self.prior, mu=STABILITY["high"], locked_prefix=prefix,
                         locked_attrs={n["sid"]: n["attr"] for n in nodes if n["level"] <= 44 and n.get("attr")},
                         affected=aff, time_limit=3)
        self.assertEqual(plan.order[:len(prefix)], prefix)
        self.assertEqual(set(self.prior["order"]) - set(plan.order), aff)
        self.assertEqual(len(plan.order), len(self.prior["order"]))

    def test_objective_change_touches_everything(self):
        new = copy.deepcopy(self.spec)
        new["objective"] = {"archetype": "tank"}
        self.assertEqual(affected_nodes(self.snap, self.spec, new, self.prior["order"]), set(self.prior["order"]))


class FilesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.snap = load_snapshot()
        cls.ir = import_build(json.loads(CINDER.read_text(encoding="utf-8")), cls.snap)

    def test_character_prefix(self):
        first = self.ir["tree"]["nodes"][0]["sid"]
        ch = make_character(self.snap, None, 12, 1, missing=[first])
        order, attrs = allocated_prefix(ch, self.ir, self.snap)
        self.assertNotIn(first, order)
        problems = check_prefix(order, self.ir["tree"]["start"]["sid"], self.snap)
        self.assertTrue(problems)   # the first passive connects the second one to the class start
        ok, _ = allocated_prefix(make_character(self.snap, None, 12, 1), self.ir, self.snap)
        self.assertEqual(check_prefix(ok, self.ir["tree"]["start"]["sid"], self.snap), [])

    def test_locks(self):
        locks = []
        make_lock(self.snap, locks, "node", "Skullcrusher")
        make_lock(self.snap, locks, "gem", "Earthquake", "ban")
        make_lock(self.snap, locks, "button", "Rolling Slam", value="RT")
        self.assertEqual(check_locks(self.ir, locks, self.snap), [])
        bad = copy.deepcopy(self.ir)
        bad["tree"]["nodes"] = [n for n in bad["tree"]["nodes"] if self.snap.nodes[n["sid"]]["name"] != "Skullcrusher"]
        for s in bad["skills"]:
            if s["id"].endswith("RollingSlam"):
                s["note"] = s["note"].replace("[RT]", "[RB]")
        msgs = [v["message"] for v in check_locks(bad, locks, self.snap)]
        self.assertEqual(len(msgs), 2)
        with self.assertRaises(ValueError):
            make_lock(self.snap, locks, "node", "Skullcrusher", "ban")

    def test_feedback_validation(self):
        good = {"kind": "dislike", "text": "Earthquake é lento", "effects": [
            {"type": "skill", "action": "remove", "gem": "Infernal Cry"},
            {"type": "assumption", "key": "target:heavy_stunned_enemies", "value": 0.3},
            {"type": "lock", "kind": "gem", "target": "Earthquake", "mode": "ban"}]}
        self.assertEqual(validate_entry(good, self.snap), [])
        bad = {"kind": "rant", "text": "", "effects": [{"type": "assumption", "key": "x", "value": 3},
                                                       {"type": "skill", "action": "add", "gem": "No Such Gem"}]}
        self.assertGreaterEqual(len(validate_entry(bad, self.snap)), 4)

    def test_bisect_finds_a_bad_support(self):
        b = json.loads(CINDER.read_text(encoding="utf-8"))
        sid = lambda s: s if isinstance(s, str) else s["id"]  # noqa: E731
        bad = sid(b["skills"][0]["support_skills"][3])

        def imports(var):
            return not any(sk["id"] == b["skills"][0]["id"] and bad in [sid(x) for x in sk.get("support_skills", [])]
                           for sk in var.get("skills", []))
        st, v = B.start(b)
        rounds = 0
        while not st["done"] and rounds < 20:
            st, v = B.report(b, st, {k: imports(x) for k, x in v.items()})
            rounds += 1
        self.assertIn("support 4 of skill 1", st["result"])
        self.assertTrue(all(len({x["name"] for x in v.values()}) == len(v) for _ in [0]))


class WorkspaceFlowTest(unittest.TestCase):
    def test_feedback_to_new_version(self):
        from buildgen.workspace.workspace import Workspace
        snap = load_snapshot()
        tmp = Path(tempfile.mkdtemp())
        try:
            spec = json.loads(SPEC.read_text(encoding="utf-8"))
            spec.update(name="Cinder Anvil", lang="pt-BR")
            ws = Workspace.create("cinder", spec, root=tmp)
            ws.add_version(import_build(json.loads(CINDER.read_text(encoding="utf-8")), snap), "import")
            ws.save_feedback([{"id": "fb-001", "kind": "dislike", "text": "tira o Leap Slam", "status": "pending",
                               "effects": [{"type": "skill", "action": "remove", "gem": "Leap Slam"},
                                           {"type": "assumption", "key": "target:heavy_stunned_enemies", "value": 0.4}]}])
            res = ws.apply_feedback()
            self.assertEqual(res["new_version"], 2)
            self.assertEqual(set(ws.state["pending"]), {"S2", "S4"})
            self.assertNotIn("Metadata/Items/Gems/SkillGemLeapSlam", [s["id"] for s in ws.ir()["skills"]])
            self.assertEqual(ws.spec["profile"]["uptimes"]["target:heavy_stunned_enemies"], 0.4)
            self.assertEqual(ws.version_spec(1)["profile"]["uptimes"]["target:heavy_stunned_enemies"], 0.5)
            ws.render()
            diff = (ws.version_dir() / "diff.md").read_text(encoding="utf-8")
            self.assertIn("removed skill Leap Slam", diff)
        finally:
            shutil.rmtree(tmp)


if __name__ == "__main__":
    unittest.main()
