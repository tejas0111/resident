# Mission

In the repository at this commit, trace how aiohttp decides where one HTTP message ends
and the next begins, on both the client and the server side.

1. Name every hop of the parsing path, in order, and cite it as `path:line`.
2. Name every place `Content-Length`, `Transfer-Encoding` or a chunked body is trusted,
   and the order in which conflicting headers are resolved.
3. Name every path where a malformed or ambiguous message is accepted rather than
   rejected, and say whether that can desynchronize a proxy from the server.
4. Name the limits that bound a hostile message (header count, header size, body size),
   where each is enforced, and which ones are off by default.

# Evidence rules

- One citation per line: `path:line` or `path:start-end`.
- Next to each citation, give a verbatim quote from that file (at least 16 characters,
  in backticks). The quote must appear within 15 lines of the cited line.
- Do not put file names inside quotes; a line must contain exactly one path:line.
- Negative answers ("no other place") must name where you looked.
- Mark inferences as inferences. Say "not found" when you did not find something.
