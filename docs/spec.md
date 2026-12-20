# `spec.json` — what the optimizer needs

Each workspace has `builds/<slug>/spec.json`. Create it with `new … --spec file.json` or
`import … --spec file.json`; edit it by hand afterwards. Complete examples: `examples/benchmarks/*.json`.

```jsonc
{
  "name": "Cinder Anvil",
  "class": "Warrior",                 // tree class (python -m buildgen lookup <class> / error lists them)
  "ascendancy": "Warrior3",           // internal id; node-level ascendancy choice is not optimized yet
  "lang": "pt-BR",                    // language of texts shown to the user
  "horizon": {"mode": "full", "to_level": 96},   // "full" (1 → to_level) or "endgame" (final tree only)
  "respec": {"policy": "none"},       // only "none" is implemented
  "objective": {"archetype": "balanced", "alpha": null},
  "constraints": {
    "banned_mechanics": ["totem"],    // drops passives that mention Totem(s), Trap(s), Mine(s), Minion(s)…
    "banned_nodes": [],               // stringIds or names
    "required_nodes": [],             // stringIds or names; always taken (e.g. a notable the user insists on).
                                      // An unknown name, a required node the constraints exclude, or one that
                                      // does not fit in the budget stops `optimize` with an error.
    "allow_keystones": [],            // keystones are never taken unless listed here
    "promote": []                     // [{"node": "Avatar of Fire", "level": 25}]: allocated by that level
  },
  "profile": { … see below … }
}
```

`promote` is for passives the model gives no value (keystones, mechanic notables such as Avatar of Fire,
Giant's Blood, Hollow Palm Technique, Kaom's Roar): without it the sequencer puts them last. Each entry is
required (and allowed, if a keystone) and, after sequencing, moved with its shortest path so it lands at or
before the last point of that level. `python -m buildgen promote <slug> "<name>" --at-level N` writes the entry
and applies it to the current tree in a new version. Points the character already allocated are never moved.

## `objective`

| archetype | alpha (damage weight) |
|---|---|
| `tank` | 0.25 |
| `balanced` | 0.5 |
| `hit_damage` | 0.75 |
| `dps` | 0.8 |
| `crit` | 0.75 |

`alpha` overrides the archetype. Score = `alpha·ln(damage proxy) + (1 − alpha)·ln(survival proxy)`
minus a penalty for missing attributes. Use `optimize <slug> --pareto` to show the user the trade-off
before choosing.

## `profile` (every value is an assumption — label it I when you explain it)

| Field | Meaning | Example |
|---|---|---|
| `weapons` | condition slugs that count as "your weapon" | `["maces", "two_handed_weapons", "two_handed_melee_weapons", "melee_weapons"]` |
| `kinds` | what the damage is | `["attack", "melee", "area", "slam", "strike", "hit"]` |
| `types` | damage type split (sums to ~1) | `{"physical": 0.6, "fire": 0.4}` |
| `tags` | extra words that skill-scoped lines may require ("Empowered Attacks deal…") | `["mace", "empowered"]` |
| `defense` | `armour`, `evasion`, `energy_shield` (one or more) | `["armour"]` |
| `base_crit` | weapon/skill base critical chance, % | `5` (maces), `15` (daggers) |
| `speed_weight` | how much attack/cast speed matters (0 if the main skill ignores speed) | `0.5` |
| `uptimes` | override how often a condition holds. Keys: `target:<slug>`, `state:<slug>`, `state:<kind>:<what>`, `scope:<slug>`, `event:<slug>`, `per:<slug>` (`per` = stack count) | `{"target:heavy_stunned_enemies": 0.5, "scope:empowered_attacks": 0.25}` |
| `utility` | damage-equivalent value per 1 point of a stat the model does not know (in % of damage) | `{"stun_buildup": 0.1, "cause_an_aftershock": 0.5}` |
| `utility_defense` | same, for survival | `{"stun_threshold": 0.05}` |
| `flag_values` | give a value to a mechanic sentence | `[{"match": "is_lucky", "feature": "dmg_more_log", "value": 0.22}]` |
| `allies` | actor scopes that help you (`minions`, `companions`) | `[]` |
| `requirements` | attribute needs over levels: `[[level, value], …]` (gems + weapon + armour) | `{"str": [[1, 23], [28, 52], [96, 157]]}` |
| `primary_attribute` | where spare attribute points go | `"str"` |

Find stat and condition slugs with `python -m buildgen classify "<line>"` or `classify --node <id>`.

**Profile check.** `optimize` and `gems check <slug>` compare the profile with the build and warn
(`profile_mismatch`) when an uptime is given to a mechanic nothing in the IR provides: allies/minions,
Endurance/Frenzy/Power Charges, channelling, shapeshifting, empowered attacks. Evidence is the IR's skills and
supports, skills granted by allocated passives (`Grants Skill: …`) and passive lines that grant charges. It also
warns when allocated passives count on such a mechanic through a `model.json` default. Typical cause: a spec copied
from `examples/benchmarks/` whose uptimes belong to another build. Confirm with the user, then set the uptime to 0
(or add the missing skill) and re-run `optimize`. The evidence is heuristic (I).
