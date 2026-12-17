---
name: poe2-buildgen
description: Create, recommend, import, validate and iterate Path of Exile 2 builds (.build files for the in-game Build Planner, plus a Markdown guide) with the poe2-buildgen CLI. Use when the user asks for a PoE2 build or a recommendation of what to play, a passive tree, a guide, or to fix/change a .build file.
---

# poe2-buildgen

All instructions live in `AGENTS.md` at the repository root. Read it before doing anything; this file adds nothing
of its own.

From the repository root:

```bash
python -m buildgen selftest            # always first
python -m buildgen next <slug>         # what to do next; call it after every step
python -m buildgen discover <slug> init --request "<the user's words>"   # user doesn't know what to play
python -m buildgen import <file.build> --slug <slug>                    # user brings a build
python -m buildgen feedback <slug> add <entry.json>                     # user comes back with feedback
```
