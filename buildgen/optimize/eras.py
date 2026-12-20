"""Respec plans (stage S4/S5 with respec policy ``points``/``free``, and migration).

An era is a level range with no respec inside it. Eras are planned backwards:

1. the last era's tree is the pure endgame tree at ``to_level``;
2. each earlier era is optimized at its last level, paying ``lambda`` for every passive that is not in the next
   era's tree (it will be refunded at the respec), so eras share what they can;
3. sequencing goes forwards: era 1 from level 1 (or from the character's allocated passives), each later era
   replays the previous order with minimal change (``sequence_stable``); its first ``points(r)`` passives are
   what the character holds right after the respec at level ``r``.

Refund = passives allocated before the respec that are not among the first ``points(r)`` of the next era.
Gold = refunds x ``goldRespecPrices[r]`` (PoB data; per refunded point, I).
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .model import (ARCHETYPE_ALPHA, Evaluator, Profile, level_for_point, load_model, points_at_level)
from .search import build_space, check_required, optimize, totals_of, with_refund_penalty
from .sequence import CHECKPOINT_LEVELS, _sequence_with_prefix, choose_attributes, sequence, sequence_stable


def gold_price(snap, level: int) -> int:
    prices = snap.misc.get("goldRespecPrices") or []
    if not prices:
        return 0
    return int(prices[max(0, min(len(prices), int(level)) - 1)])


def campaign_end_level(model: dict | None = None) -> int:
    m = model or load_model()
    return int(m.get("campaign_end_level", 63))


@dataclass
class Era:
    id: int
    start: int
    end: int
    order: list[str]
    attrs: dict[str, str]
    respec: dict | None = None      # at_level, refund, allocate, gold, price (for eras after the first)
    levels: list[int] = field(default_factory=list)   # level of each passive of ``order``


@dataclass
class ErasPlan:
    eras: list[Era]
    alpha: float
    gold_total: int
    to_level: int
    warnings: list[str] = field(default_factory=list)


def _merge(dst: dict, src: dict) -> dict:
    import copy
    out = copy.deepcopy(dst)
    for k, v in (src or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        else:
            out[k] = copy.deepcopy(v)
    return out


def era_spec(spec: dict, i: int) -> dict:
    """The spec for era i (0-based): spec.respec.era_overrides[i] is merged into the profile (e.g. the
    leveling skill differs from the endgame skill)."""
    ov = ((spec.get("respec") or {}).get("era_overrides") or [])
    if i < len(ov) and ov[i]:
        return {**spec, "profile": _merge(spec.get("profile") or {}, ov[i])}
    return spec


def _space_and_ev(snap, spec: dict, alpha: float | None, extra_required=None, extra_banned=None):
    model = load_model()
    prof = Profile.from_dict(spec.get("profile") or {})
    cons = spec.get("constraints") or {}
    asc_name = snap.ascendancies.get(spec.get("ascendancy") or "", {}).get("name")
    required = list(cons.get("required_nodes", [])) + list(extra_required or [])
    banned = list(cons.get("banned_nodes", [])) + list(extra_banned or [])
    space = build_space(snap, spec["class"], prof, asc_name, banned, cons.get("banned_mechanics"),
                        cons.get("allow_keystones"), required, model)
    obj = spec.get("objective") or {}
    a0 = alpha if alpha is not None else obj.get("alpha") or ARCHETYPE_ALPHA.get(obj.get("archetype", "balanced"), 0.5)
    return model, prof, space, Evaluator(snap, prof, spec["class"], a0, model), a0


def to_level_of(spec: dict, model: dict | None = None) -> int:
    horizon = spec.get("horizon") or {}
    if horizon.get("to_level"):
        return int(horizon["to_level"])
    return campaign_end_level(model) if horizon.get("mode") == "campaign" else 96


def plan_eras(snap, spec: dict, respec_levels: list[int], alpha: float | None = None, time_limit: float = 20.0,
              prefix: list[str] | None = None, prefix_attrs: dict | None = None, fixed_first_era: bool = False,
              extra_required=None, extra_banned=None, gold_weight: float | None = None,
              max_nodes: int | None = None) -> ErasPlan:
    """Plan one tree per era (no respec levels = one era = the no-respec route, built the same way, which makes
    comparisons fair). ``fixed_first_era``: era 1 is exactly ``prefix`` (migration of an existing character:
    the respec happens now, at ``respec_levels[0]``)."""
    model = load_model()
    to_level = to_level_of(spec, model)
    rs = sorted({int(r) for r in respec_levels if 1 < int(r) <= to_level})
    if fixed_first_era and not rs:
        raise ValueError("a migration needs the respec level (the character's level)")
    respec = spec.get("respec") or {}
    gw = float(respec.get("gold_weight", 0.002) if gold_weight is None else gold_weight)
    max_nodes = int(max_nodes or respec.get("max_nodes_per_respec", 0) or 0)
    bounds = []
    start = 1
    for r in rs:
        bounds.append((start, r - 1))
        start = r
    bounds.append((start, to_level))
    if fixed_first_era:
        bounds[0] = (1, rs[0])   # the character holds era 1 at its current level and respecs there
    n = len(bounds)
    ctx = [_space_and_ev(snap, era_spec(spec, i), alpha, extra_required, extra_banned) for i in range(n)]
    a0 = ctx[0][4]
    per = time_limit / max(1, n)
    warnings: list[str] = []
    trees: list[set] = [set()] * n
    _, _, space_l, ev_l, _ = ctx[-1]
    if fixed_first_era:
        # migration: the target pays for every allocated passive it refunds now
        from .search import with_stability
        lam_now = gw * gold_price(snap, rs[0]) / 1000.0
        trees[-1] = optimize(with_stability(space_l, set(prefix or []), lam_now), ev_l, points_at_level(to_level),
                             to_level, per, warm_start=set(prefix or []) | {space_l.start})
    else:
        trees[-1] = optimize(space_l, ev_l, points_at_level(to_level), to_level, per)
    check_required(space_l, trees[-1], points_at_level(to_level))
    for i in range(n - 2, -1, -1):
        s_i, e_i = bounds[i]
        if fixed_first_era and i == 0:
            trees[0] = set(prefix or []) | {space_l.start}
            continue
        _, prof_i, space_i, ev_i, a_i = ctx[i]
        lam = gw * gold_price(snap, rs[i]) / 1000.0
        for _attempt in range(4):
            # a few damage weights around the era's; keep the tree whose route is best inside the era
            best = None
            for da in (-0.1, 0.0, 0.1):
                a = round(max(0.05, min(0.95, a_i + da)), 2)
                ev_a = Evaluator(snap, prof_i, spec["class"], a, model)
                T = optimize(with_refund_penalty(space_i, trees[i + 1], lam), ev_a, points_at_level(e_i), e_i, per / 3)
                o = sequence(space_i, ev_i, T)
                lv = [L for L in CHECKPOINT_LEVELS if s_i <= L <= e_i] + [e_i]
                q = sum(ev_i.score(totals_of(space_i, o[:points_at_level(L, model)]), L) for L in lv) / len(lv) \
                    - lam * len(T - trees[i + 1] - {space_i.start})
                if best is None or q > best[0]:
                    best = (q, T)
            T = best[1]
            refunds = len(T - trees[i + 1] - {space_i.start})
            if not max_nodes or refunds <= max_nodes:
                break
            lam *= 2
        trees[i] = T
    eras: list[Era] = []
    gold_total = 0
    for i, (s_i, e_i) in enumerate(bounds):
        _, _, space_i, ev_i, _ = ctx[i]
        T = trees[i]
        if i == 0:
            if fixed_first_era:
                order = list(prefix or [])
            elif prefix:
                order = _sequence_with_prefix(space_i, ev_i, T, prefix)
            else:
                order = sequence(space_i, ev_i, T)
            attrs = choose_attributes(space_i, ev_i, order, fixed=dict(prefix_attrs or {}))
            levels = [level_for_point(k + 1, model) for k in range(len(order))]
            if fixed_first_era:
                levels = [min(lv, e_i) for lv in levels]
            eras.append(Era(1, s_i, e_i, order, attrs, None, levels))
            continue
        prev = eras[-1]
        r = s_i
        held_before = prev.order if (fixed_first_era and i == 1) else prev.order[:points_at_level(r - 1, model)]
        order = sequence_stable(space_i, ev_i, T, prev.order)
        P = points_at_level(r, model)
        after = order[:P]
        # after the respec, the rest of the era is ordered for this era (not by the previous era's order)
        order = _sequence_with_prefix(space_i, ev_i, T, after)
        refund = [x for x in held_before if x not in set(after)]
        allocate = [x for x in after if x not in set(held_before)]
        price = gold_price(snap, r)
        gold = len(refund) * price
        gold_total += gold
        if max_nodes and len(refund) > max_nodes:
            warnings.append(f"respec at level {r} refunds {len(refund)} passives (limit {max_nodes})")
        kept_attrs = {x: prev.attrs[x] for x in after if x in prev.attrs and x in set(held_before)}
        attrs = choose_attributes(space_i, ev_i, order, fixed=kept_attrs, preferred=prev.attrs)
        prev_level = dict(zip(prev.order, prev.levels))
        levels = []
        for k, x in enumerate(order):
            if k < P:
                levels.append(prev_level[x] if x in prev_level and x in set(held_before) else r)
            else:
                levels.append(level_for_point(k + 1, model))
        eras.append(Era(i + 1, s_i, e_i, order, attrs,
                        {"at_level": r, "refund": refund, "allocate": allocate, "gold": gold, "price": price},
                        levels))
    return ErasPlan(eras, a0, gold_total, to_level, warnings)


def route_metrics(snap, spec: dict, route, levels=None, alpha: float | None = None,
                  bounds: list[tuple[int, int]] | None = None) -> list[dict]:
    """Damage/survival/score of what is allocated at each level, judged with the profile of the era that level
    belongs to (``bounds`` of the plan being compared, so both routes are judged the same way). ``route`` is an
    ErasPlan or a plain allocation order."""
    model = load_model()
    to_level = to_level_of(spec, model)
    levels = levels or [lv for lv in CHECKPOINT_LEVELS if lv < to_level] + [to_level]
    if isinstance(route, ErasPlan):
        bounds = [(e.start, e.end) for e in route.eras]
    bounds = bounds or [(1, to_level)]
    ctx = [_space_and_ev(snap, era_spec(spec, i), alpha) for i in range(len(bounds))]
    rows = []
    for L in levels:
        i = next((k for k, (s_, e_) in enumerate(bounds) if s_ <= L <= e_), len(bounds) - 1)
        _, _, space, ev, _ = ctx[i]
        if isinstance(route, ErasPlan):
            alloc = route.eras[i].order[:points_at_level(L, model)]
        else:
            alloc = route[:points_at_level(L, model)]
        t = totals_of(space, alloc)
        rows.append({"level": L, "damage": ev.damage(t), "survival": ev.survival(t, L), "score": ev.score(t, L)})
    return rows


def compare(snap, spec: dict, none_order: list[str], plans: dict[str, ErasPlan]) -> dict:
    """Leveling and endgame gains of each respec plan over the no-respec route, with gold. Each level is judged
    with the profile of the plan's era it falls in (same profile for both routes)."""
    out = {"none": route_metrics(snap, spec, none_order), "plans": {}}
    for name, plan in plans.items():
        rows = route_metrics(snap, spec, plan)
        base = route_metrics(snap, spec, none_order, bounds=[(e.start, e.end) for e in plan.eras])
        deltas = []
        for b, x in zip(base, rows):
            deltas.append({"level": b["level"], "damage": x["damage"] / b["damage"] - 1 if b["damage"] else 0.0,
                           "survival": x["survival"] / b["survival"] - 1 if b["survival"] else 0.0,
                           "score": x["score"] - b["score"]})
        lev = [d["score"] for d in deltas[:-1]] or [0.0]
        out["plans"][name] = {"rows": rows, "deltas": deltas, "gold": plan.gold_total,
                              "leveling_gain": sum(lev) / len(lev), "endgame_gain": deltas[-1]["score"],
                              "respecs": [e.respec for e in plan.eras if e.respec], "warnings": plan.warnings}
    return out


def auto_candidates(spec: dict, ir: dict | None, model: dict | None = None) -> list[int]:
    """Candidate respec levels: end of campaign, ascendancy trials, levels where a skill starts or stops."""
    from ..buildfile.emitter import DEFAULT_TRIAL_LEVELS
    to_level = to_level_of(spec, model)
    c = {campaign_end_level(model) + 1}
    c |= {t + 0 for t in ((ir or {}).get("meta", {}).get("trial_levels") or DEFAULT_TRIAL_LEVELS)}
    for s in (ir or {}).get("skills", []):
        lo, hi = (s.get("levels") or [1, 100])
        c |= {lo, hi + 1}
    return sorted(x for x in c if 12 <= x <= to_level - 5)


def free_levels(model: dict | None = None, to_level: int = 96) -> list[int]:
    m = model or load_model()
    return [lim + 1 for lim, _ in m["phases"] if lim + 1 < to_level]


def plan_none(snap, spec: dict, time_limit: float = 20.0, **kw) -> ErasPlan:
    """The no-respec route (plan_tree, base profile, no era overrides) as a one-era plan."""
    from .sequence import plan_tree
    base = {**spec, "respec": {k: v for k, v in (spec.get("respec") or {}).items() if k != "era_overrides"}}
    p = plan_tree(snap, base, time_limit=time_limit, **kw)
    model = load_model()
    to_level = to_level_of(spec, model)
    levels = [level_for_point(k + 1, model) for k in range(len(p.order))]
    return ErasPlan([Era(1, 1, to_level, p.order, p.attrs, None, levels)], p.alpha, 0, to_level)


def apply_eras_to_ir(ir: dict, plan: ErasPlan, snap, lang: str) -> dict:
    """Write the eras into the IR. ``tree.nodes`` becomes the last era (the endgame tree), so everything that
    reads one tree keeps working; ``eras`` holds every era with its respec."""
    from ..buildfile.locale import Locale
    from .model import phase_key
    loc = Locale(lang)
    model = load_model()
    out = []
    for e in plan.eras:
        nodes = []
        for k, (sid, lv) in enumerate(zip(e.order, e.levels), start=1):
            node = snap.nodes[sid]
            entry = {"sid": sid, "order": k, "level": lv, "phase": loc.t(phase_key(lv, model)), "weapon_set": 0}
            if sid in e.attrs:
                entry["attr"] = e.attrs[sid]
            if node["kind"] in ("notable", "keystone"):
                entry["note"] = f"{node['name']}: " + "; ".join(x.replace("\n", "; ") for x in node["stats"])
            nodes.append(entry)
        out.append({"id": e.id, "levels": [e.start, e.end], "nodes": nodes, "respec": e.respec})
    ir["eras"] = out
    ir["tree"]["nodes"] = out[-1]["nodes"]
    ir["tree"]["weapon_set_nodes"] = []
    ir["tree"].pop("layout_raw", None)
    meta = ir["meta"]
    meta["text_mode"] = "canonical"
    for k in ("title_override", "keys_raw"):
        meta.pop(k, None)
    if ir["tree"].get("start"):
        for k in ("text_raw", "interval_raw", "fp"):
            ir["tree"]["start"].pop(k, None)
    for a in ir["tree"].get("ascendancy", []):
        for k in ("text_raw", "interval_raw", "fp"):
            a.pop(k, None)
    meta["optimizer"] = {"alpha": plan.alpha, "eras": len(plan.eras), "gold_total": plan.gold_total, "label": "I",
                         "warnings": plan.warnings}
    return ir


def era_ir(ir: dict, i: int, label: str) -> dict:
    """A one-era view of an IR with eras (what gets emitted as that era's .build files)."""
    import copy
    era = ir["eras"][i]
    sub = copy.deepcopy({k: v for k, v in ir.items() if k != "eras"})
    sub["tree"]["nodes"] = copy.deepcopy(era["nodes"])
    sub["meta"]["era_label"] = label
    return sub


def format_comparison(res: dict, snap) -> str:
    lines = []
    for name, r in res["plans"].items():
        g = lambda x: f"{x:,}".replace(",", ".")  # noqa: E731
        lines.append(f"{name}: leveling {r['leveling_gain']:+.3f}, endgame {r['endgame_gain']:+.3f} (score, I), "
                     f"gold {g(r['gold'])}")
        if r["respecs"] and not any(rs["refund"] for rs in r["respecs"]):
            lines.append("  no passive is refunded: this is a no-respec route with a different order")
        for rs in r["respecs"]:
            nm = lambda x: snap.nodes[x]["name"]  # noqa: E731
            lines.append(f"  respec at level {rs['at_level']}: refund {len(rs['refund'])} passives, take "
                         f"{len(rs['allocate'])}; ~{g(rs['gold'])} gold ({g(rs['price'])}/point, PoB data)")
            if rs["refund"]:
                from collections import Counter
                c = Counter(nm(x) for x in rs["refund"])
                lines.append("    refund: " + ", ".join(f"{k} ×{v}" if v > 1 else k for k, v in sorted(c.items())))
        lines.append("  per level (vs no respec): " + " | ".join(
            f"{d['level']}: dmg {d['damage']:+.0%} surv {d['survival']:+.0%}" for d in r["deltas"]))
        for w in r["warnings"]:
            lines.append(f"  warning: {w}")
    return "\n".join(lines)
