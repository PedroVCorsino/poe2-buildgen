"""character.json — the real character the user is playing.

Format::

    {"level": 44, "version": 1, "missing": ["<sid>"], "extra": ["<sid>"],
     "attrs": {"<sid>": "Dexterity"}, "updated": "2026-12-17"}

"Level 44 following v1" means: every main-tree node of v1 whose level is <= 44 is allocated, minus
``missing``, plus ``extra`` (in that order), with v1's attribute choices unless ``attrs`` overrides them.
With respec policy ``none`` that prefix is immutable for every later version.
"""
from __future__ import annotations

from ..data import Snapshot
from .common import resolve_node, today


def make_character(snap: Snapshot, current: dict | None, level: int | None = None, version: int | None = None,
                   missing=None, extra=None, attrs=None) -> dict:
    ch = dict(current or {})
    if level is not None:
        if not 1 <= int(level) <= 100:
            raise ValueError("level must be 1..100")
        ch["level"] = int(level)
    if version is not None:
        ch["version"] = int(version)
    if missing is not None:
        ch["missing"] = [resolve_node(snap, x) for x in missing]
    if extra is not None:
        ch["extra"] = [resolve_node(snap, x) for x in extra]
    if attrs is not None:
        out = {}
        for sid, a in attrs.items():
            if a not in ("Strength", "Dexterity", "Intelligence"):
                raise ValueError(f"attribute choice must be Strength, Dexterity or Intelligence, not {a}")
            out[resolve_node(snap, sid)] = a
        ch["attrs"] = out
    ch.setdefault("missing", [])
    ch.setdefault("extra", [])
    ch.setdefault("attrs", {})
    ch["updated"] = today()
    if "level" not in ch or "version" not in ch:
        raise ValueError("character needs at least --level and --version (the version the user follows)")
    return ch


def allocated_prefix(character: dict, followed_ir: dict, snap: Snapshot) -> tuple[list[str], dict[str, str]]:
    """(allocated main-tree nodes in allocation order, attribute choices) for the character."""
    level = int(character["level"])
    missing = set(character.get("missing", []))
    nodes = [n for n in followed_ir["tree"]["nodes"] if int(n.get("level") or 0) <= level and n["sid"] not in missing]
    order = [n["sid"] for n in nodes] + [x for x in character.get("extra", []) if x not in {n["sid"] for n in nodes}]
    attrs = {n["sid"]: n["attr"] for n in nodes if n.get("attr")}
    attrs.update(character.get("attrs", {}))
    return order, attrs


def check_prefix(order: list[str], start: str, snap: Snapshot) -> list[str]:
    """Problems with an allocated prefix: unknown ids, nodes not connected to what came before."""
    problems = []
    seen = {start}
    by_id = snap.nodes_by_id
    for sid in order:
        n = snap.nodes.get(sid)
        if not n:
            problems.append(f"unknown passive {sid}")
            continue
        if not any(by_id[e]["sid"] in seen for e in n["edges"]):
            problems.append(f"{n['name']} ({sid}) is not connected to the nodes allocated before it")
        seen.add(sid)
    return problems
