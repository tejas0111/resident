---
description: Write and validate a resume checkpoint for the current run
---

Use the `resident` skill.

1. Fill `CHECKPOINT.md` from `assets/checkpoint-template.md`: Mission, Occupancy,
   Resident set, Decisions (with why), Invariants (with evidence), Evidence, Open, Next.
2. Occupancy must be a real number:
   `python3 <skill-dir>/scripts/resident.py zone --tokens <used> --window <window>`.
3. Validate: `python3 <skill-dir>/scripts/resident.py check CHECKPOINT.md`.
4. Keep truth, compress evidence, evict noise. Never drop user corrections.
5. Print the single next action at the end.
