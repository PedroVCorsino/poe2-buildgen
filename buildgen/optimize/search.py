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
    # Additive per-node score terms. Stability (stay close to a prior tree P): bonus[v] = +mu for the nodes
    # of P the change did not touch, so dropping one costs mu (the budget is fixed, so every added node
    # means a dropped one). Respec eras use the same mechanism with a penalty for nodes refunded later.
    bonus: dict = field(default_factory=dict)
    default_bonus: float = 0.0

    def b(self, v: str) -> float:
        if v == self.start:
            return 0.0
        return self.bonus.get(v, self.default_bonus)

    def bonus_of(self, nodes) -> float:
        if not self.bonus and not self.default_bonus:
            return 0.0
        return sum(self.b(v) for v in nodes)


def with_stability(space: "SearchSpace", prior, mu: float, affected=()) -> "SearchSpace":
    """Copy of the space that pays ``mu`` for every node of ``prior`` it drops, except the ``affected`` ones
    (nodes whose value the latest change touched: those are free to go). The budget is fixed, so this is
    -mu per swap of an unaffected node, and 0 for replacing what the feedback made worse."""
    import dataclasses
    if not mu:
        return dataclasses.replace(space, bonus={}, default_bonus=0.0)
    affected = set(affected)
    return dataclasses.replace(space, bonus={v: mu for v in prior if v in space.allowed and v not in affected},
                               default_bonus=0.0)


def with_refund_penalty(space: "SearchSpace", keep, lam: float) -> "SearchSpace":
    """Copy of the space where each node outside ``keep`` costs lam (it will be refunded later)."""
    import dataclasses
    return dataclasses.replace(space, bonus={v: 0.0 for v in keep if v in space.allowed}, default_bonus=-lam)


def _excluded_reason(n: dict, sid: str, ascendancy_name: str | None, banned: set, banned_mechanics,
                     allow_keystones: set) -> str | None:
    """Why a passive is outside the search space, or None if it is inside."""
    kind = n["kind"]
    if n.get("ascendancy") or kind == "ascendancy_start":
        return "it is an ascendancy passive (use: python -m buildgen ascendancy <slug> --set ...)"
    if kind in ("image", "class_start", "jewel"):
        return f"'{kind}' nodes are not allocated by the optimizer"
    if kind == "keystone" and sid not in allow_keystones and n["name"] not in allow_keystones:
        return "it is a keystone not listed in constraints.allow_keystones"
    if sid in banned or n["name"] in banned:
        return "it is in banned_nodes (spec or a ban lock)"
    uc = n.get("unlockConstraint")
    if uc and uc.get("ascendancy") and uc["ascendancy"] != ascendancy_name:
        return f"it needs the ascendancy {uc['ascendancy']}"
    if banned_mechanics and banned_by_mechanics(n, banned_mechanics):
        return "a banned mechanic (constraints.banned_mechanics) removes it"
    return None


def resolve_required(snap: Snapshot, required) -> list[str]:
    """Required passives as ids: each entry may be an id (stringId) or a passive name. Raises ValueError,
    naming every entry that cannot be resolved, instead of dropping it."""
    from ..iterate.common import resolve_node
    out, errors = [], []
    for r in required or []:
        try:
            sid = resolve_node(snap, str(r))
        except ValueError as e:
            errors.append(str(e))
            continue
        if sid not in out:
            out.append(sid)
    if errors:
        raise ValueError("required_nodes: " + "; ".join(errors))
    return out


def build_space(snap: Snapshot, cls_name: str, prof: Profile, ascendancy_name: str | None = None,
                banned: list[str] | None = None, banned_mechanics: list[str] | None = None,
                allow_keystones: list[str] | None = None, required: list[str] | None = None,
                model: dict | None = None) -> SearchSpace:
    """Search space for one class. ``required`` entries may be ids or names; an entry that cannot be resolved,
    or that the constraints keep out of the space, raises ValueError (it is never dropped silently)."""
    model = model or load_model()
    cls = snap.class_info(cls_name)
    start = cls["start"]
    banned = set(banned or [])
    allow_keystones = set(allow_keystones or [])
    req = resolve_required(snap, required)
    allowed = {start}
    reasons: dict[str, str] = {}
    for sid, n in snap.nodes.items():
        why = _excluded_reason(n, sid, ascendancy_name, banned, banned_mechanics, allow_keystones)
        if why is None:
            allowed.add(sid)
        else:
            reasons[sid] = why
    outside = [r for r in req if r not in allowed]
    if outside:
        raise ValueError("required passives outside the search space: " + "; ".join(
            f"{snap.nodes[r]['name']} ({r}): {reasons.get(r, 'not allocatable')}" for r in outside))
    by_id = snap.nodes_by_id
    adj = {sid: sorted(by_id[e]["sid"] for e in snap.nodes[sid]["edges"] if by_id[e]["sid"] in allowed)
           for sid in allowed}
    feats = {sid: node_features(snap.nodes[sid], prof, model) for sid in allowed if sid != start}
    return SearchSpace(snap, start, allowed, adj, feats, [r for r in req if r != start])


def missing_required(space: SearchSpace, S) -> list[str]:
    """Required passives that are not in the node set S."""
    S = set(S)
    return [r for r in space.required if r not in S]


def check_required(space: SearchSpace, S, budget: int) -> None:
    """Raise ValueError if the final tree lost a required passive (not reachable, or not enough points)."""
    miss = missing_required(space, S)
    if not miss and len(set(S)) - 1 > budget:
        raise ValueError(f"the required passives need more than the {budget} points available; "
                         "raise horizon.to_level, or remove some required nodes")
    if miss:
        names = ", ".join(f"{space.snap.nodes[r]['name']} ({r})" for r in miss)
        raise ValueError(f"required passives did not fit in the tree ({budget} points): {names}. "
                         "They are unreachable from the class start or need more points than the budget; "
                         "raise horizon.to_level, or remove other required nodes")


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


def add_required(space: SearchSpace, S: set[str], max_points: int | None = None) -> list[str]:
    """Add (in place) the cheapest path to each required passive not in S, in the required order, using at most
    ``max_points`` points in total (None = no limit). Returns the added nodes in allocation order; a required
    passive that does not fit is left out (``check_required`` reports it)."""
    added: list[str] = []
    for r in space.required:
        if r in S:
            continue
        left = len(space.allowed) if max_points is None else max_points - len(added)
        if left <= 0:
            continue
        found, parent = _bfs_paths(space, S, left)
        if r not in found:
            continue
        for v in _path(r, parent, S):
            S.add(v)
            added.append(v)
    return added


def greedy_fill(space: SearchSpace, ev: Evaluator, S: set[str], budget: int, level: int,
                order: list[str] | None = None) -> set[str]:
    """Add nodes to S (in place) until len(S)-1 == budget. Appends allocation order to ``order``."""
    S = set(S)
    totals = totals_of(space, S)
    used = len(S) - 1
    # required nodes first, cheapest path each
    for v in add_required(space, S, budget - used):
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
        cumb: dict[str, float] = {}
        best = None
        for v in sorted(found, key=lambda x: (found[x][0], x)):
            d, p = found[v]
            prev = cum.get(p, totals)
            cum[v] = add_into(prev, space.feats.get(v, {}))
            cumb[v] = cumb.get(p, 0.0) + space.b(v)
            gain = ev.score(cum[v], level) - base + cumb[v]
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


def set_score(space: SearchSpace, ev: Evaluator, S, level: int) -> float:
    """Model score of a node set plus the space's per-node terms (stability / refund penalty)."""
    return ev.score(totals_of(space, S), level) + space.bonus_of(S)


def local_search(space: SearchSpace, ev: Evaluator, S: set[str], budget: int, level: int,
                 time_limit: float = 20.0) -> set[str]:
    t0 = time.time()
    best_score = set_score(space, ev, S, level)
    improved = True
    while improved and time.time() - t0 < time_limit:
        improved = False
        for k in (1, 2, 3, 5, 8):
            base_tot = totals_of(space, S)
            base_b = space.bonus_of(S)
            losses = sorted(((best_score - ev.score(add_into(base_tot, space.feats.get(l, {}), -1), level)
                              - base_b + space.b(l), l) for l in _leaves(space, S)))
            for _, first in losses[:6]:
                T = set(S)
                T.discard(first)
                for _ in range(k - 1):
                    tt = totals_of(space, T)
                    tb = space.bonus_of(T)
                    cur = ev.score(tt, level) + tb
                    cand = sorted((cur - ev.score(add_into(tt, space.feats.get(l, {}), -1), level) - tb + space.b(l), l)
                                  for l in _leaves(space, T))
                    if not cand:
                        break
                    T.discard(cand[0][1])
                T = greedy_fill(space, ev, T, budget, level)
                sc = set_score(space, ev, T, level)
                if sc > best_score + 1e-9:
                    S, best_score, improved = T, sc, True
                    break
                if time.time() - t0 > time_limit:
                    break
            if improved or time.time() - t0 > time_limit:
                break
    return S


def trim_to_budget(space: SearchSpace, ev: Evaluator, S: set[str], budget: int, level: int) -> set[str]:
    """Remove the least valuable leaves until len(S) - 1 <= budget (required nodes stay)."""
    S = set(S)
    while len(S) - 1 > budget:
        tt = totals_of(space, S)
        leaves = _leaves(space, S)
        if not leaves:
            break
        cur = ev.score(tt, level)
        worst = min(leaves, key=lambda l: (cur - ev.score(add_into(tt, space.feats.get(l, {}), -1), level)
                                           + space.b(l), l))
        S.discard(worst)
    return S


def connected_part(space: SearchSpace, S) -> set[str]:
    """The nodes of S reachable from the class start through S (inside the allowed space)."""
    seen = {space.start}
    stack = [space.start]
    S = set(S)
    while stack:
        u = stack.pop()
        for v in space.adj.get(u, []):
            if v in S and v not in seen:
                seen.add(v)
                stack.append(v)
    return seen


def optimize(space: SearchSpace, ev: Evaluator, budget: int, level: int, time_limit: float = 20.0,
             warm_start=None) -> set[str]:
    """Greedy + local search. ``warm_start``: start from this node set (e.g. the previous version's tree),
    keeping its connected part inside the allowed space, trimmed or filled to the budget."""
    if warm_start:
        S = connected_part(space, warm_start)
        # a warm start may already use the whole budget: make room for required passives it lacks by
        # adding them first and trimming other leaves (required passives are never trimmed)
        add_required(space, S)
        S = trim_to_budget(space, ev, S, budget, level)
        S = greedy_fill(space, ev, S, budget, level)
    else:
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
