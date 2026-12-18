# Mission

A standalone program crashes against this repository (aiohttp at a pre-fix commit).

```python
import asyncio
from collections import deque
from unittest import mock
import aiohttp
from aiohttp.client_reqrep import ConnectionKey

async def main():
    loop = asyncio.get_running_loop()
    conn = aiohttp.BaseConnector(keepalive_timeout=None)
    key = ConnectionKey("localhost", 80, False, False, None, None)
    proto = mock.Mock(); proto.should_close = False
    conn._conns[key] = deque([(proto, loop.time() - 1000)])
    connection = await conn._get(key, [])
    connection.close()
    await conn.close()

asyncio.run(main())
```

Symptom: `TypeError: '<=' not supported between instances of 'float' and 'NoneType'`.

# What to produce

1. The root cause: every place in the source that assumes `keepalive_timeout` is a number. For each, cite `path:line` and quote the line.
2. The minimal fix, as code (do not change tests).
3. Which behavior is intended when `keepalive_timeout` is `None`.

# Evidence rules

- One citation per line: `path:line`, followed by a verbatim quote in backticks.
- Negative answers must name where you looked.
- Mark inferences as inferences.
