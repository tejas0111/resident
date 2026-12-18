I did not use tools; everything below comes from the provided working set. The working set contains no client transport code (`aiohttp/client.py`, `connector.py`, `client_reqrep.py`, `streams.py`), so only the outer part of the lifecycle can be cited. I say "not found" where the chain leaves the material I can actually read.

# 1. Hops of the client timeout lifecycle (as supported by the working set)

1. **Public API call, per-request timeout.**
   `tests/test_client_functional.py:1205` `await client.get("/", timeout=aiohttp.ClientTimeout(total=0.01))`

2. **Session-level default timeout.** A `ClientSession` carries a default `ClientTimeout`.
   `tests/test_client_session.py:1415` `async def test_client_session_timeout_default_args() -> None:`
   `tests/test_client_session.py:1417` `assert session1.timeout == client.ClientTimeout(total=5 * 60)`

3. **Per-request timeout is passed through the same call path.**
   `tests/test_client_functional.py:1290` `async with client.put("/", data=gen_payload(), timeout=timeout) as resp:`

4. **`ClientTimeout` construction / normalisation.** The constructor derives `total` from the more specific bounds.
   `tests/test_client_session.py:1428` `timeout = client.ClientTimeout(sock_read=600)`
   `tests/test_client_session.py:1429` `assert timeout.total == 600`

5. **Connector-level timeout configuration.** `TCPConnector` owns timeout-related state, and a supplied connector's value takes precedence over the `ClientSession` argument.
   `tests/test_client_session.py:390` `custom_conn = TCPConnector(ssl_shutdown_timeout=2.0)`
   `tests/test_client_session.py:400` `session.connector._ssl_shutdown_timeout == 2.0`

6. **Next hop: not found.** The path from the connector into the connection/protocol and then to the socket read is not present in the working set, so I cannot cite it. The files that would contain it (`aiohttp/connector.py`, `aiohttp/client_proto.py`, `aiohttp/streams.py`, `aiohttp/client.py`) were not retrieved. (Inference, not citable: that is where the `sock_read` timer would be armed around a read.)

# 2. Places a timeout value is accepted or applied without visible validation

- **`total` is silently raised to match a larger `sock_read`** (normalisation, not a range check).
  `tests/test_client_session.py:1428` `timeout = client.ClientTimeout(sock_read=600)`
- **`total` becomes the maximum of `connect`, `sock_connect`, `sock_read`.**
  `tests/test_client_session.py:1440` `timeout = client.ClientTimeout(connect=10, sock_connect=700, sock_read=400)`
- **A per-request `timeout=` object is accepted and applied directly.**
  `tests/test_client_functional.py:1205` `await client.get("/", timeout=aiohttp.ClientTimeout(total=0.01))`
- **`ssl_shutdown_timeout` is accepted at session level despite being deprecated, with only a warning.**
  `tests/test_client_session.py:374` `async with ClientSession(ssl_shutdown_timeout=1.0) as session:`
- **`None` is accepted for the same timeout.**
  `tests/test_client_session.py:382` `async with ClientSession(ssl_shutdown_timeout=None) as session:`

**Not found:** any check that a timeout is positive, finite, or within a range. I looked through every retrieved chunk of the five working-set files. Whether such validation exists elsewhere in the repository cannot be determined from this working set.

# 3. Server-side timeouts configured separately from the client timeout

**Not found.** I looked in all five retrieved files (`THREAT_MODEL.md`, `tests/test_client_session.py`, `tests/test_client_functional.py`, `tests/test_tracing.py`, `docs/old-logo.svg`). No server-side timeout parameter (for example a keep-alive, lingering, or server read timeout) appears in them. The `THREAT_MODEL.md` chunks discuss server body-size limits rather than timeouts. Inference: aiohttp does have server-side timeout settings elsewhere in the repository, but I cannot cite them from this working set.

# 4. One request hangs while reading the response body

**Governing timeout:** `sock_read` when it is set; `total` otherwise (the latter is an inference from `ClientTimeout` semantics, since the resolution code is not in the working set).

The read timeout is applied per read, not as a deadline for the whole body:
`tests/test_client_functional.py:1242` `# The read timeout should apply per read, not to the whole response.`
`tests/test_client_functional.py:1243` `timeout = aiohttp.ClientTimeout(sock_read=0.2)`

A body read that stalls raises `asyncio.TimeoutError`:
`tests/test_client_functional.py:1267` `timeout = aiohttp.ClientTimeout(sock_read=0.2)`
`tests/test_client_functional.py:1272` `with pytest.raises(asyncio.TimeoutError):`
`tests/test_client_functional.py:1273` `await resp.content.read()`

The overall deadline is also enforced for the whole request:
`tests/test_client_functional.py:1204` `with pytest.raises(asyncio.TimeoutError):`

A slow upload does not trigger the read timeout while writing is still in progress:
`tests/test_client_functional.py:1288` `timeout = aiohttp.ClientTimeout(total=None, sock_read=0.1)`
`tests/test_client_functional.py:1291` `result = await resp.read()  # Should not trigger a read timeout.`

**Where it is enforced:** the read-timeout handle lives on the connection/protocol, not on the response object (inference from the pooled-connection test comment):
`tests/test_client_functional.py:1298` `# Reading the buffered body of a completed response must not re-arm the`
`tests/test_client_functional.py:1319` `# The pooled connection must carry no read-timeout handle, otherwise`

The exact code that arms and cancels that handle is **not found** in the working set.

# Could not read / could not find

- Could not read the core client transport modules; they are not in the working set.
- Could not find the socket-level read bound, the `ClientRequest`/`ClientResponse` hop, or the connector-to-protocol hop.
- Could not find any server-side timeout configuration or its validation.
- Could not find any range/positivity validation for timeout values.
- `docs/old-logo.svg` was read; it is an SVG icon and contains nothing relevant to timeouts.

# Patch plan

No change is required: this request is a read-only trace. If the goal were to make the lifecycle fully traceable from documentation, a minimal plan would be to add the missing transport files to the retrieval set and then document the hop table in the client section of `THREAT_MODEL.md`; no code edit is implied by the evidence above.