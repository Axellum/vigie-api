# 0057. The known risks of a place (Géorisques) and the rivers and groundwater near it (Hub'Eau)

- Status: accepted. Adds `GET /v1/risks/place` and `GET /v1/water/levels`, and a "Place" page of the Home Assistant card
  ([ADR 0042](0042-home-assistant-weather-of-the-place-and-card.md)) with two views swiped left and right, Water and Risks. The Vigicrues
  flood warnings (`/v1/vigilances`) and the CatNat history (`/v1/history/catnat`) are unchanged.
- Date: 2026-11-29

## Context

Vigie gave the warnings in force (Vigicrues for the rivers) and the past disasters of a commune (CatNat), but not what a place is exposed to
in normal times, nor how high a river or the groundwater is today. Two public services of the French State answer it, without a key (read
on 2026-11-29):

- **Géorisques** (BRGM for the State), API v1: one report per position, 12 natural and 6 technological risks, each with a status for the
  commune and, where a map gives it, at the address (`Risque Existant - faible`, `Risque Inconnu`, `Risque Concerne`), about 2 s; and the
  clays (`rga`), the radon class and the seismic zone of the commune, the classified installations (ICPE) in a radius with their Seveso
  status. Terms of use: Licence Ouverte 2.0, author and date of the last update named. Published limit: 1,000 requests a minute per address
  (data.gouv.fr). The **v2 asks for a token** and has no risk report: the v1 is used, and its weekly live check will say when it stops.
- **Hub'Eau** (OFB, BRGM): the hydrometry v2 (river stations, heights in mm and flows in L/s every 5 minutes, one month kept, from the
  PHyC platform of the flood forecasting services; monthly mean flows since the station opened) and the piezometry v1 (groundwater wells of
  ADES, their daily levels since they opened and their hourly raw levels). Terms: Licence Ouverte, commercial included, the author named; no
  quota published. Slow: 3 to 10 s for the readings of several stations.

Measured near Nîmes the same day: 14 river stations within 20 km, the nearest with a flow the Vieux Vistre at Bernis (9 km, 8.95 m³/s
against a median of 2.3 m³/s for the 45 Novembers of the station); 22 wells that measured in the last 60 days, the nearest at Nîmes
Courbessac, last measured on 3 November, its level above 93 % of the levels of the same season since 1981.

Owner's choice (2026-11-29, sketch D of four): a page "Place" whose two views are swiped like the pages with a sub-menu (Water, then
Risks), rather than lines added to the Alerts page (A), a page per source (B, C).

## Decision

1. **`GET /v1/risks/place?lat&lon`**: five requests to Géorisques (the report, then the clays, the radon and the seismic zone of its commune,
   then the installations within 5 km, up to 3 pages of 1,000), **kept a week per place** (to 10 m: the report has a status at the address)
   and served from the copy when Géorisques fails (`stale`). The statuses are given as written (`text`) and read by Vigie (`status`,
   `level`); words Vigie does not know are `other`, never guessed. The Seveso counts and the nearest Seveso site are Vigie's (`derived`).
2. **No street address.** Géorisques' report names the nearest address of the position and links to its page: neither is kept. The link
   given (`report_url`) names the commune and the position only; Géorisques draws the same report with it.
3. **`GET /v1/water/levels?lat&lon`**: the river stations in service within 20 km (read once a day), the newest reading of all of them in
   one request over the last 6 hours (every 10 minutes), a station whose newest reading is older than 6 hours left out; the **main**
   station is the nearest one that measures a flow, with its last 48 hours (one point an hour, every 15 minutes) and the median of its monthly
   mean flows for the month (once a week, at least 5 years). Up to 4 stations, the main one first. The trend is rising or falling when the
   height moved by 2 cm or more over the window, else steady.
4. **The groundwater** is the nearest well within 20 km that measured in the last 60 days: its newest level (hourly when newer than the daily
   one) and its **season class** among the daily levels of the same 30 days of the other years (very low under 10 %, low under 30 %, normal to
   70 %, high to 90 %, very high above), only with 10 years or more. The time of the level is always given: a well can be weeks late.
5. **Coverage**: metropolitan France and the five overseas departments, from the offline index of countries (the CatNat one); elsewhere
   `outside_coverage` without a request. A position Géorisques has no report for (404, at sea) is an answer, not a failure of the provider.
6. **The card** asks both routes for the place of the entry and draws the page "Place" only in France and when one of them gave something.

## Consequences

- Three new collectors (`georisques`, `hubeau_hydrometry`, `hubeau_piezometry`), credits, commercial-use lines (allowed: Licence Ouverte),
  weekly live checks on Nîmes.
- A cold place costs about 10 s the first time (Hub'Eau); the integration of Home Assistant asks it in the background.
- The flood warnings stay Vigicrues': the readings of Hub'Eau are raw, and the answer says so.
- When the API v1 of Géorisques is stopped, the report has to move to the v2 with a token (`GEORISQUES_TOKEN`, not done).
