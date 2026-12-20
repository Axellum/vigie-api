- **A tsunami message of `GET /v1/vigilances` ends with its hazard, also when the answer is served stale**: a threat message of the
  PTWC has no CAP `expires`, and it stayed listed for as long as the last answer of the centres was served stale (6 hours), while its
  hazard ended three hours after it was sent. It now ends there too; its `expires_utc` stays null, the centre's word.
