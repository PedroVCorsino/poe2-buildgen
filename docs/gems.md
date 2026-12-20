# Gems: rules, ranking and profile hints (stage S2)

## Rules checked (`gems check`, and `validate` / `render` automatically)

| Rule | Source | Severity |
|---|---|---|
| Support compatible with the skill (require/exclude skill-type expressions; the skill's types include the `addSkillTypes` of the other supports) | F — PoB `doesTypeExpressionMatch` | error |
| Gem not planned before it unlocks: tier T needs the character level of gem level T (tier 11 → level 41) | F — gem level table; matches all 122 support choices in the known-good builds | error |
| Skill usable with the build's weapons (needs `profile.weapon_items` in the spec) | F — `weaponTypes` | error |
| Same support family twice on one skill at the same levels; more than 5 supports | F | error |
| More than 9 skill gems at once (skills granted by the weapon, shield or ascendancy, e.g. Sword Slash, Parry, Raise Shield, Manifest Weapon, do not count) | I (observed in game) | error in `gems check`; warning in `validate` / `render` (the planner imports such files) |
| Spirit reserved by persistent skills vs. campaign Spirit (30 act 1, +30 act 3, +40 act 5; levels 10/35/55 assumed) | amounts: web guides for 1.0; levels: I | warning |
| Meta gems | F — not supported by the Build Planner | warning |

Spirit from gear is not counted; put it in `profile.spirit_bonus` (or a custom `profile.spirit_schedule`).

## Support ranking (`gems supports "<skill>" [--level N] [--with A,B] [--types JSON]`)

Lists every compatible support unlocked at that level (no family already on the skill) and estimates
the damage gain from the support's stat ids: *more* damage that applies to the skill's types, speed, extra
damage as an element. `cond` marks supports that only work under a condition (combo, rage, cooldown,
target state…), counted at half. Supports whose value is not damage are listed as **mechanic**, unscored.
Lineage (unique) supports are hidden unless `--lineage`.

**How good is it?** `gems bench` against the 122 support choices in the known-good builds (0.4.0):

| | |
|---|---|
| compatible with their skill | 122/122 |
| unlocked by the planned level | 122/122 |
| choices the ranker can score | 51 |
| of those, in its top 5 / top 10 | 13 / 23 |
| mechanic choices (not scored) | 71 |

So the ranker is a **shortlist**, not a decision: most real choices are made for what a support does
(stun, charges, aftershock, mana), and even among damage supports it agrees with the guides less than
half the time in its top 10. The AI chooses, explains why, and the user confirms.

## Profile hint (`gems profile <slug or .build> [--main "Skill A,Skill B"]`)

Suggests `kinds`, `types`, `weapons`, `weapon_items` and attribute requirements over levels from the chosen
gems (requirement formula from PoB; reproduces the 157 Str at level 90 of the Cinder Anvil guide). Weapon and
armour requirements are not included. Show the suggestion to the user before copying it into `spec.json`.
