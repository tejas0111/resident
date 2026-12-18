# Submission kit

Everything needed to enter The Contextmaxxing Competition. Deadline: **Friday Dec 18,
2026, 11:59 p.m. PT** (verify at [subq.ai/contextmax](https://subq.ai/contextmax) -- the
page has shown both Dec 15 and Dec 18).

## Rules checklist

An entry is only complete with **both** the X post and the form.

- [ ] Project built with SubQ Savant (API, OpenCode or Vercel).
- [ ] Public code repository, live until winners are announced.
- [ ] README explains how the project uses Savant (see "Built with SubQ Savant").
- [ ] X post from a public account, containing:
  - [ ] link to the repository
  - [ ] demo video **or** screenshots
  - [ ] tag `@subquadratic`
  - [ ] hashtags `#BuiltWithSavant` and `#contest`
- [ ] Entry form at subq.ai/contextmax with: full name, email, X handle, country of
  residence, X post link, repo link, team members, 18+ confirmation.
- [ ] Original work; third-party code credited (this repo is MIT; the demo uses Pillow,
  ffmpeg and edge-tts, the DejaVu fonts, and the SubQ/OpenCode marks belong to them).
- [ ] No confidential data, no malware, no other people's personal data.

Eligibility: 18+, not in excluded regions (rules list sanctioned regions, Quebec, Italy,
Brazil). One to three entries per person/team.

## Tweet drafts

Fill every `[...]` with a real, measured number. Never post an unmeasured claim.

**Draft 1 -- the hook (recommended)**

> Pointed Savant at a 781k-token repo in ONE request. No chunking. No RAG.
>
> Top-k retrieval showed it 1.8% of the repo. The full 4M window: 100%. It read 156/168 files in full, and all 87 line citations it wrote resolved against the source.
>
> Repo: github.com/tejas0111/resident
>
> #BuiltWithSavant #contest @subquadratic

**Draft 2 -- the thesis**

> Your agent doesn't need a smaller context. It needs a better one.
>
> Resident: whole-repo residency, numbered invariants, checkpoints that actually resume, and verifiers that fork from the map instead of the diff.
>
> Built on Savant's 4M window: github.com/tejas0111/resident
>
> #BuiltWithSavant #contest @subquadratic

**Draft 3 -- the workflow angle**

> Most "multi-agent" harnesses split the repo into fragments and hope.
>
> Resident does the opposite: every role shares one resident prefix, verifiers stay independent, and truth is never evicted at compaction.
>
> github.com/tejas0111/resident
>
> #BuiltWithSavant #contest @subquadratic

## Launch thread (ready to post)

Fill `[REPO]` and `[HANDLE]`. Attach the brand film to post 1.

**1/ Hook**

> Your coding agent can read 4 million tokens. So why is it still grepping?
>
> We built Resident: a whole-repo workflow for @subquadratic Savant.
>
> On a real 781k-token repo, one-shot retrieval showed the model 1.8% of the files.
> The full window sees 100%.
>
> #BuiltWithSavant #contest

**2/ The problem**

> Retrieval decides what your agent never sees: the caller it didn't fetch, the
> migration still using the old key, the invariant that lives between three files.
>
> More context is not a bigger prompt. It is the end of guessing.

**3/ What it does**

> Resident spends the window instead of rationing it:
> - load the artifact once, keep the source resident
> - map modules and number the invariants
> - checkpoint a resume contract at 65%, never compact truth away
> - fork independent verifiers over the same cached prefix

**4/ The workflow**

> Runs in @opencode as one skill and three commands: `/resident-map`,
> `/resident-checkpoint`, `/resident-verify`.
>
> MIT. Stdlib CLI. 46 tests. No vector DB, no chunker.

**5/ The proof**

> Recorded run on a real 781k-token FHEVM repo: 156/168 files read in full, 87
> line-anchored citations mechanically checked, 87 valid.
>
> It is a run, not a benchmark -- and the scored eval protocol ships in the repo
> instead of a victory lap.

**6/ Call to action**

> Repo: [REPO]
>
> If you are building long-context agents, stop retrieving what you can hold.
>
> #BuiltWithSavant #contest @subquadratic @opencode

Posting notes: post the video natively (not a link), put the repo link in post 1 or the
thread, reply with the demo, and do not buy reach -- the rules disqualify it.

## Demo storyboard (83s, narrated)

| Time | Scene | On screen |
| --- | --- | --- |
| 0:00-0:09 | Issue | `1.8%` of a real repo reaches a top-k retriever; the window was never the problem |
| 0:09-0:22 | Issue | 168-file grid with one retrieved; the caller, the migration, the invariant |
| 0:22-0:29 | Skill | Resident reveal; 4M-token window bar |
| 0:29-0:39 | Skill | `manifest` + `pack` terminal; the seven-step loop |
| 0:39-0:53 | Skill | Zone hits 67.5% Red; checkpoint card; PASS stamp |
| 0:53-1:03 | Benefit | Coverage bars: 1.8% / 25.6% / 100% |
| 1:03-1:14 | Benefit | Verifier forks share one cached prefix; $0.20 vs $0.40 |
| 1:14-1:23 | Close | Repo URL, hashtags, MIT |

Narration is part of the render (`demo/render_demo.py`), with on-screen captions.


Rules for the recording: real terminal, no cuts that hide failures, show the command
before its output, keep the repo size visible.

Three reproducible cuts are generated by code: an 83-second workflow cut
(`demo/render_demo.py`), a 92-second brand film (`demo/brand_film.py`), and a narrated
project film from the 3D + motion pipeline in [`demo/3d/`](../demo/3d/README.md)
(`film.py` -> `overlay.py` -> `finish.sh`, then `narrate.sh`). See
[`demo/README.md`](../demo/README.md); set the URL with `make set-repo-url URL=https://github.com/tejas0111/resident`
before rendering the final version.


### Demo commands

```bash
REPO=/path/to/a/repo-at-least-1M-tokens

# 0:05 -- size it
python3 scripts/resident.py manifest "$REPO" --window 4000000

# 0:15 -- pack ONE request
python3 scripts/resident.py pack "$REPO" \
  --task "Map every module that handles auth. Flag any place a token is trusted without validation. Cite path:line." \
  --out /data/tmp/demo-request.md

# 0:25 -- send it (needs SUBQ_BASE_URL and SUBQ_API_KEY)
python3 scripts/resident.py call --prompt /data/tmp/demo-request.md

# 0:45 -- checkpoint contract
python3 scripts/resident.py check examples/checkpoint-example.md

# 0:52 -- coverage table
python3 scripts/run_eval.py --repo "$REPO" --task /data/tmp/demo-task.md --out /data/tmp/demo-eval
```

If the repo is smaller than 1M tokens, say the real number -- do not inflate it. A
truthful 400k demo beats a fake 2M claim, and the judges can check.


## Form fields

Prepare before opening the form:

```
Full name:      ...
Email:          ...
X handle:       @...
Country:        ...
X post link:    https://x.com/.../status/...
Repo link:      https://github.com/.../resident
Team members:   ... (or none)
Age:            18+ confirmed
```

## Pre-flight

```bash
cd resident
make test                     # 46 tests pass
python3 scripts/resident.py manifest . --window 4000000
git status                    # clean
git log --oneline -3
```

Then: post on X, copy the post link, fill the form, and keep a screenshot of both.

## Do not

- Do not buy views or use bots -- the rules disqualify it.
- Do not miss the form: the post alone is not an entry.
- Do not claim numbers you did not measure.
- Do not ship secrets: `pack` excludes `.env` and keys by default; check anything you
  paste into a public post.
