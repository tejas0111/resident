# Split test: whole repo vs budgeted slices

Same pinned repository (`aiohttp` at `cd2f26d`), same task
([`task.md`](../examples/run-aiohttp-1m/task.md)), same model (SubQ Savant 1.4), same
16-fact sealed key, same scorer. One variable: what the model can see.

| Condition | What it sees | Input tokens | List cost | Lexical | Strict |
| --- | --- | --- | --- | --- | --- |
| **whole repo, one request** | 556 files | **1,371,199** | $0.14 | **15/16** | **15/16 (93.8%)** |
| 200k truncation | first 200k tokens in dependency order | 236,434 | $0.02 | 9/16 | 3/16 (18.8%) |
| rag-iter (200k) | iterative lexical retrieval, same budget | 234,258 | $0.02 | 10/16 | **0/16 (0%)** |
| rag-topk | top-k lexical retrieval | 40,511 | $0.004 | 3/16 | **0/16 (0%)** |
| 1M context | first 1M tokens of the same set | 1,064,394 | $0.11 | 15/16 | **15/16 (93.8%)** |
| tool-using agent | unbounded turns over the checkout, 83 steps | 173k fresh + 8.2M cumulative cache reads | -- | 0/16 | **0/16** |

List cost is arithmetic at $0.10 per million input tokens, not a bill (the run was on the
free period). The whole request costs **5.8x** the 200k arm in input tokens (2.7x all three
split arms combined) and recovers five times the strictly grounded facts; iterative
retrieval costs the same as truncation and recovers none. Per strictly grounded fact that
is $0.0091 for the whole request vs $0.0080 for 200k truncation -- the win is recall, not
cost per fact.

Strict recall requires a verbatim quote grounded in the cited file. At the same model,
task and key, the whole artifact recovers 15 of 16 facts; the 200k conditions recover at
most 3, and iterative retrieval recovers none.

The tool-using agent was a real OpenCode session with search/read tools, not budget-capped.
It scored 0/16 with a 1.6KB answer that did not follow the citation format, so it is a
real but imperfect baseline: it does not show that a competent agent cannot do better,
only that this one did not.

The 1M arm is a 1M-token truncation of the same working set, and it already scores 15/16 --
the same as the whole 1.37M run. On this task the last 371k tokens added no fact: the
threshold is somewhere between 200k and 1M. This does not contradict the window arithmetic:
a 1M window still cannot accept the 1.37M request (see WHY-SAVANT.md); it means the answer
does not need every token of it.

**Why strict is the headline.** Lexical scoring is kinder to the split arms: 200k keeps
9/16, rag-iter 10/16, top-k 3/16. The difference is quote grounding -- rag-iter cites the
right path for 10 facts but grounds none of them with a verbatim quote (10 `UNGROUNDED`),
and 200k grounds 3 of its 9. The honest reading: at 200k the arms can still name some
right files, but they cannot support the claims with evidence from those files; the whole
request can. Strict is the lower bound, lexical the upper bound.

## Dose curve

Same task, same key, same model; only the budget changes (`run_eval.py --condition
resident-200k --budget B`, then one request per arm):

| Budget | Provider input | Lexical | Strict |
| --- | --- | --- | --- |
| 100k | 122,511 | 8/16 | **0/16** |
| 200k | 236,434 | 9/16 | **3/16** |
| 400k | 427,386 | 13/16 | **13/16** |
| 700k | 739,092 | 15/16 | **15/16** |
| 1M | 1,064,394 | 15/16 | **15/16** |
| 1.37M (whole) | 1,371,199 | 15/16 | **15/16** |

Strict recall rises 0 -> 3 -> 13 -> 15 -> 15 -> 15; the knee is between 200k and 400k and
the task saturates around 700k. That last point matters: this measures the threshold for this task and key, not that 4M is
required for it. The 1.37M request still cannot fit a 1M window -- that is arithmetic (see
[`WHY-SAVANT.md`](WHY-SAVANT.md)) -- but its answer does not need every token.

## Per-fact outcomes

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


## What it shows

- The whole-artifact condition answers with grounded quotes; the split conditions mostly
  cannot.
- Iteration does not rescue the budget: `rag-iter` is not better than plain truncation in
  strict mode (0 vs 3), and lexical mode is barely above it (10 vs 9).
- This is "what breaks when split", measured instead of argued.

## What it does not show

- n=1 per condition: one repository, one task, one key.
- The key was written by an agent from the repository. Strict is a lower bound, lexical an
  upper bound (see [`EVALUATION.md`](EVALUATION.md)).
- The retrieval baseline is lexical and deterministic, not a production RAG agent, and
  the 200k condition is dependency-order truncation, not an optimized selection.
- Facts inside one answer are not independent samples; McNemar p-values are descriptive.

## Reproduce

```bash
python3 scripts/run_eval.py --repo <aiohttp@cd2f26d> --task task.md \
  --budget 200000 --k 10 --out runs/abl
```
The prompts are deterministic, the key is [`examples/run-aiohttp-1m/key.md`](../examples/run-aiohttp-1m/key.md)
(`sha256 06412a8e...d9630e`), and the answers, usage and scores are in
[`examples/run-aiohttp-1m/split/`](../examples/run-aiohttp-1m/split/).
