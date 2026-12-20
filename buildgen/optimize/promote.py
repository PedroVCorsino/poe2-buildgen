"""Promote a passive (and the shortest path to it) so it is allocated by a chosen level.

Keystones and mechanic notables (lines with status ``flag``/``unknown``: Avatar of Fire, Giant's Blood,
Hollow Palm Technique, Kaom's Roar…) have no numeric value in the model, so the sequencer puts them at the end
of the leveling order. ``promote_order`` moves such a node, plus the nodes needed to reach it, so it lands at or
before the last point available at the requested level. Everything else keeps its relative order.

Used by the ``promote`` command (edits the current tree in a new version) and by ``plan_tree`` for the spec
field ``constraints.promote`` (kept on every regeneration).
"""
from __future__ import annotations

import heapq
from dataclasses import dataclass, field

from .model import level_for_point, load_model, phase_key, points_at_level


@dataclass
class Promotion:
    target: str
    level: int                      # requested level
    path: list[str]                 # nodes placed together, ending with target
    added: list[str]                # path nodes that were not in the tree
    dropped: list[str]              # nodes removed from the end to keep the point count
    position: int                   # 1-based point of the target in the new order
    landed: int                     # level at which the target is now allocated
    moved: bool = True              # False when the target was already early enough
    index: int = 0                  # 0-based index where the path was inserted


@dataclass
class PromoteResult:
    order: list[str]
    promotions: list[Promotion] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def first_changed(self) -> int:
        """0-based index of the first position whose node changed (len(order) if none)."""
        moved = [p.index for p in self.promotions if p.moved]
        return min(moved) if moved else len(self.order)


def graph(snap, start: str, ascendancy_name: str | None = None, banned=(), extra=()) -> dict[str, list[str]]:
    """Adjacency of the nodes a path may use: regular tree nodes (no other class start, ascendancy, jewel or
    keystone — a keystone is only a destination), minus ``banned``; ``extra`` nodes are always allowed."""
    banned = set(banned or ())
    extra = set(extra or ())
    ok = {start} | extra
    for sid, n in snap.nodes.items():
        if sid in extra:
            continue
        if n.get("ascendancy") or n["kind"] in ("image", "class_start", "ascendancy_start", "jewel", "keystone"):
            continue
        if sid in banned or n.get("name") in banned:
            continue
        uc = n.get("unlockConstraint")
        if uc and uc.get("ascendancy") and uc["ascendancy"] != ascendancy_name:
            continue
        ok.add(sid)
    by_id = snap.nodes_by_id
    return {sid: sorted(by_id[e]["sid"] for e in snap.nodes[sid]["edges"] if e in by_id and by_id[e]["sid"] in ok)
            for sid in ok}


def shortest_path(adj: dict, sources: set[str], target: str, in_tree: set[str]) -> list[str] | None:
    """Fewest nodes from ``sources`` to ``target`` (sources excluded); ties prefer nodes already in the tree."""
    if target in sources:
        return []
    dist = {s: (0, 0) for s in sources}
    parent: dict[str, str | None] = {s: None for s in sources}
    heap = [((0, 0), s) for s in sorted(sources)]
    while heap:
        d, u = heapq.heappop(heap)
        if d > dist.get(u, (1 << 30, 0)):
            continue
        if u == target:
            break
        for v in adj.get(u, ()):
            nd = (d[0] + 1, d[1] + (v not in in_tree))
            if nd < dist.get(v, (1 << 30, 0)):
                dist[v] = nd
                parent[v] = u
                heapq.heappush(heap, (nd, v))
    if target not in dist:
        return None
    out = []
    v = target
    while v not in sources:
        out.append(v)
        v = parent[v]
    return out[::-1]


def _connected_after_removal(adj: dict, start: str, order: list[str], i: int) -> bool:
    """True if every node after index i still touches the start or an earlier node once order[i] is removed."""
    seen = {start} | set(order[:i])
    for v in order[i + 1:]:
        if not any(u in seen for u in adj.get(v, ())):
            return False
        seen.add(v)
    return True


def promote_one(adj: dict, start: str, order: list[str], target: str, level: int, floor: int = 0,
                protected=(), budget: int | None = None, model: dict | None = None) -> tuple[list[str], Promotion]:
    """Place ``target`` (with its shortest path) at or before the last point of ``level``.

    ``floor``: the first ``floor`` nodes stay where they are (allocated by the character, or earlier promotions).
    ``budget``: maximum number of nodes (default: the current count); extra nodes are dropped from the end, never
    ``protected`` ones nor the new path."""
    model = model or load_model()
    if target not in adj:
        raise ValueError(f"{target} cannot be allocated (banned, another ascendancy's, or not a tree passive)")
    by_level = points_at_level(level, model)
    budget = len(order) if budget is None else budget
    if target in order and order.index(target) + 1 <= by_level:
        p = order.index(target) + 1
        return list(order), Promotion(target, level, [], [], [], p, level_for_point(p, model), moved=False,
                                      index=len(order))
    in_tree = set(order)
    local = adj
    choice = None
    for j in range(min(by_level - 1, len(order)), floor - 1, -1):
        sources = {start} | set(order[:j])
        path = shortest_path(local, sources, target, in_tree)
        if path is None:
            continue
        if j + len(path) <= by_level:
            choice = (j, path)
            break
    if choice is None:
        earliest = None
        sources = {start} | set(order[:floor])
        path = shortest_path(local, sources, target, in_tree)
        if path is not None:
            earliest = level_for_point(floor + len(path), model)
        raise ValueError(
            f"cannot allocate {target} by level {level}"
            + (f": {floor} point(s) are fixed and the path needs {len(path)}; earliest is level {earliest}"
               if earliest else ": no path from the tree to it (banned nodes in the way?)"))
    j, path = choice
    rest = [x for x in order[j:] if x not in set(path)]
    new = order[:j] + path + rest
    keep = set(protected) | set(path) | set(new[:j])
    dropped = []
    while len(new) > budget:
        for i in range(len(new) - 1, j + len(path) - 1, -1):
            if new[i] not in keep and _connected_after_removal(adj, start, new, i):
                dropped.append(new.pop(i))
                break
        else:
            raise ValueError(f"promoting {target} needs {len(new) - budget} more point(s) and no node at the end "
                             f"of the tree can be removed without disconnecting another")
    added = [x for x in path if x not in in_tree]
    p = new.index(target) + 1
    return new, Promotion(target, level, path, added, dropped, p, level_for_point(p, model), index=j)


def promote_order(adj: dict, start: str, order: list[str], targets: list[tuple[str, int]], locked: int = 0,
                  protected=(), budget: int | None = None, model: dict | None = None) -> PromoteResult:
    """Apply several promotions, lowest level first. Earlier promotions are not pushed back by later ones when
    possible; any target that ends past its level is reported in ``warnings``."""
    model = model or load_model()
    res = PromoteResult(list(order))
    done: list[Promotion] = []
    for target, level in sorted(targets, key=lambda t: (t[1], t[0])):
        floor = max([locked] + [p.index + len(p.path) for p in done if p.moved])
        floor = min(floor, len(res.order))
        prot = set(protected) | {x for p in done for x in p.path} | {p.target for p in done}
        try:
            res.order, pr = promote_one(adj, start, res.order, target, level, floor, prot, budget, model)
        except ValueError:
            if floor == locked:
                raise
            res.order, pr = promote_one(adj, start, res.order, target, level, locked, prot, budget, model)
        done.append(pr)
    for pr in done:
        p = res.order.index(pr.target) + 1
        pr.position, pr.landed = p, level_for_point(p, model)
        if p > points_at_level(pr.level, model):
            res.warnings.append(f"{pr.target} was pushed to level {pr.landed} by a later promotion (asked {pr.level})")
    res.promotions = done
    return res


def apply_order_to_ir(ir: dict, order: list[str], first_changed: int, snap, lang: str,
                      attrs: dict[str, str] | None = None, model: dict | None = None) -> dict:
    """Rewrite ``ir.tree.nodes`` for a new order. Entries before ``first_changed`` are untouched; later ones
    keep their note and attribute choice but get the level/phase of their new point. New nodes get a generated
    note (notables/keystones) and the attribute choice from ``attrs``."""
    from ..buildfile.locale import Locale
    model = model or load_model()
    loc = Locale(lang)
    old = {n["sid"]: n for n in ir["tree"].get("nodes", [])}
    nodes = []
    for k, sid in enumerate(order, start=1):
        if k <= first_changed and sid in old and old[sid].get("order") == k:
            nodes.append(old[sid])
            continue
        level = level_for_point(k, model)
        if sid in old:
            entry = {key: v for key, v in old[sid].items() if key not in ("text_raw", "interval_raw", "fp")}
        else:
            node = snap.nodes[sid]
            entry = {"sid": sid, "weapon_set": 0}
            if node["kind"] in ("notable", "keystone"):
                entry["note"] = f"{node['name']}: " + "; ".join(s.replace("\n", "; ") for s in node["stats"])
        entry.update({"order": k, "level": level, "phase": loc.t(phase_key(level, model))})
        if snap.nodes[sid].get("attributeOptions") and not entry.get("attr"):
            entry["attr"] = (attrs or {}).get(sid, "Strength")
        nodes.append(entry)
    ir["tree"]["nodes"] = nodes
    return ir
