"""Leveling order, attribute choices and phases for a chosen tree (stage S5), and the
end-to-end ``plan_tree`` used by the CLI (S4 + S5 for horizons ``endgame`` and ``full``,
respec policy ``none``).
"""
from __future__ import annotations

from dataclasses import dataclass

from ..buildfile.locale import Locale
from .model import (ARCHETYPE_ALPHA, Evaluator, Profile, add_into, level_for_point, level_for_weapon_set_point,
                    load_model, phase_key, points_at_level, weapon_set_points_at_level)
from .search import (SearchSpace, _bfs_paths, _path, build_space, check_required, greedy_fill, optimize, totals_of,
                     with_stability)

# Stability presets (mu per changed node, in units of the model score; see docs/iteration.md).
STABILITY = {"none": 0.0, "low": 0.001, "medium": 0.006, "high": 0.02}

CHECKPOINT_LEVELS = (12, 22, 33, 44, 55, 65, 80)
ATTRIBUTE_LOOKAHEAD = 5


def sequence(space: SearchSpace, ev: Evaluator, S: set[str], alpha_leveling: float | None = None) -> list[str]:
    """Order the nodes of S for leveling: at each step take the path (inside S) with the best
    score gain per point, scoring at the level where those points become available."""
    A = {space.start}
    order: list[str] = []
    totals: dict = {}
    sub_adj = {u: [v for v in space.adj[u] if v in S] for u in S}
    sub = SearchSpace(space.snap, space.start, S, sub_adj, space.feats, [])
    while len(A) < len(S):
        level = level_for_point(len(order) + 1)
        found, parent = _bfs_paths(sub, A, 10)
        base = ev.score(totals, level, alpha_leveling)
        # Attribute requirements coming up soon take priority over raw score.
        lookahead = min(100, level + ATTRIBUTE_LOOKAHEAD)
        short = ev.attribute_deficit(totals, lookahead) > 0
        cum: dict[str, dict] = {}
        best = None
        for v in sorted(found, key=lambda x: (found[x][0], x)):
            d, p = found[v]
            cum[v] = add_into(cum.get(p, totals), space.feats.get(v, {}))
            gain = ev.score(cum[v], level, alpha_leveling) - base
            fixes = short and ev.attribute_deficit(cum[v], lookahead) < ev.attribute_deficit(totals, lookahead)
            key = (fixes, gain / d, -d)
            if best is None or key > best[0]:
                best = (key, v)
        if best is None:
            raise RuntimeError("tree is not connected; cannot sequence")
        for x in _path(best[1], parent, A):
            A.add(x)
            order.append(x)
            totals = add_into(totals, space.feats.get(x, {}))
    return order


def affected_nodes(snap, old_spec: dict, new_spec: dict, nodes) -> set[str]:
    """Nodes whose modelled features differ between two specs (what a feedback/spec change touched).
    An objective change (alpha/archetype) or a class change touches every node."""
    from .model import node_features
    o_obj, n_obj = old_spec.get("objective") or {}, new_spec.get("objective") or {}
    if (o_obj.get("alpha"), o_obj.get("archetype")) != (n_obj.get("alpha"), n_obj.get("archetype")) or \
            old_spec.get("class") != new_spec.get("class"):
        return set(nodes)
    model = load_model()
    po, pn = Profile.from_dict(old_spec.get("profile") or {}), Profile.from_dict(new_spec.get("profile") or {})
    out = set()
    for sid in nodes:
        n = snap.nodes.get(sid)
        if n and node_features(n, po, model) != node_features(n, pn, model):
            out.add(sid)
    return out


def _best_path(space: SearchSpace, ev: Evaluator, A: set[str], totals: dict, through: set[str], level: int,
               alpha: float | None = None):
    """Best path from A through ``through`` nodes only, by score gain per point at ``level``."""
    adj = {u: [v for v in space.adj[u] if v in through or v in A] for u in A | through}
    sub = SearchSpace(space.snap, space.start, A | through, adj, space.feats, [])
    found, parent = _bfs_paths(sub, A, 10)
    found = {v: x for v, x in found.items() if v in through}
    if not found:
        return None
    base = ev.score(totals, level, alpha)
    cum: dict[str, dict] = {}
    best = None
    for v in sorted(found, key=lambda x: (found[x][0], x)):
        d, p = found[v]
        cum[v] = add_into(cum.get(p, totals), space.feats.get(v, {}))
        key = ((ev.score(cum[v], level, alpha) - base) / d, -d)
        if best is None or key > best[0]:
            best = (key, v)
    return _path(best[1], parent, A)


def sequence_stable(space: SearchSpace, ev: Evaluator, S: set[str], prior_order: list[str],
                    prefix: list[str] | None = None, alpha_leveling: float | None = None) -> list[str]:
    """Order S changing the previous allocation order as little as possible.

    The locked prefix comes first, unchanged. Then the previous order is replayed: kept nodes keep their
    relative order (delayed only while not yet connected), and each removed node's slot is given to the best
    path of new nodes reachable at that point. Whatever is left goes last, best gain per point first.
    """
    S = set(S)
    A = {space.start}
    order: list[str] = []
    totals: dict = {}

    def place(v: str) -> None:
        nonlocal totals
        A.add(v)
        order.append(v)
        totals = add_into(totals, space.feats.get(v, {}))

    for v in prefix or []:
        if v in S and v not in A:
            place(v)
    prior_set = set(prior_order)
    new_nodes = {v for v in S if v not in prior_set and v not in A}
    pending: list[str] = []

    def connected(v: str) -> bool:
        return any(u in A for u in space.adj[v])

    def flush() -> None:
        progress = True
        while progress:
            progress = False
            for v in list(pending):
                if connected(v):
                    pending.remove(v)
                    place(v)
                    progress = True

    def place_new() -> int:
        path = _best_path(space, ev, A, totals, new_nodes - A, level_for_point(len(order) + 1), alpha_leveling)
        if not path:
            return 0
        for x in path:
            place(x)
        return len(path)

    debt = 0   # slots of removed nodes not yet given to new nodes (new nodes go in as soon as they connect)

    def pay() -> None:
        nonlocal debt
        while debt > 0:
            n = place_new()
            if not n:
                break
            debt -= n
            flush()

    for v in prior_order:
        if v in A:
            continue
        if v in S:
            if connected(v):
                place(v)
                flush()
                pay()
            else:
                pending.append(v)
        else:
            debt += 1
            pay()
    while len(A) < len(S):
        flush()
        if len(A) >= len(S):
            break
        if not place_new():
            path = _best_path(space, ev, A, totals, S - A, level_for_point(len(order) + 1), alpha_leveling)
            if not path:
                raise RuntimeError("tree is not connected; cannot sequence")
            for x in path:
                place(x)
            for x in path:
                if x in pending:
                    pending.remove(x)
    return order


def choose_attributes(space: SearchSpace, ev: Evaluator, order: list[str], window: int = 12,
                      fixed: dict[str, str] | None = None, preferred: dict[str, str] | None = None) -> dict[str, str]:
    """Pick Strength/Dexterity/Intelligence for every attribute node.

    Each attribute node goes to the attribute whose *earliest* future shortfall comes first, counting
    the fixed +Str/+Dex/+Int nodes that will be taken before that level. Spare points go to the
    ``preferred`` choice for that node (the previous version's, for stability), else ``primary_attribute``.
    ``fixed`` choices (already allocated in game) are kept as they are."""
    fixed = fixed or {}
    preferred = preferred or {}
    rev = {"Strength": "str", "Dexterity": "dex", "Intelligence": "int"}
    names = {"str": "Strength", "dex": "Dexterity", "int": "Intelligence"}
    attrs = ("str", "dex", "int")
    levels = [level_for_point(k) for k in range(1, len(order) + 1)]
    fixed_cum = []  # cumulative fixed attribute gains after each position
    run = dict(ev.base_attr)
    for sid in order:
        f = space.feats.get(sid, {})
        for a in attrs:
            run[a] += f.get(a, 0)
        fixed_cum.append(dict(run))
    chosen = {a: 0 for a in attrs}
    choices: dict[str, str] = {}
    check_levels = sorted({lv for pts in ev.prof.requirements.values() for lv, _ in pts} | {100})

    def fixed_at(level: int) -> dict:
        idx = max((i for i, lv in enumerate(levels) if lv <= level), default=-1)
        return fixed_cum[idx] if idx >= 0 else dict(ev.base_attr)

    for k, sid in enumerate(order):
        if not space.snap.nodes[sid].get("attributeOptions"):
            continue
        if sid in fixed and fixed[sid] in rev:
            choices[sid] = fixed[sid]
            chosen[rev[fixed[sid]]] += 5
            continue
        lvl_now = levels[k]
        best = rev.get(preferred.get(sid, ""), ev.prof.primary_attribute)
        best_key = None
        for a in attrs:
            first = None
            for lv in [lvl_now] + [c for c in check_levels if c > lvl_now]:
                have = fixed_at(lv)[a] + chosen[a]
                if have < ev.requirement(a, lv):
                    first = (lv, -(ev.requirement(a, lv) - have))
                    break
            if first and (best_key is None or first < best_key):
                best, best_key = a, first
        choices[sid] = names[best]
        chosen[best] += 5
    return choices


def attribute_report(space: SearchSpace, ev: Evaluator, order: list[str], choices: dict[str, str]) -> list[dict]:
    """Requirement vs available attributes at each checkpoint level."""
    rev = {"Strength": "str", "Dexterity": "dex", "Intelligence": "int"}
    rows = []
    for level in CHECKPOINT_LEVELS + (100,):
        n = points_at_level(level)
        have = dict(ev.base_attr)
        for sid in order[:n]:
            f = space.feats.get(sid, {})
            for a in have:
                have[a] += f.get(a, 0)
            if sid in choices:
                have[rev[choices[sid]]] += 5
        rows.append({"level": level, **{a: {"have": have[a], "need": ev.requirement(a, level)} for a in have}})
    return rows


@dataclass
class TreePlan:
    nodes: list[str]
    order: list[str]
    attrs: dict[str, str]
    alpha: float
    damage: float
    survival: float
    score: float
    candidates: list[dict]
    attribute_rows: list[dict]
    weapon_sets: dict = None   # {set: [sid, ...]} extra nodes bought with weapon set points
    mu: float = 0.0            # stability weight used
    locked: int = 0            # nodes kept as already allocated (character prefix)


def plan_tree(snap, spec: dict, budget: int | None = None, alpha: float | None = None,
              time_limit: float = 20.0, locked_prefix: list[str] | None = None,
              prior: dict | None = None, mu: float | None = None, locked_attrs: dict | None = None,
              extra_required: list[str] | None = None, extra_banned: list[str] | None = None,
              affected: set | None = None) -> TreePlan:
    """S4 + S5. With ``prior`` ({"order": [...], "attrs": {...}} of the current version) the search starts from
    that tree and pays ``mu`` for each of its nodes it drops, except the ``affected`` ones (whose value the
    change touched); ``locked_prefix`` (+ ``locked_attrs``) is what the character already allocated: kept
    first, in the same order, with the same attribute choices."""
    model = load_model()
    prof = Profile.from_dict(spec.get("profile") or {})
    cls_name = spec["class"]
    asc_name = snap.ascendancies.get(spec.get("ascendancy") or "", {}).get("name")
    cons = spec.get("constraints") or {}
    horizon = spec.get("horizon") or {}
    to_level = int(horizon.get("to_level") or (model.get("campaign_end_level", 63) if horizon.get("mode") == "campaign"
                                               else 96))
    # Weapon set nodes (only when the spec asks for them) are paid from the same pool: regular + max(set1, set2).
    ws_alloc = {int(k): min(int(v), weapon_set_points_at_level(to_level, model))
                for k, v in (spec.get("weapon_set_allocation") or {}).items() if int(v) > 0}
    budget = budget or points_at_level(to_level) - max(ws_alloc.values(), default=0)
    obj = spec.get("objective") or {}
    a0 = alpha if alpha is not None else obj.get("alpha") or ARCHETYPE_ALPHA.get(obj.get("archetype", "balanced"), 0.5)
    promotions = _promotions(snap, cons)
    required = list(cons.get("required_nodes", [])) + list(extra_required or []) + list(locked_prefix or []) + \
        [t for t, _ in promotions]
    banned = list(cons.get("banned_nodes", [])) + list(extra_banned or [])
    space = build_space(snap, cls_name, prof, asc_name, banned, cons.get("banned_mechanics"),
                        list(cons.get("allow_keystones") or []) + [t for t, _ in promotions], required, model)
    blocked = [t for t, _ in promotions if t not in space.allowed]
    if blocked:
        raise ValueError("promoted passives are banned by the constraints or locks: "
                         + ", ".join(snap.nodes[x]["name"] for x in blocked))
    lost = [r for r in (locked_prefix or []) if r not in space.allowed]
    if lost:
        raise ValueError("allocated nodes are outside the search space (banned by constraints or locks): "
                         + ", ".join(snap.nodes[x]["name"] for x in lost if x in snap.nodes))
    prior_order = [x for x in (prior or {}).get("order", []) if x in snap.nodes]
    if mu is None:
        mu = STABILITY.get((spec.get("iteration") or {}).get("stability", "high"), 0.0) if prior_order else 0.0
    if prior_order and mu:
        space = with_stability(space, set(prior_order), mu, affected or ())
    mode = horizon.get("mode", "full")
    if mode == "endgame" or prior_order:
        alphas = [a0]   # an iteration changes what the feedback asks for, not the damage/defence balance
    else:
        alphas = sorted({round(max(0.05, min(0.95, a0 + d)), 2) for d in (-0.1, 0.0, 0.1)})
    cands = []
    ev0 = Evaluator(snap, prof, cls_name, a0, model)
    anchor = int(model.get("campaign_end_level", 63))
    for a in alphas:
        ev = Evaluator(snap, prof, cls_name, a, model)
        warm = set(prior_order) | {space.start} if prior_order else None
        S = optimize(space, ev, budget, to_level, time_limit / len(alphas), warm_start=warm)
        orders = []
        if prior_order:
            orders.append(sequence_stable(space, ev0, S, prior_order, locked_prefix))
        elif locked_prefix:
            orders.append(_sequence_with_prefix(space, ev0, S, locked_prefix))
        else:
            orders.append(sequence(space, ev0, S))
            if mode != "endgame" and to_level > anchor + 5 and points_at_level(anchor) < budget:
                # Anchored order: first the best subset of S for the end of the campaign, then the rest.
                # Greedy level-by-level ordering of a long-horizon tree can lag during the campaign.
                from .search import with_refund_penalty
                T1 = optimize(with_refund_penalty(space, S, 1.0), ev0, points_at_level(anchor), anchor,
                              time_limit / (3 * len(alphas)))
                if T1 <= S:
                    orders.append(sequence_stable(space, ev0, S, sequence(space, ev0, T1)))
        t_end = totals_of(space, S)
        for order in orders:
            cands.append({"alpha": a, "nodes": S, "order": order, "end": ev0.score(t_end, to_level),
                          "D": ev0.damage(t_end), "E": ev0.survival(t_end, to_level)})
    # leveling quality: prefix score at checkpoints, relative to the best candidate at that checkpoint
    if mode != "endgame" and len(cands) > 1 and not prior_order:
        for lv in CHECKPOINT_LEVELS:
            n = points_at_level(lv)
            vals = [ev0.score(totals_of(space, c["order"][:n]), lv) for c in cands]
            best = max(vals)
            for c, v in zip(cands, vals):
                c.setdefault("lvl", []).append(v - best)
        for c in cands:
            c["combined"] = c["end"] + 0.5 * sum(c["lvl"]) / len(c["lvl"])
    else:
        for c in cands:
            c["combined"] = c["end"]
    best = max(cands, key=lambda c: (c["combined"], -abs(c["alpha"] - a0)))
    check_required(space, best["nodes"], budget)
    if promotions:
        # Mechanic passives have no modelled value, so sequencing puts them last: move them to their level.
        from .promote import promote_order
        res = promote_order(space.adj, space.start, best["order"], promotions, locked=len(locked_prefix or []),
                            protected=set(space.required))
        best = dict(best, order=res.order)
    attrs = choose_attributes(space, ev0, best["order"], fixed=locked_attrs or {},
                              preferred=(prior or {}).get("attrs") or {})
    # Weapon set points: extra nodes that only count while that weapon set is active.
    weapon_sets = {}
    if ws_alloc:
        import dataclasses
        ws_space = dataclasses.replace(space, allowed={x for x in space.allowed if x == space.start or
                                                       snap.nodes[x]["kind"] not in ("keystone", "jewel")})
    for set_id, n in sorted(ws_alloc.items()):
        order_ws: list[str] = []
        greedy_fill(ws_space, ev0, set(best["nodes"]), len(best["nodes"]) - 1 + n, to_level, order_ws)
        weapon_sets[int(set_id)] = order_ws
    return TreePlan(nodes=sorted(best["nodes"]), order=best["order"], attrs=attrs, alpha=best["alpha"],
                    damage=best["D"], survival=best["E"], score=best["end"],
                    candidates=[{k: c[k] for k in ("alpha", "end", "combined", "D", "E")} for c in cands],
                    attribute_rows=attribute_report(space, ev0, best["order"], attrs), weapon_sets=weapon_sets,
                    mu=mu, locked=len(locked_prefix or []))


def _promotions(snap, cons: dict) -> list[tuple[str, int]]:
    """``constraints.promote`` ([{"node": id or name, "level": N}]) as (sid, level)."""
    from ..iterate.common import resolve_node
    return [(resolve_node(snap, e["node"]), int(e["level"])) for e in cons.get("promote") or []]


def _sequence_with_prefix(space, ev, S, prefix):
    rest_order = sequence(space, ev, S)
    pre = [p for p in prefix if p in S]
    return pre + [x for x in rest_order if x not in set(pre)]


def apply_plan_to_ir(ir: dict, plan: TreePlan, snap, lang: str) -> dict:
    """Replace the IR's main-tree nodes with the plan (start, ascendancy, skills and gear are kept).

    The first ``plan.locked`` nodes are what the character already allocated: their entries (level, phase,
    attribute choice, note) are copied from the current IR unchanged."""
    loc = Locale(lang)
    model = load_model()
    old = {n["sid"]: n for n in ir["tree"].get("nodes", [])}
    nodes = []
    for k, sid in enumerate(plan.order, start=1):
        node = snap.nodes[sid]
        if k <= plan.locked and sid in old:
            entry = {key: v for key, v in old[sid].items() if key not in ("text_raw", "interval_raw", "fp")}
            entry["order"] = k
            nodes.append(entry)
            continue
        level = level_for_point(k)
        entry = {"sid": sid, "order": k, "level": level, "phase": loc.t(phase_key(level, model))}
        if sid in plan.attrs:
            entry["attr"] = plan.attrs[sid]
        if node["kind"] in ("notable", "keystone"):
            entry["note"] = f"{node['name']}: " + "; ".join(s.replace("\n", "; ") for s in node["stats"])
        entry["weapon_set"] = 0
        nodes.append(entry)
    ir["tree"]["nodes"] = nodes
    ws_nodes = []
    for set_id, order_ws in sorted((plan.weapon_sets or {}).items()):
        for k, sid in enumerate(order_ws, start=1):
            node = snap.nodes[sid]
            # paid after the regular route: point (regular count + k), and the set must hold k weapon set points
            level = max(level_for_weapon_set_point(k, model), level_for_point(len(plan.order) + k, model))
            e = {"sid": sid, "set": set_id, "order": k, "level": level, "phase": loc.t(phase_key(level, model))}
            if node["kind"] in ("notable", "keystone"):
                e["note"] = f"{node['name']}: " + "; ".join(x.replace("\n", "; ") for x in node["stats"])
            ws_nodes.append(e)
    ir["tree"]["weapon_set_nodes"] = ws_nodes
    ir["tree"].pop("layout_raw", None)
    ir["meta"]["text_mode"] = "canonical"
    ir["meta"].pop("title_override", None)
    ir["meta"].pop("keys_raw", None)
    if ir["tree"].get("start"):
        for k in ("text_raw", "interval_raw", "fp"):
            ir["tree"]["start"].pop(k, None)
    for a in ir["tree"].get("ascendancy", []):
        for k in ("text_raw", "interval_raw", "fp"):
            a.pop(k, None)
    ir["meta"]["optimizer"] = {"alpha": plan.alpha, "score": round(plan.score, 4), "damage_proxy": round(plan.damage, 3),
                               "survival_proxy": round(plan.survival, 1), "candidates": plan.candidates,
                               "label": "I", "note": "proxies from the heuristic model; compare trees, not absolute numbers"}
    return ir
