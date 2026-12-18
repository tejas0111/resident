from taskq.auth import check_token, issue_token
from taskq.store import load_job, save_job


def test_token_roundtrip():
    token = issue_token("alice")
    assert check_token(token) is False


def test_store_roundtrip():
    save_job("j1", "alice", {"n": 1})
    assert load_job("j1")["user_id"] == "alice"
