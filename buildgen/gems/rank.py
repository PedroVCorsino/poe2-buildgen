"""Support ranking for one active skill (stage S2 helper).

For each compatible, unlocked support the ranker reads its constant stats and estimates a damage
multiplier for *this* skill (more damage that applies to its types, speed, extra damage as an
element). Supports whose value is not damage (aftershock chance, charges, stun, utility) are listed as
``mechanic`` with their stats, unscored: choosing them is a judgement call for the AI and the user.

Estimates are I (inference): they ignore gem levels/quality, interactions between supports and
anything the stat ids do not say. Use them to shortlist, not to decide.
"""
from __future__ import annotations

import re

from ..data import Snapshot
from .rules import can_support, unlock_level

KIND_TOKENS = {"melee": "Melee", "attack": "Attack", "spell": "Spell", "projectile": "Projectile",
               "area": "Area", "slam": "Slam", "strike": "Strike", "hit": "Hit"}
ELEMENT_TOKENS = ("physical", "fire", "cold", "lightning", "chaos")
CONDITION_WORDS = ("while", "with", "against", "if", "from", "per", "when", "on", "for")
_SKIP = ("stun", "taken", "minion", "totem", "ally", "companion", "ailment_threshold", "pin_damage", "pin_")
_COND_ID = ("consume", "vs_", "against", "distance", "combo", "low_life", "frozen", "if_", "while", "when", "from_",
            "per_", "enraged", "rage")
_COND_DESC = re.compile(r"\b(?:against|closer|on Low Life|Frozen|Pinned|Broken Armour|Combo|cannot be used until|"
                        r"only be used after|consume|if they|while|when|Rage|Cooldown|Ignited|Burning|the longer)\b", re.IGNORECASE)


def skill_damage_types(active: dict) -> dict:
    tags = set(active.get("tags") or [])
    els = [e for e in ELEMENT_TOKENS if e in tags]
    if not els:
        els = ["physical"] if "attack" in tags else []
    return {e: 1 / len(els) for e in els} if els else {"physical": 1.0}


def support_effects(support: dict, active: dict, types: dict) -> dict:
    """Parse constant stats into {'more', 'speed', 'extra', 'aoe', 'conditional', 'other': [...]}"""
    kinds = set(active.get("skillTypes") or [])
    eff = {"more": 0.0, "speed": 0.0, "extra": 0.0, "aoe": 0.0, "conditional": False, "other": []}
    desc_conditional = bool(_COND_DESC.search(support.get("description") or ""))
    for stat, value in support.get("constantStats") or []:
        if not isinstance(value, (int, float)):
            continue
        sid = stat.lower()
        if re.search(r"damage_\+%_final", sid) and not any(x in sid for x in _SKIP):
            words = sid.split("_")
            need_kinds = [KIND_TOKENS[w] for w in words if w in KIND_TOKENS]
            if any(k not in kinds for k in need_kinds):
                continue
            els = [w for w in words if w in ELEMENT_TOKENS]
            if "elemental" in words:
                els += ["fire", "cold", "lightning"]
            frac = sum(types.get(e, 0) for e in els) if els else 1.0
            if "maximum" in words:
                frac *= 0.5   # more *maximum* damage raises the average by about half (I)
            if "over" in words and "time" in words and "DamageOverTime" not in kinds:
                continue
            cond = any(w in CONDITION_WORDS for w in words[words.index("final") + 1:]) if "final" in words else False
            if cond or any(c in sid for c in _COND_ID) or desc_conditional:
                eff["conditional"] = True
                frac *= 0.5
            eff["more"] = (1 + eff["more"] / 100) * (1 + value * frac / 100) * 100 - 100
        elif re.search(r"(attack|skill|cast)_speed_\+%(_final)?$", sid) or re.search(r"(attack|skill|cast)_speed_\+%_final", sid):
            if ("attack" in sid and "Attack" in kinds) or ("cast" in sid and "Spell" in kinds) or "skill_speed" in sid:
                factor = 0.5 if (any(c in sid for c in _COND_ID) or desc_conditional) else 1.0
                eff["conditional"] |= factor < 1
                eff["speed"] += value * factor
        elif "_to_gain_as_" in sid or re.search(r"gain_as_(fire|cold|lightning|chaos|physical)", sid):
            factor = 0.5 if (any(c in sid.split("gain_as")[-1] for c in _COND_ID) or desc_conditional) else 1.0
            eff["conditional"] |= factor < 1
            eff["extra"] += value * factor
        elif "area_of_effect_+%" in sid:
            eff["aoe"] += value
        else:
            eff["other"].append([stat, value])
    return eff


def estimate_gain(eff: dict, speed_weight: float = 1.0) -> float:
    """Estimated damage multiplier minus one, in % (I)."""
    mult = (1 + eff["more"] / 100) * (1 + eff["speed"] * speed_weight / 100) * (1 + eff["extra"] / 100)
    return mult * 100 - 100


def rank_supports(active_id: str, snap: Snapshot, level: int = 100, existing: list[str] | None = None,
                  types: dict | None = None, speed_weight: float = 1.0, include_locked: bool = False,
                  include_lineage: bool = False) -> list[dict]:
    gems = snap.gems
    active = gems.get(active_id)
    if not active or active["support"]:
        raise ValueError(f"'{active_id}' is not an active skill gem id (use lookup)")
    existing_g = [gems[e] for e in existing or [] if e in gems]
    families = {f for g in existing_g for f in (g.get("gemFamily") or [g["gameId"]])}
    types = types or skill_damage_types(active)
    rows = []
    for g in gems.values():
        if not g["support"] or g["gameId"] in (existing or []):
            continue
        if g.get("isLineage") and not include_lineage:
            continue
        ok, why = can_support(g, active, existing_g)
        if not ok:
            continue
        u = unlock_level(g, snap)
        if u > level and not include_locked:
            continue
        if families & set(g.get("gemFamily") or [g["gameId"]]):
            continue
        eff = support_effects(g, active, types)
        gain = estimate_gain(eff, speed_weight)
        mana = ((g.get("levels") or {}).get("1") or {}).get("manaMultiplier")
        rows.append({"id": g["gameId"], "name": g["name"], "unlock": u, "lineage": bool(g.get("isLineage")), "family": (g.get("gemFamily") or [None])[0],
                     "estimated_gain": round(gain, 1), "mechanic": abs(gain) < 0.05,
                     "effects": eff, "mana_multiplier": mana, "description": g.get("description", "")})
    rows.sort(key=lambda r: (r["mechanic"], -r["estimated_gain"], r["name"]))
    return rows
