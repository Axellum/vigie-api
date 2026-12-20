- **Answers kept for a restart, a source taken off the list**: the rows of a source no longer in the list of the sources whose answers
  are kept are deleted the first time a process opens the database. Nothing read them again, and they took the room of the others
  in the table (64 MiB at most), up to refusing their new rows.
