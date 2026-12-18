# Residency

Residency is the default: the whole working set lives in the window and stays there.
Retrieval is the fallback for when the artifact is bigger than the window, not the
default for when it fits.

## Two modes

| Mode | When | What the model sees |
| --- | --- | --- |
| **Resident** | Working set < ~60% of the window | Everything: all source, tests, schemas, config, docs that matter |
| **Selective** | Working set > ~90% of the window | The largest coherent slice + an index to the archive |

Between 60% and 90% you are resident, but you trim before you load: generated code,
vendored dependencies, lockfiles, old migrations, fixture blobs. Trim by category, not
by guessing which source file matters.

## Sizing procedure

1. Run `python3 scripts/resident.py manifest ROOT`.
2. Read the verdict and the directory table.
3. Decide with the table above.
4. Write the decision into the repo map: mode, resident set, archive index.

Never start reading files before you have the manifest. You will read the wrong ones
first and pay for them for the rest of the run.

## Load order

Dependency order, not alphabetical:

1. Manifests and README (`package.json`, `pyproject.toml`, `go.mod`, `README.md`).
2. Entry points (`main`, `index`, `app`, `cli`, `server`).
3. Schemas and types -- the shapes everything else agrees on.
4. The modules named by the task.
5. Their callers and callees, one hop out.
6. Tests covering the touched areas.
7. Config and deployment files.

One hop is usually enough. If you keep walking the graph you will load the whole repo --
which is fine in resident mode and expensive in selective mode.

## What to index instead of load

- generated code and build output
- vendored dependencies
- lockfiles
- fixture and snapshot blobs
- documentation sites, changelogs, old migrations
- binary assets

Index them in `ARCHIVE_INDEX.md`:

```markdown
| Path | One line | Load when |
| --- | --- | --- |
| `vendor/foo/` | vendored HTTP client | you suspect the bug is in foo's retry logic |
| `migrations/2023/` | old schema migrations | a column's history is ambiguous |
```

## Re-hydration protocol

When a fact from the archive matters:

1. Find it in the index.
2. Load the **whole file**, not a snippet -- snippets are how line numbers lie.
3. Update the map with what you learned.
4. Only then act on it.

## Cache discipline

Long-context providers cache the prefix. Keep it warm:

- Stable order: manifests, then map, then files in a fixed order, then the task.
- Append-only: add new files at the end of their section instead of reordering.
- Task last: the changing part of the request goes at the end.
- Do not re-pack the same repo with a different file order between turns.

`resident.py pack` sorts deterministically for exactly this reason.
