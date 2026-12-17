# AGENTS.md — PoE2 build generator

You are an AI agent driving this repository to create or change **Path of Exile 2** builds for a
user. This file is the single source of instructions; `CLAUDE.md` and `skills/poe2-buildgen/SKILL.md`
only point here.

## What this tool is

A deterministic Python CLI. **It never calls an AI.** You run the commands, you make the judgment
calls (interpreting what the user wants, writing notes and guide prose), and you record every
judgment in a file the CLI validates. Outputs are:

- `.build` files for the in-game Build Planner (`Documents/My Games/Path of Exile 2/BuildPlanner/`)
- a guide in Markdown: tables generated from the build + prose you write in slots

## Status of this version (0.9.0) — read before promising anything

| Capability | Status |
|---|---|
| Data snapshot (tree, gems, slots) embedded, offline | ✅ |
| Import an existing `.build` into a versioned workspace | ✅ |
| Emit `.build` files (Full / By Level / Tree only), localized labels | ✅ |
| Validate any `.build` (official spec, ids, path connectivity, ascendancy, support families/limits) | ✅ |
| Versions, diff between versions, stage cache | ✅ |
| `lookup` passives and gems by name/stat | ✅ |
| Passive text → structured modifiers (S3), coverage report, rule proposals, build totals | ✅ (95% of Warrior+Shadow text, 91% of the whole tree; see `docs/stats.md`) |
| Discovery / recommendation (S1a) with confirmation locks | ✅ heuristic (`docs/discovery.md`) |
| Tree optimizer (S4), level sequencing (S5), attribute choices; horizons `full` and `endgame`, respec `none` | ✅ heuristic model — see `docs/optimizer.md` for limits |
| Respec plans (eras, gold cost, auto levels, migration), horizon `campaign` | ✅ heuristic (`docs/respec.md`) |
| Path of Building headless as an optional check of finalists (`pob`) | ✅ optional: lupa + a PoB checkout (`docs/pob-headless.md`) |
| Ascendancy node choice (optimizer) | ❌ not yet: choose with the user, write `tree.ascendancy` |
| Gem rules: support compatibility, unlock level by tier, weapons, families, limits, Spirit | ✅ (`docs/gems.md`) |
| Support ranking (shortlist) and profile hints from gems | ✅ heuristic — most real choices are "mechanic" supports the ranker does not score |
| Points per level check in the validator (regular + weapon set points) | ✅ warnings (quest-point timing is an estimate) |
| Weapon set passives (IR, emitter, importer, optimizer pass via `spec.weapon_set_allocation`) | ✅ |
| Guide generation (S9): generated tables + prose slots + prose lint | ✅ (`docs/guide-style.md`) |
| Review packet (S10), review record | ✅ (`prompts/roles/reviewer.md`) |
| Iteration (S11): feedback, locks, character state, stability, minimal-change sequencing, diff, bisect | ✅ (`docs/iteration.md`) |

If the user asks for something marked ❌, **say so plainly**.

**Making a new tree:** write `spec.json` (`docs/spec.md`; copy one from `examples/benchmarks/`), create the
workspace with `new <slug> --name … --ascendancy … --spec spec.json`, run `optimize <slug> --pareto`, show the
user the trade-off and confirm, then `optimize <slug> --alpha <chosen>`. Skills: choose them with the user, shortlist
supports with `gems supports`, write them into `ir.json` (`skills[].supports[]`, ids from `lookup`/`gems`), run
`gems check`, then `render`. `gems profile` turns the chosen gems into profile hints for the next `optimize`.
Gear is out of scope (only the constraints the build imposes, as notes).

**Iteration:** when the user comes back with feedback or a request, follow `docs/iteration.md`: write
`feedback.json` entries, show the effects in plain words, `feedback apply` after the user agrees, then `next` until
`done`. Ask for the character's level and the version they follow (`character`) before changing the tree: with
respec `none`, what is already allocated never changes.

**Guide and review:** after `render`, write the prose slots in `builds/<slug>/versions/v<N>/prose/<slot>.md`
(`docs/guide-style.md`), run `guide <slug>` until the lint is clean, then `review <slug>` and give
`review_packet.md` to a reviewer: a subagent created with `prompts/roles/reviewer.md` if your environment has
subagents, otherwise evaluate the packet yourself as if seeing it for the first time and say so in `reviewer`.
Record the answer with `review <slug> --record <file.json>`. `next <slug>` tells you which of these is pending.

## Requirements

- Python ≥ 3.10, standard library only. No `pip install` needed.
- Run every command from the repository root as `python -m buildgen <command>`.

## Always start with

```bash
python -m buildgen selftest
```

If it fails, stop and report the failing check to the user.

## Commands

| Command | Use |
|---|---|
| `selftest` | Check Python, the data snapshot and the golden examples |
| `lookup <term>` | Find passive ids (`stringId`) and gem ids (`gameId`) by name, id or stat text |
| `import <file.build> --slug <slug> [--lang pt-BR] [--canonical]` | Bring an existing build into `builds/<slug>/` |
| `new <slug> --name "<Name>" --ascendancy <Warrior3> [--lang en]` | Empty build for a class/ascendancy |
| `render <slug>` | Emit `.build` files for the current version and validate them |
| `validate <file.build>` | Validate any `.build` file |
| `bump <slug> --note "<what changes>"` | New version (copy of the current) to edit |
| `diff <slug> <a> <b>` | What changed between two versions |
| `guide <slug>` | Render the guide (`<name> - guia.md` / `- guide.md`) and lint the prose slots |
| `review <slug>` / `review <slug> --record <review.json>` | Write the S10 review packet / store the reviewer's answer |
| `feedback <slug> add <entry.json>` / `list` / `apply` / `reject --id fb-002` | Structured feedback (confirm with the user before `apply`) |
| `character <slug> --level N --version V [--missing …] [--extra …]` | The real character: what is already allocated |
| `lock <slug> --node X / --gem Y / --button "Skill=RT" [--ban]`, `unlock`, `locks` | Decisions regeneration must keep |
| `optimize <slug> [--stability high\|medium\|low\|none] [--fresh]` | With a current version: change the tree as little as possible |
| `bisect <slug>` / `bisect <slug> --report "A=ok,B=fail"` | Find what makes the game refuse a `.build` |
| `respec-plan <slug> [--at N] [--auto 1\|2] [--free] [--migrate]` | Gain × gold of respec plans vs none (writes nothing) |
| `optimize <slug> --migrate` | Respec the character now to the endgame tree (2 eras) |
| `pob <slug> [--alternatives] [--skill X] [--item "Weapon 1=Base"]` | Optional: PoB headless numbers for the tree (needs POB_PATH + lupa) |
| `mechanics [term]` | Mechanics confirmed/refuted in game (`knowledge/mechanics.json`) |
| `discover <slug> init/set/elicit/answer/show/confirm/recommend/choose` | For users who don't know what to play (`docs/discovery.md`) |
| `discover-eval` | Run the scripted discovery cases (writes `docs/discovery-eval.md`) |
| `next <slug>` | What to do next for this workspace |
| `classify "<mod line>"` / `classify --node <sid>` | How a line of passive text is understood |
| `coverage [--classes Warrior,Shadow] [--build <file or slug>]` | How much passive text is understood; most frequent gaps |
| `rules <proposal.json> [--apply]` | Test (then merge) new classifier rules; shows every changed parse |
| `totals <file.build or slug> [--stat armour]` | Sum of a build's passive modifiers, grouped by stat and condition |
| `optimize <slug> --pareto` | Show the damage/survival trade-off for this spec (writes nothing) |
| `optimize <slug> [--alpha 0.6] [--budget N]` | Optimize the tree from `spec.json`, sequence it, write a new version and render it |
| `bench` | Compare the optimizer with the hand-made routes in `examples/benchmarks/` |
| `gems check <slug or .build>` | Gem rules; with a workspace it also checks weapons/Spirit from the spec |
| `gems supports "<skill>" [--level N] [--with "A,B"]` | Compatible supports with an estimated damage gain + mechanic supports |
| `gems profile <slug or .build> [--main "A,B"]` | Suggested profile fields (kinds, types, weapons, attribute needs) from the gems |
| `gems bench` | Compare the rules/ranker with the support choices of the known-good builds |
| `package` | Zip the generator for distribution (excludes `builds/`) |
| `ingest --pob <path>` | Rebuild the data snapshot from a Path of Building PoE2 checkout (needs git + internet) |

Add `--json` to any command for machine-readable output.

## Rules

1. **Never invent ids.** Passive ids are the tree `stringId` (e.g. `armour35`). Skill and support ids are
   the gem `gameId` (e.g. `Metadata/Items/Gems/SkillGemBoneshatter`) — not the display name, not the PoB key.
   Get them from `lookup`.
2. **Never edit `.build` files directly.** Edit `builds/<slug>/versions/v<N>/ir.json`, then `render`.
   The `.build` files and the guide are renderings of the IR.
3. **Every change is a new version.** `bump`, edit, `render`. Old versions stay.
4. **Do not undo what the user accepted.** Respect `locks.json`; if a request conflicts with a lock,
   say which lock is in the way.
5. **Label claims about game mechanics**: **F** = fact from data/docs, **I** = inference/estimate,
   **T** = only testable in game. Do not present an I or T as an F.
6. **Ask before you assume** when the request is ambiguous and the answer changes the build
   (class, weapon, defence type, respec policy). Confirm what you understood before building.
7. **Language:** code, ids and this repo are English. Texts shown to the user (notes in `ir.json`,
   guide) use the language the user asked for or wrote in. Set `meta.lang` (`en`, `pt-BR` built in;
   for others copy `buildgen/locales/en.json` to `builds/<slug>/locales/<lang>.json` and translate the values).
8. **File names** you hand to the user: letters, digits, spaces, `.`, `_`, `-` only (the CLI does this).
9. **Classifier rules:** add rules only through `rules <proposal.json>`, and read the changed parses it
   prints before `--apply` — a rule can keep a line "modeled" while silently dropping a condition.
   Lines with status `flag`/`unknown` have no numeric effect; describe them in prose and label them **I** or **T**.
10. **Optimizer numbers are proxies.** Damage/survival from `optimize` come from a heuristic model whose
    assumptions are in `spec.json` → `profile` and `buildgen/optimize/model.json`. Present them as comparisons
    (label I), never as in-game DPS or EHP. State the profile assumptions you chose and ask the user to confirm them.
11. **Support choices are judgement.** The ranker's number is a hint (I). When you pick a support, say what it
    does for this skill in one line; never pick one the rules reject.
12. **Import failures in game** are not caught by the validator alone. If the planner rejects a file,
   tell the user and compare with the known-good files in `corpus/imported_ok/`.
13. **Guide prose never restates the build by hand.** Tables of nodes, skills, supports, levels, attributes and
    gear are generated; prose explains them. Every number in prose must be in the generated data or sit on a
    line labelled **F**/**I**/**T** (`guide` lints this). Fix lint errors in the prose, not by adding labels you
    cannot justify.
14. **Passive points:** 99 from levels + 24 from campaign quests (default; `model.json` → `quest_points.mode`).
    The 24 can also be spent as weapon set points: each set holds up to 24 weapon-set-only nodes, paid from the
    same pool as `regular + max(set 1, set 2)`. Sources disagree in places and the quest timing per level is an
    estimate: say so (I) when the user relies on exact levels.
15. **Feedback is applied only after the user agrees** with what you understood. Record their words in `text`;
    never apply a lock, ban or removal the user did not ask for.

## IR quick reference

See `buildgen/model/ir.py` (docstring) for the full shape. The parts you will edit most:

```jsonc
{
  "meta": {"name": "...", "version": 2, "lang": "pt-BR", "text_mode": "canonical"},
  "ascendancy": "Warrior3",
  "tree": {
    "start": {"sid": "marauder594"},
    "nodes": [ {"sid": "melee17", "order": 1, "level": 2, "phase": "Ato 1", "attr": null, "note": "..."} ],
    "weapon_set_nodes": [ {"sid": "...", "set": 1, "order": 1, "level": 70, "note": "..."} ],
    "ascendancy": [ {"sid": "AscendancyWarrior3Notable6_7", "trial": 1, "level": 25, "index": 1, "free": false, "note": "..."} ]
  },
  "skills": [ {"id": "Metadata/Items/Gems/SkillGemBoneshatter", "levels": [1, 100], "note": "...",
               "supports": [ {"id": "Metadata/Items/Gems/SupportGemStunforged", "levels": [1, 100]} ]} ],
  "gear": [ {"inventory_id": "Weapon1", "note": "..."} ]
}
```

- `order` must be 1..N in allocation order; each node must connect to the class start or an earlier node.
- `attr` is the choice on an attribute node: `Strength`, `Dexterity` or `Intelligence`.
- Imported builds keep their original texts (`text_raw`, `text_mode: raw`). Editing a node's fields makes
  the CLI regenerate that node's text automatically.

## Design

The full design (pipeline stages S0–S11, optimizer, iteration, recommendation) is in
`docs/design.pt-BR.md` (Portuguese). Planned commands there that do not exist yet are not available.
