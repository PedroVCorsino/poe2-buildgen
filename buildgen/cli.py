"""Command line entry point: ``python -m buildgen <command>``.

Every command prints plain text by default and JSON with ``--json`` (for AIs and scripts).
Errors explain what to fix and where.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import zipfile
from pathlib import Path

from . import __version__
from .data import ROOT, SnapshotError, load_snapshot

MIN_PY = (3, 10)


def _out(args, payload: dict, text: str) -> None:
    if getattr(args, "json", False):
        print(json.dumps(payload, ensure_ascii=False, indent=1))
    else:
        print(text)


# ---- selftest -------------------------------------------------------------------------------
def cmd_selftest(args) -> int:
    checks = []
    py_ok = sys.version_info >= MIN_PY
    checks.append(("python", py_ok, f"{sys.version.split()[0]} (need >= {MIN_PY[0]}.{MIN_PY[1]})"))
    try:
        snap = load_snapshot()
        problems = snap.verify()
        m = snap.manifest
        checks.append(("snapshot", not problems,
                       f"{m['commit']} from {m['commit_date']}, {m['counts']['nodes']} nodes, "
                       f"{m['counts']['gems']} gems" + (f" — {'; '.join(problems)}" if problems else "")))
    except SnapshotError as e:
        checks.append(("snapshot", False, str(e)))
        snap = None
    if snap:
        from .buildfile.emitter import emit_build
        from .buildfile.importer import import_build
        from .validate.checks import validate_build
        examples = sorted((ROOT / "examples").rglob("*.build"))
        rt_fail = []
        val_fail = []
        for f in examples:
            b = json.loads(f.read_text(encoding="utf-8"))
            ir = import_build(b, snap)
            if emit_build(ir, ir["meta"]["imported_variant"]) != b:
                rt_fail.append(f.name)
            if not validate_build(b, snap).ok:
                val_fail.append(f.name)
        checks.append(("round-trip", not rt_fail and bool(examples),
                       f"{len(examples) - len(rt_fail)}/{len(examples)} example files re-emitted identically"
                       + (f"; failed: {', '.join(rt_fail)}" if rt_fail else "")))
        checks.append(("validator", not val_fail and bool(examples),
                       f"{len(examples) - len(val_fail)}/{len(examples)} example files pass validation"
                       + (f"; failed: {', '.join(val_fail)}" if val_fail else "")))
        from .guide.lint import lint_prose
        from .guide.render import GuideInput, load_prose, render_guide
        ex = ROOT / "examples" / "cinder-anvil"
        gi = GuideInput(import_build(json.loads((ex / "Cinder Anvil - Completo.build").read_text(encoding="utf-8")),
                                     snap), snap, "pt-BR", load_prose(ex / "prose"))
        lint = lint_prose(gi)
        same = render_guide(gi).split("<!-- GEN:files -->")[0] == \
            (ex / "Cinder Anvil - guia.md").read_text(encoding="utf-8").split("<!-- GEN:files -->")[0]
        checks.append(("guide", not lint and same,
                       "example guide renders identically and its prose lints clean" if not lint and same else
                       f"{len(lint)} lint finding(s); identical render: {same}"))
    from .workspace.workspace import HOME_ENV, builds_dir
    bd = builds_dir()
    checks.append(("builds dir", not bd.exists() or bd.is_dir(),
                   f"{bd}" + (f" (from {HOME_ENV})" if os.environ.get(HOME_ENV, "").strip() else
                              f" (default; set {HOME_ENV} to keep workspaces elsewhere)")
                   + ("" if not bd.exists() or bd.is_dir() else " — exists and is not a directory")))
    ok = all(c[1] for c in checks)
    text = "\n".join(f"[{'ok' if c[1] else 'FAIL'}] {c[0]}: {c[2]}" for c in checks)
    _out(args, {"ok": ok, "version": __version__, "checks": [{"name": c[0], "ok": c[1], "detail": c[2]} for c in checks]},
         f"buildgen {__version__}\n{text}\n{'all good' if ok else 'selftest failed'}")
    return 0 if ok else 1


# ---- ingest ---------------------------------------------------------------------------------
def cmd_ingest(args) -> int:
    from .ingest.pob import ingest
    out = ingest(Path(args.pob), ROOT / "data" / "snapshot", args.tree_version)
    print(f"snapshot written to {out}")
    return 0


# ---- import ---------------------------------------------------------------------------------
def cmd_import(args) -> int:
    from .buildfile.importer import import_build
    from .workspace.workspace import Workspace, slugify
    src = Path(args.file)
    build = json.loads(src.read_text(encoding="utf-8"))
    snap = load_snapshot()
    ir = import_build(build, snap, lang=args.lang)
    if args.canonical:
        ir["meta"]["text_mode"] = "canonical"
        for sec in ("nodes", "ascendancy"):
            for n in ir["tree"][sec]:
                n.pop("text_raw", None)
                n.pop("interval_raw", None)
        if ir["tree"].get("start"):
            ir["tree"]["start"].pop("text_raw", None)
            ir["tree"]["start"].pop("interval_raw", None)
        ir["meta"].pop("title_override", None)
        ir["meta"].pop("keys_raw", None)
        ir["tree"].pop("layout_raw", None)
    slug = args.slug or slugify(ir["meta"]["name"])
    ws = Workspace(slug)
    if not ws.exists():
        spec = {"name": ir["meta"]["name"], "lang": args.lang, "source": "import", "imported_from": src.name}
        if ir.get("ascendancy") in snap.ascendancies:
            spec["ascendancy"] = ir["ascendancy"]
            spec["class"] = snap.ascendancies[ir["ascendancy"]]["class"]
        if args.spec:
            spec = {**json.loads(Path(args.spec).read_text(encoding="utf-8")), **spec}
        ws = Workspace.create(slug, spec)
    v = ws.add_version(ir, f"imported from {src.name}")
    result = ws.render(v)
    _out(args, {"slug": slug, **result},
         f"imported {src.name} into builds/{slug}/versions/v{v}\nfiles: {', '.join(result['files'])}\n"
         f"validation ok: {result['ok']}")
    return 0


# ---- new ------------------------------------------------------------------------------------
def cmd_new(args) -> int:
    from .model.ir import new_ir
    from .workspace.workspace import Workspace, slugify
    snap = load_snapshot()
    asc = snap.ascendancies.get(args.ascendancy) if args.ascendancy else None
    if args.ascendancy and not asc:
        names = ", ".join(f"{k} ({v['name']}, {v['class']})" for k, v in sorted(snap.ascendancies.items()))
        print(f"error: unknown ascendancy '{args.ascendancy}'. Options: {names}", file=sys.stderr)
        return 2
    cls_name = asc["class"] if asc else args.cls
    cls = snap.class_info(cls_name) if cls_name else None
    if not cls:
        print(f"error: give --ascendancy or --class (classes: "
              f"{', '.join(c['name'] for c in snap.tree['classes'])})", file=sys.stderr)
        return 2
    slug = args.slug or slugify(args.name)
    ir = new_ir(args.name, snap.commit, args.lang)
    ir["ascendancy"] = args.ascendancy
    ir["tree"]["start"] = {"sid": cls["start"]}
    spec = {"name": args.name, "lang": args.lang, "class": cls["name"], "ascendancy": args.ascendancy, "source": "new"}
    if args.spec:
        spec = {**json.loads(Path(args.spec).read_text(encoding="utf-8")), **{k: v for k, v in spec.items() if v}}
    from .workspace.workspace import apply_user_defaults
    spec = apply_user_defaults(spec)
    ws = Workspace.create(slug, spec)
    v = ws.add_version(ir, "created empty build")
    _out(args, {"slug": slug, "version": v, "ir": str(ws.version_dir(v) / "ir.json")},
         f"created builds/{slug}/versions/v{v}/ir.json ({cls['name']}"
         + (f" / {asc['name']}" if asc else "") + ")\nfill tree.nodes / skills (use `lookup` for ids), then render")
    return 0


# ---- render / validate / bump / diff ---------------------------------------------------------
def cmd_render(args) -> int:
    from .workspace.workspace import Workspace
    ws = Workspace(args.slug)
    variants = tuple(args.variants.split(",")) if args.variants else ("full", "by_level")
    res = ws.render(args.version, variants, force=args.force)
    _out(args, res, f"{res['version']}: emit {'ran' if res['emitted'] else 'up to date'}, "
                    f"validate {'ran' if res['validated'] else 'up to date'}\nfiles: {', '.join(res['files'])}\n"
                    f"ok: {res['ok']}")
    return 0 if all((res["ok"] or {}).values()) else 1


def cmd_guide(args) -> int:
    from .guide.lint import LintFinding, format_lint
    from .guide.names import NamesError
    from .workspace.workspace import Workspace
    ws = Workspace(args.slug)
    try:
        res = ws.guide(args.version, names=args.names)
    except NamesError as e:
        print(f"error: {e.args[0]}", file=sys.stderr)
        return 2
    text = format_lint([LintFinding(**f) for f in res["findings"]])
    _out(args, res, f"{res['version']}: wrote {res['guide']}\n{text}")
    return 0 if res["errors"] == 0 else 1


def cmd_review(args) -> int:
    from .workspace.workspace import Workspace
    ws = Workspace(args.slug)
    if args.record:
        review = json.loads(Path(args.record).read_text(encoding="utf-8"))
        out = ws.record_review(review, args.version)
        _out(args, {"recorded": str(out), "verdict": review["verdict"]}, f"recorded {out} ({review['verdict']})")
        return 0
    out = ws.review_packet(args.version)
    _out(args, {"packet": str(out), "role": "prompts/roles/reviewer.md", "schema": "prompts/schemas/review.json"},
         f"wrote {out}\nGive it to a reviewer (subagent with prompts/roles/reviewer.md, or a fresh conversation). "
         f"Save its answer as JSON and run: python -m buildgen review {args.slug} --record <file.json>")
    return 0


def cmd_validate(args) -> int:
    from .validate.checks import validate_build
    from .workspace.workspace import CORPUS_DIR
    path = Path(args.file)
    try:
        build = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        _out(args, {"ok": False, "error": str(e)}, f"FAILED: not valid JSON ({e})")
        return 1
    rep = validate_build(build, load_snapshot(), corpus_dir=CORPUS_DIR, filename=path.name)
    _out(args, rep.to_dict(), rep.format())
    return 0 if rep.ok else 1


def cmd_bump(args) -> int:
    from .workspace.workspace import Workspace
    ws = Workspace(args.slug)
    v = ws.bump(args.note)
    print(f"created v{v} as a copy of v{v - 1}: edit builds/{args.slug}/versions/v{v}/ir.json, "
          f"then run `python -m buildgen render {args.slug}`")
    return 0


def cmd_diff(args) -> int:
    from .workspace.workspace import Workspace, diff_versions
    ws = Workspace(args.slug)
    print(diff_versions(ws.ir(args.a), ws.ir(args.b), ws.diff_context()))
    return 0


# ---- lookup ---------------------------------------------------------------------------------
def cmd_lookup(args) -> int:
    snap = load_snapshot()
    term = args.term.lower()
    hits = []
    for n in snap.nodes.values():
        if (term in n["name"].lower() or term == n["sid"].lower() or term == (n.get("ascendancy") or "").lower()
                or any(term in s.lower() for s in n["stats"])):
            hits.append({"type": "passive", "id": n["sid"], "name": n["name"], "kind": n["kind"],
                         "ascendancy": n.get("ascendancy"), "stats": n["stats"]})
    for g in snap.gems.values():
        if term in (g["name"] or "").lower() or term == g["gameId"].lower():
            hits.append({"type": "support" if g["support"] else "skill", "id": g["gameId"], "name": g["name"],
                         "tags": g["tags"], "family": g.get("gemFamily")})
    hits = hits[: args.limit]
    text = "\n".join(f"{h['type']:8} {h['id']:55} {h['name']}"
                     + (f"  [{h.get('kind')}]" if h["type"] == "passive" else "") for h in hits) or "no matches"
    _out(args, {"hits": hits}, text)
    return 0


# ---- stats: classify / coverage / rules / totals ------------------------------------------------
def _sids_from(arg: str) -> list[str]:
    """A .build file, or a workspace slug (current version)."""
    path = Path(arg)
    if path.suffix == ".build" and path.exists():
        b = json.loads(path.read_text(encoding="utf-8"))
        return [p if isinstance(p, str) else p["id"] for p in b.get("passives", [])]
    from .workspace.workspace import Workspace
    ir = Workspace(arg).ir()
    t = ir["tree"]
    return [n["sid"] for n in t["nodes"]] + [a["sid"] for a in t["ascendancy"]]


def cmd_classify(args) -> int:
    from .stats.classify import classify_line, classify_node
    snap = load_snapshot()
    if args.node:
        node = snap.nodes.get(args.node)
        if not node:
            print(f"error: no passive '{args.node}'", file=sys.stderr)
            return 2
        mods = classify_node(node)
    else:
        mods = classify_line(args.text)
    _out(args, {"mods": mods}, "\n".join(
        f"[{m['status']}] {m.get('op')} {m.get('stat')} {m.get('value')} tags={m.get('tags')} cond={m.get('cond')}"
        + (f" scope={m['scope']['name']}" if m.get("scope") else "") + f"  <- {m['line']}" for m in mods))
    return 0


def cmd_coverage(args) -> int:
    from .stats.coverage import coverage, format_coverage, node_lines, region_nodes
    snap = load_snapshot()
    sids = _sids_from(args.build) if args.build else None
    classes = args.classes.split(",") if args.classes else None
    nodes = region_nodes(snap, classes, args.radius, sids)
    rep = coverage(node_lines(snap, nodes), top=args.top)
    title = (f"build {args.build}" if args.build else f"classes {args.classes} (radius {args.radius})"
             if classes else "whole tree")
    _out(args, rep, format_coverage(rep, title))
    return 0


def cmd_rules(args) -> int:
    from .stats.classify import VOCAB_PATH, load_vocab
    from .stats.coverage import node_lines, propose, region_nodes
    snap = load_snapshot()
    proposal = json.loads(Path(args.file).read_text(encoding="utf-8"))
    lines = node_lines(snap, region_nodes(snap))
    res = propose(lines, proposal)
    text = [f"understood: {res['before']}% -> {res['after']}% of the whole tree; {len(res['changed'])} line(s) change, "
            f"{len(res['regressions'])} regression(s)"]
    for c in res["changed"][: args.show]:
        text.append(f"  [{c['before']} -> {c['after']}] {c['line']}")
        for m in c["parse"]:
            text.append(f"      {m['op']} {m['stat']} {m['value']} tags={m['tags']} cond={m['cond']}")
    if res["regressions"]:
        text.append("REGRESSIONS (lines that got worse) — fix the proposal before applying:")
        text += [f"  {c['line']}" for c in res["regressions"]]
    if args.apply:
        if res["regressions"]:
            text.append("not applied: there are regressions")
        else:
            VOCAB_PATH.write_text(json.dumps(res["merged"], indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
            load_vocab.cache_clear()
            text.append(f"applied to {VOCAB_PATH.relative_to(ROOT)}")
    payload = {k: v for k, v in res.items() if k != "merged"}
    _out(args, payload, "\n".join(text))
    return 1 if res["regressions"] else 0


def cmd_totals(args) -> int:
    from .stats.coverage import totals
    snap = load_snapshot()
    rows = totals(snap, _sids_from(args.build))
    if args.stat:
        rows = [r for r in rows if r["stat"] and args.stat in r["stat"]]
    def fmt(r):
        cond = "" if not r["cond"] else " if " + json.dumps(r["cond"], ensure_ascii=False)
        tags = f"[{','.join(r['tags'])}]" if r["tags"] else ""
        scope = f" ({r['scope']})" if r["scope"] else ""
        return f"{r['op']:>10} {r['stat']}{tags}{scope}: {r['value']:g}{cond}  ×{len(r['nodes'])}"
    _out(args, {"totals": rows}, "\n".join(fmt(r) for r in rows))
    return 0


# ---- optimize / bench -------------------------------------------------------------------------
def _plan_summary(plan, snap) -> str:
    notables = [snap.nodes[s]["name"] for s in plan.order if snap.nodes[s]["kind"] in ("notable", "keystone")]
    lines = [f"alpha {plan.alpha}: damage proxy {plan.damage:.2f}, survival proxy {plan.survival:.0f} (heuristic, I)",
             "candidates: " + ", ".join(f"a={c['alpha']} end={c['end']:.3f} combined={c['combined']:.3f}"
                                         for c in plan.candidates),
             f"{len(plan.order)} points; notables in order: " + " → ".join(notables)]
    bad = [r for r in plan.attribute_rows if any(r[a]["have"] < r[a]["need"] for a in ("str", "dex", "int"))]
    lines.append("attributes: " + ("no deficit at any checkpoint" if not bad else
                 "DEFICIT at " + ", ".join(f"lvl {r['level']}: " + ", ".join(
                     f"{a} {r[a]['have']:.0f}/{r[a]['need']:.0f}" for a in ("str", "dex", "int")
                     if r[a]["have"] < r[a]["need"]) for r in bad)))
    return "\n".join(lines)


def _profile_warnings(spec, ir, snap) -> tuple[list, str]:
    """Profile uptimes the build's skills/mechanics do not back up (e.g. ally weight without allies)."""
    from .optimize.profile_check import check_profile, format_findings
    pw = [f for f in check_profile(spec, ir, snap) if f["severity"] == "warning"]
    if not pw:
        return pw, ""
    return pw, (f"\nPROFILE CHECK: {len(pw)} uptime(s) in spec.json not backed by the build "
                "(confirm with the user before trusting this tree):\n" + format_findings(pw))


def _optimize_eras(args, ws, snap, spec) -> int:
    """Respec policy points/free, or migration of the current character: one tree per era."""
    import copy
    from .iterate.character import allocated_prefix
    from .iterate.locks import optimizer_terms
    from .model.ir import new_ir
    from .optimize.eras import apply_eras_to_ir, campaign_end_level, free_levels, plan_eras, to_level_of
    keep, ban = optimizer_terms(ws.locks)
    respec = spec.get("respec") or {}
    prefix, attrs, fixed = None, None, False
    ch = ws.character
    if args.migrate:
        if not ch:
            print("error: --migrate needs the character (python -m buildgen character <slug> ...)", file=sys.stderr)
            return 2
        prefix, attrs = allocated_prefix(ch, ws.ir(int(ch["version"])), snap)
        levels, fixed = [int(ch["level"])], True
    elif respec.get("policy") == "free":
        levels = free_levels(None, to_level_of(spec))
    else:
        levels = [p["at_level"] for p in respec.get("points", []) if isinstance(p.get("at_level"), int)]
        if not levels:
            levels = [campaign_end_level() + 1]
        if ch and not args.ignore_character and int(ch["level"]) < min(levels):
            prefix, attrs = allocated_prefix(ch, ws.ir(int(ch["version"])), snap)
    try:
        plan = plan_eras(snap, spec, levels, alpha=args.alpha, time_limit=args.time, prefix=prefix,
                         prefix_attrs=attrs, fixed_first_era=fixed, extra_required=keep, extra_banned=ban)
    except ValueError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    cur = ws.current()
    base = ws.ir() if cur else new_ir(spec.get("name", args.slug), snap.commit, spec.get("lang", "en"))
    ir = copy.deepcopy(base)
    ir["meta"]["lang"] = spec.get("lang", ir["meta"].get("lang", "en"))
    if not ir["tree"].get("start"):
        ir["tree"]["start"] = {"sid": snap.class_info(spec["class"])["start"]}
    ir["ascendancy"] = ir.get("ascendancy") or spec.get("ascendancy")
    apply_eras_to_ir(ir, plan, snap, ir["meta"]["lang"])
    what = "migration" if fixed else f"respec at {', '.join(map(str, levels))}"
    v = ws.add_version(ir, f"{len(plan.eras)} eras ({what}); ~{plan.gold_total} gold")
    if cur and (ws.version_dir(cur) / "prose").is_dir():
        shutil.copytree(ws.version_dir(cur) / "prose", ws.version_dir(v) / "prose")
    ws.clear_pending("S4", v, f"eras: {what}")
    res = ws.render(v, ("full", "by_level"))
    lines = [f"v{v}: {len(plan.eras)} eras ({what}), alpha {plan.alpha}, ~{plan.gold_total} gold in total (I)"]
    for e in plan.eras:
        lines.append(f"  era {e.id}: lvl {e.start}-{e.end}, {len(e.order)} passives"
                     + (f"; respec at {e.respec['at_level']}: refund {len(e.respec['refund'])}, take "
                        f"{len(e.respec['allocate'])}, ~{e.respec['gold']} gold" if e.respec else ""))
    lines += [f"  warning: {w}" for w in plan.warnings]
    lines.append(f"files: {', '.join(res['files'])} · valid: {res['ok']}")
    pw, ptext = _profile_warnings(spec, ir, snap)
    _out(args, {"version": v, "eras": [e.__dict__ for e in plan.eras], "render": res, "profile_warnings": pw},
         "\n".join(lines) + ptext)
    return 0


def cmd_optimize(args) -> int:
    import copy
    from .model.ir import new_ir
    from .optimize.sequence import apply_plan_to_ir, plan_tree
    from .workspace.workspace import Workspace
    snap = load_snapshot()
    ws = Workspace(args.slug)
    spec = ws.spec
    missing = [k for k in ("class", "profile") if not spec.get(k)]
    if missing:
        print(f"error: spec.json is missing {missing}. See docs/spec.md for the fields the optimizer needs.",
              file=sys.stderr)
        return 2
    if args.pareto:
        from .optimize.model import ARCHETYPE_ALPHA, Evaluator, Profile, points_at_level
        from .optimize.search import build_space, optimize, totals_of
        prof = Profile.from_dict(spec["profile"])
        cons = spec.get("constraints") or {}
        asc = snap.ascendancies.get(spec.get("ascendancy") or "", {}).get("name")
        space = build_space(snap, spec["class"], prof, asc, cons.get("banned_nodes"), cons.get("banned_mechanics"),
                            cons.get("allow_keystones"), cons.get("required_nodes"))
        level = int((spec.get("horizon") or {}).get("to_level", 96))
        budget = args.budget or points_at_level(level)
        rows = []
        for a in (0.25, 0.35, 0.5, 0.65, 0.8):
            ev = Evaluator(snap, prof, spec["class"], a)
            S = optimize(space, ev, budget, level, args.time / 5)
            t = totals_of(space, S)
            rows.append({"alpha": a, "damage": ev.damage(t), "survival": ev.survival(t, level),
                         "notables": sorted(snap.nodes[x]["name"] for x in S if snap.nodes[x]["kind"] == "notable")})
        ref = next(r for r in rows if r["alpha"] == 0.5)
        text = ["damage weight (alpha) → change vs alpha 0.5 (heuristic proxies, I):"]
        for r in rows:
            text.append(f"  alpha {r['alpha']}: damage {r['damage'] / ref['damage'] - 1:+.0%}, "
                        f"survival {r['survival'] / ref['survival'] - 1:+.0%}")
        text.append("Ask the user which trade-off they want, then: optimize <slug> --alpha <value>")
        _out(args, {"frontier": rows}, "\n".join(text))
        return 0
    from .iterate.locks import optimizer_terms
    policy = (spec.get("respec") or {}).get("policy", "none")
    if policy in ("points", "free") or args.migrate:
        return _optimize_eras(args, ws, snap, spec)
    from .optimize.sequence import STABILITY, affected_nodes
    keep, ban = optimizer_terms(ws.locks)
    prior, affected, prefix, pattrs, mu = None, set(), [], {}, 0.0
    cur = ws.current()
    if cur and not args.fresh:
        cur_ir = ws.ir()
        prior = {"order": [n["sid"] for n in cur_ir["tree"]["nodes"]],
                 "attrs": {n["sid"]: n["attr"] for n in cur_ir["tree"]["nodes"] if n.get("attr")}}
        if prior["order"]:
            affected = affected_nodes(snap, ws.version_spec(cur), spec, prior["order"]) | (set(ban) & set(prior["order"]))
            level = args.stability or (spec.get("iteration") or {}).get("stability", "high")
            mu = STABILITY[level]
        else:
            prior = None
    if not args.ignore_character:
        prefix, pattrs, problems = ws.character_prefix()
        if problems:
            print("error: the character's allocated passives are not a valid prefix:\n  " + "\n  ".join(problems)
                  + "\nFix character.json (missing/extra) with: python -m buildgen character " + args.slug,
                  file=sys.stderr)
            return 2
    try:
        plan = plan_tree(snap, spec, budget=args.budget, alpha=args.alpha, time_limit=args.time,
                         locked_prefix=prefix or None, prior=prior, mu=mu if prior else None,
                         locked_attrs=pattrs, extra_required=keep, extra_banned=ban, affected=affected)
    except ValueError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    draft = ws.path / "draft_ir.json"
    if ws.current():
        base = ws.ir()
    elif draft.exists():
        base = json.loads(draft.read_text(encoding="utf-8"))   # from discovery: main skill already chosen
    else:
        base = new_ir(spec.get("name", args.slug), snap.commit, spec.get("lang", "en"))
    ir = copy.deepcopy(base)
    ir["meta"]["lang"] = spec.get("lang", ir["meta"].get("lang", "en"))
    if not ir["tree"].get("start"):
        ir["tree"]["start"] = {"sid": snap.class_info(spec["class"])["start"]}
    ir["ascendancy"] = ir.get("ascendancy") or spec.get("ascendancy")
    apply_plan_to_ir(ir, plan, snap, ir["meta"]["lang"])
    how = (f"stability mu={plan.mu}, {len(affected)} node(s) touched by the change" if prior else "from scratch") + \
        (f", {plan.locked} allocated node(s) kept" if plan.locked else "")
    v = ws.add_version(ir, f"optimized passive tree (alpha={plan.alpha}, {len(plan.order)} points; {how})")
    src = ws.version_dir(cur) / "prose" if cur else None
    if src is not None and src.is_dir():
        shutil.copytree(src, ws.version_dir(v) / "prose")
    tree_changes = None
    if prior:
        gone = [snap.nodes[x]["name"] for x in prior["order"] if x not in set(plan.order)]
        came = [snap.nodes[x]["name"] for x in plan.order if x not in set(prior["order"])]
        tree_changes = ("passives: " + ", ".join([f"−{x}" for x in gone] + [f"+{x}" for x in came])) if gone or came \
            else "passives: no change"
    realized = ws.clear_pending("S4", v, tree_changes)
    variants = ("full",) if (spec.get("horizon") or {}).get("mode") == "endgame" else ("full", "by_level")
    res = ws.render(v, variants)
    pw, ptext = _profile_warnings(spec, ir, snap)
    _out(args, {"version": v, "alpha": plan.alpha, "damage_proxy": plan.damage, "survival_proxy": plan.survival,
                "candidates": plan.candidates, "attributes": plan.attribute_rows, "render": res,
                "profile_warnings": pw},
         f"v{v}: " + _plan_summary(plan, snap) + f"\n{how}" + (f"; realizes feedback {', '.join(realized)}" if realized else "")
         + f"\nfiles: {', '.join(res['files'])} · valid: {res['ok']}"
         + (f"\nchanges: builds/{args.slug}/versions/v{v}/diff.md" if v > 1 else "") + ptext)
    return 0


def cmd_bench(args) -> int:
    import time
    from .optimize.model import Evaluator, Profile
    from .optimize.search import build_space, optimize, totals_of
    snap = load_snapshot()
    files = [Path(args.spec)] if args.spec else sorted((ROOT / "examples" / "benchmarks").glob("*.json"))
    results = []
    for f in files:
        spec = json.loads(f.read_text(encoding="utf-8"))
        prof = Profile.from_dict(spec["profile"])
        asc = snap.ascendancies.get(spec.get("ascendancy") or "", {}).get("name")
        cons = spec.get("constraints") or {}
        space = build_space(snap, spec["class"], prof, asc, cons.get("banned_nodes"), cons.get("banned_mechanics"),
                            cons.get("allow_keystones"), cons.get("required_nodes"))
        manual = json.loads((ROOT / spec["benchmark"]["manual"]).read_text(encoding="utf-8"))
        M = {p if isinstance(p, str) else p["id"] for p in manual["passives"]}
        M = {s for s in M if s in snap.nodes and not snap.nodes[s].get("ascendancy")
             and snap.nodes[s]["kind"] != "ascendancy_start"}
        M.add(space.start)
        outside = sorted(M - space.allowed)
        level = int((spec.get("horizon") or {}).get("to_level", 96))
        ev = Evaluator(snap, prof, spec["class"], 0.5)
        tm = totals_of(space, M)
        Dm, Em = ev.damage(tm), ev.survival(tm, level)
        rows = []
        for a in [0.3, 0.4, 0.5, 0.6, 0.7, 0.8]:
            ev = Evaluator(snap, prof, spec["class"], a)
            t0 = time.time()
            S = optimize(space, ev, len(M) - 1, level, args.time)
            to = totals_of(space, S)
            D, E = ev.damage(to), ev.survival(to, level)
            rows.append({"alpha": a, "D": D, "E": E, "dD": D / Dm - 1, "dE": E / Em - 1,
                         "jaccard": len(S & M) / len(S | M), "dominates": D >= Dm and E >= Em,
                         "deficit": ev.attribute_deficit(to, level), "seconds": time.time() - t0})
        results.append({"build": spec["name"], "points": len(M) - 1, "manual": {"D": Dm, "E": Em,
                        "deficit": ev.attribute_deficit(tm, level)}, "outside_space": outside, "frontier": rows,
                        "dominated": any(r["dominates"] for r in rows)})
    text = []
    for r in results:
        text.append(f"{r['build']} ({r['points']} points): manual D={r['manual']['D']:.2f} E={r['manual']['E']:.0f} "
                    f"deficit={r['manual']['deficit']:.0f}" + (f" · manual nodes outside search space: {r['outside_space']}"
                                                               if r["outside_space"] else ""))
        for x in r["frontier"]:
            text.append(f"  a={x['alpha']}: D {x['dD']:+.0%} E {x['dE']:+.0%} overlap {x['jaccard']:.2f} "
                        f"deficit {x['deficit']:.0f}{'  DOMINATES manual' if x['dominates'] else ''} ({x['seconds']:.1f}s)")
        text.append(f"  => {'optimizer found a tree better in both proxies' if r['dominated'] else 'no dominating tree found'}")
    _out(args, {"results": results}, "\n".join(text))
    return 0


# ---- gems ---------------------------------------------------------------------------------
def _gem_id(snap, text: str, support: bool | None = None) -> str:
    if text in snap.gems:
        return text
    low = text.lower()
    hits = [g for g in snap.gems.values() if (g["name"] or "").lower() == low
            and (support is None or g["support"] == support)]
    if not hits:
        raise ValueError(f"no gem named '{text}' (try: python -m buildgen lookup \"{text}\")")
    return hits[0]["gameId"]


def cmd_gems(args) -> int:
    from .gems.rank import rank_supports
    from .gems.rules import check_skills, unlock_level
    snap = load_snapshot()
    if args.action == "bench":
        from .gems.rules import can_support
        files = sorted((ROOT / "corpus" / "imported_ok").glob("*.build"))
        seen, total, compat, unlocked, top5, top10, mech, rows = set(), 0, 0, 0, 0, 0, 0, []
        for f in files:
            b = json.loads(f.read_text(encoding="utf-8"))
            for sk in b.get("skills", []):
                act = snap.gems.get(sk["id"])
                for sup in sk.get("support_skills", []):
                    sid = sup if isinstance(sup, str) else sup["id"]
                    iv = (sup.get("level_interval") if isinstance(sup, dict) else None) or [1, 100]
                    key = (act["gameId"], sid, iv[0])
                    if key in seen:
                        continue
                    seen.add(key)
                    g = snap.gems[sid]
                    total += 1
                    ok, _ = can_support(g, act, [])
                    compat += ok
                    unlocked += unlock_level(g, snap) <= iv[0]
                    ranked = rank_supports(act["gameId"], snap, max(iv[0], unlock_level(g, snap)),
                                           include_lineage=bool(g.get("isLineage")))
                    scored = [r["id"] for r in ranked if not r["mechanic"]]
                    if sid in scored:
                        pos = scored.index(sid) + 1
                        top5 += pos <= 5
                        top10 += pos <= 10
                    else:
                        pos = None
                        mech += 1
                    rows.append({"skill": act["name"], "support": g["name"], "from_level": iv[0], "rank": pos})
        text = [f"{total} distinct support choices in {len(files)} known-good builds",
                f"  compatible with their skill: {compat}/{total}",
                f"  unlocked by the planned level: {unlocked}/{total}",
                f"  scored by the ranker: {total - mech}; of those in its top 5: {top5}, top 10: {top10}",
                f"  mechanic supports (the ranker gives no score; chosen for what they do): {mech}"]
        worst = sorted((r for r in rows if r["rank"]), key=lambda r: -r["rank"])[:8]
        if worst:
            text.append("  lowest-ranked choices: " + "; ".join(f"{r['support']} on {r['skill']} (#{r['rank']})"
                                                             for r in worst))
        _out(args, {"rows": rows}, "\n".join(text))
        return 0
    if args.action == "profile":
        from .gems.profile import suggest_profile
        path = Path(args.target)
        if path.suffix == ".build" and path.exists():
            skills = json.loads(path.read_text(encoding="utf-8")).get("skills", [])
        else:
            from .workspace.workspace import Workspace
            skills = Workspace(args.target).ir().get("skills", [])
        main = [_gem_id(snap, x.strip(), support=False) for x in (args.main or "").split(",") if x.strip()]
        prof = suggest_profile(skills, snap, main or None)
        _out(args, prof, json.dumps(prof, indent=1, ensure_ascii=False))
        return 0
    if args.action == "check":
        path = Path(args.target)
        weapons, schedule, bonus = None, None, 0
        if path.suffix == ".build" and path.exists():
            skills = json.loads(path.read_text(encoding="utf-8")).get("skills", [])
        else:
            from .workspace.workspace import Workspace
            ws = Workspace(args.target)
            skills = ws.ir().get("skills", [])
            prof = (ws.spec.get("profile") or {})
            weapons = prof.get("weapon_items")
            schedule = prof.get("spirit_schedule")
            bonus = prof.get("spirit_bonus", 0)
        findings = check_skills(skills, snap, weapons, schedule, bonus)
        if not (path.suffix == ".build" and path.exists()):
            from .optimize.profile_check import check_profile
            findings += check_profile(ws.spec, ws.ir(), snap)
        if weapons is None:
            findings.append({"severity": "info", "code": "not_checked", "where": "$.skills",
                             "message": "weapon types not checked (no spec profile.weapon_items)", "fix": ""})
        errors = [f for f in findings if f["severity"] == "error"]
        if not errors and not (path.suffix == ".build" and path.exists()):
            if "S2" in ws.state.get("pending", []):
                ws.clear_pending("S2", ws.current())
                findings.append({"severity": "info", "code": "iteration", "where": "state.json",
                                 "message": "skills/supports check passed: stage S2 done; next: render", "fix": ""})
        text = [f"{'OK' if not errors else 'FAILED'}: {len(errors)} error(s), "
                f"{sum(f['severity'] == 'warning' for f in findings)} warning(s)"]
        text += [f"  [{f['severity']}] {f['code']} at {f['where']}: {f['message']}" for f in findings]
        _out(args, {"ok": not errors, "findings": findings}, "\n".join(text))
        return 0 if not errors else 1
    # supports
    active = _gem_id(snap, args.target, support=False)
    existing = [_gem_id(snap, x.strip(), support=True) for x in (args.with_ or "").split(",") if x.strip()]
    types = json.loads(args.types) if args.types else None
    rows = rank_supports(active, snap, args.level, existing, types, args.speed_weight,
                         include_lineage=args.lineage)
    gem = snap.gems[active]
    text = [f"{gem['name']} (tier {gem.get('tier')}, from level {unlock_level(gem, snap)}) — "
            f"{len(rows)} compatible supports available at level {args.level}"
            + (f" alongside {', '.join(snap.gems[e]['name'] for e in existing)}" if existing else "")]
    text.append("estimated damage gain (I: from the support's stat ids; 'cond' = only under a condition):")
    for r in [r for r in rows if not r["mechanic"]][: args.top]:
        text.append(f"  {r['estimated_gain']:+6.1f}%  {r['name']:26} lvl {r['unlock']:2}"
                    + (f"  mana x{r['mana_multiplier']}%" if r["mana_multiplier"] else "")
                    + ("  cond" if r["effects"]["conditional"] else ""))
    mech = [r for r in rows if r["mechanic"]]
    text.append(f"mechanic supports (not scored, {len(mech)}): " + ", ".join(r["name"] for r in mech[: args.top * 2])
                + (" …" if len(mech) > args.top * 2 else ""))
    _out(args, {"skill": active, "supports": rows}, "\n".join(text))
    return 0


# ---- next -----------------------------------------------------------------------------------
def _next_after_render(slug, ws, v, vdir) -> dict:
    from .guide.render import guide_file_name, SLOTS
    ir = ws.ir(v)
    lang = ir["meta"].get("lang", "en")
    guide = vdir / guide_file_name(ir, lang)
    lint_path = vdir / "lint.json"
    prose_dir = f"builds/{slug}/versions/v{v}/prose"
    if not guide.exists() or not lint_path.exists() or guide.stat().st_mtime < (vdir / "ir.json").stat().st_mtime \
            or any(p.stat().st_mtime > guide.stat().st_mtime for p in (vdir / "prose").glob("*.md")):
        return {"stage": "S9", "action": "write prose slots, then render the guide",
                "slots": ", ".join(f"{s}{'*' if r else ''}" for s, r in SLOTS) + " (* = required)",
                "command": f"write {prose_dir}/<slot>.md in the user's language (docs/guide-style.md), "
                           f"then python -m buildgen guide {slug}"}
    lint = json.loads(lint_path.read_text(encoding="utf-8"))
    errors = [f for f in lint if f["severity"] == "error"]
    if errors:
        notes = any(f["slot"].startswith("ir:") for f in errors)
        return {"stage": "S9", "action": f"fix {len(errors)} lint error(s) in the prose"
                                         + (" and in skill notes of ir.json" if notes else ""),
                "command": f"read builds/{slug}/versions/v{v}/lint.json, edit {prose_dir}/*.md"
                           + (f" and the notes in builds/{slug}/versions/v{v}/ir.json, then python -m buildgen render "
                              f"{slug}" if notes else "") + f" ; then python -m buildgen guide {slug}"}
    review_path = vdir / "review.json"
    if not review_path.exists():
        return {"stage": "S10", "action": "independent review",
                "command": f"python -m buildgen review {slug} ; give review_packet.md to a reviewer "
                           "(subagent with prompts/roles/reviewer.md, or a fresh conversation), then "
                           f"python -m buildgen review {slug} --record <review.json>"}
    from .guide.review import open_findings
    review = json.loads(review_path.read_text(encoding="utf-8"))
    pending = open_findings(review)
    if pending:
        return {"stage": "S10", "action": f"address {len(pending)} open blocker/major review finding(s)",
                "command": f"fix them (bump if the IR changes), set each finding's status to fixed/rejected in "
                           f"builds/{slug}/versions/v{v}/review.json, re-render and re-run guide"}
    return {"stage": "done", "action": "deliver or iterate",
            "files": sorted(p.name for p in vdir.glob("*.build")) + [guide.name],
            "command": f"to change something: python -m buildgen bump {slug} --note '<what>' , "
                       "edit the new ir.json or prose, then render and guide"}


def cmd_next(args) -> int:
    from .workspace.workspace import Workspace, builds_dir
    ws = Workspace(args.slug)
    disc = builds_dir() / "_discovery" / args.slug / "preferences.json"
    if not ws.exists() and disc.exists():
        p = json.loads(disc.read_text(encoding="utf-8"))
        if p.get("last_recommendation"):
            step = {"stage": "S1a", "action": "the user picks one of the recommended concepts",
                    "command": f"python -m buildgen discover {args.slug} choose <rank> --name \"…\" --lang <lang>"}
        elif p.get("confirmed"):
            step = {"stage": "S1a", "action": "recommend", "command": f"python -m buildgen discover {args.slug} recommend"}
        else:
            step = {"stage": "S1a", "action": "ask the questions that move the ranking, then show the profile summary "
                                              "and get the user's confirmation",
                    "command": f"python -m buildgen discover {args.slug} elicit ; discover {args.slug} answer … ; "
                               f"discover {args.slug} show ; discover {args.slug} confirm --text \"<their reply>\""}
    elif not ws.exists():
        step = {"stage": "start", "action": "create the workspace",
                "command": f"if the user already knows the class/skill: python -m buildgen new {args.slug} --name … "
                           f"--ascendancy … --spec spec.json ; if not: python -m buildgen discover {args.slug} init "
                           f"--request \"<their words>\" ; to work on an existing file: python -m buildgen import "
                           f"<file.build> --slug {args.slug}"}
    else:
        v = ws.current()
        vdir = ws.version_dir(v) if v else None
        st = ws.state
        pending_fb = [e for e in ws.feedback if e.get("status", "pending") == "pending"]
        bis = (vdir / "bisect" / "state.json") if vdir else None
        bis_state = json.loads(bis.read_text(encoding="utf-8")) if bis and bis.exists() else None
        if pending_fb:
            step = {"stage": "S11", "action": f"{len(pending_fb)} pending feedback entr{'y' if len(pending_fb) == 1 else 'ies'}: "
                                              "show the effects to the user in plain words and confirm",
                    "command": f"python -m buildgen feedback {args.slug} list --pending ; after the user agrees: "
                               f"python -m buildgen feedback {args.slug} apply (or reject --id …)"}
        elif bis_state and not bis_state.get("done"):
            step = {"stage": "S7", "action": f"bisect round {bis_state['round']}: waiting for the user's import results",
                    "command": f"files in builds/{args.slug}/versions/v{v}/bisect/ ; then python -m buildgen bisect "
                               f"{args.slug} --report \"" + ",".join(f"{k}=ok|fail" for k in bis_state['meaning']) + "\""}
        elif "S2" in st.get("pending", []):
            step = {"stage": "S2", "action": "skills or supports changed: give new skills their supports and check",
                    "command": f"python -m buildgen gems supports \"<skill>\" --level N ; edit builds/{args.slug}/"
                               f"versions/v{v}/ir.json (skills[].supports) ; python -m buildgen gems check {args.slug}"}
        elif "S4" in st.get("pending", []):
            ch = ws.character
            step = {"stage": "S4", "action": "re-optimize the passive tree after the change",
                    "command": f"python -m buildgen optimize {args.slug}"
                               + (f"  (keeps the {ch['level']}-level character's allocated passives; stability "
                                  f"{(ws.spec.get('iteration') or {}).get('stability', 'high')})" if ch else ""),
                    "note": "needs spec.json with class and profile (docs/spec.md); show the user diff.md afterwards"}
        elif v and (ws.spec.get("respec") or {}).get("policy", "none") in ("points", "free") \
                and not ws.ir().get("eras"):
            step = {"stage": "S4", "action": "the spec asks for respecs but the current version has one tree",
                    "command": f"python -m buildgen respec-plan {args.slug} (show gain x gold to the user), then "
                               f"python -m buildgen optimize {args.slug}"}
        elif not v:
            sp = ws.spec
            if sp.get("class") and sp.get("profile"):
                step = {"stage": "S4", "action": "confirm the profile (kinds, types, weapons, requirements) with the user, "
                                                 "show the damage/defence trade-off, then build the tree",
                        "command": f"python -m buildgen optimize {args.slug} --pareto ; then python -m buildgen "
                                   f"optimize {args.slug} --alpha <chosen>"}
            else:
                step = {"stage": "S1", "action": "write spec.json (class, ascendancy, profile, objective; docs/spec.md)",
                        "command": f"edit builds/{args.slug}/spec.json, then python -m buildgen next {args.slug}"}
        elif not ws.ir().get("tree", {}).get("nodes") and ws.spec.get("class") and ws.spec.get("profile"):
            step = {"stage": "S4", "action": "the tree is empty: confirm the profile with the user, show the trade-off, "
                                             "build the tree",
                    "command": f"python -m buildgen optimize {args.slug} --pareto ; then python -m buildgen optimize "
                               f"{args.slug} --alpha <chosen>"}
        elif not (vdir / "report.json").exists():
            step = {"stage": "S7/S8", "action": "render and validate", "command": f"python -m buildgen render {args.slug}"}
        else:
            reports = json.loads((vdir / "report.json").read_text(encoding="utf-8"))
            bad = [name for name, r in reports.items() if not r["ok"]]
            if bad:
                step = {"stage": "S7", "action": "fix validation errors", "files": bad,
                        "command": f"read builds/{args.slug}/versions/v{v}/report.json, edit ir.json, "
                                   f"then python -m buildgen render {args.slug}"}
            elif ws.ir().get("ascendancy") and len(ws.ir()["tree"].get("ascendancy", [])) <= 1:
                step = {"stage": "S6", "action": "choose the ascendancy passives with the user (8 paid points, "
                                                 "allocation order = trial order)",
                        "command": f"python -m buildgen ascendancy {args.slug} ; then python -m buildgen ascendancy "
                                   f"{args.slug} --set \"…\" ; python -m buildgen render {args.slug}"}
            elif len(ws.ir().get("skills", [])) <= 1 and not any(sk.get("supports") for sk in ws.ir().get("skills", [])):
                step = {"stage": "S2", "action": "choose the skill set with the user (clear, single target, movement, "
                                                 "buffs), then supports",
                        "command": f"python -m buildgen bump {args.slug} --note 'skills' ; python -m buildgen gems "
                                   f"supports \"<skill>\" ; edit ir.json skills[] ; python -m buildgen gems check "
                                   f"{args.slug} ; python -m buildgen render {args.slug}"}
            else:
                step = _next_after_render(args.slug, ws, v, vdir)
    _out(args, step, "\n".join(f"{k}: {v}" for k, v in step.items()))
    return 0


# ---- package --------------------------------------------------------------------------------
EXCLUDE_DIRS = {".git", "builds", "__pycache__", ".pytest_cache", "dist", "cache"}
EXCLUDE_FILES = {"local.json"}


def cmd_package(args) -> int:
    out = Path(args.out) if args.out else ROOT / "dist" / f"poe2-buildgen-{__version__}.zip"
    out.parent.mkdir(parents=True, exist_ok=True)
    count = 0
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zf:
        for p in sorted(ROOT.rglob("*")):
            rel = p.relative_to(ROOT)
            if any(part in EXCLUDE_DIRS for part in rel.parts) or p.name in EXCLUDE_FILES or p.is_dir():
                continue
            if p.suffix in (".pyc",) or p.name.startswith(".stages"):
                continue
            zf.write(p, Path("poe2-buildgen") / rel)
            count += 1
    print(f"wrote {out} ({count} files)")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="buildgen", description="PoE2 build generator (see AGENTS.md)")
    ap.add_argument("--version", action="version", version=__version__)
    sub = ap.add_subparsers(dest="cmd", required=True)

    def add(name, fn, help_):
        p = sub.add_parser(name, help=help_)
        p.set_defaults(fn=fn)
        p.add_argument("--json", action="store_true", help="machine-readable output")
        return p

    add("selftest", cmd_selftest, "check Python, data snapshot and golden examples")
    from .cli_iterate import register as register_iteration, register_discover, register_pob, register_respec
    register_discover(add)
    from .cli_iterate import register_ascendancy, register_discover_eval, register_promote
    register_ascendancy(add)
    register_promote(add)
    register_discover_eval(add)
    register_iteration(add)
    register_respec(add)
    register_pob(add)
    p = add("ingest", cmd_ingest, "rebuild the data snapshot from a Path of Building PoE2 checkout")
    p.add_argument("--pob", required=True, help="path to a PathOfBuilding-PoE2 checkout")
    p.add_argument("--tree-version", default="1_0")
    p = add("import", cmd_import, "import an existing .build file into a workspace")
    p.add_argument("file")
    p.add_argument("--slug")
    p.add_argument("--lang", default="pt-BR", help="language of the build texts (default pt-BR)")
    p.add_argument("--canonical", action="store_true", help="regenerate texts instead of replaying them")
    p.add_argument("--spec", help="JSON file with the build spec (profile, objective, constraints); see docs/spec.md")
    p = add("new", cmd_new, "create an empty build workspace for a class/ascendancy")
    p.add_argument("slug", nargs="?")
    p.add_argument("--name", required=True)
    p.add_argument("--ascendancy", help="internal id, e.g. Warrior3 (see error message for the list)")
    p.add_argument("--class", dest="cls", help="class name when no ascendancy yet, e.g. Monk")
    p.add_argument("--lang", default="en")
    p.add_argument("--spec", help="JSON file with the build spec (profile, objective, constraints); see docs/spec.md")
    p = add("render", cmd_render, "emit .build files for a version and validate them")
    p.add_argument("slug")
    p.add_argument("--version", type=int)
    p.add_argument("--variants", help="comma list: full,by_level,tree_only")
    p.add_argument("--force", action="store_true")
    p = add("guide", cmd_guide, "render the guide (.md) of a version and lint its prose slots")
    p.add_argument("slug")
    p.add_argument("--version", type=int)
    p.add_argument("--names", help="language of skill/support/passive/ascendancy names in the guide (en, pt-BR); "
                                   "kept in ir.json meta.names; the .build files are not affected")
    p = add("review", cmd_review, "S10: write the review packet, or record a review.json")
    p.add_argument("slug")
    p.add_argument("--version", type=int)
    p.add_argument("--record", help="path of the reviewer's review.json to validate and store")
    p = add("validate", cmd_validate, "validate any .build file")
    p.add_argument("file")
    p = add("bump", cmd_bump, "start a new version as a copy of the current one")
    p.add_argument("slug")
    p.add_argument("--note", required=True)
    p = add("diff", cmd_diff, "show changes between two versions")
    p.add_argument("slug")
    p.add_argument("a", type=int)
    p.add_argument("b", type=int)
    p = add("lookup", cmd_lookup, "search passives and gems by name, id or stat text")
    p.add_argument("term")
    p.add_argument("--limit", type=int, default=30)
    p = add("classify", cmd_classify, "show how a mod line (or a passive) is understood")
    p.add_argument("text", nargs="?", default="")
    p.add_argument("--node", help="passive stringId instead of a text line")
    p = add("coverage", cmd_coverage, "how much passive text the classifier understands")
    p.add_argument("--classes", help="comma list, e.g. Warrior,Shadow (default: whole tree)")
    p.add_argument("--radius", type=int, default=22, help="max distance from the class start")
    p.add_argument("--build", help="a .build file or a workspace slug instead of a region")
    p.add_argument("--top", type=int, default=20)
    p = add("rules", cmd_rules, "test (and optionally apply) a file of proposed classifier rules")
    p.add_argument("file", help="JSON with any of: templates, subjects, conditions, scopes, state_patterns")
    p.add_argument("--apply", action="store_true", help="merge into buildgen/stats/vocab.json if nothing regresses")
    p.add_argument("--show", type=int, default=30)
    p = add("totals", cmd_totals, "sum the passive modifiers of a build (.build file or slug)")
    p.add_argument("build")
    p.add_argument("--stat", help="only stats containing this text")
    p = add("optimize", cmd_optimize, "optimize the passive tree from the workspace spec and write a new version")
    p.add_argument("slug")
    p.add_argument("--alpha", type=float, help="damage weight 0..1 (overrides spec objective)")
    p.add_argument("--budget", type=int, help="number of passive points (default: points at horizon.to_level)")
    p.add_argument("--time", type=float, default=20.0, help="seconds for local search (total)")
    p.add_argument("--pareto", action="store_true", help="only show the damage/survival trade-off; write nothing")
    p.add_argument("--stability", choices=["none", "low", "medium", "high"],
                   help="how much to keep the current tree (default: spec.iteration.stability or high)")
    p.add_argument("--fresh", action="store_true", help="ignore the current version: optimize from scratch")
    p.add_argument("--migrate", action="store_true",
                   help="respec the character now (character.json) to the endgame tree: 2 eras")
    p.add_argument("--ignore-character", action="store_true",
                   help="do not keep the character's allocated passives (only with a respec)")
    p = add("bench", cmd_bench, "compare the optimizer with hand-made routes (examples/benchmarks)")
    p.add_argument("--spec", help="one benchmark spec instead of all")
    p.add_argument("--time", type=float, default=10.0)
    p = add("gems", cmd_gems, "check a build's gems, or list/rank supports for a skill")
    p.add_argument("action", choices=["check", "supports", "bench", "profile"])
    p.add_argument("--main", help="profile: comma list of the main damaging skills (default: all non-persistent)")
    p.add_argument("target", nargs="?", default="", help="check: .build file or slug · supports: skill name or gem id")
    p.add_argument("--level", type=int, default=100, help="supports: character level")
    p.add_argument("--with", dest="with_", help="supports: comma list of supports already on the skill")
    p.add_argument("--types", help='supports: damage split JSON, e.g. {"physical":0.6,"fire":0.4}')
    p.add_argument("--speed-weight", type=float, default=1.0)
    p.add_argument("--top", type=int, default=12)
    p.add_argument("--lineage", action="store_true", help="supports: include lineage (unique) supports")
    p = add("next", cmd_next, "tell what to do next for a build workspace")
    p.add_argument("slug")
    p = add("package", cmd_package, "zip the generator for distribution (no personal builds)")
    p.add_argument("--out")

    args = ap.parse_args(argv)
    if sys.version_info < MIN_PY:
        print(f"buildgen needs Python >= {MIN_PY[0]}.{MIN_PY[1]}", file=sys.stderr)
        return 2
    try:
        return args.fn(args)
    except SnapshotError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    except Exception as e:  # noqa: BLE001 - surface readable errors to the driving AI
        from .workspace.workspace import WorkspaceError
        if isinstance(e, (WorkspaceError, FileNotFoundError, ValueError)):
            print(f"error: {e}", file=sys.stderr)
            return 2
        raise
