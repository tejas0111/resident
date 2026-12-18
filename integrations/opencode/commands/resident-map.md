---
description: Load a whole repo and write REPO_MAP.md (modules, invariants, hotspots)
---

Use the `resident` skill.

Target: $ARGUMENTS

1. Size it: `python3 <skill-dir>/scripts/resident.py manifest $ARGUMENTS --window 4000000`.
   If it does not fit, say so and switch to selective mode instead of pretending.
2. Read the working set in dependency order: manifests, entry points, schemas, the
   modules the task names, their callers one hop out, tests.
3. Write `REPO_MAP.md` from `assets/repo-map-template.md`: modules, entry points, data
   flow, numbered invariants (each with `path:line` evidence), risk hotspots, and the
   archive index if selective.
4. Do not edit code in this step. Do not summarize source files away.
5. End with the three highest-risk areas and why.
