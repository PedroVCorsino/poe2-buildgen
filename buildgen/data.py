"""Access to the embedded data snapshot (read-only, cached per process)."""
from __future__ import annotations

import functools
import gzip
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SNAPSHOT_ROOT = ROOT / "data" / "snapshot"


class SnapshotError(RuntimeError):
    pass


def current_snapshot_dir(root: Path = SNAPSHOT_ROOT) -> Path:
    pointer = root / "CURRENT"
    if not pointer.exists():
        raise SnapshotError(f"no data snapshot found: {pointer} is missing. Run `buildgen ingest` "
                            "or restore data/snapshot/ from the repository.")
    path = root / pointer.read_text(encoding="utf-8").strip()
    if not path.is_dir():
        raise SnapshotError(f"data/snapshot/CURRENT points to {path.name}, which does not exist.")
    return path


class Snapshot:
    def __init__(self, path: Path):
        self.path = path
        self.manifest = json.loads((path / "manifest.json").read_text(encoding="utf-8"))

    @property
    def commit(self) -> str:
        return self.manifest["commit"]

    def verify(self) -> list[str]:
        """Return a list of integrity problems (empty when the snapshot is intact)."""
        problems = []
        for name, digest in self.manifest.get("files", {}).items():
            f = self.path / name
            if not f.exists():
                problems.append(f"missing file {name}")
            elif hashlib.sha256(f.read_bytes()).hexdigest() != digest:
                problems.append(f"checksum mismatch for {name}")
        return problems

    @functools.cached_property
    def tree(self) -> dict:
        with gzip.open(self.path / "tree.json.gz", "rt", encoding="utf-8") as fh:
            return json.load(fh)

    @functools.cached_property
    def gems(self) -> dict:
        with gzip.open(self.path / "gems.json.gz", "rt", encoding="utf-8") as fh:
            return json.load(fh)

    @functools.cached_property
    def slots(self) -> list:
        return json.loads((self.path / "slots.json").read_text(encoding="utf-8"))

    @functools.cached_property
    def misc(self) -> dict:
        f = self.path / "misc.json"
        return json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}

    @property
    def nodes(self) -> dict:
        return self.tree["nodes"]

    @functools.cached_property
    def nodes_by_id(self) -> dict:
        return {n["id"]: n for n in self.nodes.values()}

    @functools.cached_property
    def ascendancies(self) -> dict:
        """internalId (e.g. 'Warrior3') -> {'class': 'Warrior', 'name': ..., 'start': sid}"""
        out = {}
        for cls in self.tree["classes"]:
            for a in cls["ascendancies"]:
                out[a["id"]] = {"class": cls["name"], **a}
        return out

    def class_info(self, name: str) -> dict | None:
        return next((c for c in self.tree["classes"] if c["name"] == name), None)

    @functools.cached_property
    def inventory_ids(self) -> set:
        return {s["inventory_id"] for s in self.slots}


@functools.lru_cache(maxsize=None)
def load_snapshot(path: str | None = None) -> Snapshot:
    return Snapshot(Path(path) if path else current_snapshot_dir())
