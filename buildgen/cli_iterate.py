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


# ---- discovery (step 9) ------------------------------------------------------------------------
def _disc_path(slug):
    from .workspace.workspace import builds_dir
    return builds_dir() / "_discovery" / slug / "preferences.json"


def _disc_load(slug):
    p = _disc_path(slug)
    if not p.exists():
        raise SystemExit(f"error: no discovery '{slug}': python -m buildgen discover {slug} init --request \"…\"")
    return json.loads(p.read_text(encoding="utf-8"))


def _disc_save(slug, prefs):
    p = _disc_path(slug)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(prefs, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def _fmt_question(q) -> str:
    return f"[{q['id']}] {q['text']}" + "".join(f"\n    {c['key']}) {c['text']}" for c in q["choices"])


def cmd_discover(args) -> int:
    from .discover import engine as E
    from .discover.catalog import catalog
    slug = args.slug
    if args.action == "catalog":
        rows = [c for c in catalog() if not args.term or args.term.lower() in (c["ascendancy_name"] + " " + c["skill_name"]
                                                                               + " " + c["class"]).lower()]
        text = [f"{c['class']} / {c['ascendancy_name']} + {c['skill_name']} {c['weapons']} "
                + " ".join(f"{k}={v}" for k, v in c["features"].items()) for c in rows[:60]]
        _out(args, {"concepts": rows[:200], "count": len(rows)}, "\n".join(text) + f"\n({len(rows)} concepts)")
        return 0
    if args.action == "init":
        from .workspace.workspace import user_defaults
        p = E.blank_preferences(args.request or "")
        p["constraints"]["ban_mechanics"] = list(user_defaults().get("banned_mechanics") or [])
        _disc_save(slug, p)
        _out(args, p, f"wrote {_disc_path(slug)}: fill weights (-2..2, status stated/inferred), elements, defence, "
                      f"weapons, constraints from the user's words (or use: discover {slug} set …), then elicit")
        return 0
    p = _disc_load(slug)
    if args.action == "set":
        for item in args.values or []:
            key, _, val = item.partition("=")
            val, _, status = val.partition(":")
            if key.startswith(("elements.", "defence.")):
                grp, k = key.split(".", 1)
                p[grp][k] = float(val)
            elif key == "ban":
                p["constraints"]["ban_mechanics"] = sorted(set(p["constraints"]["ban_mechanics"]) | set(val.split(",")))
            elif key in ("like", "dislike"):
                p["weapons"][key] = sorted(set(p["weapons"][key]) | set(val.split(",")))
            elif key == "only_classes":
                p["constraints"]["only_classes"] = val.split(",")
            elif key == "reference":
                p["references"].append(val)
            else:
                p["weights"][key] = {"w": float(val), "status": status or "inferred"}
        problems = E.validate(p)
        if problems:
            print("error: " + "; ".join(problems), file=sys.stderr)
            return 1
        p["confirmed"] = False
        _disc_save(slug, p)
        _out(args, E.profile_summary(p), json.dumps(E.profile_summary(p), ensure_ascii=False))
        return 0
    if args.action == "show":
        _out(args, {"preferences": p, "summary": E.profile_summary(p)},
             json.dumps(E.profile_summary(p), ensure_ascii=False, indent=1) + f"\nconfirmed: {p['confirmed']}")
        return 0
    if args.action == "elicit":
        res = E.elicit(p, args.n)
        if res["done"]:
            text = f"no more questions: {res['reason']}. Show the summary and confirm: discover {slug} confirm --text …"
        else:
            text = (f"round {p.get('rounds', 0) + 1}: ask these (multiple choice; translate to the user's language):\n"
                    + "\n".join(_fmt_question(q) for q in res["questions"])
                    + f"\nthen: discover {slug} answer {' '.join(q['id'] + '=<key>' for q in res['questions'])}")
        _out(args, res, text)
        return 0
    if args.action == "answer":
        try:
            changes = E.answer(p, dict(a.split("=", 1) for a in args.values or []))
        except ValueError as e:
            print(f"error: {e}", file=sys.stderr)
            return 1
        _disc_save(slug, p)
        _out(args, {"changes": changes}, "\n".join(changes) + f"\nnext: discover {slug} elicit")
        return 0
    if args.action == "confirm":
        if not args.text:
            print("error: --text with the user's own reply to the summary is required", file=sys.stderr)
            return 2
        p["confirmed"] = True
        p["confirmation"] = {"text": args.text, "summary": E.profile_summary(p)}
        _disc_save(slug, p)
        _out(args, p["confirmation"], f"confirmed. next: discover {slug} recommend")
        return 0
    if args.action == "recommend":
        try:
            res = E.recommend(p, args.n or 5)
        except PermissionError as e:
            print(f"error: {e}", file=sys.stderr)
            return 1
        p["last_recommendation"] = [r["concept"] for r in res["top"]]
        _disc_save(slug, p)
        lines = []
        for r in res["top"]:
            lines.append(f"{r['rank']}. {r['class']} / {r['ascendancy_name']} + {r['skill']} ({', '.join(r['weapons'])}) "
                         f"score {r['score']} — why: {', '.join(r['why']) or '-'}; gives up: "
                         f"{', '.join(r['sacrifices']) or 'nothing asked'}; main skill from lvl {r['unlock_level']}; "
                         f"also: {', '.join(r['other_skills'])}; "
                         f"confidence {r['confidence']}" + (f"; note: {' / '.join(r['notes'])}" if r["notes"] else ""))
        if res.get("open"):
            lines.append("still open: " + ", ".join(res["open"]))
        if res.get("discriminating_question"):
            lines.append("the top 3 are close; the one question that separates them:\n" +
                         _fmt_question(res["discriminating_question"]))
        lines.append(f"after the user picks: discover {slug} choose <rank> --name \"<build name>\" [--lang pt-BR]")
        _out(args, res, "\n".join(lines))
        return 0
    if args.action == "choose":
        from .gems.profile import suggest_profile
        from .model.ir import new_ir
        from .workspace.workspace import Workspace, WorkspaceError
        recs = p.get("last_recommendation") or []
        if not args.values or not args.values[0].isdigit() or not 1 <= int(args.values[0]) <= len(recs):
            print("error: choose <rank> from the last recommendation", file=sys.stderr)
            return 2
        cid = recs[int(args.values[0]) - 1]
        spec = E.choose(p, cid)
        snap = load_snapshot()
        prof = suggest_profile([spec["discovery"]["main_skill"]], snap)
        prof.pop("_note", None)
        reqs = prof.pop("requirements_from_gems", {})
        prof["requirements"] = reqs
        prof["defense"] = [max(("armour", "evasion", "energy_shield"),
                               key=lambda d: p["defence"].get({"energy_shield": "es"}.get(d, d), 0))] \
            if any(p["defence"].values()) else []
        spec["profile"] = prof
        spec["name"] = args.name or spec["discovery"]["skill_name"]
        spec["lang"] = args.lang
        from .workspace.workspace import apply_user_defaults
        spec = apply_user_defaults(spec)
        try:
            ws = Workspace.create(slug, spec)
        except WorkspaceError as e:
            print(f"error: {e}", file=sys.stderr)
            return 1
        ir = new_ir(spec["name"], snap.commit, args.lang)
        ir["ascendancy"] = spec["ascendancy"]
        ir["tree"]["start"] = {"sid": snap.class_info(spec["class"])["start"]}
        from .gems.rules import unlock_level
        lo = unlock_level(snap.gems[spec["discovery"]["main_skill"]], snap)
        ir["skills"] = [{"id": spec["discovery"]["main_skill"], "levels": [max(1, lo), 100], "note": "", "supports": []}]
        p["chosen"] = cid
        _disc_save(slug, p)
        ws.changelog(f"discovery: chose {cid} (other options kept in builds/_discovery/{slug})")
        _out(args, {"spec": spec}, f"workspace builds/{slug} created from {cid}; profile suggested from the main skill "
                                   f"(I): confirm it with the user, then: python -m buildgen next {slug}")
        (ws.path / "draft_ir.json").write_text(json.dumps(ir, ensure_ascii=False, indent=1), encoding="utf-8")
        return 0
    print("error: unknown action", file=sys.stderr)
    return 2


def register_discover(add) -> None:
    p = add("discover", cmd_discover, "S1a: preferences → questions → confirmation → recommendation → workspace")
    p.add_argument("slug", help="session/build slug (use any name for 'catalog')")
    p.add_argument("action", choices=["init", "set", "show", "elicit", "answer", "confirm", "recommend", "choose",
                                      "catalog"])
    p.add_argument("values", nargs="*", help="set: key=value[:status]; answer: qid=key; choose: rank")
    p.add_argument("--request", help="init: the user's words")
    p.add_argument("--text", help="confirm: the user's reply to the summary")
    p.add_argument("--term", help="catalog: filter")
    p.add_argument("-n", type=int, default=3, help="elicit: questions per round; recommend: how many")
    p.add_argument("--name", help="choose: build name")
    p.add_argument("--lang", default="en", help="choose: guide language")


def cmd_discover_eval(args) -> int:
    from .data import ROOT
    from .discover.engine import simulate
    cases = json.loads((ROOT / "knowledge" / "discovery_cases.json").read_text(encoding="utf-8"))["cases"]
    results = [simulate(c) for c in cases]
    md = ["# Discovery evaluation (step 9)", "",
          "Scripted runs of `knowledge/discovery_cases.json`: the AI's first reading of the request, then rounds of "
          "questions answered by a persona, then the recommendation. **To be judged by a human** (criterion: at most "
          "~8 questions, the confirmed profile matches what the person meant, the top 3 contains what an experienced "
          "player would pick).", ""]
    for r in results:
        md += [f"## {r['id']}: “{r['request']}”", "",
               f"- Questions asked ({r['n_questions']}): {', '.join(r['questions']) or 'none'}",
               f"- Profile: said {', '.join(r['summary']['stated']) or '-'}; deduced {', '.join(r['summary']['inferred']) or '-'}; "
               f"open {', '.join(r['summary']['open']) or '-'}"
               + (f"; hard: {', '.join(r['summary']['hard_constraints'])}" if r['summary']['hard_constraints'] else ""),
               f"- Expected by a player (I): {r['expected']}", "", "| # | Concept | Weapons | Why | Gives up | Also |",
               "|---|---|---|---|---|---|"]
        for t in r["top"]:
            md.append(f"| {t['rank']} | {t['class']} / {t['ascendancy_name']} + {t['skill']} | {', '.join(t['weapons'])} | "
                      f"{', '.join(t['why'])} | {', '.join(t['sacrifices']) or '-'} | {', '.join(t['other_skills'])} |")
        if r["discriminating_question"]:
            md.append(f"\nTop 3 close: would ask `{r['discriminating_question']}` next.")
        md.append("")
    total = sum(r["n_questions"] for r in results)
    md.append(f"Total questions over {len(results)} requests: {total} (max per request: "
              f"{max(r['n_questions'] for r in results)}).")
    out = ROOT / "docs" / "discovery-eval.md"
    out.write_text("\n".join(md) + "\n", encoding="utf-8")
    _out(args, {"results": results}, "\n".join(md))
    return 0


def register_discover_eval(add) -> None:
    add("discover-eval", cmd_discover_eval, "run the scripted discovery cases and write docs/discovery-eval.md")


# ---- ascendancy passives ------------------------------------------------------------------------
def asc_path_order(snap, asc: dict, names: list[str]) -> tuple[list[str], list[str]]:
    """Resolve ``names`` (names or sids, in allocation order) to a connected allocation order.

    Every node must connect to the ascendancy start or to a node allocated before it. When a chosen
    node does not, the unique shortest path to it is inserted before it (e.g. Smith's Masterwork
    before Tantalum Alloy). Returns (order, added): the full order and the sids that were inserted.
    Raises ValueError, with a message for the user, when a name is unknown, ambiguous or unreachable.
    Names shared by several nodes (small passives) resolve to the one the path reaches first.
    """
    name = asc["name"]
    nodes = {sid: n for sid, n in snap.nodes.items() if n.get("ascendancy") == name}
    by_id = snap.nodes_by_id

    def neighbours(sid: str) -> set[str]:
        return {by_id[e]["sid"] for e in snap.nodes[sid]["edges"]
                if e in by_id and (by_id[e]["sid"] in nodes or by_id[e]["sid"] == asc["start"])}

    by_name: dict[str, list[str]] = {}
    for sid, n in nodes.items():
        if n["kind"] != "ascendancy_start":
            by_name.setdefault(n["name"].lower(), []).append(sid)

    def paths_to(target: str, allocated: set[str]) -> list[list[str]]:
        """All shortest paths of new nodes ending at target; intermediates are never choice options."""
        dist = {s: 0 for s in allocated}
        parents: dict[str, list[str]] = {}
        frontier = list(allocated)
        while frontier and target not in dist:
            nxt = []
            for u in frontier:
                if u != target and u not in allocated and nodes.get(u, {}).get("isMultipleChoiceOption"):
                    continue
                for v in neighbours(u):
                    if v not in dist:
                        dist[v] = dist[u] + 1
                        parents[v] = [u]
                        nxt.append(v)
                    elif dist[v] == dist[u] + 1 and u not in parents[v]:
                        parents[v].append(u)
            frontier = nxt
        if target not in dist:
            return []

        def walk(v: str) -> list[list[str]]:
            if v in allocated:
                return [[]]
            return [p + [v] for u in parents[v] for p in walk(u)]
        return walk(target)

    order: list[str] = []
    added: list[str] = []
    allocated = {asc["start"]}
    for x in names:
        cands = [x] if x in nodes and nodes[x]["kind"] != "ascendancy_start" else by_name.get(x.lower(), [])
        if not cands:
            raise ValueError(f"'{x}' is not a passive of {name}")
        if any(c in allocated for c in cands) and len(cands) == 1:
            continue                               # already on the path (listed twice or auto-filled)
        cands = [c for c in cands if c not in allocated] or cands
        options = {c: paths_to(c, allocated) for c in cands}
        options = {c: p for c, p in options.items() if p}
        if not options:
            raise ValueError(f"'{x}' cannot be reached from the {name} passives allocated before it")
        best = min(len(p[0]) for p in options.values())
        options = {c: p for c, p in options.items() if len(p[0]) == best}
        if len(options) > 1:
            raise ValueError(f"'{x}' names {len(options)} nodes the path could take next ("
                             f"{', '.join(sorted(options))}); write the id instead of the name")
        (sid, paths), = options.items()
        if len(paths) > 1:
            alts = " or ".join(" > ".join(nodes[s]["name"] for s in p[:-1]) for p in paths)
            raise ValueError(f"'{x}' is not connected to the nodes before it, and there is more than one way "
                             f"to reach it ({alts}); list the path nodes you want before it")
        for s2 in paths[0]:
            order.append(s2)
            allocated.add(s2)
            if s2 != sid:
                added.append(s2)
    return order, added


def cmd_ascendancy(args) -> int:
    """List the ascendancy's passives, or set the allocation order (2 paid points per trial)."""
    ws = _ws(args.slug)
    snap = load_snapshot()
    ir = ws.ir()
    asc_id = ir.get("ascendancy") or ws.spec.get("ascendancy")
    asc = snap.ascendancies.get(asc_id or "")
    if not asc:
        print("error: the build has no ascendancy (ir.ascendancy / spec.ascendancy)", file=sys.stderr)
        return 2
    nodes = {sid: n for sid, n in snap.nodes.items() if n.get("ascendancy") == asc["name"]}
    by_id = snap.nodes_by_id
    if not args.set:
        lines = [f"{asc['name']} passives (choose 8 paid points with the user; order = allocation order):"]
        for sid, n in sorted(nodes.items(), key=lambda x: (x[1]["kind"] != "notable", x[1]["name"])):
            nb = sorted(by_id[e]["name"] for e in n["edges"] if e in by_id and by_id[e].get("ascendancy") == asc["name"])
            lines.append(f"  {n['name']} [{n['kind']}{', free' if n.get('isFreeAllocate') else ''}] ({sid}) — "
                         f"{'; '.join(n.get('stats', []))} | next to: {', '.join(nb)}")
        lines.append(f"then: python -m buildgen ascendancy {args.slug} --set \"Name 1, Name 2, …\"")
        _out(args, {"nodes": nodes}, "\n".join(lines))
        return 0
    names = [x.strip() for x in args.set.split(",") if x.strip()]
    try:
        chosen, added = asc_path_order(snap, asc, names)
    except ValueError as exc:
        print(f"error: {exc} (see: ascendancy {args.slug})", file=sys.stderr)
        return 1
    entries = [{"sid": asc["start"], "trial": 1, "free": True}]
    paid = 0
    for sid in chosen:
        n = nodes[sid]
        free = bool(n.get("isFreeAllocate") or n.get("isMultipleChoiceOption"))
        trial = paid // 2 + 1 if not free else max(1, (paid + 1) // 2 + (0 if paid % 2 else 1)) if paid else 1
        e = {"sid": sid, "trial": min(4, trial), "free": free}
        if not free:
            paid += 1
            e["index"] = paid
        e["note"] = f"{n['name']}: " + "; ".join(n.get("stats", []))
        entries.append(e)
    if paid > 8:
        extra = (f"; the path needed {len(added)} node(s) you did not list: "
                 f"{', '.join(nodes[a]['name'] for a in added)}") if added else ""
        print(f"error: {paid} paid points (max 8){extra}", file=sys.stderr)
        return 1
    ir["tree"]["ascendancy"] = entries
    from .model.ir import save_ir
    save_ir(ir, ws.version_dir() / "ir.json")
    ws.changelog(f"v{ws.current()}: ascendancy passives set ({paid} paid)")
    msg = f"v{ws.current()}: {paid} paid ascendancy points written; run: python -m buildgen render {args.slug}"
    if added:
        names_added = ", ".join(f"{nodes[a]['name']} ({a})" for a in added)
        msg = f"added to connect the path: {names_added}\n{msg}"
    _out(args, {"ascendancy": entries, "added": added}, msg)
    return 0


def register_ascendancy(add) -> None:
    p = add("ascendancy", cmd_ascendancy, "list the ascendancy passives or set their allocation order")
    p.add_argument("slug")
    p.add_argument("--set", help='comma-separated names in allocation order (2 paid points per trial)')


# ---- promote a passive to a level ---------------------------------------------------------------
def spec_promotions(snap, spec: dict) -> list[tuple[str, int]]:
    """``constraints.promote`` of a spec as (sid, level), names resolved."""
    from .iterate.common import resolve_node
    out = []
    for e in (spec.get("constraints") or {}).get("promote") or []:
        out.append((resolve_node(snap, e["node"]), int(e["level"])))
    return out


def cmd_promote(args) -> int:
    """Move a passive (keystone, mechanic notable…) and the shortest path to it to a chosen level."""
    import copy
    import shutil
    from .iterate.common import resolve_node
    from .model.ir import validate_ir
    from .optimize.model import Profile, load_model
    from .optimize.promote import apply_order_to_ir, graph, promote_order
    ws = _ws(args.slug)
    snap = load_snapshot()
    if not 1 <= args.at_level <= 100:
        print("error: --at-level must be 1..100", file=sys.stderr)
        return 2
    if (ws.spec.get("respec") or {}).get("policy", "none") != "none":
        print("error: promote works on single-tree builds (respec policy none)", file=sys.stderr)
        return 2
    target = resolve_node(snap, args.node)
    node = snap.nodes[target]
    if node.get("ascendancy"):
        print(f"error: {node['name']} is an ascendancy passive; use: ascendancy {args.slug} --set …", file=sys.stderr)
        return 2
    spec = copy.deepcopy(ws.spec)
    cons = spec.setdefault("constraints", {})
    entries = [e for e in cons.get("promote") or [] if resolve_node(snap, e["node"]) != target]
    if args.save:
        entries.append({"node": node["name"], "level": args.at_level})
    others = [(resolve_node(snap, e["node"]), int(e["level"])) for e in entries
              if resolve_node(snap, e["node"]) != target]
    ir = copy.deepcopy(ws.ir())
    order = [n["sid"] for n in ir["tree"]["nodes"]]
    start = (ir["tree"].get("start") or {}).get("sid") or snap.class_info(spec["class"])["start"]
    asc = snap.ascendancies.get(ir.get("ascendancy") or spec.get("ascendancy") or "", {}).get("name")
    targets = others + [(target, args.at_level)]
    adj = graph(snap, start, asc, cons.get("banned_nodes"), set(order) | {t for t, _ in targets})
    locked = 0
    prefix, _, problems = ws.character_prefix()
    if prefix and not problems:
        while locked < min(len(prefix), len(order)) and prefix[locked] == order[locked]:
            locked += 1
    locked_nodes = set(order[:locked])
    required = {resolve_node(snap, x) for x in cons.get("required_nodes") or [] if _resolves(snap, x)}
    budget = len(order) + args.extra_points
    try:
        res = promote_order(adj, start, order, targets, locked=locked, protected=required | locked_nodes,
                            budget=budget)
    except ValueError as e:
        msg = str(e)
        for sid, n in snap.nodes.items():
            if sid in msg:
                msg = msg.replace(sid, n["name"])
        print(f"error: {msg}", file=sys.stderr)
        return 2
    pr = next(p for p in res.promotions if p.target == target)
    name = lambda s: snap.nodes[s]["name"]  # noqa: E731
    if not any(p.moved for p in res.promotions):
        msg = f"{node['name']} is already allocated at level {pr.landed} (point {pr.position}); nothing to move"
        if args.save and entries != (cons.get("promote") or []):
            cons["promote"] = entries
            ws._write_json("spec.json", spec)
            msg += "; saved in spec.json constraints.promote"
        _out(args, {"moved": False, "position": pr.position, "level": pr.landed}, msg)
        return 0
    attrs = {}
    if spec.get("profile"):
        from .optimize.model import Evaluator
        from .optimize.search import build_space
        from .optimize.sequence import choose_attributes
        prof = Profile.from_dict(spec["profile"])
        space = build_space(snap, spec["class"], prof, asc, None, None, [t for t, _ in targets] + order, None,
                            load_model())
        space.allowed |= set(res.order)
        ev = Evaluator(snap, prof, spec["class"], 0.5)
        old_attrs = {n["sid"]: n["attr"] for n in ir["tree"]["nodes"] if n.get("attr")}
        try:
            attrs = choose_attributes(space, ev, res.order, fixed=old_attrs, preferred=old_attrs)
        except KeyError:
            attrs = {}
    first = res.first_changed
    apply_order_to_ir(ir, res.order, first, snap, ir["meta"].get("lang", "en"), attrs)
    if validate_ir(ir):
        print("error: " + "; ".join(validate_ir(ir)), file=sys.stderr)
        return 2
    if args.save:
        cons["promote"] = entries
        ws._write_json("spec.json", spec)
    cur = ws.current()
    v = ws.add_version(ir, f"promoted {node['name']} to level {pr.landed} (asked {args.at_level})")
    if (ws.version_dir(cur) / "prose").is_dir():
        shutil.copytree(ws.version_dir(cur) / "prose", ws.version_dir(v) / "prose")
    res_r = ws.render(v, ("full", "by_level"))
    lines = [f"v{v}: {node['name']} now at point {pr.position} (level {pr.landed}; asked {args.at_level})"]
    for p in res.promotions:
        if not p.moved:
            continue
        lines.append(f"  {name(p.target)}: path {' → '.join(name(x) for x in p.path)}")
        if p.added:
            lines.append(f"    new in the tree: {', '.join(name(x) for x in p.added)}")
        if p.dropped:
            lines.append(f"    removed from the end to keep the points: {', '.join(name(x) for x in p.dropped)}")
    lines += [f"  warning: {w}" for w in res.warnings]
    if locked:
        lines.append(f"  {locked} point(s) already allocated by the character were kept in place")
    if args.save:
        lines.append("  saved in spec.json constraints.promote (optimize keeps it)")
    lines.append(f"files: {', '.join(res_r['files'])} · valid: {res_r['ok']}")
    lines.append(f"changes: builds/{args.slug}/versions/v{v}/diff.md")
    _out(args, {"version": v, "promotions": [p.__dict__ for p in res.promotions], "warnings": res.warnings,
                "render": res_r}, "\n".join(lines))
    return 0


def _resolves(snap, x) -> bool:
    from .iterate.common import resolve_node
    try:
        resolve_node(snap, x)
        return True
    except ValueError:
        return False


def register_promote(add) -> None:
    p = add("promote", cmd_promote,
            "allocate a passive (keystone, mechanic notable) and its shortest path by a chosen level")
    p.add_argument("slug")
    p.add_argument("node", help="passive id or notable/keystone name")
    p.add_argument("--at-level", type=int, required=True, help="the passive is allocated at or before this level")
    p.add_argument("--extra-points", type=int, default=0,
                   help="allow the tree to grow by N points instead of removing nodes from the end")
    p.add_argument("--no-save", dest="save", action="store_false",
                   help="do not record it in spec.json constraints.promote (a later optimize may undo it)")
