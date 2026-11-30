# 0073. The official tide predictions of Norway and the United States, where they are open

- Status: accepted. Adds `prediction` to `GET /v1/tides`; the default stays the model of
  [ADR 0015](0015-tides-from-a-global-model.md) until the site shows where the tide comes from.
- Date: 2026-11-30
- Number: reserved with `scripts/prochain_adr.py` and in the state file of the sessions.

## Context

`GET /v1/tides` computes the tide from the global EOT20 model ([ADR 0015](0015-tides-from-a-global-model.md)). The measure of
2026-10 ([report](../measurements/tides-2026-10.md)) found it within a quarter of an hour on the open coasts of France, and early
inside the harbours and bays of the United States (The Battery, New York: 67 minutes; Pensacola: 2 h 22), and wrong in Puget Sound.
The model has no cell north of 66 N: the north of Norway gets no tide at all.

Asked on 2026-11-30 what the tide gauges of other countries could be for ([ADR 0072](0072-sea-level-measured-by-other-countries-gauges.md)),
**the owner chose C**: the sea level measured (ADR 0072) and the official tide predictions of the national services in place of the
model where they are open. Read that day:

- **Kartverket** (Norway, CC BY 4.0, "the Norwegian Mapping Authority, Hydrographic Service must be credited"): the water level API
  (`vannstand.kartverket.no/tideapi.php`, `tide_request=locationdata`) predicts the tide at **any position of its tidal zones**, from
  one of its permanent gauges with a factor for the height and a delay for the time (it says which, and the quality of the
  prediction); `datatype=pre` gives the heights (here every 10 minutes, in cm against mean sea level), `datatype=tab` its high and
  low waters. A position outside its zones gets `Position outside area`. No key, no published quota ("about 20 requests per second"
  for all users, "be careful not to abuse the API").
- **NOAA CO-OPS** (United States, public domain, attribution requested): the data API (`api.tidesandcurrents.noaa.gov/api/prod/datagetter`,
  `product=predictions`) predicts the tide at its prediction stations: 3,502 in the list of 2026-11-30, of which 1,260 harmonic
  stations (type `R`), which have the heights (`interval=6`, metres, `datum=MSL`) and the high and low waters (`interval=hilo`),
  and 2,242 subordinate stations (type `S`), which have high and low waters only. A station without a prediction against mean sea
  level answers an error in CO-OPS' words. No key, no published quota.

## Decision

### `prediction=official`, the model by default for now

`GET /v1/tides?prediction=official` serves the official prediction where a service covers the point, the model elsewhere;
`prediction=model` (the default, `TIDE_PREDICTION_DEFAULT` in `app/main.py`) serves the model everywhere, as before. The default is
the model because the clients of the API say today, in their own text, that the tide is "computed by Vigie with the global model": a
client that does not read the new fields would put that sentence over a service's prediction. The default changes when the site
reads `prediction` (a pull request of the site, not this repository).

### Which service answers a point

1. A point in the boxes of Norway (the mainland coast and Svalbard, `NORWAY_BOXES` in `app/services/official_tides.py`, ours) is
   asked of Kartverket, at the position snapped to 0.01 degree (about a kilometre; its tidal zones are larger). Kartverket's answer
   decides: outside its zones, the model answers.
2. Elsewhere, the nearest harmonic station of CO-OPS within 10 km (`COOPS_RADIUS_KM`, a setting of ours, not a property of the
   predictions) is asked. The subordinate stations are not used: the curve needs heights, and they have high and low waters only.
3. Otherwise, the model.

Denmark and Finland are not covered: DMI's own tide prediction (`tidewater`) was not read, and FMI publishes a forecast of the sea
level (a model with the weather), not a tide prediction. France is not covered: SHOM's predictions are not open (`SOURCES.md`).

### What the answer says

The answer keeps its shape, so that every client reads it as before:

- `heights`: the service's heights as published, only the unit converted (Kartverket: cm to m), at the step asked. When a time asked
  is not one of the service's (CO-OPS every 6 minutes asked every 15), the height is interpolated linearly between the two around
  it, at most one step apart; `prediction.interpolated` is true and `heights` is in `derived`.
- `extremes`: the service's own high and low waters (Kartverket's tide table, CO-OPS' `hilo`), never found by Vigie on the curve;
  the range of each against the one before it is Vigie's (`extremes.range_m` in `derived`).
- `now`: the height now, interpolated, and the next high and low water of the service (Vigie's, in `derived`).
- `coefficients_estimated`: empty (the estimated French coefficient says nothing of these coasts); `calibration` not applied; the
  REFMAR correction of ADR 0017 never meets an official prediction (its gauges are in France).
- `model`: `Kartverket tide prediction` or `NOAA CO-OPS tide prediction`; `cell`: the position asked of Kartverket, or the CO-OPS
  station, with its distance; `limits`, `disclaimer` and `attribution` are the service's (not for navigation as served here, heights
  against the service's mean sea level, not a chart datum).
- `prediction`: `source` (`official` or `model`), `provider`, the service's station (`station_id`, `station_name`), `datum` as the
  service names it, its step, `note` (Kartverket's own words on the prediction: the gauge, the factor, the delay, the quality) and,
  with the model, `reason`: `not_asked`, `outside_coverage` (with the service's words in `detail` when it gave some),
  `outside_window` or `unavailable`.

### One read a day for a place

The window read is fixed for a UTC day: from the start of the day before to 9 days after the start of the day, so that the `days`
and the `interval_minutes` of a request are not in a cache key. Two requests per place a day: Kartverket's heights and table for a
position of the grid; CO-OPS' heights and high and low waters for a station, and its list of stations once a week. A place outside a
service's zones is remembered for the day too. A request whose window the service's heights do not hold (a `start` far ahead)
gets the model, with `outside_window`.

No quota is published: one ceiling of ours per service, **2,000 requests a day**, shared with its tide gauges of ADR 0072
(`KARTVERKET_QUOTA`, `NOAA_COOPS_QUOTA` in `app/collectors/budget.py`). A service that fails, or a spent ceiling, leaves the model
answering with `unavailable`: the route never fails for it.

## Consequences

- A client that asks `prediction=official` gets, in Norway and near the harmonic stations of CO-OPS, the prediction its users can
  compare with the official tide table; north of 66 N in Norway, a tide where the model has none.
- Two collectors and two credits more in `/v1/health` and on `SOURCES.md`; the NOAA CO-OPS predictions, until now read only by the
  measure of the model, are in the answers.
- Unchanged: `GET /v1/tides/coast` (the map of the tide now), the embedded frame, the activities and the surf (they read the
  model), and the default answer of `GET /v1/tides`.
- Not done here: showing the source on the site (a pull request of the site), DMI's `tidewater`, the subordinate stations of CO-OPS
  (high and low waters only), the predictions of other countries (each would be a collector and a row of this ADR).
- **Not for navigation**: a prediction is the astronomical tide of the service, and the weather (surge) is not in it. NOAA says it
  "can only predict the astronomical tides" ([FAQ](https://tidesandcurrents.noaa.gov/faq.html)); Kartverket's forecast of the water
  level is the sum of its calculated tide and the forecast effect of the weather (its page on the tide and the water level), so its
  tide is without the weather. It is served here as the service published it, not as an official tide table.
