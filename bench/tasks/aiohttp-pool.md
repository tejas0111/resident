# Mission

In the repository at this commit, trace one client connection's life through aiohttp's
connector pool: from the request that acquires it, through keep-alive reuse, to the place
it is released, closed or discarded.

1. Name every hop, in order, and cite it as `path:line`.
2. Name every condition that makes a pooled connection unusable (closed, expired, SSL
   mismatch, protocol error), and where that condition is checked.
3. Name every piece of per-connection state that is trusted again on the next request
   without re-validation, and say why that trust is or is not safe.
4. Say what happens to a connection that was put back in the pool while its response body
   was still being read.

# Evidence rules

- One citation per line: `path:line` or `path:start-end`.
- Next to each citation, give a verbatim quote from that file (at least 16 characters,
  in backticks). The quote must appear within 15 lines of the cited line.
- Do not put file names inside quotes; a line must contain exactly one path:line.
- Negative answers ("no other place") must name where you looked.
- Mark inferences as inferences. Say "not found" when you did not find something.
