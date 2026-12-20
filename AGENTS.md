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

## Status of this version (1.0.0) — read before promising anything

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
| Ascendancy passives: list and set in allocation order (`ascendancy`) | ✅ (no optimizer: choose with the user) |
| Gem rules: support compatibility, unlock level by tier, weapons, families, limits, Spirit | ✅ (`docs/gems.md`) |
| Support ranking (shortlist) and profile hints from gems | ✅ heuristic — most real choices are "mechanic" supports the ranker does not score |
| Points per level check in the validator (regular + weapon set points) | ✅ warnings (quest-point timing is an estimate) |
| Weapon set passives (IR, emitter, importer, optimizer pass via `spec.weapon_set_allocation`) | ✅ |
| Guide generation (S9): generated tables + prose slots + prose lint | ✅ (`docs/guide-style.md`) |
| Review packet (S10), review record | ✅ (`prompts/roles/reviewer.md`) |
| Iteration (S11): feedback, locks, character state, stability, minimal-change sequencing, diff, bisect | ✅ (`docs/iteration.md`) |

If the user asks for something marked ❌, **say so plainly**.

## The workflow

`python -m buildgen next <slug>` reads the workspace and tells you the next stage, the command and the file to
write. Call it after every step. The stages, in order:

1. **Start.** `selftest`. Read `profile/local.json` if it exists (the user's standing preferences; the CLI applies
   them to new specs). Settle the language you will write in (the user's).
2. **What to build (S1a/S1).** Three entry points:
   - the user doesn't know what to play → **discovery** (`docs/discovery.md`): `discover <slug> init --request …`,
     translate their words with `discover <slug> set …` (stated vs inferred), ask the questions `elicit` returns,
     show the summary and record their confirmation (`confirm --text`), `recommend`, and let them pick
     (`choose <rank>`). Never recommend before the confirmation; never pick for them;
   - they know (class/ascendancy/skill) → write `spec.json` (`docs/spec.md`; copy one from `examples/benchmarks/`)
     and `new <slug> --name … --ascendancy … --spec spec.json`;
   - they bring a `.build` → `import <file> --slug <slug> [--spec spec.json]`.
   Always settle with the user: horizon (endgame only / campaign / whole game), respec policy (none / at chosen
   moments), banned mechanics, defence type. Ask only what changes the build; show what you assumed.
3. **Tree (S4/S5).** Confirm the profile (kinds, damage types, weapons, requirements) with the user;
   `optimize <slug> --pareto`, show the damage/defence trade-off in plain words, then `optimize <slug> --alpha …`.
   If `optimize` prints `PROFILE CHECK` warnings, an uptime in `spec.json` (often copied from a benchmark) has no
   skill or mechanic behind it: confirm with the user before delivering that tree (`docs/spec.md`).
   Keystones and mechanic notables have no modelled value and end up last: ask at which level the user wants them
   and use `promote <slug> "<name>" --at-level N` (never reorder `ir.json` by hand).
   With a respec policy: `respec-plan <slug>` first (gain × gold), then `optimize`.
4. **Skills (S2).** With the user, pick the skill set (clear, single target, movement, buffs) and supports:
   `gems supports "<skill>"`, edit `ir.json` (`bump` first if the version was delivered), `gems check <slug>`.
   Ascendancy passives: `ascendancy <slug>` lists them; choose 8 points with the user and
   `ascendancy <slug> --set "A, B, …"` (allocation order = trial order). Path nodes you leave out (small
   passives, Smith's Masterwork…) are inserted before the node that needs them and printed: tell the user,
   since they count toward the 8 points. An ambiguous path or an unknown name is refused and nothing is written.
   Build the skill set as a **progression**: at no level more than 9 skills (the limit `gems check` enforces).
   A new skill enters by taking a button and a level range from one that leaves (e.g. LT+RT: Perfect Strike 14–30 →
   Sunder 31–51 → Hammer of the Gods 52+), and the guide says which one leaves for which. Skills to try are not put
   in the `.build`: list them in the guide's optional section with the skill to drop for each.
5. **Files (S7/S8).** `render <slug>` → `.build` files + validation. Fix every error.
6. **Guide (S9).** Write the prose slots (`docs/guide-style.md`), `guide <slug>` until the lint is clean.
7. **Review (S10).** `review <slug>`; a subagent with `prompts/roles/reviewer.md` reviews `review_packet.md` (or you,
   as if seeing it for the first time, saying so); `review <slug> --record …`; fix blockers/majors.
8. **Deliver.** The `.build` files go to `Documents/My Games/Path of Exile 2/BuildPlanner/`; the guide is the
   `.md`. Tell the user what is I/T and which checkpoints to watch.
9. **Iterate (S11).** Feedback → `feedback.json` entries → the user agrees → `feedback apply` → `next` until done
   (`docs/iteration.md`). Before touching the tree ask the character's level and the version they follow
   (`character`). If the game refuses a file: `bisect`.

Gear is out of scope: only the constraints the build imposes, as notes.

## Requirements

- Python ≥ 3.10, standard library only. No `pip install` needed.
- Run every command from the repository root as `python -m buildgen <command>`.

## Where workspaces live (`BUILDGEN_HOME`)

Workspaces (`<slug>/` and `_discovery/<slug>/`) go to `builds/` in the clone by default. Set `BUILDGEN_HOME`
to keep them anywhere else, for example a folder that outlives the clone, so there is nothing to copy back and
forth between sessions:

```bash
export BUILDGEN_HOME=/mnt/project-files/builds   # any path; ~ and relative paths work
python -m buildgen selftest                       # the "builds dir" line shows the folder in use
python -m buildgen next <slug>                    # reads $BUILDGEN_HOME/<slug>/
```

- Every command reads and writes there: `import`, `new`, `bump`, `render`, `guide`, `optimize`, `discover`, `next`…
  Wherever this file or a command's output says `builds/<slug>/`, read it as `$BUILDGEN_HOME/<slug>/`.
- Set it in every shell you run the CLI from (the variable is read on each command). If it is unset, the CLI
  silently falls back to `builds/` in the clone and will not find workspaces stored elsewhere.
- The folder is created on the first write. The data snapshot, `corpus/` and `profile/local.json` stay in the clone.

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
| `import <file.build> --slug <slug> [--lang pt-BR] [--canonical]` | Bring an existing build into `builds/<slug>/` (or `$BUILDGEN_HOME/<slug>/`) |
| `new <slug> --name "<Name>" --ascendancy <Warrior3> [--lang en]` | Empty build for a class/ascendancy |
| `render <slug>` | Emit `.build` files for the current version and validate them |
| `validate <file.build>` | Validate any `.build` file |
| `bump <slug> --note "<what changes>"` | New version (copy of the current) to edit |
| `diff <slug> <a> <b>` | What changed between two versions |
| `guide <slug> [--names pt-BR]` | Render the guide (`<name> - guia.md` / `- guide.md`) and lint the prose slots; `--names` = official names of skills/passives/ascendancy in the player's client language (`docs/guide-style.md`) |
| `review <slug>` / `review <slug> --record <review.json>` | Write the S10 review packet / store the reviewer's answer |
| `feedback <slug> add <entry.json>` / `list` / `apply` / `reject --id fb-002` | Structured feedback (confirm with the user before `apply`) |
| `character <slug> --level N --version V [--missing …] [--extra …]` | The real character: what is already allocated |
| `lock <slug> --node X / --gem Y / --button "Skill=RT" [--ban]`, `unlock`, `locks` | Decisions regeneration must keep |
| `optimize <slug> [--stability high\|medium\|low\|none] [--fresh]` | With a current version: change the tree as little as possible |
| `promote <slug> "<passive>" --at-level N [--extra-points K] [--no-save]` | Allocate a keystone/mechanic notable (and its shortest path) by level N in a new version; saved in `constraints.promote` so `optimize` keeps it |
| `bisect <slug>` / `bisect <slug> --report "A=ok,B=fail"` | Find what makes the game refuse a `.build` |
| `respec-plan <slug> [--at N] [--auto 1\|2] [--free] [--migrate]` | Gain × gold of respec plans vs none (writes nothing) |
| `optimize <slug> --migrate` | Respec the character now to the endgame tree (2 eras) |
| `pob <slug> [--alternatives] [--skill X] [--item "Weapon 1=Base"]` | Optional: PoB headless numbers for the tree (needs POB_PATH + lupa) |
| `mechanics [term]` | Mechanics confirmed/refuted in game (`knowledge/mechanics.json`) |
| `discover <slug> init/set/elicit/answer/show/confirm/recommend/choose` | For users who don't know what to play (`docs/discovery.md`) |
| `ascendancy <slug> [--set "A, B, …"]` | List the ascendancy passives / write their allocation order (fills in missing path nodes) |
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
   Game names (skills, supports, passives, ascendancy) follow the player's **game client** language, which can
   differ from the language they write in: ask. If it is not English, `guide <slug> --names pt-BR` and add any
   name the lint reports as untranslated to `buildgen/locales/names/<lang>.json` (checked on poe2db).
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
  "skills": [ {"id": "Metadata/Items/Gems/SkillGemBoneshatter", "levels": [1, 100], "button": "LT+A", "note": "...",
               "supports": [ {"id": "Metadata/Items/Gems/SupportGemStunforged", "levels": [1, 100]} ]} ],
  "gear": [ {"inventory_id": "Weapon1", "note": "..."} ]
}
```

- `order` must be 1..N in allocation order; each node must connect to the class start or an earlier node.
- `button` is the skill's controller button (`A B X Y LB RB LT RT LS RS`, chords with `+`, e.g. `LT+RT`; `null` = no
  button, e.g. heralds). The emitter writes it as the `[LT+A]` tag of the in-game note and the guide generates the
  controller layout from it, so do not also type it in the note. Old IRs without the field fall back to the note's tag.
- `attr` is the choice on an attribute node: `Strength`, `Dexterity` or `Intelligence`.
- Imported builds keep their original texts (`text_raw`, `text_mode: raw`). Editing a node's fields makes
  the CLI regenerate that node's text automatically.

## Testing the instructions

`docs/blind-test.md`: how to check, in a new conversation with only the zip, that an AI can go from a vague request
to a delivered build and one iteration with these instructions alone.

## Design

The full design (pipeline stages S0–S11, optimizer, iteration, recommendation) is in
`docs/design.pt-BR.md` (Portuguese). Planned commands there that do not exist yet are not available.
