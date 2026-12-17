"""Tree search (stage S4): greedy marginal gain per point + large-neighbourhood local search.

The problem is a budgeted prize-collecting Steiner tree with a non-additive objective, so the
search is heuristic. Determinism: no randomness; ties break by node id.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field

from ..data import Snapshot
from .model import Evaluator, Profile, add_into, banned_by_mechanics, load_model, node_features

MAX_DEPTH = 10


@dataclass
class SearchSpace:
    snap: Snapshot
    start: str
    allowed: set[str]
    adj: dict[str, list[str]]
    feats: dict[str, dict]
    required: list[str] = field(default_factory=list)


def build_space(snap: Snapshot, cls_name: str, prof: Profile, ascendancy_name: str | None = None,
                banned: list[str] | None = None, banned_mechanics: list[str] | None = None,
                allow_keystones: list[str] | None = None, required: list[str] | None = None,
                model: dict | None = None) -> SearchSpace:
    model = model or load_model()
    cls = snap.class_info(cls_name)
    start = cls["start"]
    banned = set(banned or [])
    allow_keystones = set(allow_keystones or [])
    allowed = {start}
    for sid, n in snap.nodes.items():
        kind = n["kind"]
        if n.get("ascendancy") or kind in ("image", "class_start", "ascendancy_start", "jewel"):
            continue
        if kind == "keystone" and sid not in allow_keystones and n["name"] not in allow_keystones:
            continue
        if sid in banned or n["name"] in banned:
            continue
        uc = n.get("unlockConstraint")
        if uc and uc.get("ascendancy") and uc["ascendancy"] != ascendancy_name:
            continue
        if banned_mechanics and banned_by_mechanics(n, banned_mechanics):
            continue
        allowed.add(sid)
    by_id = snap.nodes_by_id
    adj = {sid: sorted(by_id[e]["sid"] for e in snap.nodes[sid]["edges"] if by_id[e]["sid"] in allowed)
           for sid in allowed}
    feats = {sid: node_features(snap.nodes[sid], prof, model) for sid in allowed if sid != start}
    req = [r for r in (required or []) if r in allowed]
    return SearchSpace(snap, start, allowed, adj, feats, req)


def totals_of(space: SearchSpace, nodes) -> dict:
    t: dict = {}
    for sid in nodes:
        if sid != space.start:
            for k, v in space.feats.get(sid, {}).items():
                t[k] = t.get(k, 0.0) + v
    return t


def _bfs_paths(space: SearchSpace, S: set[str], depth: int):
    """Multi-source BFS from S. Returns {node: (dist, parent)} for nodes outside S."""
    parent: dict[str, str | None] = {s: None for s in S}
    dist = {s: 0 for s in S}
    frontier = sorted(S)
    found = {}
    d = 0
    while frontier and d < depth:
        d += 1
        nxt = []
        for u in frontier:
            for v in space.adj[u]:
                if v not in dist:
                    dist[v] = d
                    parent[v] = u
                    found[v] = (d, u)
                    nxt.append(v)
        frontier = nxt
    return found, parent


def _path(v: str, parent: dict, S: set[str]) -> list[str]:
    out = []
    while v not in S:
        out.append(v)
        v = parent[v]
    return out[::-1]


def greedy_fill(space: SearchSpace, ev: Evaluator, S: set[str], budget: int, level: int,
                order: list[str] | None = None) -> set[str]:
    """Add nodes to S (in place) until len(S)-1 == budget. Appends allocation order to ``order``."""
    S = set(S)
    totals = totals_of(space, S)
    used = len(S) - 1
    # required nodes first, cheapest path each
    for r in space.required:
        if r in S:
            continue
        found, parent = _bfs_paths(space, S, budget - used)
        if r not in found:
            continue
        for v in _path(r, parent, S):
            S.add(v)
            totals = add_into(totals, space.feats.get(v, {}))
            used += 1
            if order is not None:
                order.append(v)
    while used < budget:
        remaining = budget - used
        found, parent = _bfs_paths(space, S, min(MAX_DEPTH, remaining))
        if not found:
            break
        base = ev.score(totals, level)
        cum: dict[str, dict] = {}
        best = None
        for v in sorted(found, key=lambda x: (found[x][0], x)):
            d, p = found[v]
            prev = cum.get(p, totals)
            cum[v] = add_into(prev, space.feats.get(v, {}))
            gain = ev.score(cum[v], level) - base
            ratio = gain / d
            key = (ratio, -d)
            if best is None or key > best[0]:
                best = (key, v)
        v = best[1]
        for x in _path(v, parent, S):
            S.add(x)
            totals = add_into(totals, space.feats.get(x, {}))
            used += 1
            if order is not None:
                order.append(x)
    return S


def _leaves(space: SearchSpace, S: set[str]) -> list[str]:
    out = []
    for v in S:
        if v == space.start or v in space.required:
            continue
        if sum(1 for u in space.adj[v] if u in S) == 1:
            out.append(v)
    return sorted(out)


def local_search(space: SearchSpace, ev: Evaluator, S: set[str], budget: int, level: int,
                 time_limit: float = 20.0) -> set[str]:
    t0 = time.time()
    best_score = ev.score(totals_of(space, S), level)
    improved = True
    while improved and time.time() - t0 < time_limit:
        improved = False
        for k in (1, 2, 3, 5, 8):
            base_tot = totals_of(space, S)
            losses = sorted(((best_score - ev.score(add_into(base_tot, space.feats.get(l, {}), -1), level), l)
                             for l in _leaves(space, S)))
            for _, first in losses[:6]:
                T = set(S)
                T.discard(first)
                for _ in range(k - 1):
                    tt = totals_of(space, T)
                    cur = ev.score(tt, level)
                    cand = sorted((cur - ev.score(add_into(tt, space.feats.get(l, {}), -1), level), l)
                                  for l in _leaves(space, T))
                    if not cand:
                        break
                    T.discard(cand[0][1])
                T = greedy_fill(space, ev, T, budget, level)
                sc = ev.score(totals_of(space, T), level)
                if sc > best_score + 1e-9:
                    S, best_score, improved = T, sc, True
                    break
                if time.time() - t0 > time_limit:
                    break
            if improved or time.time() - t0 > time_limit:
                break
    return S


def optimize(space: SearchSpace, ev: Evaluator, budget: int, level: int, time_limit: float = 20.0) -> set[str]:
    S = greedy_fill(space, ev, {space.start}, budget, level)
    return local_search(space, ev, S, budget, level, time_limit)


def is_connected(space: SearchSpace, S: set[str]) -> bool:
    seen = {space.start}
    stack = [space.start]
    while stack:
        u = stack.pop()
        for v in space.adj[u]:
            if v in S and v not in seen:
                seen.add(v)
                stack.append(v)
    return seen == S
