"""Render a BuildIR into BuildPlanner ``.build`` JSON.

Variants:
  * ``full``      every passive visible from level 1 (``level_interval [1, 100]``); the
                  level is written in the node text. Use this to see the whole tree.
  * ``by_level``  each passive appears at the level it is taken (``[level, 100]``).
  * ``tree_only`` like ``full`` but without skills and gear.

Text modes (``meta.text_mode``):
  * ``canonical`` texts are generated from the structured fields with the locale labels.
  * ``raw``       texts imported from an existing file are replayed unchanged.
"""
from __future__ import annotations

import json
from pathlib import Path

from ..model.ir import fingerprint, note_with_button
from .locale import ATTR_COLORS, Locale

VARIANTS = ("full", "by_level", "tree_only")
# Character level at which each ascendancy trial is expected. A testable assumption (T); override
# per build with meta.trial_levels.
DEFAULT_TRIAL_LEVELS = [25, 40, 55, 68]
FULL = [1, 100]


def build_title(ir: dict, variant: str, loc: Locale, with_version: bool = True) -> str:
    meta = ir["meta"]
    if (meta.get("title_override") and meta.get("text_mode") == "raw"
            and variant == meta.get("imported_variant") and not meta.get("parent_version")):
        return meta["title_override"]
    name = meta["name"]
    if with_version and meta.get("version", 1) > 1:
        name = f"{name} v{meta['version']}"
    if meta.get("era_label"):
        name = f"{name} {meta['era_label']}"
    return f"{name} ({loc.t('variant.' + variant)})"


def _node_text(n: dict, total: int, loc: Locale) -> str | None:
    phase = loc.t("node.phase_sep") + n["phase"] if n.get("phase") else ""
    if n.get("level"):
        lines = [loc.t("node.order", order=n["order"], total=total, level=n["level"], phase=phase)]
    else:
        lines = [loc.t("node.order_no_level", order=n["order"], total=total, phase=phase)]
    if n.get("attr"):
        lines.append(loc.t("node.attr_choice", color=ATTR_COLORS[n["attr"]], attr=n["attr"]))
    if n.get("note"):
        lines.append(n["note"])
    return "\n".join(lines)


def _asc_text(a: dict, total_paid: int, loc: Locale) -> str | None:
    lines = []
    if a.get("trial"):
        if a.get("free"):
            lines.append(loc.t("asc.free", trial=a["trial"]))
        else:
            lines.append(loc.t("asc.paid", index=a.get("index", "?"), total=total_paid, trial=a["trial"]))
    if a.get("note"):
        lines.append(a["note"])
    return "\n".join(lines) or None


def _interval_for(entry: dict, variant: str, raw_mode: bool, imported_variant: str | None, fresh: bool = True,
                  default_level: int | None = None):
    if raw_mode and fresh and "interval_raw" in entry and variant == imported_variant:
        return entry["interval_raw"], "interval_raw" in entry and entry["interval_raw"] is not None
    if variant in ("full", "tree_only"):
        return FULL, True
    lvl = entry.get("level") or default_level
    return ([lvl, 100] if lvl else FULL), True


def _passive(entry: dict, text: str | None, variant: str, raw_mode: bool, imported_variant: str | None,
             total: int | None = None, default_level: int | None = None) -> dict | str:
    # Raw texts/intervals are replayed only while the entry is unchanged since import.
    fresh = raw_mode and entry.get("fp") == fingerprint(entry, total)
    if entry.get("bare") and fresh:
        return entry["sid"]
    out: dict = {"id": entry["sid"]}
    iv, present = _interval_for(entry, variant, raw_mode, imported_variant, fresh, default_level)
    if present:
        out["level_interval"] = iv
    if entry.get("weapon_set") is not None:
        out["weapon_set"] = entry["weapon_set"]
    if fresh and "text_raw" in entry:
        if entry["text_raw"] is not None:
            out["additional_text"] = entry["text_raw"]
    elif text:
        out["additional_text"] = text
    return out


def emit_build(ir: dict, variant: str = "full", lang: str | None = None, locale_dir: Path | None = None) -> dict:
    if variant not in VARIANTS:
        raise ValueError(f"variant must be one of {VARIANTS}")
    meta = ir["meta"]
    loc = Locale(lang or meta.get("lang", "en"), locale_dir)
    raw = meta.get("text_mode") == "raw"
    imported = meta.get("imported_variant")
    tree = ir["tree"]

    start = tree.get("start")
    nodes = tree.get("nodes", [])
    asc = tree.get("ascendancy", [])
    total = len(nodes)
    total_paid = sum(1 for a in asc if not a.get("free"))

    sections = {"start": [], "node": [], "asc": [], "ws": []}
    if start:
        cls = None
        if ir.get("ascendancy"):
            from ..data import load_snapshot  # local import keeps emitter usable without data in tests
            try:
                cls = load_snapshot().ascendancies.get(ir["ascendancy"], {}).get("class")
            except Exception:  # noqa: BLE001 - label only
                cls = None
        text = loc.t("node.class_start", cls=cls or "?")
        if start.get("note"):
            text += "\n" + start["note"]
        sections["start"].append(_passive(start, text, variant, raw, imported, None))
    for n in nodes:
        sections["node"].append(_passive(n, _node_text(n, total, loc), variant, raw, imported, total))
    ws_nodes = tree.get("weapon_set_nodes", [])
    for w in ws_nodes:
        total_set = sum(1 for x in ws_nodes if x["set"] == w["set"])
        phase = loc.t("node.phase_sep") + w["phase"] if w.get("phase") else ""
        lines = [loc.t("node.order_ws", set=w["set"], order=w["order"], total=total_set, level=w.get("level", "?"),
                       phase=phase)]
        if w.get("note"):
            lines.append(w["note"])
        total_set_entry = total_set
        w.setdefault("weapon_set", w["set"])
        sections["ws"].append(_passive(w, "\n".join(lines), variant, raw, imported, total_set_entry))
    trial_levels = meta.get("trial_levels") or DEFAULT_TRIAL_LEVELS
    for a in asc:
        t = a.get("trial")
        default = trial_levels[t - 1] if isinstance(t, int) and 1 <= t <= len(trial_levels) else None
        sections["asc"].append(_passive(a, _asc_text(a, total_paid, loc), variant, raw, imported, total_paid, default))

    layout = tree.get("layout_raw") if raw else None
    if layout:
        cursors = {k: iter(v) for k, v in sections.items()}
        passives = [next(cursors[tag]) for tag in layout]
    else:
        passives = sections["start"] + sections["node"] + sections["ws"] + sections["asc"]

    out: dict = {"name": build_title(ir, variant, loc)}
    for key in ("author", "link", "description"):
        if meta.get(key) is not None:
            out[key] = meta[key]
    if ir.get("ascendancy"):
        out["ascendancy"] = ir["ascendancy"]
    out["passives"] = passives

    skills = []
    if variant != "tree_only":
        for s in ir.get("skills", []):
            if s.get("bare") and raw:
                skills.append(s["id"])
                continue
            e: dict = {"id": s["id"]}
            if raw and "interval_raw" in s:
                e["level_interval"] = s["interval_raw"]
            elif s.get("levels"):
                e["level_interval"] = s["levels"]
            note = s.get("note")
            if isinstance(s.get("button"), str) and s["button"].strip():
                note = note_with_button(note or "", s["button"].strip())
            if note is not None:
                e["additional_text"] = note
            if "supports" in s:
                sups = []
                for sup in s["supports"]:
                    if sup.get("bare") and raw:
                        sups.append(sup["id"])
                        continue
                    se: dict = {"id": sup["id"]}
                    if raw and "interval_raw" in sup:
                        se["level_interval"] = sup["interval_raw"]
                    elif sup.get("levels"):
                        se["level_interval"] = sup["levels"]
                    if sup.get("note") is not None:
                        se["additional_text"] = sup["note"]
                    sups.append(se)
                e["support_skills"] = sups
            skills.append(e)
    gear = []
    if variant != "tree_only":
        for g in ir.get("gear", []):
            e = {"inventory_id": g["inventory_id"]}
            for k in ("slot_x", "slot_y", "unique_name"):
                if k in g:
                    e[k] = g[k]
            if raw and "interval_raw" in g:
                e["level_interval"] = g["interval_raw"]
            elif g.get("levels"):
                e["level_interval"] = g["levels"]
            if g.get("note") is not None:
                e["additional_text"] = g["note"]
            gear.append(e)

    keys_raw = meta.get("keys_raw") if raw else None
    if not keys_raw or "skills" in keys_raw or skills:
        out["skills"] = skills
    if not keys_raw or "inventory_slots" in keys_raw or gear:
        out["inventory_slots"] = gear
    if keys_raw:
        ordered = {k: out[k] for k in keys_raw if k in out}
        ordered.update({k: v for k, v in out.items() if k not in ordered})
        out = ordered
    return out


def dumps_build(build: dict) -> str:
    return json.dumps(build, ensure_ascii=False, indent=2) + "\n"


def file_name(ir: dict, variant: str, lang: str | None = None) -> str:
    """Delivery-safe file name: letters, digits, spaces, '.', '_', '-' only."""
    import re
    loc = Locale(lang or ir["meta"].get("lang", "en"))
    title = build_title({**ir, "meta": {**ir["meta"], "text_mode": "canonical"}}, variant, loc)
    title = title.replace("(", "- ").replace(")", "")
    safe = re.sub(r"[^\w .\-]", "", title, flags=re.UNICODE)
    safe = re.sub(r"\s+", " ", safe).strip()
    return f"{safe}.build"
