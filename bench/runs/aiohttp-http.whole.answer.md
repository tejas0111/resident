**Direct answer.** aiohttp decides a message boundary in two stages: first a line-oriented header block terminated by an empty line, then a body length chosen from `Content-Length`, the chunked grammar, or (responses only) “until EOF”. On the pure-Python path `Transfer-Encoding` is examined before `Content-Length`, the two together are rejected, and chunked is preferred over a numeric length when the payload parser is built. The server then dequeues one `(message, payload)` pair at a time; the client reads one response at a time. Several ambiguous cases are accepted, and two of them can desynchronize a proxy from aiohttp.

**Citation limitation.** The attached pack contains file text but no line numbers, and I am not allowed to read the repository or run tools. I therefore cite `path` plus a verbatim quote and do **not** invent `path:line` values. Every factual claim below is tied to a quote from the pack.

---

## 1. Parsing path, hop by hop

### Server ingress (request)

1. Bytes arrive and are handed to the HTTP parser:
`aiohttp/web_protocol.py` — `messages, upgraded, tail = self._parser.feed_data(data)`

2. The parser class is selected at import time (C if available, otherwise pure Python):
`aiohttp/http_parser.py` — `from ._http_parser import (  # type: ignore[import-not-found,no-redef]`
`aiohttp/http_parser.py` — `HttpRequestParserPy = HttpRequestParser`

3. The pure-Python driver splits the stream into lines and looks for CRLF:
`aiohttp/http_parser.py` — `while start_pos < data_len or self._payload_has_more_data:`
`aiohttp/http_parser.py` — `pos = data.find(SEP, start_pos)`

4. The request line is bounded separately from the header lines:
`aiohttp/http_parser.py` — `max_line_length = self.max_field_size`

5. The request line is parsed:
`aiohttp/http_parser.py` — `method, path, version = line.split(" ", maxsplit=2)`
`aiohttp/http_parser.py` — `if not TOKENRE.fullmatch(method):`
`aiohttp/http_parser.py` — `if _TARGET_FORBIDDEN_CTL_RE.search(path):`
`aiohttp/http_parser.py` — `match = VERSRE.fullmatch(version)`

6. The request target is interpreted in origin, asterisk, authority (CONNECT) or absolute form:
`aiohttp/http_parser.py` — `elif path.startswith("/"):`

7. Headers go through the shared header parser:
`aiohttp/http_parser.py` — `) = self.parse_headers(lines[1:])`
`aiohttp/http_parser.py` — `headers, raw_headers = self._headers_parser.parse_headers(lines)`

8. HTTP/1.1 requires a `Host` header (presence, not syntax):
`aiohttp/http_parser.py` — `if version_o == HttpVersion11 and hdrs.HOST not in headers:`

9. Transfer framing headers are interpreted:
`aiohttp/http_parser.py` — `te = headers.get(hdrs.TRANSFER_ENCODING)`

10. A payload parser is created only if a body is expected:
`aiohttp/http_parser.py` — `(length is not None and length > 0) or msg.chunked`
`aiohttp/http_parser.py` — `payload_parser = HttpPayloadParser(`

11. The payload parser chooses chunked, fixed length, or until-EOF:
`aiohttp/http_parser.py` — `elif chunked:`
`aiohttp/http_parser.py` — `elif length is not None:`

12. Chunked bodies are parsed here, including chunk size, extensions and trailers:
`aiohttp/http_parser.py` — `if not re.fullmatch(HEXDIGITS, size_b):`
`aiohttp/http_parser.py` — `self._trailer_lines.append(line)`

13. Body bytes are fed to a `StreamReader`, which applies flow control:
`aiohttp/streams.py` — `if self._size > self._high_water:`

14. The request handler takes exactly one message from the queue:
`aiohttp/web_protocol.py` — `message, payload = self._messages.popleft()`

15. A request object is built and the application handler runs:
`aiohttp/web_protocol.py` — `request = self._request_factory(`

16. The handler reads the body through the same stream:
`aiohttp/web_request.py` — `chunk = await self._payload.readany()`

### Server ingress (C/llhttp wrapper)

The C path uses the same public class name but llhttp drives the state machine:

`aiohttp/_http_parser.pyx` — `self._csettings.on_headers_complete = cb_on_headers_complete`
`aiohttp/_http_parser.pyx` — `chunked = self._cparser.flags & cparser.F_CHUNKED`
`aiohttp/_http_parser.pyx` — `ULLONG_MAX > self._cparser.content_length > 0 or chunked or`
`aiohttp/_http_parser.pyx` — `pyparser._on_message_complete()`
`aiohttp/_http_parser.pyx` — `if self._cparser.flags & cparser.F_CHUNKED:`
`aiohttp/_http_parser.pyx` — `received = self._content_length_expected - self._cparser.content_length`

### Client ingress (response)

1. Socket data goes to the response parser:
`aiohttp/client_proto.py` — `self._parser = HttpResponseParser(`
`aiohttp/client_proto.py` — `messages, upgraded, tail = self._parser.feed_data(data)`

2. Parsed messages and their payloads are queued:
`aiohttp/client_proto.py` — `self.feed_data((message, payload))`

3. `ClientResponse.start()` reads one message and skips interim 1xx responses except 101:
`aiohttp/client_reqrep.py` — `message, payload = await protocol.read()  # type: ignore[union-attr]`
`aiohttp/client_reqrep.py` — `if message.code < 100 or message.code > 199 or message.code == 101:`

### Egress (client request writer)

`aiohttp/client_reqrep.py` — `await writer.write_headers(status_line, self.headers)`
`aiohttp/http_writer.py` — `buf = _serialize_headers(status_line, headers)`
`aiohttp/http_writer.py` — `self._write_chunked_payload(chunk)`

### Egress (server response writer)

`aiohttp/web_response.py` — `await writer.write_headers(status_line, self._headers)`
`aiohttp/web_response.py` — `await self._body.write(self._payload_writer)`

---

## 2. Where `Content-Length`, `Transfer-Encoding` and chunked bodies are trusted

### Pure-Python request parser

- `Transfer-Encoding` is read first and must end in `chunked`:
`aiohttp/http_parser.py` — `te = headers.get(hdrs.TRANSFER_ENCODING)`
`aiohttp/http_parser.py` — `raise BadHttpMessage("Request has invalid `Transfer-Encoding`")`

- Duplicate `chunked` is rejected on requests:
`aiohttp/http_parser.py` — ``raise BadHttpMessage("Request has duplicate `chunked` Transfer-Encoding")``

- `Content-Length` plus any `Transfer-Encoding` is rejected:
`aiohttp/http_parser.py` — `"Transfer-Encoding can't be present with Content-Length",`

- `Content-Length` must be ASCII decimal digits; duplicates are joined by the headers proxy and then fail this check:
`aiohttp/http_parser.py` — `length_hdr = msg.headers.get(CONTENT_LENGTH)`
`aiohttp/http_parser.py` — `if not DIGITS.fullmatch(length_hdr):`
`aiohttp/http_parser.py` — `raise InvalidHeader(CONTENT_LENGTH)`

- Chunked wins over a numeric length when constructing the payload parser:
`aiohttp/http_parser.py` — `elif chunked:`
`aiohttp/http_parser.py` — `elif length is not None:`

- Chunk size is trusted as a Python integer, with no upper bound:
`aiohttp/http_parser.py` — `size = int(bytes(size_b), 16)`
`aiohttp/http_parser.py` — `self._chunk_size = size`

- Trailers are parsed with the header parser and then discarded:
`aiohttp/http_parser.py` — `trailers, raw_trailers = self._headers_parser.parse_headers(`
`aiohttp/http_parser.py` — `self.payload.feed_eof()`

### Pure-Python response parser

Responses are deliberately laxer:

`aiohttp/http_parser.py` — `lax = not DEBUG`
`aiohttp/http_parser.py` — `SEP = b"\r\n" if DEBUG else b"\n"`

- Only the **last** comma-separated transfer coding is checked:
`aiohttp/http_parser.py` — `return te.rsplit(",", maxsplit=1)[-1].strip(" \t").lower() == "chunked"`

- A response with any `Transfer-Encoding` is treated as reusable, even when the final coding is not chunked:
`aiohttp/http_parser.py` — `elif hdrs.CONTENT_LENGTH in headers or hdrs.TRANSFER_ENCODING in headers:`

- `Content-Length` plus `Transfer-Encoding` is still rejected:
`aiohttp/http_parser.py` — `"Transfer-Encoding can't be present with Content-Length",`

- Duplicate singleton headers are accepted in lax mode:
`aiohttp/http_parser.py` — `if not self._lax and name in headers and name.lower() in SINGLETON_HEADERS:`

### C/llhttp wrapper

- llhttp decides the framing; aiohttp trusts its `content_length` and chunked flag:
`aiohttp/_http_parser.pyx` — `chunked = self._cparser.flags & cparser.F_CHUNKED`
`aiohttp/_http_parser.pyx` — `self._content_length_expected = self._cparser.content_length`

- Duplicate singleton rejection is aiohttp’s own strict-mode check:
`aiohttp/_http_parser.pyx` — `if not self._lax and name in SINGLETON_HEADERS:`

- Lenient llhttp flags are enabled only for the response parser and only outside debug mode:
`aiohttp/_http_parser.pyx` — `cparser.llhttp_set_lenient_headers(self._cparser, 1)`
`aiohttp/_http_parser.pyx` — `cparser.llhttp_set_lenient_optional_cr_before_lf(self._cparser, 1)`
`aiohttp/_http_parser.pyx` — `cparser.llhttp_set_lenient_spaces_after_chunk_size(self._cparser, 1)`

### Client request writer

- A known body size becomes `Content-Length`; an unknown size turns on chunked:
`aiohttp/client_reqrep.py` — `if (size := body.size) is not None:`
`aiohttp/client_reqrep.py` — `self.headers[hdrs.CONTENT_LENGTH] = str(size)`
`aiohttp/client_reqrep.py` — `self.chunked = True`

- Explicit chunking conflicts with `Content-Length` and with an existing chunked `Transfer-Encoding`:
`aiohttp/client_reqrep.py` — `te = self.headers.get(hdrs.TRANSFER_ENCODING, "").lower()`
`aiohttp/client_reqrep.py` — `if "chunked" in te:`
`aiohttp/client_reqrep.py` — `if hdrs.CONTENT_LENGTH in self.headers:`

- Compression forces chunked:
`aiohttp/client_reqrep.py` — `self.chunked = True  # enable chunked, no need to deal with length`

- The writer is switched to chunked whenever the flag is **not** `None`:
`aiohttp/client_reqrep.py` — `if self.chunked is not None:`
`aiohttp/client_reqrep.py` — `writer.enable_chunking()`

- The declared length is read back from the header and given to the payload writer:
`aiohttp/client_reqrep.py` — `if not _DIGITS_RE.fullmatch(content_length_hdr):`
`aiohttp/client_reqrep.py` — `await self._body.write_with_length(writer, content_length)`

### Server response writer

- Explicit chunked:
`aiohttp/web_response.py` — `if self._chunked:`
`aiohttp/web_response.py` — `headers[hdrs.TRANSFER_ENCODING] = "chunked"`

- Fixed length:
`aiohttp/web_response.py` — `writer.length = self.content_length`

- Empty-body statuses strip `Content-Length` and `Transfer-Encoding`:
`aiohttp/web_response.py` — `if hdrs.TRANSFER_ENCODING in headers:`
`aiohttp/web_response.py` — `del headers[hdrs.TRANSFER_ENCODING]`

- The writer trusts `length` and `chunked`:
`aiohttp/http_writer.py` — `if self.length is not None:`
`aiohttp/http_writer.py` — `self.length = self.length - chunk_len`
`aiohttp/http_writer.py` — `chunk_len_pre = f"{len(chunk):x}\r\n".encode("ascii")`

### Resolution order (summary)

1. **Requests, pure Python:** duplicate singleton check → `Transfer-Encoding` validation (must be final `chunked`, no duplicate `chunked`) → `Content-Length`/`Transfer-Encoding` coexistence rejected → `Content-Length` must be ASCII digits → payload parser prefers chunked over length.
2. **Responses, pure Python:** duplicate singleton check is skipped in lax mode → only the last transfer coding is examined → `Content-Length`/`Transfer-Encoding` coexistence rejected → `Content-Length` digits validated → payload parser prefers chunked over length, otherwise a response with neither is until-EOF.
3. **C parser:** llhttp resolves the framing first; aiohttp then trusts `content_length` and `F_CHUNKED`. The exact llhttp precedence is not verifiable from this pack because the vendored C sources are absent.
4. **Outbound:** automatic logic tries to make `Content-Length` and chunked mutually exclusive, but manual header mutation bypasses that.

---

## 3. Malformed or ambiguous messages accepted rather than rejected

### A. Client: `chunked=False` still enables chunk framing while a `Content-Length` is sent

This is the most serious one. `chunked=False` is not `None`, so the writer enables chunking:

`aiohttp/client_reqrep.py` — `if self.chunked is not None:`

At the same time a known-size body gets a `Content-Length` header:

`aiohttp/client_reqrep.py` — `if not self.chunked and hdrs.CONTENT_LENGTH not in self.headers:`

The wire therefore contains `Content-Length: N` followed by `<hex>\r\n<data>\r\n0\r\n\r\n`:

`aiohttp/http_writer.py` — `self._write_chunked_payload(chunk)`

**Proxy desynchronization: yes.** A proxy reading `Content-Length: N` consumes the chunk-size line and part of the data as the body; the remainder, including attacker-controlled data, is parsed as a new request. This is a classic request-smuggling shape. I found no test passing `chunked=False` in the included test files (searched the client request and functional tests).

### B. Server: `Content-Length` is trusted even when the body is shorter

The writer reduces the declared length as it writes:

`aiohttp/http_writer.py` — `self.length = self.length - chunk_len`

but `write_eof()` never checks that the remaining length reached zero. If a handler supplies a `Content-Length` larger than the bytes written (manual header, or a payload whose `size` lies), aiohttp completes the response and may keep the connection alive:

`aiohttp/web_protocol.py` — `self._keepalive = bool(resp.keep_alive)`

**Proxy desynchronization: yes (inference).** A proxy waits for the missing bytes and then consumes the beginning of the next response as the previous body.

### C. Client response: non-chunked `Transfer-Encoding` is accepted and marked reusable

The parser only checks the last coding:

`aiohttp/http_parser.py` — `return te.rsplit(",", maxsplit=1)[-1].strip(" \t").lower() == "chunked"`

Yet the presence of `Transfer-Encoding` alone suppresses `should_close`:

`aiohttp/http_parser.py` — `elif hdrs.CONTENT_LENGTH in headers or hdrs.TRANSFER_ENCODING in headers:`

The payload is then read until EOF. With `Transfer-Encoding: gzip`, or `chunked, gzip`, aiohttp treats the body as until-EOF while a proxy may treat the first `chunked` token as chunked framing.

**Proxy desynchronization: possible (inference).** At minimum this can hang a keep-alive connection; at worst the client and an intermediary disagree on where the response ends.

### D. Client response: duplicate `chunked` is not rejected

The request parser explicitly rejects it:

``aiohttp/http_parser.py — raise BadHttpMessage("Request has duplicate `chunked` Transfer-Encoding")``

The response path has no equivalent check; it only examines the last token. Whether llhttp rejects it in the C build is not verifiable here (vendored sources absent).

**Proxy desynchronization: possible (inference).** Two chunked layers are ambiguous if one side strips one layer.

### E. Client response: lax parsing accepts bare LF, obsolete folding and most control bytes

`aiohttp/http_parser.py` — `lax = not DEBUG`
`aiohttp/http_parser.py` — `continuation = self._lax and line and line[0] in (32, 9)`
`aiohttp/http_parser.py` — `if "\n" in value or "\r" in value or "\x00" in value:`

In debug mode the same parser is strict. In production, obs-fold can splice a continuation into `Transfer-Encoding` (for example `Transfer-Encoding: gzip,` + folded `chunked`).

**Proxy desynchronization: possible (inference)** when an intermediary rejects or interprets the folded header differently.

### F. Version and method confusion, especially between the two parser backends

The version regex accepts any single digits:

`aiohttp/http_parser.py` — `VERSRE: Final[Pattern[str]] = re.compile(r"HTTP/(\d)\.(\d)", re.ASCII)`

The pure-Python parser uppercases any token method:

`aiohttp/http_parser.py` — `method = method.upper()`

The C parser does not accept lowercase methods, per the test comment:

`tests/test_http_parser.py` — `llhttp rejects lowercase upstream, so this only applies to the Python parser.`

The test for an unusual version is explicitly xfailed for the C parser:

`tests/test_http_parser.py` — `reason="Regression test for Py parser. May match C behaviour later.",`

And an unknown method is rejected by the C parser in a test:

`tests/test_http_parser.py` — `payload = b"GET1 /test HTTP/1.1\r\n\r\n"`

**Proxy desynchronization: possible (inference).** A deployment switching between the C and pure-Python builds can disagree with an intermediary on method/version handling, which is the same class of parser differential that produced earlier aiohttp smuggling CVEs. `HTTP/0.9` and `HTTP/2.0` are also accepted by the pure-Python regex, and the server echoes the request’s version in the status line (`aiohttp/web_response.py` builds `HTTP/{version[0]}.{version[1]}`).

### G. `205 Reset Content` is not treated as bodyless

The empty-body set is:

`aiohttp/helpers.py` — `EMPTY_BODY_STATUS_CODES = frozenset((204, 304, *range(100, 200)))`

205 is absent. On the server a 205 with a body therefore keeps its `Content-Length` and sends a body. On the client a 205 without `Content-Length` falls into the until-EOF `else`:

`aiohttp/http_parser.py` — `elif 100 <= status_i < 200 or status_i in {204, 304}:`

**Proxy desynchronization: yes (inference).** RFC 9110 says a 205 response cannot contain content; an intermediary that enforces that will treat the body as the next response.

### H. `101` without a recognized Upgrade is treated as an ordinary reusable response

The response parser only defers to an upgrade when llhttp/Py saw an upgrade:

`aiohttp/_http_parser.pyx` — `if upgrade and self._cparser.status_code == 101:`

The client records only that flag:

`aiohttp/client_reqrep.py` — `self._upgraded = message.upgrade`

For 1xx the parser sets `should_close` false (`aiohttp/http_parser.py` checks `elif 100 <= status_i < 200 or status_i in {204, 304}:`). A 101 without `Upgrade` can therefore be released to the pool.

**Proxy desynchronization: possible (inference).** The peer may consider the connection switched while aiohttp reuses it for HTTP.

### I. CONNECT with a body differs between the two parsers

The pure-Python path upgrades only when no length/chunked body was selected:

`aiohttp/http_parser.py` — `elif method == METH_CONNECT:`

The C wrapper marks a pending upgrade for CONNECT at headers-complete:

`aiohttp/_http_parser.pyx` — `if self._cparser.method == cparser.HTTP_CONNECT:`
`aiohttp/_http_parser.pyx` — `self._pending_upgrade = True`

**Proxy desynchronization: possible (inference)** because one backend reads a CONNECT body as body and then continues HTTP, while the other switches to tunnel mode after the body.

### J. Upgrade token sets differ between backends

Pure Python accepts `tcp` and `websocket`:

`aiohttp/http_parser.py` — `return u.isascii() and u.lower() in {"tcp", "websocket"}`

The C wrapper only accepts WebSocket:

`aiohttp/_http_parser.pyx` — `cdef frozenset ALLOWED_UPGRADES = frozenset({"websocket"})`

**Proxy desynchronization: possible (inference)** if the pure-Python build switches protocols on `Upgrade: tcp` where an intermediary does not.

### K. Truncated header blocks can be parsed at EOF

Pure Python:

`aiohttp/http_parser.py` — `with suppress(Exception):`
`aiohttp/http_parser.py` — `return self.parse_message(self._lines)`

C wrapper:

`aiohttp/_http_parser.pyx` — `elif self._started:`
`aiohttp/_http_parser.pyx` — `self._on_headers_complete()`

The client turns that into a disconnect error:

`aiohttp/client_proto.py` — `uncompleted = self._parser.feed_eof()`

The server does not call parser `feed_eof()` on connection loss, so the server behavior differs. For direct parser users, a truncated header block can be returned as a message.

### L. Server `connection_lost()` can raise before cancelling the current request

`aiohttp/web_protocol.py` — `self._payload_parser.feed_eof()`

`HttpPayloadParser.feed_eof()` raises `ContentLengthError` for an incomplete fixed-length body and `TransferEncodingError` for an incomplete chunked body. In `connection_lost()` this call is unguarded, and the request cancellation happens later:

`aiohttp/web_protocol.py` — `self._current_request._cancel(exc)`

**Inference:** a client that disconnects mid-body can leave the handler waiting and produce an exception from `connection_lost()` itself. This is a liveness/resource issue rather than a proxy desync.

### M. WebSocket upgrade with an unread or incomplete request body

`RequestHandler.set_parser()` installs the WebSocket reader:

`aiohttp/web_protocol.py` — `self._payload_parser = parser`

After that, incoming bytes go to it:

`aiohttp/web_protocol.py` — `eof, tail = self._payload_parser.feed_data(data)`

The HTTP parser was still expecting the request body when it paused on `_pending_upgrade`. **Inference:** if a handler calls `ws.prepare()` before the HTTP body has been fully read, the remainder of that body is fed to the WebSocket frame parser. A crafted body can therefore be delivered as WebSocket frames. The included functional test only covers a body that arrived completely in one write.

### N. Outbound header names are checked for control characters, not token grammar

`aiohttp/http_writer.py` — `_FORBIDDEN_HEADER_CHARS_RE = re.compile(r"[\x00-\x08\x0a-\x1f\x7f]")`

I found no token/colon/whitespace validation of header names in `_safe_header` or in the C writer. **Inference:** a header name beginning with a space or tab can be folded into the previous header by an intermediary that still accepts obs-fold, which can change how framing headers are seen.

### O. Host header and request-target disagreement

`aiohttp/web_request.py` — `host = self._message.headers.get(hdrs.HOST)`
`aiohttp/web_request.py` — `if host is not None: return host`

An empty `Host:` is accepted for HTTP/1.1 because only presence is checked by the parser. For an absolute-form target, the target authority overrides the header:

`aiohttp/web_request.py` — `self._cache["host"] = url.host_port_subcomponent`

**Proxy desynchronization: possible (inference)** for host-based authorization: a proxy may route or authorize on `Host`, while aiohttp’s `add_domain()` matches the absolute target.

### P. `#` in an origin-form target is treated as a fragment

`aiohttp/http_parser.py` — `path_part, _hash_separator, url_fragment = path.partition("#")`

A fragment is not valid in an HTTP request-target. A proxy that forwards `#` as part of the path and aiohttp that routes without it can disagree on the resource.

---

## 4. Limits that bound a hostile message

| Bound | Default | Enforced at | Off by default? |
| --- | --- | --- | --- |
| Request/status line | 8190 | `aiohttp/http_parser.py` — `max_line_size: int = 8190,` | No |
| Header name + value | 8190 | `aiohttp/http_parser.py` — `max_field_size: int = 8190,` | No |
| Header + trailer count | 128 | `aiohttp/http_parser.py` — `max_headers: int = 128,` | No |
| Server protocol defaults | 8190 / 8190 / 128 | `aiohttp/web_protocol.py` — `max_headers: int = 128,` | No |
| Read buffer / flow control | 256 KiB | `aiohttp/helpers.py` — `DEFAULT_CHUNK_SIZE = 2**18  # 256 KiB` | No (but it is not a message cap) |
| Server request body | 1 MiB | `aiohttp/web_app.py` — `client_max_size: int = 1024**2,` | No, but `0` disables it: `aiohttp/web_request.py` — `if self._client_max_size:` |
| Server body enforcement | — | `aiohttp/web_request.py` — `if body_size > self._client_max_size:` | Only `Request.read()`/`.post()`; direct `request.content` reads bypass it |
| Client response body | none | `aiohttp/streams.py` — `if self._size > self._high_water:` is flow control only | Yes: no total body cap |
| Multipart boundary | 70 chars | `aiohttp/multipart.py` — `if len(boundary) > 70:` | No |
| Multipart form fields | 1000 | `aiohttp/web_app.py` — `client_max_fields: int = 1000,` | `0` disables |
| Content-Encoding chain | 2 codings | `aiohttp/http_parser.py` — `MAX_CONTENT_CODINGS: Final[int] = 2` | No |
| Unpaid chained-coding input | 256 KiB | `aiohttp/http_parser.py` — `MAX_UNPAID_CODING_INPUT: Final[int] = 2**18` | No |
| Concatenated-member credit | 32 KiB / 1024 members | `aiohttp/compression_utils.py` — `MAX_MEMBER_CREDIT = MAX_DECOMPRESS_MEMBERS * MEMBER_COST` | No |
| Chunk size | no cap | `aiohttp/http_parser.py` — `size = int(bytes(size_b), 16)` | Yes: no maximum chunk-size constant exists in `HttpPayloadParser` |
| WebSocket message | 4 MiB | `aiohttp/web_ws.py` — `max_msg_size: int = 4 * 1024 * 1024,` | `0` disables |
| WebSocket queue | 2 × read buffer | `aiohttp/_websocket/reader_py.py` — `self._limit = limit * 2` | No |
| Pipelined HTTP messages, server | 32 | `aiohttp/web_protocol.py` — `MAX_MSG_QUEUE_SIZE = 32` | No |
| Pipelined HTTP messages, client | 0 (unbounded) | `aiohttp/http_parser.py` — `max_msg_queue_size: int = 0,` | Yes on the client, though `should_close` reacts to buffered data |
| Connections | 100 total; no per-host cap | `aiohttp/connector.py` — `limit: int = 100,` | Per-host limit is 0 by default: `aiohttp/connector.py` — `limit_per_host: int = 0,` |
| Client total timeout | 300 s | `aiohttp/client_reqrep.py` — `total: float | None = 5 * 60` | `None` disables; `0` is rejected |

The header, line, field and count limits are **on** by default. The notable things that are **off or absent** by default are: a total cap on client response bodies, a chunk-size cap, a server body cap on direct stream reads, a per-host connection cap, and handler cancellation on disconnect.

---

## 5. What I could not read or could not find

- **Line numbers:** the pack has file text without numbering, so exact `path:line` citations could not be produced without guessing.
- **Vendored llhttp C sources:** only `vendor/README.rst` and `aiohttp/_cparser.pxd` are in the pack. I could not verify llhttp’s exact `Content-Length`/`Transfer-Encoding` precedence, duplicate handling, method table, or chunk parsing. Everything said about the C backend is limited to what the aiohttp wrapper exposes.
- **Generated files:** `aiohttp/_headers.pxi`, `aiohttp/_http_parser.c` and the other generated `.c` files are not in the pack.
- **No test for `chunked=False`:** I searched the included client request and functional tests and found none.
- **No response-side duplicate-`chunked` test:** the included parser tests cover the request-side rejection; I found no response equivalent.
- **No line-numbered or vendor source in the pack:** this is why some claims about llhttp are marked unverified rather than stated as fact.

---

## 6. Minimal patch plan

1. **Client writer:** replace `if self.chunked is not None:` with `if self.chunked:` in `_create_writer`, and raise if `Content-Length` is present when chunking is enabled. Add a regression test with a known-size body and `chunked=False`.
2. **Server writer:** in `StreamWriter.write_eof`, raise if `self.length` is not `None` and non-zero after the body is written; in `write()`, do not silently clip a caller’s bytes to `Content-Length` without at least a debug error.
3. **Response framing:** in the response parser, treat a `Transfer-Encoding` whose final coding is not `chunked` as until-EOF with `should_close=True`, and reject duplicate `chunked` as the request parser does.
4. **Empty-body statuses:** add `205` to the empty-body set used by both the server and client.
5. **Server connection loss:** wrap `self._payload_parser.feed_eof()` in `connection_lost()` in `try/except`, deliver the exception to the payload, and always reach `self._current_request._cancel(exc)`.
6. **WebSocket upgrade:** before `set_parser()`, require the HTTP request payload to be at EOF, or keep feeding the HTTP payload parser until it is.
7. **Outbound header names:** validate names against the HTTP token grammar, not only the forbidden control-character set.
8. **Parser parity:** align the pure-Python and C backends on `Upgrade` tokens, CONNECT-with-body handling, method case and version acceptance, or document the differences as intentional and test both backends explicitly.