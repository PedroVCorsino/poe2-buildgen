"""CLI commands for iteration (S11): feedback, locks, character, mechanics knowledge, bisect."""
from __future__ import annotations

import json
import sys
from pathlib import Path

from .data import load_snapshot


def _out(args, payload, text):
    from .cli import _out as out
    out(args, payload, text)


def _ws(slug):
    from .workspace.workspace import Workspace
    ws = Workspace(slug)
    if not ws.exists():
        raise SystemExit(f"error: no workspace '{slug}' (builds/{slug}/spec.json)")
    return ws


# ---- feedback ---------------------------------------------------------------------------------
def cmd_feedback(args) -> int:
    from .iterate.feedback import next_id, summarize, validate_entry
    from .iterate.common import today
    ws = _ws(args.slug)
    snap = load_snapshot()
    entries = ws.feedback
    if args.action == "list":
        shown = [e for e in entries if not args.pending or e.get("status", "pending") == "pending"]
        _out(args, {"feedback": shown}, summarize(shown))
        return 0
    if args.action == "add":
        if not args.file:
            print("error: feedback add needs a JSON file (one entry or a list); use - for stdin", file=sys.stderr)
            return 2
        raw = sys.stdin.read() if args.file == "-" else Path(args.file).read_text(encoding="utf-8")
        new = json.loads(raw)
        new = new if isinstance(new, list) else [new]
        problems = []
        added = []
        for e in new:
            e = dict(e)
            e.setdefault("id", next_id(entries + added))
            e.setdefault("date", today())
            e.setdefault("version", ws.current())
            ch = ws.character
            if ch and "level" not in e:
                e["level"] = ch.get("level")
            e["status"] = "pending"
            p = validate_entry(e, snap)
            if p:
                problems.append(f"{e['id']}: " + "; ".join(p))
            added.append(e)
        if problems:
            print("error: invalid feedback (nothing saved):\n  " + "\n  ".join(problems), file=sys.stderr)
            return 1
        ws.save_feedback(entries + added)
        _out(args, {"added": added}, "added (pending — show them to the user and confirm before applying):\n"
             + summarize(added) + f"\nthen: python -m buildgen feedback {args.slug} apply")
        return 0
    if args.action == "reject":
        hit = [e for e in entries if e["id"] in (args.ids or [])]
        if not hit:
            print("error: give the ids to reject with --id", file=sys.stderr)
            return 2
        for e in hit:
            e["status"] = "rejected"
        ws.save_feedback(entries)
        _out(args, {"rejected": [e["id"] for e in hit]}, "rejected: " + ", ".join(e["id"] for e in hit))
        return 0
    # apply
    from .workspace.workspace import WorkspaceError
    try:
        res = ws.apply_feedback(args.ids)
    except (WorkspaceError, ValueError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    text = [f"applied: {', '.join(res['applied'])}"] + [f"  {c}" for c in res["changes"]]
    if res["new_version"]:
        text.append(f"new version v{res['new_version']} (skill/support edits)")
    text.append(f"pending stages: {', '.join(res['pending']) or 'none'} — run: python -m buildgen next {args.slug}")
    _out(args, res, "\n".join(text))
    return 0


# ---- locks ------------------------------------------------------------------------------------
def cmd_lock(args) -> int:
    from .iterate.locks import describe, make_lock
    ws = _ws(args.slug)
    snap = load_snapshot()
    locks = ws.locks
    made = []
    try:
        for t in args.node or []:
            made.append(make_lock(snap, locks, "node", t, "ban" if args.ban else "keep", reason=args.reason or ""))
        for t in args.gem or []:
            made.append(make_lock(snap, locks, "gem", t, "ban" if args.ban else "keep", reason=args.reason or ""))
        for t in args.button or []:
            gem, _, button = t.rpartition("=")
            made.append(make_lock(snap, locks, "button", gem, value=button, reason=args.reason or ""))
    except ValueError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    if not made:
        print("error: give --node, --gem or --button", file=sys.stderr)
        return 2
    ws.save_locks(locks)
    if any(m["kind"] == "node" for m in made):
        ws.mark_pending(["S4"], [])
    ws.changelog("locks: " + "; ".join(describe(m, snap) for m in made))
    _out(args, {"locks": made}, "\n".join(describe(m, snap) for m in made))
    return 0


def cmd_unlock(args) -> int:
    ws = _ws(args.slug)
    locks = ws.locks
    keep = [x for x in locks if x["id"] not in args.ids]
    if len(keep) == len(locks):
        print(f"error: no lock with id {args.ids}", file=sys.stderr)
        return 1
    ws.save_locks(keep)
    ws.changelog(f"unlocked {', '.join(args.ids)}")
    _out(args, {"removed": args.ids}, f"removed {', '.join(args.ids)}")
    return 0


def cmd_locks(args) -> int:
    from .iterate.locks import check_locks, describe
    ws = _ws(args.slug)
    snap = load_snapshot()
    locks = ws.locks
    viol = check_locks(ws.ir(), locks, snap) if ws.current() else []
    text = [describe(x, snap) for x in locks] or ["no locks"]
    text += [f"VIOLATED in v{ws.current()}: {v['message']}" for v in viol]
    _out(args, {"locks": locks, "violations": viol}, "\n".join(text))
    return 0


# ---- character --------------------------------------------------------------------------------
def cmd_character(args) -> int:
    from .iterate.character import make_character
    ws = _ws(args.slug)
    snap = load_snapshot()
    changed = any(x is not None for x in (args.level, args.version, args.missing, args.extra, args.attr))
    if changed:
        attrs = None
        if args.attr is not None:
            attrs = dict(a.split("=", 1) for a in args.attr)
        try:
            ch = make_character(snap, ws.character, args.level, args.version or (None if ws.character else ws.current()),
                                args.missing, args.extra, attrs)
        except ValueError as e:
            print(f"error: {e}", file=sys.stderr)
            return 1
        ws.save_character(ch)
        ws.changelog(f"character: lvl {ch['level']} following v{ch['version']}")
    ch = ws.character
    if not ch:
        _out(args, {"character": None}, "no character yet: python -m buildgen character <slug> --level N --version V")
        return 0
    prefix, attrs, problems = ws.character_prefix()
    policy = (ws.spec.get("respec") or {}).get("policy", "none")
    text = [f"level {ch['level']}, following v{ch['version']}"
            + (f", missing {len(ch['missing'])}" if ch.get("missing") else "")
            + (f", extra {len(ch['extra'])}" if ch.get("extra") else ""),
            f"allocated passives: {len(prefix)}" + (" (kept by every new version: respec policy none)"
                                                    if policy == "none" else f" (respec policy {policy})")]
    text += [f"PROBLEM: {p}" for p in problems]
    _out(args, {"character": ch, "allocated": prefix, "problems": problems}, "\n".join(text))
    return 0 if not problems else 1


# ---- mechanics knowledge ----------------------------------------------------------------------
def cmd_mechanics(args) -> int:
    from .iterate.feedback import load_mechanics, search_mechanics
    items = search_mechanics(args.term) if args.term else load_mechanics()
    text = [f"{x['id']} [{x['label']}] {x['subject']} → {x['answer']} (source: {x['source']}, {x['date']}, "
            f"snapshot {x.get('snapshot', '?')})" for x in items] or ["nothing recorded"]
    _out(args, {"mechanics": items}, "\n".join(text))
    return 0


# ---- bisect -----------------------------------------------------------------------------------
def cmd_bisect(args) -> int:
    from .iterate import bisect as B
    from .buildfile.emitter import file_name
    ws = _ws(args.slug)
    v = args.version or ws.current()
    vdir = ws.version_dir(v)
    ir = ws.ir(v)
    lang = ir["meta"].get("lang", "en")
    src = vdir / (args.file or file_name(ir, "full", lang))
    if not src.exists():
        print(f"error: {src.name} not found; render first", file=sys.stderr)
        return 1
    build = json.loads(src.read_text(encoding="utf-8"))
    bdir = vdir / "bisect"
    state_path = bdir / "state.json"
    base = src.stem
    if args.report:
        if not state_path.exists():
            print("error: no bisection running; start one with: python -m buildgen bisect " + args.slug, file=sys.stderr)
            return 1
        state = json.loads(state_path.read_text(encoding="utf-8"))
        try:
            state, variants = B.report(build, state, B.parse_report(args.report))
        except ValueError as e:
            print(f"error: {e}", file=sys.stderr)
            return 1
    else:
        state, variants = B.start(build)
    bdir.mkdir(parents=True, exist_ok=True)
    state_path.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")
    if state["done"]:
        extra = f" (also failing in round 1: {', '.join(state['queue'])})" if state.get("queue") else ""
        ws.changelog(f"bisect v{v}: {state['result']}")
        _out(args, {"done": True, "result": state["result"], "history": state["history"]},
             f"result: {state['result']}{extra}")
        return 0
    paths = B.write_variants(bdir, base, state["round"], variants)
    lines = [f"round {state['round']}: ask the user to copy these files to the BuildPlanner folder and try to "
             f"import each one, then report which load:"]
    lines += [f"  {lab}: {p.name} — {state['meaning'][lab]}" for lab, p in zip(variants, paths)]
    lines.append(f"then: python -m buildgen bisect {args.slug} --report \"" +
                 ",".join(f"{k}=ok|fail" for k in variants) + "\"")
    _out(args, {"round": state["round"], "files": [str(p) for p in paths], "meaning": state["meaning"]},
         "\n".join(lines))
    return 0


def register(add) -> None:
    p = add("feedback", cmd_feedback, "record, list, apply or reject structured feedback (S11)")
    p.add_argument("slug")
    p.add_argument("action", choices=["add", "list", "apply", "reject"])
    p.add_argument("file", nargs="?", help="add: JSON file with one entry or a list (- = stdin)")
    p.add_argument("--id", dest="ids", action="append", help="apply/reject only these ids (repeatable)")
    p.add_argument("--pending", action="store_true", help="list: only pending entries")
    p = add("lock", cmd_lock, "lock passives, gems or buttons so regeneration keeps (or never adds) them")
    p.add_argument("slug")
    p.add_argument("--node", action="append", help="passive id or notable/keystone name (repeatable)")
    p.add_argument("--gem", action="append", help="gem id or name (repeatable)")
    p.add_argument("--button", action="append", help='"<skill name>=<button>", e.g. "Rolling Slam=RT"')
    p.add_argument("--ban", action="store_true", help="ban instead of keep (nodes and gems)")
    p.add_argument("--reason")
    p = add("unlock", cmd_unlock, "remove locks by id")
    p.add_argument("slug")
    p.add_argument("ids", nargs="+")
    p = add("locks", cmd_locks, "list locks and check them against the current version")
    p.add_argument("slug")
    p = add("character", cmd_character, "show or set the real character's state (level, followed version, deviations)")
    p.add_argument("slug")
    p.add_argument("--level", type=int)
    p.add_argument("--version", type=int, help="the build version the user is following")
    p.add_argument("--missing", nargs="*", help="passives of that version the user did not take")
    p.add_argument("--extra", nargs="*", help="passives the user took that are not in that version (in order)")
    p.add_argument("--attr", nargs="*", help='attribute choices that differ: "<passive id>=Dexterity"')
    p = add("mechanics", cmd_mechanics, "search the mechanics knowledge (knowledge/mechanics.json)")
    p.add_argument("term", nargs="?")
    p = add("bisect", cmd_bisect, "find what makes the game refuse a .build: writes smaller variants to try")
    p.add_argument("slug")
    p.add_argument("--version", type=int)
    p.add_argument("--file", help="file name inside the version folder (default: the Full variant)")
    p.add_argument("--report", help='results of the last round, e.g. "A=ok,B=fail,C=ok,D=ok,E=fail"')


# ---- respec plans (step 7) --------------------------------------------------------------------
def _respec_options(snap, spec, ir, args, time_limit) -> tuple[dict, list[str]]:
    """{name: respec levels} to compare, from the arguments or the spec."""
    from .optimize.eras import auto_candidates, campaign_end_level, compare, free_levels, plan_eras, plan_none, to_level_of
    notes = []
    opts: dict[str, list[int]] = {}
    if args.at:
        opts["respec at " + ", ".join(map(str, args.at))] = list(args.at)
    if args.free:
        opts["free (respec every phase)"] = free_levels(None, to_level_of(spec))
    if args.auto:
        cands = auto_candidates(spec, ir)
        none = plan_none(snap, spec, time_limit / 3)
        singles = {c: plan_eras(snap, spec, [c], time_limit=time_limit / max(1, len(cands))) for c in cands}
        res = compare(snap, spec, none.eras[0].order, {str(c): p for c, p in singles.items()})
        gw = float((spec.get("respec") or {}).get("gold_weight", 0.002))

        def value(r):
            return r["leveling_gain"] + r["endgame_gain"] - gw * r["gold"] / 1000.0
        ranked = sorted(cands, key=lambda c: -value(res["plans"][str(c)]))
        notes.append("auto candidates (gain − gold weight): " + ", ".join(
            f"{c}: {value(res['plans'][str(c)]):+.3f}" for c in ranked))
        if args.auto == 1:
            opts[f"auto: respec at {ranked[0]}"] = [ranked[0]]
        else:
            top = ranked[:4]
            pairs = [sorted((a, b)) for i, a in enumerate(top) for b in top[i + 1:] if abs(a - b) >= 8]
            best = None
            for pr in pairs:
                p = plan_eras(snap, spec, pr, time_limit=time_limit / max(1, len(pairs)))
                r = compare(snap, spec, none.eras[0].order, {"x": p})["plans"]["x"]
                if best is None or value(r) > best[0]:
                    best = (value(r), pr)
            if best:
                opts[f"auto: respec at {best[1][0]} and {best[1][1]}"] = best[1]
    if not opts:
        pts = [p["at_level"] for p in (spec.get("respec") or {}).get("points", []) if isinstance(p.get("at_level"), int)]
        lv = pts or [campaign_end_level() + 1]
        opts["respec at " + ", ".join(map(str, lv))] = lv
        if not pts:
            notes.append(f"no respec levels given: comparing one respec right after the campaign (level {lv[0]}, I)")
    return opts, notes


def cmd_respec_plan(args) -> int:
    from .optimize.eras import compare, format_comparison, plan_eras, plan_none
    ws = _ws(args.slug)
    snap = load_snapshot()
    spec = ws.spec
    if not spec.get("class") or not spec.get("profile"):
        print("error: spec.json needs class and profile (docs/spec.md)", file=sys.stderr)
        return 2
    ir = ws.ir() if ws.current() else None
    if args.migrate:
        from .iterate.character import allocated_prefix
        ch = ws.character
        if not ch:
            print("error: --migrate needs the character: python -m buildgen character <slug> --level N --version V",
                  file=sys.stderr)
            return 2
        prefix, attrs = allocated_prefix(ch, ws.ir(int(ch["version"])), snap)
        plan = plan_eras(snap, spec, [int(ch["level"])], time_limit=args.time, prefix=prefix, prefix_attrs=attrs,
                         fixed_first_era=True)
        follow = [n["sid"] for n in ws.ir(int(ch["version"]))["tree"]["nodes"]]
        res = compare(snap, spec, follow, {f"migrate now (level {ch['level']})": plan})
        text = [f"Keep following v{ch['version']} vs respec now to the endgame tree (heuristic proxies, I):",
                format_comparison(res, snap)]
        _out(args, res, "\n".join(text))
        return 0
    opts, notes = _respec_options(snap, spec, ir, args, args.time)
    none = plan_none(snap, spec, args.time / (len(opts) + 1))
    plans = {name: plan_eras(snap, spec, lv, time_limit=args.time / (len(opts) + 1)) for name, lv in opts.items()}
    res = compare(snap, spec, none.eras[0].order, plans)
    text = notes + ["vs no respec (same machinery; scores are heuristic proxies, I):", format_comparison(res, snap),
                    "To use one: set spec.respec (policy points, points [{at_level: N}]) and run optimize."]
    _out(args, res, "\n".join(text))
    return 0


def register_respec(add) -> None:
    p = add("respec-plan", cmd_respec_plan, "compare no respec with respec plans (gain x gold); writes nothing")
    p.add_argument("slug")
    p.add_argument("--at", type=int, action="append", help="respec level (repeatable)")
    p.add_argument("--auto", type=int, choices=[1, 2], help="choose the best 1 or 2 respec levels")
    p.add_argument("--free", action="store_true", help="upper bound: respec at every phase")
    p.add_argument("--migrate", action="store_true", help="the character respecs now to the endgame tree")
    p.add_argument("--time", type=float, default=20.0)


# ---- PoB headless (step 8, optional) -----------------------------------------------------------
def cmd_pob(args) -> int:
    """Evaluate the current tree and the optimizer's damage/defence alternatives in PoB headless."""
    from .optimize.model import Evaluator, Profile
    from .optimize.search import build_space, optimize, totals_of
    from .pob.headless import PobHeadless, PobUnavailable, gem_lines, spearman
    ws = _ws(args.slug)
    snap = load_snapshot()
    spec = ws.spec
    ir = ws.ir()
    try:
        pob = PobHeadless(args.pob)
    except PobUnavailable as e:
        print(f"PoB headless not available: {e}", file=sys.stderr)
        return 2
    items = dict(x.split("=", 1) for x in args.item) if args.item else (spec.get("profile") or {}).get("pob_items", {})
    if not items:
        print("warning: no reference items (--item \"Weapon 1=Giant Maul\" or spec.profile.pob_items): attack DPS "
              "will be 0", file=sys.stderr)
    skills = ir.get("skills", [])
    if args.skill:
        from .iterate.common import resolve_gem
        gid = resolve_gem(snap, args.skill, support=False)
        skill = next((s for s in skills if s["id"] == gid), {"id": gid, "supports": []})
    else:
        skill = skills[0] if skills else None
    if not skill:
        print("error: the build has no skill; pass --skill", file=sys.stderr)
        return 2
    level = args.level
    pob.setup(level, gem_lines(skill, snap, level), items)
    asc_name = snap.ascendancies.get(ir.get("ascendancy") or "", {}).get("name") or spec.get("class")
    asc_ids = [snap.nodes[a["sid"]]["id"] for a in ir["tree"].get("ascendancy", []) if a["sid"] in snap.nodes]
    trees = {f"v{ws.current()}": [n["sid"] for n in ir["tree"]["nodes"]]}
    prof = Profile.from_dict(spec.get("profile") or {})
    cons = spec.get("constraints") or {}
    space = build_space(snap, spec["class"], prof, snap.ascendancies.get(ir.get("ascendancy") or "", {}).get("name"),
                        cons.get("banned_nodes"), cons.get("banned_mechanics"), cons.get("allow_keystones"))
    if args.alternatives:
        for a in (0.25, 0.5, 0.75):
            ev = Evaluator(snap, prof, spec["class"], a)
            trees[f"optimizer alpha {a}"] = sorted(optimize(space, ev, len(trees[f'v{ws.current()}']), level, 3)
                                                   - {space.start})
    ev = Evaluator(snap, prof, spec["class"], 0.5)
    rows = []
    for name, sids in trees.items():
        r = pob.evaluate(asc_name, [snap.nodes[x]["id"] for x in sids if x in snap.nodes] + asc_ids, level)
        t = totals_of(space, sids)
        rows.append({"tree": name, **r, "damage_proxy": ev.damage(t), "survival_proxy": ev.survival(t, level)})
    lines = [f"PoB headless at level {level}, main skill {skill and snap.gems[skill['id']]['name']}, items {items} "
             f"(startup {pob.startup_seconds:.1f}s):"]
    for r in rows:
        lines.append(f"  {r['tree']}: DPS {r['dps']:.0f}, life {r['life']:.0f}, armour {r['armour']:.0f}, "
                     f"EHP {r['ehp']:.0f} | model: damage {r['damage_proxy']:.2f}, survival {r['survival_proxy']:.0f} "
                     f"({r['ms']:.0f} ms)")
    if len(rows) >= 3:
        lines.append(f"  rank agreement (Spearman): damage {spearman([r['damage_proxy'] for r in rows], [r['dps'] for r in rows]):+.2f}, "
                     f"defence {spearman([r['survival_proxy'] for r in rows], [r['ehp'] for r in rows]):+.2f}")
    lines.append("  PoB numbers use its default configuration and plain reference items: compare trees, not builds.")
    _out(args, {"rows": rows, "startup_seconds": pob.startup_seconds}, "\n".join(lines))
    return 0


def register_pob(add) -> None:
    p = add("pob", cmd_pob, "optional: evaluate the tree in Path of Building headless (needs lupa + a PoB checkout)")
    p.add_argument("slug")
    p.add_argument("--pob", help="PathOfBuilding-PoE2 checkout (default: env POB_PATH)")
    p.add_argument("--skill", help="main skill (default: the first skill of the build)")
    p.add_argument("--level", type=int, default=90)
    p.add_argument("--item", action="append", help='reference item base per slot, e.g. "Weapon 1=Giant Maul"')
    p.add_argument("--alternatives", action="store_true", help="also evaluate optimizer trees at 3 damage weights")
