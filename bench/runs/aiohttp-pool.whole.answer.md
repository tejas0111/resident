# One client connection through aiohttp's connector pool

**Method note.** I answered only from the attached working set and used no tools. The files below are embedded as whole text without line numbers, so every line number is *counted* from the start of the attached file text. Facts are code behaviour backed by a verbatim quote; anything about safety, races or reachability is marked **[inference]**.

---

## 1. Every hop, in order

### Hop 0 — the request object is built

`ClientSession._request` constructs the `ClientRequest` that carries the URL, headers, body, timeout and `ssl` setting.

- `aiohttp/client.py:751-775` `req = self._request_class(`

### Hop 1 — middleware chain ends in the connect-and-send handler

- `aiohttp/client.py:790-791` `resp = await handler(req)`

The innermost handler is `_connect_and_send_request` (or a middleware-wrapped version of it).

- `aiohttp/client.py:282-288` `conn = await connector.connect(req, traces=req._traces, timeout=req._timeout)`

### Hop 2 — the connector computes the pool key and tries the pool first

- `aiohttp/connector.py:650` `key = req.connection_key`
- `aiohttp/connector.py:651` `if (conn := await self._get(key, traces)) is not None:`

The key is the whole identity of the connection: host, port, `is_ssl`, `ssl`, proxy, proxy-headers hash and `server_hostname`.

- `aiohttp/client_reqrep.py:224-233` `class ConnectionKey(NamedTuple):`
- `aiohttp/client_reqrep.py:230` `ssl: SSLContext | bool | Fingerprint`
- `aiohttp/client_reqrep.py:232` `proxy_headers_hash: int | None  # hash(CIMultiDict)`
- `aiohttp/client_reqrep.py:233` `server_hostname: str | None = None`
- `aiohttp/client_reqrep.py:1323-1340` `url.scheme in _SSL_SCHEMES,`

### Hop 3 — keep-alive reuse: pop from the per-key FIFO and re-validate

The pool is a `defaultdict(deque)` per key, deliberately FIFO.

- `aiohttp/connector.py:343-348` `# We use a deque to store connections because it has O(1) popleft()`
- `aiohttp/connector.py:759` `proto, t0 = conns.popleft()`
- `aiohttp/connector.py:762-764` `if proto.is_connected() and (`

If the popped protocol is usable it is moved back into the acquired sets and wrapped in a fresh `Connection` object.

- `aiohttp/connector.py:768-778` `return Connection(self, key, proto, self._loop)`

`is_connected()` is only a point-in-time transport check.

- `aiohttp/client_proto.py:115-116` `return self.transport is not None and not self.transport.is_closing()`

### Hop 4 — no pooled connection: respect limits, maybe wait, then create

- `aiohttp/connector.py:658` `async with ceil_timeout(timeout.connect, timeout.ceil_threshold):`
- `aiohttp/connector.py:659` `if self._available_connections(key) <= 0:`
- `aiohttp/connector.py:660` `await self._wait_for_available_connection(key, traces)`

The limit accounting counts both total and per-host acquired protocols.

- `aiohttp/connector.py:610` `if self._limit and (total_remain := self._limit - len(self._acquired)) <= 0:`

A placeholder occupies the slot during connection establishment, then is swapped for the real protocol.

- `aiohttp/connector.py:680` `proto = await self._create_connection(req, traces, timeout)`
- `aiohttp/connector.py:697-702` `self._acquired.remove(placeholder)`

### Hop 5 — request written, response started

- `aiohttp/client.py:292-295` `conn.protocol.set_response_params(**req._response_params)`
- `aiohttp/client.py:295` `resp = await req._send(conn)`
- `aiohttp/client.py:297` `await resp.start(conn)`

`ClientRequest._send` writes the status line and headers, then starts the body-writer task if there is a body.

- `aiohttp/client_reqrep.py:1161` `await writer.write_headers(status_line, self.headers)`
- `aiohttp/client_reqrep.py:1196` `self._response = self._create_response(task, stream_writer=writer)`

`ClientResponse.start` binds the response to the connection and to the protocol, then reads the first non-1xx response.

- `aiohttp/client_reqrep.py:705-706` `self._connection = connection`
- `aiohttp/client_reqrep.py:713` `message, payload = await protocol.read()  # type: ignore[union-attr]`

It also registers the body-EOF callback, which is the hinge for returning the connection.

- `aiohttp/client_reqrep.py:731` `payload.on_eof(self._response_eof)`

### Hop 6 — body is consumed; EOF callback releases the connection

- `aiohttp/client_reqrep.py:755-766` `self._release_connection()`
- `aiohttp/client_reqrep.py:820-823` `self._connection.release()`

If the request body is still being written, release is deferred to the writer task's completion instead.

- `aiohttp/client_reqrep.py:825-826` `self.__writer.add_done_callback(lambda f: self._release_connection())`

### Hop 7 — `Connection.release()` hands the protocol back to the connector

- `aiohttp/connector.py:239-243` `self._connector._release(self._key, self._protocol)`
- `aiohttp/connector.py:246-248` `return self._protocol is None or not self._protocol.is_connected()`

A forced `close()` passes `should_close=True` instead.

- `aiohttp/connector.py:232-236` `self._connector._release(self._key, self._protocol, should_close=True)`

Proxy CONNECT-tunnel connections are deliberately never pooled.

- `aiohttp/connector.py:261-262` `Do nothing - don't pool or close the connection.`

### Hop 8 — `_release`: either close, or append to the pool and arm the cleanup timer

- `aiohttp/connector.py:817-828` `self._acquired.discard(proto)`
- `aiohttp/connector.py:843` `if self._force_close or should_close or protocol.should_close:`
- `aiohttp/connector.py:850` `self._conns[key].append((protocol, monotonic()))`
- `aiohttp/connector.py:852-858` `if self._cleanup_handle is None:`

### Hop 9 — idle expiry / discard by the cleanup timer

- `aiohttp/connector.py:455-462` `deadline = now - timeout`
- `aiohttp/connector.py:466` `if proto.is_connected() and use_time - deadline >= 0:`
- `aiohttp/connector.py:470` `proto.close()`

The default keep-alive is 15 s, and the timer is rescheduled only while something remains pooled.

- `aiohttp/connector.py:332-333` `keepalive_timeout = 15.0`
- `aiohttp/connector.py:479-486` `if self._conns:`

Broken SSL transports collected on discard are aborted later.

- `aiohttp/connector.py:488-498` `for transport in self._cleanup_closed_transports:`

### Hop 10 — final teardown when the session/connector closes

- `aiohttp/connector.py:518` `waiters = self._close_immediately(abort_ssl=abort_ssl)`
- `aiohttp/connector.py:546-555` `for data in self._conns.values():`
- `aiohttp/connector.py:579-580` `self._conns.clear()`

An unclosed `Connection` also forces a `should_close` release from its finalizer.

- `aiohttp/connector.py:192-200` `self._connector._release(self._key, self._protocol, should_close=True)`

---

## 2. Conditions that make a pooled connection unusable, and where they are checked

### Closed / disconnected transport
- `aiohttp/connector.py:762` `if proto.is_connected() and (`
- `aiohttp/client_proto.py:115-116` `return self.transport is not None and not self.transport.is_closing()`
- `aiohttp/connector.py:466` `if proto.is_connected() and use_time - deadline >= 0:`

The same condition discards it on pop (close path) and on idle cleanup.

- `aiohttp/connector.py:780-785` `transport = proto.transport`

### Expired keep-alive
- `aiohttp/connector.py:763` `self._keepalive_timeout is None or t1 - t0 <= self._keepalive_timeout`

With `keepalive_timeout=None` a pooled connection never expires by age.

- `aiohttp/connector.py:456-458` `timeout = self._keepalive_timeout`

### SSL / TLS mismatch
There is no per-pop certificate re-check. The protection is that the pool key contains the TLS configuration, so a connection created under a different SSL context, fingerprint, SNI name or proxy can never be popped for this request.

- `aiohttp/client_reqrep.py:225` `# the key should contain an information about used proxy / TLS`
- `aiohttp/connector.py:754` `if (conns := self._conns.get(key)) is None:`

Certificate-fingerprint mismatch is checked at connection establishment, not reuse.

- `aiohttp/client_reqrep.py:207-209` `raise ServerFingerprintMismatch(self._fingerprint, got, host, port)`

### Protocol error / poisoned protocol
`ResponseHandler.should_close` aggregates every poisoned-state marker.

- `aiohttp/client_proto.py:83-92` `or (self._payload is not None and not self._payload.is_eof())`

It is consulted when the connection is released, not when it is acquired.

- `aiohttp/connector.py:843` `if self._force_close or should_close or protocol.should_close:`

A parser error closes the transport and sets an exception immediately.

- `aiohttp/client_proto.py:366-372` `self.transport.close()`
- `aiohttp/client_proto.py:384` `self.set_exception(exc, underlying_exc)`

A lost connection latches `_should_close`.

- `aiohttp/client_proto.py:185` `self._should_close = True`

### Force-close and upgrades
- `aiohttp/connector.py:424-427` `return self._force_close`
- `aiohttp/client_proto.py:87` `or self._upgraded`

An upgraded (WebSocket) response is never released by the response-EOF path.

- `aiohttp/client_reqrep.py:760-762` `if protocol is not None and protocol.upgraded:`

---

## 3. Per-connection state trusted again on the next request without re-validation

1. **Transport liveness.** Only `transport is not None and not is_closing()` is checked.
   - `aiohttp/client_proto.py:115-116` `return self.transport is not None and not self.transport.is_closing()`
   - `aiohttp/connector.py:762` `if proto.is_connected() and (`

   **[inference]** This does not prove the peer is alive: a peer FIN or half-close may not be reflected until the loop processes it. The trust is safe-ish because a later read/write failure tears the connection down, but the first request on a half-dead connection can fail. While pooled, `sock_read` is not armed at all (see item 6), so nothing detects staleness before reuse.

2. **Keep-alive age `t0`.**
   - `aiohttp/connector.py:850` `self._conns[key].append((protocol, monotonic()))`
   - `aiohttp/connector.py:763` `self._keepalive_timeout is None or t1 - t0 <= self._keepalive_timeout`

   **[inference]** Safe: it uses a monotonic clock, and the idle timer is the only thing that needs to trust it.

3. **`_should_close`, `_exception`, `_buffer`, `_tail`, `_upgraded`.** These are all part of `should_close`, but that property is evaluated only at release.
   - `aiohttp/client_proto.py:83-92` `or (self._payload is not None and not self._payload.is_eof())`
   - `aiohttp/connector.py:843` `if self._force_close or should_close or protocol.should_close:`

   Nothing in the acquisition predicate re-checks them.
   - `aiohttp/connector.py:762-764` `if proto.is_connected() and (`

   **[inference]** This is the weakest link. A peer that sends an extra complete response, or a partial response, while the connection sits idle can make `_buffer`/`_payload` non-empty *after* the release check. The next request would then pop the connection and `ClientResponse.start` would read the stale message instead of its own response. It is not exploitable by a conforming origin, but it is an unvalidated trust. A `should_close` check at acquisition would close such a connection (see the patch plan below).

4. **HTTP parser state.** The same `HttpResponseParser` instance serves every response on the connection.
   - `aiohttp/client_proto.py:366` `messages, upgraded, tail = self._parser.feed_data(data)`

   **[inference]** Safe by design: the parser is explicitly per-message (lines and singleton-header tracking are reset at message boundaries), and a response is only pooled after its payload reached EOF. The parser's configuration (`lax` mode, size limits) is intentionally reused.

5. **TLS session, peer certificate, SNI, proxy identity.** These are trusted from the original handshake; nothing re-validates them on reuse.
   - `aiohttp/client_reqrep.py:230` `ssl: SSLContext | bool | Fingerprint`
   - `aiohttp/client_reqrep.py:1334` `url.scheme in _SSL_SCHEMES,`
   - `aiohttp/connector.py:754` `if (conns := self._conns.get(key)) is None:`

   **[inference]** Safe within the keep-alive window: key equality prevents cross-configuration reuse, and certificate expiry/revocation during a 15-second idle window is negligible. It would not be safe if the keep-alive were unbounded.

6. **Read timeout configuration.** The timer handle is dropped on release and re-armed on new data.
   - `aiohttp/client_proto.py:291` `self._read_timeout_handle.cancel()`
   - `aiohttp/client_proto.py:333` `self._reschedule_timeout()`
   - `aiohttp/client_proto.py:407` `payload.on_eof(self._drop_timeout)`

   **[inference]** Safe: it is client-side policy, not peer state, and is re-scheduled from the current configuration.

7. **Proxy credentials are *not* trusted.** The proxy auth header is rebuilt for every request that reuses a proxy connection.
   - `aiohttp/connector.py:654-655` `self._update_proxy_auth_header_and_build_proxy_req(req)`

---

## 4. What happens to a connection put back while its response body is still being read

Short answer: if the body has **not** reached EOF, it is **closed, not pooled**. If the body **has** reached EOF but the application has not consumed the buffered bytes yet, it **is** pooled and may serve the next request; that is the normal keep-alive case.

- The release path checks the payload's EOF state through `should_close`.
  - `aiohttp/client_proto.py:83-92` `or (self._payload is not None and not self._payload.is_eof())`
  - `aiohttp/connector.py:843` `if self._force_close or should_close or protocol.should_close:`

- So `_release` takes the close branch: the transport is closed and the protocol is never appended to `_conns`.
  - `aiohttp/connector.py:844-848` `transport = protocol.transport`

- The usual trigger is `ClientResponse.release()` (or leaving `async with`), which first marks the still-open body stream as closed.
  - `aiohttp/client_reqrep.py:785-792` `self._release_connection()`
  - `aiohttp/client_reqrep.py:845-850` `set_exception(content, _CONNECTION_CLOSED_EXCEPTION)`

  **[inference]** A task blocked reading that body is woken with `ClientConnectionError("Connection closed")`, and any unread bytes are lost with the connection; the next request opens a fresh connection.

- If the request body is still being written, release is postponed until the writer finishes, so the connection is not pooled mid-upload either.
  - `aiohttp/client_reqrep.py:825-826` `self.__writer.add_done_callback(lambda f: self._release_connection())`

- If the body was fully received (`is_eof()` true) but not yet read by the application, the EOF callback has already released the connection to the pool.
  - `aiohttp/client_reqrep.py:755-766` `self._release_connection()`

  **[inference]** This is safe: the wire is at a message boundary, the unread bytes live in the old `StreamReader`, and the old response's `_connection` is already `None`, so a later `release()`/`close()` on it is a no-op. The connection is reused for the next request while the old body is still being consumed.

- For an upgraded connection (WebSocket) the EOF path returns before releasing, so it is never pooled as an HTTP connection.
  - `aiohttp/client_reqrep.py:760-762` `if protocol is not None and protocol.upgraded:`

- `__del__` of an unclosed response releases with the same `should_close` semantics.
  - `aiohttp/client_reqrep.py:636-638` `self._connection.release()`

---

## 5. Hardening (inference; minimal patch plan, nothing was changed)

**[inference]** The one gap found is that post-release poisoning of a pooled protocol is not re-checked at acquisition.

1. In `_get`'s reuse predicate, require the protocol not be poisoned as well as connected and fresh.
   - `aiohttp/connector.py:762-764` `if proto.is_connected() and (`
2. Let the existing discard path handle it: close the transport and drop it from the pool instead of returning it.
   - `aiohttp/connector.py:780-785` `transport = proto.transport`
3. No API change is involved; a healthy pooled connection has `should_close == False` (it was checked before pooling), so only a connection that received bytes or an error after release is affected.

I did not edit anything.

---

## 6. Could not read / not found

- **Not present in the working set:** the generated Cython WebSocket reader (`aiohttp/_websocket/reader_c.py`); only its `.pxd` is included. It is not needed for the connector-pool trace.
- **Exact line numbers are manual counts** of the attached text; I could not run a tool to verify them because the request forbids tool use.
- **Not found:** no per-pop re-check of `protocol.should_close` in the pool path; I looked at the pool pop predicate.
  - `aiohttp/connector.py:762-764` `if proto.is_connected() and (`
- **Not found:** no certificate or TLS re-validation on pooled reuse; the only TLS identity check is the key lookup.
  - `aiohttp/connector.py:754` `if (conns := self._conns.get(key)) is None:`
- **Not found:** no `sock_read` timer is kept armed while a connection is idle in the pool; the timeout handle is dropped when the payload ends.
  - `aiohttp/client_proto.py:407` `payload.on_eof(self._drop_timeout)`