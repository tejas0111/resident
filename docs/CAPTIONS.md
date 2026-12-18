# Caption pack

Post drafts for the X entry. Every number below appears in the repo with its source;
nothing is projected or rounded up. Replace `REPO` with the public repository URL.

## Main post -- full film (attach 60s video)

> Your agent can read 4M tokens. Most agents still grep.
>
> Resident: a whole-repo workflow for SubQ Savant.
>
> On a real 781k-token repo, top-k retrieval shows the model 1.8% of it. The 4M window shows 100%.
>
> REPO
>
> #BuiltWithSavant #contest @subquadratic

## Teaser post -- 30s cut

> A 4M-token window is not a bigger prompt. It is the end of guessing.
>
> Resident, a whole-repo workflow for SubQ Savant: coverage on a real 781k-token repo -- retrieval 1.8%, 200k window 25.6%, 4M window 100%.
>
> 30s cut below. REPO
>
> #BuiltWithSavant #contest @subquadratic

## Thread replies (post after the main post)

2/ The workflow: manifest the repo, map modules and invariants, pack the whole repo into one request, checkpoint a resume contract at 65% of the window, and fork verifiers from the map instead of the diff.

3/ Why it needs the window: on the 781k-token FHEVM repo, one-shot retrieval payloads cover 1.8%. A 200k window covers 25.6%. The full 4M window covers 100%. Iterative retrieval at the same 200k budget reaches 25.5% -- iteration does not beat the budget.

4/ What we measured: two sealed-key calibration fixtures -- resident 6/6 and 9/9 vs rag-iter 4/6 and 7/9 (n=1, one scorer; a signal, not proof). A pre-registered run on the real repo scored 13/14 lexical and 13/14 strict quote-grounded.

5/ The repo also ships the eval protocol, a stdlib CLI, 47 tests, and recorded runs. MIT. REPO

## Rules for these captions

- Only use numbers from `README.md` ("Measured so far") or `docs/EVALUATION.md`.
- Never claim a general advantage over baselines; n=1 and one scorer.
- Always include the repo link, `@subquadratic`, `#BuiltWithSavant` and `#contest`.
- The entry form needs: name, email, X handle, country, post link, repo link, team, 18+.
