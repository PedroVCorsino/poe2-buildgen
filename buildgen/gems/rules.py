"""Gem rules (stage S2 checks): support compatibility, unlock level, weapons, families, limits, Spirit.

Sources (F unless noted):
* compatibility: PoB ``calcLib.doesTypeExpressionMatch`` / ``canGrantedEffectSupportActiveSkill``
  (requireSkillTypes / excludeSkillTypes as reverse-polish expressions over skill types;
  the active skill's types include the ``addSkillTypes`` of the supports in the group)
* unlock level: a gem of tier T needs the character level of gem level T in the gem level table
  (``levels[T].levelRequirement``). Matches every gem choice in the nine known-good builds.
* Spirit reservations: ``levels[n].spiritReservationFlat``.
* Spirit from the campaign: 30 (act 1) + 30 (act 3) + 40 (act 5) per 1.0 guides; the character
  levels at which they arrive are assumptions (I) in ``SPIRIT_SCHEDULE``.
"""
from __future__ import annotations

import collections
import functools

from ..data import Snapshot

MAX_SUPPORTS = 5
MAX_ACTIVE_SKILLS = 9           # skill gems in use at once; observed in game by the user (I)
SPIRIT_SCHEDULE = [[10, 30], [35, 60], [55, 100]]   # [level, total spirit] — amounts F (web), levels I

# Build weapon words (spec) -> PoB weaponTypes names
WEAPON_NAMES = {
    "two_hand_mace": "Two Hand Mace", "one_hand_mace": "One Hand Mace", "two_hand_sword": "Two Hand Sword",
    "one_hand_sword": "One Hand Sword", "two_hand_axe": "Two Hand Axe", "one_hand_axe": "One Hand Axe",
    "dagger": "Dagger", "claw": "Claw", "bow": "Bow", "crossbow": "Crossbow", "spear": "Spear", "flail": "Flail",
    "staff": "Staff", "quarterstaff": "Staff", "talisman": "Talisman", "wand": "Wand", "sceptre": "Sceptre",
}


@functools.lru_cache(maxsize=None)
def _level_table(snap_path: str) -> tuple:
    from ..data import load_snapshot
    gems = load_snapshot(snap_path).gems
    tables = collections.Counter()
    for e in gems.values():
        lv = e.get("levels") or {}
        if len(lv) >= 20:
            tables[tuple(lv.get(str(i), {}).get("levelRequirement", 0) for i in range(1, 21))] += 1
    return tables.most_common(1)[0][0] if tables else tuple([0, 3, 6, 10, 14, 18, 22, 26, 31, 36, 41, 46, 52,
                                                               58, 64, 66, 72, 78, 84, 90])


def unlock_level(gem: dict, snap: Snapshot) -> int:
    """Lowest character level at which the gem can be used (tier T -> requirement of gem level T)."""
    table = _level_table(str(snap.path))
    tier = gem.get("tier") or 1
    return max(1, table[min(tier, len(table)) - 1])


def type_expression_match(expr: list[str], types: set[str]) -> bool:
    stack: list[bool] = []
    for tok in expr:
        if tok == "OR":
            b = stack.pop()
            stack[-1] = stack[-1] or b
        elif tok == "AND":
            b = stack.pop()
            stack[-1] = stack[-1] and b
        elif tok == "NOT":
            stack[-1] = not stack[-1]
        else:
            stack.append(tok in types)
    return any(stack)


def effective_types(active: dict, supports: list[dict]) -> set[str]:
    types = set(active.get("skillTypes") or [])
    for s in supports:
        types |= set(s.get("addSkillTypes") or [])
    return types


def can_support(support: dict, active: dict, others: list[dict] | None = None) -> tuple[bool, str]:
    if active.get("cannotBeSupported"):
        return False, f"{active['name']} cannot be supported"
    types = effective_types(active, others or [])
    minion = set(active.get("minionSkillTypes") or []) if not support.get("ignoreMinionTypes") else set()
    excl = support.get("excludeSkillTypes") or []
    if excl and type_expression_match(excl, types):
        return False, f"{support['name']} excludes skills of type {_expr_text(excl)}"
    req = support.get("requireSkillTypes") or []
    if req and not type_expression_match(req, types | minion):
        return False, f"{support['name']} needs a skill of type {_expr_text(req)}"
    return True, ""


def _expr_text(expr: list[str]) -> str:
    stack: list[str] = []
    for tok in expr:
        if tok in ("AND", "OR"):
            b = stack.pop()
            stack[-1] = f"({stack[-1]} {tok.lower()} {b})"
        elif tok == "NOT":
            stack[-1] = f"not {stack[-1]}"
        else:
            stack.append(tok)
    return " or ".join(stack)


def weapon_ok(active: dict, weapons: list[str]) -> bool | None:
    """True/False when both the skill and the build declare weapons; None when unknown."""
    wt = active.get("weaponTypes")
    if not wt or not weapons:
        return None
    names = {WEAPON_NAMES.get(w, w) for w in weapons}
    return bool(names & set(wt))


def spirit_cost(gem: dict, gem_level: int = 1) -> int:
    lv = (gem.get("levels") or {}).get(str(gem_level)) or (gem.get("levels") or {}).get("1") or {}
    return int(lv.get("spiritReservationFlat", 0) or 0)


def spirit_available(level: int, schedule: list | None = None, bonus: int = 0) -> int:
    total = 0
    for lv, amount in schedule or SPIRIT_SCHEDULE:
        if lv <= level:
            total = amount
    return total + bonus


# Skills that do not take one of the skill gem slots: granted by the equipped weapon or shield
# (basic weapon attacks such as Sword Slash, Parry, Raise Shield) or by ascendancy passives
# (Manifest Weapon and the other ``SkillGemAscendancy*`` gems).
_FREE_SKILL_PREFIXES = ("SkillGemPlayerDefault", "SkillGemParry", "SkillGemAscendancy", "SkillGemAscendany")
_FREE_SKILL_IDS = {"SkillGemShieldBlock"}


def counts_toward_skill_limit(gem: dict) -> bool:
    """False for skills granted by the weapon, shield or ascendancy (they use no skill gem slot)."""
    name = (gem.get("gameId") or "").rsplit("/", 1)[-1]
    return not (name in _FREE_SKILL_IDS or name.startswith(_FREE_SKILL_PREFIXES))


def _iv(entry) -> tuple[int, int]:
    if isinstance(entry, dict):
        iv = entry.get("level_interval") or entry.get("levels")
        if isinstance(iv, int):
            return (iv, iv)
        if isinstance(iv, list) and len(iv) == 2:
            return (iv[0], iv[1])
    return (1, 100)


def check_skills(skills: list, snap: Snapshot, weapons: list[str] | None = None,
                 spirit_schedule: list | None = None, spirit_bonus: int = 0) -> list[dict]:
    """Findings for a .build ``skills`` array (or IR skills with ``levels``/``supports``).

    Each finding: {severity, code, where, message, fix}."""
    gems = snap.gems
    out: list[dict] = []

    def add(sev, code, where, msg, fix=""):
        out.append({"severity": sev, "code": code, "where": where, "message": msg, "fix": fix})

    persistent: list[tuple[tuple[int, int], dict, str]] = []
    counted: list[tuple[tuple[int, int], dict]] = []
    for i, s in enumerate(skills):
        sid = s if isinstance(s, str) else s.get("id")
        w = f"$.skills[{i}]"
        active = gems.get(sid)
        if not active:
            add("error", "unknown_gem", f"{w}.id", f"{sid!r} is not a gem id in the data",
                "use the gem's gameId (python -m buildgen lookup <name>)")
            continue
        if active["support"]:
            continue
        a_iv = _iv(s)
        if counts_toward_skill_limit(active):
            counted.append((a_iv, active))
        u = unlock_level(active, snap)
        if a_iv[0] < u:
            add("error", "gem_too_early", f"{w}.level_interval",
                f"{active['name']} (tier {active.get('tier')}) is only available from level {u}, planned from {a_iv[0]}",
                f"start it at level {u} or later")
        ok = weapon_ok(active, weapons or [])
        if ok is False:
            add("error", "weapon_mismatch", f"{w}.id",
                f"{active['name']} needs one of {sorted(active['weaponTypes'])}; the build declares {weapons}")
        if spirit_cost(active):
            persistent.append((a_iv, active, w))
        raw_sups = (s.get("support_skills") or s.get("supports") or []) if isinstance(s, dict) else []
        sups = []
        for j, sup in enumerate(raw_sups):
            supid = sup if isinstance(sup, str) else sup.get("id")
            g = gems.get(supid)
            if not g:
                add("error", "unknown_gem", f"{w}.supports[{j}].id", f"{supid!r} is not a gem id in the data",
                    "use the gem's gameId (python -m buildgen lookup <name>)")
            elif g["support"]:
                sups.append((j, g, _iv(sup)))
        for j, g, s_iv in sups:
            ws = f"{w}.support_skills[{j}]"
            others = [o for jj, o, o_iv in sups if jj != j and o_iv[0] <= s_iv[1] and s_iv[0] <= o_iv[1]]
            ok, why = can_support(g, active, others)
            if not ok:
                add("error", "support_incompatible", ws, why, "pick a support compatible with this skill "
                    "(python -m buildgen gems supports <skill>)")
            u = unlock_level(g, snap)
            if s_iv[0] < u:
                add("error", "gem_too_early", f"{ws}.level_interval",
                    f"{g['name']} (tier {g.get('tier')}) is only available from level {u}, planned from {s_iv[0]}",
                    f"start it at level {u} or later")
    # Skill gem slots over time
    for level in range(1, 101):
        used = [g for iv, g in counted if iv[0] <= level <= iv[1]]
        if len(used) > MAX_ACTIVE_SKILLS:
            add("error", "too_many_skills", "$.skills",
                f"at level {level} the build uses {len(used)} skill gems ({', '.join(g['name'] for g in used)}); "
                f"the limit is {MAX_ACTIVE_SKILLS} (weapon/shield skills and ascendancy skills do not count)",
                "end a skill's level range earlier, or move it to an optional note")
            break
    # Spirit over time
    if persistent:
        for level in range(1, 101):
            used = [(g, w) for iv, g, w in persistent if iv[0] <= level <= iv[1]]
            cost = sum(spirit_cost(g) for g, _ in used)
            have = spirit_available(level, spirit_schedule, spirit_bonus)
            if cost > have:
                add("warning", "spirit_over", "$.skills",
                    f"at level {level} the persistent skills reserve {cost} Spirit "
                    f"({', '.join(g['name'] for g, _ in used)}) but only {have} is expected from the campaign",
                    "delay a persistent skill, or count Spirit from gear in the spec (spirit_bonus)")
                break
    return out
