"""One versioned workspace per build::

    builds/<slug>/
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
import re
import shutil
from pathlib import Path

from ..buildfile.emitter import VARIANTS, dumps_build, emit_build, file_name
from ..data import ROOT, load_snapshot
from ..model.ir import load_ir, save_ir, validate_ir
from ..validate.checks import validate_build
from .stages import Stage, StageCache

BUILDS_DIR = ROOT / "builds"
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
    def __init__(self, slug: str, root: Path = BUILDS_DIR):
        if not SLUG_RE.match(slug):
            raise WorkspaceError(f"invalid slug '{slug}': use lowercase letters, digits and '-'")
        self.slug = slug
        self.path = root / slug

    # ---- creation ------------------------------------------------------------------------
    @classmethod
    def create(cls, slug: str, spec: dict, root: Path = BUILDS_DIR) -> "Workspace":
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
        for v in ("full", "by_level"):
            fn = file_name(ir, v, lang if self._has_builtin(lang) else "en")
            if (vdir / fn).exists():
                files[v] = fn
        spec = self.spec if (self.path / "spec.json").exists() else {}
        return GuideInput(ir, load_snapshot(), lang, load_prose(vdir / "prose"), spec.get("profile"), files,
                          validation, locale_dir if (locale_dir / f"{lang}.json").exists() else None)

    def guide(self, version: int | None = None) -> dict:
        """Render the guide and lint its prose. Writes '<name> - guia.md' (localized) and lint.json."""
        from ..guide.lint import lint_prose
        from ..guide.render import guide_file_name, render_guide
        vdir = self.version_dir(version)
        gi = self._guide_input(version)
        (vdir / "prose").mkdir(exist_ok=True)
        name = guide_file_name(gi.ir, gi.lang, gi.locale_dir)
        (vdir / name).write_text(render_guide(gi), encoding="utf-8")
        findings = [f.to_dict() for f in lint_prose(gi)]
        (vdir / "lint.json").write_text(json.dumps(findings, ensure_ascii=False, indent=1), encoding="utf-8")
        errors = sum(f["severity"] == "error" for f in findings)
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

        outputs = {v: vdir / file_name(ir, v, lang if (self._has_builtin(lang)) else "en") for v in variants}
        for v in variants:
            if v not in VARIANTS:
                raise WorkspaceError(f"unknown variant {v}")
        locale_inputs = [p for p in [locale_dir / f"{lang}.json"] if p.exists()]
        emit_stage = Stage("emit", inputs=[ir_path, *locale_inputs],
                           params={"variants": list(variants), "snapshot": snap.commit},
                           outputs=list(outputs.values()))

        def do_emit():
            for v, out in outputs.items():
                out.write_text(dumps_build(emit_build(ir, v, locale_dir=locale_dir if locale_inputs else None)),
                               encoding="utf-8")
            return [o.name for o in outputs.values()]

        emitted, _ = cache.run(emit_stage, do_emit, force)

        report_path = vdir / "report.json"
        val_stage = Stage("validate", inputs=list(outputs.values()) + sorted(CORPUS_DIR.glob("*.build")),
                          params={"snapshot": snap.commit}, outputs=[report_path])

        def do_validate():
            reports = {}
            for v, out in outputs.items():
                rep = validate_build(json.loads(out.read_text(encoding="utf-8")), snap,
                                     corpus_dir=CORPUS_DIR, filename=out.name)
                reports[out.name] = rep.to_dict()
            report_path.write_text(json.dumps(reports, ensure_ascii=False, indent=1), encoding="utf-8")
            return {name: r["ok"] for name, r in reports.items()}

        validated, result = cache.run(val_stage, do_validate, force)
        if version is None or version == self.current():
            prev = (version or self.current()) - 1
            if prev >= 1:
                (vdir / "diff.md").write_text(diff_versions(self.ir(prev), ir), encoding="utf-8")
        return {"version": vdir.name, "emitted": emitted, "validated": validated,
                "files": [o.name for o in outputs.values()], "ok": result}

    @staticmethod
    def _has_builtin(lang: str) -> bool:
        from ..buildfile.locale import available_languages
        return lang in available_languages()


def diff_versions(old: dict, new: dict) -> str:
    """Human-readable change list between two IRs (nodes, ascendancy, skills, supports)."""
    def sids(ir, sec):
        return [n["sid"] for n in ir["tree"].get(sec, [])]

    try:
        snap = load_snapshot()
        gname = lambda gid: (snap.gems.get(gid) or {}).get("name") or gid  # noqa: E731
        nname = lambda sid: (snap.nodes.get(sid) or {}).get("name") or sid  # noqa: E731
    except Exception:  # noqa: BLE001 - names are cosmetic
        gname = nname = lambda x: x  # noqa: E731
    lines = [f"# v{old['meta'].get('version')} → v{new['meta'].get('version')}", ""]
    o_nodes, n_nodes = sids(old, "nodes"), sids(new, "nodes")
    added = [s for s in n_nodes if s not in o_nodes]
    removed = [s for s in o_nodes if s not in n_nodes]
    lines.append(f"## Tree: +{len(added)} / -{len(removed)} nodes")
    lines += [f"- added {nname(s)} (`{s}`)" for s in added] + [f"- removed {nname(s)} (`{s}`)" for s in removed]
    common = [s for s in n_nodes if s in o_nodes]
    moved = [s for s in common if o_nodes.index(s) != n_nodes.index(s)]
    if moved:
        lines.append(f"- {len(moved)} node(s) changed position in the allocation order")
    o_lv = {n["sid"]: n.get("level") for n in old["tree"]["nodes"]}
    relevel = [n for n in new["tree"]["nodes"] if n["sid"] in o_lv and o_lv[n["sid"]] != n.get("level")]
    if relevel:
        lines.append(f"- {len(relevel)} node(s) changed level")
    o_by = {n["sid"]: n for n in old["tree"]["nodes"]}
    retext = [n for n in new["tree"]["nodes"] if n["sid"] in o_by
              and any(o_by[n["sid"]].get(k) != n.get(k) for k in ("note", "attr", "phase"))]
    if retext:
        lines.append(f"- {len(retext)} node(s) changed note, attribute choice or phase: "
                     + ", ".join(nname(n["sid"]) for n in retext[:10]) + ("…" if len(retext) > 10 else ""))
    o_asc, n_asc = sids(old, "ascendancy"), sids(new, "ascendancy")
    if o_asc != n_asc:
        lines.append("## Ascendancy")
        lines += [f"- added `{s}`" for s in n_asc if s not in o_asc] + [f"- removed `{s}`" for s in o_asc if s not in n_asc]
    o_sk = {s["id"]: s for s in old.get("skills", [])}
    n_sk = {s["id"]: s for s in new.get("skills", [])}
    sk_lines = ([f"- added skill {gname(k)}" for k in n_sk if k not in o_sk]
                + [f"- removed skill {gname(k)}" for k in o_sk if k not in n_sk])
    for k in n_sk.keys() & o_sk.keys():
        a, b = o_sk[k], n_sk[k]
        if a.get("levels") != b.get("levels"):
            sk_lines.append(f"- {gname(k)}: levels {a.get('levels')} → {b.get('levels')}")
        sa = {(s["id"], tuple(s.get("levels") or ())) for s in a.get("supports", [])}
        sb = {(s["id"], tuple(s.get("levels") or ())) for s in b.get("supports", [])}
        for s in sorted(sb - sa):
            sk_lines.append(f"- {gname(k)}: + {gname(s[0])} {list(s[1]) or ''}")
        for s in sorted(sa - sb):
            sk_lines.append(f"- {gname(k)}: − {gname(s[0])} {list(s[1]) or ''}")
    if sk_lines:
        lines.append("## Skills")
        lines += sk_lines

    return "\n".join(lines) + "\n"


def remove_workspace(slug: str, root: Path = BUILDS_DIR) -> None:
    shutil.rmtree(root / slug)
