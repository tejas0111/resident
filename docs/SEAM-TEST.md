# Seam test: what a split cannot see

Every claim in a whole-repo answer cites evidence files. Cut the repository into parts and
a claim becomes invisible unless one part holds all of its evidence. Negative and
exhaustive claims ("only caller", "every 429 path") quantify over the artifact, so no
proper slice can prove them at all. Retrieval is just the extreme of this family.

Run it on the recorded T1 answer against a checkout of `v0.7.0-4`:

```bash
python3 scripts/seam_test.py --answer examples/run-T1-fhevm/answer.md \
  --root /path/to/fhevm-solidity --parts 2,4,8
```

Measured on the recorded answer (28 claim-bearing units, paragraph granularity):

```
seam test: 28 claims (single 12, cross 10, exhaustive 6)
parts  strategy    visible  straddled  exh-uns provable
    2  balanced     16/28           8       6/6
    2  directory    20/28           5       6/6
    2  dependency   20/28           6       6/6
    4  balanced     14/28          10       6/6
    4  directory    16/28           8       6/6
    4  dependency   17/28           7       6/6
    8  balanced     14/28          10       6/6
    8  directory    16/28           8       6/6
    8  dependency   15/28           9       6/6
```

At four balanced parts, every one of the ten cross-file claims needs files from more than
one part, and all six exhaustive/negative claims are unprovable from any proper slice by
construction -- merging cannot recover them, only holding the whole artifact can.

**What it does not prove.** The claim inventory is extracted post hoc from the answer's own
citations, not from a sealed key; "exhaustive" is a wording heuristic; and a merge with
overlapping slices could recover some straddled claims. It is a mechanism analysis of one
recorded run, not a benchmark.
