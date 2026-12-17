"""S10 — review packet and review record.

``build_packet`` writes one self-contained Markdown file: reviewer role + checklist, spec, a compact build summary
(nodes, ascendancy, skills with supports and levels), the validation and lint reports, and the guide. A subagent
gets the role file + the packet; without subagents the same packet can be pasted into a fresh conversation.

``validate_review`` checks a review.json against prompts/schemas/review.json (stdlib only, so the checks are
written out by hand). ``record_review`` stores it in the version directory.
"""
from __future__ import annotations

import json
from pathlib import Path

from ..data import Snapshot

ROOT = Path(__file__).resolve().parents[2]
ROLE_PATH = ROOT / "prompts" / "roles" / "reviewer.md"
SCHEMA_PATH = ROOT / "prompts" / "schemas" / "review.json"

SEVERITIES = ("blocker", "major", "minor")
AREAS = ("guide", "tree", "gems", "ascendancy", "points", "objective", "clarity")


def build_summary(ir: dict, snap: Snapshot) -> str:
    nn = lambda sid: (snap.nodes.get(sid) or {}).get("name") or sid  # noqa: E731
    gn = lambda gid: (snap.gems.get(gid) or {}).get("name") or gid  # noqa: E731
    tree = ir["tree"]
    lines = [f"- name: {ir['meta']['name']} v{ir['meta'].get('version', 1)}", f"- ascendancy: {ir.get('ascendancy')}",
             f"- regular passives: {len(tree['nodes'])}; weapon set passives: {len(tree.get('weapon_set_nodes', []))}",
             "", "### Passives in order (order · level · node · attribute choice)", ""]
    for i, n in enumerate(tree["nodes"]):
        lines.append(f"{n.get('order', i + 1)} · {n.get('level', '?')} · {nn(n['sid'])}"
                     + (f" · +5 {n['attr']}" if n.get("attr") else ""))
    if tree.get("weapon_set_nodes"):
        lines += ["", "### Weapon set passives (set · order · level · node)", ""]
        lines += [f"{w['set']} · {w.get('order')} · {w.get('level', '?')} · {nn(w['sid'])}"
                  for w in tree["weapon_set_nodes"]]
    lines += ["", "### Ascendancy (trial · node)", ""]
    lines += [f"{a.get('trial', '?')} · {nn(a['sid'])}" + (" (free)" if a.get("free") else "")
              for a in tree.get("ascendancy", [])]
    lines += ["", "### Skills (levels · skill · supports with levels)", ""]
    for s in ir.get("skills", []):
        sups = ", ".join(f"{gn(sp['id'])} {sp.get('levels') or ''}" for sp in s.get("supports", []))
        lines.append(f"{s.get('levels')} · {gn(s['id'])} · {sups or '-'}")
    return "\n".join(lines)


def build_packet(ir: dict, snap: Snapshot, spec: dict, guide_text: str, validation: dict, lint: list[dict]) -> str:
    role = ROLE_PATH.read_text(encoding="utf-8")
    parts = [
        "# Review packet (poe2-buildgen S10)", "",
        "This file is self-contained. Read the role, then review the material below. Answer with review.json only.",
        "", "---", "", role, "", "---", "",
        "## Spec", "", "```json", json.dumps(spec, ensure_ascii=False, indent=1), "```", "",
        "## Build summary (from the IR that generated the .build files)", "", build_summary(ir, snap), "",
        "## Validation report (S7)", "", "```json", json.dumps(validation, ensure_ascii=False, indent=1), "```", "",
        "## Guide lint", "", "```json", json.dumps(lint, ensure_ascii=False, indent=1), "```", "",
        "## Guide", "", "````markdown", guide_text, "````", "",
    ]
    return "\n".join(parts)


def validate_review(data) -> list[str]:
    problems = []
    if not isinstance(data, dict):
        return ["review must be a JSON object"]
    extra = set(data) - {"verdict", "findings", "reviewer"}
    if extra:
        problems.append(f"unknown keys: {sorted(extra)}")
    if data.get("verdict") not in ("pass", "changes"):
        problems.append("verdict must be 'pass' or 'changes'")
    findings = data.get("findings")
    if not isinstance(findings, list):
        return problems + ["findings must be a list"]
    for i, f in enumerate(findings):
        where = f"findings[{i}]"
        if not isinstance(f, dict):
            problems.append(f"{where} must be an object")
            continue
        for k in ("severity", "area", "where", "problem", "evidence"):
            if not isinstance(f.get(k), str) or not f.get(k).strip():
                problems.append(f"{where}.{k} is required (non-empty string)")
        if f.get("severity") not in SEVERITIES:
            problems.append(f"{where}.severity must be one of {SEVERITIES}")
        if f.get("area") not in AREAS:
            problems.append(f"{where}.area must be one of {AREAS}")
        if f.get("status") not in (None, "open", "fixed", "rejected"):
            problems.append(f"{where}.status must be open, fixed or rejected")
        extra = set(f) - {"severity", "area", "where", "problem", "evidence", "suggestion", "status"}
        if extra:
            problems.append(f"{where}: unknown keys {sorted(extra)}")
    if data.get("verdict") == "pass" and any(
            isinstance(f, dict) and f.get("severity") in ("blocker", "major") and f.get("status") != "rejected"
            for f in findings):
        problems.append("verdict 'pass' with open blocker/major findings")
    return problems


def open_findings(review: dict) -> list[dict]:
    return [f for f in review.get("findings", []) if f.get("status", "open") == "open"
            and f.get("severity") in ("blocker", "major")]
