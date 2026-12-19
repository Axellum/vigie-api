- **The last answer of 22 sources survives a restart**: the warnings, avalanche bulletins, storms, tsunami messages, pollens,
  sargassum and nuclear notices of sources with no second provider are kept in `vigie.db` (`collector_kept`) after each new read,
  and read back only when the source fails with nothing in memory, as after a deployment: the answer is then served `stale`, with
  `fetched_age_s` counted from its read, up to 6 hours (36 h for the avalanche bulletins, 48 h for the pollens and the sargassum,
  7 days for the ASNR notices), instead of `unavailable` or a 503. A national warning copy gives way to MeteoAlarm when MeteoAlarm
  answers. No key that names a position is ever written. `VIGIE_KEPT_ANSWERS=0` turns it off (ADR 0099).
