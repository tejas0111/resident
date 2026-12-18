# Coverage sample

Coverage only -- no model was called. This measures how much of a repository each
strategy can even see, which is the ceiling on what it can cite.

**Repo:** a real FHEVM Solidity repository, 168 text files, ~781k tokens (estimate).

**Task:**

> Map every module that handles encrypted input. For each one, name the file where its
> output is decrypted, and flag any place a decrypted value is trusted without checking
> the proof. Cite path:line for every claim.

**Command:**

```bash
python3 scripts/run_eval.py \
  --repo /path/to/fhevm-solidity \
  --task coverage-task.md \
  --out coverage-run \
  --k 10
```

**Output:**

```
repo: 168 files, ~781.3k tokens -> coverage-run/
condition      files  tokens  coverage
resident         168  781.3k   100.0%
resident-200k    137  199.9k    25.6%
rag-topk           1   13.9k     1.8%
```

The question says "every module". Top-k retrieval returned one file. That is the
structural failure, not a tuning problem.
