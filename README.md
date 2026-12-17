# poe2-buildgen

Generator and validator for **Path of Exile 2** builds. It produces `.build` files for the in-game
Build Planner and a Markdown guide. It is meant to be **driven by an AI agent**: you give the
repository (or the zip) to any AI that can run Python and ask for a build.

## Use it with an AI

1. Open this folder in an AI tool that can read files and run Python (Claude, Codex, Cursor, Copilot,
   Gemini CLI…), or upload the zip to a chat with code execution.
2. Say: *"Follow AGENTS.md and help me with a Path of Exile 2 build: …"* — anything from "I like magic and
   feeling fast, no idea what to play" to "tank Warrior with maces, no respec, guide in Portuguese".

The AI reads `AGENTS.md`, runs `python -m buildgen selftest`, and works through the CLI.
A chat-only AI (no code execution) cannot run the generator.

## Use it yourself

```bash
python -m buildgen selftest
python -m buildgen lookup "sturdy metal"
python -m buildgen discover my-build init --request "I like magic and feeling fast"
python -m buildgen import "examples/cinder-anvil/Cinder Anvil - Por Nivel.build" --slug cinder-anvil
python -m buildgen render cinder-anvil
python -m buildgen next cinder-anvil
python -m buildgen validate "path/to/any.build"
```

Requirements: Python ≥ 3.10. No dependencies.

## Status

Version 1.0.0 covers the foundation (embedded game data, import/emit/validate of `.build` files,
versioned workspaces and diffs), the passive-text classifier (`docs/stats.md`), the passive tree optimizer
(`docs/optimizer.md`), gem rules + support shortlist (`docs/gems.md`), the guide renderer with prose lint and the
review packet (`docs/guide-style.md`) and iteration: feedback, locks, character state, minimal-change
re-optimization, bisect (`docs/iteration.md`) respec plans (`docs/respec.md`), an optional Path of Building headless check (`docs/pob-headless.md`) and
discovery/recommendation (`docs/discovery.md`) —
see the status table in `AGENTS.md` and the design in `docs/design.pt-BR.md`.

## Data and license

Game data comes from [Path of Building Community (PoE2)](https://github.com/PathOfBuildingCommunity/PathOfBuilding-PoE2)
(MIT), commit recorded in `data/snapshot/*/manifest.json`. Game data © Grinding Gear Games.
