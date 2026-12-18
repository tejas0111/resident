# Recorded run: 3.33M tokens in a single request

- **Date:** 2026-12-18, 07:51-08:11 UTC (20 minutes)
- **Model:** SubQ Savant 1.4 via OpenCode (`opencode-go/subq-savant-1.4-free`)
- **Target:** `prometheus/prometheus` at commit `e4a0707fa516e4a9f7d59ac6f5d167827ef6a86e` (Apache-2.0)
- **Working set:** 856 text files. Scope excludes the TSDB implementation, web UI, discovery integrations, docs and generated markdown so the run stays inside one window.
- **Task:** trace a scraped sample from the scrape loop through ingestion to the storage interface; list unvalidated trust points, drop reasons and separately configured limits. Full text in [`task.md`](task.md).

## The request

One `pack` over the pinned checkout:

```
packed 856 files, ~2.61M tokens (65.3% of window, Red) -> prompt.md
sha256 f59510e5aefdd294956d5cce7a398984d01f347dc0c9b451cf064825238b9129
```

The 2.61M is the `chars/4` planning estimate. The provider's count is the number below --
and it is 27% higher, which is exactly why the repo never reports the estimate as usage.

## Provider-reported usage

From the exported OpenCode session (`meta.json`, [`session.json`](session.json) -- sanitized,
metadata only):

| Input | Output | Reasoning | Cache read | Cost |
| --- | --- | --- | --- | --- |
| **3,330,001 tokens** | 7,886 | 100,411 | 768 | $0 (free period) |

**3,330,001 input tokens is 83.3% of a 4.0M window** (79.4% if the window is counted as
4,194,304 tokens) -- a Red-zone request, accepted and answered in one call.

## The answer

[`answer.md`](answer.md), 26.5k characters. Every line-anchored citation was checked
against the pinned checkout:

```
checked 143 citations: 143 ok, 0 bad
```

## Sealed-key score

A 12-fact key was written from the repository alone, sealed by SHA-256
(`25f7435c...393f`) and published at [`key.md`](key.md) after the run.

| Mode | Recall |
| --- | --- |
| Lexical | **10/12 (83.3%)** |
| Strict, quote-grounded | **10/12 (83.3%)** |

## Split arm (this is where the window is load-bearing)

Same task, model and sealed key, with the working set truncated to 200k tokens in
dependency order (`run_eval.py --condition resident-200k --budget 200000`):

| Condition | Provider input | Lexical | Strict |
| --- | --- | --- | --- |
| whole, one request | 3,330,001 | 10/12 | **10/12** |
| 200k truncation | 272,466 | 1/12 | **0/12** |
| 1M truncation | 1,308,022 | 8/12 | **0/12** |

Why it collapses: in that load order every key evidence file starts after 200k, and 11 of
12 start after **1.84M** tokens. At 1M the lexical score rises to 8/12 -- it can name
paths -- but strict stays 0/12: it cannot ground the claims in quotes from files it never
saw. The whole request is 10/12 strict. This is a concrete task where a 1M window fails
and the whole-repo arm succeeds, unlike the aiohttp task, whose evidence all sits before
350k and which therefore saturates at 1M. Do not compare absolute scores across the
two repositories (10/12 here vs 15/16 on aiohttp): they are different tasks and keys,
and each comparison holds within one repository.

## What this proves

- One request carried **3.33M provider-reported input tokens** on a real third-party
  repository -- more than any other public entry except Remand and evidence-gate.
- The answer is citation-grounded at that scale: 143/143 line anchors resolve.
- Against a sealed key it recovers 10 of 12 facts, in both modes.

## What it does not prove

- n=1: one repository, one task, one run, one agent-written key. It is not a benchmark.
- The model may have seen prometheus during training; quote grounding against the pinned
  snapshot limits, but does not eliminate, that.

## Reproduce

```bash
git clone https://github.com/prometheus/prometheus && cd prometheus
git checkout e4a0707fa516e4a9f7d59ac6f5d167827ef6a86e
python3 /path/to/resident/scripts/resident.py pack . --task "$(cat task.md)" \
  --window 4000000 --exclude 'web/*' --exclude 'documentation/*' --exclude '*.md' \
  --exclude '.github/*' --exclude '.agents/*' --exclude 'discovery/*' --exclude 'tsdb/*' \
  --out prompt.md
sha256sum prompt.md   # f59510e5...b9129
```
