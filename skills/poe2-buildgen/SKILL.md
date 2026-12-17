---
name: poe2-buildgen
description: Create, import, validate and iterate Path of Exile 2 builds (.build files for the in-game Build Planner, plus a Markdown guide) with the poe2-buildgen CLI. Use when the user asks for a PoE2 build, passive tree, or to fix/change a .build file.
---

# poe2-buildgen

All instructions live in `AGENTS.md` at the repository root. Read it before doing anything.

Quick start, from the repository root:

```bash
python -m buildgen selftest
python -m buildgen lookup "<passive or gem name>"
python -m buildgen import <file.build> --slug <slug>
python -m buildgen render <slug>
python -m buildgen guide <slug>     # after writing prose slots
python -m buildgen next <slug>      # what is pending
```
