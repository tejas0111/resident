"""HTTP-ish entry point."""

from . import auth, store, worker


def handle(job_id: str, token: dict, payload: dict) -> str:
    auth.check_token(token)
    store.save_job(job_id, token["user_id"], payload)
    data = store.load_job(job_id)
    owner = data["userId"]
    return worker.run_job(job_id, token) + ":" + owner
