# Key protocol: write, seal, run, reveal

A score is only as good as the key it was measured against. If the key can be edited
after the answer is read, the score can be edited too. The protocol is commit-reveal:

1. **Write** the key from the repository alone, before the run.
2. **Seal** it: publish a sha256 of the exact key bytes.
3. **Run** every arm and score against the key, refusing to score if it no longer
   matches the seal.
4. **Reveal** the key after scoring, so anyone can check it against the seal.

The key is never sent to the model. The seal is committed or timestamped before the
first run; the key is published after the last score.

## The key format

One fact per line:

```markdown
- FACT: <claim> | <required path>
```

`<claim>` is what the answer must say. `<required path>` is the file it must cite.
The last `|` separates them, so a claim may itself contain a pipe. `score_run.py`
accepts `- FACT:`, `* FACT:` and bare `FACT:` lines.

Scoring is mechanical: a fact is covered when the answer cites the path and at least
half of the claim's content terms appear. `--strict-quotes` is a lower bound: it also
requires a verbatim quote for that path, grounded in the file. Both are shallow checks,
not a judgment that the answer is correct.

## The loop

Generate a skeleton from the task (the slots are comments, so an unfilled skeleton
has zero facts and cannot be scored by accident):

```bash
python3 scripts/resident.py key gen --task tasks/T1.md --facts 12 --out keys/T1.md
```

Fill every slot by reading the target repository -- by hand or with an agent that is
not the one being evaluated. Never show the key to the model being tested.

Seal it:

```bash
python3 scripts/resident.py key seal keys/T1.md
# sealed keys/T1.md: 3f2a... (12 facts, 2140 bytes)
#   -> keys/T1.md.seal.json
```

By default the seal is written next to the key as `<key>.seal.json`; `--out` puts it
elsewhere. The seal is a small JSON file:

```json
{
  "schema": "resident-key-seal-v1",
  "key_sha256": "3f2a...",
  "key_bytes": 2140,
  "key_facts": 12,
  "created_utc": "2026-12-18T20:12:23Z",
  "note": "Commit this file before the run; reveal the key only after every arm is scored."
}
```

Commit or publish the seal -- and only the seal -- before the run.

Score with `dose`, passing both files:

```bash
python3 scripts/resident.py dose /path/to/repo --task tasks/T1.md \
  --key keys/T1.md --seal keys/T1.md.seal.json \
  --budgets 100k,200k,400k,700k,whole --out runs/T1
```

Before the first model call, `dose` hashes the key and compares it to `key_sha256`.
If they differ it prints `refusing to score: the key changed after it was sealed` and
exits 2, without calling a model or writing a report.

After every arm is scored, publish the key and verify it one more time:

```bash
python3 scripts/resident.py key verify keys/T1.md --seal keys/T1.md.seal.json
# SEAL OK: keys/T1.md matches keys/T1.md.seal.json (12 facts)
```

`key verify` exits 0 on a match, 1 on a mismatch and 2 when a file is missing or the
seal is unreadable. `key seal` exits 0; `dose --seal` exits 2 on a mismatch.

## Worked sequence

```bash
# 1. before the run: task -> skeleton -> filled key (from the repo, never from an answer)
python3 scripts/resident.py key gen --task tasks/T1.md --facts 12 --out /tmp/T1.key.md
$EDITOR /tmp/T1.key.md

# 2. seal, and publish the seal (commit it, or timestamp it somewhere public)
python3 scripts/resident.py key seal /tmp/T1.key.md
git add /tmp/T1.key.md.seal.json   # in practice: copy the seal into the published repo

# 3. run every arm; dose refuses to score if the key changed
python3 scripts/resident.py dose /path/to/target --task tasks/T1.md \
  --key /tmp/T1.key.md --seal /tmp/T1.key.md.seal.json --out /tmp/T1.dose

# 4. reveal: publish the key and check it against the published seal
python3 scripts/resident.py key verify /tmp/T1.key.md --seal /tmp/T1.key.md.seal.json
cat /tmp/T1.key.md
```

If the key needs a typo fix before the run, edit it, seal again and republish the new
seal. After the run, a changed key is a changed score: re-seal only if you publish both
the old and the new seal and say why.

## The honest limit

A seal proves **ordering only if it was published or timestamped before the run**.

- A seal kept private can be regenerated after seeing the answer. Anyone who can edit
  both the key and the seal can hide a change; the hash only catches accidental or
  unilateral edits.
- A seal commits to bytes, not to honesty or correctness. A wrong key sealed early is
  still a wrong key, and a seal says nothing about who wrote it. A signed commit or a
  third-party timestamp adds authorship and time; sha256 alone adds neither.
- `key_facts` is what the key claimed at seal time, not a check that the facts are good.
- The protocol assumes operational discipline: the key stays out of the model's context
  and out of the repository it reads. No hash can enforce that.
- The score is deterministic but shallow. Read the misses by hand before trusting a
  number.
