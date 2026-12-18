# Client request-timeout lifecycle (aiohttp 4.0.0a2.dev0)

**Direct answer:** a response body read that hangs with an idle peer is governed by `sock_read` (`ClientTimeout.sock_read`), enforced by a timer in `ResponseHandler`, not by the socket API. If the peer keeps sending bytes (so `sock_read` keeps resetting), or `sock_read` is disabled, `total` governs and is enforced by `TimerContext` cancelling the task. With both set to `None`, nothing bounds the body read.

`aiohttp/client_proto.py:294-304` -- `self._read_timeout_handle = self._loop.call_later(`
`aiohttp/client_proto.py:317-321` -- `exc = SocketTimeoutError("Timeout on reading data from socket")`
`aiohttp/helpers.py:724-729` -- `self._cancelled = True`
`aiohttp/helpers.py:701-721` -- `raise TimeoutError from exc_val`

---

## 1. Every hop, in order

**Public API → session**

`aiohttp/client.py:1376-1384` -- `hdrs.METH_GET, url, allow_redirects=allow_redirects, **kwargs`
`aiohttp/client.py:507` -- `return _RequestContextManager(self._request(method, url, **kwargs))`

**Timeout object**

`aiohttp/client_reqrep.py:90-96` -- `total: float | None = 5 * 60  # 5 minute default timeout`
`aiohttp/client_reqrep.py:111-133` -- `if self.total == 0:`

**Session stores/validates the timeout**

`aiohttp/client.py:397-404` -- `if not isinstance(timeout, ClientTimeout):`
`aiohttp/client.py:630-632` -- `self._timeout if timeout is sentinel or timeout is None else timeout`

**Total timeout is turned into a real asyncio timer**

`aiohttp/client.py:635-640` -- `real_timeout.total,`
`aiohttp/client.py:640` -- `handle = tm.start()`
`aiohttp/helpers.py:619-627` -- `when = self._loop.time() + timeout`
`aiohttp/helpers.py:629-635` -- `timer = TimerContext(self._loop)`
`aiohttp/client.py:668-669` -- `timer = tm.timer()`

**Per-request parameters are assembled**

`aiohttp/client.py:738-744` -- `"read_timeout": real_timeout.sock_read,`
`aiohttp/client.py:745` -- `"timeout_ceil_threshold": self._connector._timeout_ceil_threshold,`
`aiohttp/client.py:751-775` -- `timeout=real_timeout,`

**Session → connector**

`aiohttp/client.py:282-288` -- `conn = await connector.connect(req, traces=req._traces, timeout=req._timeout)`
`aiohttp/connector.py:646-658` -- `async with ceil_timeout(timeout.connect, timeout.ceil_threshold):`

**Connector → TCP/TLS**

`aiohttp/connector.py:1263-1275` -- `_, proto = await self._create_direct_connection(req, traces, timeout)`
`aiohttp/connector.py:1318-1341` -- `timeout.sock_connect, ceil_threshold=timeout.ceil_threshold`
`aiohttp/connector.py:1331` -- `sock = await aiohappyeyeballs.start_connection(`
`aiohttp/connector.py:1341` -- `return await create_connection(self._loop, *args, **kwargs, sock=sock)`
`aiohttp/connector.py:1367-1389` -- `ssl_handshake_timeout=timeout.total,`
`aiohttp/connector.py:1658-1664` -- `timeout.sock_connect, ceil_threshold=timeout.ceil_threshold`
`aiohttp/connector.py:1725-1731` -- `timeout.sock_connect, ceil_threshold=timeout.ceil_threshold`

**Connector → response handler**

`aiohttp/client.py:293` -- `conn.protocol.set_response_params(**req._response_params)`
`aiohttp/client_proto.py:252-269` -- `read_timeout: float | None = None,`
`aiohttp/client_proto.py:271` -- `self._timeout_ceil_threshold = timeout_ceil_threshold`

**Request is written**

`aiohttp/client_reqrep.py:1163` -- `await writer.write_headers(status_line, self.headers)`
`aiohttp/client_reqrep.py:1191` -- `protocol.start_timeout()`
`aiohttp/client_reqrep.py:1693` -- `await self._body.write_with_length(writer, content_length)`
`aiohttp/client_reqrep.py:1723` -- `protocol.start_timeout()`

**Socket-read bound is armed**

`aiohttp/client_proto.py:306-307` -- `self._reschedule_timeout()`
`aiohttp/client_proto.py:294-304` -- `self._read_timeout_handle = self._loop.call_later(`
`aiohttp/client_proto.py:323-333` -- `self._reschedule_timeout()`
`aiohttp/client_proto.py:317-321` -- `exc = SocketTimeoutError("Timeout on reading data from socket")`

**Response headers are awaited**

`aiohttp/client.py:297` -- `await resp.start(conn)`
`aiohttp/client_reqrep.py:703-714` -- `with self._timer:`

**Body is read**

`aiohttp/client_reqrep.py:877-881` -- `self._body = await self.content.read()`
`aiohttp/streams.py:433-457` -- `await self._wait("read")`
`aiohttp/streams.py:109-135` -- `self._timer = TimerNoop() if timer is None else timer`
`aiohttp/streams.py:349-368` -- `with self._timer:`
`aiohttp/streams.py:586-588` -- `self._timer.assert_timeout()`

---

## 2. Where timeout values are accepted or applied without validation

`aiohttp/client_reqrep.py:92-96` -- `sock_read: float | None = None` (no range/type check on any field)
`aiohttp/client_reqrep.py:117-133` -- `max(` (only `total == 0` is rejected; negatives and `ceil_threshold` pass)
`aiohttp/client.py:397-404` -- `if not isinstance(timeout, ClientTimeout):` (type only, not contents)
`aiohttp/client.py:630-640` -- `real_timeout.total,` (per-request `timeout` is never type-checked)
`aiohttp/helpers.py:598-609` -- `self._timeout = timeout` (no validation in `TimeoutHandle`)
`aiohttp/helpers.py:619-627` (same range as above) -- `if timeout >= self._ceil_threshold:` (a negative threshold always ceils)
`aiohttp/helpers.py:552-565` -- `if timeout is not None and timeout > 0:`
`aiohttp/helpers.py:568-578` -- `if timeout is None or timeout <= 0:`
`aiohttp/helpers.py:732-741` -- `return asyncio.timeout(None)`
`aiohttp/connector.py:315-335` -- `self._timeout_ceil_threshold = timeout_ceil_threshold`
`aiohttp/connector.py:990-1018` -- `timeout_ceil_threshold: float = 5,`
`aiohttp/connector.py:1318-1330` -- `timeout.sock_connect, ceil_threshold=timeout.ceil_threshold`
`aiohttp/connector.py:1367-1389` -- `ssl_handshake_timeout=timeout.total,` (`total` is applied to the TLS handshake by name, not to the whole request)
`aiohttp/client_proto.py:269` -- `self._read_timeout = read_timeout`
`aiohttp/client_proto.py:294-304` -- `if timeout:` (a negative value is truthy and fires immediately; zero disables)
`aiohttp/client_proto.py:313-315` -- `self._read_timeout = read_timeout`
`aiohttp/client_proto.py:271` -- `self._timeout_ceil_threshold = timeout_ceil_threshold` (stored, but the `sock_read` timer uses plain `call_later`, so no ceiling is applied)
`aiohttp/client_ws.py:43-46` -- `ws_receive: float | None = None` (no validation)
`aiohttp/client.py:1109-1131` -- `ws_timeout = dataclasses.replace(ws_timeout, ws_receive=receive_timeout)` (only deprecation warnings)
`aiohttp/client.py:1257-1263` -- `conn_proto.read_timeout = max(` (the WS read timeout replaces the HTTP `sock_read`)
`aiohttp/web_ws.py:94-106` -- `receive_timeout: float | None = None,`
`aiohttp/web_ws.py:115-116` -- `self._pong_heartbeat = heartbeat / 2.0`
`aiohttp/web_protocol.py:224-242` -- `keepalive_timeout: float = 3630,`
`aiohttp/web_protocol.py:295-299` -- `self._timeout_ceil_threshold = float(timeout_ceil_threshold)` (coerced, not range-checked)
`aiohttp/web_protocol.py:365` -- `async def shutdown(self, timeout: float | None = 15.0) -> None:`
`aiohttp/web.py:437-438` -- `shutdown_timeout: float = 60.0,`
`aiohttp/client.py:406-411` -- `"The ssl_shutdown_timeout parameter is deprecated and will be removed in aiohttp 4.0",`

Inference, from the code above: `ClientTimeout(total=-1)` silently disables the total timer because `TimeoutHandle.start()` only acts on values `> 0`; `ClientTimeout(sock_read=-1)` schedules an already-expired timer; and a negative `connect`/`sock_connect` is treated as “no timeout” by `ceil_timeout()`.

---

## 3. Server-side timeouts configured separately from the client one

`aiohttp/web_protocol.py:230` -- `keepalive_timeout: float = 3630,`
`aiohttp/web.py:438` -- `keepalive_timeout: float = 75.0,`
`aiohttp/web_protocol.py:420-423` -- `self._keepalive_handle = loop.call_at(close_time, self._process_keepalive)`
`aiohttp/web_protocol.py:670-685` -- `self.force_close()`
`aiohttp/web_protocol.py:877-884` -- `close_time = loop.time() + keepalive_timeout`
`aiohttp/web_protocol.py:239` -- `lingering_time: float = 10.0,`
`aiohttp/web_protocol.py:841` -- `async with ceil_timeout(end_t - now):`
`aiohttp/web.py:437` -- `shutdown_timeout: float = 60.0,`
`aiohttp/web_protocol.py:365` -- `async def shutdown(self, timeout: float | None = 15.0) -> None:`
`aiohttp/web_server.py:134-137` -- `coros = (conn.shutdown(timeout) for conn in self._connections)`
`aiohttp/web_protocol.py:242` -- `timeout_ceil_threshold: float = 5,`
`aiohttp/web_ws.py:97` -- `timeout: float = 10.0,`
`aiohttp/web_ws.py:98` -- `receive_timeout: float | None = None,`
`aiohttp/web_ws.py:101` -- `heartbeat: float | None = None,`
`aiohttp/client_ws.py:43-46` -- `ws_receive: float | None = None`
`aiohttp/client_ws.py:49-51` -- `ws_receive=None, ws_close=10.0`

These are independent of `ClientTimeout`: `keepalive_timeout` bounds an idle server connection, `lingering_time` bounds draining an unread body, `shutdown_timeout`/`shutdown(timeout)` bound graceful shutdown, and the WebSocket `timeout`/`receive_timeout`/`heartbeat` bound WS operations.

---

## 4. If one request hangs while reading the response body

**Peer sends nothing (the common hang).** `sock_read` governs. The `ResponseHandler` schedules `loop.call_later(read_timeout, _on_read_timeout)`, and `_on_read_timeout` raises `SocketTimeoutError` into both the protocol queue and the body stream.

`aiohttp/client.py:743` -- `"read_timeout": real_timeout.sock_read,`
`aiohttp/client_proto.py:294-304` -- `self._read_timeout_handle = self._loop.call_later(`
`aiohttp/client_proto.py:317-321` -- `set_exception(self._payload, exc)`
`aiohttp/client_reqrep.py:1723` -- `protocol.start_timeout()`
`aiohttp/client_proto.py:332-333` -- `self._reschedule_timeout()`

**Peer keeps sending (trickle).** `sock_read` resets on every read, so `total` governs: `TimerContext.timeout()` cancels the task, and `__exit__` converts the cancellation to `TimeoutError`.

`aiohttp/client.py:635-640` -- `handle = tm.start()`
`aiohttp/helpers.py:669-699` -- `self._tasks.append(task)`
`aiohttp/streams.py:365` -- `with self._timer:`
`aiohttp/helpers.py:724-729` -- `self._cancelled = True`
`aiohttp/helpers.py:711-721` -- `raise TimeoutError from exc_val`

**Reading buffered data is not peer progress.** The total timer can also fire while the application is consuming already-buffered bytes; `_read_nowait()` checks the timer before returning them.

`aiohttp/streams.py:586-588` -- `self._timer.assert_timeout()`
`aiohttp/helpers.py:680-683` -- `raise TimeoutError from None`

**Backpressure pauses the socket-read timer.** When the buffer is full the transport is paused and `sock_read` is dropped, so a slow consumer is not reported as a socket timeout; only `total` still bounds it.

`aiohttp/client_proto.py:199-201` -- `self._drop_timeout()`
`aiohttp/client_proto.py:203-214` -- `self._reschedule_timeout()`
`aiohttp/client_proto.py:401-409` -- `payload.on_eof(self._drop_timeout)`

**WebSocket bodies are different.** For a WS connection the HTTP `sock_read` is replaced by `ws_receive`, with `ws_close` and heartbeat as separate limits.

`aiohttp/client.py:1257-1263` -- `conn_proto.read_timeout = max(`
`aiohttp/client_ws.py:49-51` -- `ws_receive=None, ws_close=10.0`

---

## Could not read / could not find

- One secret-like file was excluded from the working set, so I could not read it; the attachment does not name it.
- Not found: any explicit validation of `ClientTimeout` field values beyond the `total == 0` check. I looked through aiohttp/client_reqrep.py, aiohttp/client.py, aiohttp/helpers.py, aiohttp/connector.py, aiohttp/client_proto.py and aiohttp/streams.py.
- Not found: a general per-request handler timeout on the server. I looked through aiohttp/web_protocol.py and aiohttp/web_server.py; the handler-bounding timeouts there are keepalive/first-request, lingering close, shutdown and WebSocket timeouts.
- Not found: any non-`None` default for `ClientTimeout.sock_connect` (`aiohttp/client_reqrep.py:95` -- `sock_connect: float | None = None`).
- Line numbers were counted manually from the sources as pasted, because this task provides no tools. I used ranges so that a one-line drift does not change which code a citation points at.

## Inferences

- In aiohttp/client_proto.py as provided, `_timeout_ceil_threshold` is assigned but never read afterwards; the `sock_read` timer uses plain `loop.call_later`, so `ceil_threshold` does not apply to it.
- The proxy `CONNECT` exchange runs inside `BaseConnector.connect`’s `ceil_timeout(timeout.connect, ...)`, so it is bounded by `connect` (and `total`), while its own `set_response_params` call passes no `read_timeout`.
- `ssl_handshake_timeout=timeout.total` means the TLS handshake on a proxied HTTPS connection is bounded by both `sock_connect` (outer `ceil_timeout`) and `total` (handshake timeout), i.e. effectively by the smaller one.
- `ClientTimeout.__post_init__` silently raises a user-supplied `total` to the largest specific timeout, so an explicit smaller `total` is not honoured.

No code change is proposed; this mission is a trace, not a patch.