# OpenCode integration

Resident is a portable skill, but OpenCode is where it was built -- and OpenCode is
Subquadratic's official partner surface for Savant. This directory turns the repo into a
native OpenCode workflow: one skill plus four slash commands.

Format follows the OpenCode docs: skills live at `.opencode/skills/<id>/SKILL.md`,
commands at `.opencode/commands/<name>.md`.

## Install

From the repo root:

```bash
mkdir -p .opencode/skills/resident .opencode/commands
cp SKILL.md .opencode/skills/resident/
cp -r references assets scripts .opencode/skills/resident/
cp integrations/opencode/commands/*.md .opencode/commands/
```

OpenCode discovers both automatically -- no config needed. To register the skill from a
shared location instead, add it to `opencode.jsonc`:

```jsonc
{
  "$schema": "https://opencode.ai/config.json",
  "skills": ["./path/to/resident"]
}
```

## Use

| Command | What it does |
| --- | --- |
| `/resident-map /path/to/repo` | Sizes the repo, loads it, writes `REPO_MAP.md` with numbered invariants |
| `/resident-checkpoint` | Writes and validates `CHECKPOINT.md` (resume contract) |
| `/resident-verify src/auth` | Verifies a change against the whole repo and the invariants |
| `/resident-bench` | Runs the sealed-key scenario matrix and regenerates the charts |

Typical session:

```text
/resident-map ~/work/api
/resident-verify src/api/middleware.py
/resident-checkpoint
```

The commands load the skill, which loads `references/` on demand. Keep the model on SubQ
Savant so the whole working set fits: `model` can be set in each command's frontmatter or
in `opencode.jsonc`.

## Why this matters for the entry

- It runs in the same harness the judges use, with the model the competition is about.
- The workflow is installable in two commands, not a bespoke app.
- `resident-verify` runs with `subagent: true`: verification happens in a background
  child session and returns its verdict to the parent.
