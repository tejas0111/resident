# Keys

Answer keys live here, one file per task, written **before** the run and never sent to
the model.

Format -- one fact per line:

```markdown
- FACT: FHE.fromExternal is the only caller of Impl.verify | codegen/templates.ts
- FACT: the ACL grants transient access to msg.sender after verification | codegen/templates.ts
```

Score an answer:

```bash
python3 scripts/score_run.py --key keys/T1.md --answer runs/T1/answer.md
python3 scripts/score_run.py --key keys/T1.md --answer runs/T1/answer.md --strict-quotes --root /path/to/repo
```

`--strict-quotes` additionally requires a verbatim quote for the cited path, grounded in
the file (inline backticks, or a fenced block just below the citation). It is a lower
bound; the plain score is an upper bound.

Compare two conditions on the same key:

```bash
python3 scripts/score_run.py --key keys/T1.md \
  --compare runs/T1/resident/answer.md runs/T1/rag-iter/answer.md
```

It reports the discordant pairs and the exact McNemar p-value.

A fact counts as covered when the answer cites the path and at least half of the claim's
content terms appear in the answer. It is a mechanical check, not a judgment of
correctness: a covered fact can still be wrong. Use it to keep scoring consistent, then
read the misses by hand.

Do not commit real keys for a benchmark you intend to run blind -- keep them out of the
repo the model can read.
