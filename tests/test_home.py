"""BUILDGEN_HOME: workspaces outside the clone."""
from __future__ import annotations

import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from buildgen.cli import main  # noqa: E402
from buildgen.workspace.workspace import BUILDS_DIR, HOME_ENV, Workspace, builds_dir, remove_workspace  # noqa: E402

CINDER = ROOT / "corpus" / "imported_ok" / "Cinder Anvil - Completo.build"


def run(*argv) -> tuple[int, str]:
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(io.StringIO()):
        code = main(list(argv))
    return code, buf.getvalue()


class BuildsDirTest(unittest.TestCase):
    def test_default_is_repo_builds(self):
        with mock.patch.dict(os.environ, {HOME_ENV: ""}):
            self.assertEqual(builds_dir(), BUILDS_DIR)
            self.assertEqual(Workspace("x").path, BUILDS_DIR / "x")
        env = {k: v for k, v in os.environ.items() if k != HOME_ENV}
        with mock.patch.dict(os.environ, env, clear=True):
            self.assertEqual(builds_dir(), BUILDS_DIR)

    def test_env_absolute_relative_and_home(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp).resolve()
            with mock.patch.dict(os.environ, {HOME_ENV: str(tmp)}):
                self.assertEqual(builds_dir(), tmp)
                self.assertEqual(Workspace("x").path, tmp / "x")
            cwd = os.getcwd()
            try:
                os.chdir(tmp)
                with mock.patch.dict(os.environ, {HOME_ENV: "rel/builds"}):
                    self.assertEqual(builds_dir(), tmp / "rel" / "builds")
            finally:
                os.chdir(cwd)
            with mock.patch.dict(os.environ, {HOME_ENV: "~/bg", "HOME": str(tmp)}):
                self.assertEqual(builds_dir(), tmp / "bg")

    def test_explicit_root_wins(self):
        with tempfile.TemporaryDirectory() as a, tempfile.TemporaryDirectory() as b:
            with mock.patch.dict(os.environ, {HOME_ENV: a}):
                ws = Workspace.create("t", {"name": "t"}, root=Path(b))
                self.assertTrue((Path(b) / "t" / "spec.json").exists())
                self.assertFalse((Path(a) / "t").exists())
                remove_workspace("t", root=Path(b))
                self.assertFalse(ws.path.exists())


class CliHomeTest(unittest.TestCase):
    def test_import_render_next_in_home(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp) / "nested" / "builds"          # does not exist yet
            with mock.patch.dict(os.environ, {HOME_ENV: str(home)}):
                code, _ = run("import", str(CINDER), "--slug", "zz-home")
                self.assertEqual(code, 0)
                self.assertTrue((home / "zz-home" / "spec.json").exists())
                self.assertFalse((BUILDS_DIR / "zz-home").exists())
                self.assertEqual(run("render", "zz-home")[0], 0)
                self.assertTrue(list((home / "zz-home" / "versions").rglob("*.build")))
                code, out = run("next", "zz-home", "--json")
                self.assertEqual(code, 0)
                self.assertTrue(json.loads(out))
            # without the variable the workspace is not found in the repo
            with mock.patch.dict(os.environ, {HOME_ENV: ""}):
                self.assertFalse(Workspace("zz-home").exists())

    def test_discovery_in_home(self):
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.dict(os.environ, {HOME_ENV: tmp}):
                self.assertEqual(run("discover", "zz-home-d", "init", "--request", "tank")[0], 0)
                self.assertTrue((Path(tmp) / "_discovery" / "zz-home-d" / "preferences.json").exists())
                self.assertFalse((BUILDS_DIR / "_discovery" / "zz-home-d").exists())


if __name__ == "__main__":
    unittest.main()
