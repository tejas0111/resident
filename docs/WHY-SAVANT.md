# Why the 4M window

The argument is one measured fact. In [`examples/run-aiohttp-1m/`](../examples/run-aiohttp-1m/)
a real aiohttp checkout was packed whole and sent once: **1,371,199 provider-reported input
tokens in a single request**. A 1M-token window cannot accept that request -- not "would do
worse", cannot. The same request is:

```
python3 scripts/resident.py zone --tokens 1371199 --window 1000000
Occupancy: 1.37M / 1.00M (137.1%)
Zone:      Black

python3 scripts/resident.py zone --tokens 1371199 --window 4000000
Occupancy: 1.37M / 4.00M (34.3%)
Zone:      Green
```

At 1M it is over budget before the model reasons at all. At 4M it is a third of the
window, with 2.63M tokens of headroom for the answer, verifier forks and a resumed
session.

The packer refuses rather than truncating silently:

```
$ python3 scripts/resident.py pack <aiohttp> --task ... --window 1000000
error: packed request is ~1.31M tokens, over the 1.00M window. Use --exclude,
--max-file-tokens, selective residency, or --force.
```

## What the extra window buys

- **Whole artifacts, not slices.** A 1.3M-token repository, a 2-4M-token monorepo, a full
  multi-day agent campaign, years of filings -- all in one request.
- **Room to think.** The answer, the map, the invariants and a checkpoint all live beside
  the source instead of competing with it.
- **Cheap forks.** Verifier roles share one cached resident prefix; each fork appends a
  small brief instead of re-reading the repo.
- **Durable sessions.** What must survive compaction -- user corrections, numbered
  invariants, evidence pointers -- does not have to be thrown away to make room.

## The cost argument

At the published $0.10 per million input tokens (check current pricing), 1.37M input
tokens is about **$0.14** for one request. A 40-turn retrieval loop that re-sends 100k
tokens per turn pays 4M tokens for the same task -- about $0.40 -- and still misses what
the retriever never ranked. Cached input makes the resident prefix cheaper across turns
and forks, which is the opposite of a retrieval loop's economics.

## Why the workflow needs it, not just the model

- **Exhaustive and negative claims** -- "no other caller", "every 429 path" -- quantify
  over the artifact. The seam test
  ([`SEAM-TEST.md`](SEAM-TEST.md)) shows that in a recorded whole-repo answer, all six
  exhaustive claims are unprovable from any proper slice by construction.
- **Verifier independence** is only affordable when the prefix is held once and forked,
  not re-read per role.
- **Resume** exists because a long run is a long-horizon run: the contract preserves what
  a compaction would evict.

## What this harness has actually sent

The largest single request recorded here is **3,841,033 provider-reported input tokens**
(91.6% of the 4.19M window) in [`bench/runs/prometheus-tsdb.whole.json`](../bench/runs/prometheus-tsdb.whole.json),
from a 12.15 MB packed prompt. The CLI refuses any *single attachment* over 10 MiB:

```
Cannot attach a directory, special file, or file larger than 10 MiB: prompt.md
```

That is a per-file limit, not a per-request one: several `--file` flags merge into one
user message, and the message itself (stdin or the local HTTP API) accepts an arbitrary
prompt body -- the 3.84M request was sent through stdin. So a larger single request is
technically possible. What is not possible is *predicting* its provider token count: the
same `chars/4` estimate landed within 5% on aiohttp (1.31M -> 1.371M), 27% low on
prometheus (2.61M -> 3.33M) and 26% low on the TSDB scenario (3.04M -> 3.84M). A request
aimed just past 4.14M could as easily overshoot the 4.19M window as reach it, so we have
not gambled a run on it.

## What we do not claim

- Not that Savant is better than any other model at reasoning. The claim is narrower: for
  whole-artifact work the window is the binding constraint, and 4M removes it where 1M
  does not.
- Long context has its own failure modes -- distraction, stale details, lost middle. That
  is why Resident pairs residency with a map, numbered invariants, checkpoints and an
  independent verifier.

The one-line version: **if the answer depends on everything, you should be able to show
the model everything -- and still have room to work.**
