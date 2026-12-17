"""Build the embedded data snapshot from a Path of Building (PoE2) checkout.

Only reads files as text; never runs PoB code. Output layout::

    data/snapshot/<commit>/
        manifest.json      commit, date, tree version, counts, sha256 per file
        tree.json.gz       nodes, undirected edges, classes, ascendancies
        gems.json.gz       gems keyed by gameId, with their granted skill's metadata
        slots.json         BuildPlanner inventory slot ids
    data/snapshot/CURRENT  name of the snapshot directory to use
"""
from __future__ import annotations

import datetime as _dt
import gzip
import hashlib
import json
import subprocess
from pathlib import Path
from typing import Any

from .lua_table import FUNCTION, Call, Expr, Ref, iter_assignments, iter_fields, parse_return

SKILL_FILES = ["act_str.lua", "act_dex.lua", "act_int.lua", "other.lua", "minion.lua",
               "sup_str.lua", "sup_dex.lua", "sup_int.lua"]

_SKILL_FIELDS = ("name", "description", "support", "skillTypes", "requireSkillTypes",
                 "excludeSkillTypes", "addSkillTypes", "gemFamily", "weaponTypes", "isLineage", "minionSkillTypes",
                 "cannotBeSupported", "isTrigger", "ignoreMinionTypes", "supportGemsOnly")


def _plain(value: Any) -> Any:
    """Convert parser output to plain JSON, dropping code and keeping references as names."""
    if isinstance(value, dict):
        return {str(k): _plain(v) for k, v in value.items() if v is not FUNCTION}
    if isinstance(value, list):
        return [_plain(v) for v in value if v is not FUNCTION]
    if isinstance(value, Ref):
        name = value.name
        return name.split(".", 1)[1] if name.startswith("SkillType.") else name
    if isinstance(value, (Call, Expr)):
        return None
    return value


def _skill_types(value: Any) -> list:
    """skillTypes is a {SkillType.X = true} map; require/exclude are lists that may hold
    boolean operators (SkillType.AND/OR/NOT) in reverse-polish order. Keep tokens as strings."""
    value = _plain(value)
    if isinstance(value, dict):
        return sorted(k.split(".", 1)[1] if k.startswith("SkillType.") else k for k, v in value.items() if v)
    if isinstance(value, list):
        return [str(v) for v in value]
    return []


def _node_kind(node: dict) -> str:
    if node.get("isOnlyImage"):
        return "image"
    if node.get("isAscendancyStart"):
        return "ascendancy_start"
    if node.get("classesStart"):
        return "class_start"
    if node.get("isJewelSocket"):
        return "jewel"
    if node.get("isKeystone"):
        return "keystone"
    if node.get("isAttribute"):
        return "attribute"
    if node.get("isNotable"):
        return "notable"
    return "small"


def build_tree(tree_src: str) -> dict:
    tree = parse_return(tree_src)
    raw_nodes: dict = tree["nodes"]
    adjacency: dict[int, set] = {int(k): set() for k in raw_nodes}
    for k, node in raw_nodes.items():
        for conn in node.get("connections") or []:
            other = int(conn["id"])
            if other in adjacency:
                adjacency[int(k)].add(other)
                adjacency[other].add(int(k))

    nodes = {}
    for k, node in raw_nodes.items():
        nid = int(k)
        entry = {
            "id": nid,
            "sid": node["stringId"],
            "name": node.get("name", ""),
            "kind": _node_kind(node),
            "stats": [s for s in (_plain(node.get("stats")) or []) if isinstance(s, str)],
            "edges": sorted(adjacency[nid]),
            "group": node.get("group"),
            "orbit": node.get("orbit"),
            "orbitIndex": node.get("orbitIndex"),
        }
        if node.get("ascendancyName"):
            entry["ascendancy"] = node["ascendancyName"]
        if node.get("classesStart"):
            entry["classesStart"] = list(node["classesStart"])
        if node.get("isAttribute") and isinstance(node.get("options"), list):
            entry["attributeOptions"] = [o["name"] for o in node["options"]]
        for flag in ("isMultipleChoice", "isMultipleChoiceOption", "isFreeAllocate", "isSwitchable"):
            if node.get(flag):
                entry[flag] = True
        if node.get("unlockConstraint"):
            entry["unlockConstraint"] = _plain(node["unlockConstraint"])
        nodes[node["stringId"]] = entry

    classes = []
    for cls in tree["classes"]:
        start = next((n["sid"] for n in nodes.values() if cls["name"] in n.get("classesStart", [])), None)
        classes.append({
            "name": cls["name"],
            "base": {"str": cls.get("base_str"), "dex": cls.get("base_dex"), "int": cls.get("base_int")},
            "start": start,
            "ascendancies": [
                {"id": a["internalId"], "name": a["name"],
                 "start": next((n["sid"] for n in nodes.values()
                                if n["kind"] == "ascendancy_start" and n.get("ascendancy") == a["name"]), None),
                 **({"replaces": a["replace"]} if a.get("replace") else {})}
                for a in cls.get("ascendancies", [])
            ],
        })
    return {"nodes": nodes, "classes": classes}


def build_gems(gems_src: str, skill_srcs: list[str]) -> dict:
    skills: dict[str, dict] = {}
    for src in skill_srcs:
        for key, value in iter_assignments(src, "skills"):
            if not isinstance(value, dict):
                continue
            entry = {}
            for f in _SKILL_FIELDS:
                if f in value:
                    if f in ("skillTypes", "requireSkillTypes", "excludeSkillTypes", "addSkillTypes", "minionSkillTypes"):
                        entry[f] = _skill_types(value[f])
                    else:
                        entry[f] = _plain(value[f])
            levels = value.get("levels")
            if isinstance(levels, (dict, list)):
                items = levels.items() if isinstance(levels, dict) else enumerate(levels, start=1)
                lv_out = {}
                for lv, row in items:
                    if isinstance(row, dict):
                        keep = {k: row[k] for k in ("levelRequirement", "spiritReservationFlat",
                                                    "spiritReservationPercent", "cost", "manaMultiplier")
                                if k in row and not isinstance(row[k], (Call, Expr))}
                        if keep:
                            lv_out[str(lv)] = _plain(keep)
                entry["levels"] = lv_out
            sets = value.get("statSets")
            if isinstance(sets, (dict, list)):
                first = sets[0] if isinstance(sets, list) else sets.get(1)
                if isinstance(first, dict):
                    cs = first.get("constantStats")
                    if isinstance(cs, list):
                        entry["constantStats"] = [c for c in _plain(cs) if isinstance(c, list)]
                    st = first.get("stats")
                    if isinstance(st, list):
                        entry["stats"] = [x for x in _plain(st) if isinstance(x, str)]
            skills[str(key)] = entry

    gems = {}
    for key, gem in parse_return(gems_src).items():
        game_id = gem.get("gameId") or key
        effect_id = gem.get("grantedEffectId")
        skill = skills.get(effect_id, {})
        tags = sorted(k for k, v in (gem.get("tags") or {}).items() if v)
        entry = {
            "gameId": game_id,
            "pobKey": key,
            "name": gem.get("name"),
            "support": bool(skill.get("support")) or "support" in tags,
            "tags": tags,
            "gemType": gem.get("gemType"),
            "req": {"str": gem.get("reqStr", 0), "dex": gem.get("reqDex", 0), "int": gem.get("reqInt", 0)},
            "tier": gem.get("Tier"),
            "maxLevel": gem.get("naturalMaxLevel"),
            "grantedEffectId": effect_id,
        }
        for f in ("description", "skillTypes", "requireSkillTypes", "excludeSkillTypes", "addSkillTypes",
                  "gemFamily", "weaponTypes", "isLineage", "minionSkillTypes", "cannotBeSupported", "isTrigger",
                  "ignoreMinionTypes", "supportGemsOnly", "levels", "constantStats", "stats"):
            if f in skill:
                entry[f] = skill[f]
        if game_id in gems:
            # Same gameId reachable from two PoB keys: keep the first, remember the alias.
            gems[game_id].setdefault("aliases", []).append(key)
            continue
        gems[game_id] = entry
    return gems


def build_slots(slots_src: str) -> list:
    data = parse_return(slots_src)
    out = [{"pob": k, "inventory_id": v["id"], "slot_x": v.get("slot_x", 0)} for k, v in data.items()]
    return sorted(out, key=lambda s: (s["inventory_id"], s["slot_x"]))


MISC_FIELDS = ("monsterEvasionTable", "monsterAccuracyTable", "monsterLifeTable", "monsterDamageTable",
               "monsterArmourTable", "characterConstants", "goldRespecPrices")


def build_misc(misc_src: str) -> dict:
    out = {k: _plain(v) for k, v in iter_fields(misc_src, "data") if k in MISC_FIELDS}
    # Constants that live in PoB code rather than data files (source noted for each).
    out["code_constants"] = {
        "ArmourRatio": {"value": 10, "source": "src/Modules/Data.lua (data.misc.ArmourRatio)"},
        "LifePerStrength": {"value": 2, "source": "src/Modules/CalcPerform.lua (Str * 2 -> Life)"},
        "armour_formula": {"value": "DR = A / (A + ArmourRatio * hit)", "source": "src/Modules/CalcDefence.lua armourReductionF"},
        "monster_hit_chance": {"value": "1 - 0.95 * E / (E + 4 * acc)", "source": "src/Modules/CalcDefence.lua monsterHitChance"},
    }
    return out


def _git_info(repo: Path) -> tuple[str, str]:
    try:
        commit = subprocess.check_output(["git", "-C", str(repo), "log", "-1", "--format=%h"], text=True).strip()
        date = subprocess.check_output(["git", "-C", str(repo), "log", "-1", "--format=%cs"], text=True).strip()
        return commit, date
    except (OSError, subprocess.CalledProcessError):
        return "unknown", _dt.date.today().isoformat()


def _write_gz(path: Path, data: Any) -> str:
    raw = json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    # mtime=0 keeps the archive byte-identical across runs
    with open(path, "wb") as fh, gzip.GzipFile(fileobj=fh, mode="wb", mtime=0, compresslevel=9) as gz:
        gz.write(raw)
    return hashlib.sha256(path.read_bytes()).hexdigest()


def ingest(pob_repo: Path, out_root: Path, tree_version: str = "1_0") -> Path:
    src = pob_repo / "src"
    commit, date = _git_info(pob_repo)
    out = out_root / commit
    out.mkdir(parents=True, exist_ok=True)

    tree = build_tree((src / "TreeData" / tree_version / "tree.lua").read_text(encoding="utf-8"))
    gems = build_gems((src / "Data" / "Gems.lua").read_text(encoding="utf-8"),
                      [(src / "Data" / "Skills" / f).read_text(encoding="utf-8") for f in SKILL_FILES])
    slots = build_slots((src / "Data" / "InventorySlots.lua").read_text(encoding="utf-8"))
    misc = build_misc((src / "Data" / "Misc.lua").read_text(encoding="utf-8"))

    files = {
        "tree.json.gz": _write_gz(out / "tree.json.gz", tree),
        "gems.json.gz": _write_gz(out / "gems.json.gz", gems),
    }
    (out / "slots.json").write_text(json.dumps(slots, indent=1), encoding="utf-8")
    (out / "misc.json").write_text(json.dumps(misc, indent=1, sort_keys=True), encoding="utf-8")
    files["misc.json"] = hashlib.sha256((out / "misc.json").read_bytes()).hexdigest()
    files["slots.json"] = hashlib.sha256((out / "slots.json").read_bytes()).hexdigest()

    manifest = {
        "source": "PathOfBuildingCommunity/PathOfBuilding-PoE2",
        "commit": commit,
        "commit_date": date,
        "tree_version": tree_version,
        "counts": {"nodes": len(tree["nodes"]), "classes": len(tree["classes"]), "gems": len(gems),
                   "slots": len(slots)},
        "files": files,
        "license": "Path of Building: MIT (c) David Gowor and contributors. "
                   "Game data (c) Grinding Gear Games.",
    }
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    (out_root / "CURRENT").write_text(commit + "\n", encoding="utf-8")
    return out
