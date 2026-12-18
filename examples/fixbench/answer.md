# Root cause

The crash is at **`aiohttp/connector.py:772`**:

- `aiohttp/connector.py:772` `            if proto.is_connected() and t1 - t0 <= self._keepalive_timeout:`

`self._keepalive_timeout` is `None`, and `t1 - t0` is a `float`, hence `TypeError: '<=' not supported between instances of 'float' and 'NoneType'`.

`None` is an accepted, documented-by-signature value, not a default:

- `aiohttp/connector.py:331` `        keepalive_timeout: _SENTINEL | None | float = sentinel,`
- `aiohttp/connector.py:339` `            if keepalive_timeout is not None and keepalive_timeout is not sentinel:` (the `force_close` check explicitly allows `None`)
- `aiohttp/connector.py:344` `            if keepalive_timeout is sentinel:`
- `aiohttp/connector.py:345` `                keepalive_timeout = 15.0` (only the sentinel gets the default)

## Every place in the source that treats it as a number

I searched `aiohttp/connector.py` for both `keepalive_timeout` and `_keepalive_timeout`; these are the numeric uses:

1. **Stored as if it were a float**  
   `aiohttp/connector.py:367` `        self._keepalive_timeout = cast(float, keepalive_timeout)`  
   `cast()` is a type-checker aid only; at runtime `None` is stored unchanged (inference from `typing.cast` semantics).

2. **Subtracted in `BaseConnector._cleanup`**  
   `aiohttp/connector.py:468` `        timeout = self._keepalive_timeout`  
   `aiohttp/connector.py:472` `            deadline = now - timeout`  
   If `_cleanup()` runs with `None`, this raises `TypeError: unsupported operand type(s) for -: 'float' and 'NoneType'`. The comparison at `aiohttp/connector.py:476` `                    if proto.is_connected() and use_time - deadline >= 0:` depends on that deadline.

3. **Compared in `BaseConnector._get`**  
   `aiohttp/connector.py:772` `            if proto.is_connected() and t1 - t0 <= self._keepalive_timeout:`  
   This is the reported crash.

Two further sites pass the value to `helpers.weakref_handle`, which does not do arithmetic directly on it here:

- `aiohttp/connector.py:490-496` (`self._cleanup_handle = helpers.weakref_handle( ... timeout ... )`)
- `aiohttp/connector.py:861-867` (`self._cleanup_handle = helpers.weakref_handle( ... self._keepalive_timeout ... )`)

Inference: `weakref_handle` is written for `timeout: float | None` and returns no timer for `None`, so these two sites do not crash. I could not map `aiohttp/helpers.py` to a line number without tooling, so I do not cite one.

# Minimal fix

## Patch plan

1. Stop claiming the stored value is always a `float`.
2. In `_cleanup`, treat `None` as “no expiry” (an infinitely old deadline), while still reclaiming disconnected transports.
3. In `_get`, skip the age comparison when the timeout is `None`, so the pooled connection is reused.

No tests are changed.

## Source being changed

- `aiohttp/connector.py:367` `        self._keepalive_timeout = cast(float, keepalive_timeout)`
- `aiohttp/connector.py:472` `            deadline = now - timeout`
- `aiohttp/connector.py:772` `            if proto.is_connected() and t1 - t0 <= self._keepalive_timeout:`

## Patch

```diff
--- a/aiohttp/connector.py
+++ b/aiohttp/connector.py
@@ -367 +367 @@
-        self._keepalive_timeout = cast(float, keepalive_timeout)
+        self._keepalive_timeout = cast("float | None", keepalive_timeout)
@@ -472 +472,4 @@
-            deadline = now - timeout
+            # None disables the keep-alive timeout: nothing expires by age,
+            # only transports that are already dead are reclaimed below.
+            deadline = float("-inf") if timeout is None else now - timeout
@@ -772 +772,4 @@
-            if proto.is_connected() and t1 - t0 <= self._keepalive_timeout:
+            if proto.is_connected() and (
+                self._keepalive_timeout is None
+                or t1 - t0 <= self._keepalive_timeout
+            ):
```

With this patch the reproducer’s `_get()` returns the pooled `Connection` instead of raising, so `connection.close()` and `await conn.close()` can proceed.

I deliberately did **not** normalize `None` to `float("inf")` in the constructor: inference from the source at `aiohttp/connector.py:490-496` and `aiohttp/connector.py:861-867` is that an infinite value would later reach `ceil()` inside `weakref_handle`, and `math.ceil(float("inf"))` raises `OverflowError`.

# Intended behavior when `keepalive_timeout` is `None`

**Fact:** `None` is a legal value (`aiohttp/connector.py:331`, `aiohttp/connector.py:339`), and it is not the sentinel that selects the 15-second default (`aiohttp/connector.py:344-345`).

**Inference:** `None` means *no keep-alive timeout*: pooled connections never expire by age and are reused whenever `proto.is_connected()` is true. The evidence is that `_release` still pools the connection (`aiohttp/connector.py:858` `        self._conns[key].append((protocol, monotonic()))`) and, for `None`, `weakref_handle` schedules no cleanup timer; nothing in the code closes the connection on release. It is not “disable keep-alive” — that is what `force_close=True` does. The reproducer itself supports this reading: it calls `connection.close()` on the result of `_get()`, which only works if `_get()` returns the connection rather than discarding it as expired.

# Not verified

- I could not execute the reproducer or the tests: tools are disabled for this request. The patch is derived from the attached source only.
- Line numbers were counted manually from the attached `aiohttp/connector.py` snapshot; `aiohttp/helpers.py` was not line-mapped.