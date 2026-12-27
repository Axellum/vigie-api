# 0084. Home Assistant card: a Surf page and a Beach page, over the sea floor of ADR 0083

- Status: accepted
- Date: 2026-12-15
- Number: given by `scripts/prochain_adr.py` on 2026-12-15, reserved in the state file of the project the same day.
- Extends [ADR 0083](0083-sea-floor-profiles-of-the-surf-spots-from-litto3d.md) (the profiles of the sea floor, until now only data in
  the repository). The Sea page of the card is left as it is.

## Context

The Sea page of the card answers "can I go in the water": the tide, the water, the verdicts of the activities. It says nothing of what a
surfer reads on the sea (the angle of the swell, where it breaks, how the tide changes it) nor of what a walker reads on the sand
(how much is left, what the weather will be at five, what comes after tomorrow). Since ADR 0083 the repository holds a real profile of
the sea floor for 145 spots of Nouvelle-Aquitaine, but no endpoint served it and no screen drew it.

## Decision

1. **Two new pages, the Sea page stays.** *Surf*, a technical sheet: the round (the line of the beach, the arrows of the swell and of the
   wind), the note of the hour, the swell against the axis of the beach and the wind against the shore, the sea floor in section with the
   place where a wave of the hour breaks, what the profile says, the next hours and days. *Beach*, a sheet for everybody: the sea in a
   word, the water, the weather now, the sand left by the tide, the tiles (baïnes, lifeguards, water quality, sun, UV, rain, fishing), the
   tide of the day, the weather and the sea to come. Both show the state of now and the forecasts, sea and weather. Both are listed
   after Sea in `pages`, available where Sea is, and read the same beach and the same chips.
2. **A route that serves the profile**: `GET /v1/surf/spots/{id}/seabed`, from the bundled file (nothing is read at run time),
   cacheable for a day. A known spot outside the survey answers `status: "not_surveyed"` with no profile (not a 404: the spot exists);
   an unknown spot is a 404. The answer repeats the survey date, the vertical reference, the credit of the source and
   `not_for_navigation: true`.
3. **The answer of `vigie/card/beach` grows by three keys** (the integration trims, as before): `outlook` (72 hours: swell height,
   period and direction, swell power, wind, tide, the note), `weather` (the air at the cell of the spot from the same `/v1/point` answer
   as the water: now, 48 hours, 7 days) and `seabed` (the profile and its indicators, kept a day; `null` when the spot is not surveyed or the
   route is missing, as on an older instance). The forecast of the spot is asked for three days instead of two; the Sea page still
   draws its 27 hours.
4. **The breaking point is an estimate and says so.** A wave breaks where the water is about 1.3 times as deep as the wave is high
   (a rule of thumb, nothing observed); the tide of Vigie, relative to the mean level of its model, is laid on the heights of the
   survey (IGN69) as if both were the same level, and the Beach page says that the gap is not worked out. The foot of the dune is read at
   +4 m IGN69, and the sand width runs from it to the waterline. No type of break, no best tide and no board advice is given.
   *Changed on 2026-12-27*: the foot is the first ground at +4 m, going up from the edge of the water, of a rise that goes a metre
   higher (a bump of the beach is not the dune). No width of the sand is said when such a rise stands between the edge of the water and
   the one it has at +1 m: the water is then behind rocks, or in a hollow behind the dune. No distance from the edge is given either to
   waves past ground more than a metre out of the water; a bar less than a metre out of it is crossed.
5. **Never filled in.** A point of the profile without a value stays without one: the section is cut there, a breaking point is
   not drawn across a gap, and a profile that is more than half empty is not drawn at all (the page then says there is no survey for this
   beach and keeps the rest). Outside the 145 spots, nothing is drawn in its place.
   *Changed on 2026-12-27, the drawing the owner chose for the app and the card*: a gap of 50 m at most is joined by a straight line,
   dashed, pale and said "not surveyed" when touched, and the breaking point is looked for across it. Hiding known values, such a line
   is within 0.8 m of the survey nine times in ten (1.5 m over 100 m). A wider gap and what is past the survey stay unknown and are
   hatched. The heights are drawn 5 times larger than the distances for every beach, and the distances start at the edge of the water.
6. **Dated.** The survey is of 2020-2022 and a sand bar moves in days: the pages say "levé 2020-2022" on the drawing and in a note, and
   that neither the breaking point nor the note of Vigie replaces safety advice.

## Consequences

- An instance that does not have the route yet still serves the card: `seabed` is `null`, the Surf page keeps the round, the tiles and
  the hours, the Beach page keeps everything except the sand and the section.
- The card file stays Latin-1 (`\uXXXX` beyond), the online demo is recorded again with the three new keys, and the pages are in the demo.
- Brittany and overseas have no profile: the Surf page has no section there. Whether to add a survey of Brittany is a decision for later.
