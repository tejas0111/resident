# Context-budget CI gate

`scripts/ci_gate.py` is a CI gate on the thing Resident treats as the independent
variable: the context budget. For a given task it packs the repository at one or more
budgets, reports what fits and what falls outside, and fails when the working set no
longer fits the window or when a file changed by the commit no longer fits a budget.

## Why a context gate, not another linter

A linter checks the shape of the code. A context gate checks whether the model doing the
work can still see the code. Those are different failure modes: a change that adds 200 KB
to a hot module can push another file out of a 200k budget while every test and every
lint still passes. The model then answers from a working set that silently lost a file --
and the answer looks just as confident.

Resident's claim is that the working set, not the model, is the variable that matters.
This gate makes that variable a merge condition: if a file this change touches no longer
fits the budget the task is expected to run at, CI says so with the file name.

## Usage

```bash
python3 scripts/ci_gate.py ROOT --task TASK --budgets 200k,1m --window 4000000
python3 scripts/ci_gate.py . --task TASK.md --budgets 200k,1m --changed-only --summary gate.md
python3 scripts/ci_gate.py . --task "fix the retry bug" --budgets 400k --json
```

`--task` takes the task text or a path to a file containing it. Budgets accept `k`/`m`
suffixes, a plain token count, or `whole` (the entire working set). The default window is
4M, matching `resident.py`.

| Flag | Meaning |
| --- | --- |
| `ROOT` | repository to measure |
| `--task TASK` | task text or task file (required) |
| `--budgets 200k,1m` | comma-separated budgets (default `200k,1m`) |
| `--window N` | model context window in tokens (default 4,000,000) |
| `--changed-only` | put files changed since `HEAD` first in the outside list |
| `--warn` | report failures but exit 0 |
| `--summary FILE` | append a Markdown section here (defaults to `$GITHUB_STEP_SUMMARY` when set) |
| `--json` | print one machine-readable object instead of the report |

The gate uses `resident.collect_files` and `resident.build_pack(..., max_total_tokens=B)`
in-process; it does not shell out to the CLI. The changed set comes from
`git -C ROOT diff --name-only HEAD` (staged and unstaged tracked changes; untracked files
are not included).

For each budget the report has the packed file count, packed tokens (an estimate),
coverage against the whole working set, and up to 20 files outside the pack. In
`--changed-only` mode changed files are listed first, and every changed file outside a
budget is listed by name.

## GitHub Actions

The composite action runs the gate after the judge and verify steps, and only when a
`task` input is given:

```yaml
- uses: actions/checkout@v4
- uses: your-org/resident@v1
  with:
    task: TASK.md          # gate is off when this is empty
    budgets: 200k,1m
    window: 4000000
```

Or as a plain step, without the action:

```yaml
- name: Context budget gate
  run: |
    python3 scripts/ci_gate.py . \
      --task TASK.md \
      --budgets 200k,1m \
      --window 4000000 \
      --changed-only
```

The Markdown summary is written to `$GITHUB_STEP_SUMMARY` automatically in Actions, so
the budget table and the changed-files-outside list show up on the job page.

## Exit codes

| Code | Meaning |
| --- | --- |
| 0 | pass -- or a failure demoted by `--warn` |
| 1 | gate failed: working set over the window, or a changed file outside a budget |
| 2 | bad usage: missing `--task`, bad budget, bad root or window |

## Honest limit

Token counts are planning estimates, `chars / 4`, not tokenizer output and never a
billing number. The gate answers "do these files fit", not "will the model use them
well": a budget that passes can still produce a wrong answer, and a file that fits can
still be ignored. The pack order is Resident's suggested load order (manifests, entry
points, source, tests), so a different retrieval strategy could fit a different set at
the same budget. Treat the gate as a tripwire on the working set, not a score.

Tests: `python3 scripts/test_ci_gate.py`.
