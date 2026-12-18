# Recorded session: 2026-12-18

A real terminal session with the shipped CLI, captured with `script` -- not an animation.

- [`session.sh`](session.sh) -- the exact script that was run.
- [`session.typescript`](session.typescript) -- the captured terminal output, raw.

Replay it:

```bash
bash examples/session-2026-12-18/session.sh
```

It runs on the shipped `calibration/fixture-02` (no model, no key, no network): `init`,
`manifest`, `map`, a cache-ordered `pack` with a prefix receipt, `prefix`, `check`,
`verify` rejecting a bad citation and then accepting the fixed answer, and `report`.

## What it is

- A reproducible record of the workflow being used end to end.
- A demonstration that `verify` fails closed on a bad citation.

## What it is not

- Not an external user: the author ran it.
- Not an OpenCode TUI or Savant model session. That is the pending artifact described in
  [`docs/SESSION-RUNBOOK.md`](../../docs/SESSION-RUNBOOK.md).
