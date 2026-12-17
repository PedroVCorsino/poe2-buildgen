"""Tiny content-hash stage cache (the `make` idea, stdlib only).

A stage declares its inputs (files and plain parameters). Its key is the sha256 of the
inputs' contents + parameters + the stage's code version. When the key matches the one
recorded last time and every declared output still exists, the stage is skipped.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from .. import __version__


@dataclass
class Stage:
    name: str
    inputs: list[Path]
    params: dict = field(default_factory=dict)
    outputs: list[Path] = field(default_factory=list)
    code_version: str = "1"

    def key(self) -> str:
        h = hashlib.sha256()
        h.update(f"{self.name}|{self.code_version}|{__version__}".encode())
        for p in sorted(self.inputs, key=str):
            h.update(str(p.name).encode())
            h.update(p.read_bytes() if p.exists() else b"<missing>")
        h.update(json.dumps(self.params, sort_keys=True, ensure_ascii=False).encode())
        return h.hexdigest()


class StageCache:
    def __init__(self, path: Path):
        self.path = path
        self.data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}

    def run(self, stage: Stage, fn: Callable[[], object], force: bool = False) -> tuple[bool, object]:
        """Run ``fn`` unless the stage is up to date. Returns (ran, result)."""
        key = stage.key()
        prev = self.data.get(stage.name)
        fresh = prev and prev.get("key") == key and all(o.exists() for o in stage.outputs)
        if fresh and not force:
            return False, prev.get("result")
        result = fn()
        self.data[stage.name] = {"key": key, "outputs": [o.name for o in stage.outputs],
                                 "result": result if isinstance(result, (dict, list, str, int, float, bool, type(None))) else None}
        self.path.write_text(json.dumps(self.data, indent=1, ensure_ascii=False), encoding="utf-8")
        return True, result
