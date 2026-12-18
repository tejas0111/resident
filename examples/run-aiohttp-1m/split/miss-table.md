| # | path | fact | whole | 200k | rag-iter | top-k |
|---|---|---|---|---|---|---|
| F1 | aiohttp/client_reqrep.py | ClientTimeout is a frozen dataclass with total: float | None | COVERED | UNGROUNDED | UNGROUNDED | PATH-MISSING |
| F2 | aiohttp/client.py | ClientSession.__init__ replaces a sentinel or None timeout w | COVERED | COVERED | UNGROUNDED | WEAK |
| F3 | aiohttp/client.py | ClientSession._request builds TimeoutHandle(self._loop, real | COVERED | COVERED | UNGROUNDED | WEAK |
| F4 | aiohttp/helpers.py | TimerContext.timeout cancels every task that entered the con | COVERED | WEAK | WEAK | PATH-MISSING |
| F5 | aiohttp/connector.py | BaseConnector.connect bounds pool acquisition with ceil_time | COVERED | UNGROUNDED | UNGROUNDED | WEAK |
| F6 | aiohttp/connector.py | BaseConnector._resolve_host and _resolve_host_with_throttle  | COVERED | UNGROUNDED | UNGROUNDED | UNGROUNDED |
| F7 | aiohttp/client_proto.py | ClientSession._request puts read_timeout=real_timeout.sock_r | COVERED | PATH-MISSING | WEAK | WEAK |
| F8 | aiohttp/client_proto.py | ResponseHandler._reschedule_timeout arms the read deadline w | COVERED | PATH-MISSING | WEAK | WEAK |
| F9 | aiohttp/client_proto.py | ResponseHandler._on_read_timeout builds SocketTimeoutError(" | COVERED | PATH-MISSING | UNGROUNDED | WEAK |
| F10 | aiohttp/streams.py | A response-body read that hangs is governed by sock_read thr | COVERED | UNGROUNDED | UNGROUNDED | UNGROUNDED |
| F11 | aiohttp/http_parser.py | HttpParser constructs each payload StreamReader with timer=s | PATH-MISSING | WEAK | PATH-MISSING | PATH-MISSING |
| F12 | aiohttp/client_reqrep.py | The only timeout-value validation is ClientTimeout.__post_in | COVERED | UNGROUNDED | UNGROUNDED | PATH-MISSING |
| F13 | aiohttp/web_protocol.py | Server-side timeouts are independent of ClientTimeout: Reque | COVERED | UNGROUNDED | PATH-MISSING | PATH-MISSING |
| F14 | aiohttp/client_ws.py | ClientWSTimeout(ws_receive=None, ws_close=None) is the WebSo | COVERED | WEAK | PATH-MISSING | PATH-MISSING |
| F15 | aiohttp/connector.py | TCPConnector._start_tls_connection passes ssl_handshake_time | COVERED | WEAK | UNGROUNDED | UNGROUNDED |
| F16 | aiohttp/client.py | Passing timeout=None to ClientSession._request does not disa | COVERED | COVERED | UNGROUNDED | WEAK |
