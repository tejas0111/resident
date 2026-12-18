# Request-timeout lifecycle trace

**Direct answer.** I could not trace the complete lifecycle from this working set: none of the implementation files on the client timeout path were retrieved, so the chain from `ClientSession` through the connector and response stream down to the bounded socket read cannot be cited hop by hop. What the attachment does prove is the shape of the public API, the fact that the timeout object reaches the connector and the client request, and several observable behaviours (per-read `sock_read`, overall `total`, `None` disabling, a separate connector SSL-shutdown timeout). Everything I can evidence is below, followed by the gaps.

## 1. Hops in order (only those the working set evidences)

1. Public call — `ClientSession.get(...)` is exercised directly.
   - `tests/test_client_session.py:1354` — `await session.get("http://example.com")`

2. Timeout value object — `ClientTimeout` is constructed with `total`, `connect`, `sock_connect` and `sock_read` fields.
   - `tests/test_client_session.py:1440` — `timeout = client.ClientTimeout(connect=10, sock_connect=700, sock_read=400)`

3. Session default — a `ClientSession` carries a `ClientTimeout`, 300 s by default.
   - `tests/test_client_session.py:1415-1417` — `assert session1.timeout == client.ClientTimeout(total=5 * 60)`

4. Defaulting rule — a `sock_read` larger than the default `total` raises `total`.
   - `tests/test_client_session.py:1425-1427` — `A sock_read larger than the default total should raise total to match,`

5. Per-request override — `get`/`put` accept `timeout=` at the call site.
   - `tests/test_client_functional.py:1204-1205` — `await client.get("/", timeout=aiohttp.ClientTimeout(total=0.01))`

6. Session-level value — the test client passes `timeout=` into the session it builds.
   - `tests/test_client_functional.py:1219-1220` — `app, connector=conn, timeout=aiohttp.ClientTimeout(sock_read=0.01)`

7. Client request — the timeout object is stored on the request.
   - `tests/test_client_request.py:148-151` — `assert req.timeout is timeout`

8. Connector entry — `BaseConnector.connect()` receives the timeout object.
   - `tests/test_connector.py:4701` — `with closing(await conn.connect(req, [], ClientTimeout())):`

9. Connector-level timeout — the deprecated SSL-shutdown timeout is configured on the connector, separately from the request timeout.
   - `tests/test_client_session.py:366-368` — `assert session.connector._ssl_shutdown_timeout == 0`

10. Response body read — the timeout surfaces as `asyncio.TimeoutError` while reading content.
    - `tests/test_client_functional.py:1272-1273` — `with pytest.raises(asyncio.TimeoutError):`

11. Socket read — **not found**. No retrieved chunk contains the code that arms, resets or bounds the socket read.

## 2. Where timeout values are accepted or applied

- `ClientTimeout` accepts `None` for `total`.
  - `tests/test_client_functional.py:1288` — `timeout = aiohttp.ClientTimeout(total=None, sock_read=0.1)`

- Sub-second values are accepted for `sock_read`.
  - `tests/test_client_functional.py:1243` — `timeout = aiohttp.ClientTimeout(sock_read=0.2)`

- The only timeout validation visible is at the session boundary, rejecting a value that is not a `ClientTimeout`.
  - `tests/test_client_session.py:1587-1588` — `with pytest.raises(ValueError, match="timeout parameter cannot be .*"):`

- `ssl_shutdown_timeout` accepts `None` at the session.
  - `tests/test_client_session.py:382-384` — `async with ClientSession(ssl_shutdown_timeout=None) as session:`

- `ssl_shutdown_timeout` also accepts a float at the connector.
  - `tests/test_client_session.py:390` — `custom_conn = TCPConnector(ssl_shutdown_timeout=2.0)`

- A custom connector's value wins over the session argument.
  - `tests/test_client_session.py:399-401` — `session.connector._ssl_shutdown_timeout == 2.0`

- Zero was historically mishandled, which implies no upfront range check at the time.
  - `CHANGES.rst:6859` — `Fix 0 being incorrectly treated as an immediate timeout.`

- Small values were historically rounded, again pointing at post-hoc handling rather than validation.
  - `CHANGES.rst:7098` — `Don't ceil timeouts that are smaller than 5 seconds.`

- `None` is applied as “disable timeout logic”.
  - `CHANGES.rst:9275` — `Allow to pass None as a timeout value to disable timeout logic`

- Whether negative values are rejected: **not found** in the working set.

## 3. Server-side timeouts configured separately from the client one

- Server keep-alive is a `web.run_app` parameter.
  - `CHANGES.rst:6765` — `Add keepalive_timeout parameter to web.run_app.`

- Server connection read/write timeouts are a separate layer; the threat model references them but §5.7 itself was not retrieved.
  - `THREAT_MODEL.md:630-631` — `and the connection-level read/write timeouts that`

- WebSocket receive timeout is a separate timer.
  - `CHANGES.rst:8866` — `timeout for websocket to receive complete`

- WebSocket heartbeat is a separate timer.
  - `CHANGES.rst:8868` — `parameter for websocket to automatically send`

- The connector SSL-shutdown timeout is also separate from the request timeout.
  - `tests/test_client_session.py:374-376` — `async with ClientSession(ssl_shutdown_timeout=1.0) as session:`

## 4. If one request hangs while reading the response body

- `sock_read` governs an idle body read: it is a per-read timeout, not a whole-response deadline.
  - `tests/test_client_functional.py:1242-1243` — `# The read timeout should apply per read, not to the whole response.`

- It is reset on every received chunk, so a slowly trickling body can continue indefinitely under `sock_read`.
  - `CHANGES.rst:6980` — `timeout each time data is received`

- A read that receives nothing for longer than `sock_read` raises `asyncio.TimeoutError`.
  - `tests/test_client_functional.py:1266-1267` — `# A timeout of 0.2 seconds should apply per read.`

- `total`, when set, remains the outer cap (inference from the defaulting comment).
  - `tests/test_client_session.py:1425-1427` — `A sock_read larger than the default total should raise total to match,`

- `sock_read` does not bound the upload phase; it starts after writing finishes.
  - `CHANGES.rst:6320` — `timeout to start after writing has finished, avoiding read timeouts caused by an unfinished write.`

- The read-timeout handle lives on the connection and must be cleared before the connection is pooled.
  - `tests/test_client_functional.py:1298-1302` — `sock_read timeout on a connection that has already been released to the`

- **Where it is enforced: not found.** No code in the working set arms or cancels that timer; the only mechanism hint is the pooled-connection handle above.

## 5. Could not read / could not find

I searched every chunk in the attachment. The following are absent:

- The client implementation modules: aiohttp/client.py, aiohttp/client_reqrep.py, aiohttp/connector.py, aiohttp/streams.py, aiohttp/client_proto.py, aiohttp/helpers.py.
- THREAT_MODEL §5.7 “Server connection lifecycle”, which is referenced but not included.
  - `THREAT_MODEL.md:631` — `back-stop slow drips ([§5.7](#57-server-connection-lifecycle)).`
- The `ClientTimeout` reference documentation; the retrieved docs chunk is cookie-related.
- A commit identifier: none is given in the attachment, so “at this commit” cannot be pinned.

## 6. Inferences (not verified against source)

- `total` is the overall request cap and `sock_read` is the inactivity limit between socket reads. This is inferred from the quoted test comments and the `sock_read`-raises-`total` rule.
- `connect` and `sock_connect` bound connection establishment. This is inferred from field names only; no behaviour is shown.
- The read timer is attached to the connection/protocol rather than the response object. This is inferred from the pooled-connection comment.

## 7. Patch plan

No code change is requested by this mission, so there is no patch plan. To complete the trace, the working set would need the client, connector, stream and protocol source files listed in §5.