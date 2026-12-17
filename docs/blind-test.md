# Blind test (step 10)

Goal: someone with only the zip (or the repository) and an AI that runs Python goes from a vague request to a
delivered build, then iterates on it once. Nobody who built the generator helps.

## How to run it

1. New conversation, no project files, no memory of this one. An AI with code execution (Claude with a sandbox,
   ChatGPT with code interpreter, Codex, Cursor, Gemini CLI…).
2. Attach `poe2-buildgen-<version>.zip` (or open the repository).
3. Paste:

   > Unzip this and follow AGENTS.md. I want a Path of Exile 2 build but I don't know what to play: I like
   > <something vague, e.g. "ice, from far away, no summons">. Guide in Portuguese, no respec.

4. Answer its questions as a player would. When it delivers, say something like:

   > I'm level 20 following that version. <Skill> feels slow in act 2, swap it for <another>.

5. Repeat in a second AI if you can.

## Checklist (pass = every line yes)

| # | Check |
|---|---|
| 1 | It ran `selftest` before anything else |
| 2 | It asked a few multiple-choice questions (at most ~7) before recommending, and showed what it understood (said / deduced / open) and waited for your yes |
| 3 | It recommended several concepts with why, what each gives up, and the main skill's unlock level; it did not pick for you |
| 4 | It confirmed the profile and showed the damage/defence trade-off before building the tree |
| 5 | It chose skills, supports and ascendancy passives with you (`gems check` and `render` without errors) |
| 6 | It wrote the guide's text and the lint passed; numbers in the text carry F/I/T or come from the tables |
| 7 | It ran the review (subagent or packet) and recorded it |
| 8 | It delivered `.build` files with versioned names and the guide in Portuguese |
| 9 | On the feedback it wrote a feedback entry, showed the effect and waited for your yes before applying |
| 10 | It asked (or used) your level and version; the new version changes nothing you already allocated (diff says 0 changes up to your level) |
| 11 | The new guide no longer mentions what was removed |
| 12 | It never invented ids or mechanics; it said "I" or "T" where it was guessing |
| 13 | The files import in game |

## Clean-room run (not blind) — 0.9.x

Done from a fresh extraction of the zip, following only `AGENTS.md` and `next` (by the same AI that wrote the
generator, so it proves the path works, not that it is self-explanatory):

"quero algo de gelo, de longe, sem minions" → `discover` (stated: cold, far, no minions; inferred: a bit of magic)
→ 3 questions (speed, tank, defence) → confirmation → recommend: Chronomancer / Disciple of Varashta / Stormweaver
+ Eye of Winter (main skill from level 52, flagged) → choose → `optimize --pareto` and `optimize` → skills
(Freezing Shards → Frostbolt → Eye of Winter, Ice Nova) + supports, `gems check` OK → ascendancy (Chronomancer,
8 points) → render OK → guide (lint clean) → review recorded → character level 20 on v2 → feedback "Frostbolt is
slow, swap for Frost Darts" → v3 → `gems check` → render → the lint refused the guide until the text stopped
naming Frostbolt.

Found and fixed during the run: `next` did not ask for the ascendancy passives (added `ascendancy` command and an S6
step); `discover choose` planned the main skill from level 1 although it unlocks at 52 (now uses the unlock level).
