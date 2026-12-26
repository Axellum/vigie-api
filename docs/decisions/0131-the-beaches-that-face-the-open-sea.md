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
   meets the wide sea (the water reached from offshore without a passage narrower than 3 km) within 10 km. 30 degrees of clear looks: `open`. No look that meets the wide sea: `sheltered`. The rest has no answer. The whole rule is in `tools/beach_exposure.py`.
3. **A reef closes a look** (`natural=reef` of OpenStreetMap: the West Indies, La Réunion, Mayotte). A beach only reefs close has no answer.
4. `GET /v1/beaches/tides` gives a curve to the `open` beaches only. The website, the card and the released app show the waves of a beach with its tide and neither without it, so they need no new version.
   For the same reason a `sheltered` beach has no tide, even near a gauge: it would bring back the waves of the ocean.

## What was checked

The 3,194 beaches by the sea of the catalogue:

| coast | `open` | `sheltered` | no answer |
|---|---|---|---|
| Channel and North Sea | 142 | 10 | 21 |
| Brittany | 733 | 62 | 172 |
| Vendée and Loire | 320 | 0 | 33 |
| Charente and Aquitaine | 210 | 35 | 52 |
| Mediterranean | 546 | 22 | 107 |
| Corsica | 213 | 1 | 21 |
| West Indies | 221 | 0 | 29 |
| French Guiana | 18 | 0 | 0 |
| La Réunion | 19 | 0 | 8 |
| Mayotte | 9 | 0 | 187 |
| Saint-Pierre-et-Miquelon | 2 | 0 | 1 |
| **all** | **2,433** | **130** | **631** |

The rule was written before anything was counted, then changed twice after looking at the results: the reefs were added, and a beach is not called `sheltered` when an open shore is within 500 m (a pool behind a bar of sand, at the mouth of the Gironde).

Two draws of 48 beaches, 96 in all, were judged on aerial photographs and a map before reading the answer. Of the 46 `open` ones, 38 were judged open and 8 could be argued either way, none
sheltered; the 22 `sheltered` ones were all judged sheltered; of the 28 without an answer, 4 were judged open, 2 sheltered, and the others doubtful or behind a reef. The first draw is the one that led to the two changes.

## Consequences

- 761 beaches by the sea have no tide and no waves on the maps any more. Among them are beaches that do face the sea: coves with a narrow view, and nearly all of Mayotte, inside its reef. Nothing is shown rather than something doubtful.
- 30 degrees is generous: a cove that sees the sea through a narrow opening, or a beach in the mouth of an estuary, may be `open` and calmer than the waves shown.
- The limit is the one at high water: a bank that dries at low tide closes nothing.
- A reef OpenStreetMap does not have is not seen.
