"""Validate a BuildPlanner ``.build`` object against the official spec and the game data.

Every finding has a severity:
  * ``error``   the file is wrong (bad id, broken path, invalid field) — fix before using it
  * ``warning`` probably wrong or risky (may not import, unusual shape) — read and decide
  * ``info``    something that was *not* checked, so nobody assumes it was

Findings carry a ``where`` (JSON path) and a ``fix`` hint written for whoever has to act on it.
"""
from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from ..data import Snapshot

MAX_SUPPORTS = 5
MAX_ACTIVE_SKILLS = 10          # observed limit; source not confirmed (see docs/build-format.md)
MAX_ASCENDANCY_POINTS = 8
SAFE_FILENAME_RE = re.compile(r"^[\w .\-]+(?: \(\w+\))?\.build$", re.UNICODE)

_TOP = {"name": str, "author": str, "link": str, "description": str, "ascendancy": str,
        "passives": list, "skills": list, "inventory_slots": list}
_PASSIVE_KEYS = {"id", "level_interval", "weapon_set", "additional_text"}
_SKILL_KEYS = {"id", "level_interval", "additional_text", "support_skills"}
_SUPPORT_KEYS = {"id", "level_interval", "additional_text"}
_SLOT_KEYS = {"inventory_id", "slot_x", "slot_y", "level_interval", "unique_name", "additional_text"}


@dataclass
class Finding:
    severity: str
    code: str
    where: str
    message: str
    fix: str = ""


class Report:
    def __init__(self) -> None:
        self.findings: list[Finding] = []

    def add(self, severity: str, code: str, where: str, message: str, fix: str = "") -> None:
        self.findings.append(Finding(severity, code, where, message, fix))

    @property
    def errors(self) -> list[Finding]:
        return [f for f in self.findings if f.severity == "error"]

    @property
    def warnings(self) -> list[Finding]:
        return [f for f in self.findings if f.severity == "warning"]

    @property
    def ok(self) -> bool:
        return not self.errors

    def to_dict(self) -> dict:
        return {"ok": self.ok, "errors": len(self.errors), "warnings": len(self.warnings),
                "findings": [asdict(f) for f in self.findings]}

    def format(self) -> str:
        lines = [f"{'OK' if self.ok else 'FAILED'}: {len(self.errors)} error(s), {len(self.warnings)} warning(s)"]
        for f in self.findings:
            lines.append(f"  [{f.severity}] {f.code} at {f.where}: {f.message}")
            if f.fix:
                lines.append(f"      fix: {f.fix}")
        return "\n".join(lines)


def _interval(value: Any) -> tuple[int, int] | None:
    if isinstance(value, int) and not isinstance(value, bool):
        return (value, value)
    if isinstance(value, list) and len(value) == 2 and all(isinstance(v, int) and not isinstance(v, bool) for v in value):
        return (value[0], value[1])
    return None


def _check_interval(rep: Report, where: str, value: Any) -> tuple[int, int] | None:
    if value is None:
        return None
    iv = _interval(value)
    if iv is None or not (0 <= iv[0] <= iv[1] <= 100):
        rep.add("error", "bad_interval", where, f"level_interval {value!r} is not [min, max] within 0..100",
                "use [level, 100] or [1, 100]")
        return None
    return iv


def _overlap(a: tuple[int, int] | None, b: tuple[int, int] | None) -> bool:
    a = a or (0, 100)
    b = b or (0, 100)
    return a[0] <= b[1] and b[0] <= a[1]


def check_schema(build: Any, rep: Report) -> bool:
    if not isinstance(build, dict):
        rep.add("error", "not_object", "$", "a .build file must contain one JSON object")
        return False
    if not isinstance(build.get("name"), str) or not build["name"].strip():
        rep.add("error", "missing_name", "$.name", "'name' is required and must be a non-empty string")
    for key, value in build.items():
        if key not in _TOP:
            rep.add("warning", "unknown_field", f"$.{key}", f"field '{key}' is not in the official spec",
                    "remove it; the planner may reject unknown fields")
        elif not isinstance(value, _TOP[key]):
            rep.add("error", "bad_type", f"$.{key}", f"'{key}' must be {_TOP[key].__name__}")
    for i, p in enumerate(build.get("passives") or []):
        w = f"$.passives[{i}]"
        if isinstance(p, str):
            continue
        if not isinstance(p, dict) or not isinstance(p.get("id"), str):
            rep.add("error", "bad_passive", w, "each passive must be a string id or an object with 'id'")
            continue
        for k in set(p) - _PASSIVE_KEYS:
            rep.add("warning", "unknown_field", f"{w}.{k}", f"field '{k}' is not in the official spec")
        _check_interval(rep, f"{w}.level_interval", p.get("level_interval"))
        ws = p.get("weapon_set")
        if ws is not None and ws not in (0, 1, 2):
            rep.add("error", "bad_weapon_set", f"{w}.weapon_set", f"weapon_set must be 0, 1 or 2 (got {ws!r})")
        if "additional_text" in p and not isinstance(p["additional_text"], str):
            rep.add("error", "bad_type", f"{w}.additional_text", "additional_text must be a string")
    for i, s in enumerate(build.get("skills") or []):
        w = f"$.skills[{i}]"
        if isinstance(s, str):
            continue
        if not isinstance(s, dict) or not isinstance(s.get("id"), str):
            rep.add("error", "bad_skill", w, "each skill must be a string id or an object with 'id'")
            continue
        for k in set(s) - _SKILL_KEYS:
            rep.add("warning", "unknown_field", f"{w}.{k}", f"field '{k}' is not in the official spec")
        _check_interval(rep, f"{w}.level_interval", s.get("level_interval"))
        for j, sup in enumerate(s.get("support_skills") or []):
            ws = f"{w}.support_skills[{j}]"
            if isinstance(sup, str):
                continue
            if not isinstance(sup, dict) or not isinstance(sup.get("id"), str):
                rep.add("error", "bad_support", ws, "each support must be a string id or an object with 'id'")
                continue
            for k in set(sup) - _SUPPORT_KEYS:
                rep.add("warning", "unknown_field", f"{ws}.{k}", f"field '{k}' is not in the official spec")
            _check_interval(rep, f"{ws}.level_interval", sup.get("level_interval"))
    for i, g in enumerate(build.get("inventory_slots") or []):
        w = f"$.inventory_slots[{i}]"
        if not isinstance(g, dict) or not isinstance(g.get("inventory_id"), str):
            rep.add("error", "bad_slot", w, "each inventory slot must be an object with 'inventory_id'")
            continue
        for k in set(g) - _SLOT_KEYS:
            rep.add("warning", "unknown_field", f"{w}.{k}", f"field '{k}' is not in the official spec")
        _check_interval(rep, f"{w}.level_interval", g.get("level_interval"))
    return True


def _pid(p: Any) -> str:
    return p if isinstance(p, str) else p.get("id")


def check_passives(build: dict, snap: Snapshot, rep: Report) -> None:
    nodes = snap.nodes
    asc_id = build.get("ascendancy")
    asc = snap.ascendancies.get(asc_id) if asc_id else None
    if asc_id and not asc:
        rep.add("error", "unknown_ascendancy", "$.ascendancy", f"ascendancy '{asc_id}' does not exist",
                f"use one of: {', '.join(sorted(snap.ascendancies))}")
    cls = snap.class_info(asc["class"]) if asc else None

    passives = build.get("passives") or []
    seen: dict[str, int] = {}
    for i, p in enumerate(passives):
        sid = _pid(p)
        if sid in seen:
            rep.add("error", "duplicate_passive", f"$.passives[{i}]", f"'{sid}' is listed twice (first at {seen[sid]})")
        seen.setdefault(sid, i)
        if sid not in nodes:
            rep.add("error", "unknown_passive", f"$.passives[{i}].id", f"passive id '{sid}' does not exist in the "
                    f"tree data ({snap.commit})", "use the node's stringId (e.g. 'strength89')")

    # --- class start --------------------------------------------------------------------------
    starts = [(i, _pid(p)) for i, p in enumerate(passives) if nodes.get(_pid(p), {}).get("kind") == "class_start"]
    if cls is None and starts:
        cls = next((c for c in snap.tree["classes"] if c["start"] == starts[0][1]), None)
    start_sid = cls["start"] if cls else None
    for i, sid in starts:
        if start_sid and sid != start_sid:
            rep.add("error", "wrong_class_start", f"$.passives[{i}]",
                    f"'{sid}' is not the start of {cls['name']} (expected '{start_sid}')")

    # --- connectivity in listed order (main tree) ---------------------------------------------
    if start_sid:
        allocated = {start_sid}
        main = [(i, _pid(p)) for i, p in enumerate(passives)
                if _pid(p) in nodes and not nodes[_pid(p)].get("ascendancy")
                and nodes[_pid(p)]["kind"] not in ("class_start", "ascendancy_start")]
        pending = []
        for i, sid in main:
            node = nodes[sid]
            if node["kind"] == "image":
                rep.add("error", "unallocatable", f"$.passives[{i}]", f"'{sid}' is a decorative mastery image")
                continue
            neighbours = {snap.nodes_by_id[e]["sid"] for e in node["edges"] if e in snap.nodes_by_id}
            if neighbours & allocated:
                allocated.add(sid)
            else:
                pending.append((i, sid))
                allocated.add(sid)  # keep going so one gap does not cascade
            uc = node.get("unlockConstraint")
            if uc and uc.get("ascendancy") and (not asc or uc["ascendancy"] != asc["name"]):
                rep.add("error", "locked_node", f"$.passives[{i}]",
                        f"'{sid}' ({node['name']}) can only be allocated by {uc['ascendancy']}")
        # A node listed before its neighbour is an order problem, not a missing path.
        for i, sid in pending:
            neighbours = {snap.nodes_by_id[e]["sid"] for e in nodes[sid]["edges"] if e in snap.nodes_by_id}
            listed_before = {s for j, s in main if j < i} | {start_sid}
            if neighbours & {s for _, s in main}:
                if not neighbours & listed_before:
                    rep.add("error", "out_of_order", f"$.passives[{i}]",
                            f"'{sid}' ({nodes[sid]['name']}) is listed before any of its connected nodes",
                            "move it after the node that connects it to the tree")
            else:
                rep.add("error", "disconnected", f"$.passives[{i}]",
                        f"'{sid}' ({nodes[sid]['name']}) is not connected to the allocated tree")

    # --- ascendancy ---------------------------------------------------------------------------
    asc_entries = [(i, _pid(p)) for i, p in enumerate(passives)
                   if _pid(p) in nodes and (nodes[_pid(p)].get("ascendancy") or nodes[_pid(p)]["kind"] == "ascendancy_start")]
    paid = 0
    if asc_entries:
        allocated = {asc["start"]} if asc else set()
        for i, sid in asc_entries:
            node = nodes[sid]
            if asc and node.get("ascendancy") != asc["name"]:
                rep.add("error", "wrong_ascendancy", f"$.passives[{i}]",
                        f"'{sid}' belongs to {node.get('ascendancy')}, not {asc['name']}")
                continue
            if node["kind"] == "ascendancy_start":
                allocated.add(sid)
                continue
            if not node.get("isFreeAllocate") and not node.get("isMultipleChoiceOption"):
                paid += 1
            neighbours = {snap.nodes_by_id[e]["sid"] for e in node["edges"] if e in snap.nodes_by_id}
            if not neighbours & allocated:
                rep.add("error", "asc_disconnected", f"$.passives[{i}]",
                        f"ascendancy node '{sid}' ({node['name']}) is not connected to earlier ascendancy nodes")
            allocated.add(sid)
    if paid > MAX_ASCENDANCY_POINTS:
        rep.add("error", "too_many_ascendancy", "$.passives",
                f"{paid} paid ascendancy points (max {MAX_ASCENDANCY_POINTS})")

    # --- level order (only meaningful when intervals encode levels) ---------------------------
    levels = [(i, _interval(p.get("level_interval"))) for i, p in enumerate(passives)
              if isinstance(p, dict) and _pid(p) in nodes and not nodes[_pid(p)].get("ascendancy")]
    starts_lv = [iv[0] for _, iv in levels if iv]
    if starts_lv and any(lv > 1 for lv in starts_lv):
        last = 0
        for i, iv in levels:
            if iv and iv[0] < last:
                rep.add("warning", "level_goes_back", f"$.passives[{i}].level_interval",
                        f"starts at level {iv[0]}, earlier than the previous node ({last})")
            if iv:
                last = max(last, iv[0])
    _check_points(build, snap, rep)


def _check_points(build: dict, snap: Snapshot, rep: Report) -> None:
    """Passive points per level: regular + max(set1, set2) <= points(L); each set <= weapon set points(L)."""
    from ..optimize.model import load_model, points_at_level, weapon_set_points_at_level
    mode = load_model()["quest_points"].get("mode", "regular")
    nodes = snap.nodes
    regular, by_set = [], {}
    for i, p in enumerate(build.get("passives") or []):
        if not isinstance(p, dict) or p.get("id") not in nodes:
            continue
        n = nodes[p["id"]]
        if n.get("ascendancy") or n["kind"] in ("class_start", "ascendancy_start"):
            continue
        iv = _interval(p.get("level_interval")) or (1, 100)
        if p.get("weapon_set") in (1, 2):
            by_set.setdefault(p["weapon_set"], []).append(iv[0])
            if n["kind"] in ("keystone", "jewel"):
                rep.add("error", "weapon_set_kind", f"$.passives[{i}]",
                        f"{n['name']}: keystones and jewel sockets cannot be weapon set passives")
        else:
            regular.append(iv[0])
    hint = (" (quest points counted as weapon-set-only: model quest_points.mode)" if mode != "regular" else "")
    total = len(regular) + max((len(v) for v in by_set.values()), default=0)
    if total > points_at_level(100):
        rep.add("warning", "points_over", "$.passives",
                f"{total} points used (regular + largest weapon set); only {points_at_level(100)} exist at level 100{hint}",
                "remove passives")
        return
    for k, v in sorted(by_set.items()):
        if len(v) > weapon_set_points_at_level(100):
            rep.add("warning", "points_over", "$.passives",
                    f"weapon set {k} holds {len(v)} nodes; the cap is {weapon_set_points_at_level(100)}")
    starts = regular + [x for v in by_set.values() for x in v]
    if not starts or max(starts) <= 1:
        return  # full-tree file: levels are not encoded in intervals
    for level in range(1, 101):
        used = sum(1 for x in regular if x <= level) + max((sum(1 for x in v if x <= level) for v in by_set.values()),
                                                         default=0)
        if used > points_at_level(level):
            rep.add("warning", "points_over", "$.passives",
                    f"by level {level} the plan uses {used} points; only {points_at_level(level)} are available{hint}",
                    "shift those passives to later levels")
            break
        bad = [k for k, v in by_set.items() if sum(1 for x in v if x <= level) > weapon_set_points_at_level(level)]
        if bad:
            rep.add("warning", "points_over", "$.passives",
                    f"by level {level} weapon set {bad[0]} uses more nodes than the weapon set points earned "
                    f"({weapon_set_points_at_level(level)})", "shift those passives to later levels")
            break


def check_skills(build: dict, snap: Snapshot, rep: Report) -> None:
    gems = snap.gems
    actives = []
    for i, s in enumerate(build.get("skills") or []):
        sid = _pid(s)
        w = f"$.skills[{i}]"
        gem = gems.get(sid)
        if gem is None:
            rep.add("error", "unknown_gem", f"{w}.id", f"'{sid}' is not a gem id in the data ({snap.commit})",
                    "use the gem's gameId (BaseItemTypes id), not the PoB key or the display name")
            continue
        if gem["support"]:
            rep.add("error", "support_as_skill", f"{w}.id", f"'{gem['name']}' is a support gem, not a skill")
        if "meta" in gem["tags"]:
            rep.add("warning", "meta_gem", f"{w}.id",
                    f"'{gem['name']}' is a meta gem; the official spec says meta gems are not supported",
                    "describe it in additional_text instead, or test the import in game")
        iv = _interval(s.get("level_interval")) if isinstance(s, dict) else None
        actives.append((i, iv))
        sups = s.get("support_skills") or [] if isinstance(s, dict) else []
        parsed = []
        for j, sup in enumerate(sups):
            supid = _pid(sup)
            g = gems.get(supid)
            ws = f"{w}.support_skills[{j}]"
            if g is None:
                rep.add("error", "unknown_gem", f"{ws}.id", f"'{supid}' is not a gem id in the data",
                        "use the gem's gameId (BaseItemTypes id)")
                continue
            if not g["support"]:
                rep.add("error", "skill_as_support", f"{ws}.id", f"'{g['name']}' is not a support gem")
                continue
            siv = _interval(sup.get("level_interval")) if isinstance(sup, dict) else None
            if iv and siv and not (iv[0] <= siv[0] and siv[1] <= iv[1]):
                rep.add("warning", "support_outside_skill", f"{ws}.level_interval",
                        f"support range {list(siv)} goes beyond the skill's range {list(iv)}")
            parsed.append((j, g, siv))
        # concurrency: supports alive at the same level
        for lvl in range(1, 101):
            alive = [(j, g) for j, g, siv in parsed if (siv or (0, 100))[0] <= lvl <= (siv or (0, 100))[1]]
            if len(alive) > MAX_SUPPORTS:
                rep.add("error", "too_many_supports", w,
                        f"{len(alive)} supports at level {lvl} (max {MAX_SUPPORTS})",
                        "split support ranges so at most 5 overlap")
                break
        for a in range(len(parsed)):
            for b in range(a + 1, len(parsed)):
                ja, ga, ia = parsed[a]
                jb, gb, ib = parsed[b]
                fam = set(ga.get("gemFamily") or [ga["gameId"]]) & set(gb.get("gemFamily") or [gb["gameId"]])
                if fam and _overlap(ia, ib):
                    rep.add("error", "same_family", f"{w}.support_skills[{jb}]",
                            f"'{gb['name']}' and '{ga['name']}' share the support family {sorted(fam)[0]} "
                            "at the same levels", "give them non-overlapping level ranges")
    for lvl in range(1, 101):
        alive = [i for i, iv in actives if (iv or (0, 100))[0] <= lvl <= (iv or (0, 100))[1]]
        if len(alive) > MAX_ACTIVE_SKILLS:
            rep.add("warning", "too_many_skills", "$.skills",
                    f"{len(alive)} skill gems at level {lvl}; the observed limit is {MAX_ACTIVE_SKILLS}")
            break
    from ..gems.rules import check_skills as gem_checks
    for f in gem_checks(build.get("skills") or [], snap):
        rep.add(f["severity"], f["code"], f["where"], f["message"], f["fix"])
    rep.add("info", "not_checked", "$.skills",
            "weapon types are checked only with a spec (gems check <slug>); Spirit from gear is not counted")


def check_slots(build: dict, snap: Snapshot, rep: Report) -> None:
    for i, g in enumerate(build.get("inventory_slots") or []):
        inv = g.get("inventory_id") if isinstance(g, dict) else None
        if inv and inv not in snap.inventory_ids:
            rep.add("error", "unknown_slot", f"$.inventory_slots[{i}].inventory_id",
                    f"'{inv}' is not a BuildPlanner inventory id",
                    f"use one of: {', '.join(sorted(snap.inventory_ids))}")


def check_compat_profile(build: dict, corpus_dir: Path, rep: Report) -> None:
    """Warn about field shapes never seen in a file that is known to import in game."""
    files = sorted(Path(corpus_dir).glob("*.build")) if corpus_dir and Path(corpus_dir).exists() else []
    if not files:
        rep.add("info", "no_corpus", "$", "no known-good corpus to compare against (corpus/imported_ok/)")
        return
    known: set = set()
    for f in files:
        known |= _shapes(json.loads(f.read_text(encoding="utf-8")))
    for shape in sorted(_shapes(build) - known):
        rep.add("warning", "unseen_shape", shape, "this field/shape never appeared in a file known to import",
                "if the import fails, try `buildgen bisect` and start with this")


def _shapes(obj: Any, path: str = "$") -> set:
    out = set()
    if isinstance(obj, dict):
        for k, v in obj.items():
            p = f"{path}.{k}"
            out.add(f"{p}:{type(v).__name__}")
            out |= _shapes(v, p)
    elif isinstance(obj, list):
        for v in obj:
            out |= _shapes(v, f"{path}[]")
    return out


def check_filename(name: str, rep: Report) -> None:
    if not SAFE_FILENAME_RE.match(name):
        rep.add("warning", "unsafe_filename", "<file>",
                f"'{name}' has characters that can break delivery or the planner (brackets, '&', '#', quotes…)",
                "use letters, digits, spaces, '.', '_' and '-' only")


def validate_build(build: Any, snap: Snapshot, corpus_dir: Path | None = None, filename: str | None = None) -> Report:
    rep = Report()
    if not check_schema(build, rep):
        return rep
    check_passives(build, snap, rep)
    check_skills(build, snap, rep)
    check_slots(build, snap, rep)
    if corpus_dir is not None:
        check_compat_profile(build, corpus_dir, rep)
    if filename:
        check_filename(filename, rep)
    return rep
