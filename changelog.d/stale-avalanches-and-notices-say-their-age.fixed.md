- **Avalanche bulletins and nuclear notices served stale say their age**: `/v1/avalanches` (and its `cell_regions`), the `avalanche`
  summary of `/v1/point` and `/v1/nuclear/notices` carry `fetched_age_s` right after `stale` when it is true, as the other sources do;
  a copy kept before a restart (ADR 0099) can be up to 48 hours old. A fresh answer reads as before.
