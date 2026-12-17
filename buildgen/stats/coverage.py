"""Coverage of the mod classifier and totals for a set of passives.

* ``region_nodes`` picks the passives an analysis should care about (a class's reachable
  area, a build's nodes, or the whole tree).
* ``coverage`` reports how much of that text the classifier understands, plus the most
  frequent lines it does not, so new rules go where they matter.
* ``propose`` tests a file of candidate rules against the current vocabulary and reports
  exactly which lines change, before anything is merged.
* ``totals`` sums the modifiers of a list of passives, grouped by what they change.
"""
from __future__ import annotations

import collections
import copy
import json
import re
from pathlib import Path

from ..data import Snapshot
from .classify import VOCAB_PATH, Vocab, classify_line, split_lines

STATUS_ORDER = ("modeled", "partial", "flag", "unknown")


def _template(line: str) -> str:
    return re.sub(r"\d+(?:\.\d+)?", "#", line)


def bfs_distances(snap: Snapshot, start_sid: str) -> dict[str, int]:
    nodes, by_id = snap.nodes, snap.nodes_by_id
    dist = {start_sid: 0}
    queue = [start_sid]
    for sid in queue:
        for e in nodes[sid]["edges"]:
            other = by_id[e]
            o = other["sid"]
            if o in dist or other.get("ascendancy") or other["kind"] == "image":
                continue
            dist[o] = dist[sid] + 1
            queue.append(o)
    return dist


def region_nodes(snap: Snapshot, classes: list[str] | None = None, radius: int = 22,
                 sids: list[str] | None = None) -> list[str]:
    if sids:
        return [s for s in sids if s in snap.nodes]
    if not classes:
        return [s for s, n in snap.nodes.items() if n["kind"] != "image"]
    region: set[str] = set()
    for cls_name in classes:
        cls = snap.class_info(cls_name)
        if not cls:
            raise ValueError(f"unknown class '{cls_name}'. Classes: "
                             + ", ".join(c["name"] for c in snap.tree["classes"]))
        region |= {s for s, d in bfs_distances(snap, cls["start"]).items() if d <= radius}
        for a in cls["ascendancies"]:
            region |= {s for s, n in snap.nodes.items() if n.get("ascendancy") == a["name"]}
    return sorted(region)


def node_lines(snap: Snapshot, sids: list[str]) -> list[str]:
    return [line for sid in sids for stat in snap.nodes[sid]["stats"] for line in split_lines(stat)]


def coverage(lines: list[str], vocab: Vocab | None = None, top: int = 25) -> dict:
    counts = collections.Counter()
    by_status: dict[str, collections.Counter] = {s: collections.Counter() for s in STATUS_ORDER}
    auto = collections.Counter()
    for line in lines:
        mods = classify_line(line, vocab)
        status = mods[0]["status"] if mods else "unknown"
        counts[status] += 1
        by_status[status][_template(line)] += 1
        for m in mods:
            if m.get("auto"):
                auto[m["stat"]] += 1
    total = sum(counts.values()) or 1
    return {
        "lines": total,
        "counts": {s: counts.get(s, 0) for s in STATUS_ORDER},
        "percent": {s: round(counts.get(s, 0) * 100 / total, 1) for s in STATUS_ORDER},
        "understood_percent": round((counts["modeled"] + counts["partial"]) * 100 / total, 1),
        "top_unknown": by_status["unknown"].most_common(top),
        "top_partial": by_status["partial"].most_common(top),
        "top_flags": by_status["flag"].most_common(top),
        "auto_stats": auto.most_common(top),
    }


def format_coverage(rep: dict, title: str) -> str:
    p, c = rep["percent"], rep["counts"]
    out = [f"{title}: {rep['lines']} lines",
           f"  modeled {c['modeled']} ({p['modeled']}%) · partial {c['partial']} ({p['partial']}%) · "
           f"flag {c['flag']} ({p['flag']}%) · unknown {c['unknown']} ({p['unknown']}%)",
           f"  understood (modeled + partial): {rep['understood_percent']}%"]
    for key, label in (("top_unknown", "most frequent unknown lines"), ("top_partial", "most frequent partial lines")):
        if rep[key]:
            out.append(f"  {label}:")
            out += [f"    {n:3} × {t}" for t, n in rep[key]]
    return "\n".join(out)


def merge_vocab(base: dict, proposal: dict) -> dict:
    """Return a new vocabulary with the proposal's entries added (templates/conditions/etc.
    are inserted *before* existing ones so a more specific rule wins)."""
    merged = copy.deepcopy(base)
    for key in ("templates", "conditions", "scopes", "state_patterns"):
        if proposal.get(key):
            merged[key] = list(proposal[key]) + merged.get(key, [])
    for key in ("subjects", "damage_words"):
        if proposal.get(key):
            merged.setdefault(key, {}).update(proposal[key])
    if proposal.get("weapons"):
        merged["weapons"] = sorted(set(merged["weapons"]) | set(proposal["weapons"]))
    return merged


def propose(lines: list[str], proposal: dict, vocab_path: Path = VOCAB_PATH) -> dict:
    base = json.loads(Path(vocab_path).read_text(encoding="utf-8"))
    for i, t in enumerate(proposal.get("templates", [])):
        for field in ("id", "re", "op"):
            if field not in t:
                raise ValueError(f"templates[{i}] needs '{field}'")
        re.compile(t["re"])
    old_v, new_v = Vocab(base), Vocab(merge_vocab(base, proposal))
    changed = []
    for line in sorted(set(lines)):
        a, b = classify_line(line, old_v), classify_line(line, new_v)
        if a != b:
            changed.append({"line": line, "before": a[0]["status"], "after": b[0]["status"],
                            "parse": [{k: m.get(k) for k in ("op", "stat", "value", "tags", "cond", "scope")} for m in b]})
    before, after = coverage(lines, old_v, 0), coverage(lines, new_v, 0)
    regressions = [c for c in changed if STATUS_ORDER.index(c["after"]) > STATUS_ORDER.index(c["before"])]
    return {"before": before["understood_percent"], "after": after["understood_percent"],
            "changed": changed, "regressions": regressions, "merged": merge_vocab(base, proposal)}


def totals(snap: Snapshot, sids: list[str], include: tuple = ("modeled", "partial")) -> list[dict]:
    """Sum modifiers over the given passives, grouped by op/stat/tags/conditions/scope."""
    acc: dict[str, dict] = {}
    for sid in sids:
        node = snap.nodes.get(sid)
        if not node:
            continue
        for line in (l for st in node["stats"] for l in split_lines(st)):
            for m in classify_line(line):
                if m["status"] not in include or m["value"] is None:
                    continue
                key = json.dumps([m["op"], m["stat"], sorted(m.get("tags") or []), m.get("cond"),
                                  (m.get("scope") or {}).get("name")], sort_keys=True)
                e = acc.setdefault(key, {"op": m["op"], "stat": m["stat"], "tags": sorted(m.get("tags") or []),
                                         "cond": m.get("cond"), "scope": (m.get("scope") or {}).get("name"),
                                         "value": 0, "nodes": []})
                e["value"] += m["value"]
                e["nodes"].append(sid)
    return sorted(acc.values(), key=lambda e: (e["stat"] or "", e["op"] or "", -abs(e["value"])))
