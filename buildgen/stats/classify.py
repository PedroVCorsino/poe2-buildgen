"""Turn passive/mod text into structured modifiers.

Each line becomes zero or more ``Mod`` records::

    {"op": "inc", "stat": "damage", "value": 20, "tags": ["melee"], "cond": [{"weapon": "maces"}],
     "scope": null, "status": "modeled", "line": "...", "rule": "inc"}

``status`` tells how far the line was understood:

* ``modeled``  operation, stat and every condition recognised
* ``partial``  operation and stat recognised, but a condition was only captured as text
* ``flag``     a sentence with no number: a mechanic switch (keystone-like). Recorded with a
               slug so rules can give it meaning later; it has no numeric effect by itself
* ``unknown``  not understood at all

Nothing here judges how *good* a stat is; that is the scoring step's job.
"""
from __future__ import annotations

import functools
import json
import re
from pathlib import Path

VOCAB_PATH = Path(__file__).resolve().parent / "vocab.json"
_PLAIN_RE = re.compile(r"^[A-Za-z][A-Za-z '\-,]*$")
_NUM_RE = re.compile(r"\d")


def slug(text: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")
    return s


class Vocab:
    def __init__(self, data: dict):
        self.data = data
        self.scopes = [(re.compile(s["re"]), s["kind"]) for s in data["scopes"]]
        self.templates = [(t, re.compile(t["re"])) for t in data["templates"]]
        self.subjects = {k.lower(): v for k, v in data["subjects"].items()}
        self.damage_words = data["damage_words"]
        weapons = "|".join(re.escape(w) for w in sorted(data["weapons"], key=len, reverse=True))
        self.conditions = []
        for c in data["conditions"]:
            self.conditions.append((re.compile(c["re"].replace("WEAPONS", weapons), re.IGNORECASE), c))
        self.state_patterns = [(re.compile(sp["re"], re.IGNORECASE), sp["key"]) for sp in data.get("state_patterns", [])]
        self.cond_words = re.compile(r"\b(?:" + "|".join(re.escape(w) for w in data["condition_words"]) + r")\b",
                                     re.IGNORECASE)


@functools.lru_cache(maxsize=None)
def load_vocab(path: str | None = None) -> Vocab:
    return Vocab(json.loads(Path(path or VOCAB_PATH).read_text(encoding="utf-8")))


def _parse_damage(phrase: str, vocab: Vocab) -> dict | None:
    """'Melee Physical Damage with Hits' -> {'stat': 'damage', 'tags': ['melee', 'physical', 'hit']}"""
    m = re.match(r"^(?P<pre>(?:[A-Za-z\-]+ )*?)(?:[Dd]amage)(?P<post>(?: over Time| with Hits| from Hits| with Attacks| with Spells)?)$",
                 phrase)
    if not m:
        return None
    tags = []
    for word in m["pre"].split():
        w = word.lower()
        if w in vocab.damage_words:
            tags.append(vocab.damage_words[w])
        elif w in ("and", "skills", "skill"):
            continue
        else:
            return None
    post = m["post"].strip().lower()
    if post == "over time":
        tags.append("dot")
    elif post in ("with hits", "from hits"):
        tags.append("hit")
    elif post == "with attacks":
        tags.append("attack")
    elif post == "with spells":
        tags.append("spell")
    return {"stat": "damage", "tags": tags}


def _resolve_subject(phrase: str, vocab: Vocab) -> tuple[list[dict], list[dict], bool]:
    """Return (stats, conditions, fully_known). Each stat is {'stat', 'tags'?, 'auto'?}."""
    conds: list[dict] = []
    known_conds = True
    p = phrase.strip().rstrip(".")
    for _ in range(6):
        low = p.lower()
        if low in vocab.subjects:
            v = vocab.subjects[low]
            if isinstance(v, str):
                return [{"stat": v}], conds, known_conds
            if isinstance(v, list):
                return [{"stat": s} for s in v], conds, known_conds
            return [dict(v)], conds, known_conds
        dmg = _parse_damage(p, vocab)
        if dmg:
            return [dmg], conds, known_conds
        stripped = False
        for rx, c in vocab.conditions:
            m = rx.search(p)
            if m and m.start() > 0:
                cond = _make_cond(m, c, vocab)
                if cond is not None:
                    conds.insert(0, cond)
                    if cond.get("generic"):
                        known_conds = known_conds and False
                p = p[:m.start()].strip()
                stripped = True
                break
        if not stripped:
            break
    # Plain noun phrase without condition words: accept as a stat named after itself.
    if p and _PLAIN_RE.match(p) and not vocab.cond_words.search(p) and len(p.split()) <= 7:
        return [{"stat": slug(p), "auto": True}], conds, known_conds
    return [], conds, False


_KNOWN_STATES = {
    "surrounded", "moving", "stationary", "shapeshifted", "dual_wielding", "channelling", "parrying", "leeching",
    "sprinting", "bleeding", "on_full_mana", "in_presence", "you_have_energy_shield", "affected_by_a_herald",
    "your_companion_is_in_your_presence", "you_have_an_ally_in_your_presence", "readied",
}
_KNOWN_TARGETS = {
    "heavy_stunned_enemies", "burning_enemies", "blinded_enemies", "bleeding_enemies", "pinned_enemies",
    "immobilised_enemies", "stunned_enemies", "shocked_enemies", "chilled_enemies", "frozen_enemies",
    "poisoned_enemies", "electrocuted_enemies", "enemies_affected_by_ailments", "enemies_affected_by_elemental_ailments",
    "enemies_with_fully_broken_armour", "rare_or_unique_enemies", "unique_enemies", "marked_enemies",
    "enemies", "you", "allies", "slowed_enemies", "dazed_enemies", "enemies_with_exposure", "cursed_enemies",
    "enemies_in_your_presence",
}


def _normalize_state(text: str, vocab: "Vocab") -> dict | None:
    """Map free condition text to a known category (uptime can be assumed per category)."""
    for rx, key in vocab.state_patterns:
        m = rx.match(text.strip())
        if m:
            g = m.groupdict()
            out = {"kind": key}
            if g.get("x"):
                out["what"] = slug(g["x"])
            if g.get("y"):
                out["pool"] = slug(g["y"])
            if g.get("n"):
                words = {"two": 2, "three": 3, "four": 4, "five": 5, "eight": 8}
                out["n"] = words.get(g["n"].lower(), None) if not g["n"].isdigit() else int(g["n"])
            if text.strip().lower().startswith(("not ", "you haven't")) or " not " in text.lower():
                out["negated"] = True
            return out
    return None


def _make_cond(m: re.Match, c: dict, vocab: "Vocab | None" = None) -> dict | None:
    key = c["key"]
    if key == "noise":
        return None
    if "value" in c:
        return {key: c["value"]}
    x = (m.groupdict().get("x") or m.groupdict().get("w") or "") + (m.groupdict().get("y") or "")
    s = slug(x)
    if key == "weapon":
        return {"weapon": s}
    if key == "recently":
        return {"recently": True}
    cond: dict = {key: s}
    if c.get("hit"):
        cond["hit"] = True
    if key in ("state", "target") and s not in (_KNOWN_STATES if key == "state" else _KNOWN_TARGETS):
        norm = _normalize_state(x, vocab) if vocab else None
        if norm:
            cond = {key: norm}
            if c.get("hit"):
                cond["hit"] = True
        else:
            cond["generic"] = True
    if key in ("event", "per", "source", "tag", "weapon_state"):
        pass  # structurally clear; meaning handled by scoring
    return cond


def classify_line(line: str, vocab: Vocab | None = None) -> list[dict]:
    vocab = vocab or load_vocab()
    text = line.strip()
    if not text:
        return []
    scope = None
    attempts = []
    for rx, kind in vocab.scopes:
        m = rx.match(text)
        if m:
            # "Minions deal 10% increased Damage" -> scope=minions, "10% increased Damage"
            attempts.append(({"kind": kind, "name": slug(m["scope"])}, text[m.end():]))
            break
    attempts.append((None, text))

    best = None
    for scope, body in attempts:
        for t, rx in vocab.templates:
            m = rx.match(body)
            if not m:
                continue
            result = _apply_template(t, m, line, scope, vocab)
            if result[0]["status"] in ("modeled", "partial"):
                return result
            best = best or result
    scope = attempts[0][0]
    if best:
        return best
    if not _NUM_RE.search(text):
        return [{"op": "flag", "stat": "mech_" + slug(text)[:80], "value": None, "tags": [], "cond": [],
                 "scope": scope, "status": "flag", "line": line, "rule": "flag"}]
    return [{"op": None, "stat": None, "value": None, "line": line, "rule": None, "scope": scope, "status": "unknown"}]


def _apply_template(t: dict, m: re.Match, line: str, scope, vocab: Vocab) -> list[dict]:
    g = m.groupdict()
    n = g.get("n") or g.get("n2")
    value = float(n) if n else None
    if value is not None and value.is_integer():
        value = int(value)
    for field, neg_value in (t.get("neg") or {}).items():
        if g.get(field) == neg_value and value is not None:
            value = -value
    op = t["op"]
    conds: list[dict] = []
    known = True
    extra = {}
    stats: list[dict]
    if t.get("stat"):
        stats = [{"stat": t["stat"]}]
    elif op == "extra_as":
        frm = (g.get("from") or "").strip().lower() or "all"
        stats = [{"stat": "extra_as", "tags": [slug(g["to"])]}]
        extra["from"] = slug(frm)
    elif op == "penetration":
        stats = [{"stat": "penetration", "tags": [slug(g["el"]).replace("_resistances", "")]}]
        dmg = _parse_damage(g["subj"], vocab)
        if dmg and dmg["tags"]:
            extra["damage_tags"] = dmg["tags"]
    elif op == "armour_applies":
        subj = g["subj"]
        stats_, conds, known = _resolve_subject(subj, vocab)
        el = (stats_[0].get("tags") if stats_ else None) or []
        stats = [{"stat": "armour_applies", "tags": el}] if stats_ else []
    elif op == "added_damage":
        stats = [{"stat": "added_damage", "tags": [slug(g["el"])] + ([slug(g["subj"]).rstrip("s")] if g.get("subj") else [])}]
        extra["max"] = float(g["n2"])
    elif op in ("regen_pct", "regen_burst", "recoup", "taken_from", "add_to", "recover", "convert", "gain_from", "rage_loss",
                "leech_speed"):
        target = g.get("subj") or g.get("pool") or g.get("what") or ""
        stats = [{"stat": f"{op}_{slug(target)}" if op not in ("rage_loss",) else "rage_loss"}]
        for k in ("what", "src", "to", "pool", "before"):
            if g.get(k) and k != ("subj"):
                extra[k] = slug(g[k])
    else:
        subj = g.get("subj") or ""
        if subj:
            stats, conds, known = _resolve_subject(subj, vocab)
        else:
            stats, conds, known = [{"stat": op}], [], True
        if op == "chance" and not stats and subj:
            # chance lines are often "X on Hit" style sentences; keep the slug as the stat
            base = re.split(r" (?:on|when|if|while|against|with|for) ", subj, maxsplit=1)
            stats = [{"stat": slug(base[0]), "auto": True}]
            if len(base) > 1:
                rest_stats, conds, known = _resolve_subject("x " + subj[len(base[0]):], vocab)
                known = known and bool(conds)
            else:
                known = True
        if g.get("surpassing"):
            extra["surpassing"] = True
        if (g.get("pct") or t.get("pct")) and op == "flat":
            extra["percent"] = True
    tail = g.get("cond")
    if tail and tail.strip():
        _, tail_conds, tail_known = _resolve_subject("x" + tail, vocab)
        conds += tail_conds
        known = known and tail_known and bool(tail_conds)
    if g.get("crit"):
        conds.append({"event": "critical_hit"})
    if g.get("tagx"):
        conds.append({"tag": slug(g["tagx"])})
    if g.get("pre") and g["pre"].strip():
        conds.append({"tag": slug(g["pre"])})
    if not stats:
        return [{"op": op, "stat": None, "value": value, "line": line, "rule": t["id"], "scope": scope,
                 "status": "unknown"}]
    status = "modeled" if known and not any(c.get("generic") for c in conds) else "partial"
    out = []
    for st in stats:
        mod = {"op": op, "stat": st["stat"], "value": value, "tags": st.get("tags", []), "cond": conds,
               "scope": scope, "status": status, "line": line, "rule": t["id"], **extra}
        if st.get("auto"):
            mod["auto"] = True
        out.append(mod)
    return out


def split_lines(stat: str) -> list[str]:
    """Split a stat block into lines, re-joining sentences wrapped onto a lowercase next line."""
    out: list[str] = []
    for raw in stat.split("\n"):
        line = raw.strip()
        if not line:
            continue
        if out and (line[0].islower() or out[-1].endswith((",", "if you've", "if you have", "and"))):
            out[-1] = out[-1] + " " + line
        else:
            out.append(line)
    return out


def classify_node(node: dict, vocab: Vocab | None = None) -> list[dict]:
    mods = []
    for stat in node.get("stats", []):
        for line in split_lines(stat):
            mods.extend(classify_line(line, vocab))
    return mods
