# Competitive analysis

What the field looks like, where Resident stands, and what has to be true to win.
Updated 2026-12-16, two days before the deadline.

## The competition

- **Event:** The Contextmaxxing Competition, Subquadratic. $40,000 total, five prizes.
- **Our category:** Best Agent Workflow ($5,000) -- also eligible for Grand Prize ($20,000).
- **Deadline:** Friday Dec 18, 11:59 p.m. PT (verify at subq.ai/contextmax).
- **Judging:** use of long context, technical execution, usefulness, originality.
  Ties break on long context first.
- **Organizer's own filter:** "If your project would work just as well on a small context
  model, it won't win."

## What the field actually looks like

A blind review of twelve public entries in the harness/workflow space (each analyzed
independently, without knowledge of Resident) found:

- **"Whole repo in one request" is table stakes.** At least eight entries pack a million
  or more tokens in a single request. The window is no longer a differentiator.
- **Few prove it was necessary.** Where retrieval baselines were run, several found
  retrieval close or equal. The two largest reported gaps both compared against a
  one-shot BM25 retriever, not an iterative agent.
- **Verification usually means "the quote exists", not "the finding is true".**
- **Every entry is N=1, self-authored benchmarks, no external users.**
- **The most credible entries are the ones that publish negative results.** The ones
  with headline numbers that do not match their own artifacts read worst.

Blind scores across the twelve ranged from 2.75 to 4.00, mean 3.31. Resident was not in
that set; our own estimate of 4.25 is an author's score and should be discounted.

## Where Resident stands

| Criterion | Evidence for | Evidence against |
| --- | --- | --- |
| Use of long context | Whole-repo residency is the design; coverage measured on a real 781k repo (1.8% / 25.6% / 100%); a >1M single request with provider usage (1,371,199 tokens) | The scored >1M run is n=1 (15/16 strict); the 781k run read ~270k tokens and is unscored |
| Technical execution | Tested stdlib CLI, deterministic output, secret-aware packing, reproducible demo | The skill's value is not empirically validated; no model-run eval |
| Usefulness | Portable skill + OpenCode commands + CLI; works on any harness | No users, no hosted demo, requires the user to bring a key |
| Originality | Checkpoint resume-contract, zone policy, verifier forks, residency framing | The "pin the whole repo" idea is in the air |

The honest position: top quartile on paper, unproven in exactly the way the strongest
entries are unproven -- and missing the one artifact judges can evaluate directly, a real
long-context run with a visible answer.

## The OpenCode edge

OpenCode is Subquadratic's official partner surface for Savant, and the judges know it.
An OpenCode-native workflow has three advantages no web app can claim:

1. **It runs where Savant runs.** One skill, three slash commands, no install friction.
2. **It demonstrates the workflow, not a mock.** The judges can reproduce the session.
3. **It uses the harness's own primitives** -- subagent forks, checkpoints, commands --
   which is exactly what "Best Agent Workflow" is supposed to reward.

The integration is in [`../integrations/opencode/`](../integrations/opencode/). It is an
edge only if the demo shows it working; otherwise it is configuration.

## Verdict

- **Best Agent Workflow:** winnable with a real 1M+ run and one scored task. Without
  them, the workflow's case rests on design rather than evidence.
- **Grand Prize:** a stretch -- app/world entries demo more visibly than a skill; the
  workflow category is the target.
- **Most Viral:** secondary -- reach is a factor; the post is worth doing well, not
  betting the entry on.

## The winning plan (48 hours)

**P0 -- without these we cannot win**

1. Run one real task on a 1M+ token repo with Savant inside OpenCode. Record it.
2. Score one task with a sealed answer key. Put the number in the README even if it is bad.
3. Post on X with repo link, demo, `@subquadratic`, `#BuiltWithSavant #contest`.
4. Submit the form.

**P1 -- the edge**

5. Lead the demo with the issue: 1.8% of a real repo reaches retrieval.
6. Show the OpenCode session: `/resident-map`, `/resident-verify`, `/resident-checkpoint`.
7. Thread, not a single post.
8. Tag OpenCode as well as Subquadratic in the thread (no paid promotion).

**P2 -- polish**

9. Re-render the video with the public repo URL.
10. A second entry (Document Intelligence) only if the first is fully submitted.

## How we lose

- No recorded session -- the demo is an animation, and a judge cannot watch the workflow being used.
- One scored run is not a baseline comparison; the split table is still pending.
- The post is a feature list without a hook.
- We ship after Friday 11:59 p.m. PT.
