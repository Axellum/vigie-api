- **Daily check of what the instance serves** (`tools/check_served_points.py`, a job of the live-feeds workflow at 05:53 UTC): it
  asks the running instance for 12 witness places (`/v1/point`, web profile), every radar area and `/v1/health`, and fails when a
  block is empty, `null` or `unavailable` although every source behind it is healthy and covers the place, or when a time stopped
  moving (a radar image over 30 minutes old, a run of AROME-PI over 6 hours, a town summary over 2 hours, archives that no longer
  write). A block outside its area is never counted; an empty block whose source is down is reported without failing (the server's
  alerts watch that). Defects already known are listed in `KNOWN`, reported without failing, and reported as gone once fixed. The
  matrix of the places and blocks is in the summary of the run. About 20 requests to the instance, none to a provider.
