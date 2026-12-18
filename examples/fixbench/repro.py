"""Standalone repro of aiohttp #13757: keepalive_timeout=None must mean "never expires".

Mirrors the maintainer tests added in 48f7b3d20 without needing the pytest plugin stack.
Exit 0 = fixed, exit 1 = the pre-fix crash.
"""

import asyncio
import sys
from collections import deque
from unittest import mock

import aiohttp
from aiohttp.client_reqrep import ConnectionKey


async def main() -> int:
    loop = asyncio.get_running_loop()
    conn = aiohttp.BaseConnector(keepalive_timeout=None)
    key = ConnectionKey("localhost", 80, False, False, None, None)
    try:
        proto = mock.Mock()
        proto.should_close = False
        conn._conns[key] = deque([(proto, loop.time() - 1000)])
        connection = await conn._get(key, [])
        assert connection is not None and connection.protocol is proto, "wrong connection reused"
        connection.close()
        print("OK: a never-expiring connection was reused with keepalive_timeout=None")
        return 0
    except AssertionError as exc:
        print(f"CRASH: {type(exc).__name__}: {exc}")
        return 1
    finally:
        await conn.close()


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
