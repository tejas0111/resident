# Architecture

Resident is two layers:

1. **A portable skill** -- `SKILL.md` plus `references/`, plain Markdown that any
   harness can load. It encodes the workflow, not an implementation.
2. **A small CLI** -- `scripts/resident.py`, stdlib-only Python that makes the workflow
   reproducible: size a repo, pack a request, check a budget, validate a checkpoint.

The skill runs without the CLI. The CLI is what makes the workflow measurable.

```mermaid
flowchart TB
    R[Working tree] --> C[collect_files<br/>git-aware · binary-safe · secret-aware]
    C --> F[FileInfo list]
    F --> M[manifest<br/>tables · load order · zone verdict]
    F --> P[pack<br/>single-request prompt]
    M --> P
    P --> S[Savant<br/>or any OpenAI-compatible endpoint]
    S --> A[Agent answer / diff]
    A --> K[Checkpoint]
    K --> V[check<br/>validate resume contract]
    V -->|resume| P
```

## Components

| Component | File | Responsibility | Depends on |
| --- | --- | --- | --- |
| Skill entry | `SKILL.md` | When to use, the contract, the loop | -- |
| References | `references/*.md` | Deep guidance, loaded on demand | -- |
| Templates | `assets/*.md` | Map, brief, checkpoint | -- |
| Collector | `resident.py: collect_files` | Walk a repo (git-aware), skip binary/oversized | stdlib |
| Estimator | `resident.py: estimate_tokens` | ~4 chars/token planning estimate | -- |
| Budget | `resident.py: zone_for` | Occupancy -> zone -> policy | -- |
| Manifest | `resident.py: render_manifest` | Extension/directory tables, largest files, load order | Collector |
| Packer | `resident.py: build_pack` | One prompt: rules, map, files, task, output contract | Collector, Budget |
| Eval builder | `run_eval.py` | `resident` / `resident-200k` / `rag-topk` prompts + coverage | Packer, Collector |
| Checkpoint validator | `resident.py: check_checkpoint` | Required fields + occupancy parse | Budget |
| API adapter | `resident.py: cmd_call` | POST a packed prompt to an OpenAI-compatible endpoint | urllib |
| Benchmark runner | `bench.py` | Scenario matrix over OpenCode sessions; records usage, session id, scores and the structural ceiling | Packer, Scorer |
| Chart renderer | `bench_charts.py` | SVG charts, `SUMMARY.md` and the dashboard, all from the records | -- |
| Tests | `scripts/test_resident.py` | 78 stdlib unittest cases | -- |

## Design decisions

**Stdlib only.** No install step, no dependency drift, fully auditable. A judge can run
it with `python3` and nothing else.

**Deterministic output.** Files are sorted and packed in a stable order. Same repo in,
same prompt out. This matters twice: reproducible evals, and a warm provider prefix
cache across turns.

**Read-only by default.** `manifest`, `pack`, `zone` and `check` never touch the network.
Only `call` does, and only to the endpoint you configure.

**Secret-aware packing.** `.env`, private keys and credential files are excluded from
`pack` by default (`--include-secrets` overrides). A tool that turns repositories into
prompts must not exfiltrate them by accident.

**Window-agnostic.** The default is 4M because that is the window this was built for, but
`--window` accepts any size. The zones scale.

**Skill-first, CLI-optional.** The methodology survives a harness change; the CLI is a
convenience, not a lock-in.

## Data model

```python
@dataclass
class FileInfo:
    path: str      # repo-relative posix path
    bytes: int
    lines: int
    tokens: int    # estimate, never a billing number
    ext: str
```

`Zone(name, pct, policy)` is the only other type. Everything else is pure functions over
those two, which is why the tests are fast and the output is deterministic.

## Extension points

- **Tokenizer**: replace `estimate_tokens` with a real tokenizer; everything else follows.
- **Provider**: `call` is one OpenAI-compatible adapter; add others next to it.
- **Harness adapter**: the skill is already portable; a harness-specific loader is a
  small wrapper, not a fork.
- **Grader**: `references/evals.md` defines the protocol; an automated grader is the
  next tool to add.

## Limits

- Token counts are estimates (~4 chars/token). Good for planning, not for billing.
- The retrieval baselines (`rag-topk`, `rag-iter`) are lexical and deterministic; they
  ship in `run_eval.py`, and they are not a production RAG agent.
- `pack` puts the mission first, so changing the task invalidates the provider's prefix
  cache for the whole working set. A cache-ordered variant (stable set first, mission and
  output contract last) is future work.
- `call` needs a real endpoint and key; without them the rest of the CLI still works.
