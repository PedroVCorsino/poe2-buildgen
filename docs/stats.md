# Passive text → modifiers (stage S3)

`buildgen/stats/classify.py` turns each line of passive text into structured modifiers, using the
data in `buildgen/stats/vocab.json`. No game logic is executed; it is grammar + vocabulary.

## Output

```jsonc
{"op": "more", "stat": "damage", "value": 20, "tags": [],
 "cond": [{"target": "heavy_stunned_enemies"}, {"weapon": "maces"}],
 "scope": null, "status": "modeled", "rule": "more",
 "line": "20% more Damage against Heavy Stunned Enemies with Maces"}
```

| Field | Meaning |
|---|---|
| `op` | `inc` (increased/reduced), `more` (more/less), `flat`, `extra_as`, `penetration`, `chance`, `regen_pct`, `recoup`, `speed`, `armour_applies`, `gain_on`, `flag`, … |
| `stat` | normalized stat (`armour`, `attack_speed`, `damage`, `res_fire`, `str`…). Stats not in the vocabulary get a slug of their own name and `"auto": true` |
| `tags` | for `damage`: the damage types/kinds in the phrase (`melee`, `physical`, `attack`, `fire`, `hit`, `dot`…); for `extra_as`/`penetration`: the element |
| `cond` | conditions: `weapon`, `target`, `state`, `event`, `per`, `source`, `tag`, `recently`. Known categories are normalized (`{"kind": "consumed", "what": "endurance", "n": 8}`) |
| `scope` | who/what the line applies to when it is not you: `minions`, `allies_in_your_presence`, `slam_skills`, `enemies_blinded_by_you`… |
| `status` | `modeled` · `partial` (a condition was kept only as text) · `flag` (mechanic sentence without a number) · `unknown` |

The classifier does not judge value. Deciding what a stat is worth for a build is the scoring stage.

## Coverage (version 0.2.0, snapshot 01b8050)

| Region | Understood (modeled + partial) | Flag | Unknown |
|---|---|---|---|
| Warrior + Shadow, radius 22, with their ascendancies | 95.1% | 3.2% | 1.7% |
| Whole tree | 91.4% | 5.6% | 3.0% |
| Cinder Anvil (built tree) | 97.5% | 2.5% | 0% |

Cross-check: the Cinder Anvil totals computed by this module match the hand-made table in its
guide (armour 271% + 80% body, stun 233%, aftershock chance 49%). This is a unit test.

## Adding rules

1. `python -m buildgen coverage --classes <Class> --top 30` shows the most frequent lines not understood.
2. Write a proposal file with only the additions (any of `templates`, `subjects`, `conditions`,
   `scopes`, `state_patterns`, `damage_words`, `weapons`). New templates/conditions are tried before
   the existing ones.
3. `python -m buildgen rules proposal.json` shows every line whose parse changes and flags regressions.
   **Read the parses, not only the status**: a rule can keep a line "modeled" while dropping a condition
   (e.g. turning "Mace Slam Skills" into a generic stat). The tool cannot see that.
4. `python -m buildgen rules proposal.json --apply` merges it when nothing regressed. Then run the tests.
