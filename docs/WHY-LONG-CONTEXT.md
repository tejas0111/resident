![What a budget can see](../assets/figures/budget.svg)

# Why this needs a long context window

The Contextmaxxing judges score one thing above all: *does the project depend on Savant
seeing a large context in one request, in a way a short-context model with retrieval
couldn't match?* This document is the answer.

## The unit of work is the whole artifact

Real work is rarely a question about a snippet. It is a question about a system:

- "Every place a token is trusted without validation."
- "Rename this field and update every producer, consumer, fixture and migration."
- "Why does this only fail in production?"
- "Does this invariant hold everywhere it must?"

These questions are **global**. They quantify over the artifact. A retriever returns the
top *k* most similar chunks; a global question needs all of them, including the ones that
do not look similar.

## What retrieval silently loses

| Loss | Example |
| --- | --- |
| **Unknown unknowns** | A serializer key that appears in a fixture, not near the definition |
| **Cross-file invariants** | Middleware order in `server.ts` constrains a 429 written in `middleware.py` |
| **Negative constraints** | "Nothing else calls this" -- only provable by seeing everything |
| **Global consistency** | Three naming schemes for the same concept across modules |
| **History** | Why the workaround exists; the comment was deleted last year |
| **Ordering** | The bug is the sequence, not any single file |

Retrieval is a filter that decides what you never see. Embedding similarity is a good
proxy for "relevant", and a bad proxy for "sufficient".

## Three failure stories

**The rename.** `tenant_id` becomes `account_id`. The retriever finds the definition and
twelve call sites. It does not find the serialized key in a fixture, the string in a
migration, or the log field someone greps in a dashboard. Tests pass. Production breaks
on a payload nobody thought to search for.

**The auth audit.** Each file looks fine. The token is validated in the middleware,
cached under a key that omits the tenant, and trusted in one handler that reads the
header directly. No single chunk is a bug. The interaction is.

**The incident.** "It only fails on retries." The answer lives in a retry policy, a
header stripped by a gateway, and an idempotency key -- three services, three files, no
shared vocabulary. Similarity search returns three unrelated matches.

## The economics

List-price arithmetic at $0.10 per million input tokens (Savant's published rate; check
current pricing):

| Strategy | Tokens per task | Input cost | Cross-file coverage |
| --- | --- | --- | --- |
| Whole 2M repo, one request | 2M | **$0.20** | complete |
| 40-turn retrieval loop, 100k re-sent each turn | 4M | $0.40 | top-k only |
| Cached resident prefix across turns | 2M once + cache hits | **less** | complete |

Long context is not the expensive option. Repeated partial context is. Cached input
makes residency cheaper still: the prefix is paid for once and reused.

Latency tells the same story: one request versus forty round trips.

## Measured coverage

Coverage measured on a real 781k-token FHEVM Solidity repository (168 text files),
with the task "map every module that handles encrypted input... flag any place a
decrypted value is trusted without checking the proof", `k = 10`, lexical retrieval
(`run_eval.py`):

| Condition | Files visible | Tokens visible | Coverage |
| --- | --- | --- | --- |
| `rag-topk` | 1 of 168 | 13.9k | **1.8%** |
| `resident-200k` | 137 of 168 | 199.9k | **25.6%** |
| `resident` (4M window) | 168 of 168 | 781.3k | **100%** |

Two things worth noticing. The question asks about *every* module; retrieval returned
*one* file. And even a 200k window, which feels large, sees a quarter of this mid-sized
repo.

Retrieval is not stuck at 1.8% -- that is just one setting. At `k = 400` (with a 4M
budget, so the payload is not capped) the same lexical retriever reaches **65.0%**
coverage. But the retrieved payload is then
**507.5k tokens**, which no longer fits a 200k window: to close the gap, retrieval has
to become a long-context system itself. The last third is exactly where the cross-file
answer lives, and it is the part that still requires the whole artifact.

The `resident-200k` row is the first 200k tokens in dependency order, not an optimized
selection for the task. Treat it as an illustrative short-window baseline, not an upper
bound on what a 200k agent could do.

Iteration does not rescue it: an iterative retriever -- repeated rounds, each ranking
unseen chunks against the task plus its own previous picks, at the same 200k budget --
reaches **25.5%**, no better than simply truncating to 200k (25.6%). At a fixed budget,
retrieval strategy barely moves the ceiling; the budget is the binding constraint.

Coverage is not correctness. It is the ceiling on correctness, and the ceiling is the
argument: you cannot cite what you never saw.

## What a short-context model cannot match

It is not just cost. It is the *kind of answer*:

- Proving absence: "no other caller does this."
- Enumerating exhaustively: "every 429 path."
- Holding an invariant across a 40-file diff.
- Answering forty questions from one read instead of forty reads.

A short-context model with retrieval can approximate these. It cannot guarantee them,
and it cannot tell you what it did not see.

## When retrieval still wins

- The artifact is far larger than the window (Resident's selective mode handles this).
- The corpus changes faster than you can re-read it.
- Many tenants, few shared files.

Resident does not ban retrieval. It demotes it to the fallback it should be when the
window can hold the job.

## Honest limits

Long context has its own failure modes: distraction, stale details, lost middle. That is
why Resident pairs residency with a map, numbered invariants, checkpoints and an
independent verifier. A bigger window raises the ceiling; the workflow is what keeps the
answer correct.

## The one-line version

If the answer depends on everything, you should show the model everything.
