- `/v1/vigilances`: `coverage` has `copy_age_s`, the age of what a source lists when a part of its answer could not be read
  (`stale` with a null `fetched_age_s`), so that a client does not take fresh warnings for an old copy.
