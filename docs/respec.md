# Respec plans, campaign horizon and migration (step 7)

## Spec

```jsonc
"horizon": {"mode": "full" | "endgame" | "campaign", "to_level": 96},   // campaign: to_level defaults to 63 (I)
"respec": {
  "policy": "none" | "points" | "free",
  "points": [{"at_level": 64}],            // policy points; default: right after the campaign
  "gold_weight": 0.002,                    // score units per 1000 gold a refund costs (O: tune with the user)
  "max_nodes_per_respec": 40,              // optional hard-ish limit (the penalty doubles until it holds)
  "era_overrides": [{...profile...}, {}]   // optional: how the build plays in each era (e.g. leveling skill)
}
```

## Commands

| Command | What it does |
|---|---|
| `respec-plan <slug>` | Compares no respec with one respec right after the campaign (or `--at N`, repeatable); writes nothing |
| `respec-plan <slug> --auto 1\|2` | Tries candidate levels (end of campaign, trials, skill changes) and picks the best 1 or 2 |
| `respec-plan <slug> --free` | Upper bound: a respec at every phase |
| `respec-plan <slug> --migrate` | The character (`character.json`) respecs now to the endgame tree: what to refund, what to take, gold |
| `optimize <slug>` with `respec.policy` points/free | Writes a version with one tree per era (`ir.eras`) |
| `optimize <slug> --migrate` | Writes the migration as a 2-era version |

Each era is emitted as its own `.build` files (`<Name> vN Era 1 lvl 1-63 - Completo.build`, …). The guide shows the
tree, attributes and appendix per era and a generated **Respec at level N** block: passives to refund and to take,
estimated gold, gems that start or stop at that level.

## How it plans

1. The last era's tree is the endgame tree (pure, or, in a migration, paying for each allocated passive it drops).
2. Earlier eras are optimized at their last level, with three damage weights around the spec's; the tree whose
   route is best inside the era wins. Each passive that the next era will not keep costs `gold_weight × price/1000`.
3. Sequencing goes forwards. After a respec at level `r`, the first `points(r)` passives of the next era are what
   the character holds; refund = what was held before and is not among them.
4. Gold = refunds × `goldRespecPrices[r]` (PoB data: 15 at level 1, 866 at 44, 1,770 at 64, 10,129 at 100). That
   the price is per refunded point and the same for attribute passives is **I**.

The no-respec route used in comparisons is the normal optimizer route (it already tries an order "anchored" at the
end of the campaign: best subset for level 63 first, the rest after).

## What the numbers say (Cinder Anvil, heuristic proxies, I)

- Same skills all game: a respec right after the campaign gains **nothing** (0 refunds: the optimizer finds a
  no-respec route that is as good). `respec-plan` says so.
- Leveling with a very different setup (evasion, quarterstaff strikes) and the endgame as in the spec: +0.086 score
  during the campaign for ~7,000 gold (4 refunds at level 64); later levels lose a little because the endgame tree
  starts from what the campaign tree kept.
- Migration of the level-44 character to the current endgame tree: 5 refunds, ~4,330 gold, and large gains after
  level 55 (the v1 route was hand-made).

Present these as comparisons, never as in-game DPS/EHP.
