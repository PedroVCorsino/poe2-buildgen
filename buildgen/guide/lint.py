"""Lint for the prose slots of a guide.

Rules (each finding: severity, slot, code, message, excerpt):

* missing_slot (error): a required slot has no prose.
* placeholder (error): leftover TODO / {{...}} / <!-- PROSE ... --> in prose.
* unbacked_number (error): a number in prose that is neither in the generated parts of the guide (tables, node
  and gem texts of this build) nor in a unit carrying an F/I/T label. A percentage must match a percentage.
  Limitation: bare integers are weakly checked, because the appendix lists every order and level number. A "unit" is a line: a paragraph line, a list
  item or a table row. Plain integers below 10 are ignored (counts like "2 slams", "3º trial").
* no_label (warning): a slot with numbers but no F/I/T label at all.
* removed_node / removed_gem (error): prose names a passive or gem the previous version had and this one
  removed (after an iteration the text must follow the build). stale_note is an error in the same case.
  Not raised when the sentence says the thing left the build ("removi X", "X saiu", "no lugar do X",
  "X was dropped", "instead of X"): telling the player what was removed is following the build.
* unknown_gem / unknown_node (warning): prose names a gem or notable/keystone that is not in the build
  (allowed in the 'optional' slot, when the unit is labelled T: a test or plan B, and in a removal sentence).
* unknown_slot (warning): a prose file that matches no slot (typo in the file name).
* untranslated_name (warning): the guide uses another language for names (``meta.names``) and the name table
  has no entry for a skill, support, passive or ascendancy of this build, so it stays in English. Add it to the
  table (``buildgen/locales/names/<lang>.json``, or ``builds/<slug>/locales/names.<lang>.json``).
* english_name (warning): with translated names, prose still uses the English name of a gem or passive of the
  build that the table translates (the player will not find it on screen).
* stale_note (warning): a skill note in ir.json (it goes into the .build comments) names a passive the tree
  no longer has — typical after an iteration.
* close_tag (warning): a note in ir.json has an HTML-style closing tag (``<b>{x}</b>``). The in-game markup has
  no closing tags; write ``<b>{x}``.

The lint never rewrites prose; the agent fixes and re-renders.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from ..data import Snapshot
from .render import REQUIRED_SLOTS, SLOT_IDS, GuideInput, GuideRenderer

LABEL_RE = re.compile(r"(\(\s*[FIT](\s*/\s*[FIT])*\s*\)|\*\*[FIT](/[FIT])*\*\*|\[[FIT]\])")
NUM_RE = re.compile(r"(?<![\w.])[+\-−]?(\d+(?:[.,]\d+)?)(\s?%)?(?![\w])")
# A sentence that says something left the build: "removi X", "X saiu", "no lugar do X", "X was dropped".
REMOVAL_RE = re.compile(
    r"\b(remov\w*|tire[ia]\w*|tiramos|tirad[oa]s?|sai|saiu|saem|sa[ií]ram|sair|saindo|troquei|trocad[oa]s?|"
    r"substitu\w*|cortei|cortad[oa]s?|no lugar d[oae]s?|em vez d[oae]s?|dropped|drop|replaced?|replacing|"
    r"swapped|cut|instead of)\b", re.IGNORECASE)
SENTENCE_RE = re.compile(r"[^.!?;]+[.!?;]*")
CLOSE_TAG_RE = re.compile(r"</[a-z]+>")
PLACEHOLDER_RE = re.compile(r"(\bTODO\b|\{\{|\}\}|<!--\s*(PROSE|GEN))")


@dataclass
class LintFinding:
    severity: str
    slot: str
    code: str
    message: str
    excerpt: str = ""

    def to_dict(self) -> dict:
        return self.__dict__.copy()


def _norm(num: str) -> str:
    v = float(num.replace(",", "."))
    return str(int(v)) if v == int(v) else f"{v:g}"


def numbers_in(text: str) -> set[str]:
    """Normalized numbers; percentages are also kept as '<n>%' so '20%' only matches a percentage."""
    out = set()
    for m in NUM_RE.finditer(text):
        n = _norm(m.group(1))
        out.add(n + "%" if m.group(2) else n)
    return out


def removal_context(unit: str, pos: int) -> bool:
    """True if the sentence of ``unit`` that contains position ``pos`` says something was removed."""
    for m in SENTENCE_RE.finditer(unit):
        if m.start() <= pos < m.end():
            return bool(REMOVAL_RE.search(m.group(0)))
    return False


def _units(text: str) -> list[str]:
    return [line for line in text.splitlines() if line.strip()]


def generated_corpus(gi: GuideInput) -> str:
    """Everything the guide states from data: rendered tables (without prose) + texts of this build's nodes/gems."""
    bare = GuideInput(gi.ir, gi.snap, gi.lang, {}, gi.profile, gi.files, gi.validation, gi.locale_dir,
                      names=gi.names, names_dir=gi.names_dir)
    r = GuideRenderer(bare)
    parts = [r.render()]
    snap = gi.snap
    tree = gi.ir["tree"]
    for n in tree["nodes"] + tree.get("ascendancy", []) + tree.get("weapon_set_nodes", []):
        node = snap.nodes.get(n["sid"]) or {}
        parts += node.get("stats", [])
        parts.append(n.get("note") or "")
    for s in gi.ir.get("skills", []):
        parts.append(s.get("note") or "")
        for sp in s.get("supports", []):
            parts.append(sp.get("note") or "")
    for g in gi.ir.get("gear", []):
        parts.append(g.get("note") or "")
    parts.append(gi.ir["meta"].get("description") or "")
    return "\n".join(parts)


_NAME_CACHE: dict = {}


def _name_index(snap: Snapshot) -> tuple[dict, dict]:
    """Gem names and notable/keystone names worth checking. Names that are also ordinary game words (they
    show up inside the texts of 3+ other passives, like 'Endurance') are left out: prose uses them as words."""
    key = id(snap)
    if key in _NAME_CACHE:
        return _NAME_CACHE[key]
    gems = {}
    for g in snap.gems.values():
        name = g.get("name") or ""
        if len(name) >= 5 and not g.get("isLineage"):
            gems.setdefault(name, set()).add(g["gameId"])
    texts = [(sid, " ".join(n.get("stats", []))) for sid, n in snap.nodes.items()]
    nodes = {}
    for sid, n in snap.nodes.items():
        name = n.get("name") or ""
        if n["kind"] in ("notable", "keystone") and len(name) >= 4 and not n.get("ascendancy"):
            nodes.setdefault(name, set()).add(sid)
    word = {name: re.compile(r"\b" + re.escape(name) + r"\b") for name in nodes}
    common = set()
    for name, rx in word.items():
        hits = 0
        for sid, t in texts:
            if sid not in nodes[name] and rx.search(t):
                hits += 1
                if hits >= 3:
                    common.add(name)
                    break
    for name in common | {g for g in gems if g in nodes}:
        nodes.pop(name, None)
    _NAME_CACHE[key] = (gems, nodes)
    return gems, nodes


def lint_prose(gi: GuideInput) -> list[LintFinding]:
    out: list[LintFinding] = []
    for slot in gi.prose:
        if slot not in SLOT_IDS:
            out.append(LintFinding("warning", slot, "unknown_slot",
                                   f"prose/{slot}.md matches no slot; valid: {', '.join(SLOT_IDS)}"))
    for slot in sorted(REQUIRED_SLOTS):
        if not (gi.prose.get(slot) or "").strip():
            out.append(LintFinding("error", slot, "missing_slot", f"required prose slot '{slot}' is empty"))

    corpus = generated_corpus(gi)
    backed = numbers_in(corpus)
    # Names that legitimately appear without being gems/passives of the build: mechanic words inside the
    # allocated passives' texts ("Endurance"), item-granted skills named in gear notes ("Raise Shield"),
    # skills granted by ascendancy nodes ("Grants Skill: Manifest Weapon"). Free-text notes do not count.
    tree = gi.ir["tree"]
    data_terms = "\n".join(st for n in tree["nodes"] + tree.get("weapon_set_nodes", []) + tree.get("ascendancy", [])
                           for st in (gi.snap.nodes.get(n["sid"]) or {}).get("stats", []))
    gear_terms = "\n".join(g.get("note") or "" for g in gi.ir.get("gear", []))
    gem_names, node_names = _name_index(gi.snap)
    build_gems = {s["id"] for s in gi.ir.get("skills", [])} | {
        sp["id"] for s in gi.ir.get("skills", []) for sp in s.get("supports", [])}
    tree = gi.ir["tree"]
    build_nodes = {n["sid"] for n in tree["nodes"] + tree.get("weapon_set_nodes", []) + tree.get("ascendancy", [])}
    gem_re = re.compile(r"\b(" + "|".join(re.escape(n) for n in sorted(gem_names, key=len, reverse=True)) + r")\b")
    node_re = re.compile(r"\b(" + "|".join(re.escape(n) for n in sorted(node_names, key=len, reverse=True)) + r")\b")

    for slot, text in gi.prose.items():
        if slot not in SLOT_IDS:
            continue
        if PLACEHOLDER_RE.search(text):
            out.append(LintFinding("error", slot, "placeholder", "leftover placeholder in prose",
                                   PLACEHOLDER_RE.search(text).group(0)))
        has_label = False
        has_numbers = False
        for unit in _units(text):
            labelled = bool(LABEL_RE.search(unit))
            has_label |= labelled
            for m in NUM_RE.finditer(unit):
                num, pct = m.group(1), m.group(2)
                if not pct and "." not in num and "," not in num and int(num) < 10:
                    continue
                has_numbers = True
                if labelled or (_norm(num) + ("%" if pct else "")) in backed:
                    continue
                out.append(LintFinding("error", slot, "unbacked_number",
                                       f"'{m.group(0).strip()}' is not in the generated data and the line has no "
                                       f"F/I/T label", unit.strip()[:160]))
            # optional ideas, test lines (T) and revision lines ("v2: Flare saiu…") may name what is not in the build
            if slot == "optional" or re.search(r"\*\*T\*\*|\(T\)|\[T\]", unit) or re.search(r"\bv\d+\b", unit):
                continue
            for m in gem_re.finditer(unit):
                if removal_context(unit, m.start()):
                    continue
                if gem_names[m.group(1)] & gi.removed and not (gem_names[m.group(1)] & build_gems):
                    out.append(LintFinding("error", slot, "removed_gem",
                                           f"mentions gem '{m.group(1)}', removed in this version: update the text",
                                           unit.strip()[:160]))
                    continue
                # names the build's own texts already use (item-granted skills like Raise Shield) are fine
                if not (gem_names[m.group(1)] & build_gems) and m.group(1) not in data_terms + gear_terms:
                    out.append(LintFinding("warning", slot, "unknown_gem",
                                           f"mentions gem '{m.group(1)}', which is not in the build",
                                           unit.strip()[:160]))
            for m in node_re.finditer(unit):
                if removal_context(unit, m.start()):
                    continue
                if node_names[m.group(1)] & gi.removed and not (node_names[m.group(1)] & build_nodes):
                    out.append(LintFinding("error", slot, "removed_node",
                                           f"mentions passive '{m.group(1)}', removed in this version: update the text",
                                           unit.strip()[:160]))
                    continue
                # a notable named like a mechanic ("Endurance") is fine when the build's texts use the word
                if not (node_names[m.group(1)] & build_nodes) and m.group(1) not in data_terms:
                    out.append(LintFinding("warning", slot, "unknown_node",
                                           f"mentions passive '{m.group(1)}', which is not allocated",
                                           unit.strip()[:160]))
        if has_numbers and not has_label:
            out.append(LintFinding("warning", slot, "no_label", "slot has numbers but no F/I/T label"))
    out += _name_findings(gi, build_gems, build_nodes)
    # Notes inside the IR (they go into the .build comments) that name passives the tree no longer has.
    for s in gi.ir.get("skills", []):
        for m in node_re.finditer(s.get("note") or ""):
            if not (node_names[m.group(1)] & build_nodes) and m.group(1) not in data_terms:
                out.append(LintFinding("error" if node_names[m.group(1)] & gi.removed else "warning",
                                       "ir:skills", "stale_note",
                                       f"the note of {gi.snap.gems.get(s['id'], {}).get('name', s['id'])} mentions "
                                       f"passive '{m.group(1)}', which is not allocated", (s.get("note") or "")[:160]))
    # HTML-style closers in IR notes: they are not in-game markup and used to leak into the guide as "</b>".
    for where, items in (("ir:skills", gi.ir.get("skills", [])), ("ir:gear", gi.ir.get("gear", []))):
        for it in items:
            notes = [it.get("note") or ""] + [sp.get("note") or "" for sp in it.get("supports", [])]
            for note in notes:
                if CLOSE_TAG_RE.search(note):
                    out.append(LintFinding("warning", where, "close_tag",
                                           f"note has '{CLOSE_TAG_RE.search(note).group(0)}': the in-game markup has "
                                           f"no closing tags, write <b>{{x}} without </b>", note[:160]))
    return out


def _name_findings(gi: GuideInput, build_gems: set, build_nodes: set) -> list[LintFinding]:
    """Findings about translated names (only when ``gi.names`` is not English)."""
    if (gi.names or "en") == "en":
        return []
    renderer = GuideRenderer(GuideInput(gi.ir, gi.snap, gi.lang, {}, gi.profile, gi.files, gi.validation,
                                        gi.locale_dir, names=gi.names, names_dir=gi.names_dir))
    renderer.render()
    out = []
    labels = {"classes": "class", "ascendancies": "ascendancy", "gems": "gem", "passives": "passive"}
    for kind, missing in renderer.names.missing.items():
        if missing:
            out.append(LintFinding("warning", "names", "untranslated_name",
                                   f"{len(missing)} {labels[kind]} name(s) with no {gi.names} entry stay in English; "
                                   f"add them to the name table (buildgen/locales/names/{gi.names}.json or "
                                   f"builds/<slug>/locales/names.{gi.names}.json)", "; ".join(sorted(missing))))
    # English names of this build's gems/notables that the table translates, still used in prose
    table = renderer.names.table
    english = {}
    for gid in build_gems:
        en = (gi.snap.gems.get(gid) or {}).get("name")
        if en in table["gems"] and table["gems"][en] != en and len(en) >= 5:
            english[en] = table["gems"][en]
    for sid in build_nodes:
        node = gi.snap.nodes.get(sid) or {}
        en = node.get("name")
        if node.get("kind") in ("notable", "keystone") and en in table["passives"] and table["passives"][en] != en:
            english[en] = table["passives"][en]
    if english:
        rx = re.compile(r"\b(" + "|".join(re.escape(n) for n in sorted(english, key=len, reverse=True)) + r")\b")
        for slot, text in gi.prose.items():
            for unit in _units(text):
                for m in rx.finditer(unit):
                    out.append(LintFinding("warning", slot, "english_name",
                                           f"'{m.group(1)}' is shown as '{english[m.group(1)]}' in this guide: "
                                           f"use that name", unit.strip()[:160]))
    return out


def format_lint(findings: list[LintFinding]) -> str:
    if not findings:
        return "lint: clean"
    lines = []
    for f in findings:
        lines.append(f"[{f.severity}] {f.slot}: {f.code}: {f.message}" + (f"\n    > {f.excerpt}" if f.excerpt else ""))
    errs = sum(f.severity == "error" for f in findings)
    lines.append(f"lint: {errs} error(s), {len(findings) - errs} warning(s)")
    return "\n".join(lines)
