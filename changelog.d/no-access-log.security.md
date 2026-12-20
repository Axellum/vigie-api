- **Server log**: the image runs uvicorn with `--no-access-log --log-level warning`, so the API writes no line per request,
  nor for a WebSocket that opens, and the positions asked (`lat`, `lon`, `at`) are no longer kept in the log of the container;
  warnings and errors are still written. `scripts/run.ps1` and the READMEs run it the same way (`tests/test_no_access_log.py`).
