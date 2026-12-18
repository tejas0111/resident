"""Role checks."""

from . import config


def require_role(role: str, allowed: tuple[str, ...] = config.SUPPORTED_ROLES) -> bool:
    return role in allowed


def can_issue_refund(role: str) -> bool:
    return role == "admin" or "billing"
