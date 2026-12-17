"""Suggest optimizer profile fields from the build's chosen gems (S2 → S4 hand-off).

The suggestion is a starting point the AI shows to the user; nothing is written automatically.
"""
from __future__ import annotations

import collections

from ..data import Snapshot
from .rules import _iv, _level_table

KIND_MAP = {"Attack": "attack", "Melee": "melee", "Spell": "spell", "Projectile": "projectile", "Area": "area",
            "Slam": "slam", "Strike": "strike", "Hit": "hit", "DamageOverTime": "dot", "Channel": "channelling"}
WEAPON_SLUGS = {
    "One Hand Mace": ["maces", "one_handed_weapons", "one_handed_melee_weapons", "melee_weapons"],
    "Two Hand Mace": ["maces", "two_handed_weapons", "two_handed_melee_weapons", "melee_weapons"],
    "One Hand Sword": ["swords", "one_handed_weapons", "one_handed_melee_weapons", "melee_weapons"],
    "Two Hand Sword": ["swords", "two_handed_weapons", "two_handed_melee_weapons", "melee_weapons"],
    "One Hand Axe": ["axes", "one_handed_weapons", "one_handed_melee_weapons", "melee_weapons"],
    "Two Hand Axe": ["axes", "two_handed_weapons", "two_handed_melee_weapons", "melee_weapons"],
    "Dagger": ["daggers", "one_handed_weapons", "one_handed_melee_weapons", "melee_weapons"],
    "Claw": ["claws", "one_handed_weapons", "one_handed_melee_weapons", "melee_weapons"],
    "Spear": ["spears", "one_handed_weapons", "melee_weapons"],
    "Flail": ["flails", "one_handed_weapons", "one_handed_melee_weapons", "melee_weapons"],
    "Staff": ["quarterstaves", "two_handed_weapons", "two_handed_melee_weapons", "melee_weapons"],
    "Bow": ["bows", "two_handed_weapons"], "Crossbow": ["crossbows", "two_handed_weapons"],
}
ATTR_KEYS = {"str": "str", "dex": "dex", "int": "int"}


def gem_requirement(gem: dict, char_level: int, snap: Snapshot) -> dict:
    """Attribute requirement of an active gem used at the highest gem level allowed at char_level (F, PoB formula)."""
    table = _level_table(str(snap.path))
    lvl_req = max((r for r in table if r <= char_level), default=0)
    out = {}
    for a in ("str", "dex", "int"):
        multi = (gem.get("req") or {}).get(a, 0) or 0
        if multi == 0 or gem.get("support"):
            out[a] = 0
            continue
        req = round((5 + (lvl_req - 3) * 1.7) * (multi / 100) ** 0.9) + 4
        out[a] = 0 if req < 8 else req
    return out


def requirements_from_gems(skills: list, snap: Snapshot, levels=(1, 10, 20, 30, 40, 50, 60, 70, 80, 90, 100)) -> dict:
    out = {a: [] for a in ("str", "dex", "int")}
    for L in levels:
        need = {a: 0 for a in out}
        for s in skills:
            sid = s if isinstance(s, str) else s.get("id")
            g = snap.gems.get(sid)
            if not g or g["support"]:
                continue
            lo, hi = _iv(s)
            if lo <= L <= hi:
                r = gem_requirement(g, L, snap)
                for a in need:
                    need[a] = max(need[a], r[a])
        for a in out:
            if need[a]:
                out[a].append([L, need[a]])
    return {a: v for a, v in out.items() if v}


def suggest_profile(skills: list, snap: Snapshot, main: list[str] | None = None) -> dict:
    """kinds/types/weapons from the damaging skills (or the ``main`` gem ids), requirements from all gems."""
    actives = []
    for s in skills:
        sid = s if isinstance(s, str) else s.get("id")
        g = snap.gems.get(sid)
        if g and not g["support"] and "grants_active_skill" in g["tags"]:
            if main and sid not in main:
                continue
            if "persistent" in g["tags"] or "buff" in g["tags"] and "attack" not in g["tags"]:
                continue
            actives.append(g)
    kinds = collections.Counter()
    elems = collections.Counter()
    weapons = collections.Counter()
    for g in actives:
        for t in g.get("skillTypes") or []:
            if t in KIND_MAP:
                kinds[KIND_MAP[t]] += 1
        for e in ("physical", "fire", "cold", "lightning", "chaos"):
            if e in g["tags"]:
                elems[e] += 1
        for w in (g.get("weaponTypes") or {}):
            weapons[w] += 1
    n = max(1, len(actives))
    total_e = sum(elems.values()) or 1
    common_weapons = [w for w, c in weapons.most_common() if c >= n / 2]
    slugs = []
    for w in common_weapons:
        for x in WEAPON_SLUGS.get(w, []):
            if x not in slugs:
                slugs.append(x)
    return {
        "kinds": [k for k, c in kinds.most_common() if c >= n / 3],
        "types": {e: round(c / total_e, 2) for e, c in elems.most_common()} or {"physical": 1.0},
        "weapons": slugs,
        "weapon_items": [w.lower().replace(" ", "_") for w in common_weapons],
        "requirements_from_gems": requirements_from_gems(skills, snap),
        "_note": "suggestion from the chosen gems (I). Add weapon/armour attribute requirements and confirm "
                 "kinds/types with the user before copying into spec.json → profile.",
    }
