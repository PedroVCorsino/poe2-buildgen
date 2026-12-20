"""S9 — guide renderer.

The guide is a Markdown file built from two kinds of parts:

* generated parts: every table and list that restates the build (ascendancy, skills, tree phases, sums,
  attributes, gear notes, files, node-by-node appendix). They are computed from the IR and the snapshot, so they
  cannot disagree with the .build files.
* prose slots: explanation written by the agent in ``versions/vN/prose/<slot>.md`` (how the build works,
  rotation, risks...). The renderer only places them; ``guide.lint`` checks them.

A missing required slot renders as a visible TODO marker and makes the lint fail, so an unfinished guide is never
delivered silently.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from ..buildfile.emitter import DEFAULT_TRIAL_LEVELS, file_name
from ..buildfile.locale import Locale
from ..data import Snapshot
from ..gems.profile import requirements_from_gems
from ..model.ir import GAMEPAD_BUTTONS, button_conflicts, gamepad_combo, normalize_button, skill_button
from ..optimize.model import Profile, load_model, node_features, phase_key
from ..stats.coverage import totals
from .names import Names

ATTR_NAMES = {"Strength": "str", "Dexterity": "dex", "Intelligence": "int"}
ATTR_SHORT = {"str": "Str", "dex": "Dex", "int": "Int"}

# Slots the agent writes. required=True -> missing slot is a lint error.
SLOTS = [
    ("summary", True),
    ("how_it_works", True),
    ("ascendancy", False),
    ("rotation", True),
    ("checkpoints", False),
    ("tree", False),
    ("defense", False),
    ("resources", False),
    ("gear", False),
    ("risks", True),
    ("optional", False),
]
SLOT_IDS = [s for s, _ in SLOTS]
REQUIRED_SLOTS = {s for s, req in SLOTS if req}

PROSE_MARK = "<!-- PROSE:{slot} -->"
GEN_START = "<!-- GEN:{part} -->"
GEN_END = "<!-- /GEN -->"
TODO_MARK = "> **TODO ({slot})** — {text}"


CLOSE_TAG_RE = re.compile(r"</[a-z]+>")


def strip_markup(text: str) -> str:
    """In-game markup to Markdown: <b>{x} -> **x**, <red>{x} -> x (nested allowed).

    The in-game markup has no closing tags. HTML-style closers written by hand (``<b>{x}</b>``) are dropped,
    so they do not leak into the guide."""
    text = CLOSE_TAG_RE.sub("", text)
    prev = None
    while prev != text:
        prev = text
        text = re.sub(r"<b>\{([^{}]*)\}", r"**\1**", text)
        text = re.sub(r"<[a-z]+>\{([^{}]*)\}", r"\1", text)
    return text


def _cell(text: str) -> str:
    return strip_markup(text or "").replace("|", "\\|").replace("\n", " ").strip()


def _table(header: list[str], rows: list[list]) -> list[str]:
    out = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    out += ["| " + " | ".join(str(c) for c in r) + " |" for r in rows]
    return out


def _cond_text(c) -> str:
    """Readable condition: {'target': 'heavy_stunned_enemies'} -> 'heavy stunned enemies'."""
    if isinstance(c, dict):
        vals = [_cond_text(v) for k, v in c.items() if k not in ("kind",)]
        if c.get("kind"):
            vals.insert(0, str(c["kind"]))
        return " ".join(v for v in vals if v)
    if isinstance(c, (list, tuple)):
        return ", ".join(_cond_text(v) for v in c)
    return str(c).replace("_", " ")


def _fmt_num(x: float) -> str:
    if abs(x - round(x)) < 1e-9:
        return str(int(round(x)))
    return f"{x:.2f}".rstrip("0").rstrip(".")


@dataclass
class GuideInput:
    ir: dict
    snap: Snapshot
    lang: str = "en"
    prose: dict = field(default_factory=dict)          # slot -> markdown
    profile: dict | None = None                         # spec profile (optional: enables sums by feature)
    files: dict = field(default_factory=dict)           # variant -> file name
    validation: dict = field(default_factory=dict)      # file name -> report dict
    locale_dir: Path | None = None
    revisions: list = field(default_factory=list)       # applied feedback entries (feedback.json)
    removed: set = field(default_factory=set)           # passives/gems the previous version had and this one lacks
    names: str = "en"                                   # language of skill/passive/ascendancy names (guide.names)
    names_dir: Path | None = None                       # workspace dir with names.<lang>.json overrides


def load_prose(prose_dir: Path) -> dict:
    out = {}
    if prose_dir.is_dir():
        for p in sorted(prose_dir.glob("*.md")):
            out[p.stem] = p.read_text(encoding="utf-8").strip()
    return out


class GuideRenderer:
    def __init__(self, gi: GuideInput):
        self.gi, self.ir, self.snap = gi, gi.ir, gi.snap
        self.loc = Locale(gi.lang, gi.locale_dir)
        self.model = load_model()
        self.nodes = self.ir["tree"]["nodes"]
        self.ws_nodes = self.ir["tree"].get("weapon_set_nodes", [])
        self.asc_id = self.ir.get("ascendancy")
        self.asc = self.snap.ascendancies.get(self.asc_id or "", {})
        self.cls_name = self.asc.get("class") or self.ir["meta"].get("class") or ""
        self.names = Names(gi.names, gi.names_dir)
        self.cls_label = self.names.cls(self.cls_name)
        self.asc_label = self.names.ascendancy(self.asc["name"]) if self.asc.get("name") else ""

    # ---- helpers -------------------------------------------------------------------------------
    def t(self, key: str, **kw) -> str:
        return self.loc.t("guide." + key, **kw)

    def node_name(self, sid: str) -> str:
        en = (self.snap.nodes.get(sid) or {}).get("name")
        return self.names.passive(en) if en else sid

    def node_effect(self, sid: str) -> str:
        n = self.snap.nodes.get(sid) or {}
        return "; ".join(s.replace("\n", "; ") for s in n.get("stats", []))

    def is_big(self, sid: str) -> bool:
        return (self.snap.nodes.get(sid) or {}).get("kind") in ("notable", "keystone")

    def gem_name(self, gid: str) -> str:
        en = (self.snap.gems.get(gid) or {}).get("name")
        return self.names.gem(en) if en else gid

    def node_level(self, i: int, n: dict) -> int:
        return int(n.get("level") or (i + 2))

    def phases(self) -> list[tuple[str, list[tuple[int, dict]]]]:
        """[(phase label, [(index, node), ...]), ...] in allocation order."""
        out: list[tuple[str, list]] = []
        for i, n in enumerate(self.nodes):
            label = n.get("phase") or self.loc.t(phase_key(self.node_level(i, n), self.model))
            if not out or out[-1][0] != label:
                out.append((label, []))
            out[-1][1].append((i, n))
        return out

    def prose(self, slot: str) -> list[str]:
        text = (self.gi.prose.get(slot) or "").strip()
        if text:
            return [PROSE_MARK.format(slot=slot), text, ""]
        if slot in REQUIRED_SLOTS:
            return [PROSE_MARK.format(slot=slot), TODO_MARK.format(slot=slot, text=self.t("todo." + slot)), ""]
        return []

    def gen(self, part: str, lines: list[str]) -> list[str]:
        return [GEN_START.format(part=part), *lines, GEN_END, ""]

    # ---- sections ------------------------------------------------------------------------------
    def header(self) -> list[str]:
        meta = self.ir["meta"]
        title = self.t("title", name=meta["name"], cls=self.cls_label, asc=self.asc_label or "-")
        lines = [f"# {title}", ""]
        lines += self.prose("summary")
        lines += self.gen("source", [self.t("source", snapshot=meta.get("snapshot", "?"),
                                           version=meta.get("version", 1)), "",
                                     self.t("legend")]
                                    + (["", self.t("names_note", lang=self.names.lang)] if self.names.active else []))
        return lines + ["---", ""]

    def how_it_works(self) -> list[str]:
        return [f"## {self.t('h.how_it_works')}", "", *self.prose("how_it_works"), "---", ""]

    def ascendancy(self) -> list[str]:
        entries = self.ir["tree"].get("ascendancy", [])
        if not entries:
            return []
        trial_levels = self.ir["meta"].get("trial_levels") or DEFAULT_TRIAL_LEVELS
        by_trial: dict[int, list] = {}
        for e in entries:
            if self.snap.nodes.get(e["sid"], {}).get("kind") == "ascendancy_start":
                continue
            by_trial.setdefault(int(e.get("trial") or 1), []).append(e)
        rows = []
        for trial in sorted(by_trial):
            names, effects = [], []
            for e in by_trial[trial]:
                name = self.node_name(e["sid"])
                names.append(f"**{name}**" + (f" ({self.t('free')})" if e.get("free") else ""))
                effects.append(f"{name}: {self.node_effect(e['sid'])}")
            lvl = trial_levels[trial - 1] if trial - 1 < len(trial_levels) else "?"
            rows.append([self.t("trial", n=trial, level=lvl), ", ".join(names), _cell(" · ".join(effects))])
        lines = [f"## {self.t('h.ascendancy', asc=self.asc_label or self.asc_id)}", ""]
        lines += self.gen("ascendancy", _table([self.t("col.trial"), self.t("col.nodes"), self.t("col.effect_f")],
                                               rows))
        return lines + self.prose("ascendancy") + ["---", ""]

    def skills(self) -> list[str]:
        rows = []
        for s in self.ir.get("skills", []):
            button = skill_button(s) or "—"
            lo, hi = (s.get("levels") or [1, 100])
            rng = f"{lo}+" if hi >= 100 else f"{lo}–{hi}"
            sups = []
            for sp in s.get("supports", []):
                slo, shi = sp.get("levels") or [lo, hi]
                tag = "" if (slo, shi) == (lo, hi) or (slo <= lo and shi >= 100 and hi >= 100) else \
                    (f" ({slo}+)" if shi >= 100 else f" ({slo}–{shi})")
                sups.append(self.gem_name(sp["id"]) + tag)
            rows.append([f"**{_cell(button)}**", f"**{self.gem_name(s['id'])}**", rng, _cell(", ".join(sups))])
        lines = [f"## {self.t('h.skills')}", ""]
        lines += self.gen("skills", _table([self.t("col.button"), self.t("col.skill"), self.t("col.levels"),
                                            self.t("col.supports")], rows))
        lines += self.controls()
        lines += [f"### {self.t('h.rotation')}", "", *self.prose("rotation")]
        cp = self.prose("checkpoints")
        if cp:
            lines += [f"### {self.t('h.checkpoints')}", "", *cp]
        return lines + ["---", ""]

    @staticmethod
    def _range(lo: int, hi: int) -> str:
        return f"{lo}+" if hi >= 100 else f"{lo}–{hi}"

    def controls(self) -> list[str]:
        """Controller layout: one row per button, the skills it holds in level order (generated from ``button``)."""
        skills = self.ir.get("skills", [])
        rows: dict[str, list[tuple[int, int, int]]] = {}
        unbound: list[int] = []
        for i, s in enumerate(skills):
            b = skill_button(s)
            if b is None:
                unbound.append(i)
                continue
            lo, hi = s.get("levels") or [1, 100]
            rows.setdefault(normalize_button(b), []).append((lo, hi, i))
        if not rows:
            return []
        clash = {i for _, a, b, _ in button_conflicts(skills) for i in (a, b)}

        def order(button: str):
            combo = gamepad_combo(button)
            if combo:
                return (0, len(combo), [GAMEPAD_BUTTONS.index(x) for x in combo])
            return (1, 0, [button.lower()])

        out = []
        for button in sorted(rows, key=order):
            chain, reach = [], 0
            for lo, hi, i in sorted(rows[button]):
                if reach and lo > reach + 1 and gamepad_combo(button):
                    chain.append(self.t("free_button", levels=self._range(reach + 1, lo - 1)))
                mark = " ⚠" if i in clash else ""
                chain.append(f"{self.gem_name(skills[i]['id'])} ({self._range(lo, hi)}){mark}")
                reach = max(reach, hi)
            if reach < 100 and gamepad_combo(button):
                chain.append(self.t("free_button", levels=self._range(reach + 1, 100)))
            out.append([f"**{_cell(button)}**", " → ".join(chain)])
        if unbound:
            out.append([self.t("no_button"), ", ".join(
                f"{self.gem_name(skills[i]['id'])} ({self._range(*(skills[i].get('levels') or [1, 100]))})"
                for i in unbound)])
        body = _table([self.t("col.button"), self.t("col.by_level")], out)
        if clash:
            body += ["", self.t("controls_conflict")]
        return [f"### {self.t('h.controls')}", "", *self.gen("controls", body)]

    def _eras(self):
        return self.ir.get("eras") or []

    def _era_loop(self, body_fn, with_respec: bool = False) -> list[str]:
        """Run a section body once per era (self.nodes switched to that era's passives)."""
        out = []
        keep = self.nodes
        for i, era in enumerate(self._eras()):
            if with_respec and era.get("respec"):
                out += self.respec_block(era)
            self.nodes = era["nodes"]
            a, b = era["levels"]
            out += [f"### {self.t('h.era', n=era['id'], a=a, b=b)}", ""]
            out += body_fn(f"-e{era['id']}")
        self.nodes = keep
        return out

    def respec_block(self, era: dict) -> list[str]:
        r = era["respec"]
        def names(xs):
            from collections import Counter
            c = Counter(self.node_name(x) for x in xs)
            return ", ".join(f"{k} ×{v}" if v > 1 else k for k, v in sorted(c.items())) or self.t("none")
        lvl = r["at_level"]
        gems = sorted({self.gem_name(s["id"]) for s in self.ir.get("skills", [])
                       if (s.get("levels") or [1, 100])[0] == lvl or (s.get("levels") or [1, 100])[1] + 1 == lvl})
        lines = [self.t("respec_refund", n=len(r["refund"]), names=names(r["refund"])),
                 self.t("respec_take", n=len(r["allocate"]), names=names(r["allocate"])),
                 self.t("respec_gold", gold=f"{r['gold']:,}".replace(",", "."), price=f"{r['price']:,}".replace(",", "."),
                        level=lvl)]
        if gems:
            lines.append(self.t("respec_gems", names=", ".join(gems)))
        return [f"### {self.t('h.respec', level=lvl)}", ""] + self.gen(f"respec-{lvl}", ["- " + x for x in lines])

    def tree(self) -> list[str]:
        lines = [f"## {self.t('h.tree')}", ""]
        if self._eras():
            lines += self._era_loop(self._tree_body, with_respec=True)
        else:
            lines += self._tree_body("")
        return lines + self.prose("tree") + ["---", ""]

    def _tree_body(self, suffix: str) -> list[str]:
        lines = []
        rows, count = [], 0
        for label, items in self.phases():
            count += len(items)
            last = self.node_level(*items[-1])
            big = [self.node_name(n["sid"]) for _, n in items if self.is_big(n["sid"])]
            rows.append([self.t("phase_cell", phase=label, level=last), count, " → ".join(big) or "—"])
        lines += self.gen("phases" + suffix, _table([self.t("col.phase"), self.t("col.points"),
                                                     self.t("col.notables")], rows))
        if self.ws_nodes:
            ws_rows = []
            for w in self.ws_nodes:
                ws_rows.append([w["set"], w.get("order", ""), w.get("level", ""),
                                ("**%s**" % self.node_name(w["sid"])) if self.is_big(w["sid"]) else
                                self.node_name(w["sid"]), _cell(self.node_effect(w["sid"]))])
            lines += [f"### {self.t('h.weapon_sets')}", ""]
            lines += self.gen("weapon_sets", _table([self.t("col.set"), "#", "lvl", self.t("col.node"),
                                                     self.t("col.effect")], ws_rows))
        lines += [f"{'####' if suffix else '###'} {self.t('h.sums')}", "", self.t("sums_note"), ""]
        lines += self.gen("sums" + suffix, self.sums_table())
        return lines

    def sums_table(self, top: int = 14) -> list[str]:
        """Cumulative per-phase totals of the largest modeled tree modifiers (no items)."""
        phases = self.phases()
        cum: list[str] = []
        per_phase = []
        for label, items in phases:
            cum += [n["sid"] for _, n in items]
            per_phase.append((label, {self._sum_key(e): e for e in totals(self.snap, list(cum))}))
        final = per_phase[-1][1] if per_phase else {}
        # rank by how many allocated nodes feed the modifier (what the tree invests in), then by size
        ranked = sorted(final.values(), key=lambda e: (-len(e["nodes"]), -abs(e["value"])))[:top]
        header = [self.t("col.modifier")] + [lab for lab, _ in per_phase]
        rows = []
        for e in sorted(ranked, key=lambda e: (e["stat"] or "", e["op"])):
            k = self._sum_key(e)
            cells = []
            for _, d in per_phase:
                v = d.get(k, {}).get("value", 0)
                cells.append(_fmt_num(v) + ("" if e["op"] in ("flat", "flag") else "%"))
            rows.append([self._sum_label(e)] + cells)
        return _table(header, rows) if rows else [self.t("none")]

    @staticmethod
    def _sum_key(e: dict) -> str:
        return f"{e['op']}|{e['stat']}|{','.join(e['tags'])}|{e['cond']}|{e['scope']}"

    def _sum_label(self, e: dict) -> str:
        parts = [e["op"], e["stat"] or "?"]
        if e["tags"]:
            parts.append("[" + ", ".join(e["tags"]) + "]")
        if e["scope"]:
            parts.append(f"({e['scope']})")
        if e["cond"]:
            parts.append(self.t("cond", cond=_cond_text(e["cond"])))
        return _cell(" ".join(parts))

    def attributes(self) -> list[str]:
        lines = [f"## {self.t('h.attributes')}", ""]
        lines += self._era_loop(self._attributes_body) if self._eras() else self._attributes_body("")
        return lines + ["---", ""]

    def _attributes_body(self, suffix: str) -> list[str]:
        prof = Profile.from_dict(self.gi.profile or {})
        cls = self.snap.class_info(self.cls_name) if self.cls_name else None
        base = {a: ((cls or {}).get("base", {}).get(a) or 0) for a in ("str", "dex", "int")}
        need = requirements_from_gems(self.ir.get("skills", []), self.snap,
                                      levels=tuple(sorted({self.node_level(*items[-1]) for _, items in self.phases()})))
        choices = {a: 0 for a in base}
        for n in self.nodes:
            if n.get("attr") in ATTR_NAMES:
                choices[ATTR_NAMES[n["attr"]]] += 1
        rows, have = [], dict(base)
        for label, items in self.phases():
            for _, n in items:
                f = node_features(self.snap.nodes.get(n["sid"], {}), prof, self.model)
                for a in have:
                    have[a] += f.get(a, 0)
                if n.get("attr") in ATTR_NAMES:
                    have[ATTR_NAMES[n["attr"]]] += 5
            lvl = self.node_level(*items[-1])
            cells = []
            for a in ("str", "dex", "int"):
                req = max([v for L, v in need.get(a, []) if L <= lvl], default=0)
                mark = " ⚠" if req > have[a] else ""
                cells.append(f"{_fmt_num(have[a])} / {req}{mark}")
            rows.append([self.t("phase_cell", phase=label, level=lvl)] + cells)
        choice_txt = ", ".join(f"{v}× +5 {ATTR_SHORT[a]}" for a, v in choices.items() if v) or self.t("none")
        return self.gen("attributes" + suffix, [self.t("attr_choices", choices=choice_txt), "", self.t("attr_note"), "",
                                                *_table([self.t("col.phase"), "Str", "Dex", "Int"], rows)])

    def defense(self) -> list[str]:
        body = self.prose("defense")
        return [f"## {self.t('h.defense')}", "", *body, "---", ""] if body else []

    def resources(self) -> list[str]:
        body = self.prose("resources")
        return [f"## {self.t('h.resources')}", "", *body, "---", ""] if body else []

    def gear(self) -> list[str]:
        items = [f"- **{g['inventory_id']}:** {_cell(g.get('note') or g.get('unique_name') or '')}"
                 for g in self.ir.get("gear", [])]
        lines = [f"## {self.t('h.gear')}", ""]
        if items:
            lines += self.gen("gear", items)
        return lines + self.prose("gear") + ["---", ""]

    def risks(self) -> list[str]:
        return [f"## {self.t('h.risks')}", "", *self.prose("risks"), "---", ""]

    def optional(self) -> list[str]:
        body = self.prose("optional")
        return [f"## {self.t('h.optional')}", "", *body, "---", ""] if body else []

    def revisions(self) -> list[str]:
        revs = [e for e in self.gi.revisions if e.get("status") == "applied"]
        if not revs:
            return []
        rows = []
        for e in revs:
            ver = e.get("realized_in") or e.get("applied_in") or e.get("version") or "?"
            notes = [f["text"] for f in e.get("effects", []) if f.get("type") == "note"]
            ir_lines = [c for c in e.get("changes") or [] if c[:1] in "+-~"]
            what = " · ".join(x.rstrip(". ") for x in notes + ir_lines + ([e["tree_changes"]] if e.get("tree_changes")
                                                                             else [])) or \
                " · ".join(e.get("changes") or []) or "—"
            rows.append([f"v{ver}", e.get("level") or "—", _cell(e["text"]), _cell(what)])
        lines = [f"## {self.t('h.revisions')}", ""]
        lines += self.gen("revisions", _table([self.t("col.version"), "lvl", self.t("col.feedback"),
                                               self.t("col.changes")], rows))
        return lines + ["---", ""]

    def files(self) -> list[str]:
        meta = self.ir["meta"]
        names = self.gi.files or {v: file_name(self.ir, v, self.gi.lang) for v in ("full", "by_level")}
        lines = []
        for v, fn in names.items():
            kind, _, era = v.partition("#")
            extra = ""
            if era and self._eras():
                e = self._eras()[int(era)]
                extra = f" ({self.t('h.era', n=e['id'], a=e['levels'][0], b=e['levels'][1])})"
            lines.append(f"- **`{fn}`:** {self.t('file.' + kind)}{extra}")
        n_sup = sum(len(s.get("supports", [])) for s in self.ir.get("skills", []))
        lines += ["", self.t("files_contents", nodes=len(self.nodes), ws=len(self.ws_nodes),
                             asc=self.asc_id or "-", skills=len(self.ir.get("skills", [])), supports=n_sup,
                             gear=len(self.ir.get("gear", [])))]
        if self.gi.validation:
            lines += [""]
            for fn, rep in self.gi.validation.items():
                errs = [f for f in rep.get("findings", []) if f["severity"] == "error"]
                warns = [f for f in rep.get("findings", []) if f["severity"] == "warning"]
                lines.append(self.t("validated", file=fn, errors=len(errs), warnings=len(warns)))
        lines += ["", self.t("not_validated")]
        _ = meta
        return [f"## {self.t('h.files')}", "", *self.gen("files", lines), "---", ""]

    def appendix(self) -> list[str]:
        lines = [f"## {self.t('h.appendix', n=len(self.nodes))}", ""]
        if self._eras():
            return lines + self._era_loop(self._appendix_body)
        return lines + self._appendix_body("")

    def _appendix_body(self, suffix: str) -> list[str]:
        body = []
        for label, items in self.phases():
            body += [f"**{label}**", ""]
            rows = []
            for i, n in items:
                if n.get("attr") in ATTR_NAMES:
                    name, eff = self.t("attribute"), f"+5 {ATTR_SHORT[ATTR_NAMES[n['attr']]]}"
                else:
                    name = self.node_name(n["sid"])
                    name = f"**{name}**" if self.is_big(n["sid"]) else name
                    eff = _cell(self.node_effect(n["sid"]))
                rows.append([n.get("order", i + 1), self.node_level(i, n), name, eff])
            body += _table(["#", "lvl", self.t("col.node"), self.t("col.effect")], rows) + [""]
        return self.gen("appendix" + suffix, body)

    def render(self) -> str:
        parts = [self.header(), self.how_it_works(), self.ascendancy(), self.skills(), self.tree(),
                 self.attributes(), self.defense(), self.resources(), self.gear(), self.risks(), self.optional(), self.revisions(), self.files(),
                 self.appendix()]
        lines = [line for part in parts for line in part]
        # number the top-level sections in order (the appendix stays unnumbered)
        k = 0
        for i, line in enumerate(lines):
            if line.startswith("## ") and not line.startswith("## " + self.t("h.appendix", n="").split("(")[0].strip()):
                k += 1
                lines[i] = f"## {k}. {line[3:]}"
        text = "\n".join(lines)
        return re.sub(r"\n{3,}", "\n\n", text).rstrip() + "\n"


def render_guide(gi: GuideInput) -> str:
    return GuideRenderer(gi).render()


def guide_file_name(ir: dict, lang: str, locale_dir: Path | None = None) -> str:
    loc = Locale(lang, locale_dir)
    name = re.sub(r'[\\/:*?"<>|\[\]]', "", ir["meta"]["name"]).strip()
    return loc.t("guide.file", name=name)
