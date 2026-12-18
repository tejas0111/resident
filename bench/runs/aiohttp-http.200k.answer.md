# Answer

**Short version.** aiohttp does not decide HTTP/1 message boundaries itself. In the C build it hands the byte stream to vendored `llhttp` and consumes llhttp’s framing outputs (`content_length`, the `F_CHUNKED` flag, `upgrade`, `should_keep_alive`); in the pure-Python build the equivalent state machine lives in `aiohttp/http_parser.py`. The request-side parser is strict (singleton headers rejected, `Host` required for HTTP/1.1, no lenient llhttp flags); the response-side parser runs llhttp in lenient mode unless `DEBUG` is on. The declared limits in the attached source are `max_line_size=8190`, `max_field_size=8190`, `max_headers=128`, `max_msg_queue_size=0` (off by default in the parser), plus `client_max_size` (server body, default 1 MiB), `read_bufsize` (default 256 KiB per the threat model), and WebSocket `max_msg_size` (default 4 MiB).

**Citation limitation:** The attached artifact is plain text without line numbers, and this request forbids using tools, so I cannot verify `path:line` positions. I will not invent them. Below, citations give the file and the enclosing function/section with a verbatim quote; where a file is short enough that a line is unambiguous (single-line `CHANGES/` fragments), I give the exact `path:line`.

---

## 1. The parsing path, hop by hop

### 1.1 Server request path

1. **Socket → protocol.** Bytes arrive at the asyncio protocol and are fed to the HTTP parser before any application logic runs.
   - `THREAT_MODEL.md` §5.1 (line unavailable) — `The parser is invoked on every byte that arrives from a socket, before any authentication.`
   - `THREAT_MODEL.md` §5.1 (line unavailable) — `**Everything fed into `feed_data` is attacker-controlled** on the server side`
   - The server protocol itself is `web_protocol.RequestHandler` (`THREAT_MODEL.md` §5.1 names it), but `aiohttp/web_protocol.py` is **not in the working set**; its `data_received` hop is therefore an inference from the threat-model data-flow diagram, not something I could read.

2. **Protocol → parser backend.** There are two backends, never mixed:
   - `THREAT_MODEL.md` §5.1 (line unavailable) — `both request and response parsers come from the same backend`
   - `aiohttp/http.py` (line unavailable) — `from .http_parser import (`
   - Selection rule (paraphrased from the threat model): Cython `_http_parser` when it imports and `AIOHTTP_NO_EXTENSIONS` is unset, otherwise the pure-Python `http_parser.py`. The latter file is **not in the working set**.

3. **Parser entry point (C backend).** `HttpRequestParser.feed_data()` calls llhttp:
   - `aiohttp/_http_parser.pyx` (`HttpParser.feed_data`, line unavailable) — `errno = cparser.llhttp_execute(`

4. **llhttp callbacks, in the order wired in `_init`.** The wiring itself is visible:
   - `aiohttp/_http_parser.pyx` (`HttpParser._init`, line unavailable) — `self._csettings.on_url = cb_on_url`
   - `aiohttp/_http_parser.pyx` (`HttpParser._init`, line unavailable) — `self._csettings.on_headers_complete = cb_on_headers_complete`

   The callback sequence per message is:
   1. **`cb_on_message_begin`** resets per-message state.
      - `aiohttp/_http_parser.pyx` (line unavailable) — `pyparser._started = True`
   2. **`cb_on_url`** accumulates the request target and enforces the line limit.
      - `aiohttp/_http_parser.pyx` (line unavailable) — `if len(pyparser._buf) + length > pyparser._max_line_size:`
      - `aiohttp/_http_parser.pyx` (line unavailable) — `raise LineTooLong(status[:100] + b"...", pyparser._max_line_size)`
   3. **`cb_on_header_field` / `cb_on_header_value`** accumulate the current header and enforce the field limit.
      - `aiohttp/_http_parser.pyx` (line unavailable) — `if size > pyparser._max_field_size:`
      - `aiohttp/_http_parser.pyx` (line unavailable) — `if pyparser._header_name_size + size > pyparser._max_field_size:`
   4. **`_process_header`** finalizes each header (see §2).
      - `aiohttp/_http_parser.pyx` (line unavailable) — `raw_value = self._raw_value.rstrip(b" \t")`
   5. **`cb_on_headers_complete`** calls `_on_status_complete()` (request-target → `yarl.URL`) then `_on_headers_complete()` (framing, Host, upgrade, encoding, payload).
      - `aiohttp/_http_parser.pyx` (line unavailable) — `pyparser._on_status_complete()`
      - `aiohttp/_http_parser.pyx` (line unavailable) — `pyparser._on_headers_complete()`
   6. **`cb_on_body`** pushes body bytes into the payload (a `StreamReader`, or a `DeflateBuffer` wrapping it).
      - `aiohttp/_http_parser.pyx` (line unavailable) — `pyparser._more_data_available = pyparser._payload.feed_data(body)`
   7. **`cb_on_chunk_header` / `cb_on_chunk_complete`** bracket each chunk for the body reader.
      - `aiohttp/_http_parser.pyx` (line unavailable) — `pyparser._on_chunk_header()`
      - `aiohttp/_http_parser.pyx` (line unavailable) — `pyparser._on_chunk_complete()`
   8. **`cb_on_message_complete`** ends the body and accounts for the queued message.
      - `aiohttp/_http_parser.pyx` (line unavailable) — `pyparser._on_message_complete()`
      - `aiohttp/_http_parser.pyx` (line unavailable) — `return cparser.HPE_PAUSED`

5. **Message object → protocol → application.** `_on_headers_complete` builds a `RawRequestMessage` and appends `(msg, payload)`:
   - `aiohttp/_http_parser.pyx` (line unavailable) — `self._messages.append((msg, payload))`
   - `THREAT_MODEL.md` §5.1 (line unavailable) — `Caller --> ReqResp[Request / ClientResponse]`
   - `aiohttp/web_protocol.py`, `aiohttp/web_request.py`, `aiohttp/web_response.py` are **not in the working set**, so the hops after `RawRequestMessage` are only known from the threat model’s diagram, not from source.

6. **Response egress.** The writer serializes the status line and headers:
   - `aiohttp/http.py` (line unavailable) — `from .http_writer import HttpVersion, HttpVersion10, HttpVersion11, StreamWriter`
   - `aiohttp/_http_writer.pyx` (`_serialize_headers`, line unavailable) — `def _serialize_headers(str status_line, headers):`
   - `aiohttp/abc.py` (`AbstractStreamWriter`, line unavailable) — `async def write_headers(self, status_line: str, headers: CIMultiDict[str]) -> None:`

### 1.2 Client response path

1. **Request egress.** `ClientRequest` builds the request and `StreamWriter` writes it (`aiohttp/client_reqrep.py` and `aiohttp/http_writer.py` are **not in the working set**). What is visible is that the writer rejects control characters:
   - `aiohttp/_http_writer.pyx` (line unavailable) — `if (ch < 0x20 and ch != 0x09) or ch == 0x7F:`
   - `aiohttp/_http_writer.pyx` (line unavailable) — `"Forbidden control character detected in headers. "`

2. **Connector → protocol → response parser.** `ClientSession` hands response parameters to the protocol:
   - `aiohttp/client.py` (`ClientSession._connect_and_send_request` module function, line unavailable) — `conn.protocol.set_response_params(**req._response_params)`
   - `aiohttp/client.py` (`ClientSession._request`, line unavailable) — `"max_line_size": max_line_size,`
   - `aiohttp/client.py` (`ClientSession._request`, line unavailable) — `"max_field_size": max_field_size,`
   - `aiohttp/client.py` (`ClientSession._request`, line unavailable) — `"max_headers": max_headers,`

3. **`HttpResponseParser.feed_data()`** → the same `llhttp_execute` call and callback set, in response mode. The mode-specific difference is the lenient configuration:
   - `aiohttp/_http_parser.pyx` (`HttpResponseParser.__init__`, line unavailable) — `if not DEBUG:`
   - `aiohttp/_http_parser.pyx` (line unavailable) — `cparser.llhttp_set_lenient_headers(self._cparser, 1)`
   - `aiohttp/_http_parser.pyx` (line unavailable) — `cparser.llhttp_set_lenient_optional_cr_before_lf(self._cparser, 1)`
   - `aiohttp/_http_parser.pyx` (line unavailable) — `cparser.llhttp_set_lenient_spaces_after_chunk_size(self._cparser, 1)`
   - `aiohttp/_http_parser.pyx` (line unavailable) — `self._lax = True`

4. **`_on_headers_complete`** builds `RawResponseMessage`, records framing:
   - `aiohttp/_http_parser.pyx` (line unavailable) — `should_close = not cparser.llhttp_should_keep_alive(self._cparser)`
   - `aiohttp/_http_parser.pyx` (line unavailable) — `chunked = self._cparser.flags & cparser.F_CHUNKED`
   - `aiohttp/_http_parser.pyx` (line unavailable) — `self._content_length_expected = self._cparser.content_length`

5. **Body consumption and connection release.** `ClientResponse` and `ResponseHandler` (`aiohttp/client_reqrep.py`, `aiohttp/client_proto.py`) are **not in the working set**. From the threat model, connection reuse is governed by framing completion:
   - `THREAT_MODEL.md` §5.1 (line unavailable) — `**Framing integrity** — that one wire message corresponds to one parsed message; nothing the parser accepts can cause a desync between aiohttp and an upstream/downstream peer (request smuggling).`

---

## 2. Where `Content-Length`, `Transfer-Encoding` and chunked bodies are trusted

### 2.1 Trust points in the attached source

1. **llhttp’s chunked flag becomes aiohttp’s `chunked`.**
   - `aiohttp/_http_parser.pyx` (`HttpParser._on_headers_complete`, line unavailable) — `chunked = self._cparser.flags & cparser.F_CHUNKED`
   - aiohttp does not re-derive chunked-ness from the raw `Transfer-Encoding` header in this file; it trusts llhttp. (Inference from the absence of any TE parsing in the attached Cython file.)

2. **llhttp’s content length becomes aiohttp’s expected length and body-presence test.**
   - `aiohttp/_http_parser.pyx` (line unavailable) — `ULLONG_MAX > self._cparser.content_length > 0 or chunked or`
   - `aiohttp/_http_parser.pyx` (line unavailable) — `self._content_length_expected = self._cparser.content_length`

3. **llhttp’s keep-alive decision becomes `should_close` (connection-reuse trust).**
   - `aiohttp/_http_parser.pyx` (line unavailable) — `should_close = not cparser.llhttp_should_keep_alive(self._cparser)`

4. **llhttp’s upgrade flag becomes the protocol-switch decision.**
   - `aiohttp/_http_parser.pyx` (line unavailable) — `upgrade = self._cparser.upgrade`
   - `aiohttp/_http_parser.pyx` (line unavailable) — `if (upgrade and h_upg.isascii() and h_upg.lower() in ALLOWED_UPGRADES) or self._cparser.method == cparser.HTTP_CONNECT:`
   - `aiohttp/_http_parser.pyx` (line unavailable) — `self._pending_upgrade = True`
   - `aiohttp/_http_parser.pyx` (line unavailable) — `return messages, True, data[nb:]`

5. **`CONNECT` is always given a payload.**
   - `aiohttp/_http_parser.pyx` (line unavailable) — `self._cparser.method == cparser.HTTP_CONNECT or`

6. **Duplicate singleton headers are rejected only in strict mode.** `SINGLETON_HEADERS` includes `Content-Length`, `Transfer-Encoding`, `Host`, `Content-Type`, `ETag`, `Server`, `User-Agent`, `Max-Forwards`, `Content-Location`, `Content-Range`:
   - `aiohttp/_http_parser.pyx` (line unavailable) — `cdef frozenset SINGLETON_HEADERS = frozenset({`
   - `aiohttp/_http_parser.pyx` (line unavailable) — `if not self._lax and name in SINGLETON_HEADERS:`
   - `aiohttp/_http_parser.pyx` (line unavailable) — `if name in self._seen_singletons:`
   - `aiohttp/_http_parser.pyx` (line unavailable) — `raise BadHttpMessage(f"Duplicate '{name}' header found.")`

7. **Body errors are routed to the body reader rather than always raised from `feed_data`.** This matters because the connection’s fate after a payload error is decided elsewhere:
   - `aiohttp/_http_parser.pyx` (`cb_on_body`, line unavailable) — `set_exception(pyparser._payload, reraised_exc, underlying_exc)`
   - `aiohttp/_http_parser.pyx` (line unavailable) — `if self._payload_error == 0:`

8. **Client-side `skip_payload` tells llhttp not to parse a body.** For methods in `EMPTY_BODY_METHODS` the parser’s `on_headers_complete` returns 1, which makes llhttp stop at the headers:
   - `aiohttp/client.py` (line unavailable) — `"skip_payload": method in EMPTY_BODY_METHODS,`
   - `aiohttp/_http_parser.pyx` (`cb_on_headers_complete`, line unavailable) — `if not pyparser._response_with_body:`
   - `aiohttp/_http_parser.pyx` (line unavailable) — `return 1`

9. **Close-delimited responses are trusted when `read_until_eof` is set.** The default on the client is true:
   - `aiohttp/client.py` (`ClientSession._request`, line unavailable) — `read_until_eof: bool = True,`
   - `aiohttp/_http_parser.pyx` (line unavailable) — `self._cparser.status_code >= 199 and`
   - `aiohttp/_http_parser.pyx` (line unavailable) — `self._read_until_eof`

10. **`Content-Encoding` is parsed from the accumulated header and wrapped around the payload.**
    - `aiohttp/_http_parser.pyx` (line unavailable) — `encoding = parse_content_encoding(enc, self._auto_decompress)`
    - `aiohttp/_http_parser.pyx` (line unavailable) — `self._payload = DeflateBuffer(payload, encoding, max_decompress_size=self._limit)`
    - `THREAT_MODEL.md` §5.1 (line unavailable) — `decodes at most `MAX_CONTENT_CODINGS = 2` codings and raises `ContentEncodingError` beyond that`

### 2.2 Conflict resolution order

What is visible in the attached source:

- **Request parser (server):** strict singleton rejection covers duplicate `Content-Length` and duplicate `Transfer-Encoding` fields.
  - `aiohttp/_http_parser.pyx` (line unavailable) — `if not self._lax and name in SINGLETON_HEADERS:`
  - `THREAT_MODEL.md` §5.1 (line unavailable) — `The full `SINGLETON_HEADERS` set (CL, CT, Host, TE, ETag, etc.) is duplicate-rejected by the request parser (strict mode)`
  - `THREAT_MODEL.md` §5.1 (line unavailable) — `llhttp rejects conflicting `Content-Length`.`
  - `THREAT_MODEL.md` §5.1 (line unavailable) — `rejects coexistence of CL + `Transfer-Encoding: chunked`.`
- **Response parser (client):** the singleton check is skipped entirely in lax mode.
  - `THREAT_MODEL.md` §5.1 (line unavailable) — `#12302` disabled this check on the response parser (lax mode)`
- **aiohttp’s own error precedence at EOF:** chunked is checked before content length, which is checked before llhttp’s errno.
  - `aiohttp/_http_parser.pyx` (`HttpParser.feed_eof`, line unavailable) — `if self._cparser.flags & cparser.F_CHUNKED:`
  - `aiohttp/_http_parser.pyx` (line unavailable) — `raise TransferEncodingError(`
  - `aiohttp/_http_parser.pyx` (line unavailable) — `elif (self._cparser.flags & cparser.F_CONTENT_LENGTH`
  - `aiohttp/_http_parser.pyx` (line unavailable) — `raise ContentLengthError(`
  - `aiohttp/_http_parser.pyx` (line unavailable) — `elif cparser.llhttp_get_errno(self._cparser) != cparser.HPE_OK:`
- **Duplicate `chunked`:** rejected per the changelog fragment.
  - `CHANGES/10611.bugfix.rst:1` — `Reject HTTP requests with duplicate ``chunked`` Transfer-Encoding`
  - `THREAT_MODEL.md` §5.1 (line unavailable) — ``_is_chunked_te` requires `chunked` to be the last value; duplicate `chunked` rejected (`#10611`). Request parser strict.`
- **List-valued `Connection` / `Transfer-Encoding` normalization:** recorded as fixed.
  - `CHANGES/12296.bugfix.rst:1` — `Normalized parsing of list-style ``Connection`` and ``Transfer-Encoding``` 

What is **not** visible:
- The actual llhttp precedence rule (TE over CL, or rejection) is implemented in `vendor/llhttp/**`, which is **not in the working set**. I can confirm aiohttp consumes llhttp’s result, but I cannot quote the rule from this artifact.
- The pure-Python `_is_chunked_te` implementation is in `aiohttp/http_parser.py`, also **not in the working set**.

### 2.3 Writer side (egress)

- Forbidden control characters are rejected on the status line and on every header name/value:
  - `aiohttp/_http_writer.pyx` (line unavailable) — `if (ch < 0x20 and ch != 0x09) or ch == 0x7F:`
- The writer’s input is treated as trusted application data, so the check is structural, not an authorization boundary:
  - `THREAT_MODEL.md` §5.2 (line unavailable) — `The writer's input is **trusted** in the threat-model sense`
- Simultaneous `Content-Length` and `Transfer-Encoding: chunked` on egress is guarded only in the high-level APIs, not in raw header injection:
  - `THREAT_MODEL.md` §5.2 (line unavailable) — `Both headers reach the wire if user code constructs them via the raw headers dict; intermediaries disagree on which wins.`
  - `THREAT_MODEL.md` §5.2 (line unavailable) — `Manual user injection into the raw headers dict is *not* caught.`
  - `THREAT_MODEL.md` §5.2 (line unavailable) — `strips `Content-Length` and `Transfer-Encoding` for HEAD / 1xx / 204 / 304`
  - The `enable_chunked_encoding()` / `_update_transfer_encoding()` guards are in `aiohttp/web_response.py` / `aiohttp/client_reqrep.py`, which are **not in the working set**.

---

## 3. Malformed or ambiguous messages that are accepted, and desync implications

| Case | Evidence | Proxy-desync assessment |
|---|---|---|
| **Permissive HTTP version** (`HTTP/0.9`, `HTTP/2.0`) | `THREAT_MODEL.md` §5.1 (line unavailable) — ``HTTP/0.9` and `HTTP/2.0` accepted on the wire, opening a small surface for protocol-confusion against intermediaries that handle these specially.` and `None (regex is permissive).` | Rated Low by the threat model. A proxy that switches framing on the version could disagree with llhttp’s HTTP/1 framing; **inference**, not demonstrated in the attached material. |
| **Lenient response parsing** (obs-fold-ish headers, bare LF before CR optional, spaces after chunk size) | `aiohttp/_http_parser.pyx` (line unavailable) — `cparser.llhttp_set_lenient_headers(self._cparser, 1)`; same file — `cparser.llhttp_set_lenient_optional_cr_before_lf(self._cparser, 1)`; same file — `cparser.llhttp_set_lenient_spaces_after_chunk_size(self._cparser, 1)` | Applies to the **client** parsing upstream responses. Could let aiohttp accept a response an intermediary parses differently; **inference**, not demonstrated. Server request parsing is strict: `THREAT_MODEL.md` §5.1 (line unavailable) — `The **request** parser is strict.` |
| **Duplicate singleton headers on responses** (`Content-Length`, `Transfer-Encoding`, `Content-Type`, …) | `THREAT_MODEL.md` §5.1 (line unavailable) — `#12302` disabled this check on the response parser (lax mode)` | Potentially the most interesting: if llhttp accepts duplicate/conflicting CL but a proxy rejects or picks another value, response framing could diverge. llhttp’s own conflict handling is not in the working set, so I mark this **unresolved**. |
| **`Transfer-Encoding` variants** (`xchunked`, `chunked, identity`, doubled `chunked`) | `THREAT_MODEL.md` §5.1 (line unavailable) — `Lenient acceptance (`xchunked`, `chunked, identity`, doubled `chunked`) leading to smuggling against a non-aiohttp peer that interprets differently.` | The threat model explicitly names smuggling as the consequence. Mitigation listed: ``_is_chunked_te` requires `chunked` to be the last value; duplicate `chunked` rejected (`#10611`). Request parser strict.` Whether `chunked, identity` is rejected or treated as non-chunked is decided in code **not in the working set**; **unresolved**. |
| **No parser-level chunk-size cap** | `THREAT_MODEL.md` §5.1 (line unavailable) — `The parser doesn't cap chunk size, but **server-side body length is bounded by `client_max_size` (default `1 MiB`)**` and `No upper bound on chunk-size value` | Not a framing ambiguity by itself; a resource issue. The server body cap is applied later, in `web_request.py` (not attached). |
| **Chunk extensions only implicitly bounded** | `THREAT_MODEL.md` §5.1 (line unavailable) — `Chunk-extension content is bounded by the same wire-level size constraints (it shares the chunk-size line with `max_line_size`).` | In the attached Cython wrapper I found `max_line_size` enforced only in `cb_on_url` (request target) and `cb_on_status` (reason phrase): `aiohttp/_http_parser.pyx` (line unavailable) — `if len(pyparser._buf) + length > pyparser._max_line_size:`. I found **no chunk-size-line check in `_http_parser.pyx`**; whether llhttp enforces one internally is not visible. **Unresolved.** |
| **Header values that are not UTF-8** | `THREAT_MODEL.md` §5.1 (line unavailable) — `Header values are decoded `utf-8` with `surrogateescape``; same section — `Header names are validated against a token regex; values are not normalised beyond `lstrip`/`rstrip` and CR/LF/NUL rejection.` | Not a framing desync by itself. It becomes an injection risk only if user code reflects the value; the threat model rates it Medium for that reason. |
| **Method case not canonicalized** | `THREAT_MODEL.md` §5.1 (line unavailable) — `Methods are accepted as any RFC 7230 token; the parser does not canonicalise case.` | Not framing; relevant to method-based authorization comparisons. |
| **Body-bearing HEAD / empty-status responses** | `aiohttp/client.py` (line unavailable) — `"skip_payload": method in EMPTY_BODY_METHODS,`; `aiohttp/_http_parser.pyx` (line unavailable) — `if not pyparser._response_with_body:` and `return 1` | If a peer sends a body where aiohttp was told to skip it, those bytes are left in the stream. Whether the connection is then closed or reused is decided in `client_proto.py` / `client_reqrep.py`, **not in the working set**. This is a classic desync shape; I can only say the trust decision exists, not that it is unsafe. |
| **Upgrade handling** | `aiohttp/_http_parser.pyx` (line unavailable) — `self._pending_upgrade = True`; same file — `return messages, True, data[nb:]` | aiohttp defers the switch until the request is complete and returns the leftover tail to the caller. This is the safe shape, but the tail limit and the consumer are elsewhere (`CHANGES/13501` records “Fixed a limit on message tail after an upgrade request”). |

**Bottom line on desync:** the attached material documents strict request parsing, singleton rejection on requests, duplicate-`chunked` rejection, and a bounded pipelined-request queue. I found **no documented open request-side framing ambiguity** in the attached files. I cannot assert “no other place”: the authoritative decision logic is in llhttp and `http_parser.py`, neither of which is in the working set, and the response-side lax mode is a real asymmetry. The honest verdict is: **request path looks strict in what is attached; response path has documented leniency whose framing consequences I cannot verify from this artifact.**

---

## 4. Limits that bound a hostile message

| Limit | Default | Where enforced | Off by default? |
|---|---|---|---|
| Request target / status reason line | 8190 | `aiohttp/_http_parser.pyx` (line unavailable) — `if len(pyparser._buf) + length > pyparser._max_line_size:` | No; constructor default is `size_t max_line_size=8190` in `aiohttp/_http_parser.pyx` (line unavailable). |
| Header field name + value | 8190 | `aiohttp/_http_parser.pyx` (line unavailable) — `if pyparser._header_name_size + size > pyparser._max_field_size:` | No; `size_t max_field_size=8190` is a constructor default. |
| Header count (including trailers, since all headers go through `_process_header`) | 128 | `aiohttp/_http_parser.pyx` (line unavailable) — `if len(self._headers) > self._max_headers:`; same file — `raise BadHttpMessage("Too many headers received")` | No; `size_t max_headers=128` is a constructor default. |
| Client response overrides | 8190 / 8190 / 128 | `aiohttp/client.py` (line unavailable) — `max_line_size: int = 8190,`; same file — `max_field_size: int = 8190,`; same file — `max_headers: int = 128,` | No. |
| Parser message queue (pipelining backpressure) | 0 in the parser | `aiohttp/_http_parser.pyx` (line unavailable) — `Py_ssize_t max_msg_queue_size=0,`; same file — `if self._max_msg_queue_size:`; same file — `return cparser.HPE_PAUSED` | **Yes: `0` disables the pause mechanism in the parser.** The server pipeline cap added later is separate: `CHANGES.rst` 3.14.1 (line unavailable) — `once the queue reaches an internal limit the parser stops emitting and the transport is paused`. |
| Server request body | `client_max_size`, 1 MiB | `THREAT_MODEL.md` §5.1 (line unavailable) — `**server-side body length is bounded by `client_max_size` (default `1 MiB`)**`; enforced in `aiohttp/web_request.py`, **not in the working set**. | No. |
| Client response body | User-supplied / streaming | `THREAT_MODEL.md` §5.1 (line unavailable) — `Client-side responses are bounded by user-supplied `max_body_size` / streaming reads.` | Effectively yes: there is no fixed parser-level cap in the attached source. |
| Decompressed body | `max_decompress_size=self._limit` per payload, with a per-call window | `aiohttp/_http_parser.pyx` (line unavailable) — `self._payload = DeflateBuffer(payload, encoding, max_decompress_size=self._limit)`; `THREAT_MODEL.md` §5.5 (line unavailable) — per-call cap 256 KiB in a loop, backend `max_length` best-effort | No; bounded by the parser’s `limit` (stream read buffer). |
| Nested content codings | 2 | `THREAT_MODEL.md` §5.1 (line unavailable) — `decodes at most `MAX_CONTENT_CODINGS = 2` codings and raises `ContentEncodingError` beyond that` | No. |
| Read buffer / transport pause | `read_bufsize` (client default `DEFAULT_CHUNK_SIZE`; threat model says 256 KiB) | `aiohttp/client.py` (line unavailable) — `read_bufsize: int = DEFAULT_CHUNK_SIZE,`; `THREAT_MODEL.md` §5.3 (line unavailable) — `bounded by pausing the transport at `read_bufsize` (default 256 KiB)` | No. |
| WebSocket message | 4 MiB | `aiohttp/client.py` (line unavailable) — `max_msg_size: int = 4 * 1024 * 1024,`; `THREAT_MODEL.md` §5.3 (line unavailable) — `max_msg_size` enforced pre-FIN and at assembly (default 4 MiB)` | No. |
| WebSocket decompression | `max_msg_size + 1` per call | `THREAT_MODEL.md` §5.3 (line unavailable) — `decompresses with a `max_length` of `max_msg_size + 1` and checks the result` | No. |
| WebSocket queue | `limit * 2`, 128-byte accounting overhead per message | `aiohttp/_websocket/reader_py.py` (line unavailable) — `self._limit = limit * 2`; same file — `MSG_SIZE_OVERHEAD = 128` | No. |
| WebSocket declared payload length | `sys.maxsize` on 32-bit builds is the representable ceiling | `aiohttp/_websocket/reader_py.py` (line unavailable) — `MAX_PAYLOAD_LEN = sys.maxsize` | No; it is a representability bound, not a policy limit. |
| Unknown header-name cache | 512 names, 64 bytes each | `aiohttp/_http_parser.pyx` (line unavailable) — `cdef Py_ssize_t UNKNOWN_NAMES_MAX = 512`; same file — `cdef Py_ssize_t UNKNOWN_NAME_MAX_LEN = 64` | No; this is a parser-memory bound, not a message limit. |
| Multipart form fields | 1000 (`0` disables) | `THREAT_MODEL.md` §5.4 (line unavailable) — `Request.post()` additionally caps the number of form fields at `client_max_fields` (default `1000`, `0` disables)` | No by default; `0` disables. |
| Multipart preamble | `max_field_size`, 8190 | `THREAT_MODEL.md` §5.4 (line unavailable) — `MultipartReader` rejects a preamble longer than `max_field_size` (default `8190`)` | No. |
| `Set-Cookie` parsing | 50 cookies/response, 4096-byte pair, 1024-byte attribute value, 32 attributes | `aiohttp/_cookie_helpers.py` (line unavailable) — `_MAX_COOKIES_PER_RESPONSE = 50`; same file — `_MAX_COOKIE_PAIR_LENGTH = 4096`; same file — `_MAX_COOKIE_ATTRIBUTE_VALUE_LENGTH = 1024`; same file — `_MAX_COOKIE_ATTRIBUTES = 32` | No. |

**Limits that are effectively absent or default-off:**
- Chunk-size value: no parser-level cap (`THREAT_MODEL.md` §5.1: `No upper bound on chunk-size value`).
- Chunk extensions: no dedicated cap visible in `_http_parser.pyx`.
- HTTP version validation: permissive regex (`THREAT_MODEL.md` §5.1: `Versions are accepted by the regex `HTTP/(\d)\.(\d)``).
- Parser message-queue cap: `max_msg_queue_size=0` default in `aiohttp/_http_parser.pyx`.
- Client response body size: no fixed cap in the attached source.

---

## 5. What I could not read or could not find

The working set is 306 files (~200k tokens); the pack itself states that 250 files were omitted by `--max-total-tokens` and 1 secret-like file was excluded. The following are the omissions that matter most for this mission:

- `aiohttp/http_parser.py` — the pure-Python parser, `_is_chunked_te`, `HeadersParser`, `HttpPayloadParser`, `DeflateBuffer`. Without it I cannot trace half the parsing path or verify CL/TE conflict handling in the fallback backend.
- `aiohttp/http_writer.py` — `StreamWriter`, chunked framing, `_safe_header`. Without it I cannot fully trace egress framing.
- `aiohttp/web_protocol.py` — server `data_received`, `RequestHandler`, pipelining queue. Without it the server path stops at `RawRequestMessage`.
- `aiohttp/web_request.py` / `aiohttp/web_response.py` / `aiohttp/web_app.py` — `client_max_size`, `client_max_fields`, `enable_chunked_encoding`, compression.
- `aiohttp/client_proto.py` / `aiohttp/client_reqrep.py` — `ResponseHandler`, `ClientResponse`, `_update_transfer_encoding`, connection reuse.
- `aiohttp/streams.py` / `aiohttp/helpers.py` / `aiohttp/compression_utils.py` — `StreamReader` limits, `DEBUG`, `EMPTY_BODY_METHODS`, `DEFAULT_CHUNK_SIZE`, decompression internals.
- `vendor/llhttp/**` — the actual HTTP state machine that decides message boundaries and CL/TE precedence.
- `tests/test_http_parser.py` and the parser test data — the regression and Cython/pure-Python parity evidence.
- `aiohttp/connector.py` — connection-pool reuse keys.

For line-number citations specifically: I could not produce them because the attached text carries no line numbering and the request prohibits tools. I looked in every attached file for a way to anchor line numbers (file lengths in the repository map, code structure), but nothing in the artifact gives verifiable offsets. I did not fabricate any.

I also did not find, in the attached material, a stated parser-level cap on chunk extensions or a stated llhttp rule for `Content-Length` + `Transfer-Encoding` precedence; those may exist in the omitted sources, but I cannot quote them from here.