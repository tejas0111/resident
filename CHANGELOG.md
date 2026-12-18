# Changelog

All notable changes to this project are documented here.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added

- `web/`: the Resident Console -- a stdlib, read-only server plus an editorial landing page and
  a console with a filterable benchmark matrix, per-run receipt drawer, demo tools and the
  claims ledger. Deployed on Railway.
- `pyproject.toml`: the CLI installs as the `resident` command.
- MCP: `bench_list` and `bench_receipt`.
- `pack --line-numbers` and `pack --include-from` (the oracle-retrieval arm).
- `bench.py ledger`: a hash-chained ledger over every benchmark record.
- `.github/workflows/verify.yml`: tests and the offline judge on every push.
- `resident tour`: 13 workflow stages executed end to end on a bundled fixture (`make tour`).
- `scripts/ci_gate.py`: a context-budget CI gate with a GitHub Actions input.
- `key gen` plus `dose --seal`: a key that changed after sealing is refused.
- `seam --html`: the per-claim split analysis as a self-contained page.
- `assets/figures/`: receipt, loop and budget diagrams for the README.
- `examples/forks/`: a verifier-fork run with a confirmed invariant, a conflict and a gap.
- Planted-defect Verify demo: one click loads an answer with 2 bad citations and 1 ungrounded quote.
- MCP: `dose`, `seam` and `key_verify` (10 tools).
- `bench/`: a sealed-key scenario suite with one receipt per run -- provider usage,
  OpenCode session id, prompt hash, key hash, answer and deterministic score.
- `scripts/bench.py`: run one scenario/arm or the whole matrix through OpenCode session
  control; `scripts/bench_charts.py`: SVG charts, `SUMMARY.md` and a one-file dashboard.
- `/resident-bench` OpenCode command.
- Three new scenarios across aiohttp, prometheus and fhevm, with keys written from the
  repository alone and sealed by sha256 before the first run.
- `pack --line-numbers`: prefix every source line with its number so an answer can cite
  exact `path:line` positions (opt-in; the default prompt is unchanged).
- `bench.py ceilings`: record how many key files were even present in a budget's pack, so
  a budget miss is not reported as a model miss.

## [0.1.0] - 2026-12-16

### Added

- `SKILL.md`: whole-repo workflow for long-context agents, with progressive disclosure.
- `references/`: residency, context budget, checkpointing, roles, evals, anti-patterns.
- `assets/`: repo map, task brief and checkpoint templates.
- `scripts/resident.py`: `manifest`, `pack`, `zone`, `check`, `call`.
- `scripts/resident.py map` and `split`: a repo-map skeleton and token-balanced verifier slices.
- `scripts/resident.py verify`: mechanical citation gate for an answer (`path:line` must exist; `--quotes` checks verbatim quotes near the citation).
- `scripts/resident.py run`: explicit command runner that logs exit code, duration and a bounded failure tail for the repair loop.
- `calibration/fixture-02`: a 14-file billing service with nine planted defects; blind `resident` vs `rag-iter` runs scored 9/9 vs 7/9.
- `scripts/run_eval.py`: builds `resident`, `resident-200k` and `rag-topk` eval prompts
  with coverage stats.
- `scripts/score_run.py`: deterministic recall scoring against a sealed key; `tasks/` and
  `keys/` hold the task and key format. `--strict-quotes` also requires a grounded
  verbatim quote for each fact; `--compare A B` runs an exact McNemar over per-fact outcomes.
- `demo/render_demo.py`: reproducible 83-second narrated product reveal (edge-tts voice,
  Pillow frames, ffmpeg), with PNG stills for screenshots.
- `demo/style_lab.py`: ten 5-second style samples (same content, same voice line) for
  choosing the visual direction of the demo.
- `demo/brand_film.py`: 92-second brand film in the SubQ palette with the official mark,
  mask reveals and voice-over.
- `integrations/opencode/`: OpenCode skill install plus `/resident-map`,
  `/resident-checkpoint` and `/resident-verify` commands.
- `examples/run-T1-fhevm/`: a recorded whole-repo run on a real 781k-token repository --
  156/168 files read in full, every line-anchored citation validated. A run, not a score.
- `scripts/test_resident.py`: stdlib unittest cases.
- `docs/`: architecture, workflow, why long context, evaluation, competitive analysis,
  submission kit.
- `examples/`: real manifest output, packed prompt sample, validated checkpoint,
  walkthrough.

### Security

- `pack` excludes secret-like files (`.env`, private keys, credentials) by default;
  `--include-secrets` overrides.
