"""End-to-end CLI flow (step 10): vague request → discovery → workspace → tree → ascendancy → files → next."""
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

SLUG = "zz-test-flow"


def run(*argv) -> tuple[int, str]:
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(io.StringIO()):
        code = main(list(argv))
    return code, buf.getvalue()


class FlowTest(unittest.TestCase):
    def setUp(self):
        # workspaces go to a temporary BUILDGEN_HOME, never to the repo's builds/
        self._tmp = tempfile.TemporaryDirectory()
        self._env = mock.patch.dict(os.environ, {"BUILDGEN_HOME": self._tmp.name})
        self._env.start()

    def tearDown(self):
        self._env.stop()
        self._tmp.cleanup()

    def test_flow(self):
        self.assertEqual(run("discover", SLUG, "init", "--request", "tank que bate forte")[0], 0)
        run("discover", SLUG, "set", "tank=2:stated", "range=-2:stated", "elements.physical=2")
        self.assertEqual(run("discover", SLUG, "recommend")[0], 1)          # lock: not confirmed
        run("discover", SLUG, "confirm", "--text", "sim")
        code, out = run("discover", SLUG, "recommend", "--json")
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["top"][0]["class"], "Warrior")
        self.assertEqual(run("discover", SLUG, "choose", "1", "--name", "Flow Test", "--lang", "pt-BR")[0], 0)
        self.assertIn("S4", run("next", SLUG)[1])
        self.assertEqual(run("optimize", SLUG, "--time", "2")[0], 0)
        self.assertIn("S6", run("next", SLUG)[1])
        code, out = run("ascendancy", SLUG, "--json")
        nodes = json.loads(out)["nodes"]
        start = next(s for s, n in nodes.items() if n["kind"] == "ascendancy_start")
        first = next(n["name"] for s, n in nodes.items() if n["kind"] != "ascendancy_start" and any(
            e == nodes[start]["id"] for e in n["edges"]))
        self.assertEqual(run("ascendancy", SLUG, "--set", first)[0], 0)
        self.assertEqual(run("render", SLUG)[0], 0)
        self.assertIn("S2", run("next", SLUG)[1])


if __name__ == "__main__":
    unittest.main()
