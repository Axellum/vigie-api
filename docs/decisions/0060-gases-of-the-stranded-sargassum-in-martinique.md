# 0060. The gases of the stranded sargassum in Martinique

- Status: accepted. Adds `GET /v1/sargassum/gases`. Nothing else changes; the Home Assistant card and the website do not show it yet.
- Date: 2026-11-29

## Context

Since 2011 rafts of pelagic sargassum strand on the shores of the French West Indies and French Guiana, and the seaweed rotting on the
beach gives off hydrogen sulphide (H2S) and ammonia (NH3). Vigie had nothing on it. Four kinds of sources were looked at on 2026-11-29:

- **Météo-France's stranding bulletin** (Guadeloupe, Martinique, French Guiana; a new version since 2026-07-02 with four levels: absence,
  low, moderate, strong). It is the only official *forecast*: the drift of the detected rafts over 4 days (MOTHY) and a 2-week trend.
  But it is only served to the pages of `meteofrance.gp` and `meteofrance.mq`, through the private API of Météo-France's website
  (`rwg.meteofrance.com/internet2018client/2.0/report?…report_type=sargasses`, with the token of a visitor's session cookie): free text, a
  confidence index ("4/5") and the levels along the coast drawn in a PNG only. No open licence was found for it (not on the API portal nor
  on data.gouv.fr; the legal notice of meteofrance.com could not be read without a browser). About one a week (the last ones on Monday
  2026-11-23).
- **NOAA's Sargassum Inundation Risk** (NOAA/AOML, CoastWatch, USF; `cwcgom.aoml.noaa.gov/SIR/`): a daily KMZ of about 10,800 stretches of
  the coasts of the Caribbean with a risk 0 to 3, CC0-1.0. It is called experimental and "not a forecast" by NOAA: the floating algae seen
  by satellite within 50 to 100 km of each stretch compared with a baseline of the days before. From 2026-11-23 to 2026-11-28 it put the
  coast of Martinique at "medium" or "high" every day (40 of its 42 stretches "high" on the 28th) while Météo-France's bulletin of the 23rd
  said "very few detections" and a low risk.
- **The H2S and NH3 networks of the air quality associations**: **Madininair** (Martinique) publishes every day at noon, on a documented
  public API (`api-madininair.fr/api`, OpenAPI, no key), the mean of the 24 hours of each site of its sargassum network, with its level on
  its scale and the share of the time the sensor worked, under the Licence Ouverte 2.0 with the line "Source : Madininair – Observatoire de
  la qualité de l'air en Martinique" (its terms of use of the API and the description of the API). Gwad'Air (Guadeloupe) shows its readings
  on its website only: its open data portal has no sargassum layer.
- data.gouv.fr has two datasets for "sargasses": the spreading sites of Guadeloupe (a PDF of 2023) and a private person's scoring of
  forecasts. Neither is a feed of strandings.

## Decision

1. **`GET /v1/sargassum/gases?lat=&lon=`** serves **Madininair's bulletin** for a position in Martinique: for each site, the mean H2S and
   NH3 of the 24 hours (ppm), the value as Madininair shows it (`<0.03` under its detection limit), Madininair's level and word, and the
   share of the time the sensor worked; the highest H2S level of the bulletin. The levels are Madininair's (`level` 1 to 5 for "Très
   faible", "Faible", "Moyen", "Elevé", "Très élevé"); Vigie only adds English words. On 1,000 readings of 2026 they matched H2S below
   0.03 ppm, 0.03 to 0.07, 0.07 to 1, 1 to 5 and above 5; Vigie does not compute them.
2. **The bulletin of the day of Martinique**, else the day before: before noon there the day answers an empty list. Asked at most every
   30 minutes (one or two requests of about 7.5 kB), only when a client asks.
3. **Martinique only**: a position is covered when the centre of a Martinique commune (the bundled CatNat table) is within 20 km. Elsewhere
   `outside_coverage`, nothing asked.
4. **The sites are sorted by the distance to the centre of their commune**, given as such (`commune.distance_km`): the API gives the
   commune of a site, not its position, and Vigie does not invent one.
5. **Not used**: Météo-France's private website API (no open licence, a session token, levels in a picture), and NOAA's SIR (experimental,
   at odds with Météo-France during the week measured). Météo-France would be the right source of a forecast if it published the bulletin
   openly; Gwad'Air the right source for Guadeloupe if it published an API.

## Consequences

- Vigie can say, for a place in Martinique, what the sensors near the shore measured over the last day: a fact, not a forecast, and not a
  health advice (the answer's note says so).
- Guadeloupe, the northern islands and French Guiana get nothing: there is no open feed for them today.
- One more provider in `/v1/providers` and `/v1/health` (`madininair_sargassum`), a weekly check in `tools/check_live_feeds.py`.
- Showing it in the card or on the website is another change, after sketches.
