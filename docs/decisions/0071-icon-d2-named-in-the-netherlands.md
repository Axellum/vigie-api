# 0071. DWD ICON-D2 asked by its name in the Netherlands

- Status: accepted
- Date: 2026-11-30

## Context

The weather of a point outside France comes from Open-Meteo's `best_match`: the blend Open-Meteo picks for a place when a request names no
model ([ADR 0010](0010-forecast-model-blend.md) kept it). Which model that is depends on the instance. At Amsterdam, the `best_match` of
our self-hosted instance gave the temperature of ECMWF IFS (9 km), to 0.05 °C, at every one of the 72 hours compared (two days past and
the current day); it holds no copy of KNMI's 2 km model, and why it prefers IFS to ICON-D2 there was not looked into. In the archive of
past runs of the public API, `best_match` at Schiphol was KNMI HARMONIE-AROME Netherlands (2 km): the same error and the same bias to
the hundredth of a degree over 21 days.

DWD ICON-D2 (2 km, 48 hours ahead) covers the country and is on both instances.

## The measure

Against the METAR of three Dutch airports, at the round hour (a report within 15 minutes of it, from the archive of the Iowa
Environmental Mesonet), from 9 to 29 November 2026 (21 days), with the forecasts of Open-Meteo's Previous Runs API: J0 is the run of
the day, J1 the run of the day before. The rule was written before the scores were read: a model is **better** when its mean absolute
error on the temperature at 2 m is lower by at least 0.05 °C and the 90 % interval of that difference (bootstrap over whole days, 2,000
draws) stays below zero; **worse** the other way; a **tie** otherwise. It is adopted in an area when it is worse at no lead, better at one
at least, and its error on the wind speed is not larger by more than 0.3 knot.

| Airport | Lead | Hours | ICON-D2: error (bias) | IFS: error (bias) | ICON-D2 minus IFS [90 %] | Verdict | Wind error, ICON-D2 minus IFS |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Amsterdam (EHAM) | J0 | 502 | 0.54 (-0.04) | 0.84 (-0.33) | -0.30 [-0.38, -0.22] | better | -0.57 kt |
| | J1 | 502 | 0.88 (-0.15) | 0.92 (-0.23) | -0.04 [-0.16, +0.08] | tie | -0.04 kt |
| Rotterdam (EHRD) | J0 | 503 | 0.68 (+0.29) | 0.82 (-0.21) | -0.135 [-0.22, -0.05] | better | -0.30 kt |
| | J1 | 503 | 0.98 (+0.15) | 0.92 (-0.18) | +0.05 [-0.05, +0.16] | tie | -0.31 kt |
| Eindhoven (EHEH) | J0 | 483 | 0.62 (+0.06) | 0.87 (+0.03) | -0.25 [-0.34, -0.16] | better | -0.41 kt |
| | J1 | 483 | 1.03 (+0.10) | 1.03 (+0.04) | +0.00 [-0.11, +0.11] | tie | -0.17 kt |

Errors in °C. KNMI's 2 km model, at Schiphol over the same days: 1.32 (+0.97) at J0, 1.37 (+1.00) at J1, the worst of the models
compared there. The same test in the south of England (London Heathrow, Southampton) gave two ties at each lead: nothing changes there.

## Decision

1. **In the Netherlands, each part of the forecast is also asked of ICON-D2 alone** (`models=icon_d2`): the current conditions and the
   15-minute rain, the daily forecast with the hourly cloud cover, and the detailed hours of `compact=false`. Same variables, same
   lifetimes, their own cache entries (`om-now-icon_d2:<cell>`...). "The Netherlands" is a cell of the forecast grid inside a box drawn around
   the European Netherlands that the borders of `app/data/countries.geojson.gz` place in the country (`countries_for_point`: also within
   about 2 km of the border and at sea within about 25 km of the coast); `app/collectors/named_models.py`.
2. **ICON-D2's values are used where it has them, `best_match`'s for the rest, field by field**: its current conditions when it has a
   current temperature (its UV index is unknown: Open-Meteo gives none for it, so `best_match`'s stays), its four 15-minute amounts when
   it has all four, the days it covers whole (both temperatures known: today and tomorrow), the hours where it has a temperature (about 48
   ahead). After that, `best_match`: IFS on our instance, whatever the public API picks as a fallback. No value is made up; each is one
   model's.
3. **`weather_provider` says it**: `Open-Meteo (DWD ICON-D2)` when ICON-D2 gave the current conditions, `Open-Meteo` otherwise.
4. **Nothing in the box of PIAF.** A point there (Eindhoven, Brussels) keeps the Météo-France models (ADR 0028) or, without them,
   `best_match`. Eindhoven was measured but is not changed by this.
5. **ICON-D2 is optional.** When its request fails, is refused by the budget or is an expired entry, the weather is `best_match`'s as
   before. An answer of ICON-D2 with no current temperature is kept as "nothing", not as a failure: the circuit breaker is the one of
   `best_match` and must not open for it.
6. **KNMI's 2 km model is not asked**, and should not be copied to our instance: its `best_match` would then follow it at Amsterdam (1.32
   against 0.84 for IFS).

## Consequences

- At Amsterdam, Rotterdam and Eindhoven the temperature of the current day was 0.13 to 0.30 °C closer with ICON-D2 than with IFS, and
  the wind closer too; the next day is a tie. These are the errors of the measure, at three airports, in November.
- A cell of the Netherlands costs twice the requests of another cell (each part is asked twice, at the same weight: about 260 weighted
  calls a day for the current conditions and the days, 14.4 more for the hours of `compact=false`; `docs/data-sources.md`). The weight
  rule now counts the models of a request (`app/collectors/weights.py`): one model weighs what no `models` weighs.
- The credit is Open-Meteo's, as for every model `best_match` serves (on our instance it served ICON-D2 at Berlin, Hamburg and Munich
  at every hour compared); no new source.
- The aurora estimate keeps `best_match`'s cloud cover (`fetch_hourly_clouds`): not changed here.

## Not verified

- The German strip of the box: a German cell is not in the Netherlands (Emden and Kleve were checked) unless it lies within about 2 km of
  the border. ICON-D2 there was not measured against `best_match` (measured since: see the amendment below).
- The north of the country (Groningen, the islands) and the sea: no airport there was measured.
- The other seasons, the rain and the UV: only the temperature and the wind were scored, over 21 days of November.
- How the public API's `best_match` behaves today in the Netherlands, outside its archive of past runs.

## Amendment (2026-12-25): the west of Germany too

Open-Meteo 1.8.0's `best_match` takes its branch for the Netherlands and Belgium on every point from 49.35 to 53.79 degrees north
and 2.19 to 7.66 degrees east, whatever the country (`ForecastapiController.swift`). On our instance that branch gives ECMWF IFS:
at Muenster, Dortmund and Emden, temperature and rain were equal to `models=ecmwf_ifs` at all 96 hours compared. It also reads no
quarter-hour model, so the four amounts of 15 minutes were the rain of the hour cut in four. East of the branch (Osnabrueck,
Hanover) `best_match` is ICON-D2 to the hundredth. South of 51.5 degrees the box of PIAF covers the Germans of the branch, so the
users concerned are those north of it: Muenster, the Emsland and East Frisia.

**Quarter hours.** Read on our instance on 2026-12-25, after the sync of ICON-D2's quarter hours was repaired (vigie-meteo#77), at
ten points of that strip over four days: 208 rainy hours of `best_match` out of 208 had four identical quarters, against 11 out of
205 with ICON-D2 asked by its name.

**Temperature and wind**, the same measure as above against the METAR of four German airports (Weeze EDLV and Emden EDWE, in the
strip; Dortmund EDLW, at the edge of the box of PIAF; Muenster-Osnabrueck EDDG, just east of the branch), from 3 to 23 December 2026
(21 days), ICON-D2 against IFS 9 km (`ecmwf_ifs`), mean absolute error:

| Over the four airports | Hours | ICON-D2 (bias) | IFS (bias) | ICON-D2 minus IFS [90 %] |
| --- | --- | --- | --- | --- |
| Temperature, J0, °C | 2,016 | 0.44 (-0.14) | 0.70 (-0.29) | -0.26 [-0.32, -0.21] |
| Temperature, J1, °C | 2,016 | 0.82 (-0.31) | 0.98 (-0.41) | -0.15 [-0.26, -0.05] |
| Wind, J0, km/h | 2,015 | 2.70 (-0.44) | 3.14 (+1.05) | -0.44 [-0.63, -0.25] |
| Wind, J1, km/h | 2,015 | 3.02 (-0.10) | 3.31 (+1.08) | -0.29 [-0.51, -0.07] |

Per airport, the temperature is better at J0 at all four, and worse at none at J1 (Emden +0.03 [-0.10, +0.16]); the wind is worse
only at Dortmund at J0 (+0.35 km/h, 0.19 knot, under the 0.3 knot of the rule). The rain (the hour's rain of at least 0.1 mm
against a METAR reporting rain or drizzle) is a tie: critical success index 0.42 against 0.39 at J0, 0.38 against 0.40 at J1. By
the rule written above, ICON-D2 is adopted.

**Decision.** The German cells of the branch are asked of ICON-D2 by its name too, in the same parts and with the same fallbacks as
the Dutch ones (`ICON_D2_WESTERN_GERMANY`). Its box is the branch itself, so that a German point outside it, which already gets
ICON-D2, is not asked twice. If the branch of `best_match` moves in a later Open-Meteo, the box has to move with it.

**Not verified.** The measure is 21 days of December, at four airports of which two are in the strip; the other seasons, and the
rain by quarter hours against gauges, were not measured.

