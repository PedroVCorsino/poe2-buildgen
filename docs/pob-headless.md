# Path of Building headless (step 8 spike) — result and decision

## How it runs

`python -m buildgen pob <slug> [--pob PATH] [--skill NAME] [--level 90] [--item "Weapon 1=Giant Maul"] [--alternatives]`

Optional. Needs a PathOfBuilding-PoE2 checkout with `src/` and `runtime/` (env `POB_PATH` or `--pob`; ideally at the
snapshot commit) and `pip install lupa` (ships LuaJIT). Nothing else in the generator depends on it.

`buildgen/pob/prelude.lua` makes PoB's own `HeadlessWrapper.lua` run inside lupa: an ASCII shim for `lua-utf8`,
file loading that tolerates a BOM/header line, `arg = {}`, no stdin. `pobeval.lua` creates a build (reference
normal items + one socket group pasted in PoB's text format) and evaluates a node list.

## Measurements (snapshot `01b8050`, Cinder Anvil, level 90, 2 CPU sandbox)

| What | Value |
|---|---|
| Startup (load tree, gems, uniques) | 2.6–2.9 s |
| One tree evaluation (import node list + full calculation) | ~85 ms mean, 214 ms max (30 evaluations) |
| Heuristic model, one evaluation | microseconds (it runs inside the search thousands of times per second) |

Rank agreement between the heuristic proxies and PoB on 15 trees (manual route, optimizer at 6 damage weights,
8 random perturbations of the manual route; data in `docs/pob-spike-cinder.json`):

| Pair | Spearman |
|---|---|
| model damage vs PoB Boneshatter DPS | 0.92 |
| model damage vs PoB Rolling Slam DPS | 0.92 |
| model survival vs PoB EHP | 0.98 |
| model survival vs PoB armour | 0.87 |

Magnitudes disagree more than ranks. Example: the hand-made route vs the optimizer at alpha 0.5 — the model says
same damage and +84% survival; PoB says the hand-made route has +19% Boneshatter DPS and the optimizer +35% EHP.
The model overstates survival differences and misses some of the manual route's damage (PoB applies its default
configuration, so conditional bonuses such as "against Heavy Stunned enemies" count only when configured; it does
not compute aftershocks either).

## Decision (§8)

- ~85 ms per evaluation is under the 100 ms bar from the design, so PoB *could* run inside the local search
  (1,000 evaluations ≈ 90 s). We do **not** do that by default: the heuristic ranks trees almost like PoB, is
  thousands of times faster, and ships in the zip; PoB is a 450 MB checkout plus a native dependency.
- **Use PoB to check finalists**: `pob <slug> --alternatives` evaluates the current tree and three optimizer trees and
  reports rank agreement. When it disagrees with the model on the choice the user is about to make, say so and
  prefer PoB's direction (still label it I: PoB is a model too).
- **Calibration** (open): survival weights in `model.json` look too strong relative to PoB EHP; fitting them to PoB
  on a few builds is the next improvement, not a runtime dependency.
