Work in this repository. The Resident skill is installed at .opencode/skills/resident/.

PHASE 1 ONLY -- map and checkpoint, do not answer the final question:
1. Read .opencode/skills/resident/SKILL.md and assets/checkpoint-template.md.
2. Map the client request-timeout code path: the public API a user calls, through the session and connector, down to where the socket read is bounded. Write REPO_MAP.md with modules, entry points, and numbered invariants INV-1.. each backed by path:line.
3. Write CHECKPOINT.md with: Mission, Occupancy (estimate the working set against 4M), Resident set, Decisions, Invariants, Evidence, Open, Next (exactly one concrete next action), Evictable.
4. Validate it: python3 .opencode/skills/resident/scripts/resident.py check CHECKPOINT.md --window 4000000
5. Stop. Phase 2 will run in a fresh session from the checkpoint only.
