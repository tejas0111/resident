# Session runbook: record "someone actually using it"

Judge Saul Ramirez asks entrants to show someone actually using the project. This is a
20-minute capture that answers it with a real OpenCode + Savant session. No edits to the
workflow are needed.

## 0. Setup (5 min)

```bash
# a scratch project, not the Resident repo itself
mkdir -p /data/tmp/session-demo && cd /data/tmp/session-demo
git clone https://github.com/aio-libs/aiohttp target && cd target
git checkout cd2f26dd9f9d6faed3095d5ed3220a1ae5d8d92c

python3 /data/tmp/opencode/resident-skill/resident/scripts/resident.py init .
opencode      # model: opencode-go/subq-savant-1.4-free
```

Terminal: dark theme, font >= 16pt, window >= 160x45, no notifications, no API keys on
screen. Hide anything personal.

## 1. The 90-second script

| Time | Do | Say (optional) |
| --- | --- | --- |
| 0:00-0:10 | Show the repo name and commit; run `python3 .opencode/skills/resident/scripts/resident.py manifest . --window 4000000` | "1.3 million tokens. It fits, so we don't split it." |
| 0:10-0:30 | In OpenCode: `/resident-map .` | "The map numbers every invariant with a file and a line." |
| 0:30-0:50 | Ask: "Which timeout governs a hanging response-body read? Cite path:line." Let it answer. | "One cross-file question, answered from the whole repo." |
| 0:50-1:05 | `/resident-checkpoint` then in a shell `python3 .opencode/skills/resident/scripts/resident.py check CHECKPOINT.md --window 4000000` | "A resume contract, not a summary. The validator says so." |
| 1:05-1:15 | Open a NEW session (`/new`), attach only `CHECKPOINT.md`, say "Continue. Do not read the old transcript." | "The transcript is disposable. The state is not." |
| 1:15-1:30 | `/resident-verify aiohttp/client.py` (or the file just discussed) | "Then verify against the whole, not the diff." |

## 2. Capture rules

- One continuous screen recording (OBS/QuickTime/asciinema). Cuts only to shorten dead
  time; never hide a failure.
- Show the command before its output. Keep the repo size visible.
- No drawn terminal, no fake typing.
- If something fails, keep it and say what happened. An honest failure is worth more than
  a polished mock.
- 60-90 seconds is enough. A 3-minute version is fine if it is all real.

## 3. Save the artifacts

```bash
opencode session list -n 5
opencode session export <SESSION_ID> --sanitize > session-1.json
opencode session export <RESUME_SESSION_ID> --sanitize > session-2-resume.json
mkdir -p examples/session-$(date +%F)
cp session-*.json REPO_MAP.md CHECKPOINT.md examples/session-$(date +%F)/
# put the video under examples/session-$(date +%F)/session.mp4 (or link it from the post)
```

Then update `PROOF.md` question 3 from "pending" to the artifact path, and `README.md`'s
proof strip if the session adds a measured number.

## 4. Do not

- Do not record the Resident repo as the target (it looks self-referential).
- Do not label a 781k pack as "4M" or "saturated".
- Do not show compaction UI or a "context full" error.
- Do not paste keys, private repos or customer data.
- Do not claim accuracy gains from the resume; the resume test was flat. The claim is
  "state survives a wipe", and the checkpoint validator is the evidence.
