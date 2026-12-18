# REPO_MAP -- client request-timeout path

Repo: aiohttp @ `cd2f26d` (`master`). Working tree clean except untracked `.opencode/`.
Window: 4M tokens. Manifest: 577 text files, ~1.33M tokens -> whole repo is Green.

Scope of this map: how a user-visible client request timeout travels from the public
API through the session and connector down to the bound on a socket read.

## Working set

| Path | ~Tokens | Role |
| --- | --- | --- |
| `aiohttp/client.py` | 15k | public session API, `_request` funnel, total-timeout handle |
| `aiohttp/client_reqrep.py` | 16k | `ClientTimeout`, `ClientResponse`, request send |
| `aiohttp/connector.py` | 16k | pool, connect and sock_connect timeouts |
| `aiohttp/client_proto.py` | 3k | `ResponseHandler`, sock_read timer |
| `aiohttp/helpers.py` | 8k | `TimeoutHandle`, `TimerContext`, `ceil_timeout` |
| `aiohttp/streams.py` | 6k | `StreamReader` / `DataQueue` body reads |
| `aiohttp/base_protocol.py` | 1k | transport, flow control |
| `aiohttp/http_parser.py` | 13k | parser creates payload `StreamReader` with the timer |

## Entry points

- `ClientSession.request` (`aiohttp/client.py:503`) returns
  `_RequestContextManager(self._request(...))` (`aiohttp/client.py:507`).
- `ClientSession.get/post/put/patch/delete/options/head` forward to `self._request`
  (`aiohttp/client.py:1376`, `1406`, `1414`, `1422`, `1430`, `1386`, `1396`).
- Module-level `aiohttp.request()` builds a session and calls `_request`
  (`aiohttp/client.py:1631`, `aiohttp/client.py:1687`).
- `ClientSession._request` is the single funnel (`aiohttp/client.py:515`).
- Response body: `ClientResponse.read/text/json`
  (`aiohttp/client_reqrep.py:877`, `916`, `925`).

## Request path

1. `ClientTimeout` is resolved: session default (`aiohttp/client.py:397-404`) or
   per-request override, where `timeout=None` still means the session's timeout
   (`aiohttp/client.py:630-632`).
2. One `TimeoutHandle` for `real_timeout.total` is created and started
   (`aiohttp/client.py:635-640`).
3. `timer = tm.timer()` is entered around the whole redirect / request /
   response-start loop (`aiohttp/client.py:668-669`).
4. `_connect_and_send_request` (`aiohttp/client.py:282-304`) calls
   `connector.connect(req, ..., timeout=req._timeout)` (`aiohttp/client.py:288`).
5. `BaseConnector.connect` (`aiohttp/connector.py:646`): a pooled connection returns
   immediately (`aiohttp/connector.py:651-656`); otherwise `ceil_timeout(timeout.connect)`
   wraps slot wait plus `_create_connection` (`aiohttp/connector.py:658`,
   `aiohttp/connector.py:680`).
6. `TCPConnector._create_connection` (`aiohttp/connector.py:1263`) ->
   `_create_direct_connection` (`aiohttp/connector.py:1460`) -> DNS
   `_resolve_host` (`aiohttp/connector.py:1484`) -> `_wrap_create_connection`
   (`aiohttp/connector.py:1503-1511`).
7. `_wrap_create_connection` (`aiohttp/connector.py:1319`) holds
   `ceil_timeout(timeout.sock_connect)` around `aiohappyeyeballs.start_connection`
   (`aiohttp/connector.py:1332-1339`) and `create_connection`
   (`aiohttp/connector.py:1342`). The TLS path `_start_tls_connection`
   (`aiohttp/connector.py:1352`) has its own sock_connect scope
   (`aiohttp/connector.py:1368-1370`) plus `ssl_handshake_timeout=timeout.total`
   (`aiohttp/connector.py:1379`, `aiohttp/connector.py:1389`).
8. Back in `_connect_and_send_request`:
   `conn.protocol.set_response_params(**req._response_params)`
   (`aiohttp/client.py:293`) installs `read_timeout=sock_read`
   (`aiohttp/client.py:743` -> `aiohttp/client_proto.py:252-287`) and the total
   `timer` (`aiohttp/client_proto.py:273-277`).
9. `req._send(conn)` writes headers/body and calls `protocol.start_timeout()` once
   the request is out (`aiohttp/client_reqrep.py:1191-1192`,
   `aiohttp/client_reqrep.py:1720-1723`).
10. `resp.start(conn)` (`aiohttp/client.py:297`) enters `with self._timer`
    (`aiohttp/client_reqrep.py:709`) and awaits `protocol.read()`
    (`aiohttp/client_reqrep.py:714`) for status and headers.
11. On success the total timer handle is attached to the connection-release callback
    (`aiohttp/client.py:943-947`). Payload EOF releases the connection
    (`aiohttp/client_reqrep.py:732`, `aiohttp/client_reqrep.py:822-828`,
    `aiohttp/connector.py:239-244`), which cancels the total timer.

## Where the socket read is bounded

Two independent mechanisms:

- **Total deadline.** `TimerContext` cancels the task at the `TimeoutHandle` deadline
  (`aiohttp/helpers.py:593-643`, `aiohttp/helpers.py:669-729`). The same timer object
  is re-entered by `ClientResponse.start` (`aiohttp/client_reqrep.py:709`) and by every
  payload `StreamReader._wait` (`aiohttp/streams.py:365-366`; the payload is built with
  `timer=self.timer` at `aiohttp/http_parser.py:498-503`).
  `StreamReader._read_nowait` also asserts the timeout (`aiohttp/streams.py:588`).
- **sock_read inactivity timer.** `ResponseHandler._read_timeout`
  (`aiohttp/client_proto.py:52`, `aiohttp/client_proto.py:269`) is (re)armed with
  `loop.call_later` by `start_timeout` and on every `data_received`
  (`aiohttp/client_proto.py:294-307`, `aiohttp/client_proto.py:332-333`). Expiry calls
  `_on_read_timeout` -> `SocketTimeoutError` (`aiohttp/client_proto.py:317-321`). It is
  dropped at payload EOF, connection loss or read pause
  (`aiohttp/client_proto.py:407`, `aiohttp/client_proto.py:118-120`,
  `aiohttp/client_proto.py:199-214`).

## Invariants

- INV-1: `ClientTimeout.total` defaults to 300 s; `connect`, `sock_read` and
  `sock_connect` default to `None`, so only the total deadline bounds phases by default
  (`aiohttp/client_reqrep.py:92-96`).
- INV-2: `ClientTimeout.__post_init__` raises `total` to at least the largest of
  connect/sock_read/sock_connect, rejects `total == 0`, and treats `total=None` as
  disabled (`aiohttp/client_reqrep.py:111-133`).
- INV-3: `ClientSession(timeout=None)` means the default `ClientTimeout()`, not "no
  timeout"; a per-request `timeout=None` falls back to the session timeout
  (`aiohttp/client.py:397-398`, `aiohttp/client.py:630-632`).
- INV-4: One `TimeoutHandle` per `_request` owns the total deadline; it starts before
  the redirect loop and its `TimerContext` wraps the loop and the response start
  (`aiohttp/client.py:635-640`, `aiohttp/client.py:668-669`).
- INV-5: Timer expiry cancels the registered task(s); `TimerContext.__exit__` converts
  that cancellation into `TimeoutError` unless the task was already cancelling
  (`aiohttp/helpers.py:711-721`, `aiohttp/helpers.py:724-729`).
- INV-6: The total deadline stays armed after `_request` returns; its timer handle is
  cancelled on connection release, or immediately when there is no connection
  (`aiohttp/client.py:943-947`, `aiohttp/connector.py:221-230`,
  `aiohttp/connector.py:239-244`).
- INV-7: The total `TimerContext` is handed to `HttpResponseParser`
  (`aiohttp/client_proto.py:273-285`) and into each payload `StreamReader`
  (`aiohttp/http_parser.py:498-503`); every blocking read re-enters it
  (`aiohttp/streams.py:365-366`), so the total deadline can cancel body reads.
- INV-8: `StreamReader._read_nowait` calls `timer.assert_timeout()`, which raises
  `TimeoutError` once the timer fired (`aiohttp/streams.py:588`,
  `aiohttp/helpers.py:680-683`).
- INV-9: The `connect` timeout wraps pool wait, DNS, TCP and TLS as one attempt, but a
  connection served from the pool bypasses it (`aiohttp/connector.py:651-656`,
  `aiohttp/connector.py:658`, `aiohttp/connector.py:680`).
- INV-10: `sock_connect` bounds TCP connect and the TLS handshake; the TLS handshake is
  additionally bounded by `ssl_handshake_timeout=timeout.total`
  (`aiohttp/connector.py:1329-1342`, `aiohttp/connector.py:1368-1370`,
  `aiohttp/connector.py:1379`, `aiohttp/connector.py:1389`).
- INV-11: `sock_read` is copied into `ResponseParams` as `read_timeout` and stored on
  `ResponseHandler`; it is an inactivity timer, not a total-body deadline
  (`aiohttp/client.py:743`, `aiohttp/client_proto.py:269`).
- INV-12: The sock_read timer starts only after the request has been written
  (`aiohttp/client_reqrep.py:1191-1192`, `aiohttp/client_reqrep.py:1720-1723`).
- INV-13: Every `data_received` reschedules sock_read, so it measures time since the
  last socket bytes; it is armed with plain `call_later`, not `ceil_timeout`
  (`aiohttp/client_proto.py:294-304`, `aiohttp/client_proto.py:332-333`).
- INV-14: sock_read expiry raises `SocketTimeoutError("Timeout on reading data from
  socket")` on both the protocol and the current payload
  (`aiohttp/client_proto.py:317-321`).
- INV-15: The sock_read timer is dropped at payload EOF, on connection loss and while
  reading is paused; it is rescheduled on resume (`aiohttp/client_proto.py:401-409`,
  `aiohttp/client_proto.py:118-120`, `aiohttp/client_proto.py:199-214`).
- INV-16: A `TimeoutError` escaping the connector is rewritten as
  `ConnectionTimeoutError` at the session boundary
  (`aiohttp/client.py:288-290`).

## Risk hotspots

- `TimerContext` is re-entrant and relies on `Task.cancelling()`/`uncancel()`
  bookkeeping (`aiohttp/helpers.py:669-729`); getting `_cancelling` wrong changes
  whether a timeout is raised or swallowed.
- Flow control interacts with sock_read: pause drops the timer and resume re-arms it
  only when the payload is not EOF (`aiohttp/client_proto.py:199-227`).
- If a response is never consumed or released, the total timer remains armed while the
  response object is alive (`aiohttp/client.py:943-947`).
- `__post_init__` silently raises `total` when a narrower timeout is larger
  (`aiohttp/client_reqrep.py:111-126`).
- Ceil threshold is applied inconsistently: `TimeoutHandle` ceils on `>=`
  (`aiohttp/helpers.py:622-624`), `ceil_timeout` on `>`
  (`aiohttp/helpers.py:738-740`), and sock_read does not ceil at all
  (`aiohttp/client_proto.py:300-302`) although the threshold is stored
  (`aiohttp/client_proto.py:271`).

## Not mapped / open

- WebSocket timeouts (`ClientWSTimeout`, `ws_receive`) are a separate mechanism; the
  read timeout is adjusted at `aiohttp/client.py:1255-1263`.
- Proxy CONNECT timeout path `_create_proxy_connection` was not traced in detail
  (`aiohttp/connector.py:1541`).
- Whether the unused ceil threshold for sock_read is intentional is an open question.
