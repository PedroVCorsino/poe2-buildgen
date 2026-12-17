"""Concept catalog for discovery (stage S1a).

A concept is ascendancy + main skill. Its features come from the data snapshot (label I: proxies) and,
when present, from curated annotations in ``knowledge/archetypes.json`` (F when confirmed by playing, I
otherwise). Everything is generated, so a new patch's classes, ascendancies and skills enter by themselves.

Continuous features are in 0..1:

| feature | meaning | from |
|---|---|---|
| magic | looks and feels like casting | spell → 1, elemental attack → 0.6, physical attack → 0 |
| speed | fast, mobile | speed passives near the class start, ascendancy speed text, skill usable while moving / travel |
| range | 0 = in melee, 1 = from far away | melee / projectile / spell area tags |
| tank | survives by itself | defence and life passives near the class start + ascendancy defence text |
| minion | others fight for you | minion tag, minion passives and ascendancy text |
| complexity | needs combos, setup or timing | payoff/detonator/conditional/stages/channelling/infusion/trigger tags |
| clear | 1 = clears packs, 0 = single target | area/projectile/chain/nova vs strike/payoff |

Categorical: elements (fire, cold, lightning, chaos, physical), weapon family, defence (armour, evasion,
energy shield) of the class region, mechanics (trap, mine, totem, minion, shapeshift) for hard filters.
"""
from __future__ import annotations

import json
import re
from functools import lru_cache

from ..data import ROOT, load_snapshot

KNOWLEDGE = ROOT / "knowledge" / "archetypes.json"
CONT = ("magic", "speed", "range", "tank", "minion", "complexity", "clear")
ELEMENTS = ("fire", "cold", "lightning", "chaos", "physical")
DEFENCES = ("armour", "evasion", "es")
WEAPON_FAMILY = {"Two Hand Sword": "sword", "One Hand Sword": "sword", "Spear": "spear", "Crossbow": "crossbow",
                 "Staff": "quarterstaff", "Two Hand Mace": "mace", "One Hand Mace": "mace", "Dagger": "dagger",
                 "Bow": "bow", "Talisman": "talisman", "Claw": "claw", "Flail": "flail", "One Hand Axe": "axe",
                 "Two Hand Axe": "axe", "None": "unarmed"}
NOT_MAIN = {"buff", "persistent", "meta", "herald", "aura", "mark", "curse", "banner", "warcry", "companion",
            "orb"}
KW = {
    "speed": r"Movement Speed|Attack Speed|Cast Speed|Skill Speed",
    "armour": r"\bArmour\b", "evasion": r"\bEvasion\b", "es": r"Energy Shield",
    "life": r"maximum Life|Life Regeneration|Recoup|Life Recovery", "block": r"\bBlock\b",
    "minion": r"\bMinions?\b|\bAllies\b|Companion",
    "fire": r"\bFire\b|Ignite|Burning", "cold": r"\bCold\b|Freeze|Chill", "lightning": r"\bLightning\b|Shock|Electrocut",
    "chaos": r"\bChaos\b|Wither|Poison", "physical": r"\bPhysical\b|Bleed",
}


RADIUS = 12   # passives within this many steps of the class start describe the class's region


def _count(texts: list[str], pattern: str) -> int:
    rx = re.compile(pattern)
    return sum(1 for t in texts if rx.search(t))


def _norm(d: dict[str, dict]) -> dict[str, dict]:
    keys = {k for v in d.values() for k in v}
    mx = {k: max((v.get(k, 0) for v in d.values()), default=0) or 1 for k in keys}
    return {name: {k: v.get(k, 0) / mx[k] for k in keys} for name, v in d.items()}


@lru_cache(maxsize=1)
def _region_features() -> dict[str, dict]:
    """Keyword counts of the passives within 20 steps of each class start, normalized across classes."""
    snap = load_snapshot()
    by_id = snap.nodes_by_id
    out = {}
    for cls in snap.tree["classes"]:
        name = cls["name"]
        start = snap.class_info(name)["start"]
        dist = {start: 0}
        frontier = [start]
        while frontier:
            nxt = []
            for u in frontier:
                if dist[u] >= RADIUS:
                    continue
                for e in snap.nodes[u]["edges"]:
                    v = by_id[e]["sid"]
                    n = snap.nodes[v]
                    if v not in dist and not n.get("ascendancy") and n["kind"] not in ("class_start", "ascendancy_start"):
                        dist[v] = dist[u] + 1
                        nxt.append(v)
            frontier = nxt
        texts = [" ".join(snap.nodes[v].get("stats", [])) for v in dist]
        out[name] = {k: _count(texts, p) / max(1, len(texts)) for k, p in KW.items()}   # share of the region
    return _norm(out)


@lru_cache(maxsize=1)
def _ascendancy_features() -> dict[str, dict]:
    snap = load_snapshot()
    texts: dict[str, list[str]] = {}
    for n in snap.nodes.values():
        if n.get("ascendancy"):
            texts.setdefault(n["ascendancy"], []).append(n.get("name", "") + ": " + " ".join(n.get("stats", [])))
    return _norm({a: {k: _count(t, p) for k, p in KW.items()} for a, t in texts.items()})


def skill_features(g: dict) -> dict:
    tags = set(g.get("tags") or [])
    types = set(g.get("skillTypes") or [])
    spell, attack = "spell" in tags, "attack" in tags
    elements = {e: 1.0 for e in ("fire", "cold", "lightning", "chaos") if e in tags}
    if "physical" in tags or (attack and not elements):
        elements["physical"] = 1.0
    elemental = any(e in elements for e in ("fire", "cold", "lightning", "chaos"))
    # elemental weapon attacks that also need Intelligence (e.g. quarterstaff strikes) read like spells
    magic = 1.0 if spell else (0.75 if attack and elemental and (g.get("req") or {}).get("int", 0) >= 40
                               else 0.6 if attack and elemental else 0.0)
    if "minion" in tags:
        magic = max(magic, 0.5)
    if "melee" in tags:
        rng = 0.0
    elif "projectile" in tags:
        rng = 1.0
    elif spell:
        rng = 0.75
    else:
        rng = 0.5
    clear = 0.5 + 0.25 * ("area" in tags) + 0.25 * bool(tags & {"projectile", "chaining", "nova"}) \
        - 0.3 * ("strike" in tags) - 0.2 * ("payoff" in tags)
    combo = len(tags & {"payoff", "detonator", "conditional", "stages", "channelling", "remnant", "trigger"}) \
        + ("ConsumesInfusion" in types)
    speed = 1.0 if "travel" in tags else 0.75 if "UsableWhileMoving" in types else 0.2 if "channelling" in tags else 0.5
    weapons = sorted({WEAPON_FAMILY.get(w, w.lower()) for w in (g.get("weaponTypes") or {})}) or (
        ["caster"] if spell else ["minion"] if "minion" in tags else ["any"])
    mech = sorted(tags & {"trap", "mine", "totem", "minion", "shapeshift"})
    return {"magic": magic, "range": rng, "clear": max(0.0, min(1.0, clear)), "speed": speed,
            "complexity": min(1.0, 0.3 + 0.15 * combo), "minion": 1.0 if "minion" in tags else 0.0,
            "elements": elements, "weapons": weapons, "mechanics": mech}


def _main_skill(g: dict) -> bool:
    tags = set(g.get("tags") or [])
    return (not g.get("support") and g.get("tier") and not g.get("isLineage")
            and bool(tags & {"attack", "spell", "minion"}) and not tags & NOT_MAIN)


def _class_attrs(base: dict) -> set[str]:
    return {a for a, v in base.items() if v >= 11}


@lru_cache(maxsize=1)
def knowledge() -> dict:
    if KNOWLEDGE.exists():
        return json.loads(KNOWLEDGE.read_text(encoding="utf-8"))
    return {}


@lru_cache(maxsize=1)
def catalog() -> list[dict]:
    """Every concept (ascendancy × compatible main skill) with its features."""
    snap = load_snapshot()
    region = _region_features()
    ascf = _ascendancy_features()
    kn = knowledge()
    class_weapons = kn.get("class_weapons", {})
    skills = [g for g in snap.gems.values() if _main_skill(g)]
    out = []
    for asc_id, asc in snap.ascendancies.items():
        cls = asc.get("class")
        info = snap.class_info(cls) if cls else None
        if not info or asc["name"] not in ascf:
            continue
        attrs = _class_attrs(info["base"])
        r, a = region[cls], ascf[asc["name"]]
        cls_def = {"armour": r["armour"], "evasion": r["evasion"], "es": r["es"]}
        tot = sum(cls_def.values()) or 1
        cls_def = {k: v / tot for k, v in cls_def.items()}
        for g in skills:
            req = g.get("req") or {}
            main_attr = {k for k, v in req.items() if v and v >= 40}
            if main_attr and not (main_attr & attrs):
                continue
            sf = skill_features(g)
            fit = 1.0 if set(sf["weapons"]) & set(class_weapons.get(cls, [])) else 0.0
            feat = {
                "magic": 0.85 * sf["magic"] + 0.15 * max(a.get(e, 0) for e in ("fire", "cold", "lightning", "chaos")),
                "speed": 0.4 * r["speed"] + 0.3 * a["speed"] + 0.3 * sf["speed"],
                "range": sf["range"],
                "tank": 0.5 * max(r["armour"], r["evasion"], r["es"]) * 0.6 + 0.5 * 0.4 * r["life"]
                + 0.3 * (a["armour"] + a["evasion"] + a["es"] + a["life"] + a["block"]) / 5 + 0.2 * r["block"],
                "minion": (0.6 + 0.25 * a["minion"] + 0.15 * r["minion"]) if sf["minion"] else 0.3 * a["minion"],
                "complexity": sf["complexity"],
                "clear": sf["clear"],
            }
            elements = {e: min(1.0, sf["elements"].get(e, 0) + 0.3 * a.get(e, 0)) for e in ELEMENTS}
            out.append({"id": f"{asc_id}:{g['gameId'].rsplit('/', 1)[-1]}", "ascendancy": asc_id,
                        "ascendancy_name": asc["name"], "class": cls, "skill": g["gameId"], "skill_name": g["name"],
                        "features": {k: round(min(1.0, max(0.0, v)), 3) for k, v in feat.items()},
                        "elements": elements, "defence": cls_def, "weapons": sf["weapons"],
                        "mechanics": sf["mechanics"], "class_fit": fit, "curated": None})
    _apply_curated(out, kn)
    return out


def _apply_curated(concepts: list[dict], kn: dict) -> None:
    asc_notes = kn.get("ascendancy_notes", {})
    by_pair = {(c["ascendancy"], c.get("skill")): c for c in kn.get("concepts", [])}
    for c in concepts:
        notes = []
        an = asc_notes.get(c["ascendancy"])
        if an:
            for k, v in (an.get("adjust") or {}).items():
                c["features"][k] = round(0.5 * c["features"][k] + 0.5 * v, 3)
            notes.append({"label": an.get("label", "I"), "note": an.get("note", ""), "source": an.get("source", "")})
        cur = by_pair.get((c["ascendancy"], c["skill_name"]))
        if cur:
            for k, v in (cur.get("adjust") or {}).items():
                c["features"][k] = v
            notes.append({"label": cur.get("label", "I"), "note": cur.get("note", ""), "source": cur.get("source", "")})
        c["curated"] = notes or None
