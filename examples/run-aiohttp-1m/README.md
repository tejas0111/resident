# Recorded run: a >1M-token single request

- **Date:** 2026-12-18, 06:27-06:47 UTC
- **Model:** SubQ Savant 1.4 via OpenCode (`opencode-go/subq-savant-1.4-free`)
- **Target:** `aio-libs/aiohttp` at commit `cd2f26dd9f9d6faed3095d5ed3220a1ae5d8d92c` (Apache-2.0)
- **Task:** trace the client request-timeout lifecycle from the public API to the socket read; list unvalidated timeout applications, server-side timeouts, and which timeout governs a hanging body read. Full text in [`task.md`](task.md).
- **Method:** the Resident workflow -- one packed working set, repo map, `path:line` citations, explicit inference marking.

## The request

One `pack` over the pinned checkout: **556 text files** (one secret-like file excluded),
**~1.31M estimated tokens**, as a single 5.0 MB Markdown prompt.

```
sha256 5b26919931225c9ff0f0bf33f09aa4dcaf9886d1e3a236da67bbe35e777bd6e2
```

The pack is deterministic: re-packing the same commit with the same task reproduces that
hash byte for byte (also via `run_eval.py --condition resident`). The prompt itself is not
committed; the hash, the command and the pinned commit are.

## Provider-reported usage

From the exported OpenCode session (`meta.json`; [`session.json`](session.json) is the
sanitized export -- metadata only, no prompt or answer text):

| Input | Output | Reasoning | Cache read | Cost |
| --- | --- | --- | --- | --- |
| **1,371,199 tokens** | 4,064 | 114,999 | 6,144 | $0 (free period) |

This is the provider's count for one request, not a `chars/4` estimate. It is the receipt
the entry was missing.

## The answer

[`answer.md`](answer.md), 13k characters. Every line-anchored citation was checked
mechanically against the pinned checkout:

```
checked 89 citations: 89 ok, 0 bad
```

## Sealed-key score

A 16-fact answer key was written from the repository alone, before the run, and sealed by
SHA-256 (`06412a8e...d9630e`). The answer recovers:

| Mode | Recall |
| --- | --- |
| Lexical | **15/16 (93.8%)** |
| Strict, quote-grounded | **15/16 (93.8%)** |

The key is published at [`key.md`](key.md) now that every comparison arm (200k
truncation, iterative retrieval, top-k) has been scored: see
[`../../docs/SPLIT-TEST.md`](../../docs/SPLIT-TEST.md).

A second key ([`key-b.md`](key-b.md)) was written independently -- the author never saw
key A or any answer -- and scores the same answer **15/16 in both modes**. Two keys that
agree on the total are evidence that the score is not an artifact of one key.

## Replay the verdict

No model call is needed to re-check the score: the key, the answer and the scorer are all
in the repository.

```bash
git clone https://github.com/aio-libs/aiohttp && cd aiohttp && git checkout cd2f26dd
cd -
python3 scripts/score_run.py --key examples/run-aiohttp-1m/key.md \
  --answer examples/run-aiohttp-1m/answer.md --root ../aiohttp --strict-quotes
# recall: 15/16 = 93.8%
```

## What this proves

- One request carried **1.37M provider-reported input tokens** -- more than a third of a
  4M window, from a 1.30M-token repository, with no chunking.
- The answer is citation-grounded: 89/89 line anchors resolve.
- Against a key sealed before the run, it recovers 15 of 16 facts, strict.

## What it does not prove

- **n=1**: one repository, one task, one run. This is a receipt, not a benchmark.
- The key was written by an agent from the repository, not by a human panel; the score is
  a lower bound in strict mode and an upper bound in lexical mode (see
  [`docs/EVALUATION.md`](../../docs/EVALUATION.md)).
- The model may have seen aiohttp during training; quote grounding against the pinned
  snapshot limits, but does not eliminate, that.
- Token counts are the provider's; the packed-prompt estimate is `chars/4` and is only a
  planning number.

## Reproduce

```bash
git clone https://github.com/aio-libs/aiohttp && cd aiohttp
git checkout cd2f26dd9f9d6faed3095d5ed3220a1ae5d8d92c
python3 /path/to/resident/scripts/resident.py pack . --task "$(cat task.md)" \
  --window 4000000 --out prompt.md
sha256sum prompt.md   # 5b269199...bd6e2
opencode run -m opencode-go/subq-savant-1.4-free --file prompt.md \
  "Follow the attached request exactly. Do not use tools."
```
