"""BuildIR: the single source every output (.build variants, guide) is rendered from.

Stored on disk as JSON. Plain dicts are used on purpose (stdlib only, easy for any AI to
read and edit); ``validate_ir`` checks the shape and returns readable problems.

Shape (IR_VERSION 1)::

    {
      "ir_version": 1,
      "meta": {"name", "author"?, "link"?, "description"?, "version", "parent_version"?,
               "snapshot", "lang", "text_mode": "canonical"|"raw", "title_override"?,
               "names"?: "pt-BR"   # guide only: language of skill/passive/ascendancy names (guide --names)
               "trial_levels"?: [25, 40, 55, 68]   # level of each ascendancy trial (assumption, T)},
      "ascendancy": "Warrior3" | null,
      "tree": {
        "start": {"sid", "note"?, "text_raw"?, "interval_raw"?, "weapon_set"?} | null,
        "nodes": [{"sid", "order", "level"?, "phase"?, "attr"?, "note"?, "weapon_set"?,
                   "text_raw"?, "interval_raw"?}],
        "ascendancy": [{"sid", "trial"?, "level"?, "index"?, "free"?, "note"?, "weapon_set"?,
                        "text_raw"?, "interval_raw"?}]
      },
      "skills": [{"id", "levels"?: [a, b], "note"?, "interval_raw"?,
                  "supports": [{"id", "levels"?, "note"?, "bare"?, "interval_raw"?}]}],
      "gear": [{"inventory_id", "slot_x"?, "slot_y"?, "levels"?, "unique_name"?, "note"?,
                "interval_raw"?}]
    }

``*_raw`` fields exist only for builds imported from an existing .build file, so the
original text/intervals can be replayed exactly. Generated builds never set them.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

IR_VERSION = 1
ATTRS = ("Strength", "Dexterity", "Intelligence")


def new_ir(name: str, snapshot: str, lang: str = "en") -> dict:
    return {
        "ir_version": IR_VERSION,
        "meta": {"name": name, "version": 1, "snapshot": snapshot, "lang": lang, "text_mode": "canonical",
                 "trial_levels": [25, 40, 55, 68]},
        "ascendancy": None,
        "tree": {"start": None, "nodes": [], "ascendancy": []},
        "skills": [],
        "gear": [],
    }


def load_ir(path: Path) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def dump_ir(ir: dict) -> str:
    return json.dumps(ir, ensure_ascii=False, indent=1, sort_keys=False) + "\n"


def save_ir(ir: dict, path: Path) -> None:
    Path(path).write_text(dump_ir(ir), encoding="utf-8")


def _is_levels(v: Any) -> bool:
    return (isinstance(v, list) and len(v) == 2 and all(isinstance(x, int) for x in v)
            and 0 <= v[0] <= v[1] <= 100)


def validate_ir(ir: dict) -> list[str]:
    """Structural checks only (no game data). Returns human-readable problems."""
    p: list[str] = []
    if ir.get("ir_version") != IR_VERSION:
        p.append(f"ir_version must be {IR_VERSION}")
    meta = ir.get("meta") or {}
    if not isinstance(meta.get("name"), str) or not meta["name"].strip():
        p.append("meta.name is required")
    if not isinstance(meta.get("version"), int) or meta["version"] < 1:
        p.append("meta.version must be an integer >= 1")
    if meta.get("text_mode", "canonical") not in ("canonical", "raw"):
        p.append("meta.text_mode must be 'canonical' or 'raw'")
    tree = ir.get("tree") or {}
    orders = []
    for i, n in enumerate(tree.get("nodes") or []):
        where = f"tree.nodes[{i}]"
        if not isinstance(n.get("sid"), str):
            p.append(f"{where}.sid must be a string")
        if not isinstance(n.get("order"), int):
            p.append(f"{where}.order must be an integer")
        else:
            orders.append(n["order"])
        if n.get("level") is not None and not (isinstance(n["level"], int) and 1 <= n["level"] <= 100):
            p.append(f"{where}.level must be 1..100")
        if n.get("attr") is not None and n["attr"] not in ATTRS:
            p.append(f"{where}.attr must be one of {ATTRS}")
        if n.get("weapon_set") is not None and n["weapon_set"] not in (0, 1, 2):
            p.append(f"{where}.weapon_set must be 0, 1 or 2")
    if orders and sorted(orders) != list(range(1, len(orders) + 1)):
        p.append("tree.nodes[*].order must be 1..N without gaps or repeats")
    for i, a in enumerate(tree.get("ascendancy") or []):
        if not isinstance(a.get("sid"), str):
            p.append(f"tree.ascendancy[{i}].sid must be a string")
    for i, s in enumerate(ir.get("skills") or []):
        if not isinstance(s.get("id"), str):
            p.append(f"skills[{i}].id must be a string")
        if s.get("levels") is not None and not _is_levels(s["levels"]):
            p.append(f"skills[{i}].levels must be [min, max] within 0..100")
        for j, sup in enumerate(s.get("supports") or []):
            if not isinstance(sup.get("id"), str):
                p.append(f"skills[{i}].supports[{j}].id must be a string")
            if sup.get("levels") is not None and not _is_levels(sup["levels"]):
                p.append(f"skills[{i}].supports[{j}].levels must be [min, max] within 0..100")
    for i, g in enumerate(ir.get("gear") or []):
        if not isinstance(g.get("inventory_id"), str):
            p.append(f"gear[{i}].inventory_id must be a string")
    return p


_FP_FIELDS = ("sid", "order", "level", "phase", "attr", "note", "trial", "index", "free", "weapon_set", "set")


def fingerprint(entry: dict, total: int | None = None) -> str:
    """Short hash of the structured fields that the generated text depends on.

    Imported entries store it as ``fp``; when an edit changes any of these fields the
    raw text/interval no longer applies and the emitter regenerates them.
    """
    import hashlib
    data = {k: entry.get(k) for k in _FP_FIELDS}
    data["_total"] = total
    return hashlib.sha1(json.dumps(data, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:12]
