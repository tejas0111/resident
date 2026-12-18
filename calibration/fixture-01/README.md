# taskq

A tiny job service used as a calibration target.

- Retries: 3 by default (see `taskq/config.py`)
- Tokens expire after one hour.
- `python run.py` starts one job.
- `python -m pytest` runs the tests.
