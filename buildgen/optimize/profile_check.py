"""Check that the optimizer profile in ``spec.json`` matches what the build actually does.

A spec copied from a benchmark (or kept after the skills changed) can carry uptimes for mechanics the build no
longer has, e.g. "ally in your presence" without any minion/companion, or "consumed an Endurance Charge" without
anything that grants or spends Endurance Charges. The optimizer then buys passives that do nothing in game.

``check_profile`` compares the profile's conditions with the evidence in the IR (skills, supports, skills granted
by allocated passives, and passive lines that grant charges) and returns warnings. It never changes anything.
Evidence is heuristic (I): a warning means "confirm with the user", not "this is wrong".
"""
from __future__ import annotations

import re

from ..data import Snapshot
from ..stats.classify import classify_line, split_lines
from .model import Profile, _cond_weight, load_model

# A passive line that produces charges ("Gain an Endurance Charge when you Heavy Stun…"). Lines that only react to
# charges gained elsewhere ("when you gain an Endurance Charge…", "if you've consumed…") are not a source.
_CHARGE_GAIN = r"\b(gain|gains|grant|grants|generate|generates)\s+(an?|\d+|up to \w+)\s+{what}\s+charges?\b"
_REACTS_TO_GAIN = re.compile(r"\b(when|if|whenever) you (would )?gain\b", re.I)

# family -> how to recognise its uptime keys, and what in the build counts as evidence that it happens.
FAMILIES: dict[str, dict] = {
    "ally": {
        "label": "allies/minions in your presence",
        "key": re.compile(r"(^|[:_])(ally|allies|minions?|companions?)([:_]|$)"),
        "types": {"Minion", "CreatesMinion", "Companion", "CreatesCompanion", "SummonsTotem"},
        "tags": {"minion", "companion", "totem"},
    },
    "endurance": {
        "label": "Endurance Charges",
        "key": re.compile(r"endurance"),
        "types": {"SkillConsumesEnduranceChargesOnUse"},
        "text": re.compile(r"endurance charge", re.I),
        "node_text": re.compile(_CHARGE_GAIN.format(what="endurance"), re.I),
    },
    "frenzy": {
        "label": "Frenzy Charges",
        "key": re.compile(r"frenzy"),
        "types": {"SkillConsumesFrenzyChargesOnUse"},
        "text": re.compile(r"frenzy charge", re.I),
        "node_text": re.compile(_CHARGE_GAIN.format(what="frenzy"), re.I),
    },
    "power": {
        "label": "Power Charges",
        "key": re.compile(r"(^|[:_])power(_charge|$)"),
        "types": {"SkillConsumesPowerChargesOnUse"},
        "text": re.compile(r"power charge", re.I),
        "node_text": re.compile(_CHARGE_GAIN.format(what="power"), re.I),
    },
    "channelling": {
        "label": "channelling",
        "key": re.compile(r"channel"),
        "types": {"Channel"},
    },
    "shapeshift": {
        "label": "shapeshifting",
        "key": re.compile(r"shapeshift"),
        "types": {"Shapeshift"},
    },
    "empowered": {
        "label": "empowered attacks",
        "key": re.compile(r"empower"),
        "types": {"EmpowersOtherSkill"},
    },
}


def family_of(key: str) -> str | None:
    """The family an uptime key / condition name belongs to (first match), or None."""
    k = key.lower()
    for fam, f in FAMILIES.items():
        if f["key"].search(k):
            return fam
    return None


def cond_key(cond: dict) -> str | None:
    """The ``profile.uptimes`` key the optimizer looks up for this condition (see model._cond_weight)."""
    if "recently" in cond and len(cond) == 1:
        return "recently"
    for key in ("target", "state"):
        if key in cond:
            v = cond[key]
            if isinstance(v, dict):
                if v.get("kind") == "state_known":
                    return f"state:{v.get('what', '')}"
                return f"{key}:{v.get('kind')}:{v.get('what', '')}"
            return f"{key}:{v}"
    if "event" in cond:
        return f"event:{cond['event']}"
    if "per" in cond:
        return f"per:{cond['per']}"
    return None


def _ir_gems(ir: dict, snap: Snapshot) -> list[dict]:
    """Active skills and supports in the IR, plus skills granted by allocated passives ("Grants Skill: X")."""
    out = []
    for s in ir.get("skills") or []:
        for gid in [s.get("id")] + [x.get("id") if isinstance(x, dict) else x for x in s.get("supports") or []]:
            g = snap.gems.get(gid)
            if g:
                out.append(g)
    by_name: dict[str, list[dict]] = {}
    for g in snap.gems.values():
        by_name.setdefault(g["name"].lower(), []).append(g)
    for sid in _ir_node_sids(ir):
        for st in (snap.nodes.get(sid) or {}).get("stats", []):
            m = re.match(r"\s*Grants Skill:\s*(.+?)\s*$", st)
            if m:
                out.extend(by_name.get(m.group(1).lower(), []))
    return out


def _ir_node_sids(ir: dict) -> list[str]:
    tree = ir.get("tree") or {}
    return [n["sid"] for part in ("nodes", "weapon_set_nodes", "ascendancy") for n in tree.get(part) or []]


def _evidence(fam: str, gems: list[dict], node_lines: list[tuple[str, str]], snap: Snapshot) -> list[str]:
    f = FAMILIES[fam]
    found = []
    for g in gems:
        types = set(g.get("skillTypes") or [])
        tags = set(g.get("tags") or [])
        text = " ".join(str(g.get(k) or "") for k in ("description", "stats", "constantStats"))
        if types & f.get("types", set()) or tags & f.get("tags", set()) or ("text" in f and f["text"].search(text)):
            found.append(g["name"])
    if "node_text" in f:
        found += [snap.nodes[sid]["name"] for sid, line in node_lines
                  if f["node_text"].search(line) and not _REACTS_TO_GAIN.search(line)]
    return sorted(set(found))


def check_profile(spec: dict, ir: dict, snap: Snapshot, model: dict | None = None) -> list[dict]:
    """Warnings for profile weights that the build's skills/mechanics do not back up.

    Two cases per family (ally, charges, channelling, shapeshift, empowered):
      * the spec sets an uptime > 0 for it and nothing in the IR produces it;
      * allocated passives depend on it with a non-zero weight (spec or model default) and nothing produces it.
    Returns findings shaped like the other checks: severity/code/where/message/fix.
    """
    prof_d = (spec or {}).get("profile") or {}
    if not prof_d:
        return []
    model = model or load_model()
    prof = Profile.from_dict(prof_d)
    gems = _ir_gems(ir, snap)
    if not (ir.get("skills") or []):
        return [{"severity": "info", "code": "profile_not_checked", "where": "spec.profile",
                 "message": "no skills in the IR yet: profile uptimes not compared with the build", "fix": ""}]
    sids = _ir_node_sids(ir)
    node_lines = [(sid, line) for sid in sids for st in (snap.nodes.get(sid) or {}).get("stats", [])
                  for line in split_lines(st)]

    # allocated passives whose value depends on a condition of some family
    relying: dict[str, dict] = {}     # family -> {key: {"weight": w, "source": spec|model, "nodes": [...]}}
    for sid, line in node_lines:
        for m in classify_line(line):
            if m.get("status") not in ("modeled", "partial"):
                continue
            for c in m.get("cond") or []:
                key = cond_key(c)
                fam = family_of(key) if key else None
                if not fam:
                    continue
                w = _cond_weight(c, prof, model)
                if w <= 0:
                    continue
                e = relying.setdefault(fam, {}).setdefault(key, {
                    "weight": w, "source": "spec" if key in prof.uptimes else "model", "nodes": []})
                name = snap.nodes[sid]["name"]
                if name not in e["nodes"]:
                    e["nodes"].append(name)

    findings = []
    seen_keys = set()
    evidence_cache: dict[str, list[str]] = {}

    def evidence(fam):
        if fam not in evidence_cache:
            evidence_cache[fam] = _evidence(fam, gems, node_lines, snap)
        return evidence_cache[fam]

    for key, value in sorted(prof.uptimes.items()):
        fam = family_of(key)
        if not fam or not isinstance(value, (int, float)) or value <= 0 or evidence(fam):
            continue
        seen_keys.add(key)
        nodes = relying.get(fam, {}).get(key, {}).get("nodes", [])
        findings.append({
            "severity": "warning", "code": "profile_mismatch", "where": f"spec.profile.uptimes['{key}']",
            "family": fam, "key": key, "value": value, "source": "spec", "nodes": nodes,
            "message": f"uptime {value:g} for {FAMILIES[fam]['label']}, but no skill, support or allocated passive "
                       f"in the build provides {FAMILIES[fam]['label']}"
                       + (f"; passives counting on it: {', '.join(nodes)}" if nodes else ""),
            "fix": f"confirm with the user; if the build does not use it, set profile.uptimes['{key}'] to 0 "
                   "in spec.json and re-run optimize"})
    if prof.allies and not evidence("ally"):
        findings.append({
            "severity": "warning", "code": "profile_mismatch", "where": "spec.profile.allies",
            "family": "ally", "key": "allies", "value": list(prof.allies), "source": "spec", "nodes": [],
            "message": f"profile.allies = {prof.allies}, but no minion/companion/totem skill is in the build",
            "fix": "confirm with the user; if the build has no allies, empty profile.allies in spec.json"})
    for fam, keys in sorted(relying.items()):
        if evidence(fam):
            continue
        for key, e in sorted(keys.items()):
            if key in seen_keys:
                continue
            findings.append({
                "severity": "warning", "code": "profile_mismatch", "where": f"spec.profile.uptimes['{key}']",
                "family": fam, "key": key, "value": e["weight"], "source": e["source"], "nodes": e["nodes"],
                "message": f"{len(e['nodes'])} allocated passive(s) count on {FAMILIES[fam]['label']} "
                           f"({', '.join(e['nodes'])}) with weight {e['weight']:g}"
                           f" ({'from spec' if e['source'] == 'spec' else 'model default'}), but nothing in the "
                           f"build provides {FAMILIES[fam]['label']}",
                "fix": f"confirm with the user; if the build does not use it, set profile.uptimes['{key}'] to 0 "
                       "in spec.json and re-run optimize"})
    return findings


def format_findings(findings: list[dict]) -> str:
    return "\n".join(f"  [{f['severity']}] {f['code']} at {f['where']}: {f['message']}\n      fix: {f['fix']}"
                     if f.get("fix") else f"  [{f['severity']}] {f['code']} at {f['where']}: {f['message']}"
                     for f in findings)
