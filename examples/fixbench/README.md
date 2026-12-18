# Fixbench: a real maintainer fix, sealed before the run

Third-party ground truth, not an answer key we wrote.

- **Repository:** `aio-libs/aiohttp`, fix commit `48f7b3d20` (#13757, "Fix crash reusing connections when keepalive_timeout is None"), parent `45520f0c`.
- **Ground truth** (`ground-truth.seal.json`): the constructs the fix touches --
  `BaseConnector.__init__`, `_cleanup`, `_get` -- sealed before the model saw anything.
  The recorded seal `9797bc1e...3303` is the SHA-256 of the JSON payload without the
  file's trailing newline (the file itself is `8b634e9668f826eb...`). Verify:
  `python3 -c "import hashlib;from pathlib import Path;raw=Path('ground-truth.seal.json').read_text();print(hashlib.sha256(raw.rstrip(chr(10)).encode()).hexdigest())"`.
- **RED at the parent:** `repro.py` crashes with `TypeError: '<=' not supported between instances of 'float' and 'NoneType'` (`red.txt`, exit 1).
- **The request:** the whole pre-fix repository packed into one 1.25M-token prompt (`prompt.sha256`), asking for the root cause and every place that assumes `keepalive_timeout` is a number.
- **Provider usage:** 1,318,035 input, 1,561 output, 29,699 reasoning (`usage.json`).
- **The answer** (`answer.md`): cites `aiohttp/connector.py`, names `_cleanup` and `_get`, and explains the `None` case -- 4/4 sealed constructs; 13 citations, 0 bad (`scorecard.json`).
- **GREEN at the fix:** `repro.py` prints `OK: a never-expiring connection was reused with keepalive_timeout=None` (`green.txt`, exit 0).

## What it shows

A whole-repo workflow can localize a real maintainer bug at >1M tokens, with the ground truth sealed in advance and the outcome executable.

## What it does not show

n=1, one fix, one repository. **Public fix, contamination not excluded:** the commit is
public, the parent tree was packed with its tests included (the suite hints at the area),
and the model may have seen aiohttp in training. A held-out check (a synthetic defect in a
small repo, or a fix merged after the model's cutoff) is the next step.
