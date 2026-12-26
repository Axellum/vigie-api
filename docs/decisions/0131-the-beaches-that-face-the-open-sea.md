# 0131. The beaches that face the open sea

- Status: proposed
- Date: 2026-12-26
- Relates to: [ADR 0049](0049-beaches-and-ski-areas-of-france.md), [ADR 0095](0095-beaches-and-ski-areas-of-france-in-the-towns-list.md), [ADR 0105](0105-tides-fes2022b-and-refmar-harmonics.md)

## Context

A beach of France within 1 km of the coastline is a `sea` beach. The coastline also goes around the marine lake of Hossegor, the bay of Arcachon, the lagoons of the Mediterranean and the rias of Brittany: the beaches there
were given the tide of the ocean outside, and the maps showed its waves with it. The surf of Hossegor was shown on its lake.

## Decision

1. The catalogue of the beaches of France says `exposure`: `open` (it faces the open sea), `sheltered`, or nothing when neither is sure. The other countries have none.
2. It is worked out **from the shape of the coast**, never from the name: the IGN's land and sea limit at high water, already read for `water`. From the water in front of the beach one looks every 5 degrees. A look is clear when it goes 20 km without land and
   meets the wide sea (the water reached from offshore without a passage narrower than 3 km) within 10 km. 45 degrees of clear looks: `open`. No look that meets the wide sea: `sheltered`. The rest has no answer. The whole rule is in `tools/beach_exposure.py`.
3. **A reef closes a look** (`natural=reef` of OpenStreetMap: the West Indies, La Réunion, Mayotte). One looks from the water between the beach and the reef, and as far as the clear look goes: Mayotte's barrier is more than 10 km away
   in places. A beach only reefs close has no answer.
4. **The shape of the coast does not tell everything.** OpenStreetMap misses many reefs, and a look goes out between two breakwaters. Every beach overseas the rule called `open` was looked at on the IGN's aerial photographs: 55 of 224 have calm water, or may have it.
   So have 6 beaches of the mainland and Corsica a review found (Saint-Jean-de-Luz, Cherbourg, the bay of Paimpol, Piantarella); the others there were not all looked at. The 61 are listed in `tools/build_beaches_ski_areas.py`
   (`CALM_ON_THE_PHOTOGRAPH`) and have no answer. A new beach overseas is to be looked at in the same way.
5. `GET /v1/beaches/tides` gives a curve to the `open` beaches only. The website, the card and the released app show the waves of a beach with its tide and neither without it, so they need no new version.
   For the same reason a `sheltered` beach has no tide, even near a gauge: it would bring back the waves of the ocean.
6. **The bathing sites have an answer of their own** (`exposure` of `GET /v1/sea/places` and of the places of `GET /v1/sea/communes`). It was that of the beach beside the site, and 569 of the 2,054 sites have no beach within 300 m, Le Tréport among them.
   Now it is that of the beach beside when it has one, else that of the same rule asked at the site itself; nothing when the two contradict each other. The file is `app/data/bathing-exposures.json` (`tools/build_bathing_exposures.py`).
   Every site the rule alone called `open` was looked at on the aerial photographs, the mainland included. Those that have calm water, or may have it, are listed in the tool and have no answer. A new one is left out of the file until somebody has looked at it.

## What was checked

The 3,194 beaches by the sea of the catalogue:

| coast | `open` | `sheltered` | no answer |
|---|---|---|---|
| Channel and North Sea | 138 | 10 | 25 |
| Brittany | 653 | 63 | 251 |
| Vendée and Loire | 297 | 0 | 56 |
| Charente and Aquitaine | 190 | 35 | 72 |
| Mediterranean | 496 | 23 | 156 |
| Corsica | 190 | 1 | 44 |
| West Indies | 139 | 1 | 110 |
| French Guiana | 17 | 0 | 1 |
| La Réunion | 12 | 0 | 15 |
| Mayotte | 0 | 0 | 196 |
| Saint-Pierre-et-Miquelon | 1 | 0 | 2 |
| **all** | **2,133** | **133** | **928** |

The rule was written before anything was counted, then changed three times after looking at the results: the reefs were added; a beach is not called `sheltered` when an open shore is within 500 m (a pool behind a bar of sand, at the mouth of the Gironde); and
a review found lagoons of the West Indies, La Réunion and Mayotte called `open`, seen from beyond their reef, and a few shores in the mouth of an estuary, which led to points 3 and 4 and from 30 degrees to 45.

With the rule as it is, 48 beaches of mainland France and Corsica drawn at random, none of them looked at before, were judged on aerial photographs and a map before reading the answer. Of the 30 `open` ones, 25 were judged open and 5 could be argued
either way, none sheltered. Of the 8 `sheltered` ones, 7 were judged sheltered and one arguable. Of the 10 without an answer, 2 were judged open and one sheltered.

The bathing sites, by what the beach beside them says:

| beach beside | sites | now `open` | now `sheltered` | now no answer |
|---|---|---|---|---|
| `open` | 1,074 | 1,065 | 0 | 9 |
| `sheltered` | 66 | 0 | 66 | 0 |
| no answer | 345 | 18 | 2 | 325 |
| none within 300 m | 569 | 397 | 34 | 138 |
| **all** | **2,054** | **1,480** | **102** | **472** |

The rule was first tried on 72 sites of the mainland and Corsica drawn at random, judged on the photograph before reading the answer. Of its 50 `open` ones, 44 were judged open, 5 arguable and one sheltered: a basin of sea water behind a dyke at La Bernerie-en-Retz.
Its 14 `sheltered` ones were judged sheltered. One mistake in fifty was too many, so all of its 493 `open` answers without an `open` beach beside were looked at, and 78 were taken out, more than half of them overseas. The 9 sites that lose their answer are in a harbour,
a basin or a closed cove although the beach beside faces the sea. The photographs were read by one reader.

## Consequences

- 1,061 beaches by the sea have no tide and no waves on the maps any more. Among them are beaches that do face the sea: coves with a narrow view, and all of Mayotte, inside its reef. Nothing is shown rather than something doubtful.
- A cove, or a beach in the mouth of an estuary, may still be `open` and calmer than the waves shown.
- The limit is the one at high water: a bank that dries at low tide closes nothing.
- The Home Assistant card takes a beach without a tide for one of a lake: a place of the user's own within 1 km of a beach without an answer loses its waves and its tide too.
