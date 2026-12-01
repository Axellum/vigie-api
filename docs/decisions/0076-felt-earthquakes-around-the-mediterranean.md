# 0076. The felt earthquakes around the Mediterranean

- Status: accepted. Builds on ADR 0008 (what a watched point may call quiet) and ADR 0012 (events and their impact).
- Date: 2026-12-01

## Context

`app/collectors/seismic.py` read two world feeds: USGS `4.5_day` and EMSC `limit=40&minmag=4.5`. The earthquakes people actually feel
in Turkey, Greece, Italy, the Maghreb, the Balkans and France (magnitude 3 to 4.5) never appeared, on the map, in the lists or near a
watched point, although EMSC lists them within minutes.

## Decision

A second request to the same service (`emsc_regional`, `EMSCRegionalCollector`), FDSN `query` with:

| Parameter | Value | |
| --- | --- | --- |
| `minlatitude`, `maxlatitude` | 27, 52 | our box |
| `minlongitude`, `maxlongitude` | -12, 46 | our box: metropolitan France and Corsica, Iberia, the Maghreb, Italy, the Balkans, Greece, Turkey, Cyprus, the Levant, the north of Egypt |
| `minmagnitude` | 3.0 | our choice (`VIGIE_EMSC_REGIONAL_MIN_MAGNITUDE`, 2.0 to 4.5) |
| `starttime` | now minus 24 hours, UTC | the window of the USGS feed |
| `orderby` | `time` | the newest first, so that a limit reached drops the oldest |
| `limit` | 200 | see below |
| `format` | `json` | |

The parameter names, the `orderby` values, the default limit (20,000) and the `-360 to 360` range of the longitudes are those of the
service's own page (https://www.seismicportal.eu/fdsn-wsevent.html, read on 2026-12-01). The answer has the shape of the world request,
so the same parser reads it: the same `unid`, the same id (`emsc_<unid>`), the same credit (EMSC-CSEM, CC BY 4.0; nothing changes in
`SOURCES.md`, `app/commercial.py` nor `app/attribution.py`).

- **A source of its own.** It is a request of its own: when it fails the world request still answers, and a watched point is not called
  `quiet` while it is down (a felt earthquake could be missing), as ADR 0008 says of any hazard source. `hazard_sources_total` of the
  snapshot and of `/v1/events` goes from 7 to 8. Turned off (`VIGIE_ENABLE_EMSC_REGIONAL=0`) it is left out of the sources, and of the
  `quiet` claim, and listed in `disabled_sources`.
- **Severity unchanged.** `_severity_from_magnitude_and_pager` is not touched: an earthquake of 3 to 4.9 is `GREEN`, as one of 4.5 already was.
- **One event, one hazard.** An event both EMSC requests list has the same id; `deduplicate_hazards` merges it with the USGS report as
  before (two minutes, 100 km). One change there: two reports of **one** source with **two** ids are two earthquakes (a source does not
  report an event twice). Without it two aftershocks of magnitude 3 a minute apart melted into one, under the title of the first and
  with the magnitude of the second. Two sources still merge on time and place.

## What was measured (2026-12-01, one request each)

| | Events | Size | |
| --- | --- | --- | --- |
| The last 24 hours of the box from magnitude 3.0 | 5 | 2,780 bytes | `tests/fixtures/emsc/regional_day_2026-12-01.json`, as the service sent it |
| 2026-11-24 to 2026-12-01 | 43 | 23,281 bytes | `regional_week_2026-11-24.json`: 4 to 8 a day, about 540 bytes an event, the strongest M 4.6 |

The server answered `Cache-Control: max-age=15` and an `ETag`, in 0.23 s. `limit=200` is more than twenty times the busiest day of that
week; an answer of that size is about 110 kB. A swarm beyond it keeps the newest 200. A day of 5 to 8 events is low for a box that large:
it is what the service answered on those days, not a claim about the catalogue.

**Calls (rule 9 of `AGENTS.md`).** TTL **300 s**, not the 60 s of the world request: the world request already carries 4.5 and above, a
felt earthquake of 3 to 4.5 is as useful five minutes late, and the request is five times rarer. The service documents no update
rhythm, so this is not read from it (not verified). At most **288 requests and about 0.8 MB a day** (286 requests and 795 kB in the
simulation of 1,000 clients of `tests/test_call_sobriety.py`; the scheduler alone does as many), whatever the number of clients.

## Consumers of the earthquake hazards

An earthquake of 3 to 4.5 must do nothing that a green earthquake of 4.5 to 5 does not already do. Where the volume or the revisions of
the small ones would make a consumer noisy, it keeps its old behaviour: `is_felt_only` (a magnitude under 4.5, `app/services/earthquakes.py`).

| Consumer | Verdict |
| --- | --- |
| WebSocket `alert_push` of the scheduler (`detect_new_or_upgraded_hazards`) | **Floor at 4.5.** A green 4.7 is pushed today, so a 3.2 would be too by parity; but EMSC revises small magnitudes often and each revision upward is a "new alert", and a swarm would push every 90 s. A felt earthquake that grows to 4.6 is pushed then |
| CAP feed (`/v1/cap/alerts`) | **Floor at 4.5.** An alert feed other systems subscribe to: it keeps what it listed |
| `GET /v1/geojson/hazards`, `GET /v1/history` | Listed, `GREEN`, `sources: ["EMSC"]`. The point of the change; a green 4.7 is listed the same way |
| `GET /v1/snapshot`, the frame (`docs/embedded-frame.md`) | In the list of hazards like any green one, after every earthquake of 4.5 and above (the order is severity, then magnitude, so a felt one reaches the top 15 of a display only on a quiet day). No level and no count changes (`max_severity`, `active_*_count`); no column changes; `hazard_sources_ok` and `_total` count 8 |
| `GET /v1/point` (`nearby_hazards`, `local_alert_level`) | Listed within the radius like any green hazard; the level stays what the worst hazard makes it (a green one never raises it) |
| `GET /v1/events` | Earthquakes within 100 km and 6 hours of each other are one sequence (ADR 0012), a felt one among them: the title says "N earthquakes", the impact adds one per further earthquake, up to 5. Alone it is `GREEN`, impact 5 (the table of a green earthquake), under every `min_impact` of a world view (60) |
| `GET /v1/watched-points/status` | A felt earthquake within the radius is an event: the point is `events`, not `quiet`. It is true, and a green 4.7 does the same. While `emsc_regional` is down the point is `unknown` and the source is named |
| `GET /v1/earthquakes` | Unchanged by default (`min_magnitude` 4.5). `min_magnitude=3` lists them; `emsc_regional` is among the `sources`. `feeds_min_magnitude` stays 4.5, the world feeds' floor, its description says where it is lower |
| Home Assistant integration (`custom_components/vigie`: the strongest earthquake sensor, the `new_earthquake` event) | **Unchanged.** It asks `/v1/earthquakes` with its own `min_magnitude`, never under 4.5 (`MIN_QUAKE_MIN_MAGNITUDE`), so it never receives one |
| `near_places` (faults, volcanoes in alert) | Worked out for a felt earthquake like for any earthquake; never changes a severity (rule 15) |
| `monitored_zones` (nearest zone of a hazard) | Attached like to any hazard; it changes no level |

## Not verified

- The update rhythm of the service (hence the 300 s is a choice, not a reading of it).
- That a day of 5 to 8 events is what the catalogue holds: only the answers of 8 days were read.
- That the box is the right one for every user: the Atlantic coast of Morocco beyond longitude -12, the Canary Islands (latitude 28, longitude
  -13 to -18), Madeira and the Azores are outside it; so are Iraq and Iran east of 46. It is a choice of ours and a constant.
- What a display does with a felt earthquake in its frame: the frame is decoded in the other repository (not read here).

## Consequences

- A second request to a provider; `emsc_regional` is a provider of `GET /v1/providers` and of `GET /v1/health`.
- The history (`hazards_history`) takes a few more rows a day (4 to 8).
- A lower `VIGIE_EMSC_REGIONAL_MIN_MAGNITUDE` lists more events; under 2.0 the setting is ignored (a day would not fit `limit`).
