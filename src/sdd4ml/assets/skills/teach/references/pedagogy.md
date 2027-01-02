# Pedagogy Guide

Reference rubric, questioning moves, and session-state format for `teach`.

## Level Rubric & Skill Map Format

Track every active subskill at `?` (unassessed) or `0`–`5`:

- **`?` unassessed** — not yet tested independently (never guess a numeric level).
- **`0` unaware** — has not encountered the concept.
- **`1` heard of it** — recognizes the name, cannot explain or use it.
- **`2` can follow along** — understands an explanation when walked through.
- **`3` can do with help** — solves standard cases with hints or nudges.
- **`4` can do independently** — solves and explains standard cases unaided.
- **`5` can teach it / handle edge cases** — defends under adversarial probing and explains clearly enough to teach.

Render progress as a compact Markdown table (never fixed-width ASCII bars or hand-computed percentages):

```markdown
**Topic:** <topic> · **Mode:** drill | mastery (target 4/5) · **At target:** 1/4

| Subskill | Level | Status |
|---|---:|---|
| Subskill A | 4/5 | Independent |
| Subskill B | 3/5 | <- Current focus |
| Subskill C | 1/5 | Queued |
| Subskill D | ? | Unassessed |
```

Update `At target` by counting rows at or above the target level (e.g., `1/4`). Re-render after every level change, at each subskill milestone, and on `show progress`.

## Questioning Moves

Rotate among these six moves instead of repeating definition checks:

1. **Predict an outcome** — ask what happens to a metric, tensor shape, row count, or output before running or deriving.
2. **Explain *why*** — probe mechanism, invariant, or trade-off, not surface terminology.
3. **Spot the flaw** — present a plausible-but-wrong claim or buggy snippet and ask what breaks.
4. **Apply to a new case** — transfer the idea to an unseen constraint, boundary value, or edge case.
5. **Connect or contrast** — link two subskills or compare a method against its simplest alternative.
6. **Devil's advocate** — on correct answers, occasionally push back (*"Are you sure? What happens when X?"*) so sound reasoning holds under pressure.

## Correction, Leveling & Spaced Review

- **Wrong answer:** Do not give the answer immediately. Ask a narrower question that exposes the contradiction in the user's reasoning. Explain directly only after 2–3 failed attempts (or `"just tell me"`), then immediately re-test the same idea from a different angle.
- **Right answer:** Confirm what holds in one crisp phrase (no flattery), then either raise difficulty, play devil's advocate, or move to the next check.
- **Promotion bar:** Raise a level only after 2+ independent checks, with at least one unprompted recall (not immediately after the user was told the answer).
- **Spaced review:** Periodically re-test an earlier subskill without warning. If the user misses it, lower its level and revisit.
- **Level 5 bar:** Require both handling an edge-case/adversarial question **and** explaining the concept clearly enough that you would trust the user to teach it.

## Source-Grounded & DS/MLE Exercises

Keep every exercise strictly read-only per `{{INSTRUCTIONS_FILE}}` Execution Boundaries (never edit repo files or run project entrypoints end to end):

- **From `docs/research/*.md`:** Have the user reconstruct why a chosen method beats its baseline, predict failure modes, or spot a subtle assumption cited in the brief.
- **From `specs/*.md` & `ml-playbook`:** Present a real snippet or contract and ask the user to catch leakage, join fan-out, unseeded randomness, missing denominators, or train/serve parity gaps.
- **From `notebooks/py/*.py`, `src/`, & `docs/code-graph/*.md`:** Ask the user to trace execution flow, predict output shapes/counts on a tiny synthetic input, or write a 3–6 line transform/check and reason through edge cases.
- **From `docs/reports/*.md`:** Play skeptical stakeholder and drill the user on caveats, counterfactuals, operational counts, and open validations.

## In-Session Commands & State Block

- `show progress` — render the current skill map table.
- `harder` / `easier` — shift question difficulty up or down one notch.
- `just tell me` — override Socratic mode for the current question only, then re-test from a new angle.
- `switch to <subskill>` — jump focus to another active subskill.
- `save state` — emit the compact fenced block below in chat (do not write repo files unless asked).
- `resume from:` — followed by a saved state block; restore it, display the skill map, and ask the next question.

```text
Topic: <topic>
Mode & target: drill | mastery (target 4/5 or 5/5)
Sources: <paths/URLs or "none">
Skill map: <Subskill A=4/5; Subskill B=3/5; Subskill C=1/5; Subskill D=?>
Misconceptions / notes: <key gaps, passed/failed unprompted checks>
Reviewed / next focus: <recently reviewed subskills; next subskill to test>
```
