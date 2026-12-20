- **The counts of the snapshot agree with the hazards it lists when every hazard source is stale**: `global_status` of
  `GET /v1/snapshot` (and `HEAD` fields 6 to 9 of the frame) gave `max_severity` and the counts as unknown while the snapshot listed
  hazards from the last answers of stale sources. They now count those hazards, as the level of `GET /v1/point` already did;
  with no source answering fresh and nothing listed they stay unknown, never an all-clear drawn from old lists. While a source
  answers, nothing changes.
