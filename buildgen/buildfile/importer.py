"""Import an existing PoE2 BuildPlanner ``.build`` file into a BuildIR.

The importer extracts structured fields (order, level, phase, attribute choice, note)
when the text follows a known format, and always keeps the original texts and level
intervals (``*_raw``) so the file can be re-emitted byte-for-byte in ``raw`` text mode.
"""
from __future__ import annotations

import re
from typing import Any

from ..data import Snapshot
from ..model.ir import IR_VERSION, fingerprint

# Canonical formats (pt-BR and en) plus the older formats seen in early files.
_ORDER_RE = re.compile(
    r"^<b>\{(?:Ordem|Order) (?P<order>\d+)/(?P<total>\d+)(?: · lvl (?P<level>\d+))?(?: · (?P<phase>[^}]+))?\}$")
_ORDER_OLD_RE = re.compile(
    r"^<b>\{(?:Ordem|Order) (?P<order>\d+)/(?P<total>\d+)\} · lvl (?P<level>\d+) · (?P<phase>.+?)"
    r"(?: — (?P<rest>.*))?$")
_ATTR_RE = re.compile(r"^<b>\{<(?:red|green|blue)>\{(?:Escolha|Choose): \+5 (?P<attr>Strength|Dexterity|Intelligence)\}\}$")
_LEVEL_TEXT_RE = re.compile(r"(?:\blvl|\bn[ií]vel|\blevel)(?:\s+(?:sugerido|suggested))?\s*~?(\d{1,3})\b", re.IGNORECASE)
_ASC_RE = re.compile(r"^<b>\{Ascendancy(?: (?P<index>\d+)/(?P<total>\d+))? · (?:(?P<trial>\d)º trial|trial (?P<trial_en>\d))"
                     r"(?P<free> \((?:grátis|free)\))?\}$")
_ASC_ALT_RE = re.compile(r"^(?P<trial>\d)ª Ascensão")
_START_RE = re.compile(r"^<b>\{(?:Início do .+|.+ start)\}$")
_VARIANT_SUFFIX_RE = re.compile(
    r"^(?P<base>.*?)(?:\s+v(?P<v1>\d+))?\s*\((?P<label>Completo|Por Nivel|Por Nível|Arvore|Árvore|Full|By Level|Tree)"
    r"(?:\s+v(?P<v2>\d+))?\)$")
_VARIANTS = {"Completo": "full", "Full": "full", "Por Nivel": "by_level", "Por Nível": "by_level",
             "By Level": "by_level", "Arvore": "tree_only", "Árvore": "tree_only", "Tree": "tree_only"}


def _interval(value: Any) -> list[int] | None:
    if value is None:
        return None
    if isinstance(value, int):
        return [value, value]
    if isinstance(value, list) and len(value) == 2:
        return [int(value[0]), int(value[1])]
    if isinstance(value, list) and len(value) == 1:
        return [int(value[0]), int(value[0])]
    return None


def _parse_node_text(text: str | None) -> dict:
    """Split a passive's additional_text into structured fields. Unknown text becomes the note."""
    out: dict = {}
    if not text:
        return out
    lines = text.split("\n")
    note_lines = []
    for i, line in enumerate(lines):
        m = _ORDER_RE.match(line) if i == 0 else None
        if m:
            out["order_text"] = int(m["order"])
            if m["level"]:
                out["level"] = int(m["level"])
            if m["phase"]:
                out["phase"] = m["phase"]
            continue
        m = _ORDER_OLD_RE.match(line) if i == 0 else None
        if m:
            out["order_text"] = int(m["order"])
            out["level"] = int(m["level"])
            out["phase"] = m["phase"]
            rest = m["rest"]
            if rest:
                am = _ATTR_RE.match(rest)
                if am:
                    out["attr"] = am["attr"]
                else:
                    note_lines.append(rest)
            continue
        m = _ATTR_RE.match(line)
        if m:
            out["attr"] = m["attr"]
            continue
        note_lines.append(line)
    if "level" not in out:
        m = _LEVEL_TEXT_RE.search(text)
        if m:
            out["level"] = int(m.group(1))
    note = "\n".join(note_lines).strip()
    if note:
        out["note"] = note
    return out


def detect_variant(build: dict) -> str:
    m = _VARIANT_SUFFIX_RE.match(build.get("name", ""))
    if m:
        return _VARIANTS[m["label"]]
    intervals = [_interval(p.get("level_interval")) for p in build.get("passives", []) if isinstance(p, dict)]
    if intervals and all(iv in (None, [1, 100], [0, 100]) for iv in intervals):
        return "full"
    return "by_level"


def import_build(build: dict, snapshot: Snapshot, lang: str = "pt-BR") -> dict:
    """Return a BuildIR (dict) for a parsed .build JSON object."""
    nodes_by_sid = snapshot.nodes
    variant = detect_variant(build)
    name = build.get("name", "Unnamed")
    m = _VARIANT_SUFFIX_RE.match(name)
    base_name = m["base"] if m else name

    version = int((m["v1"] or m["v2"]) if m and (m["v1"] or m["v2"]) else 1)
    meta = {"name": base_name, "version": version, "snapshot": snapshot.commit, "lang": lang, "text_mode": "raw",
            "imported_variant": variant}
    meta["title_override"] = name  # replayed only in raw text mode
    for key in ("author", "link", "description"):
        if key in build:
            meta[key] = build[key]

    start = None
    nodes: list[dict] = []
    asc: list[dict] = []
    ws_nodes: list[dict] = []
    layout: list[str] = []  # original order of the passives array, as section tags
    for raw in build.get("passives", []):
        entry = raw if isinstance(raw, dict) else {"id": raw}
        sid = entry["id"]
        info = nodes_by_sid.get(sid, {})
        kind = info.get("kind")
        text = entry.get("additional_text")
        iv = _interval(entry.get("level_interval"))
        common: dict = {"sid": sid}
        if "weapon_set" in entry:
            common["weapon_set"] = entry["weapon_set"]
        common["text_raw"] = text
        common["interval_raw"] = entry.get("level_interval")
        if not isinstance(raw, dict):
            common["bare"] = True

        if kind == "class_start":
            if text:
                lines = text.split("\n")
                rest = lines[1:] if _START_RE.match(lines[0]) else lines
                if "\n".join(rest).strip():
                    common["note"] = "\n".join(rest).strip()
            start = common
            layout.append("start")
        elif info.get("ascendancy") or kind == "ascendancy_start":
            a = dict(common)
            first = (text or "").split("\n")[0]
            am = _ASC_RE.match(first)
            if am:
                a["trial"] = int(am["trial"] or am["trial_en"])
                if am["index"]:
                    a["index"] = int(am["index"])
                a["free"] = bool(am["free"])
                rest = "\n".join((text or "").split("\n")[1:]).strip()
                if rest:
                    a["note"] = rest
            else:
                alt = _ASC_ALT_RE.match(first)
                if alt:
                    a["trial"] = int(alt["trial"])
                if text:
                    a["note"] = text
                a["free"] = kind == "ascendancy_start" or bool(info.get("isFreeAllocate"))
            lvl = iv[0] if iv and iv[0] > 1 else None
            if lvl is None and text:
                mm = _LEVEL_TEXT_RE.search(text)
                lvl = int(mm.group(1)) if mm else None
            if lvl:
                a["level"] = lvl
            asc.append(a)
            layout.append("asc")
        elif entry.get("weapon_set") in (1, 2):
            fields = _parse_node_text(text)
            wsn = dict(common)
            wsn["set"] = entry["weapon_set"]
            wsn["order"] = sum(1 for x in ws_nodes if x["set"] == entry["weapon_set"]) + 1
            lvl = iv[0] if iv and iv[0] > 1 else fields.get("level")
            if lvl:
                wsn["level"] = lvl
            if fields.get("note"):
                wsn["note"] = fields["note"]
            ws_nodes.append(wsn)
            layout.append("ws")
        else:
            fields = _parse_node_text(text)
            n = dict(common)
            n["order"] = len(nodes) + 1
            lvl = iv[0] if iv and iv[0] > 1 else fields.get("level")
            if lvl:
                n["level"] = lvl
            for k in ("phase", "attr", "note"):
                if k in fields:
                    n[k] = fields[k]
            nodes.append(n)
            layout.append("node")

    skills = []
    for s in build.get("skills", []):
        s = s if isinstance(s, dict) else {"id": s, "_bare": True}
        sk: dict = {"id": s["id"]}
        if s.get("_bare"):
            sk["bare"] = True
        if "level_interval" in s:
            sk["levels"] = _interval(s["level_interval"])
            sk["interval_raw"] = s["level_interval"]
        if "additional_text" in s:
            sk["note"] = s["additional_text"]
        if "support_skills" in s:
            sups = []
            for sup in s["support_skills"]:
                if isinstance(sup, str):
                    sups.append({"id": sup, "bare": True})
                    continue
                e: dict = {"id": sup["id"]}
                if "level_interval" in sup:
                    e["levels"] = _interval(sup["level_interval"])
                    e["interval_raw"] = sup["level_interval"]
                if "additional_text" in sup:
                    e["note"] = sup["additional_text"]
                sups.append(e)
            sk["supports"] = sups
        skills.append(sk)

    gear = []
    for g in build.get("inventory_slots", []):
        e = {"inventory_id": g["inventory_id"]}
        for k in ("slot_x", "slot_y", "unique_name"):
            if k in g:
                e[k] = g[k]
        if "level_interval" in g:
            e["levels"] = _interval(g["level_interval"])
            e["interval_raw"] = g["level_interval"]
        if "additional_text" in g:
            e["note"] = g["additional_text"]
        gear.append(e)

    ir = {
        "ir_version": IR_VERSION,
        "meta": meta,
        "ascendancy": build.get("ascendancy"),
        "tree": {"start": start, "nodes": nodes, "ascendancy": asc, **({"weapon_set_nodes": ws_nodes} if ws_nodes else {})},
        "skills": skills,
        "gear": gear,
    }
    for n in nodes:
        n["fp"] = fingerprint(n, len(nodes))
    paid = sum(1 for a in asc if not a.get("free"))
    for a in asc:
        a["fp"] = fingerprint(a, paid)
    for w in ws_nodes:
        w["fp"] = fingerprint(w, sum(1 for x in ws_nodes if x["set"] == w["set"]))
    if start:
        start["fp"] = fingerprint(start)
    expected = ["start"] * (start is not None) + ["node"] * len(nodes) + ["ws"] * len(ws_nodes) + ["asc"] * len(asc)
    if layout != expected:
        ir["tree"]["layout_raw"] = layout
    present = [k for k in ("name", "author", "link", "description", "ascendancy", "passives", "skills",
                           "inventory_slots") if k in build]
    meta["keys_raw"] = present
    return ir
