# Passive tree optimizer (stages S4 and S5)

## What it does

1. **Search space**: every passive of the main tree except ascendancy nodes, jewel sockets, other classes'
   starts, keystones not allowed by the spec, nodes locked to another ascendancy and nodes that mention a
   banned mechanic.
2. **Features**: each passive's text goes through the classifier (`docs/stats.md`); the modifiers relevant to
   the spec's `profile` become features (damage increased/more, extra damage, speed, crit, penetration,
   life, defence, resistances, armour vs elemental, recovery, attributes, utility). Conditional modifiers are
   weighted by uptime (`model.json` defaults, `profile.uptimes` overrides).
3. **Score**: `alpha·ln D + (1 − alpha)·ln E − attribute deficit penalty`.
   * D = increased × more × extra × speed × crit × penetration.
   * E = life pool × armour/evasion mitigation against a reference hit for the level (PoB monster damage and
     accuracy tables, PoB armour formula) × resistances × recovery.
4. **Search**: greedy (best score gain per point, paths up to 10 nodes) + large-neighbourhood local search
   (remove the 1–8 least valuable leaves, refill greedily, keep if better). Deterministic.
5. **Sequencing**: the chosen tree is ordered for leveling by the same rule, scoring each step at the level
   where those points become available; points per level = level − 1 + quest points (`model.json` →
   `quest_points`; the timing per level is taken from the builds that agree, I). Most sources say the 24 campaign
   points are normal points that can also be spent as weapon set points (99 + 24 = 123); one 1.0 page calls them
   weapon-set-only. `quest_points.mode = "weapon_set_only"` switches to that reading.
   **Weapon set passives** (only if `spec.weapon_set_allocation`, e.g. `{"1": 6, "2": 4}`): after the regular
   tree is fixed, each set gets its own greedy pass (no keystones, no jewel sockets), paid from the same pool:
   the regular budget shrinks by `max(set 1, set 2)`. They are placed after the regular route in level order.
6. **Attributes**: each attribute node gets Str/Dex/Int by the largest deficit 12 levels ahead (spare points go
   to `primary_attribute`).
7. **Horizon `full`**: three trees (alpha − 0.1, alpha, alpha + 0.1) are sequenced and the one with the best
   final score + leveling score is kept. `endgame`: only the final tree.

## Benchmark (`python -m buildgen bench`, version 0.3.0)

The hand-made routes of three builds, evaluated with the **same** model and the same number of points:

| Build | Points | Optimizer tree that beats the manual one in both proxies | Node overlap |
|---|---|---|---|
| Cinder Anvil | 119 | alpha 0.6: damage +14%, survival +38% | 0.34 |
| Ve se joga ate o fim Pedro | 119 | alpha 0.6: damage +42%, survival +20% | 0.22 |
| Sorrowstead | 106 | alpha 0.5: damage +67%, survival +45% | 0.15 |

**Read this correctly.** The comparison uses the optimizer's own model, so "better" means "better by these
assumptions", not "better in game". Low overlap means the trees differ a lot. Sorrowstead's route is built
around Impale/Darkness mechanics the model barely values, so its manual tree looks weak here; that is a
limit of the model, not proof the manual tree is bad. PoB (headless, planned) or play-testing is the referee.

## Known limits

* Values of mechanics without a number (Darkness, Shades, Glory, Lucky beyond the one rule) come only from
  `utility` / `flag_values` in the spec.
* Mana sustain, ailments, ascendancy interactions and keystones are not modeled. Use `required_nodes` for
  must-haves (e.g. a mana-cost notable) and `allow_keystones` deliberately.
* Keystones and mechanic notables (lines with status `flag`/`unknown`) score ~0, so the sequencer puts them at the
  end of the leveling order. Say when the user wants them with `promote <slug> "<name>" --at-level N` (or
  `constraints.promote` in the spec): the node and its shortest path are moved so it is allocated by that level,
  the rest keeps its order, and nodes at the end are dropped if the path adds points.
* Reference defence per level, uptimes and recovery weights are assumptions (`model.json`).
* Respec policies other than `none`, the `campaign` horizon and ascendancy node choice are not implemented yet.
