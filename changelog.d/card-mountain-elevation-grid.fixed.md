- **Home Assistant card, Mountain page**: the weather of a station whose altitude is not a multiple of the instance's grid (50 m by
  default) is drawn again. Since the instance snaps the altitude asked (2 420 m is read at 2 400 m), the integration took its answer
  for one of an instance older than `elevation` and drew no weather; the altitudes of a ski area made it the usual case.
