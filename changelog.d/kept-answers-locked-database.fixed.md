- **Answers kept for a restart when the database is locked**: after a restart, the first pass of the warnings archive could hold
  the write lock of the database for more than five seconds on a busy disk. The answers of up to 14 countries were then not kept
  for the next restart (`database is locked`), and their waits took every thread of the process. The archive now leaves the lock
  every 250 warnings, and the kept answers are written one at a time, again a little later when the database is locked.
