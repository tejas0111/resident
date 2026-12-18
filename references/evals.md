# Evals

"Long context feels powerful" is not evidence. Measure the workflow against a retrieval
baseline on the same model, same repo snapshot, same task text.

## Metrics

| Metric | Definition | Direction |
| --- | --- | --- |
| Task success | Grader says the task is done | up |
| Cross-file recall | Required files/edges cited / total required | up |
| Missed-dependency rate | Cross-file facts missed / total required | down |
| Turns to done | Model calls until success | down |
| Tokens per task | Total tokens in + out | down |
| Cost per task | Tokens x list price | down |
| Checkpoint resume | Fresh agent continues correctly from checkpoint alone | up |
| Regression rate | Existing tests broken by the change | down |

Correctness first, then cost. A cheaper wrong answer is not a win.

## Tasks

Three tasks, each with a known answer key:

- **T1 -- cross-file bug.** A bug whose cause requires three or more files (e.g. a
  serializer key in one module, a consumer in another, a fixture in a third). Key: the
  files and the root cause.
- **T2 -- refactor.** Rename or move an API across ten or more call sites, including
  tests, config and a migration. Key: every call site, zero regressions.
- **T3 -- architecture question.** "How does auth flow from request to database?" Key:
  the path, the trust boundaries, and the one place a token is trusted without
  validation.

Answer keys are written **before** running any agent, from the repo itself, by hand.

## Baselines

| Baseline | Description |
| --- | --- |
| RAG top-k | Same model, retrieve top 10 chunks per turn, standard loop |
| Short-context loop | Same model forced to 200k, summarize when full |
| Resident | This workflow |

Same model, same repo, same task text, same tool budget.

## Ablations

- Resident without the repo map
- Resident without invariants
- Resident without the verifier pass
- Resident without checkpoints

Ablations tell you which part is doing the work. If removing the map changes nothing,
the map is ceremony.

## Protocol

1. Fix the repo snapshot (commit hash) and the task text.
2. Write the answer key by hand; seal it.
3. Run each condition 3 times.
4. Score blind: strip model names from outputs before grading.
5. Report median and range, not best-of.
6. Save prompts, outputs and scores next to the report.

## Reporting

```markdown
| Condition | Success | Cross-file recall | Missed deps | Turns | Tokens | Cost |
| --- | --- | --- | --- | --- | --- | --- |
| RAG top-k | 1/3 | 0.62 | 5 | 34 | 1.1M | $0.11 |
| Short-context | 1/3 | 0.58 | 6 | 41 | 2.3M | $0.23 |
| Resident | 3/3 | 0.95 | 1 | 12 | 2.8M | $0.28 |
```

(Fill with measured numbers. Never ship the template as if it were a result.)

## Pitfalls

- Task too easy: every condition passes and you learn nothing.
- Grader bias: grade blind, with the key written first.
- Token estimate vs billing: report provider usage, not `chars / 4`.
- One run: variance is large; use three and report the spread.
- Contamination: do not tune the task to your own workflow.
