"""locks.json — decisions a regeneration must not undo.

Format::

    {"locks": [
      {"id": "L1", "kind": "node", "target": "<stringId>", "mode": "keep" | "ban", "reason": "...",
       "date": "2026-12-17", "source": "fb-003"},
      {"id": "L2", "kind": "gem",  "target": "<gameId>",   "mode": "keep" | "ban", ...},
      {"id": "L3", "kind": "button", "target": "<gameId of an active skill>", "value": "RT", ...}
    ]}

* node keep/ban -> required/banned nodes for the optimizer; checked again on render.
* gem keep/ban -> the gem (as skill or support) must stay / must not appear; checked on render.
* button -> the skill must stay on that button (``button`` field, or the note's legacy ``[value]`` tag).

A lock is never ignored: when a request conflicts with one, say which lock is in the way.
"""
from __future__ import annotations

import re

from ..data import Snapshot
from ..model.ir import normalize_button, skill_button
from .common import resolve_gem, resolve_node, today

KINDS = ("node", "gem", "button")


def load_locks(data) -> list[dict]:
    if isinstance(data, dict) and isinstance(data.get("locks"), list):
        return data["locks"]
    return []   # legacy empty file {"nodes": [], "gems": [], "buttons": []}


def make_lock(snap: Snapshot, locks: list[dict], kind: str, target: str, mode: str = "keep",
              value: str | None = None, reason: str = "", source: str = "") -> dict:
    if kind not in KINDS:
        raise ValueError(f"lock kind must be one of {KINDS}")
    if kind == "node":
        target = resolve_node(snap, target)
    else:
        target = resolve_gem(snap, target, support=False if kind == "button" else None)
    if kind == "button":
        if not value:
            raise ValueError("a button lock needs a value, e.g. RT or LT+RB")
        mode = "keep"
    elif mode not in ("keep", "ban"):
        raise ValueError("mode must be keep or ban")
    n = 1 + max((int(m.group(1)) for x in locks if (m := re.match(r"L(\d+)$", x.get("id", "")))), default=0)
    lock = {"id": f"L{n}", "kind": kind, "target": target, "mode": mode, "reason": reason, "date": today()}
    if value:
        lock["value"] = value
    if source:
        lock["source"] = source
    for x in locks:
        if x["kind"] == kind and x["target"] == target and x.get("value") == lock.get("value"):
            if x["mode"] != mode:
                raise ValueError(f"conflicts with lock {x['id']} ({x['mode']} {x['kind']} {x['target']}); "
                                 f"remove it first (unlock)")
            return x
    locks.append(lock)
    return lock


def optimizer_terms(locks: list[dict]) -> tuple[list[str], list[str]]:
    keep = [x["target"] for x in locks if x["kind"] == "node" and x["mode"] == "keep"]
    ban = [x["target"] for x in locks if x["kind"] == "node" and x["mode"] == "ban"]
    return keep, ban


def check_locks(ir: dict, locks: list[dict], snap: Snapshot) -> list[dict]:
    """Violations of the locks by an IR, as validator-style findings."""
    tree = ir["tree"]
    nodes = {n["sid"] for n in tree.get("nodes", [])} | {n["sid"] for n in tree.get("weapon_set_nodes", [])}
    gems = set()
    by_id = {}
    for s in ir.get("skills", []):
        gems.add(s["id"])
        by_id[s["id"]] = s
        for sp in s.get("supports", []):
            gems.add(sp["id"])
    name = lambda x: (snap.nodes.get(x) or snap.gems.get(x) or {}).get("name") or x  # noqa: E731
    out = []
    for x in locks:
        t = x["target"]
        bad = None
        if x["kind"] == "node":
            if x["mode"] == "keep" and t not in nodes:
                bad = f"locked passive {name(t)} is no longer in the tree"
            elif x["mode"] == "ban" and t in nodes:
                bad = f"banned passive {name(t)} is in the tree"
        elif x["kind"] == "gem":
            if x["mode"] == "keep" and t not in gems:
                bad = f"locked gem {name(t)} is no longer in the build"
            elif x["mode"] == "ban" and t in gems:
                bad = f"banned gem {name(t)} is in the build"
        elif x["kind"] == "button":
            if t not in by_id:
                bad = f"{name(t)} has a button lock ({x['value']}) but is no longer a skill of the build"
            elif normalize_button(skill_button(by_id[t]) or "") != normalize_button(x["value"]):
                bad = f"{name(t)} must stay on button {x['value']} (lock {x['id']})"
        if bad:
            out.append({"severity": "error", "code": "lock_violated", "where": x["id"],
                        "message": bad, "fix": "restore it, or ask the user before removing the lock (unlock)"})
    return out


def describe(lock: dict, snap: Snapshot) -> str:
    t = lock["target"]
    nm = (snap.nodes.get(t) or snap.gems.get(t) or {}).get("name") or t
    if lock["kind"] == "button":
        return f"{lock['id']}: {nm} stays on {lock['value']}" + (f" — {lock['reason']}" if lock.get("reason") else "")
    return f"{lock['id']}: {lock['mode']} {lock['kind']} {nm}" + (f" — {lock['reason']}" if lock.get("reason") else "")
