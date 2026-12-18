"""In-memory job store."""

from . import config

_JOBS: dict[str, dict] = {}


def save_job(job_id: str, owner: str, payload: dict) -> None:
    _JOBS[job_id] = {
        "job_id": job_id,
        "user_id": owner,
        "payload": payload,
        "retries": config.MAX_RETRIES,
    }


def load_job(job_id: str) -> dict | None:
    return _JOBS.get(job_id)
