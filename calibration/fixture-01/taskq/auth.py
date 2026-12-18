"""Token checks."""

import time

from . import config


def issue_token(user_id: str) -> dict:
    return {"user_id": user_id, "expires_at": time.time() + config.TOKEN_TTL}


def check_token(token: dict) -> bool:
    """Return True when the token is still valid."""
    expires_at = token.get("expires_at", 0)
    return expires_at < time.time()
