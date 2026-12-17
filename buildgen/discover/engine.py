"""Discovery engine (S1a): preferences, scoring, adaptive questions, confirmation lock, recommendation.

``preferences.json`` (one per discovery session, ``builds/_discovery/<slug>/``)::

    {"request": "the user's words",
     "weights": {"magic": {"w": 2, "status": "stated"}, "speed": {"w": 1, "status": "inferred"}, ...},
     "elements": {"fire": 0, ...}, "defence": {"armour": 0, "evasion": 0, "es": 0},
     "weapons": {"like": [], "dislike": []},
     "constraints": {"ban_mechanics": ["trap", "mine"], "only_classes": [], "ban_classes": []},
     "references": ["Vanguard (Mass Effect 2)"],
     "rounds": 0, "asked": ["range"], "answers": {"range": "a"},
     "confirmed": false, "confirmation": null}

Weights go from -2 (avoid) to +2 (want). ``status``: stated (the user said it), inferred (the AI deduced it),
unknown. Only stated preferences are certain; inferred and unknown ones are what the questions are for.
"""
from __future__ import annotations

import copy
import json

from ..data import ROOT
from .catalog import CONT, DEFENCES, ELEMENTS, catalog, knowledge

QUESTIONS = ROOT / "knowledge" / "questions.json"
MAX_ROUNDS = 3
MAX_QUESTIONS = 7     # per discovery session (the design's budget is ~8; a long questionnaire gets "whatever")
STABLE = 0.34         # a question is asked only if some answer changes at least one of the top 3


def blank_preferences(request: str = "") -> dict:
    return {"request": request, "weights": {d: {"w": 0, "status": "unknown"} for d in CONT},
            "elements": {e: 0 for e in ELEMENTS}, "defence": {d: 0 for d in DEFENCES},
            "weapons": {"like": [], "dislike": []}, "constraints": {"ban_mechanics": [], "only_classes": [],
                                                                    "ban_classes": []},
            "references": [], "rounds": 0, "asked": [], "answers": {}, "confirmed": False, "confirmation": None}


def validate(p: dict) -> list[str]:
    out = []
    for d, x in p.get("weights", {}).items():
        if d not in CONT:
            out.append(f"weights.{d}: unknown dimension (use {', '.join(CONT)})")
        elif not isinstance(x, dict) or not -2 <= float(x.get("w", 0)) <= 2 or \
                x.get("status") not in ("stated", "inferred", "unknown"):
            out.append(f"weights.{d} must be {{w: -2..2, status: stated|inferred|unknown}}")
    for k in p.get("elements", {}):
        if k not in ELEMENTS:
            out.append(f"elements.{k}: unknown element")
    for k in p.get("defence", {}):
        if k not in DEFENCES:
            out.append(f"defence.{k}: unknown defence")
    return out


def load_questions() -> list[dict]:
    return json.loads(QUESTIONS.read_text(encoding="utf-8"))["questions"]


def _filtered(p: dict) -> list[dict]:
    cons = p.get("constraints") or {}
    ban_m = set(cons.get("ban_mechanics") or [])
    only = set(cons.get("only_classes") or [])
    ban_c = set(cons.get("ban_classes") or [])
    dislike = set((p.get("weapons") or {}).get("dislike") or [])
    out = []
    for c in catalog():
        if ban_m & set(c["mechanics"]) or (only and c["class"] not in only) or c["class"] in ban_c:
            continue
        if dislike and set(c["weapons"]) <= dislike:
            continue
        out.append(c)
    return out


def score(c: dict, p: dict) -> tuple[float, dict]:
    """Similarity of a concept to the preferences, with each dimension's contribution."""
    contrib = {}
    for d in CONT:
        w = float(p["weights"].get(d, {}).get("w", 0))
        if w:
            contrib[d] = w * (c["features"][d] - 0.5) * 2
    for e, w in (p.get("elements") or {}).items():
        if w:
            contrib[f"element:{e}"] = w * (c["elements"].get(e, 0) - 0.3)
    for k, w in (p.get("defence") or {}).items():
        if w:
            contrib[f"defence:{k}"] = w * (c["defence"].get(k, 0) - 0.33) * 1.5
    like = set((p.get("weapons") or {}).get("like") or [])
    if like:
        contrib["weapon"] = 1.5 if set(c["weapons"]) & like else -1.0
    contrib["class fit"] = 0.8 * c["class_fit"]   # prefer the class's usual weapon (I)
    return sum(contrib.values()), contrib


def ranking(p: dict, per_ascendancy: bool = True) -> list[tuple[float, dict, dict]]:
    rows = [(s, c, contrib) for c in _filtered(p) for s, contrib in [score(c, p)]]
    rows.sort(key=lambda r: (-r[0], r[1]["id"]))
    if not per_ascendancy:
        return rows
    seen, out = set(), []
    for r in rows:
        if r[1]["ascendancy"] in seen:
            continue
        seen.add(r[1]["ascendancy"])
        out.append(r)
    return out


def _top_ids(p: dict, n: int = 3) -> list[str]:
    return [r[1]["ascendancy"] for r in ranking(p)[:n]]


def _apply_set(p: dict, setting: dict, status: str = "stated") -> None:
    for k, v in setting.items():
        if k.startswith("elements."):
            p["elements"][k.split(".", 1)[1]] = v
        elif k.startswith("defence."):
            p["defence"][k.split(".", 1)[1]] = v
        else:
            p["weights"][k] = {"w": v, "status": status}


def impact(p: dict, question: dict) -> float:
    """How much the top 5 can change depending on the answer (0 = not at all, 1 = entirely)."""
    base = set(_top_ids(p))
    worst = 0.0
    for ch in question["choices"]:
        q = copy.deepcopy(p)
        _apply_set(q, ch["set"])
        worst = max(worst, 1 - len(base & set(_top_ids(q))) / max(1, len(base)))
    return worst


def _dimension_settled(p: dict, q: dict) -> bool:
    d = q["dimension"]
    if q["id"] in p.get("asked", []):
        return True
    if d in CONT:
        return p["weights"].get(d, {}).get("status") == "stated"
    if d == "elements":
        return any(p["elements"].values()) and "element" in p.get("answers", {})
    if d == "defence":
        return any(p["defence"].values()) and "defence" in p.get("answers", {})
    return False


def elicit(p: dict, n: int = 3) -> dict:
    """The questions whose answer would change the ranking most (only uncertain dimensions)."""
    left = MAX_QUESTIONS - len(p.get("asked", []))
    if p.get("rounds", 0) >= MAX_ROUNDS or left <= 0:
        return {"done": True, "reason": "question budget reached; recommend and say what is still open",
                "questions": []}
    n = min(n, left)
    cands = []
    for q in load_questions():
        if _dimension_settled(p, q):
            continue
        cands.append((impact(p, q), q))
    cands.sort(key=lambda x: -x[0])
    chosen = [(i, q) for i, q in cands if i >= STABLE][:n]
    if not chosen:
        return {"done": True, "reason": "the top of the ranking no longer depends on the open questions",
                "questions": []}
    return {"done": False, "questions": [dict(q, impact=round(i, 2)) for i, q in chosen]}


def answer(p: dict, answers: dict[str, str]) -> list[str]:
    """Apply answers {question id: choice key}. Returns what changed."""
    qs = {q["id"]: q for q in load_questions()}
    out = []
    for qid, key in answers.items():
        q = qs.get(qid)
        if not q:
            raise ValueError(f"unknown question {qid}")
        ch = next((c for c in q["choices"] if c["key"] == key), None)
        if not ch:
            raise ValueError(f"question {qid} has no choice {key}")
        _apply_set(p, ch["set"])
        if q["dimension"] in CONT and not ch["set"]:
            p["weights"][q["dimension"]] = {"w": 0, "status": "stated"}   # "no preference" is an answer too
        p.setdefault("asked", []).append(qid)
        p.setdefault("answers", {})[qid] = key
        out.append(f"{qid}: {ch['text']}")
    p["rounds"] = p.get("rounds", 0) + 1
    p["confirmed"] = False   # a new answer needs a new confirmation
    return out


def profile_summary(p: dict) -> dict:
    """What the user said vs what was deduced vs what is open — shown before the confirmation lock."""
    said, deduced, open_ = [], [], []
    for d in CONT:
        x = p["weights"].get(d, {"w": 0, "status": "unknown"})
        txt = f"{d} {'+' if x['w'] > 0 else ''}{x['w']}"
        {"stated": said, "inferred": deduced, "unknown": open_}[x["status"]].append(txt if x["status"] != "unknown" else d)
    for e, w in p["elements"].items():
        if w:
            said.append(f"element {e} {w:+}")
    for k, w in p["defence"].items():
        if w:
            said.append(f"defence {k} {w:+}")
    cons = p.get("constraints") or {}
    hard = [f"no {m}" for m in cons.get("ban_mechanics") or []] + \
        [f"only {', '.join(cons['only_classes'])}" for _ in [0] if cons.get("only_classes")]
    return {"stated": said, "inferred": deduced, "open": open_, "hard_constraints": hard}


def recommend(p: dict, top: int = 5) -> dict:
    if not p.get("confirmed"):
        raise PermissionError("preferences are not confirmed: show the profile summary to the user and run "
                              "'discover <slug> confirm --text \"<their reply>\"' first")
    rows = ranking(p)
    all_rows = ranking(p, per_ascendancy=False)
    out = []
    for s, c, contrib in rows[:top]:
        def label(k):
            w = float(p["weights"].get(k, {}).get("w", 0)) if k in CONT else 1
            return f"little {k}" if w < 0 else k
        pos = sorted(((v, label(k)) for k, v in contrib.items() if v > 0 and k != "class fit"), reverse=True)[:3]
        sacrifice = []
        for d in CONT:
            w = float(p["weights"].get(d, {}).get("w", 0))
            f = c["features"][d]
            if w > 0 and f < 0.35:
                sacrifice.append(f"low {d}")
            elif w < 0 and f > 0.65:
                sacrifice.append(f"high {d}")
        alts = [r[1]["skill_name"] for r in all_rows if r[1]["ascendancy"] == c["ascendancy"]
                and r[1]["id"] != c["id"]][:3]
        curated = c.get("curated") or []
        from ..data import load_snapshot
        from ..gems.rules import unlock_level
        snap = load_snapshot()
        unlock = unlock_level(snap.gems[c["skill"]], snap)
        if unlock >= 30:
            sacrifice.append(f"main skill only from level {unlock} (level with another skill)")
        conf = "F (played)" if any(x["label"] == "F" for x in curated) else \
            "I (curated note)" if curated else "I (data proxies only)"
        out.append({"rank": len(out) + 1, "concept": c["id"], "class": c["class"], "ascendancy": c["ascendancy"],
                    "ascendancy_name": c["ascendancy_name"], "skill": c["skill_name"], "skill_id": c["skill"],
                    "score": round(s, 3), "why": [k for _, k in pos], "sacrifices": sacrifice,
                    "other_skills": alts, "weapons": c["weapons"], "confidence": conf, "unlock_level": unlock,
                    "notes": [x["note"] for x in curated], "features": c["features"]})
    result = {"top": out, "open": profile_summary(p)["open"]}
    if len(out) >= 3 and out[0]["score"] - out[2]["score"] < max(0.25, 0.1 * abs(out[0]["score"])):
        q = discriminating_question(p, [r[1] for r in rows[:3]])
        if q:
            result["discriminating_question"] = q
    return result


def discriminating_question(p: dict, concepts: list[dict]) -> dict | None:
    """The one question about the dimension where the leading concepts differ most."""
    best = None
    for q in load_questions():
        d = q["dimension"]
        if d not in CONT or p["weights"].get(d, {}).get("status") == "stated":
            continue
        vals = [c["features"][d] for c in concepts]
        spread = max(vals) - min(vals)
        if best is None or spread > best[0]:
            best = (spread, q)
    return dict(best[1], spread=round(best[0], 2)) if best and best[0] >= 0.25 else None


def choose(p: dict, concept_id: str) -> dict:
    """Spec skeleton for the chosen concept (S1 continues from here)."""
    c = next((x for x in catalog() if x["id"] == concept_id), None)
    if not c:
        raise ValueError(f"unknown concept {concept_id}")
    tank = float(p["weights"].get("tank", {}).get("w", 0))
    archetype = "tank" if tank >= 1.5 else "dps" if tank <= -1 else "balanced"
    cons = p.get("constraints") or {}
    return {"class": c["class"], "ascendancy": c["ascendancy"],
            "objective": {"archetype": archetype},
            "constraints": {"banned_mechanics": list(cons.get("ban_mechanics") or []), "banned_nodes": [],
                            "required_nodes": [], "allow_keystones": []},
            "horizon": {"mode": "full", "to_level": 96}, "respec": {"policy": "none"},
            "discovery": {"concept": c["id"], "main_skill": c["skill"], "skill_name": c["skill_name"],
                          "weapons": c["weapons"], "request": p.get("request"),
                          "confirmation": p.get("confirmation")}}


__all__ = ["blank_preferences", "validate", "elicit", "answer", "recommend", "choose", "profile_summary",
           "ranking", "knowledge"]


def simulate(case: dict, max_rounds: int = MAX_ROUNDS, per_round: int = 3) -> dict:
    """Run a scripted discovery: initial reading, rounds of questions answered by the case's persona,
    confirmation, recommendation. Used to evaluate the question policy (how many questions, what top 3)."""
    p = blank_preferences(case["request"])
    for d, (w, st) in case.get("initial", {}).items():
        p["weights"][d] = {"w": w, "status": st}
    for e, w in case.get("elements", {}).items():
        p["elements"][e] = w
    p["weapons"]["like"] = list(case.get("weapons_like", []))
    p["constraints"]["ban_mechanics"] = list(case.get("ban", []))
    asked = []
    for _ in range(max_rounds):
        res = elicit(p, per_round)
        if res["done"]:
            break
        ans = {q["id"]: case["persona"].get(q["id"], q["choices"][-1]["key"]) for q in res["questions"]}
        asked += list(ans)
        answer(p, ans)
    p["confirmed"] = True
    p["confirmation"] = {"text": "(simulated)", "summary": profile_summary(p)}
    rec = recommend(p, 5)
    return {"id": case["id"], "request": case["request"], "questions": asked, "n_questions": len(asked),
            "summary": profile_summary(p), "top": rec["top"], "expected": case.get("expected"),
            "discriminating_question": (rec.get("discriminating_question") or {}).get("id")}
