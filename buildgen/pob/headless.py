"""Optional: Path of Building (PoE2) headless as an oracle (design §8, step 8).

Not needed by anything else in the generator. It needs:

* a checkout of PathOfBuilding-PoE2 with ``src/`` and ``runtime/`` (``--pob PATH`` or env ``POB_PATH``),
  ideally at the snapshot commit (``data/snapshot/*/manifest.json``);
* the Python package ``lupa`` (it ships LuaJIT): ``pip install lupa``.

PoB runs its own ``HeadlessWrapper.lua``. We add a small prelude (``prelude.lua``: lua-utf8 shim for ASCII
text, file loading that tolerates a BOM / header line, no stdin) and two helpers (``pobeval.lua``).
Measured on the Cinder Anvil tree: ~2.6 s to start, ~85 ms per tree evaluation (import node list + full
calculation). PoB's numbers depend on its configuration (enemy, conditions) and on the reference items we
give it; they are still a model of the game, not the game (e.g. it does not compute aftershocks).
"""
from __future__ import annotations

import os
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent


class PobUnavailable(RuntimeError):
    pass


def find_pob(path: str | None = None) -> Path:
    p = Path(path or os.environ.get("POB_PATH", ""))
    if not str(p) or not (p / "src" / "HeadlessWrapper.lua").exists() or not (p / "runtime" / "lua").exists():
        raise PobUnavailable("Path of Building PoE2 checkout not found: pass --pob PATH or set POB_PATH "
                             "(it needs src/ and runtime/)")
    return p


class PobHeadless:
    def __init__(self, pob_path: str | None = None):
        try:
            from lupa.luajit21 import LuaRuntime  # type: ignore
        except ImportError as e:  # pragma: no cover - depends on the environment
            raise PobUnavailable("Python package 'lupa' is missing: pip install lupa") from e
        self.root = find_pob(pob_path)
        cwd = os.getcwd()
        t0 = time.time()
        os.chdir(self.root / "src")
        try:
            self.lua = LuaRuntime(unpack_returned_tuples=True)
            self.lua.globals().POB_ROOT = str(self.root)
            self.lua.execute((HERE / "prelude.lua").read_text(encoding="utf-8"))
            self.lua.execute('dofile("HeadlessWrapper.lua")')
            self.lua.execute((HERE / "pobeval.lua").read_text(encoding="utf-8"))
            if not self.lua.eval("build ~= nil"):
                raise PobUnavailable("PoB started but no build module (see its console output above)")
        finally:
            os.chdir(cwd)
        self.startup_seconds = time.time() - t0
        self.last_seconds = 0.0

    def _in_src(self, fn, *args):
        cwd = os.getcwd()
        os.chdir(self.root / "src")
        try:
            return fn(*args)
        finally:
            os.chdir(cwd)

    def setup(self, level: int, gem_lines: list[str], items: dict[str, str]) -> None:
        """New build with one socket group (main skill first, then supports) and reference items
        ({"Weapon 1": "Giant Maul", ...}: normal items of those bases)."""
        flat = []
        for slot, base in items.items():
            flat += [slot, f"Rarity: NORMAL\n{base}\n{base}"]
        self._in_src(self.lua.globals().pob_setup, int(level), "\n".join(gem_lines), self.lua.table_from(flat))

    def evaluate(self, class_or_ascendancy: str, node_ids: list[int], level: int) -> dict:
        t = time.time()
        dps, cdps, life, arm, ehp, alloc, main = self._in_src(
            self.lua.globals().pob_tree, class_or_ascendancy, ",".join(map(str, node_ids)), int(level))
        self.last_seconds = time.time() - t
        return {"dps": float(dps), "combined_dps": float(cdps), "life": float(life), "armour": float(arm),
                "ehp": float(ehp), "allocated": int(alloc), "main_skill": main, "ms": 1000 * self.last_seconds}


def gem_lines(skill: dict, snap, level: int, gem_level: int = 20) -> list[str]:
    """PoB paste format for a skill of the IR and its supports active at ``level``."""
    out = [f"{snap.gems[skill['id']]['name']} {gem_level}/0  1"]
    for sp in skill.get("supports", []):
        lo, hi = sp.get("levels") or [1, 100]
        if lo <= level <= hi:
            out.append(f"{snap.gems[sp['id']]['name']} {gem_level}/0  1")
    return out


def spearman(a: list[float], b: list[float]) -> float:
    def ranks(v):
        order = sorted(range(len(v)), key=lambda i: v[i])
        r = [0] * len(v)
        for k, i in enumerate(order):
            r[i] = k
        return r
    n = len(a)
    if n < 3:
        return float("nan")
    ra, rb = ranks(a), ranks(b)
    return 1 - 6 * sum((x - y) ** 2 for x, y in zip(ra, rb)) / (n * (n * n - 1))
