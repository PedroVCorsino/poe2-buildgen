# Guide style (S9)

The guide is `builds/<slug>/versions/v<N>/<name> - guia.md` (`- guide.md` in English), rendered by
`python -m buildgen guide <slug>`. It has two kinds of content:

- **Generated** (between `<!-- GEN:… -->` and `<!-- /GEN -->`): ascendancy table, skills/supports/buttons table,
  controller layout (one row per button with its skills in level order, free levels, and ⚠ when two skills share a
  button at the same levels; built from `skills[].button`),
  tree phases and notables, weapon set nodes, tree sums per phase, attributes vs gem requirements, gear notes,
  file list with validation results, node-by-node appendix. They come from `ir.json` and the snapshot, so they
  cannot disagree with the `.build` files. Do not copy them into prose. To change them, change the IR.
- **Prose** (after `<!-- PROSE:<slot> -->`): what you write, one file per slot in
  `versions/v<N>/prose/<slot>.md`, in the user's language. `bump` copies prose to the new version.

## Slots

| Slot | Required | What goes there |
|---|---|---|
| `summary` | yes | 2–5 sentences in a blockquote: what the build is, where damage and defence come from, respec policy, points at the end of the campaign. Recent changes from feedback go here too |
| `how_it_works` | yes | The core interactions (what enables what), each with F/I/T |
| `ascendancy` | no | Why these ascendancy nodes and this order, beyond the effects table |
| `rotation` | yes | Button mnemonics, bosses (numbered steps), defensive answers. The button mapping is generated (controller layout): do not retype it, refer to it. Set the buttons in `ir.json` → `skills[].button` |
| `checkpoints` | no (strongly advised with respec `none`) | Table: level · test (T) · what to do if it fails, with a deadline when the tree depends on it |
| `tree` | no | Why the route is ordered this way, key points (point number), limits of the model |
| `defense` | no | Defence model and its numbers (label I), weak spots |
| `resources` | no | Mana and Spirit: costs, regen, what to do if it does not close |
| `gear` | no | What the generated gear notes do not say: affix priority, why a base |
| `risks` | yes | Table: item · type (F/I/T) · what to do |
| `optional` | no | Gems or nodes outside the `.build` and when they are worth it (may name things not in the build) |

A missing required slot renders as a visible `TODO` and fails the lint.

## Labels and numbers

- **F** = in the game data or an official source; **I** = estimate or inference (including every number from a
  model or script of yours); **T** = only testing in game will tell.
- Accepted label forms: `(F)`, `**F**`, `[F]`, and combinations like `(F/I)`. Put the label on the same line
  (paragraph line, list item or table row) as the claim: the lint checks line by line.
- Every number in prose must either appear in the generated data (tables, the texts of this build's nodes, gem and
  gear notes) or be on a labelled line. Percentages must match percentages. Integers below 10 are ignored.
  Bare integers are checked weakly (the appendix contains every order and level number), so be careful with
  them yourself.
- Naming a gem or passive that is not in the build is a warning (fine in `optional`, on lines labelled T, e.g. a
  plan B, and on revision lines that name the version, e.g. "**v2:** Flare saiu…"). Naming one that the previous
  version had and this one removed is an **error**: after an iteration the text must follow the build. Skill notes
  in `ir.json` that name a removed passive are errors too (they go into the `.build` comments).

## Names in the player's language

The data only has English names. When the player's game client is in another language, render the guide with
`python -m buildgen guide <slug> --names pt-BR`: skills, supports, passives, ascendancy and class come out with the
official names from the name table, so the player finds them on screen. The choice is stored in `ir.json`
(`meta.names`), kept by `bump`, and `--names en` turns it off. It is independent of `meta.lang` (labels and prose):
a player can read a Portuguese guide with the client in English. The `.build` files do not change (they hold ids;
the game shows its own names). Passive effect texts stay in English.

- Tables: `buildgen/locales/names/<lang>.json`, keyed by the English name, sections `classes`, `ascendancies`,
  `gems`, `passives`. Source for pt-BR: `poe2db.tw/pt/<English_Name>` (fetch the page; check the name shown).
  The official client names are also in the game data export at
  `https://raw.githubusercontent.com/repoe-fork/dat-export/master/current/poe2/heuristics/csv/` (`PassiveSkills.csv`
  by passive `Id` = `stringId`, `BaseItemTypes.csv` by gem `Id` = `gameId`; column `Name (Portuguese)`): match by id,
  since a few English names map to two Portuguese ones (Shock Chance).
  A test checks that every key is a real English name in the snapshot.
- A name the table lacks stays in English and the lint warns (`untranslated_name`, all names listed). Add the
  checked names to the table in the repo (or, for one build only, to `builds/<slug>/locales/names.<lang>.json`,
  whose entries win), never by editing the rendered guide.
- Write prose with the same names. The lint warns (`english_name`) when prose uses the English name of a gem or
  notable of the build that the table translates.

## Tone

Written for a player, in the user's language. Short sentences, bold for buttons and key nodes, tables for
anything with more than three comparable items. No marketing, no recap at the end. Say what is uncertain.

## Lint and review

```bash
python -m buildgen guide <slug>          # renders + lints; exit code 1 while there are lint errors
python -m buildgen review <slug>         # writes versions/v<N>/review_packet.md
python -m buildgen review <slug> --record review.json
```

The reviewer role is `prompts/roles/reviewer.md`; the answer format is `prompts/schemas/review.json`. After acting
on a finding, set its `status` to `fixed` or `rejected` and record it again. `next <slug>` reports `done` only
when the lint is clean and no blocker/major finding is open.

Example: `examples/cinder-anvil/` (prose, rendered guide, review).
