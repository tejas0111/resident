# Client request-timeout lifecycle (aiohttp 4.0.0a2.dev0)

No change is needed for this mission, so no patch is proposed. Everything below is read from the working set; inferences are marked.

## 1. Hop chain: public API → session → connector → socket read

**1. Public API.** The verb helpers return a context manager around `ClientSession._request`:

- `aiohttp/client.py:1375-1383` `hdrs.METH_GET, url, allow_redirects=allow_redirects, **kwargs`
- `aiohttp/client.py:502-506` `return _RequestContextManager(self._request(method, url, **kwargs))`
- `aiohttp/client.py:1630-1688` `timeout=kwargs.pop("timeout", sentinel),` (the module-level `aiohttp.request()` builds a `ClientSession` the same way)

**2. Session default and its only check.**

- `aiohttp/client.py:363` `timeout: _SENTINEL | ClientTimeout | None = sentinel,`
- `aiohttp/client.py:397-398` `if timeout is sentinel or timeout is None:` / `timeout = ClientTimeout()`
- `aiohttp/client.py:399-403` `if not isinstance(timeout, ClientTimeout):`
- `aiohttp/client.py:404` `self._timeout = timeout`
- `aiohttp/client.py:1476` `return self._timeout`

**3. Per-request selection and the total timer.** `_request` picks the effective timeout, creates a `TimeoutHandle` for `total`, and enters a `TimerContext` around the whole redirect/retry loop:

- `aiohttp/client.py:535` `timeout: ClientTimeout | _SENTINEL | None = sentinel,`
- `aiohttp/client.py:549-550` `to use the existing timeouts by setting timeout to None.`
- `aiohttp/client.py:629-631` `real_timeout = (`
- `aiohttp/client.py:634-638` `tm = TimeoutHandle(`
- `aiohttp/client.py:639` `handle = tm.start()`
- `aiohttp/client.py:667-668` `timer = tm.timer()` / `with timer:`
- `aiohttp/client.py:673` `while True:`

**4. Into the response parameters and the request object.**

- `aiohttp/client.py:737-748` `response_params: ResponseParams = {`
- `aiohttp/client.py:742` `"read_timeout": real_timeout.sock_read,`
- `aiohttp/client.py:744` `"timeout_ceil_threshold": self._connector._timeout_ceil_threshold,`
- `aiohttp/client.py:766-767` `timer=timer,` / `timeout=real_timeout,`
- `aiohttp/client_reqrep.py:1301` `self._timeout = timeout`
- `aiohttp/client_reqrep.py:1327` `return self._timeout`

**5. Middleware chain → connector.** The default handler connects and sends:

- `aiohttp/client.py:282` `async def _connect_and_send_request(req: ClientRequest) -> ClientResponse:`
- `aiohttp/client.py:288` `conn = await connector.connect(req, traces=req._traces, timeout=req._timeout)`
- `aiohttp/connector.py:645` `self, req: ClientRequest, traces: list["Trace"], timeout: "ClientTimeout"`
- `aiohttp/connector.py:656` `async with ceil_timeout(timeout.connect, timeout.ceil_threshold):`
- `aiohttp/connector.py:678` `proto = await self._create_connection(req, traces, timeout)`

Note that a pooled connection returns before the `connect` ceiling is entered (`aiohttp/connector.py:648-654`), and waiting for a pool slot happens inside it (`aiohttp/connector.py:657-658`).

**6. Connection establishment.** DNS runs under `connect`; the TCP/TLS/unix/pipe work is under `sock_connect`, except the TLS handshake itself, which is bounded by `total`:

- `aiohttp/connector.py:1502` `transp, proto = await self._wrap_create_connection(`
- `aiohttp/connector.py:1328-1330` `async with ceil_timeout(` / `timeout.sock_connect, ceil_threshold=timeout.ceil_threshold` / `):`
- `aiohttp/connector.py:1367-1369` `async with ceil_timeout(` / `timeout.sock_connect, ceil_threshold=timeout.ceil_threshold`
- `aiohttp/connector.py:1378` `ssl_handshake_timeout=timeout.total,`
- `aiohttp/connector.py:1580` `resp = await proxy_resp.start(conn)` (proxy CONNECT)
- `aiohttp/connector.py:1606-1612` `return await self._start_tls_connection(`
- `aiohttp/connector.py:1662-1663` `async with ceil_timeout(` / `timeout.sock_connect, ceil_threshold=timeout.ceil_threshold` (Unix)
- `aiohttp/connector.py:1729-1730` `async with ceil_timeout(` / `timeout.sock_connect, ceil_threshold=timeout.ceil_threshold` (named pipe)

**7. Send the request and arm the socket-read timer.** For a bodyless request `_send` arms it directly; with a body it is armed after the body is written:

- `aiohttp/client_reqrep.py:1123` `async def _send(self, conn: "Connection") -> ClientResponse:`
- `aiohttp/client_reqrep.py:1192` `protocol.start_timeout()`
- `aiohttp/client_reqrep.py:1723` `protocol.start_timeout()`
- `aiohttp/client_proto.py:306-307` `def start_timeout(self) -> None:` / `self._reschedule_timeout()`

**8. Read the response headers under the total timer.**

- `aiohttp/client.py:293` `conn.protocol.set_response_params(**req._response_params)`
- `aiohttp/client_proto.py:273-277` `self._parser = HttpResponseParser(` … `timer=timer,`
- `aiohttp/client_reqrep.py:709` `with self._timer:`
- `aiohttp/client_reqrep.py:714` `message, payload = await protocol.read()  # type: ignore[union-attr]`
- `aiohttp/client_reqrep.py:732` `payload.on_eof(self._response_eof)`

**9. Where the socket read is bounded.** The read itself is an asyncio transport read; aiohttp imposes an inactivity timer on the protocol:

- `aiohttp/client_proto.py:259` `read_timeout: float | None = None,`
- `aiohttp/client_proto.py:269` `self._read_timeout = read_timeout`
- `aiohttp/client_proto.py:294-304` `def _reschedule_timeout(self) -> None:` … `self._read_timeout_handle = self._loop.call_later(` / `timeout, self._on_read_timeout`
- `aiohttp/client_proto.py:317-321` `def _on_read_timeout(self) -> None:` / `exc = SocketTimeoutError("Timeout on reading data from socket")`
- `aiohttp/client_proto.py:332-333` `if data:` / `self._reschedule_timeout()`
- `aiohttp/client_proto.py:407` `payload.on_eof(self._drop_timeout)`
- `aiohttp/client_proto.py:200-201` `super().pause_reading()` / `self._drop_timeout()`

**10. Reading the body under the total timer.** The body is a `StreamReader`; its waits are wrapped in the same `TimerContext`, and its synchronous reads assert that the timer has not fired:

- `aiohttp/client_reqrep.py:881` `self._body = await self.content.read()`
- `aiohttp/client_reqrep.py:890` `await self._wait_released()  # Underlying connection released`
- `aiohttp/streams.py:135` `self._timer = TimerNoop() if timer is None else timer`
- `aiohttp/streams.py:365-366` `with self._timer:` / `await waiter`
- `aiohttp/streams.py:588` `self._timer.assert_timeout()`
- `aiohttp/helpers.py:685-696` `def __enter__(self) -> BaseTimerContext:` … `raise TimeoutError from None`
- `aiohttp/helpers.py:701-722` `def __exit__(` … `raise TimeoutError from exc_val`
- `aiohttp/helpers.py:724-729` `def timeout(self) -> None:` / `for task in set(self._tasks):` / `task.cancel()`
- `aiohttp/helpers.py:637-642` `def __call__(self) -> None:` (the scheduled deadline invokes the registered callbacks)

**11. Release cancels the total deadline.** Once the body is consumed the connection is released and the deadline handle is cancelled:

- `aiohttp/client.py:941-946` `if handle is not None:` / `resp.connection.add_callback(handle.cancel)`
- `aiohttp/client_reqrep.py:822-828` `def _release_connection(self) -> None:` … `self._connection.release()`

**Inference:** the hand-off of the same timer object from the parser to the payload `StreamReader` is not directly cited above; it follows from the parser receiving `timer` (`aiohttp/client_proto.py:273-277`) and `StreamReader` storing the timer it is given (`aiohttp/streams.py:135`).

## 2. Places a timeout value is accepted or applied without validation

1. **`ClientTimeout` is a plain dataclass with no type/range checks.** Only `total == 0` is rejected; `ceil_threshold` is never checked, and negative or `None`-coerced values pass:
   - `aiohttp/client_reqrep.py:90-96` `total: float | None = 5 * 60  # 5 minute default timeout`
   - `aiohttp/client_reqrep.py:111-116` `if self.total is None:` / `return` (no normalization at all in that case)
   - `aiohttp/client_reqrep.py:117-126` `object.__setattr__(` … `self.sock_connect or 0,`
   - `aiohttp/client_reqrep.py:128-133` `if self.total == 0:` / `"total timeout must be a positive number or None to disable, "`

2. **Session-level check is `isinstance` only**, so a `ClientTimeout` holding garbage still passes:
   - `aiohttp/client.py:399-403` `if not isinstance(timeout, ClientTimeout):`

3. **Per-request timeout is duck-typed**, with no `isinstance` check; a non-`ClientTimeout` fails later with `AttributeError` when `.total`, `.ceil_threshold` or `.sock_read` is read:
   - `aiohttp/client.py:629-638` `real_timeout = (` … `ceil_threshold=real_timeout.ceil_threshold,`

4. **`timeout=None` silently means “use the session/default”, not “disable”**, which is a subtle semantic rather than a validation:
   - `aiohttp/client.py:549-550` `to use the existing timeouts by setting timeout to None.`

5. **`TimeoutHandle` accepts any value and treats non-positive as “no timeout”**; there is no type or positivity check:
   - `aiohttp/helpers.py:619-627` `def start(self) -> asyncio.TimerHandle | None:` … `return self._loop.call_at(when, self.__call__)`

6. **`ceil_timeout` accepts any threshold and silently disables on `delay <= 0`**:
   - `aiohttp/helpers.py:732-741` `def ceil_timeout(delay: float | None, ceil_threshold: float = 5) -> asyncio.Timeout:` / `if delay is None or delay <= 0:`

7. **Connector keep-alive and ceiling threshold are not validated**; only the `force_close` conflict is checked:
   - `aiohttp/connector.py:325-335` `if keepalive_timeout is sentinel:` / `keepalive_timeout = 15.0` … `self._timeout_ceil_threshold = timeout_ceil_threshold`

8. **`connect` / `sock_connect` are applied directly** to `ceil_timeout`:
   - `aiohttp/connector.py:656` `async with ceil_timeout(timeout.connect, timeout.ceil_threshold):`
   - `aiohttp/connector.py:1328-1330` `async with ceil_timeout(` / `timeout.sock_connect, ceil_threshold=timeout.ceil_threshold`

9. **TLS handshake is bounded by `total`, not by `sock_connect`**, with the value passed straight to asyncio:
   - `aiohttp/connector.py:1378` `ssl_handshake_timeout=timeout.total,`
   - **Inference:** with `total=None` asyncio falls back to its own default handshake timeout, so `None` does not disable this one.

10. **`read_timeout` is stored raw and non-positive values silently disable the socket timer** (`if timeout:`):
    - `aiohttp/client_proto.py:269` `self._read_timeout = read_timeout`
    - `aiohttp/client_proto.py:294-304` `def _reschedule_timeout(self) -> None:` … `if timeout:`
    - `aiohttp/client_proto.py:313-315` `def read_timeout(self, read_timeout: float | None) -> None:` / `self._read_timeout = read_timeout`

11. **`ClientWSTimeout` has no validation**, and the deprecated float form is wrapped without checks:
    - `aiohttp/client_ws.py:43-46` `ws_receive: float | None = None` / `ws_close: float | None = None`
    - `aiohttp/client.py:1108-1119` `if isinstance(timeout, ClientWSTimeout):` … `ws_timeout = ClientWSTimeout(ws_close=timeout)`
    - `aiohttp/client.py:1256-1262` `if ws_timeout.ws_receive is None:` … `conn_proto.read_timeout = max(`

12. **Server-side ceiling threshold is coerced and errors swallowed**:
    - `aiohttp/web_protocol.py:295-299` `self._timeout_ceil_threshold = float(timeout_ceil_threshold)` / `except (TypeError, ValueError):` / `pass`

13. **`run_app()` knobs and the server WebSocket knobs are passed through unchecked**:
    - `aiohttp/web.py:437-438` `shutdown_timeout: float = 60.0,` / `keepalive_timeout: float = 75.0,`
    - `aiohttp/web_ws.py:97-98` `timeout: float = 10.0,` / `receive_timeout: float | None = None,`

14. **`ssl_shutdown_timeout`** is a timeout accepted (with only a deprecation warning) without range validation:
    - `aiohttp/connector.py:1059-1068` `if ssl_shutdown_timeout is sentinel:` … `self._ssl_shutdown_timeout = ssl_shutdown_timeout`

## 3. Server-side timeouts configured separately from the client one

1. **Idle keep-alive / first-request deadline.** Default 3630 s in the handler, 75 s from `run_app`, armed at connection start and re-armed after each request:
   - `aiohttp/web_protocol.py:230` `keepalive_timeout: float = 3630,`
   - `aiohttp/web_protocol.py:283` `self._keepalive_timeout = keepalive_timeout`
   - `aiohttp/web_protocol.py:420-423` `close_time = loop.time() + self._keepalive_timeout` / `self._keepalive_handle = loop.call_at(close_time, self._process_keepalive)`
   - `aiohttp/web_protocol.py:670-685` `def _process_keepalive(self) -> None:` … `self.force_close()`
   - `aiohttp/web_protocol.py:877-884` `close_time = loop.time() + keepalive_timeout`
   - `aiohttp/web.py:438` `keepalive_timeout: float = 75.0,`
   - `aiohttp/web.py:472` `keepalive_timeout=keepalive_timeout,`

2. **Lingering close after a response while the request body is still unread.** Default 10 s:
   - `aiohttp/web_protocol.py:239` `lingering_time: float = 10.0,`
   - `aiohttp/web_protocol.py:284` `self._lingering_time = float(lingering_time)`
   - `aiohttp/web_protocol.py:841` `async with ceil_timeout(end_t - now):`

3. **Graceful shutdown wait.** 60 s at the `run_app` level, 15 s inside the handler:
   - `aiohttp/web.py:437` `shutdown_timeout: float = 60.0,`
   - `aiohttp/web.py:471` `shutdown_timeout=shutdown_timeout,`
   - `aiohttp/web_protocol.py:365` `async def shutdown(self, timeout: float | None = 15.0) -> None:`
   - `aiohttp/web_protocol.py:383` `async with ceil_timeout(timeout):`
   - `aiohttp/web_protocol.py:391` `async with ceil_timeout(timeout):`

4. **Server-side ceiling threshold** (used for keep-alive, lingering and shutdown scheduling), independent of `ClientTimeout.ceil_threshold`:
   - `aiohttp/web_protocol.py:242` `timeout_ceil_threshold: float = 5,`
   - `aiohttp/web_protocol.py:295-299` `self._timeout_ceil_threshold = float(timeout_ceil_threshold)`

5. **Server WebSocket close/receive timeouts and heartbeat**:
   - `aiohttp/web_ws.py:97-98` `timeout: float = 10.0,` / `receive_timeout: float | None = None,`

6. **OS TCP keep-alive** (kernel timers, not a Python timeout), enabled with the rest of the server handler:
   - `aiohttp/web_protocol.py:411-412` `if self._tcp_keepalive:` / `tcp_keepalive(real_transport)`
   - `aiohttp/tcp_helpers.py:15` `sock.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)`

7. **Inference:** the server's TLS handshake timeout is asyncio's default, because no `ssl_handshake_timeout` is passed when creating the server (see the `create_server` call in `aiohttp/web_runner.py`, which passes only `sock`, `ssl`, `backlog`, `reuse_address`, `reuse_port`).

Client-side timers that are also separate from `ClientTimeout`:
- `aiohttp/connector.py:333` `keepalive_timeout = 15.0` (idle pooled connection), applied at `aiohttp/connector.py:760-761` `self._keepalive_timeout is None or t1 - t0 <= self._keepalive_timeout`
- `aiohttp/client_ws.py:49-51` `DEFAULT_WS_CLIENT_TIMEOUT: Final[ClientWSTimeout] = ClientWSTimeout(` / `ws_receive=None, ws_close=10.0`

## 4. One request hangs while reading the response body

Both timers are live, but they mean different things:

- **The idle socket read is governed by `sock_read`** (when set). Every received byte re-arms it, and it is dropped at EOF, on pause, and on close:
  - `aiohttp/client_proto.py:294-304` `self._read_timeout_handle = self._loop.call_later(` / `timeout, self._on_read_timeout`
  - `aiohttp/client_proto.py:317-321` `exc = SocketTimeoutError("Timeout on reading data from socket")` / `self.set_exception(exc)` / `set_exception(self._payload, exc)`
  - `aiohttp/client_proto.py:332-333` `if data:` / `self._reschedule_timeout()`
  - `aiohttp/client_proto.py:407` `payload.on_eof(self._drop_timeout)`

- **The overall time spent on the request, including body consumption, is governed by `total`.** The same `TimerContext` is re-entered by the body reader; when the deadline fires it cancels the waiting task and the context converts the cancellation into `TimeoutError`:
  - `aiohttp/streams.py:365-366` `with self._timer:` / `await waiter`
  - `aiohttp/helpers.py:724-729` `for task in set(self._tasks):` / `task.cancel()`
  - `aiohttp/helpers.py:701-722` `if exc_type is asyncio.CancelledError and self._cancelled:` … `raise TimeoutError from exc_val`

**With the defaults (`sock_read=None`, `total=300`), only the total timeout can fire** (`aiohttp/client_reqrep.py:92-95` `total: float | None = 5 * 60  # 5 minute default timeout` and `sock_read: float | None = None`). If `sock_read` is set, a fully stalled peer trips it first; a peer that trickles bytes never trips it, so `total` remains the only upper bound. While the transport is paused for backpressure, `sock_read` is stopped (`aiohttp/client_proto.py:200-201`), so only `total` bounds that period. For a WebSocket body the `ws_receive`/`ws_close` timers take over instead (`aiohttp/client.py:1256-1262`).

## Could not read / not found

- The working set states that 38 files were omitted by `--max-total-tokens` and 1 secret-like file was excluded, so I could not inspect those files at all. Anything they contain (other timeout code or tests) is outside this answer.
- Not found: any dedicated response-body timeout. The only timeout fields are `total`, `connect`, `sock_read`, `sock_connect` and `ceil_threshold`; `response_body_timeout` and friends exist only as commented-out placeholders: `aiohttp/client_reqrep.py:98-104` `# response_body_timeout: Optional[float] = None`.
- Not found: a write/drain timeout of its own. `BaseProtocol._drain_helper` waits on a future with no timer: `aiohttp/base_protocol.py:143-153` `async def _drain_helper(self) -> None:` … `await waiter`. A blocked write is therefore bounded only by the total `TimerContext` (or by the caller cancelling).
- Not found: any socket receive timeout (`SO_RCVTIMEO`). In the files provided, the only socket options aiohttp sets are keep-alive and `TCP_NODELAY`: `aiohttp/tcp_helpers.py:15` `sock.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)` and `aiohttp/tcp_helpers.py:36` `sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, value)`.
- **Inference:** waiting for a `100 Continue` response and waiting in `drain()` are bounded only by the total timeout, because the socket-read timer is not started until after the request body is written (`aiohttp/client_reqrep.py:1684-1688` `await self._continue`, then `aiohttp/client_reqrep.py:1723` `protocol.start_timeout()`).
- **Inference:** the documentation's older statement of a 30-second default `sock_connect` does not match this commit's code, where the default is `None` (`aiohttp/client_reqrep.py:95` `sock_connect: float | None = None`).