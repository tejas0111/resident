# Recorded Savant session: map -> checkpoint -> wipe -> resume

A real two-phase OpenCode session with SubQ Savant 1.4 on 2026-12-18, on an aiohttp
checkout. Both sessions are exported here.

## Phase 1 -- map and checkpoint

Command: [`p1-command.md`](p1-command.md). The agent read `SKILL.md`, mapped the client
request-timeout path, and wrote [`REPO_MAP.md`](REPO_MAP.md) and
[`CHECKPOINT.md`](CHECKPOINT.md). The checkpoint passes the CLI validator:

```
$ resident.py check CHECKPOINT.md --window 4000000
...
PASS: checkpoint has every resume field.
```

Session: [`p1-session.json`](p1-session.json). Provider tokens: **241,798 fresh input**,
1,999,744 cumulative cache reads, 9,828 output, 16,984 reasoning. Occupancy at the
checkpoint: ~60k / 4M (1.5%) -- **Green**, a task-boundary checkpoint, not a Red-zone one.

## The wipe

Phase 1 ended. Its transcript was never given to phase 2.

## Phase 2 -- resume from the checkpoint only

Command: [`p2-command.md`](p2-command.md); the only handoff was `CHECKPOINT.md` attached to
a fresh session. The agent re-validated the checkpoint against the repository, resolved its
open questions, and wrote [`p2-answer.md`](p2-answer.md) (4,988 characters).

Session: [`p2-session.json`](p2-session.json). Provider tokens: **110,385 fresh input**,
2,055,424 cumulative cache reads, 13,131 output, 21,060 reasoning.

Citation check against the checkout:

```
checked 27 citations: 25 ok, 2 bad
```

The two are basename-only citations (`connector.py:630`, `connector.py:1577`); both lines
exist in `aiohttp/connector.py` and say what the answer claims (the proxy CONNECT request
construction, and the proxy response params with no `sock_read`). Counted exactly as
written: 25/27.

## What this proves

- The workflow runs end to end with the real model: map, checkpoint, wipe, resume, answer.
- The checkpoint carried enough state to continue without the transcript.
- The resumed answer is citation-grounded and closed open questions, including a newly
  confirmed gap: the proxy CONNECT read has no total timer and no `sock_read`.

## What it does not prove

- **Not an external user.** The operator was the author.
- **Not a Red-zone checkpoint.** Occupancy was Green; the checkpoint was written at a task
  boundary, and it says so.
- **Not a benchmark.** n=1, one repository, one task. The accuracy comparison in
  [`docs/RESUME-TEST.md`](../../docs/RESUME-TEST.md) is flat across checkpoint, summary and
  restart.
- Cache reads are cumulative across steps, not a context size.
