# 0148. How the means are told, and an honest status in `/v1/health`

- Status: accepted.
- Date: 2026-12-30
- Relates to: [ADR 0069](0069-hourly-history-of-each-source.md), [ADR 0140](0140-an-empty-or-old-answer-is-not-green.md), [ADR 0147](0147-when-a-model-of-a-mean-is-missing.md)

## Context

With ADR 0147 a forecast goes on when a model is missing, so nothing on the page says that it runs on its backup. The owner wants to know.

`GET /v1/health` said `"ok"` as long as one source of some ninety was healthy: a page without any weather would have been green.

## Decision

1. Each time the weather of a point of France is put together, each mean that is switched on is counted by step: `full`, `short` (a model missing or replaced), `kept` (a read
   more than an hour and a half old: our instance could not be read again) or `served` (the mean given up).
   `vigie_api_means_told_total{forecast,step}` since the start; `means.last_hour` in `/v1/health` for the last hour.
2. `means.on_backup` lists the forecasts of which more than half of the answers of the last hour, ten at least, were not `full`.
3. `status` is, from the circuit breakers that are open now:
   - `down`: both sources of the weather (`meteofrance_weather`, `open_meteo_hd`), or half of all the sources;
   - `degraded`: one of these two or the warnings of Météo-France (`meteofrance_vigilance`), or a quarter of the sources;
   - `ok` otherwise.

   The answer stays a 200: a container must not be restarted because a source is out.
4. No place, no address: counts only.

## Consequences

- **A monitor that wants `ok` now rings when a core source is out.** Those that only want to know whether the API serves its page should accept `degraded`, before this version is put in service.
- A model whose copy stopped still answers with its last run, and its mean stays `full`: the age of the copies is watched where they are made.
- **Our Open-Meteo down shows in `means`, not in `status`**: the public API then answers in its place and its circuit breaker stays closed. The forecasts go on for six hours with the
  last read, `kept` after an hour and a half, then `served`.
- While the gateway of Météo-France's models is out, no mean is told and little is counted here: France is told by Open-Meteo alone, and `status` is `degraded`.
- A circuit breaker stays open until its source is asked again: where few people ask, `degraded` can last longer than the outage.
