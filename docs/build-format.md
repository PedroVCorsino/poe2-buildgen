# The `.build` format (Build Planner) — what we rely on

Source: official spec at <https://www.pathofexile.com/developer/docs/game> ("Version: 1 (Experimental)"),
Path of Building's exporter (`src/Modules/BuildExportPoE2.lua`), and files tested in game.

Labels: **F** = fact from the spec/data, **T** = observed in game, **H** = hypothesis.

## Fields (F, official spec)

- `name` (required), `author`, `link`, `description`, `ascendancy` (internal id, e.g. `Warrior3`)
- `passives`: array of string ids or `{id, level_interval?, weapon_set? (0..2), additional_text?}`
- `skills`: array of string ids or `{id, level_interval?, additional_text?, support_skills?}`
  - `support_skills`: array of string ids or `{id, level_interval?, additional_text?}`
  - meta gems are **not supported** by the planner
- `inventory_slots`: `{inventory_id, slot_x?, slot_y?, level_interval?, unique_name?, additional_text?}`
- `level_interval`: `[min, max]` or a single number
- Rich text in `additional_text`: `<b>{…}`, `<i>{…}`, `<red>{…}`, `<green>{…}`, `<rgb(r,g,b)>{…}` … There are no closing tags: write `<b>{x}`, never `<b>{x}</b>` (`guide` lint warns with `close_tag`).
  Stray `{` `}` inside text break the markup.
- No limits or validation rules are documented.

## Ids

- Passive `id` = the tree node's `stringId` (e.g. `armour35`, `AscendancyWarrior3Notable6_7`). (F)
- Skill/support `id` = the gem's `gameId` from BaseItemTypes (e.g. `Metadata/Items/Gems/SkillGemBoneshatter`).
  Some are `Metadata/Items/Gem/...` (no "s"). The PoB `Gems.lua` key is often different — using it gives
  "Unrecognised skill". (T)
- `inventory_id` values seen in PoB's slot map: `Weapon1/2/3`, `Offhand1/2/3`, `Helm1`, `BodyArmour1`,
  `Gloves1`, `Boots1`, `Belt1`, `Amulet1`, `Ring1/2/3`, `Flask1` (flasks and charms by `slot_x`), `Trinket1`. (F)

## Behaviour learned in game (T)

- `level_interval [X, 100]` on a passive **hides** it until level X, so the tree looks empty at low level.
  That is why the generator always emits two files: **Full** (`[1, 100]`, level written in the text) and
  **By Level**.
- The planner seems to cache by build name: change both the internal `name` and the file name on every
  re-import (the generator puts the version in both).
- A file that passes every check can still fail to import (the "v4" case). Compare with
  `corpus/imported_ok/` and bisect by removing blocks.

## Game limits used by the validator

- Max 5 supports on a skill at the same level (F for the socket limit).
- Supports of the same family cannot be on the same skill at the same time (F, `gemFamily`).
  The same support family on *different* skills is fine (T).
- Max 9 skill gems at the same time, not counting skills granted by the weapon, shield or ascendancy
  (observed in game, **I**). `gems check` fails on it; `validate` only warns, because the planner imports
  files with more (two files in `corpus/imported_ok/` have 10).
- Max 8 paid ascendancy points (F).
