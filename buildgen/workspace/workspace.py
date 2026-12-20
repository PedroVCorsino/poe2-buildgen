"""One versioned workspace per build::

    <builds dir>/<slug>/     (``builds/`` in the repo, or ``$BUILDGEN_HOME`` when set)
      spec.json          what was asked (grows with the later pipeline stages)
      locks.json         accepted decisions a regeneration must not undo
      feedback.json      structured feedback log
      CHANGELOG.md
      versions/v<N>/
        ir.json          the BuildIR of this version (source of every output)
        *.build          rendered BuildPlanner files
        report.json      validation report
        diff.md          what changed from the previous version
        .stages.json     stage cache (input hashes)
"""
from __future__ import annotations

import json
import os
import re
import shutil
from pathlib import Path

from ..buildfile.emitter import VARIANTS, dumps_build, emit_build, file_name
from ..data import ROOT, load_snapshot
from ..model.ir import load_ir, save_ir, validate_ir
from ..validate.checks import validate_build
from .stages import Stage, StageCache

BUILDS_DIR = ROOT / "builds"          # default when BUILDGEN_HOME is not set
HOME_ENV = "BUILDGEN_HOME"


def builds_dir() -> Path:
    """Where workspaces live: ``$BUILDGEN_HOME`` when set (``~`` expanded, relative to the
    current directory), otherwise ``builds/`` in the repository. Read on every call, so the
    variable can point outside the clone (e.g. a folder that outlives it)."""
    home = os.environ.get(HOME_ENV, "").strip()
    if not home:
        return BUILDS_DIR
    return Path(home).expanduser().resolve()
CORPUS_DIR = ROOT / "corpus" / "imported_ok"
SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9\-]{0,63}$")


class WorkspaceError(RuntimeError):
    pass


def slugify(name: str) -> str:
    import unicodedata
    s = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    s = re.sub(r"[^a-zA-Z0-9]+", "-", s).strip("-").lower()
    return s[:64] or "build"


class Workspace:
    def __init__(self, slug: str, root: Path | None = None):
        if not SLUG_RE.match(slug):
            raise WorkspaceError(f"invalid slug '{slug}': use lowercase letters, digits and '-'")
        self.slug = slug
        self.path = (root if root is not None else builds_dir()) / slug

    # ---- creation ------------------------------------------------------------------------
    @classmethod
    def create(cls, slug: str, spec: dict, root: Path | None = None) -> "Workspace":
        ws = cls(slug, root)
        if ws.path.exists():
            raise WorkspaceError(f"workspace {ws.path} already exists")
        (ws.path / "versions").mkdir(parents=True)
        ws._write_json("spec.json", spec)
        ws._write_json("locks.json", {"nodes": [], "gems": [], "buttons": []})
        ws._write_json("feedback.json", [])
        (ws.path / "CHANGELOG.md").write_text(f"# {spec.get('name', slug)}\n", encoding="utf-8")
        return ws

    def exists(self) -> bool:
        return (self.path / "spec.json").exists()

    # ---- helpers -------------------------------------------------------------------------
    def _write_json(self, name: str, data) -> None:
        (self.path / name).write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")

    def read_json(self, name: str):
        return json.loads((self.path / name).read_text(encoding="utf-8"))

    @property
    def spec(self) -> dict:
        return self.read_json("spec.json")

    def versions(self) -> list[int]:
        vdir = self.path / "versions"
        if not vdir.exists():
            return []
        return sorted(int(p.name[1:]) for p in vdir.iterdir() if re.fullmatch(r"v\d+", p.name))

    def current(self) -> int | None:
        v = self.versions()
        return v[-1] if v else None

    def version_dir(self, version: int | None = None) -> Path:
        version = version or self.current()
        if version is None:
            raise WorkspaceError(f"{self.slug} has no versions yet")
        return self.path / "versions" / f"v{version}"

    def ir(self, version: int | None = None) -> dict:
        return load_ir(self.version_dir(version) / "ir.json")

    def changelog(self, line: str) -> None:
        with open(self.path / "CHANGELOG.md", "a", encoding="utf-8") as fh:
            fh.write(f"- {line}\n")

    # ---- iteration files (S11): locks, character, feedback, state ----------------------------
    def _json_or(self, name: str, default):
        p = self.path / name
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else default

    @property
    def locks(self) -> list[dict]:
        from ..iterate.locks import load_locks
        return load_locks(self._json_or("locks.json", {}))

    def save_locks(self, locks: list[dict]) -> None:
        self._write_json("locks.json", {"locks": locks})

    @property
    def character(self) -> dict | None:
        return self._json_or("character.json", None)

    def save_character(self, ch: dict) -> None:
        self._write_json("character.json", ch)

    @property
    def feedback(self) -> list[dict]:
        return self._json_or("feedback.json", [])

    def save_feedback(self, entries: list[dict]) -> None:
        self._write_json("feedback.json", entries)

    @property
    def state(self) -> dict:
        return self._json_or("state.json", {"pending": [], "by_stage": {}})

    def save_state(self, st: dict) -> None:
        self._write_json("state.json", st)

    def mark_pending(self, stages, ids=()) -> None:
        st = self.state
        for sg in stages:
            if sg and sg not in st["pending"]:
                st["pending"].append(sg)
            if sg:
                st.setdefault("by_stage", {}).setdefault(sg, [])
                st["by_stage"][sg] += [i for i in ids if i not in st["by_stage"][sg]]
        self.save_state(st)

    def clear_pending(self, stage: str, realized_in: int | None = None, tree_changes: str | None = None) -> list[str]:
        st = self.state
        ids = st.get("by_stage", {}).pop(stage, [])
        st["pending"] = [x for x in st["pending"] if x != stage]
        self.save_state(st)
        if realized_in and ids and stage in ("S2", "S4"):
            entries = self.feedback
            for e in entries:
                if e["id"] in ids:
                    e["realized_in"] = realized_in
                    if tree_changes:
                        e["tree_changes"] = tree_changes
            self.save_feedback(entries)
        return ids

    def version_spec(self, version: int | None = None) -> dict:
        p = self.version_dir(version) / "spec.json"
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else self.spec

    def character_prefix(self) -> tuple[list[str], dict, list[str]]:
        """(allocated nodes, attribute choices, problems) of the character, if any and if respec is 'none'."""
        from ..iterate.character import allocated_prefix, check_prefix
        ch = self.character
        if not ch or (self.spec.get("respec") or {}).get("policy", "none") != "none":
            return [], {}, []
        if int(ch["version"]) not in self.versions():
            return [], {}, [f"character follows v{ch['version']}, which does not exist"]
        snap = load_snapshot()
        followed = self.ir(int(ch["version"]))
        order, attrs = allocated_prefix(ch, followed, snap)
        start = (followed["tree"].get("start") or {}).get("sid") or snap.class_info(self.spec["class"])["start"]
        return order, attrs, check_prefix(order, start, snap)

    def apply_feedback(self, ids=None) -> dict:
        """Apply pending feedback entries: spec, locks, character, knowledge, and skill/support edits in a new
        version. Records the stages that must run again (state.json)."""
        from ..iterate.common import earliest
        from ..iterate.feedback import (add_mechanic, apply_effects_to_ir, apply_effects_to_spec, effect_stage,
                                        validate_entry)
        from ..iterate.character import make_character
        from ..iterate.locks import make_lock
        from ..iterate.common import today
        snap = load_snapshot()
        entries = self.feedback
        todo = [e for e in entries if e.get("status", "pending") == "pending" and (not ids or e["id"] in ids)]
        if not todo:
            raise WorkspaceError("no pending feedback to apply")
        problems = {e["id"]: validate_entry(e, snap) for e in todo}
        bad = {k: v for k, v in problems.items() if v}
        if bad:
            raise WorkspaceError("invalid feedback:\n" + "\n".join(f"  {k}: {'; '.join(v)}" for k, v in bad.items()))
        cur = self.current()
        if cur and not (self.version_dir(cur) / "spec.json").exists():
            shutil.copy(self.path / "spec.json", self.version_dir(cur) / "spec.json")
        spec, locks, lines, stages = self.spec, self.locks, [], {}
        ir_effects = []
        per_entry: dict[str, list[str]] = {}
        for e in todo:
            elines = per_entry.setdefault(e["id"], [])
            for f in e.get("effects", []):
                sg = effect_stage(f)
                if sg:
                    stages.setdefault(sg, []).append(e["id"])
                if f["type"] == "lock":
                    lk = make_lock(snap, locks, f["kind"], f["target"], f.get("mode", "keep"), f.get("value"),
                                   f.get("reason", e["text"]), e["id"])
                    elines.append(f"lock {lk['id']}: {lk['mode']} {lk['kind']} {f['target']}")
                elif f["type"] == "mechanic":
                    m = add_mechanic(f, self.slug, snap.commit)
                    elines.append(f"knowledge {m['id']}: {m['subject']} → {m['answer']} ({m['label']})")
                elif f["type"] == "character":
                    ch = make_character(snap, self.character, f.get("level"), f.get("version", cur),
                                        f.get("missing"), f.get("extra"))
                    self.save_character(ch)
                    elines.append(f"character: lvl {ch['level']} following v{ch['version']}")
                elif f["type"] in ("skill", "support"):
                    ir_effects.append(f)
                elif f["type"] == "note":
                    elines.append(f"note: {f['text']}")
                else:
                    elines += apply_effects_to_spec(spec, [f], snap)
            lines += elines
        new_version = None
        if ir_effects:
            if not cur:
                raise WorkspaceError("skill/support feedback needs an existing version")
            ir = json.loads(json.dumps(self.ir()))
            changes = apply_effects_to_ir(ir, ir_effects, snap)
            self._write_json("spec.json", spec)
            new_version = self.add_version(ir, "feedback " + ", ".join(e["id"] for e in todo))
            src = self.version_dir(cur) / "prose"
            if src.is_dir():
                shutil.copytree(src, self.version_dir(new_version) / "prose")
            lines += changes
            for e in todo:
                if any(f["type"] in ("skill", "support") for f in e.get("effects", [])):
                    per_entry[e["id"]] += changes
        self._write_json("spec.json", spec)
        self.save_locks(locks)
        for e in todo:
            e["status"] = "applied"
            e["applied_at"] = today()
            e["invalidates"] = earliest([effect_stage(f) for f in e.get("effects", [])])
            e["changes"] = per_entry.get(e["id"], [])
            if new_version and any(f["type"] in ("skill", "support") for f in e.get("effects", [])):
                e["applied_in"] = new_version
        self.save_feedback(entries)
        for sg, sids in stages.items():
            self.mark_pending([sg], sids)
        self.changelog(f"feedback applied: {', '.join(e['id'] for e in todo)}")
        return {"applied": [e["id"] for e in todo], "changes": lines, "pending": self.state["pending"],
                "new_version": new_version}

    # ---- versions ------------------------------------------------------------------------
    def add_version(self, ir: dict, note: str) -> int:
        problems = validate_ir(ir)
        if problems:
            raise WorkspaceError("IR is invalid:\n  " + "\n  ".join(problems))
        version = (self.current() or 0) + 1
        ir["meta"]["version"] = version
        if version > 1:
            ir["meta"]["parent_version"] = version - 1
        vdir = self.path / "versions" / f"v{version}"
        vdir.mkdir(parents=True)
        save_ir(ir, vdir / "ir.json")
        if (self.path / "spec.json").exists():
            # the spec this version was made with (iteration compares it with the current spec)
            shutil.copy(self.path / "spec.json", vdir / "spec.json")
        self.changelog(f"v{version}: {note}")
        return version

    def bump(self, note: str) -> int:
        """Start a new version as a copy of the current one (to be edited, then rendered). Prose is copied too."""
        old = self.current()
        ir = self.ir()
        v = self.add_version(json.loads(json.dumps(ir)), note)
        src = self.version_dir(old) / "prose"
        if src.is_dir():
            shutil.copytree(src, self.version_dir(v) / "prose")
        return v

    # ---- guide (S9) and review (S10) -------------------------------------------------------
    def _guide_input(self, version: int | None = None):
        from ..guide.render import GuideInput, load_prose
        vdir = self.version_dir(version)
        ir = load_ir(vdir / "ir.json")
        lang = ir["meta"].get("lang", "en")
        locale_dir = self.path / "locales"
        report_path = vdir / "report.json"
        validation = json.loads(report_path.read_text(encoding="utf-8")) if report_path.exists() else {}
        files = {}
        name_lang = lang if self._has_builtin(lang) else "en"
        for i, view in enumerate(self.era_views(ir, name_lang)):
            for v in ("full", "by_level"):
                fn = file_name(view, v, name_lang)
                if (vdir / fn).exists():
                    files[f"{v}#{i}" if ir.get("eras") else v] = fn
        spec = self.spec if (self.path / "spec.json").exists() else {}
        v_here = int(vdir.name[1:])
        revs = [e for e in self.feedback if e.get("status") == "applied"
                and not (e.get("invalidates") in ("S2", "S4") and not (e.get("realized_in") or e.get("applied_in")))
                and int(e.get("realized_in") or e.get("applied_in") or e.get("version") or 0) <= v_here]
        removed = set()
        if v_here > 1 and (self.path / "versions" / f"v{v_here - 1}").exists():
            prev = self.ir(v_here - 1)

            def ids(x):
                t = x["tree"]
                return ({n["sid"] for n in t.get("nodes", []) + t.get("weapon_set_nodes", []) + t.get("ascendancy", [])}
                        | {s["id"] for s in x.get("skills", [])}
                        | {sp["id"] for s in x.get("skills", []) for sp in s.get("supports", [])})
            removed = ids(prev) - ids(ir)
        return GuideInput(ir, load_snapshot(), lang, load_prose(vdir / "prose"), spec.get("profile"), files,
                          validation, locale_dir if (locale_dir / f"{lang}.json").exists() else None, revs, removed,
                          names=ir["meta"].get("names") or "en", names_dir=locale_dir)

    def set_guide_names(self, names: str, version: int | None = None) -> bool:
        """Choose the language of skill/passive/ascendancy names in the guide (``meta.names``; ``en`` = as in the
        data). Only the guide uses it: the .build files keep ids. Returns True if ir.json changed."""
        from ..guide.names import load_table
        load_table(names, self.path / "locales")          # fails early when there is no table for it
        vdir = self.version_dir(version)
        ir = load_ir(vdir / "ir.json")
        if (ir["meta"].get("names") or "en") == names:
            return False
        if names == "en":
            ir["meta"].pop("names", None)
        else:
            ir["meta"]["names"] = names
        save_ir(ir, vdir / "ir.json")
        return True

    def guide(self, version: int | None = None, names: str | None = None) -> dict:
        """Render the guide and lint its prose. Writes '<name> - guia.md' (localized) and lint.json.
        ``names`` (e.g. ``pt-BR``) switches the names in the guide to that language and keeps the choice."""
        from ..guide.lint import lint_prose
        from ..guide.render import guide_file_name, render_guide
        if names:
            self.set_guide_names(names, version)
        vdir = self.version_dir(version)
        gi = self._guide_input(version)
        (vdir / "prose").mkdir(exist_ok=True)
        name = guide_file_name(gi.ir, gi.lang, gi.locale_dir)
        (vdir / name).write_text(render_guide(gi), encoding="utf-8")
        findings = [f.to_dict() for f in lint_prose(gi)]
        (vdir / "lint.json").write_text(json.dumps(findings, ensure_ascii=False, indent=1), encoding="utf-8")
        errors = sum(f["severity"] == "error" for f in findings)
        if not errors and "S9" in self.state.get("pending", []) and version in (None, self.current()):
            self.clear_pending("S9", self.current())
        return {"version": vdir.name, "guide": name, "errors": errors, "warnings": len(findings) - errors,
                "findings": findings}

    def review_packet(self, version: int | None = None) -> Path:
        from ..guide.review import build_packet
        from ..guide.render import guide_file_name
        vdir = self.version_dir(version)
        gi = self._guide_input(version)
        guide_path = vdir / guide_file_name(gi.ir, gi.lang, gi.locale_dir)
        if not guide_path.exists():
            raise WorkspaceError("render the guide first: python -m buildgen guide " + self.slug)
        lint = json.loads((vdir / "lint.json").read_text(encoding="utf-8")) if (vdir / "lint.json").exists() else []
        spec = self.spec if (self.path / "spec.json").exists() else {}
        out = vdir / "review_packet.md"
        out.write_text(build_packet(gi.ir, gi.snap, spec, guide_path.read_text(encoding="utf-8"), gi.validation,
                                    lint), encoding="utf-8")
        return out

    def record_review(self, review: dict, version: int | None = None) -> Path:
        from ..guide.review import validate_review
        problems = validate_review(review)
        if problems:
            raise WorkspaceError("review.json is invalid:\n  " + "\n  ".join(problems))
        out = self.version_dir(version) / "review.json"
        out.write_text(json.dumps(review, ensure_ascii=False, indent=1), encoding="utf-8")
        self.changelog(f"{self.version_dir(version).name}: review recorded ({review['verdict']}, "
                       f"{len(review['findings'])} finding(s))")
        return out

    # ---- render + validate ---------------------------------------------------------------
    def render(self, version: int | None = None, variants: tuple = ("full", "by_level"),
               force: bool = False) -> dict:
        vdir = self.version_dir(version)
        ir_path = vdir / "ir.json"
        ir = load_ir(ir_path)
        snap = load_snapshot()
        cache = StageCache(vdir / ".stages.json")
        locale_dir = self.path / "locales"
        lang = ir["meta"].get("lang", "en")

        name_lang = lang if self._has_builtin(lang) else "en"
        views = self.era_views(ir, name_lang)
        outputs = {(i, v): vdir / file_name(view, v, name_lang) for i, view in enumerate(views) for v in variants}
        for v in variants:
            if v not in VARIANTS:
                raise WorkspaceError(f"unknown variant {v}")
        locale_inputs = [p for p in [locale_dir / f"{lang}.json"] if p.exists()]
        emit_stage = Stage("emit", inputs=[ir_path, *locale_inputs],
                           params={"variants": list(variants), "snapshot": snap.commit},
                           outputs=list(outputs.values()))

        def do_emit():
            for (i, v), out in outputs.items():
                out.write_text(dumps_build(emit_build(views[i], v, locale_dir=locale_dir if locale_inputs else None)),
                               encoding="utf-8")
            return [o.name for o in outputs.values()]

        emitted, _ = cache.run(emit_stage, do_emit, force)

        report_path = vdir / "report.json"
        lock_inputs = [p for p in [self.path / "locks.json"] if p.exists()]
        val_stage = Stage("validate", inputs=list(outputs.values()) + sorted(CORPUS_DIR.glob("*.build")) + lock_inputs,
                          params={"snapshot": snap.commit}, outputs=[report_path])

        def do_validate():
            from ..iterate.locks import check_locks
            reports = {}
            lock_findings = check_locks(ir, self.locks, snap)
            for (i, v), out in outputs.items():
                rep = validate_build(json.loads(out.read_text(encoding="utf-8")), snap,
                                     corpus_dir=CORPUS_DIR, filename=out.name)
                for f in lock_findings:
                    rep.add(f["severity"], f["code"], f["where"], f["message"], f["fix"])
                reports[out.name] = rep.to_dict()
            report_path.write_text(json.dumps(reports, ensure_ascii=False, indent=1), encoding="utf-8")
            return {name: r["ok"] for name, r in reports.items()}

        validated, result = cache.run(val_stage, do_validate, force)
        if version is None or version == self.current():
            prev = (version or self.current()) - 1
            if prev >= 1:
                (vdir / "diff.md").write_text(diff_versions(self.ir(prev), ir, self.diff_context()), encoding="utf-8")
        return {"version": vdir.name, "emitted": emitted, "validated": validated,
                "files": [o.name for o in outputs.values()], "ok": result}

    @staticmethod
    def era_views(ir: dict, lang: str) -> list[dict]:
        """One IR per era (each emitted as its own .build files), or [ir] when there are no eras."""
        if not ir.get("eras"):
            return [ir]
        from ..buildfile.locale import Locale
        from ..optimize.eras import era_ir
        loc = Locale(lang)
        return [era_ir(ir, i, loc.t("era.label", n=e["id"], a=e["levels"][0], b=e["levels"][1]))
                for i, e in enumerate(ir["eras"])]

    def diff_context(self) -> dict:
        ch = self.character
        return {"spec": self.spec if (self.path / "spec.json").exists() else {},
                "character_level": int(ch["level"]) if ch else None}

    @staticmethod
    def _has_builtin(lang: str) -> bool:
        from ..buildfile.locale import available_languages
        return lang in available_languages()


def user_defaults() -> dict:
    """profile/local.json (not committed): the user's standing preferences, applied to new specs."""
    p = ROOT / "profile" / "local.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def apply_user_defaults(spec: dict) -> dict:
    d = user_defaults()
    if not d:
        return spec
    spec.setdefault("lang", d.get("lang", "en"))
    cons = spec.setdefault("constraints", {})
    cons["banned_mechanics"] = sorted(set(cons.get("banned_mechanics") or []) | set(d.get("banned_mechanics") or []))
    dd = d.get("defaults") or {}
    spec.setdefault("horizon", {"mode": dd.get("horizon", "full"), "to_level": 96})
    spec.setdefault("respec", {"policy": dd.get("respec", "none")})
    if d.get("input"):
        spec.setdefault("input", d["input"])
    return spec


def tree_proxies(snap, spec: dict, sids) -> dict | None:
    """Heuristic damage/survival proxies (I) of a set of passives under a spec (None without class/profile)."""
    if not spec.get("class") or not spec.get("profile"):
        return None
    from ..optimize.model import Evaluator, Profile, add_into, load_model, node_features
    model = load_model()
    prof = Profile.from_dict(spec["profile"])
    t: dict = {}
    for sid in sids:
        if sid in snap.nodes:
            t = add_into(t, node_features(snap.nodes[sid], prof, model))
    level = int((spec.get("horizon") or {}).get("to_level", 96))
    obj = spec.get("objective") or {}
    from ..optimize.model import ARCHETYPE_ALPHA
    alpha = obj.get("alpha") or ARCHETYPE_ALPHA.get(obj.get("archetype", "balanced"), 0.5)
    ev = Evaluator(snap, prof, spec["class"], alpha, model)
    return {"damage": ev.damage(t), "survival": ev.survival(t, level), "score": ev.score(t, level)}


def diff_versions(old: dict, new: dict, context: dict | None = None) -> str:
    """Readable change list between two IRs: passives out/in with level, level shifts, attribute choices,
    changes up to the character's level, model proxies under the current spec, ascendancy, skills, supports."""
    context = context or {}
    try:
        snap = load_snapshot()
        gname = lambda gid: (snap.gems.get(gid) or {}).get("name") or gid  # noqa: E731
        nname = lambda sid: (snap.nodes.get(sid) or {}).get("name") or sid  # noqa: E731
    except Exception:  # noqa: BLE001 - names are cosmetic
        snap = None
        gname = nname = lambda x: x  # noqa: E731
    on, nn = old["tree"].get("nodes", []), new["tree"].get("nodes", [])
    o_by, n_by = {n["sid"]: n for n in on}, {n["sid"]: n for n in nn}
    out_nodes = [n for n in on if n["sid"] not in n_by]
    in_nodes = [n for n in nn if n["sid"] not in o_by]
    relevel = [(n, o_by[n["sid"]]) for n in nn if n["sid"] in o_by and n.get("level") != o_by[n["sid"]].get("level")]
    reattr = [(n, o_by[n["sid"]]) for n in nn if n["sid"] in o_by and n.get("attr") != o_by[n["sid"]].get("attr")]
    lines = [f"# v{old['meta'].get('version')} → v{new['meta'].get('version')}", "", "## Summary", ""]
    summary = [f"- Passives: {len(out_nodes)} out, {len(in_nodes)} in"]
    if relevel:
        shifts = [int(n.get("level") or 0) - int(o.get("level") or 0) for n, o in relevel]
        summary[-1] += (f"; {len(relevel)} change level ({sum(1 for x in shifts if x < 0)} earlier, "
                        f"{sum(1 for x in shifts if x > 0)} later, at most {max(map(abs, shifts))} level(s))")
    first_change = next((i for i, (a, b) in enumerate(zip(on, nn)) if a["sid"] != b["sid"] or a.get("attr") != b.get("attr")),
                        None if len(on) == len(nn) else min(len(on), len(nn)))
    if first_change is not None and first_change < len(nn):
        summary.append(f"- First difference in the allocation order: point {first_change + 1} "
                       f"(lvl {nn[first_change].get('level', '?')})")
    L = context.get("character_level")
    if L:
        pre_o = [(n["sid"], n.get("attr"), n.get("level")) for n in on if int(n.get("level") or 0) <= L]
        pre_n = [(n["sid"], n.get("attr"), n.get("level")) for n in nn if int(n.get("level") or 0) <= L]
        changed = sum(1 for a, b in zip(pre_o, pre_n) if a != b) + abs(len(pre_o) - len(pre_n))
        summary.append(f"- Up to the character's level ({L}): {changed} change(s)"
                       + (" — nothing you already allocated changes" if not changed else " — CHECK: already allocated"))
    if reattr:
        summary.append(f"- Attribute choices changed: {len(reattr)}")
    spec = context.get("spec") or {}
    if snap is not None:
        po = tree_proxies(snap, spec, [n["sid"] for n in on])
        pn = tree_proxies(snap, spec, [n["sid"] for n in nn])
        if po and pn:
            summary.append(f"- Model proxies under the current spec (I): damage {po['damage']:.2f} → {pn['damage']:.2f} "
                           f"({pn['damage'] / po['damage'] - 1:+.0%}), survival {po['survival']:.0f} → "
                           f"{pn['survival']:.0f} ({pn['survival'] / po['survival'] - 1:+.0%})")
    lines += summary + [""]

    def table(rows):
        return ["| # | lvl | Passive | Phase |", "|---|---|---|---|"] + [
            f"| {n.get('order', '')} | {n.get('level', '')} | {nname(n['sid'])} | {n.get('phase', '')} |" for n in rows]

    if out_nodes:
        lines += ["## Passives out", ""] + table(out_nodes) + [""]
    if in_nodes:
        lines += ["## Passives in", ""] + table(in_nodes) + [""]
    if relevel:
        lines += ["## Level changes", ""]
        if len(relevel) <= 15:
            lines += [f"- {nname(n['sid'])}: lvl {o.get('level')} → {n.get('level')}" for n, o in relevel]
        else:
            by: dict[int, list] = {}
            for n, o in relevel:
                by.setdefault(int(n.get("level") or 0) - int(o.get("level") or 0), []).append(n)
            for d in sorted(by):
                names = [nname(n["sid"]) for n in by[d]]
                lines.append(f"- {d:+d} level(s): {len(names)} passive(s) ({', '.join(names[:6])}{'…' if len(names) > 6 else ''})")
        lines.append("")
    if reattr:
        lines += ["## Attribute choices", ""] + [f"- {nname(n['sid'])} (point {n.get('order')}): {o.get('attr')} → {n.get('attr')}"
                                                 for n, o in reattr] + [""]
    ow = {(w["set"], w["sid"]) for w in old["tree"].get("weapon_set_nodes", [])}
    nw = {(w["set"], w["sid"]) for w in new["tree"].get("weapon_set_nodes", [])}
    if ow != nw:
        lines += ["## Weapon set passives", ""] + [f"- set {k}: + {nname(x)}" for k, x in sorted(nw - ow)] + \
                 [f"- set {k}: − {nname(x)}" for k, x in sorted(ow - nw)] + [""]
    o_asc = [n["sid"] for n in old["tree"].get("ascendancy", [])]
    n_asc = [n["sid"] for n in new["tree"].get("ascendancy", [])]
    if o_asc != n_asc:
        lines.append("## Ascendancy")
        lines += [f"- added {nname(x)}" for x in n_asc if x not in o_asc] + \
                 [f"- removed {nname(x)}" for x in o_asc if x not in n_asc]
        if set(o_asc) == set(n_asc):
            lines.append("- same nodes, different order")
        lines.append("")
    o_sk = {s["id"]: s for s in old.get("skills", [])}
    n_sk = {s["id"]: s for s in new.get("skills", [])}
    sk_lines = ([f"- added skill {gname(k)}" for k in n_sk if k not in o_sk]
                + [f"- removed skill {gname(k)}" for k in o_sk if k not in n_sk])
    for k in [x for x in n_sk if x in o_sk]:
        a, b = o_sk[k], n_sk[k]
        if a.get("levels") != b.get("levels"):
            sk_lines.append(f"- {gname(k)}: levels {a.get('levels')} → {b.get('levels')}")
        if (a.get("note") or "")[:20] != (b.get("note") or "")[:20]:
            sk_lines.append(f"- {gname(k)}: note/button changed")
        sa = {(s["id"], tuple(s.get("levels") or ())) for s in a.get("supports", [])}
        sb = {(s["id"], tuple(s.get("levels") or ())) for s in b.get("supports", [])}
        for x in sorted(sb - sa):
            sk_lines.append(f"- {gname(k)}: + {gname(x[0])} {list(x[1]) or ''}")
        for x in sorted(sa - sb):
            sk_lines.append(f"- {gname(k)}: − {gname(x[0])} {list(x[1]) or ''}")
    if sk_lines:
        lines += ["## Skills", ""] + sk_lines + [""]
    if len(lines) <= 5 + len(summary):
        lines.append("No changes in passives, ascendancy or skills.")
    return "\n".join(lines).rstrip() + "\n"


def remove_workspace(slug: str, root: Path | None = None) -> None:
    shutil.rmtree((root if root is not None else builds_dir()) / slug)
