"""Bisection for .build files the game refuses to import.

The validator cannot see everything the in-game planner rejects. When a file fails in game, ``bisect``
writes smaller variants of it; the user tries to import each one and reports which load. Each round halves
the suspect part until one item is left.

Round 1 splits by block: A = passives only, B = skills only, C = gear only, D = name/description/ascendancy
only, E = everything without texts (``additional_text``/``description`` removed). Later rounds halve the
failing block (passives, skills, gear slots), then the supports of a failing skill.

Every variant has its own ``name`` inside the file: the planner caches builds by name.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path

BLOCK_KEY = {"passives": "passives", "skills": "skills", "gear": "inventory_slots"}


def _strip_texts(b: dict) -> dict:
    b = copy.deepcopy(b)
    b.pop("description", None)
    for key in ("passives", "skills", "inventory_slots"):
        for x in b.get(key) or []:
            if isinstance(x, dict):
                x.pop("additional_text", None)
                for sp in x.get("support_skills") or []:
                    if isinstance(sp, dict):
                        sp.pop("additional_text", None)
    return b


def _variant(build: dict, label: str, keys: tuple, items: dict | None = None) -> dict:
    v = {"name": f"{build.get('name', 'build')} bisect {label}"}
    for k in keys:
        if k in build:
            v[k] = copy.deepcopy(build[k])
    for k, idx in (items or {}).items():
        v[k] = [copy.deepcopy(build[k][i]) for i in idx]
    return v


def start(build: dict) -> tuple[dict, dict]:
    """(state, {label: variant build}) for round 1."""
    variants = {
        "A": _variant(build, "R1 A", ("ascendancy", "passives")),
        "B": _variant(build, "R1 B", ("skills",)),
        "C": _variant(build, "R1 C", ("inventory_slots",)),
        "D": _variant(build, "R1 D", ("description", "ascendancy", "author", "link")),
        "E": dict(_strip_texts(build), name=f"{build.get('name', 'build')} bisect R1 E"),
    }
    meaning = {"A": "passives only", "B": "skills only", "C": "gear notes only",
               "D": "name, description, ascendancy only", "E": "everything, without any text"}
    state = {"round": 1, "phase": "blocks", "meaning": meaning, "history": [], "done": False, "result": None}
    return state, variants


def _halves(idx: list[int]) -> tuple[list[int], list[int]]:
    mid = (len(idx) + 1) // 2
    return idx[:mid], idx[mid:]


def _round_for(build: dict, state: dict) -> dict:
    """Variants for the current suspect (state['suspect'] = {block, items, support_of})."""
    r = state["round"]
    sus = state["suspect"]
    key = BLOCK_KEY[sus["block"]]
    if sus.get("support_of") is not None:
        j = sus["support_of"]
        sk = build["skills"][j]
        x, y = _halves(sus["items"])
        out = {}
        for label, part in (("X", x), ("Y", y)):
            s2 = copy.deepcopy(sk)
            s2["support_skills"] = [sk["support_skills"][i] for i in part]
            out[label] = {"name": f"{build.get('name', 'build')} bisect R{r} {label}", "skills": [s2]}
        state["meaning"] = {"X": f"skill {j + 1} with supports {[i + 1 for i in x]}",
                            "Y": f"skill {j + 1} with supports {[i + 1 for i in y]}"}
        return out
    x, y = _halves(sus["items"])
    keys = ("ascendancy",) if sus["block"] == "passives" else ()
    state["meaning"] = {"X": f"{sus['block']} {[i + 1 for i in x]}", "Y": f"{sus['block']} {[i + 1 for i in y]}"}
    return {"X": _variant(build, f"R{r} X", keys, {key: x}), "Y": _variant(build, f"R{r} Y", keys, {key: y})}


def report(build: dict, state: dict, results: dict[str, bool]) -> tuple[dict, dict]:
    """Record which variants imported (True) or failed (False); return (state, next variants or {})."""
    missing = [k for k in state["meaning"] if k not in results]
    if missing:
        raise ValueError(f"report every variant of round {state['round']}: missing {missing}")
    state["history"].append({"round": state["round"], "results": results, "meaning": state["meaning"]})
    fails = [k for k, ok in results.items() if not ok]
    if state["phase"] == "blocks":
        failing_blocks = [b for b, k in (("passives", "A"), ("skills", "B"), ("gear", "C")) if not results.get(k, True)]
        if not results.get("D", True):
            state.update(done=True, result="the name/description/ascendancy part fails: check the description text "
                                           "(markup, characters) and the ascendancy id")
            return state, {}
        if not fails:
            state.update(done=True, result="every part imports alone: the problem is the combination or the size "
                                           "of the file; try the 'By Level' and 'Tree only' variants")
            return state, {}
        if not failing_blocks:
            state.update(done=True, result=("only the full file with texts fails: a text is the problem; "
                                            "compare additional_text markup with corpus/imported_ok/"))
            return state, {}
        block = failing_blocks[0]
        key = BLOCK_KEY[block]
        state["suspect"] = {"block": block, "items": list(range(len(build.get(key) or []))), "support_of": None}
        state["queue"] = failing_blocks[1:]
        state["phase"] = "halving"
        if len(state["suspect"]["items"]) <= 1:
            return _resolve_single(build, state)
    else:
        sus = state["suspect"]
        x, y = _halves(sus["items"])
        fx, fy = not results["X"], not results["Y"]
        if fx:
            sus["items"] = x
        elif fy:
            sus["items"] = y
        else:
            what = "supports" if sus.get("support_of") is not None else sus["block"]
            state.update(done=True, result=f"each half of the suspect {what} imports alone; the problem needs both "
                                           f"halves together: {[i + 1 for i in sus['items']]}")
            return state, {}
        if len(sus["items"]) == 1:
            return _resolve_single(build, state)
    state["round"] += 1
    return state, _round_for(build, state)


def _resolve_single(build: dict, state: dict) -> tuple[dict, dict]:
    sus = state["suspect"]
    if not sus["items"]:
        state.update(done=True, result=f"the {sus['block']} block is empty but fails: check its format")
        return state, {}
    i = sus["items"][0]
    if sus["block"] == "skills" and sus.get("support_of") is None:
        sk = build["skills"][i]
        if len(sk.get("support_skills") or []) > 1:
            state["suspect"] = {"block": "skills", "items": list(range(len(sk["support_skills"]))), "support_of": i}
            state["round"] += 1
            return state, _round_for(build, state)
        state.update(done=True, result=f"skill {i + 1} ({sk.get('id')}) fails on its own")
        return state, {}
    if sus.get("support_of") is not None:
        sk = build["skills"][sus["support_of"]]
        sp = sk["support_skills"][i]
        state.update(done=True, result=f"support {i + 1} of skill {sus['support_of'] + 1} "
                                       f"({sp if isinstance(sp, str) else sp.get('id')}) fails")
        return state, {}
    item = build[BLOCK_KEY[sus["block"]]][i]
    ident = (item.get("id") or item.get("inventory_id")) if isinstance(item, dict) else item
    state.update(done=True, result=f"{sus['block']} item {i + 1} ({ident}) fails on its own")
    return state, {}


def write_variants(out_dir: Path, base_name: str, round_: int, variants: dict) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    for label, b in variants.items():
        p = out_dir / f"{base_name} bisect R{round_} {label}.build"
        p.write_text(json.dumps(b, ensure_ascii=False, indent=1), encoding="utf-8")
        paths.append(p)
    return paths


def parse_report(text: str) -> dict[str, bool]:
    out = {}
    for part in text.split(","):
        if not part.strip():
            continue
        k, _, v = part.partition("=")
        v = v.strip().lower()
        if v not in ("ok", "fail"):
            raise ValueError("report format: A=ok,B=fail,...")
        out[k.strip().upper()] = v == "ok"
    return out
