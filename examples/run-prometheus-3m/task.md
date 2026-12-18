# Mission

In the repository at this commit, trace the lifecycle of one scraped sample: from the
scrape loop that fetches it, through the ingestion path that validates and appends it, to
the storage interface that accepts it. (The tsdb implementation is out of scope.)

1. Name every hop in order and cite it as path:line.
2. List every place a metric name, label value or timestamp is trusted without validation.
3. Enumerate every reason a sample can be dropped, rejected or delayed, and where.
4. Name every limit or timeout that is configured separately from the scrape loop.

# Evidence rules

- One citation per line: `path:line` or `path:start-end`.
- Next to each citation, give a verbatim quote from that file (at least 16 characters,
  in backticks). The quote must appear within 15 lines of the cited line.
- Do not put file names inside quotes; a line must contain exactly one path:line.
- Negative answers ("no other place") must name where you looked.
- Mark inferences as inferences. Say "not found" when you did not find something.
