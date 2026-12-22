- **Answers kept for a restart when the database is locked**: 40 s after a restart, the answers of 14 countries were not kept for
  the next one (`database is locked`), and their waits took nearly every thread of the process. The first pass of the warnings
  archive, which writes every warning in force in one transaction, is the likely holder of the lock (not observed directly). The
  archive now leaves the lock every 250 warnings, one pass at a time, and the kept answers are written one at a time, again a
  little later when the database is locked.
