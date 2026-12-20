# Iteration (S11)

A build is a versioned workspace (`builds/<slug>/`). Every request or piece of feedback after the first version is
an iteration: the user's words become structured entries, only the affected stages run again, and the new version
changes as little as possible.

## Files

| File | What it holds |
|---|---|
| `spec.json` | the current request (profile, objective, constraints, horizon, respec, `iteration.stability`) |
| `versions/vN/spec.json` | the spec version N was made with (to tell what a change touched) |
| `feedback.json` | structured feedback, see below |
| `locks.json` | decisions that regeneration must keep (`lock`, `unlock`, `locks`) |
| `character.json` | the real character: level, followed version, deviations (`character`) |
| `state.json` | stages that must run again (`pending`) and which feedback asked for them |
| `CHANGELOG.md` | one line per version, feedback application, lock change |
| `knowledge/mechanics.json` (repo) | mechanics confirmed or refuted in game, shared by every build |

## Flow

1. **Turn the user's words into entries** (`feedback.json` format in `buildgen/iterate/feedback.py`):
   `python -m buildgen feedback <slug> add entry.json`. One entry per thing the user said; `text` keeps their words.
2. **Show the effects in plain words and get a yes.** Nothing is applied before that.
3. `python -m buildgen feedback <slug> apply` — spec, locks, character and knowledge change; skill/support edits
   go into a new version right away; `state.json` records what must run again.
4. `python -m buildgen next <slug>` says what is pending, in pipeline order:
   - **S2** skills/supports changed → pick supports for new skills, `gems check <slug>`;
   - **S4** the tree must change → `optimize <slug>`;
   - render → guide (fix the prose: the lint fails on passives or gems this version removed) → review.
5. Show the user `versions/vN/diff.md`.

## What the optimizer keeps

- **Character prefix.** With respec policy `none` and a `character.json`, every passive the character already has
  (followed version, up to its level, minus `missing`, plus `extra`) stays first, in the same order, with the same
  attribute choices. The diff states the number of changes up to the character's level; it must be 0.
- **Stability.** The search starts from the current tree and pays `mu` for each of its passives it drops.
  Passives whose value the change touched (their modelled features differ between the old and the new spec) are
  free to go; an objective change (alpha/archetype) touches every passive. Presets (`--stability` or
  `spec.iteration.stability`): `high` 0.02 (default: with no change in the spec the tree stays identical),
  `medium` 0.006, `low` 0.001, `none` 0. `--fresh` ignores the current tree.
- **Locks.** `lock <slug> --node "Skullcrusher"` keeps a passive, `--ban` forbids it; `--gem` the same for gems;
  `--button "Rolling Slam=RT"` keeps a skill on a button (`skills[].button` in the IR). Render reports any violation as an error.
- **Sequence.** Kept passives keep their relative order; a removed passive's slot goes to the best new passive
  reachable at that point (or as soon as one becomes reachable), so later passives move by a few levels at most.

## Feedback kinds and effects

Kinds: `mechanic_confirmed`, `mechanic_refuted`, `preference`, `dislike`, `request`, `import_bug`, `patch`, `note`.

| Effect | Example | Runs again |
|---|---|---|
| `assumption` | `{"type": "assumption", "key": "state:consumed:endurance", "value": 0.0}` | S4 |
| `profile` / `objective` / `horizon` / `respec` | `{"type": "objective", "set": {"archetype": "tank"}}` | S4 |
| `constraint` | `{"type": "constraint", "ban_mechanics": ["minion"]}` | S4 |
| `lock` | `{"type": "lock", "kind": "node", "target": "Skullcrusher", "mode": "keep"}` | S4 / S2 / S7 |
| `skill` | `{"type": "skill", "action": "remove", "gem": "Earthquake"}` (add, replace, relevel, button) | S2 |
| `support` | `{"type": "support", "action": "replace", "skill": "Rolling Slam", "support": "Heft", "with": "Lifetap"}` | S2 |
| `mechanic` | `{"type": "mechanic", "subject": "…", "answer": "…", "label": "F", "source": "in game, lvl 16"}` | S9 |
| `note` | `{"type": "note", "text": "…"}` (shown in the guide's Revisions) | S9 |
| `character` | `{"type": "character", "level": 44, "version": 1}` | — |
| `stability` | `{"type": "stability", "value": "medium"}` for "rethink it" requests | — |

## Import failures in game: bisect

`python -m buildgen bisect <slug>` writes variants of the Full file (passives only, skills only, gear only, header
only, everything without texts). The user imports each and reports: `bisect <slug> --report "A=ok,B=fail,…"`. Each
round halves the failing part until one passive, skill, support or gear note is left (about 8 rounds for a
support in a 12-skill build). Every variant has its own internal name, because the planner caches by name.

## Example

`examples/cinder-anvil/iteration-v2/`: the user, at level 44, says they don't press Infernal Cry every 8 s on
bosses. One feedback entry (uptime of "consumed Endurance" → 0) → re-optimization with the 55 allocated passives
kept: Flare and the two "fire damage if you consumed Endurance" passives leave, Colossal Weapon, Strength and
Beef come in, 0 changes up to level 44, 22 later passives come 1–3 levels earlier. The guide's prose had to be
updated where it named Flare (the lint refused it until then).
