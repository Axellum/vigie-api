# 0066. National warnings before MeteoAlarm: Norway, Finland, Ireland, Croatia

- Status: accepted
- Date: 2026-11-30

## Context

[ADR 0003](0003-national-source-preferred-rivers-are-lines.md) gives a country one source, its national service when there is a
collector for it, MeteoAlarm's copy otherwise; [ADR 0006](0006-wmo-registry-services.md) made Spain the one country of MeteoAlarm
answered by a service of the WMO registry (AEMET: polygons where MeteoAlarm has codes), through `COUNTRY_OVERRIDES`.

Read on the public instance on 2026-11-30 (`GET /v1/vigilances?country=`), MeteoAlarm's copies could not be matched to a point in
three of the countries whose national services publish CAP under an open licence: Finland 81 warnings, Ireland 28 and Croatia 18,
none of them placed (EMMA_ID or FIPS codes, no polygon). Norway's 22 had polygons, 6 of them the flood warnings of NVE.

Read the same day, at the addresses recorded in `app/collectors/swic_terms.py` and `SOURCES.md`:

- **MET Norway** (`alert.met.no/feed`) and **NVE** (`cap.nve.no`): NLOD and CC BY 4.0, stated in the copyright element of their feeds;
  polygons in Norwegian and English. MET Norway asks that each CAP file be downloaded once.
- **FMI**: CC BY 4.0, its open data licence, and "Warnings in CAP-format" in its list of open data sets; one Atom feed
  (`alerts.fmi.fi/cap/feed/atom_en-GB.xml`) whose documents hold the Finnish, Swedish and English texts with a polygon per area.
- **Met Éireann**: a custom open data licence, CC BY 4.0 with the warnings kept up to date and their content unaltered, "even
  commercially", and five statements to show; an RSS (`www.met.ie/warningsxml/rss.xml`) of CAP documents with FIPS codes.
- **DHMZ** (Croatia): the Open Licence of the Republic of Croatia, its only condition to name the DHMZ (the licence's own text is
  drawn by JavaScript and was not read); three CAP documents at fixed addresses (today, tomorrow, the day after), Croatian and
  English, EMMA_ID and NUTS3 codes.

The registry's records for Finland, Ireland and Croatia name MeteoAlarm's copy (`feeds.meteoalarm.org`) as their feed; Norway's name
the services' own.

## Decision

1. **Norway, Finland, Ireland and Croatia are answered by their national services**, read through the registry route like Spain:
   `COUNTRY_OVERRIDES` maps a country to its services (Norway: MET Norway and NVE). MeteoAlarm is asked only when **every** service of
   the country gave no answer, and the answer says so (`fallback`, `note`). One country, one issuer of each warning: MeteoAlarm's
   copies and the national ones never appear together.
2. **A record that names MeteoAlarm's copy is read from the service's own feed** (`OWN_FEEDS`, `with_own_feed`). The WMO's copy of
   such a service is not asked (it is MeteoAlarm's), and its warnings carry the service's credit only: the registry did not give
   the feed, so its line is not added.
3. **A CAP document published at a fixed address is read as a feed** that holds one alert (the DHMZ), asked conditionally like any
   feed. Two such documents that share an identifier (the DHMZ's "tomorrow" and "day after tomorrow" did on 2026-11-30) stay two
   documents, and the warnings of one identifier are numbered across its documents, so each keeps an id of its own.
4. An own feed may carry its documents inline (the FMI's Atom: 2.35 MB, 13 entries): its cap is 16 MB instead of 2 MB.
5. Each service is `verified` in `swic_terms.py` with the address read, has its credit in `app/attribution.py` (Met Éireann's with
   its five statements) and its line in `app/commercial.py`: allowed for MET Norway, NVE, the FMI and Met Éireann; not verified for
   the DHMZ. The weekly check (`tools/check_live_feeds.py`) reads the own feeds and looks for each licence line.

## Consequences

- Finland's warnings can be matched to a point (polygons), and Norway's carry NVE's floods and landslides from NVE itself.
- Ireland's and Croatia's still cannot: FIPS, EMMA_ID and NUTS3 shapes are not bundled. The DHMZ publishes shapefiles of its regions
  on the same page as its CAP files: a possible follow-up, with its licence read first.
- Cost, with a followed point in each of the four countries: at most 288 requests a day per feed (MET Norway 2, NVE 1, FMI 1,
  Met Éireann 1, DHMZ 3), conditional where the server gives a validator (all but NVE, whose 3.8 KB feed gives none), and each CAP
  document once. How often the FMI's feed changes (772 KB compressed each time) was not measured.
- Sweden, Austria and the Netherlands are not in this decision: their warnings are not CAP feeds of the registry kind (a JSON API, a
  GeoJSON in projected coordinates, a data platform with a key); they are left to changes of their own.
- Reverting a country is one line of `COUNTRY_OVERRIDES`.
