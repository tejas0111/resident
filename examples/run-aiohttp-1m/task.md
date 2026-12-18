# Mission

In the repository at this commit, trace the complete lifecycle of a client-side request
timeout: from the public API a user calls, through the session and connector, down to
where the socket read is bounded.

1. Name every hop, in order, and cite it as path:line.
2. List every place a timeout value is accepted or applied without validation.
3. List every server-side timeout that is configured separately from the client one.
4. If one request hangs while reading the response body, name which timeout governs and
   where it is enforced.

# Evidence rules

- One citation per line: `path:line` or `path:start-end`.
- Next to each citation, give a verbatim quote from that file (at least 16 characters,
  in backticks). The quote must appear within 15 lines of the cited line.
- Do not put file names inside quotes; a line must contain exactly one path:line.
- Negative answers ("no other place") must name where you looked.
- Mark inferences as inferences. Say "not found" when you did not find something.
