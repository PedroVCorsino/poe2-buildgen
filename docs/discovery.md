# Discovery and recommendation (S1a, step 9)

For a user who does not know yet what to play. The unit recommended is a **concept**: ascendancy + main skill.

## Flow (the CLI enforces the locks)

1. `discover <slug> init --request "<their words>"` and translate the words into preferences with
   `discover <slug> set magic=1.5:inferred speed=2:stated like=bow ban=trap,mine elements.fire=2 …`
   (weights -2..2; `stated` only when they said it, `inferred` when you deduced it; references like "Vanguard in
   Mass Effect" are hints, so they become `inferred`).
2. `discover <slug> elicit` returns the 2–3 questions whose answers would change the top 3 the most, only for
   dimensions that are not stated. Ask them as multiple choice in the user's language (always with "no
   preference"); record with `discover <slug> answer range=b speed=a`. Repeat until `elicit` says it is done
   (stable ranking, 3 rounds or 7 questions).
3. **Lock 1:** `discover <slug> show`, tell the user in 3–5 lines what they said, what you deduced and what is still
   open, and record their reply: `discover <slug> confirm --text "<their reply>"`. Any new answer resets it.
4. `discover <slug> recommend`: top 5 (one per ascendancy) with why it fits, what it gives up, the level the main
   skill unlocks, other skills of that concept and the confidence (F played / I curated / I data only). When the top
   3 are close it adds the one question that separates them.
5. **Lock 2:** the user picks: `discover <slug> choose <rank> --name "…" --lang pt-BR` creates the workspace (spec with
   class, ascendancy, objective, constraints and a profile suggested from the main skill; the main skill is already
   in the draft IR). Then `next` continues: confirm the profile → `optimize --pareto` → `optimize` → skills (S2).

The other concepts stay in `builds/_discovery/<slug>/`: changing your mind later is an iteration, not a restart.

## Data

- `buildgen/discover/catalog.py` builds ~3,000 concepts from the snapshot: skills that need the class's main
  attributes; features from gem tags, the passives near the class start and the ascendancy texts (all I).
- `knowledge/archetypes.json`: curated notes (class weapons, ascendancy notes, concepts confirmed by playing → F).
  Feedback from games should update it.
- `knowledge/questions.json`: the question bank; each answer maps to fixed weights (no reinterpretation).
- `knowledge/discovery_cases.json` + `discover-eval` → `docs/discovery-eval.md`: five vague requests run with
  scripted answers, for a human to judge.

## Limits

"Feel" is subjective and the proxies are rough. The ranking orders plausible candidates and says what each gives up;
the user decides. Quality depends on the curated notes, which are few at the start.
