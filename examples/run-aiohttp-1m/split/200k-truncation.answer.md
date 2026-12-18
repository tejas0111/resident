# Client request timeout: full lifecycle trace

**Direct answer.** In the files I can read, a request timeout is resolved once per attempt in `ClientSession._request()`: the per-request value wins over the session default, the **total** value becomes a `TimeoutHandle`/`TimerContext`, and the **read** value (`sock_read`) is copied into `ResponseParams` as `read_timeout`. The timer travels with the `ClientRequest` into the connector and the protocol, and the HTTP parser hands it to the `StreamReader` that serves the response body. Enforcement below that point (the stream/helper code that actually bounds a socket read) is **not in this working set**, so I can trace the value to the stream but cannot cite the line that enforces it.

---

## 1. Hops, in order

**Hop 1 - public API.** `ClientSession.request()` just wraps `_request()` in a context manager:

- `aiohttp/client.py:500-504` - `return _RequestContextManager(self._request(method, url, **kwargs))`

The per-request timeout is part of the public options `TypedDict` (static typing only, no runtime check):

- `aiohttp/client.py:203` - `timeout: "ClientTimeout | _SENTINEL | None"`

**Hop 2 - session default stored in `ClientSession.__init__`.**

- `aiohttp/client.py:360` - `timeout: _SENTINEL | ClientTimeout | None = sentinel,`
- `aiohttp/client.py:394-395` - `timeout = ClientTimeout()` (sentinel or `None` means "use the default")
- `aiohttp/client.py:396-400` - `if not isinstance(timeout, ClientTimeout):` → `raise ValueError(...)`
- `aiohttp/client.py:401` - `self._timeout = timeout`

**Hop 3 - per-request resolution in `_request()`.**

- `aiohttp/client.py:533` - `timeout: ClientTimeout | _SENTINEL | None = sentinel,`
- `aiohttp/client.py:546` - `timeout clamps existing connect and read timeouts` (the surrounding comment explains why `None` cannot mean "disable")
- `aiohttp/client.py:627-629` - `self._timeout if timeout is sentinel or timeout is None else timeout`

**Hop 4 - total deadline armed.**

- `aiohttp/client.py:632-636` - `tm = TimeoutHandle(` … `real_timeout.total,` … `ceil_threshold=real_timeout.ceil_threshold,`
- `aiohttp/client.py:637` - `handle = tm.start()`
- `aiohttp/client.py:665-666` - `timer = tm.timer()` followed by `with timer:`

**Hop 5 - split into response parameters.**

- `aiohttp/client.py:735` - `response_params: ResponseParams = {`
- `aiohttp/client.py:736` - ` "timer": timer,` (one leading space; the line itself is indented further)
- `aiohttp/client.py:740` - `"read_timeout": real_timeout.sock_read,`

**Hop 6 - into `ClientRequest`.**

- `aiohttp/client.py:763` - `response_params=response_params,`
- `aiohttp/client.py:764` - `timer=timer,`
- `aiohttp/client.py:765` - `timeout=real_timeout,`

**Hop 7 - middleware chain and request handler.**

- `aiohttp/client.py:279` - `async def _connect_and_send_request(req: ClientRequest) -> ClientResponse:`
- `aiohttp/client.py:781` - `handler = _cached_build_client_middlewares(`

**Hop 8 - connector (connect/socket-connect timeout).**

- `aiohttp/client.py:285` - `conn = await connector.connect(req, traces=req._traces, timeout=req._timeout)`
- `aiohttp/client.py:286-287` - `except TimeoutError as exc:` → `raise ConnectionTimeoutError(f"Connection timeout to host {req.url}") from exc`

**Hop 9 - protocol configured with the response parameters.**

- `aiohttp/client.py:290` - `conn.protocol.set_response_params(**req._response_params)`

**Hop 10 - request sent, response started.**

- `aiohttp/client.py:292` - `resp = await req._send(conn)`
- `aiohttp/client.py:294` - `await resp.start(conn)`

**Hop 11 - parser accepts the timer.** The parser does not create the timer; it receives it:

- `aiohttp/_http_parser.pyx:379` - `object timer=None,`
- `aiohttp/_http_parser.pyx:394` - `self._timer = timer`

**Hop 12 - body stream receives the timer and the size limit.**

- `aiohttp/_http_parser.pyx:559` - `self.protocol, timer=self._timer, loop=self._loop,`
- `aiohttp/_http_parser.pyx:438` - `self._limit = limit`
- `aiohttp/_http_parser.pyx:567` - `self._payload = DeflateBuffer(payload, encoding, max_decompress_size=self._limit)`

**Hop 13 - where the trace leaves this working set.** The actual bound on a socket read is applied inside `StreamReader` waits, driven by the `TimerContext` returned from `tm.timer()` and by the response handler's read-timeout bookkeeping. Those implementations live in `aiohttp/streams.py`, `aiohttp/helpers.py` and the response-handler protocol module; none of them is in the working set, so the last verifiable hop is the `StreamReader(timer=...)` hand-off at `aiohttp/_http_parser.pyx:559`.

---

## 2. Timeout values accepted or applied without validation

Within the working set:

- `aiohttp/client.py:396-400` - the session constructor validates only the *type* (`isinstance`), not any of the numeric fields: `if not isinstance(timeout, ClientTimeout):`
- `aiohttp/client.py:627-629` - a per-request `timeout` is used with **no** type check at all (unlike the session path): `self._timeout if timeout is sentinel or timeout is None else timeout`. Anything without `.total` fails later at attribute access, not with the friendly `ValueError` from the session path. (That it raises `AttributeError` is an inference from Python semantics, not an observed traceback.)
- `aiohttp/client.py:632-636` - `real_timeout.total` and `real_timeout.ceil_threshold` are passed straight to `TimeoutHandle` with no range check: `ceil_threshold=real_timeout.ceil_threshold,`
- `aiohttp/client.py:740` - `sock_read` is copied into the response parameters unvalidated: `"read_timeout": real_timeout.sock_read,`
- `aiohttp/client.py:403-408` - `ssl_shutdown_timeout` is accepted with only a deprecation warning: `if ssl_shutdown_timeout is not sentinel:`
- `aiohttp/client.py:411` - and then forwarded to the connector: `connector = TCPConnector(ssl_shutdown_timeout=ssl_shutdown_timeout)`
- `aiohttp/_http_parser.pyx:379` - the parser's `timer` parameter is untyped (default `None`): `object timer=None,`
- `aiohttp/_http_parser.pyx:394` - and stored without any check: `self._timer = timer`
- `aiohttp/_http_parser.pyx:438` - `limit` (the read buffer size, later used as the decompression cap) is likewise stored unchecked: `self._limit = limit`

What I **cannot** check: `ClientTimeout.__post_init__`/`__init__` in `aiohttp/client_reqrep.py` may validate or normalise the individual fields; that file is not in the working set. A changelog fragment in the working set shows normalisation does happen at that layer:

- `CHANGES/7274.feature:1` - `so a more specific timeout is not silently capped.` (the entry says `total` is raised to match a larger `connect`, `sock_connect` or `sock_read`)

Also note the semantics, not a validation bug: passing `timeout=None` per request does **not** disable the timeout; it falls back to the session timeout (`aiohttp/client.py:627-629`).

---

## 3. Server-side timeouts configured separately

**Not found.** I looked through every included file - `aiohttp/client.py`, `aiohttp/_http_parser.pyx`, `aiohttp/base_protocol.py`, `aiohttp/abc.py`, `aiohttp/http.py`, `aiohttp/__init__.py`, `aiohttp/_cookie_helpers.py`, `aiohttp/_http_writer.pyx`, `aiohttp/_websocket/*`, plus `AGENTS.md` and `THREAT_MODEL.md` - and none of them defines a server-side timeout. The server modules that would (`aiohttp/web_protocol.py`, `web_runner.py`, `web_server.py`, `web_application.py`) are not in this working set.

The only timeout-adjacent server default mentioned in the included text is:

- `AGENTS.md:67` - `keepalive_timeout` (listed as an example of a default that must be kept in sync with the threat model; the line does not say which side it configures)

The copy of `THREAT_MODEL.md` in the working set ends at §5.5 (Compression codecs), so its §5.7 section on the server connection lifecycle is not available to quote either. This matters: question 3 cannot be answered from this working set.

---

## 4. One request hangs while reading the response body

**Which timeout governs:** `ClientTimeout.sock_read` is the read timeout that is handed to the response machinery, and `ClientTimeout.total` is the overall deadline armed around the attempt.

Facts I can cite:

- `aiohttp/client.py:740` - `"read_timeout": real_timeout.sock_read,`
- `aiohttp/client.py:736` - ` "timer": timer,` (the total timer is passed to the protocol as well)
- `aiohttp/client.py:666` - `with timer:` (the total deadline is entered around the attempt)
- `aiohttp/_http_parser.pyx:559` - `self.protocol, timer=self._timer, loop=self._loop,` (the same timer is what the body `StreamReader` waits on)
- `aiohttp/_http_parser.pyx:567` - `self._payload = DeflateBuffer(payload, encoding, max_decompress_size=self._limit)` (a compressed body is additionally bounded by size, not by time)

The read timeout is meant to be re-armed as data arrives; a changelog fragment in the working set records a fix in exactly that logic:

- `CHANGES/12953.bugfix.rst:1` - `Fixed socket read timeouts being restarted when resuming decompression completed the response or paused reading again`

**Where it is enforced:** not in this working set. The hand-off is visible (`StreamReader(timer=...)` at `aiohttp/_http_parser.pyx:559`), but the code that awaits the timer around a socket read lives in `aiohttp/streams.py` and `aiohttp/helpers.py`, and the re-arm logic lives in the response-handler protocol module. I can name the governing timeout and the hand-off, but not the enforcing line.

---

## 5. Could not read / could not find

The request states that 250 of the 306 files were omitted by `--max-total-tokens`. The omissions that matter here, with the import that proves each is part of this chain:

- `aiohttp/client_reqrep.py` - defines `ClientTimeout`, `ClientRequest`, `ClientResponse`, `ResponseParams`: `aiohttp/client.py:74-83` - `from .client_reqrep import (`
- `aiohttp/helpers.py` - defines `TimeoutHandle`/`TimerContext`/`ceil_timeout`: `aiohttp/client.py:91-102` - `from .helpers import (`
- `aiohttp/connector.py` - connection and socket-connect timeouts: `aiohttp/client.py:89` - `from .connector import BaseConnector, NamedPipeConnector, TCPConnector, UnixConnector`
- `aiohttp/client_ws.py` - `ClientWSTimeout`: `aiohttp/client.py:84-88` - `from .client_ws import (`
- `aiohttp/streams.py` - `StreamReader`, where the timer bounds a read: `aiohttp/_http_parser.pyx:44` - `from .streams import EMPTY_PAYLOAD as _EMPTY_PAYLOAD, StreamReader as _StreamReader`
- `aiohttp/http_parser.py` - `DeflateBuffer` and `parse_content_encoding`: `aiohttp/_http_parser.pyx:34-38` - `DeflateBuffer as _DeflateBuffer,`

Two more omissions by inference (their names are not referenced in the included text):
- the response-handler protocol module (`ResponseHandler`, which owns `read_timeout` and re-arms it) - the protocol object is only seen as `conn.protocol` at `aiohttp/client.py:290`;
- the server modules (`web_protocol.py`, `web_runner.py`, `web_server.py`) needed for question 3.

Because of these omissions I could not: cite where `ClientTimeout` validates its fields, where `TimeoutHandle` converts a deadline into cancellation, where `sock_read` is re-armed on each read, where the socket read is actually bounded, or list the server-side timeouts.

---

## 6. Inferences (not verified in the working set)

- *Inference:* the `timer` passed to `ClientRequest` (`aiohttp/client.py:764`) and to `ResponseParams` (`aiohttp/client.py:736`) is the same `TimerContext` entered at `aiohttp/client.py:666`; its `__aexit__`/timeout callback is what turns expiry into a `TimeoutError`, and `aiohttp/client.py:286-287` converts a connect-phase `TimeoutError` into `ConnectionTimeoutError`.
- *Inference:* a hung body read is ended by the `sock_read` inactivity timer, with `total` as the outer cap; which of the two fires first depends on `TimerContext`'s implementation, which I cannot read here.
- *Inference:* `ClientTimeout(total=0)` means "no total timeout" rather than "instant timeout" - I cannot confirm this from the working set; the included fragment at `CHANGES/7274.feature:1` only shows that `total` is normalised against the more specific timeouts.

No code change was requested by the mission, so no patch plan is needed.