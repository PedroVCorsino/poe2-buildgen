"""Shared helpers for the iteration files: resolving names to ids, dates, stage names."""
from __future__ import annotations

import datetime as _dt

from ..data import Snapshot

# Pipeline stages an iteration can invalidate, in pipeline order (earliest first).
STAGE_ORDER = ["S2", "S4", "S7", "S9"]
STAGE_TEXT = {
    "S2": "skills/supports changed: check gems",
    "S4": "the passive tree must be re-optimized",
    "S7": "render and validate",
    "S9": "guide text must be updated",
}


def today() -> str:
    return _dt.date.today().isoformat()


def earliest(stages) -> str | None:
    st = [s for s in STAGE_ORDER if s in set(stages)]
    return st[0] if st else None


def resolve_node(snap: Snapshot, text: str) -> str:
    """Passive id (stringId) from an id or a unique notable/keystone name."""
    if text in snap.nodes:
        return text
    low = text.strip().lower()
    hits = [sid for sid, n in snap.nodes.items() if (n.get("name") or "").lower() == low
            and not n.get("ascendancy") and n["kind"] in ("notable", "keystone")]
    if len(hits) == 1:
        return hits[0]
    hits_any = [sid for sid, n in snap.nodes.items() if (n.get("name") or "").lower() == low]
    if len(hits_any) == 1:
        return hits_any[0]
    if hits or hits_any:
        raise ValueError(f"'{text}' matches several passives ({', '.join(sorted(hits or hits_any)[:6])}…); "
                         f"use the id (python -m buildgen lookup \"{text}\")")
    raise ValueError(f"no passive named '{text}' (python -m buildgen lookup \"{text}\")")


def resolve_gem(snap: Snapshot, text: str, support: bool | None = None) -> str:
    """Gem id (gameId) from an id or a display name."""
    if text in snap.gems:
        return text
    low = text.strip().lower()
    hits = [g["gameId"] for g in snap.gems.values() if (g.get("name") or "").lower() == low
            and (support is None or bool(g.get("support")) == support)]
    if not hits:
        raise ValueError(f"no gem named '{text}' (python -m buildgen lookup \"{text}\")")
    return sorted(hits)[0]
