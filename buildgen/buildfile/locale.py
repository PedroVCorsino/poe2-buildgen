"""Fixed labels used in generated .build texts and guide tables, per language."""
from __future__ import annotations

import functools
import json
from pathlib import Path

LOCALE_DIR = Path(__file__).resolve().parent.parent / "locales"
ATTR_COLORS = {"Strength": "red", "Dexterity": "green", "Intelligence": "blue"}


class LocaleError(KeyError):
    pass


@functools.lru_cache(maxsize=None)
def _load(lang: str, extra_dir: str | None = None) -> dict:
    for base in ([Path(extra_dir)] if extra_dir else []) + [LOCALE_DIR]:
        f = base / f"{lang}.json"
        if f.exists():
            data = json.loads(f.read_text(encoding="utf-8"))
            reference = json.loads((LOCALE_DIR / "en.json").read_text(encoding="utf-8"))
            missing = sorted(set(reference) - set(data))
            if missing:
                raise LocaleError(f"locale {f} is missing keys: {', '.join(missing)}")
            return data
    raise LocaleError(f"no locale file for '{lang}'. Copy buildgen/locales/en.json to "
                      f"<build workspace>/locales/{lang}.json and translate the values.")


class Locale:
    def __init__(self, lang: str, extra_dir: Path | None = None):
        self.lang = lang
        self.strings = _load(lang, str(extra_dir) if extra_dir else None)

    def t(self, key: str, **kw) -> str:
        return self.strings[key].format(**kw)


def available_languages() -> list[str]:
    return sorted(p.stem for p in LOCALE_DIR.glob("*.json"))
