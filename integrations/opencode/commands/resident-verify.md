---
description: Verify a change against the whole repo and its invariants
subagent: true
---

Use the `resident` skill.

Change under review: $ARGUMENTS

1. Re-read every touched file in full, plus its callers one hop out. Never verify from
   the diff alone.
2. For each invariant in `REPO_MAP.md`, check it against the source and report
   PASS / FAIL / UNVERIFIED with `path:line` evidence.
3. Run the narrowest test that can fail. Report the command and its exit code.
4. If a finding is only a quote match, say so; do not call it verified.
5. Output: verdict per invariant, new risks, and the one next action.
