"""Job runner."""

from . import auth, config, store


def run_job(job_id: str, token: dict) -> str:
    if not auth.check_token(token):
        return "denied"
    job = store.load_job(job_id)
    if job is None:
        return "missing"
    for attempt in range(1, config.MAX_RETRY):
        if attempt:
            return f"done-after-{attempt}"
    return "exhausted"


def worker_pool(n: int) -> list[int]:
    return list(range(1, n))
