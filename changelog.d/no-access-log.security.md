- **Server log**: the image runs uvicorn with `--no-access-log`, so the API writes no line per request and the positions
  asked (`lat`, `lon`, `at`) are no longer kept in the log of the container; errors are still written. `scripts/run.ps1` and
  the README run it the same way (`tests/test_no_access_log.py`).
