# Resident Console -- design

Date: 2026-12-18. Status: approved by the user's "add all / grind" directive; this doc is
the contract the build follows. Owner: the agent.

## Intent

Give Resident the product surface the category leaders have (a web app), and make it the
one surface that is *evidence-first*: every number in it drills down to the recorded run,
session and sealed key that produced it.

## Goals

- A real server-rendered app in `web/`, deployed as one Railway service, zero dependencies.
- Read-only over the repository's records; no arbitrary filesystem access, no shell, no
  outbound network from the server.
- Five views: Overview, Benchmark explorer (with a receipt drawer), Try it (manifest /
  dose), Verify (citations + quotes), Proof ledger.
- Judge-checkable: `python3 web/test_server.py` covers the API and the path guard.

## Non-goals

- No auth, database, user accounts or writes.
- No model calls from the web app: the live tools run the deterministic CLI on bundled
  demo repositories.
- No new benchmark numbers.

## Approaches considered

- **A. Extend the static `bench/report.html`.** Cheapest, but it is a document, not an app.
- **B. Stdlib server + vanilla frontend, one Railway service.** Picked: real interactivity,
  no build step, no dependency risk, deployable from the repo as-is.
- **C. SPA + database + auth.** Most product-like, but it needs a framework, a DB and
  sessions; too much unverified surface for the deadline.

## API contract

JSON only, `Content-Type: application/json`, 1 MB body cap, `GET`/`POST` only.

- `GET /healthz` -> `{"ok": true}`
- `GET /api/summary` -> `{"counts": {...}, "runs": [Run]}` where Run is
  `{scenario, arm, source, outcome, input_tokens, strict, strict_recall, lexical,
  ceiling, session_id, citations_ok, citations_checked}`
- `GET /api/run/<scenario>/<arm>` -> `{...record, "answer_text": str}` (answer capped at
  200k chars; 404 if absent)
- `GET /api/claims` -> `[{"claim","artifact","status"}]` parsed from `docs/CLAIMS.md`
- `GET /api/demo/repos` -> `[{"id","files","tokens","why"}]` for the bundled allowlist
- `POST /api/demo/manifest` `{repo, budget}` -> `{"text": str}`
- `POST /api/demo/dose` `{repo, task, budgets}` -> `{"text": str}` (no key, coverage only)
- `POST /api/demo/verify` `{repo, answer}` -> `{"citations": {...}, "quotes": {...}, "text": str}`
- Static: `/` -> `web/static/index.html`; `/static/*`; `/charts/<name>.svg` from
  `bench/charts/`; `/hero.svg` from `assets/hero.svg`.

Allowlist for `repo`: `calibration/fixture-01`, `calibration/fixture-02`,
`examples/run-T1-fhevm/demo-repo` (a small bundled tree created for the app if absent).
The server resolves the path and requires it to be inside the allowlist entry.

## Frontend

One page, five tabs, vanilla JS. Palette from `assets/hero.svg` (deep navy `#08111f`,
mint `#7ee0b8`, cyan `#39c0d6`), system fonts, responsive, keyboard accessible. The
benchmark tab filters by scenario/arm/source and opens a receipt drawer per row. Charts
are the committed SVGs, served from `/charts/`.

## Deployment

`Procfile`: `web: python3 web/server.py --port $PORT`.
`railway.json`: Nixpacks builder, health check `/healthz`, restart on failure.
`web/README.md`: local run, tests, and `railway up` / `railway domain` steps.

## Risks and mitigations

- **Path traversal** -> resolve + allowlist + test.
- **Large answers** -> capped at 200k chars; body capped at 1 MB.
- **Slow CLI calls** -> the demo repos are tiny; a per-call timeout is enforced.
- **No Railway credentials yet** -> the app is deployable but not deployed; the deploy
  steps are documented and tested locally.

## Visual direction (frontend-design pass)

Subject: a context-window instrument for auditing whole repositories. Audience: judges
and developers. Job: make the evidence legible and trustworthy, and let someone run the
deterministic tools. Direction: **the instrument manual** -- an editorial, technical
document, not a SaaS dashboard.

Tokens:

- Color: `--void #08111f`, `--hull #0d1c2e`, `--rule #1e3550`, `--paper #e9f2f9`,
  `--mute #8aa0b5`, `--signal #7ee0b8` (within window / success), `--probe #39c0d6`
  (interactive), `--alarm #e8735a` (failure), `--hold #e6b450` (partial).
- Type: two families. A serif stack (`ui-serif, "Iowan Old Style", Georgia, serif`) for
  display and prose; `ui-monospace, "SFMono-Regular", Menlo, monospace` for every number,
  label, table cell and receipt. No third family.
- Layout: left-aligned, masthead with the mark and a session line; the window ruler as the
  hero figure; hairline rules instead of cards; figures numbered and captioned
  (`Fig. 1 -- the budget cliff`); tabs as an underlined row; the receipt drawer as a
  full-height right panel.

Principles: evidence is the aesthetic; one signal color; no shadows or uniform rounded
cards; numbers are exact before they are pretty; one motion (the drawer), nothing else.

Anti-slop checklist: no purple gradients, no centered hero, no identical rounded card
grid, no emoji, no eyebrow caps on every section, no "supercharge" copy.
