from taskq.api import handle
from taskq.auth import issue_token

if __name__ == "__main__":
    token = issue_token("alice")
    print(handle("job-1", token, {"n": 1}))
