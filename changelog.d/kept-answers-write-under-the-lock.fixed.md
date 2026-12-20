- **Answers kept for a restart, two writers at once**: the size of the table `collector_kept` is read under the write lock
  (`BEGIN IMMEDIATE`), so two writers (two threads, or two processes on one database) can no longer both find room for the last row
  and pass the maximum of the table.
