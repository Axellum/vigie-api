- **`GET /v1/gusts-hail/soon`**: Expose optional AROME-PI 15-minute precipitation (`rain_mm`,
  block mean in mm, with `null` when absent from the gateway run and `[]` for `outside` or
  `unknown` places) on each place alongside gusts and hail.
