# Verifier forks, worked

A self-contained example of the fork protocol on `calibration/fixture-02`: one
packed request, three verifier prompts that share a byte-identical prefix, three
verdicts, and one merged matrix that shows a confirmed invariant, a conflict and
a gap.

The point is the shape of the evidence, not a score. Two verifiers can both be
honest and still disagree; a green test can hide the bug it was meant to catch;
and an invariant nobody checked leaves no row at all.

## Layout

```
examples/forks/
├── PACK.md               # the fixture packed once (14 files, ~1.7k tokens, window 8000)
├── PACK.receipt.json     # pack receipt: per-file hashes, mission hash, prompt hash
├── FORK.json             # prefix hash + the three fork prompt names
├── fork-01-falsify.md    # all three start with the same byte-identical prefix
├── fork-02-exhaustive.md
├── fork-03-test-gap.md
├── INVARIANTS.md         # the planned invariants, INV-1 .. INV-3
├── VERDICT-01.md         # what each verifier returned
├── VERDICT-02.md
├── VERDICT-03.md
├── VERDICTS.md           # raw `fork-merge` output
├── matrix.md             # the matrix plus the Gap section
├── write_verdicts.py     # plays the verifiers with deterministic checks
├── merge_matrix.py       # runs `fork-merge`, then records uncovered invariants
└── replay.sh             # the four commands below
```

`FORK.json` records `prefix_sha256` and `prefix_tokens` for the shared prefix.
Each fork file is that prefix, then a role section, then the same output
contract; the prefix is byte-identical across the three files, which is what
makes the prompt cache reusable.

## Reproduce it

From the repository root:

```sh
# 1. Pack the fixture once.
python3 scripts/resident.py pack calibration/fixture-02 \
  --task "$(cat calibration/fixture-02/README.md)" \
  --window 8000 --line-numbers \
  --receipt examples/forks/PACK.receipt.json \
  --out examples/forks/PACK.md

# 2. Fork three verifier prompts sharing one prefix.
python3 scripts/resident.py fork examples/forks/PACK.md --roles 3 --out examples/forks

# 3. Write the three verdicts from checks that run against the fixture.
python3 examples/forks/write_verdicts.py

# 4. Merge (fork-merge exits 1 on the conflict) and record the gap.
python3 examples/forks/merge_matrix.py
```

Or just `examples/forks/replay.sh`. Step 4 runs the real
`python3 scripts/resident.py fork-merge --dir examples/forks`, which writes
`VERDICTS.md` and exits 1 because there is a conflict; `merge_matrix.py` treats
that exit as expected and writes `matrix.md`.

Run the example's test with:

```sh
python3 scripts/test_forks_example.py
```

## The verdicts

Each verifier returns one line per invariant in the format `fork-merge` parses:
`INV-n: PASS|FAIL|UNVERIFIED -- path:line and what was checked`.

| Verifier | What it actually does |
| --- | --- |
| `VERDICT-01` (falsify) | Resolves the four citations the example uses as evidence. All four resolve, so `INV-1` is PASS. |
| `VERDICT-02` (exhaustive) | Executes `pricing.apply_discount(1000, 10)`. It returns 810, not 900, so `INV-2` is FAIL. |
| `VERDICT-03` (test-gap) | Runs `tests/test_pricing.py`. It passes, so `INV-2` is PASS -- but the test asserts 810, so it witnesses the current output, not the intended invariant. |

`INV-1` is the confirmed invariant: three independent verifiers returned the
same verdict (PASS). `INV-2` is the conflict: FAIL from the verifier that ran the
code, PASS from the verifier that ran the test. `INV-3` ("only admin can issue a
refund") was planned but no verifier answered it.

## The matrix

`matrix.md`, as committed:

```markdown
# Verdict matrix

| INV | VERDICT-01 | VERDICT-02 | VERDICT-03 | status |
| --- | --- | --- | --- | --- |
| INV-1 | PASS | PASS | PASS | AGREED |
| INV-2 | - | FAIL | PASS | CONFLICT |

2 invariants, 1 conflicts, 0 with missing verdicts

## Gap

- INV-3: no verifier returned a verdict -- planned in `INVARIANTS.md`, absent from every `VERDICT-*.md`.
```

`AGREED` is the confirmed row. `CONFLICT` is the disagreement above.
`fork-merge` can only table invariants that appear in a verdict, so a truly
uncovered invariant cannot get a row: the Gap section is appended by
`merge_matrix.py` from `INVARIANTS.md` minus the verdicts. The merge's own
summary says "0 with missing verdicts" because it never saw `INV-3` at all --
that is exactly the blind spot the Gap section records.

The gap is not harmless. `INV-3` is in fact violated by the fixture:
`billing/auth.py:11` is `return role == "admin" or "billing"`, which is truthy
for every role because the non-empty string `"billing"` is truthy. No verifier
looked, so no row and no conflict flagged it. That is what a gap costs.

## Honest limits

- **The verdicts are authored examples, not model outputs.** No model was
  called. `write_verdicts.py` plays the three verifiers with deterministic
  checks, and the verdict text is written by that script from the results.
- The prefix sharing is demonstrated at the prompt level only: the three
  prompts are byte-identical up to the role section. Whether a provider's cache
  actually hits is not measured here.
- `calibration/fixture-02` is a tiny synthetic fixture with planted defects. A
  clean result here says the protocol is wired correctly, not that a workflow
  finds real bugs in real repositories.
- `fork-merge` is deliberately simple: it compares verdict strings and does not
  weigh evidence. Resolving the `INV-2` conflict (the test is wrong) is a human
  job, which is why the conflict is shown rather than hidden.
