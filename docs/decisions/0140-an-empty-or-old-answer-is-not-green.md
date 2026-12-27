# 0140. An empty, incomplete or old answer is not green

- Status: accepted
- Date: 2026-12-27
- Relates to: [ADR 0036](0036-vigilance-of-the-overseas-territories-from-meteo-france.md), [ADR 0099](0099-last-answers-of-sources-kept-for-a-restart.md)

## Context

The clients (the site, the app, the integration, the surf verdicts) say "nothing in force" when a general source of the country is `ok`, or
`stale` for three hours at most. They trust `coverage`, and `coverage` said `ok` for any answer 200 that could be parsed. Played with
recorded answers, each of these gave a green place:

- Météo-France's map with no department, without the department of the place, with colours that cannot be read, or a month old;
- the overseas archive without the map of the territory, or a month old;
- Vigicrues with no section; a document of the DWD, a feed of a national service, that could not be read.

And a national source down for long stayed `stale` without a bound, and MeteoAlarm was asked only once it was `unavailable`.

## Decision

1. **Green is something the source says.** The map of Météo-France names every department, and the coasts that have a strip of their own, in
   green too. One that is absent, or has a colour that cannot be read, is *unread*. A map that tells none is an error. A period that
   is over tells nothing of now. Overseas, a territory with no readable map is `unavailable`; the others stay. An empty Vigicrues is an error.
2. **An incomplete answer** keeps its warnings and is `stale` with a null `fetched_age_s`: the clients already take that for "not known"
   and still show the warnings. For the departments that Météo-France's map leaves out, MeteoAlarm is asked, and only for them. It ends no
   warning in the pushes before the warning's own end. `copy_age_s` says how old what it lists is: incomplete is not old, and a
   notification of the site warns of an old copy only.
3. **A list is as old as its own date.** Not renewed for 24 h (Météo-France, published at 6:00 and 16:00 at least), 48 h (its overseas
   maps, once or twice a day), 36 h (Vigicrues, twice a day) or 6 h (MeteoAlarm, every half hour even when empty; the DWD, every ten minutes), it is `stale`, of that age.
4. **An answer is served a day at most.** Past it, `unavailable` with the age of the last answer: its warnings have been renewed or lifted by then.
5. **MeteoAlarm stands in after three hours** of a national source's silence, not only when nothing of it is left: it is then the more recent of the two.
   When it does not answer either, the old warnings stay, with their age, until the day is over. They stay too when some of MeteoAlarm's copies
   have no shape here (Germany's): at a point, a warning in force would go and nothing would stand in for it. Whenever such copies stand in, that line is
   `stale` with no age: they are listed, and no place is said to be without warning.

## What was read

On 2026-12-27: 96 departments, 25 coasts and France as a whole in the map, never an empty list; overseas maps 5 to 17 hours old, each with one
level at least; Vigicrues 18 hours old; 39 feeds of MeteoAlarm 1 to 32 minutes old. No unreadable item in the feeds of the DWD, SMHI, GeoSphere, MetService,
Vigicrues, MeteoAlarm and the five national services read before MeteoAlarm. KNMI was not read (no key).

## Consequences

- Not bounded by their own date, which was not studied: KNMI, ECCC, MetService, the NWS and the services of the WMO registry. An alert of the NWS that cannot be read is
  still left out without a word.
- A country that MeteoAlarm alone serves is still `ok` when some of its warnings have no shape here (`warnings_not_matchable` counts them): a place there may be
  said to be without warning while one of them is in force.
- Of the 12 services of the WMO registry read by default, Mexico's lists six documents that do not load (Argentina's, 50 at a first read): these
  countries say "not known" instead of "nothing in force" as long as it lasts, and still show their warnings.
- If Météo-France adds or renames a department or a coast, the map tells one less than expected and its area says "not known": the table is to be updated.
