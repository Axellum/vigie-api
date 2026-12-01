# Recorded EMSC answers

Real answers of the FDSN event service of EMSC / SeismicPortal (`https://www.seismicportal.eu/fdsnws/event/1/query`), recorded on
**2026-12-01** and played back by the tests (no test reaches the network). Nothing in these files was edited. CC BY 4.0, credit
EMSC-CSEM (see `SOURCES.md`).

Both are the request of `EMSCRegionalCollector` (ADR 0076): `minlatitude=27&maxlatitude=52&minlongitude=-12&maxlongitude=46&minmagnitude=3.0&orderby=time&format=json`.

| File | `starttime` | `limit` | What it is |
| --- | --- | --- | --- |
| `regional_day_2026-12-01.json` | 2026-11-30T07:37:44 | 1000 | The last 24 hours at 07:37 UTC on 2026-12-01: 5 events (M 3.0 to 3.8), 2,780 bytes. Answered `200` with `cache-control: max-age=15` |
| `regional_week_2026-11-24.json` | 2026-11-24T00:00:00 | 1000 | Eight days: 43 events (M 3.0 to 4.6, at most 8 a day), 23,281 bytes. Holds one event of 4.5 or more (`20261124_0000213`, which the world request lists too) |

The requests were made with `limit=1000` to read the real size of a day; the collector sends `limit=200`.
