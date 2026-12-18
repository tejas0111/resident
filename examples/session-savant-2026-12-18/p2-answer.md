I'll start by checking the repository state and whether REPO_MAP.md from the previous session survived.


REPO_MAP.md survived. Let me read it along with the checkpoint from disk.


Now let me re-validate the key claims by re-reading the cited regions. Starting with the two the checkpoint's Next action names specifically.


Line numbers so far match. Let me validate the remaining evidence cites across the other files.


Cites continue to match. Let me check the remaining evidence ranges and simultaneously start the exhaustive timeout inventory the final answer needs.




All checkpoint line cites validated exactly. Now the exhaustive timeout inventory for the final answer.


The grep truncated at 300 hits. Let me pull the remaining timeout sites file by file, starting with client_reqrep.py and the server-side modules.




No `server.py` in this version (it's `web_server.py`/`web_protocol.py`). Let me read the server-side timeout sites and the remaining client timeout sites in detail.




All checkpoint claims re-validated against the tree. Before writing ANSWER.md, let me check what `resident.py verify` expects of it.


Two last spots to verify before writing: the proxy-CONNECT path (checkpoint Q3) and the direct-connection loop.


The proxy CONNECT path builds a bare `ClientRequestBase` — I need to check whether it carries the request timer. This matters for the "hang" answer.




Confirmed a real gap: the proxy CONNECT request is built without the request timer (connector.py:630-636) and its response params set no read_timeout (connector.py:1577-1580). Let me verify `_send` to be sure nothing else arms a timer there.


Need to confirm `ClientRequestBase` has a `_timer` at all (the proxy req is built without one).




One more check on the ceil-threshold question (checkpoint Q1) before I write the answer.


All facts verified. Writing ANSWER.md now.


Now running the checkpoint's verification step: `resident.py verify ANSWER.md --root .`


All 109 citations pass. Let me check what `resident.py check` requires of CHECKPOINT.md before updating it with what I learned.




The check passes. Let me get a measured occupancy for the updated checkpoint rather than guessing.




Measured: 106.8k / 4.19M (2.55%). Updating CHECKPOINT.md with the resolved questions and new findings, then re-running `check`.




Done. `ANSWER.md` is written and verified (109/109 citations), and `CHECKPOINT.md` is updated to Checkpoint 2 (check passes).

## Direct answer

**If one request hangs while reading the response body, which timeout governs?**

Two independent governors exist, and whichever expires first wins:

- **`sock_read`** (if set) is the inactivity timer. It enters the response handler as `read_timeout` (`aiohttp/client.py:743` → `aiohttp/client_proto.py:269`) and is armed with `loop.call_later(sock_read, _on_read_timeout)` (`aiohttp/client_proto.py:294-304`), re-armed on every `data_received` (`aiohttp/client_proto.py:332-333`). Expiry raises `SocketTimeoutError("Timeout on reading data from socket")` on the protocol and payload (`aiohttp/client_proto.py:317-321`).
- **`total`** (default 300 s, `aiohttp/client_reqrep.py:92`) is the wall-clock deadline. Its `TimerContext` wraps the request loop (`aiohttp/client.py:668-669`) and is re-entered by every payload `StreamReader._wait` (`aiohttp/streams.py:365-366`, timer passed at `aiohttp/http_parser.py:498-503`). Expiry cancels the registered task (`aiohttp/helpers.py:724-729`) and surfaces as `TimeoutError` (`aiohttp/helpers.py:711-721`).

With defaults (`sock_read=None`), only `total` governs. With `sock_read` set, it catches a silent socket while `total` still caps cumulative time. With both disabled (`total=None`, `sock_read=None`), a body read can hang forever.

## Other deliverables in ANSWER.md

- **Unvalidated timeouts**: the only range check is `total == 0` (`aiohttp/client_reqrep.py:128-133`); `connect`/`sock_read`/`sock_connect`/`ceil_threshold` are never checked, and helpers silently reinterpret values (`aiohttp/helpers.py:619-627`, `aiohttp/helpers.py:732-734`, `aiohttp/client_proto.py:294-304`). Notably, `ssl_handshake_timeout=timeout.total` (`aiohttp/connector.py:1379`) means `total=None` falls back to asyncio's 60 s default rather than disabling it.
- **Server-side timeouts configured separately**: keep-alive (3630 s, `aiohttp/web_protocol.py:230`), lingering close (10 s, `aiohttp/web_protocol.py:239`), graceful shutdown (60 s, `aiohttp/web_runner.py:318`), per-connection shutdown (15 s, `aiohttp/web_protocol.py:365`), WebSocket close/receive/heartbeat (`aiohttp/web_ws.py:97-101`), and worker keep-alive/graceful shutdown (`aiohttp/worker.py:96`, `aiohttp/worker.py:101`).
- **Checkpoint Q1–Q3 resolved**, including a newly confirmed gap: the proxy CONNECT response has no total timer and no `sock_read` (`aiohttp/connector.py:630-636`, `aiohttp/client_reqrep.py:1097-1114`, `aiohttp/connector.py:1577-1580`), so with defaults that read is unbounded unless `connect` is set.