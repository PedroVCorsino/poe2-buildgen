"""feedback.json — structured feedback and change requests (stage S11).

The AI turns the user's words into entries, shows them to the user, and only then runs ``feedback apply``.
The code applies the effects deterministically and records which stages must run again.

Entry::

    {"id": "fb-001", "date": "2026-12-17", "level": 44, "version": 1,
     "kind": "mechanic_confirmed" | "mechanic_refuted" | "preference" | "dislike" | "request" |
             "import_bug" | "patch" | "note",
     "text": "the user's words",
     "effects": [ {...}, ... ],
     "status": "pending" | "applied" | "rejected", "applied_at": "...", "applied_in": 2, "realized_in": 3}

Effects (``type``):

| type | fields | stage |
|---|---|---|
| assumption | key ("target:…", "state:…", "scope:…"), value 0..1 | S4 |
| profile | set: {…} merged into spec.profile | S4 |
| objective | set: {alpha?, archetype?} | S4 (every node counts as touched) |
| constraint | ban_mechanics / ban_nodes / allow_keystones / require_nodes (+ unban_* to remove) | S4 |
| horizon, respec | set: {…} merged into the spec | S4 |
| lock | kind node/gem/button, target, mode keep/ban, value (button), reason | S4 (node) / S2 (gem) / S7 |
| skill | action add/remove/replace/relevel/button, gem, with, levels [a, b], button, note | S2 |
| support | action add/remove/replace, skill, support, with, levels | S2 |
| mechanic | subject, answer, label F/I/T, source → knowledge/mechanics.json | S9 |
| note | text (goes to the guide's revisions) | S9 |
| character | level, version, missing [], extra [] | — |
| stability | value none/low/medium/high (spec.iteration.stability) | — |
"""
from __future__ import annotations

import copy
import json
import re
from pathlib import Path

from ..data import ROOT, Snapshot
from .common import earliest, resolve_gem, resolve_node, today

KINDS = ("mechanic_confirmed", "mechanic_refuted", "preference", "dislike", "request", "import_bug", "patch", "note")
EFFECT_STAGE = {"assumption": "S4", "profile": "S4", "objective": "S4", "constraint": "S4", "horizon": "S4",
                "respec": "S4", "skill": "S2", "support": "S2", "mechanic": "S9", "note": "S9",
                "character": None, "stability": None}
MECHANICS_PATH = ROOT / "knowledge" / "mechanics.json"
CONSTRAINT_KEYS = {"ban_mechanics": "banned_mechanics", "ban_nodes": "banned_nodes",
                   "allow_keystones": "allow_keystones", "require_nodes": "required_nodes"}


def next_id(entries: list[dict]) -> str:
    n = 1 + max((int(m.group(1)) for e in entries if (m := re.match(r"fb-(\d+)$", e.get("id", "")))), default=0)
    return f"fb-{n:03d}"


def effect_stage(effect: dict) -> str | None:
    if effect.get("type") == "lock":
        return {"node": "S4", "gem": "S2", "button": "S7"}.get(effect.get("kind"))
    return EFFECT_STAGE.get(effect.get("type"))


def validate_entry(e: dict, snap: Snapshot) -> list[str]:
    from ..optimize.model import ARCHETYPE_ALPHA
    from ..optimize.sequence import STABILITY
    p = []
    if not isinstance(e, dict):
        return ["entry must be an object"]
    if e.get("kind") not in KINDS:
        p.append(f"kind must be one of {KINDS}")
    if not isinstance(e.get("text"), str) or not e["text"].strip():
        p.append("text (the user's words) is required")
    effects = e.get("effects", [])
    if not isinstance(effects, list):
        return p + ["effects must be a list"]
    for i, f in enumerate(effects):
        w = f"effects[{i}]"
        t = f.get("type") if isinstance(f, dict) else None
        if t not in EFFECT_STAGE and t != "lock":
            p.append(f"{w}.type must be one of {sorted(list(EFFECT_STAGE) + ['lock'])}")
            continue
        try:
            if t == "assumption":
                if not isinstance(f.get("key"), str) or ":" not in f["key"]:
                    p.append(f"{w}.key must look like 'target:…', 'state:…' or 'scope:…'")
                if not isinstance(f.get("value"), (int, float)) or not 0 <= f["value"] <= 1:
                    p.append(f"{w}.value must be a number in 0..1 (the uptime)")
            elif t in ("profile", "horizon", "respec"):
                if not isinstance(f.get("set"), dict) or not f["set"]:
                    p.append(f"{w}.set must be a non-empty object")
            elif t == "objective":
                s = f.get("set") or {}
                if "alpha" in s and not (isinstance(s["alpha"], (int, float)) and 0 < s["alpha"] < 1):
                    p.append(f"{w}.set.alpha must be in (0, 1)")
                if "archetype" in s and s["archetype"] not in ARCHETYPE_ALPHA:
                    p.append(f"{w}.set.archetype must be one of {sorted(ARCHETYPE_ALPHA)}")
                if not s:
                    p.append(f"{w}.set must have alpha and/or archetype")
            elif t == "constraint":
                keys = set(f) - {"type"}
                ok = set(CONSTRAINT_KEYS) | {"un" + k for k in CONSTRAINT_KEYS}
                if not keys or keys - ok:
                    p.append(f"{w} must use only {sorted(ok)}")
                for k in keys & {"ban_nodes", "require_nodes", "unban_nodes", "unrequire_nodes"}:
                    for x in f[k]:
                        resolve_node(snap, x)
            elif t == "lock":
                if f.get("kind") not in ("node", "gem", "button"):
                    p.append(f"{w}.kind must be node, gem or button")
                elif f["kind"] == "node":
                    resolve_node(snap, f.get("target", ""))
                else:
                    resolve_gem(snap, f.get("target", ""))
                if f.get("kind") == "button" and not f.get("value"):
                    p.append(f"{w}.value (the button) is required for a button lock")
            elif t == "skill":
                if f.get("action") not in ("add", "remove", "replace", "relevel", "button"):
                    p.append(f"{w}.action must be add, remove, replace, relevel or button")
                resolve_gem(snap, f.get("gem", ""), support=False)
                if f.get("action") == "replace":
                    resolve_gem(snap, f.get("with", ""), support=False)
                if f.get("action") in ("add", "relevel") and f.get("levels") is not None:
                    _check_levels(f["levels"], w, p)
                if f.get("action") == "button" and not f.get("button"):
                    p.append(f"{w}.button is required")
            elif t == "support":
                if f.get("action") not in ("add", "remove", "replace"):
                    p.append(f"{w}.action must be add, remove or replace")
                resolve_gem(snap, f.get("skill", ""), support=False)
                resolve_gem(snap, f.get("support", ""), support=True)
                if f.get("action") == "replace":
                    resolve_gem(snap, f.get("with", ""), support=True)
                if f.get("levels") is not None:
                    _check_levels(f["levels"], w, p)
            elif t == "mechanic":
                for k in ("subject", "answer", "source"):
                    if not isinstance(f.get(k), str) or not f[k].strip():
                        p.append(f"{w}.{k} is required")
                if f.get("label") not in ("F", "I", "T"):
                    p.append(f"{w}.label must be F, I or T")
            elif t == "note":
                if not isinstance(f.get("text"), str) or not f["text"].strip():
                    p.append(f"{w}.text is required")
            elif t == "character":
                if not isinstance(f.get("level"), int):
                    p.append(f"{w}.level (int) is required")
            elif t == "stability":
                if f.get("value") not in STABILITY:
                    p.append(f"{w}.value must be one of {sorted(STABILITY)}")
        except ValueError as err:
            p.append(f"{w}: {err}")
    return p


def _check_levels(levels, w, p):
    if not (isinstance(levels, list) and len(levels) == 2 and all(isinstance(x, int) for x in levels)
            and 1 <= levels[0] <= levels[1] <= 100):
        p.append(f"{w}.levels must be [from, to] with 1 <= from <= to <= 100")


def _merge(dst: dict, src: dict) -> dict:
    for k, v in src.items():
        if isinstance(v, dict) and isinstance(dst.get(k), dict):
            _merge(dst[k], v)
        else:
            dst[k] = copy.deepcopy(v)
    return dst


def _set_button(note: str, button: str) -> str:
    if re.match(r"^<b>\{\[[^\]]*\]", note):
        return re.sub(r"^<b>\{\[[^\]]*\]", f"<b>{{[{button}]", note, count=1)
    if note.startswith("["):
        return re.sub(r"^\[[^\]]*\]", f"[{button}]", note, count=1)
    return f"<b>{{[{button}]}} " + note if note else f"<b>{{[{button}]}}"


def apply_effects_to_ir(ir: dict, effects: list[dict], snap: Snapshot) -> list[str]:
    """Skill/support effects on an IR (in place). Returns human-readable change lines."""
    out = []
    skills = ir.setdefault("skills", [])
    name = lambda g: snap.gems[g]["name"]  # noqa: E731

    def find(gid):
        for s in skills:
            if s["id"] == gid:
                return s
        raise ValueError(f"{name(gid)} is not a skill of this build")

    for f in effects:
        if f["type"] == "skill":
            gid = resolve_gem(snap, f["gem"], support=False)
            a = f["action"]
            if a == "add":
                if any(s["id"] == gid for s in skills):
                    raise ValueError(f"{name(gid)} is already a skill of this build")
                note = f.get("note", "")
                if f.get("button"):
                    note = _set_button(note, f["button"])
                skills.append({"id": gid, "levels": f.get("levels") or [1, 100], "note": note, "supports": []})
                out.append(f"+ skill {name(gid)} {f.get('levels') or [1, 100]} (choose supports)")
            elif a == "remove":
                s = find(gid)
                skills.remove(s)
                out.append(f"- skill {name(gid)}")
            elif a == "replace":
                s = find(gid)
                new = resolve_gem(snap, f["with"], support=False)
                s["id"] = new
                s.pop("text_raw", None)
                s.pop("fp", None)
                out.append(f"~ skill {name(gid)} → {name(new)} (supports kept: check them)")
            elif a == "relevel":
                s = find(gid)
                s["levels"] = f["levels"]
                s.pop("fp", None)
                out.append(f"~ skill {name(gid)} levels → {f['levels']}")
            elif a == "button":
                s = find(gid)
                s["note"] = _set_button(s.get("note") or "", f["button"])
                s.pop("fp", None)
                out.append(f"~ skill {name(gid)} button → {f['button']}")
        elif f["type"] == "support":
            s = find(resolve_gem(snap, f["skill"], support=False))
            sup = resolve_gem(snap, f["support"], support=True)
            sups = s.setdefault("supports", [])
            if f["action"] == "add":
                if any(x["id"] == sup for x in sups):
                    raise ValueError(f"{name(sup)} already supports {name(s['id'])}")
                sups.append({"id": sup, "levels": f.get("levels") or list(s.get("levels") or [1, 100])})
                out.append(f"+ support {name(sup)} on {name(s['id'])}")
            elif f["action"] == "remove":
                before = len(sups)
                s["supports"] = [x for x in sups if x["id"] != sup]
                if len(s["supports"]) == before:
                    raise ValueError(f"{name(sup)} does not support {name(s['id'])}")
                out.append(f"- support {name(sup)} on {name(s['id'])}")
            elif f["action"] == "replace":
                new = resolve_gem(snap, f["with"], support=True)
                hit = [x for x in sups if x["id"] == sup]
                if not hit:
                    raise ValueError(f"{name(sup)} does not support {name(s['id'])}")
                hit[0]["id"] = new
                if f.get("levels"):
                    hit[0]["levels"] = f["levels"]
                hit[0].pop("fp", None)
                out.append(f"~ support {name(sup)} → {name(new)} on {name(s['id'])}")
            s.pop("fp", None)
    return out


def apply_effects_to_spec(spec: dict, effects: list[dict], snap: Snapshot) -> list[str]:
    out = []
    for f in effects:
        t = f["type"]
        if t == "assumption":
            spec.setdefault("profile", {}).setdefault("uptimes", {})[f["key"]] = f["value"]
            out.append(f"uptime {f['key']} = {f['value']}")
        elif t == "profile":
            _merge(spec.setdefault("profile", {}), f["set"])
            out.append(f"profile += {json.dumps(f['set'], ensure_ascii=False)}")
        elif t in ("objective", "horizon", "respec"):
            _merge(spec.setdefault(t, {}), f["set"])
            out.append(f"{t} += {json.dumps(f['set'], ensure_ascii=False)}")
        elif t == "constraint":
            cons = spec.setdefault("constraints", {})
            for k, v in f.items():
                if k == "type":
                    continue
                remove = k.startswith("un")
                key = CONSTRAINT_KEYS[k[2:] if remove else k]
                vals = [resolve_node(snap, x) for x in v] if key in ("banned_nodes", "required_nodes") else list(v)
                cur = cons.setdefault(key, [])
                if remove:
                    cons[key] = [x for x in cur if x not in vals]
                else:
                    cons[key] = cur + [x for x in vals if x not in cur]
                out.append(f"constraints.{key} {'-' if remove else '+'}= {vals}")
        elif t == "stability":
            spec.setdefault("iteration", {})["stability"] = f["value"]
            out.append(f"stability = {f['value']}")
    return out


def load_mechanics() -> list[dict]:
    if MECHANICS_PATH.exists():
        return json.loads(MECHANICS_PATH.read_text(encoding="utf-8"))
    return []


def add_mechanic(effect: dict, slug: str, snapshot: str) -> dict:
    items = load_mechanics()
    n = 1 + max((int(m.group(1)) for x in items if (m := re.match(r"M(\d+)$", x.get("id", "")))), default=0)
    item = {"id": f"M{n}", "subject": effect["subject"], "answer": effect["answer"], "label": effect["label"],
            "source": effect["source"], "date": today(), "snapshot": snapshot, "builds": [slug]}
    for x in items:
        if x["subject"].strip().lower() == item["subject"].strip().lower():
            x.update({k: item[k] for k in ("answer", "label", "source", "date", "snapshot")})
            if slug not in x.setdefault("builds", []):
                x["builds"].append(slug)
            item = x
            break
    else:
        items.append(item)
    MECHANICS_PATH.parent.mkdir(exist_ok=True)
    MECHANICS_PATH.write_text(json.dumps(items, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return item


def search_mechanics(term: str) -> list[dict]:
    low = term.lower()
    return [x for x in load_mechanics() if low in (x["subject"] + " " + x["answer"]).lower()]


def summarize(entries: list[dict]) -> str:
    lines = []
    for e in entries:
        lines.append(f"{e['id']} [{e.get('status', 'pending')}] {e['kind']}"
                     + (f" (lvl {e['level']})" if e.get("level") else "") + f": {e['text']}")
        for f in e.get("effects", []):
            lines.append("    · " + json.dumps(f, ensure_ascii=False))
    return "\n".join(lines) or "no feedback yet"


__all__ = ["validate_entry", "apply_effects_to_ir", "apply_effects_to_spec", "add_mechanic", "search_mechanics",
           "next_id", "effect_stage", "earliest", "summarize", "Path"]
