"""Heuristic scoring model for passive trees (stage S4).

Pipeline per build:
  1. ``Profile`` — what the build does (weapon, damage kinds/types, defence, uptimes, utility weights,
     attribute requirements). Comes from ``spec.json`` → ``profile``.
  2. ``node_features`` — every passive becomes a small vector of *features* (dmg_inc, def_inc, life_inc…)
     after keeping only the modifiers relevant to the profile and weighting conditional ones by uptime.
  3. ``Evaluator.score(totals, level)`` — damage proxy D and survival proxy E from the summed features:
     ``score = α·ln D + (1−α)·ln E − attribute deficit penalty``.

Every constant lives in ``model.json`` and is an assumption (I) unless its ``source`` says otherwise.
The model ranks trees; it does not predict in-game numbers. PoB (or the game) is the referee.
"""
from __future__ import annotations

import functools
import json
import math
import re
from dataclasses import dataclass, field
from pathlib import Path

from ..data import Snapshot
from ..stats.classify import classify_line, split_lines

MODEL_PATH = Path(__file__).resolve().parent / "model.json"
ELEMENTS = ("fire", "cold", "lightning")
DAMAGE_TYPES = ("physical", "fire", "cold", "lightning", "chaos")
_STOP = {"skills", "skill", "all", "your", "you", "use", "yourself", "using", "with", "from", "the", "a", "an",
         "of", "that", "are", "have", "has", "by", "used", "damage", "and"}
ARCHETYPE_ALPHA = {"tank": 0.25, "balanced": 0.5, "hit_damage": 0.75, "dps": 0.8, "crit": 0.75}


@functools.lru_cache(maxsize=None)
def load_model(path: str | None = None) -> dict:
    return json.loads(Path(path or MODEL_PATH).read_text(encoding="utf-8"))


def _singular(word: str) -> str:
    if word.endswith("ves"):
        return word[:-3] + "f"   # staves -> staff (close enough for matching)
    if word.endswith("ies"):
        return word[:-3] + "y"
    if word.endswith("s") and not word.endswith("ss"):
        return word[:-1]
    return word


def tokens(slug: str) -> set[str]:
    return {_singular(w) for w in slug.split("_") if w and w not in _STOP and not w.isdigit()}


@dataclass
class Profile:
    weapons: list[str] = field(default_factory=list)       # condition slugs that match, e.g. maces, two_handed_weapons
    kinds: list[str] = field(default_factory=list)         # attack, melee, spell, projectile, area, slam, strike, hit, dot…
    types: dict = field(default_factory=lambda: {"physical": 1.0})
    tags: list[str] = field(default_factory=list)          # extra tokens skills/scopes may require (empowered, warcry…)
    defense: list[str] = field(default_factory=lambda: ["armour"])
    base_crit: float = 5.0
    speed_weight: float = 1.0                              # 0 when the main skill ignores attack speed
    uptimes: dict = field(default_factory=dict)            # "target:heavy_stunned_enemies": 0.5
    utility: dict = field(default_factory=dict)            # stat -> damage-equivalent weight per 1 (in % of damage)
    utility_defense: dict = field(default_factory=dict)    # stat -> EHP-equivalent weight per 1 (in % of EHP)
    allies: list[str] = field(default_factory=list)        # minions, companions… scopes that benefit the build
    requirements: dict = field(default_factory=dict)       # attr -> [[level, required], ...]
    primary_attribute: str = "str"
    flag_values: list = field(default_factory=list)        # like model.json flag_values, per build

    @classmethod
    def from_dict(cls, d: dict) -> "Profile":
        known = {f for f in cls.__dataclass_fields__}
        return cls(**{k: v for k, v in d.items() if k in known})

    @functools.cached_property
    def token_set(self) -> set[str]:
        out: set[str] = set()
        for group in (self.kinds, self.tags, self.weapons, list(self.types)):
            for x in group:
                out |= tokens(x)
        return out

    def element_fraction(self, tag: str) -> float:
        if tag == "elemental":
            return sum(self.types.get(e, 0) for e in ELEMENTS)
        return self.types.get(tag, 0.0)


# ---------------------------------------------------------------------------------------------
# Relevance and condition weights
# ---------------------------------------------------------------------------------------------
def _cond_weight(cond: dict, prof: Profile, model: dict) -> float:
    up = model["uptime"]
    if "weapon" in cond:
        return 1.0 if cond["weapon"] in prof.weapons else 0.0
    if "weapon_state" in cond:
        return 1.0 if tokens(cond["weapon_state"]) <= prof.token_set else 0.0
    if "tag" in cond:
        return 1.0 if tokens(cond["tag"]) <= prof.token_set else 0.0
    if "source" in cond:
        src = up["source"]
        return src.get(cond["source"], src["default"]) if isinstance(src, dict) else src
    if "recently" in cond and len(cond) == 1:
        return prof.uptimes.get("recently", up["recently"])
    for key in ("target", "state"):
        if key in cond:
            v = cond[key]
            if isinstance(v, dict):
                name = f"{key}:{v.get('kind')}:{v.get('what', '')}"
                if name in prof.uptimes:
                    return prof.uptimes[name]
                if v.get("kind") == "state_known":
                    w = v.get("what", "")
                    return prof.uptimes.get(f"state:{w}", up["state"].get(w, up["state"]["default"]))
                return up["kind"].get(v.get("kind"), up["generic"])
            if f"{key}:{v}" in prof.uptimes:
                return prof.uptimes[f"{key}:{v}"]
            if cond.get("generic"):
                return up["generic"]
            table = up[key]
            return table.get(v, table["default"])
    if "event" in cond:
        return prof.uptimes.get(f"event:{cond['event']}", up["event"])
    if "per" in cond:
        return prof.uptimes.get(f"per:{cond['per']}", up["per"])
    return up["generic"]


def _scope_weight(scope: dict | None, prof: Profile) -> float:
    if not scope:
        return 1.0
    name = scope["name"]
    if scope["kind"] == "actor":
        ok = any(a in name for a in prof.allies)
    elif scope["kind"] in ("skill", "generic"):
        ok = tokens(name) <= prof.token_set
    else:
        ok = False  # effects on enemies / others: not scored here
    # A matching scope may still apply only part of the time (e.g. empowered attacks).
    return prof.uptimes.get(f"scope:{name}", 1.0) if ok else 0.0


def _flag_features(mod: dict, prof: Profile, model: dict) -> dict:
    """Mechanic sentences (status 'flag') given a value by model.json/profile 'flag_values'."""
    stat = mod.get("stat") or ""
    for rule in list(prof.flag_values) + list(model.get("flag_values", [])):
        if rule["match"] in stat:
            w = 1.0
            if rule.get("uptime_from_text"):
                m = re.search(r"against_(.+?)_enemies", stat)
                if m:
                    w = _cond_weight({"target": m.group(1) + "_enemies"}, prof, model)
            return {rule["feature"]: rule["value"] * w}
    return {}


def mod_features(mod: dict, prof: Profile, model: dict) -> dict:
    """Map one classified modifier to model features (empty when irrelevant)."""
    if mod["status"] == "flag":
        return _flag_features(mod, prof, model)
    if mod["status"] not in ("modeled", "partial") or mod.get("value") is None:
        return {}
    w = _scope_weight(mod.get("scope"), prof)
    for c in mod.get("cond") or []:
        if w == 0:
            break
        w *= _cond_weight(c, prof, model)
    if w == 0:
        return {}
    op, stat, v, tags = mod["op"], mod["stat"], mod["value"] * w, mod.get("tags") or []
    out: dict = {}

    def add(k, x):
        out[k] = out.get(k, 0.0) + x

    if stat == "damage" and op in ("inc", "more"):
        kinds = [t for t in tags if t not in DAMAGE_TYPES and t != "elemental"]
        elems = [t for t in tags if t in DAMAGE_TYPES or t == "elemental"]
        if any(k not in prof.kinds for k in kinds if k != "hit") or ("hit" in kinds and "dot" in prof.kinds and "hit" not in prof.kinds):
            return {}
        frac = 1.0 if not elems else min(1.0, sum(prof.element_fraction(e) for e in elems))
        if frac == 0:
            return {}
        if op == "inc":
            add("dmg_inc", v * frac)
        else:
            add("dmg_more_log", math.log1p(max(-0.99, v * frac / 100)))
        return out
    if op == "extra_as":
        frm = mod.get("from", "all")
        base = 1.0 if frm in ("all", "") else prof.element_fraction(frm)
        add("extra", v * base)
        return out
    if op == "penetration":
        el = tags[0] if tags else "elemental"
        el = el.replace("_resistance", "")
        add("pen", v * prof.element_fraction(el))
        return out
    if op == "inc" and stat in ("attack_speed", "cast_speed", "skill_speed"):
        need = {"attack_speed": "attack", "cast_speed": "spell"}.get(stat)
        if need is None or need in prof.kinds:
            add("speed", v * prof.speed_weight)
        return out
    if op == "inc" and stat == "crit_chance":
        add("crit_inc", v)
        return out
    if op == "inc" and stat == "crit_damage":
        add("critdmg_inc", v)
        return out
    # --- defence ---------------------------------------------------------------------------------
    if stat == "life" and op == "inc":
        add("life_inc", v)
        return out
    if stat == "life" and op == "flat":
        add("life_flat", v)
        return out
    if stat in ("armour", "evasion", "energy_shield") and stat in prof.defense:
        if op == "inc":
            add("def_inc", v / len(prof.defense))
        elif op == "flat":
            add("def_flat", v)
        return out
    if op == "flat" and stat.startswith("res_") and stat != "res_chaos":
        add("res", v / 3)
        return out
    if op == "flat" and stat.startswith("max_res_") and stat != "max_res_chaos":
        add("maxres", v / 3)
        return out
    if op == "armour_applies" and "armour" in prof.defense:
        share = 1.0 if ("elemental" in tags or not tags) else len([t for t in tags if t in ELEMENTS]) / 3
        add("armour_ele", v * share)
        return out
    if op == "gain_from" and stat == "gain_from_armour" and "armour" in prof.defense:
        add("def_flat", v / 100 * model["gear_strength_requirement"]["value"])
        return out
    if op in ("regen_pct", "recoup", "leech") and stat in model["recovery"]:
        add("recovery", v * model["recovery"][stat] * 100)
        return out
    if op == "flat" and stat in ("str", "dex", "int"):
        add(stat, v)
        return out
    if op == "flat" and stat == "attr_any":
        add("attr_any", v)
        return out
    # --- utility (damage- or EHP-equivalent per point) -------------------------------------------
    if stat in prof.utility:
        add("util_dmg", v * prof.utility[stat])
    elif stat in model["utility_damage"] and op == "inc":
        add("util_dmg", v * model["utility_damage"][stat])
    if stat in prof.utility_defense:
        add("util_def", v * prof.utility_defense[stat])
    elif stat in model["utility_defense"] and op == "inc":
        add("util_def", v * model["utility_defense"][stat])
    return out


def node_features(node: dict, prof: Profile, model: dict) -> dict:
    out: dict = {}
    for stat in node.get("stats", []):
        for line in split_lines(stat):
            for mod in classify_line(line):
                for k, x in mod_features(mod, prof, model).items():
                    out[k] = out.get(k, 0.0) + x
    if node.get("attributeOptions"):
        out["attr_any"] = out.get("attr_any", 0.0)  # value comes from the "+5 to any Attribute" line
    return out


# ---------------------------------------------------------------------------------------------
# Evaluation
# ---------------------------------------------------------------------------------------------
class Evaluator:
    def __init__(self, snap: Snapshot, prof: Profile, cls_name: str, alpha: float, model: dict | None = None):
        self.snap, self.prof, self.alpha = snap, prof, alpha
        self.model = model or load_model()
        cls = snap.class_info(cls_name)
        if not cls:
            raise ValueError(f"unknown class {cls_name}")
        self.base_attr = {k: (cls["base"].get(k) or 0) for k in ("str", "dex", "int")}
        misc = snap.misc
        self.dmg_table = misc.get("monsterDamageTable") or [10 * (i + 1) for i in range(100)]
        self.acc_table = misc.get("monsterAccuracyTable") or [30 + 40 * i for i in range(100)]

    def requirement(self, attr: str, level: int) -> float:
        pts = sorted(self.prof.requirements.get(attr, []))
        req = 0.0
        for lv, value in pts:
            if lv <= level:
                req = value
        return req

    def damage(self, t: dict) -> float:
        m = self.model
        p = self.prof
        inc = 1 + (t.get("dmg_inc", 0) + t.get("util_dmg", 0)) / 100
        more = math.exp(t.get("dmg_more_log", 0))
        extra = 1 + t.get("extra", 0) / 100
        speed = 1 + t.get("speed", 0) / 100
        c = min(1.0, p.base_crit / 100 * (1 + t.get("crit_inc", 0) / 100))
        crit = 1 + c * m["base_crit_bonus"] / 100 * (1 + t.get("critdmg_inc", 0) / 100)
        r = m["enemy_resistance"]
        pen = 1 + t.get("pen", 0) / 100 / (1 - r)
        return max(1e-6, inc * more * extra * speed * crit * pen)

    def survival(self, t: dict, level: int) -> float:
        m = self.model
        lv = max(1, min(100, level))
        strength = self.base_attr["str"] + t.get("str", 0)
        life_cfg = m["life"]
        pool = (life_cfg["base"] + life_cfg["per_level"] * lv + life_cfg["per_strength"] * strength
                + t.get("life_flat", 0)) * (1 + t.get("life_inc", 0) / 100)
        ref = sum(m["reference_defense_per_level"].get(d, 0) for d in self.prof.defense) / max(1, len(self.prof.defense))
        defense = ref * lv * (1 + t.get("def_inc", 0) / 100) + t.get("def_flat", 0)
        armour = defense if "armour" in self.prof.defense else 0.0
        evasion = defense if "evasion" in self.prof.defense else 0.0
        if "energy_shield" in self.prof.defense:
            pool += defense
        hits = m["hits"]
        res_cap = 75 + t.get("maxres", 0)
        res = min(res_cap, m["base_player_resistance"] + t.get("res", 0)) / 100
        acc = self.acc_table[lv - 1]
        evade = 0.95 * evasion / (evasion + 4 * acc) if evasion else 0.0
        ehp = 0.0
        for mult, weight in ((hits["mob_mult"], 1 - hits["boss_weight"]), (hits["boss_mult"], hits["boss_weight"])):
            h = self.dmg_table[lv - 1] * mult
            dr = min(m["max_phys_dr"], armour / (armour + hits["armour_ratio"] * h)) if armour else 0.0
            dr_ele = min(m["max_phys_dr"], dr * min(100.0, t.get("armour_ele", 0)) / 100)
            e_phys = 1 / ((1 - dr) * (1 - evade))
            e_ele = 1 / ((1 - res) * (1 - dr_ele) * (1 - evade))
            ehp += weight * (hits["phys_share"] * e_phys + (1 - hits["phys_share"]) * e_ele)
        recovery = 1 + (t.get("recovery", 0) + t.get("util_def", 0)) / 100
        return max(1e-6, pool * ehp * recovery)

    def attribute_deficit(self, t: dict, level: int) -> float:
        deficit = 0.0
        for a in ("str", "dex", "int"):
            have = self.base_attr[a] + t.get(a, 0)
            deficit += max(0.0, self.requirement(a, level) - have)
        return max(0.0, deficit - t.get("attr_any", 0))

    def score(self, t: dict, level: int = 90, alpha: float | None = None) -> float:
        a = self.alpha if alpha is None else alpha
        return (a * math.log(self.damage(t)) + (1 - a) * math.log(self.survival(t, level))
                - self.model["attribute_deficit_penalty"] * self.attribute_deficit(t, level))


def add_into(total: dict, feats: dict, sign: float = 1.0) -> dict:
    out = dict(total)
    for k, v in feats.items():
        out[k] = out.get(k, 0.0) + sign * v
    return out


def points_at_level(level: int, model: dict | None = None) -> int:
    """Passive points that can be spent on the regular tree at a character level.

    Level-ups (one per level after 1) plus campaign quest points, unless model quest_points.mode is
    'weapon_set_only'. Weapon set nodes are paid from this same pool: regular + max(set1, set2).
    """
    m = model or load_model()
    q = m["quest_points"]
    bonus = 0
    if q.get("mode", "regular") == "regular":
        for lv, b in q["table"]:
            if lv <= level:
                bonus = b
    return max(0, level - 1) + bonus


def weapon_set_points_at_level(level: int, model: dict | None = None) -> int:
    """Weapon set passive points available at a character level (campaign rewards)."""
    m = model or load_model()
    pts = 0
    for lv, b in m["weapon_set_points"]["table"]:
        if lv <= level:
            pts = b
    return pts


def level_for_weapon_set_point(k: int, model: dict | None = None) -> int:
    for lv in range(1, 101):
        if weapon_set_points_at_level(lv, model) >= k:
            return lv
    return 100


def level_for_point(k: int, model: dict | None = None) -> int:
    """First level at which the k-th passive point (1-based) is available."""
    for lv in range(1, 101):
        if points_at_level(lv, model) >= k:
            return lv
    return 100


def phase_key(level: int, model: dict | None = None) -> str:
    m = model or load_model()
    for limit, key in m["phases"]:
        if level <= limit:
            return key
    return m["phases"][-1][1]


_BANNED_WORDS = {"totem": r"\bTotems?\b", "trap": r"\bTraps?\b", "mine": r"\bMines?\b", "minion": r"\bMinions?\b",
                 "companion": r"\bCompanions?\b", "shapeshift": r"\bShapeshift(?:ed|ing)?\b"}


def banned_by_mechanics(node: dict, mechanics: list[str]) -> bool:
    text = " ".join(node.get("stats", []))
    return any(re.search(_BANNED_WORDS.get(m, r"\b" + re.escape(m) + r"\b"), text, re.IGNORECASE) for m in mechanics)
