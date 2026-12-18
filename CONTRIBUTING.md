# Contributing

Thanks for helping. This repo is a skill, a small CLI, and the docs that keep them honest.

## Setup

No dependencies. Python 3.10+ and git.

```bash
git clone https://github.com/tejas0111/resident && cd resident
make test
```

## Layout

| Path | What belongs there |
| --- | --- |
| `SKILL.md` | The entry point. Short. Details go in `references/`. |
| `references/` | Deep guidance, one topic per file |
| `assets/` | Templates an agent fills in |
| `scripts/` | The CLI and its tests (stdlib only) |
| `docs/` | Project-level docs: architecture, workflow, evaluation, competition |
| `examples/` | Real output, never invented output |
| `tmp/` | Local scratch. Git-ignored. Never shipped. |

## Rules

- **Stdlib only** in `scripts/`. A judge must be able to run it with plain `python3`.
- **Deterministic output.** Sort before you print. Cache warmth and reproducible evals
  both depend on it.
- **No invented numbers.** Examples come from real runs. If a table is a template, say so.
- **No secrets.** `pack` excludes `.env` and keys by default; keep it that way, and never
  commit real credentials.
- **Tests with behavior.** `python3 scripts/test_resident.py` must pass.

## Commits

Conventional commits, one idea per commit:

```
feat: add secret-aware packing
fix: zone boundary at exactly 85%
docs: explain the checkpoint resume contract
```

## Pull request checklist

- [ ] `make test` passes
- [ ] New behavior has a test
- [ ] Docs updated if the workflow changed
- [ ] No secrets, no generated junk, no `tmp/` contents
- [ ] Claims are measured or clearly marked as protocol
