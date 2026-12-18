I cannot complete this mission from the attached working set. The files that implement the scrape → head → WAL → checkpoint → replay path are not in the pack, and I will not invent hops, checkpoint contents, or durability guarantees.

## What is missing and why it matters

The pack states that 524 files were omitted by `--max-total-tokens`. In the included content:

- There is no `scrape` Go source at all (only `scrape/testdata/bearertoken.txt`).
- The only included `tsdb` Go source is `tsdb/index/index.go`, which is the block index reader/writer, not the head/WAL.
- There is no `tsdb/head*.go`, no `tsdb/wlog/*`, no `tsdb/checkpoint*.go`, and no `tsdb/db.go`.
- `cmd/prometheus/main.go` wires the storage, scrape manager, and TSDB startup, but the WAL append, compaction, checkpoint, and replay implementations live in the omitted `tsdb` files.

Without those files, any answer to “name every hop”, “what does a checkpoint contain”, “which samples are replayed or dropped”, or “where can a sample be appended twice” would be a guess.

## Per question

1. **Hops from scrape appender to WAL write:** not found. I looked in `cmd/prometheus/main.go`, `cmd/promtool/backfill.go`, `cmd/promtool/tsdb.go`, `tsdb/index/index.go`, `config/config.go`, and the included `model/textparse/*` files. None contains the scrape appender → head → WAL write path.
2. **Head compaction and checkpointing:** not found. I looked for head compaction, checkpoint, and WAL segment code in the same working-set files. No implementation is present.
3. **Restart replay, dropped samples, and duplicate appends:** not found. No WAL replay implementation is included.
4. **Errors swallowed, retried, or converted to metrics on this path:** not found for the WAL path. The included files do not contain the relevant append/WAL error handling.

## What would make this answerable

Re-pack the artifact with the storage path included, for example a higher `--max-total-tokens` or a narrowed file set covering `tsdb/` (especially `head_append.go`, `head_wal.go`, `checkpoint.go`, `db.go`, and `wlog/`) plus `scrape/scrape.go`. Then the four questions can be traced with line-accurate citations.

No code change is being proposed; this is an analysis request, and the blocker is missing source, not a repository defect.