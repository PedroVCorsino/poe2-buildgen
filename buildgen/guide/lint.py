"""Lint for the prose slots of a guide.

Rules (each finding: severity, slot, code, message, excerpt):

* missing_slot (error): a required slot has no prose.
* placeholder (error): leftover TODO / {{...}} / <!-- PROSE ... --> in prose.
* unbacked_number (error): a number in prose that is neither in the generated parts of the guide (tables, node
  and gem texts of this build) nor in a unit carrying an F/I/T label. A percentage must match a percentage.
  Limitation: bare integers are weakly checked, because the appendix lists every order and level number. A "unit" is a line: a paragraph line, a list
  item or a table row. Plain integers below 10 are ignored (counts like "2 slams", "3º trial").
* no_label (warning): a slot with numbers but no F/I/T label at all.
* unknown_gem / unknown_node (warning): prose names a gem or notable/keystone that is not in the build
  (allowed in the 'optional' slot, and when the unit is labelled T: a test or plan B).
* unknown_slot (warning): a prose file that matches no slot (typo in the file name).

The lint never rewrites prose; the agent fixes and re-renders.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from ..data import Snapshot
from .render import REQUIRED_SLOTS, SLOT_IDS, GuideInput, GuideRenderer

LABEL_RE = re.compile(r"(\(\s*[FIT](\s*/\s*[FIT])*\s*\)|\*\*[FIT](/[FIT])*\*\*|\[[FIT]\])")
NUM_RE = re.compile(r"(?<![\w.])[+\-−]?(\d+(?:[.,]\d+)?)(\s?%)?(?![\w])")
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


def _units(text: str) -> list[str]:
    return [line for line in text.splitlines() if line.strip()]


def generated_corpus(gi: GuideInput) -> str:
    """Everything the guide states from data: rendered tables (without prose) + texts of this build's nodes/gems."""
    bare = GuideInput(gi.ir, gi.snap, gi.lang, {}, gi.profile, gi.files, gi.validation, gi.locale_dir)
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


def _name_index(snap: Snapshot) -> tuple[dict, dict]:
    gems = {}
    for g in snap.gems.values():
        name = g.get("name") or ""
        if len(name) >= 5 and not g.get("isLineage"):
            gems.setdefault(name, set()).add(g["gameId"])
    nodes = {}
    for sid, n in snap.nodes.items():
        if n["kind"] in ("notable", "keystone") and len(n.get("name") or "") >= 6 and not n.get("ascendancy"):
            nodes.setdefault(n["name"], set()).add(sid)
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
            if slot == "optional" or re.search(r"\*\*T\*\*|\(T\)|\[T\]", unit):
                continue
            for m in gem_re.finditer(unit):
                # names the build's own texts already use (item-granted skills like Raise Shield) are fine
                if not (gem_names[m.group(1)] & build_gems) and m.group(1) not in corpus:
                    out.append(LintFinding("warning", slot, "unknown_gem",
                                           f"mentions gem '{m.group(1)}', which is not in the build",
                                           unit.strip()[:160]))
            for m in node_re.finditer(unit):
                # a notable named like a mechanic ("Endurance") is fine when the build's texts use the word
                if not (node_names[m.group(1)] & build_nodes) and m.group(1) not in corpus:
                    out.append(LintFinding("warning", slot, "unknown_node",
                                           f"mentions passive '{m.group(1)}', which is not allocated",
                                           unit.strip()[:160]))
        if has_numbers and not has_label:
            out.append(LintFinding("warning", slot, "no_label", "slot has numbers but no F/I/T label"))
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
