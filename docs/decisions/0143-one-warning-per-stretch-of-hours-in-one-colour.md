# 0143. One warning per stretch of hours in one colour

- Status: accepted
- Date: 2026-12-27
- Relates to: [ADR 0036](0036-vigilance-of-the-overseas-territories-from-meteo-france.md), [ADR 0086](0086-home-assistant-vigilance-sensors-for-the-hacf-card.md)

## Context

Météo-France's map gives, for today and tomorrow, the colour of each phenomenon of a department slot by slot. The API made one warning of
it: the strongest colour, from the first coloured slot to the last one. In Seine-Maritime on 2026-11-18, a yellow for the day and an orange
for the next one from 10:00 were served as an orange in force at once. The other way round, an orange lasted as long as the yellow after it.

Measured on 160 maps of November and December 2026 (the archive on data.gouv.fr), hour by hour: 886 hours of a department and a
phenomenon said orange while the map said yellow, and 4 876 said yellow while it said green (a night between two yellow days).

## Decision

One warning per stretch of consecutive hours in one colour, with its own `onset_utc`, `expires_utc` and level. A stretch that a stronger
colour interrupts (yellow, orange, yellow) stays one warning: the stronger one is in force meanwhile. At every hour, the strongest warning
in force is the colour of the map. A colour that no slot dates (the floods never have any) holds for its whole period.

- The first stretch of the strongest colour keeps the `id` the phenomenon always had; the others have the level after it (`…:yellow`,
  `…:yellow-2`).
- Every one of them has all the slots of the phenomenon in `timelaps`: the integration's sensors for the HACF card read them, and give the
  same answer as before, also in an installed version that is older than this.
- The push follows a phenomenon by its strongest warning (`keep_the_strongest`), as before: an orange of tomorrow is pushed at once, once.

## Consequences

- A place can have several warnings of one source and one phenomenon, as it already could with MeteoAlarm. A client that notifies by `id`
  has to tell only the strongest one of a phenomenon; the site does since its own change, which goes online first.
- A client that shows the highest level "until" its end says it of a warning still to come, as it did: it now has the start to say "from".
- The overseas maps, read by another collector, follow the same rule. A colour that is no level there (the phase of a cyclone) is not known to
  be stronger than a red: it interrupts the red instead of standing for it.
