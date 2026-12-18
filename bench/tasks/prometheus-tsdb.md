# Mission

In the repository at this commit, trace a sample from scrape append to durable storage in
Prometheus, then trace what happens to it on a crash and on restart.

1. Name every hop from the scrape appender to the WAL write, in order, and cite it as
   `path:line`.
2. Explain head compaction and checkpointing: what a checkpoint contains, when it is
   written, and which WAL segments it makes replayable.
3. On restart, which samples are replayed, which are dropped, and where can the same
   sample be appended twice?
4. Name every place an error on this path is swallowed, retried or turned into a metric,
   and say what that means for durability.

# Evidence rules

- One citation per line: `path:line` or `path:start-end`.
- Next to each citation, give a verbatim quote from that file (at least 16 characters,
  in backticks). The quote must appear within 15 lines of the cited line.
- Do not put file names inside quotes; a line must contain exactly one path:line.
- Negative answers ("no other place") must name where you looked.
- Mark inferences as inferences. Say "not found" when you did not find something.
