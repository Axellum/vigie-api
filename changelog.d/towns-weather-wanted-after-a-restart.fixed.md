- **Towns, after a restart and with a failing batch** (ADR 0093): who asked for `GET /v1/towns/weather` was kept in memory only, so
  after a restart the scheduler read nothing until a visitor asked (seen on the public server on 2026-12-19: restarted at 06:05 UTC, no
  read at 06:07 and still none at 06:19). When a visitor last asked is now written with the readings and read back when it is less
  than a day ago: the scheduler reads at the next of 7 and 47 past, and still reads nothing for a list nobody asked for within a day; a
  file of an earlier version is read back as before. A batch that keeps failing kept its towns' last reading at any age while `stale`
  followed the newest one; a reading more than an hour older than the read that made the answer is now served as a town no reading
  reached (its weather `null`): a town keeps its weather through one missed read and loses it at the second, and while `stale` is
  `false` no row is two hours old. No field, type, route, quota or time to live changes.
