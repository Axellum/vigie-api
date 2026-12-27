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
   So have 6 beaches of the mainland and Corsica a review found (Saint-Jean-de-Luz, Cherbourg, the bay of Paimpol, Piantarella), and 115 more (one of them in Martinique) seen when the bathing sites were looked at (point 6), beside them or within 500 m of one in calm water: the mouth of the Trieux, of the Gironde, of the Aven, the strait of
   Fromentine, the roadstead of Toulon, harbours and closed coves. The 975 other `open` beaches of the mainland and Corsica, without a bathing site beside them, were looked at last: 161 of them were taken out, and 25 beaches near them that have a site beside them (see below).
   The 362 are listed in `tools/build_beaches_ski_areas.py` (`CALM_ON_THE_PHOTOGRAPH`) and have no answer. A new `open` beach is to be looked at in the same way: nothing stops it but this line.
5. `GET /v1/beaches/tides` gives a curve to the `open` beaches only. The website, the card and the released app show the waves of a beach with its tide and neither without it, so they need no new version.
   For the same reason a `sheltered` beach has no tide, even near a gauge: it would bring back the waves of the ocean.
6. **The bathing sites have an answer of their own** (`exposure` of `GET /v1/sea/places` and of the places of `GET /v1/sea/communes`). It was that of the beach beside the site, and 569 of the 2,054 sites have no beach within 300 m, Le Tréport among them.
   Now it is that of the beach beside when it has one, else that of the same rule asked at the site itself; nothing when the two contradict each other. The file is `app/data/bathing-exposures.json` (`tools/build_bathing_exposures.py`).
   Where the rule cannot tell at the site and the beach beside is `open`, the site is `open` (all looked at).
   Every site called `open` was looked at on the aerial photographs, the mainland included, whether the answer is its own or that of the beach. Those that have calm water, or may have it, are listed in the tools (the site, or the beach beside it) and have no answer.
   A new `open` that comes from the rule alone is left out of the file until somebody has looked at it. One that comes from a beach is not: that is the beach's own answer, and the tool does not stop there.

## What was checked

The 3,194 beaches by the sea of the catalogue:

| coast | `open` | `sheltered` | no answer |
|---|---|---|---|
| Channel and North Sea, to the Mont-Saint-Michel | 94 | 0 | 28 |
| Brittany | 552 | 73 | 420 |
| Loire-Atlantique and Vendée | 245 | 0 | 56 |
| Charente-Maritime and Aquitaine | 178 | 35 | 109 |
| Mediterranean | 423 | 23 | 229 |
| Corsica | 172 | 1 | 62 |
| West Indies | 138 | 1 | 111 |
| French Guiana | 17 | 0 | 1 |
| La Réunion | 12 | 0 | 15 |
| Mayotte | 0 | 0 | 196 |
| Saint-Pierre-et-Miquelon | 1 | 0 | 2 |
| **all** | **1,832** | **133** | **1,229** |

The rule was written before anything was counted, then changed three times after looking at the results: the reefs were added; a beach is not called `sheltered` when an open shore is within 500 m (a pool behind a bar of sand, at the mouth of the Gironde); and
a review found lagoons of the West Indies, La Réunion and Mayotte called `open`, seen from beyond their reef, and a few shores in the mouth of an estuary, which led to points 3 and 4 and from 30 degrees to 45.

With the rule as it is, 48 beaches of mainland France and Corsica drawn at random, none of them looked at before, were judged on aerial photographs and a map before reading the answer. Of the 30 `open` ones, 25 were judged open and 5 could be argued
either way, none sheltered. Of the 8 `sheltered` ones, 7 were judged sheltered and one arguable. Of the 10 without an answer, 2 were judged open and one sheltered.

The bathing sites, by what the beach beside them said before point 6:

| beach beside | sites | now `open` | now `sheltered` | now no answer |
|---|---|---|---|---|
| `open` | 1,074 | 957 | 0 | 117 |
| `sheltered` | 66 | 0 | 66 | 0 |
| no answer | 345 | 16 | 2 | 327 |
| none within 300 m | 569 | 391 | 34 | 144 |
| **all** | **2,054** | **1,364** | **102** | **588** |

The rule was first tried on 72 sites of the mainland and Corsica drawn at random, judged on the photograph before reading the answer. Of its 50 `open` ones, 44 were judged open, 5 arguable and one sheltered: a basin of sea water behind a dyke at La Bernerie-en-Retz.
Its 14 `sheltered` ones were judged sheltered. One mistake in fifty was too many, so all of its 493 `open` answers without an `open` beach beside were looked at, and 79 were taken out, more than half of them overseas.
A review then found sheltered sites among those that take their answer from the beach: Loguivy in the mouth of the Trieux, Fromentine behind Noirmoutier. The 1,001 of the mainland and Corsica were looked at too, and 72 were taken out with their beach, the arguable ones included.
A second review found beaches still `open` beside those: the beaches within 500 m of one in calm water were looked at, and 43 more taken out, 10 sites with them.
The 975 `open` beaches of the mainland and Corsica without a site beside them were then looked at: 139 taken out. To know what one reading is worth, 120 of the 975 drawn at random were read again by a second reader, without the names nor the first answers.
The two agree on 106: 97 open, 9 to take out. Of the 14 others, the second reader kept 6 the first had taken out; they stay out. They doubted 7 the first had kept, and called one sheltered, at the bottom of the bay of the Mont-Saint-Michel. The 8 were taken out, with 9 of the same kind beside them.
Then the `open` beaches and sites within 500 m of all those were looked at again, and 25 more beaches and 7 more sites taken out; 32 sites lost their answer in all. A review read some 170 of the beaches left: it found none clearly sheltered, and 5 that could be argued over, taken out as well.
What the draw says of the beaches left: the second reader disputed 8 of the 105 the first had kept. At that rate some 55 of the 719 still `open` that were not in the draw could be disputed (about 30 to 100, at 95 %), and about 7 of them be plainly sheltered (1 to nearly 40): the draw is small.
It says nothing of the other `open` beaches, those beside a bathing site or overseas, nor of the sites, read by one reader: a few arguable ones may remain there too. All the readers are language models, on images of about 3 to 17 metres a pixel.

## Consequences

- 1,362 beaches by the sea have no tide and no waves on the maps any more. Among them are beaches that do face the sea: coves with a narrow view, and all of Mayotte, inside its reef. Nothing is shown rather than something doubtful.
- A cove, or a beach in the mouth of an estuary, may still be `open` and calmer than the waves shown.
- The limit is the one at high water: a bank that dries at low tide closes nothing.
- The Home Assistant card takes a beach without a tide for one of a lake: a place of the user's own within 1 km of a beach without an answer loses its waves and its tide too.
