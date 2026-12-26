# 0130. The bathing sites and the ports of a commune in one answer

- Status: proposed.
- Date: 2026-12-26
- Relates to: [ADR 0021](0021-sea-places-catalogue-from-open-data.md), [ADR 0049](0049-beaches-and-ski-areas-of-france.md), [ADR 0095](0095-beaches-and-ski-areas-of-france-in-the-towns-list.md)

## Context

The website is to have a page with the beaches of a commune. `GET /v1/sea/places?q=` looks for a word in the names, the localities and the communes: "Sainte-Anne" finds two communes 190 km apart and places of others. Only the bathing sites say their commune; the 506 ports do not. Of the 650 communes that have a bathing site, 286 have three or more.

## Decision

1. **Two routes**: `GET /v1/sea/communes` (the communes with a bathing site, `min_bathing`) and `GET /v1/sea/communes/{id}` (all the bathing sites and the ports of one, in one answer).
2. **The commune is the one of the source**: the INSEE code at the head of the reference of each bathing site, not its name.
3. **The id ends with the INSEE code** (`soorts-hossegor-40304`) and the code alone decides, so an address outlives a change of spelling.
4. **The ports are attached when the file is built**, by the API Découpage Administratif. A port in the water takes the commune of the land within 500 m, and none when there are two. Slipways, anchorages and dive sites are not attached: nothing asks for them.
5. **Each bathing site names the beach of `GET /v1/beaches` beside it**, the nearest within 300 m, so that a reader finds its weather in `GET /v1/towns/weather`. Farther there is none: on a coast with a lagoon, the next beach can be on the other water.

## Consequences

- Nothing is asked of a source while the API runs, and no existing answer changes.
- `sea-communes.json` is built again when `sea-places.json.gz` is; a test fails when the two do not hold the same places.
- A commune that merges with another keeps the code of the bathing file until that file changes; the build stops on a code the service no longer knows.
