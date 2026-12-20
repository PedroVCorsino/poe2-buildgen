"""Official in-game names in another language, for the guide only.

The snapshot (Path of Building data) only has English names. A name table maps them to the names the game client
shows in another language, so a player with the client in that language can find every skill, support, passive
and ascendancy by the name on their screen. The `.build` files are not affected: they carry ids, and the game
shows its own names for them.

Tables are JSON files keyed by the English display name, one section per kind:

    {"classes": {...}, "ascendancies": {...}, "gems": {...}, "passives": {...}}

Built-in tables live in ``buildgen/locales/names/<lang>.json``. A workspace can add or correct entries in
``builds/<slug>/locales/names.<lang>.json``; its entries win. A name the table lacks stays in English and is
recorded in ``missing`` so the guide lint can report it (add it to the table instead of editing the guide).
"""
from __future__ import annotations

import functools
import json
from pathlib import Path

NAMES_DIR = Path(__file__).resolve().parent.parent / "locales" / "names"
KINDS = ("classes", "ascendancies", "gems", "passives")


class NamesError(KeyError):
    pass


def available_name_languages() -> list[str]:
    return ["en"] + sorted(p.stem for p in NAMES_DIR.glob("*.json"))


@functools.lru_cache(maxsize=None)
def _load(path: str) -> dict:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    unknown = set(data) - set(KINDS) - {"_source"}
    if unknown:
        raise NamesError(f"name table {path} has unknown sections: {', '.join(sorted(unknown))}; "
                         f"valid: {', '.join(KINDS)}")
    return {k: dict(data.get(k) or {}) for k in KINDS}


def load_table(lang: str, extra_dir: Path | None = None) -> dict:
    """Merged table for ``lang``: built-in, then the workspace file on top. ``en`` is the empty table."""
    table = {k: {} for k in KINDS}
    if lang == "en":
        return table
    builtin = NAMES_DIR / f"{lang}.json"
    extra = Path(extra_dir) / f"names.{lang}.json" if extra_dir else None
    if not builtin.exists() and not (extra and extra.exists()):
        raise NamesError(f"no name table for '{lang}' (have: {', '.join(available_name_languages())}). "
                         f"Create buildgen/locales/names/{lang}.json or builds/<slug>/locales/names.{lang}.json.")
    for f in (builtin, extra):
        if f and f.exists():
            for k, v in _load(str(f)).items():
                table[k].update(v)
    return table


class Names:
    """Translate English display names; untranslated names come back unchanged and are recorded."""

    def __init__(self, lang: str = "en", extra_dir: Path | None = None):
        self.lang = lang or "en"
        self.table = load_table(self.lang, extra_dir)
        self.missing: dict[str, set] = {k: set() for k in KINDS}

    @property
    def active(self) -> bool:
        return self.lang != "en"

    def get(self, kind: str, en: str) -> str:
        if not self.active or not en:
            return en
        out = self.table[kind].get(en)
        if out is None:
            self.missing[kind].add(en)
            return en
        return out

    def cls(self, en: str) -> str:
        return self.get("classes", en)

    def ascendancy(self, en: str) -> str:
        return self.get("ascendancies", en)

    def gem(self, en: str) -> str:
        return self.get("gems", en)

    def passive(self, en: str) -> str:
        return self.get("passives", en)
