# 0069. The hourly history of each source

- Status: accepted. Builds on the circuit breaker of `BaseCollector` and on the self-hosted Open-Meteo counts of ADR 0039 (amended
  2026-11-30).
- Date: 2026-11-30

## Context

`GET /v1/health` says how each source is doing now: its circuit breaker, its last error, its calls over 24 hours. All of it lives in
memory and starts again from zero when the API restarts. Nothing can say how often a source failed last week or over a month, nor
whether an outage of a French source lasted ten minutes or six hours. Deciding whether a fallback source is worth adding, or whether
a provider is reliable enough, needed that answer.

## Decision

**Each collector counts since the start** (`BaseCollector`):

- `reads_total`: the reads of the provider (one call of `_collect`; a read can send several requests);
- `failures_total`: the reads that failed (an error, a timeout, an answer that could not be read). A read refused because the call
  budget is used up is not a failure (`budget_refusals`), nor is a held answer served for a late self-hosted Open-Meteo instance;
- `outages_total`: the times the circuit breaker went from closed to open. Its failed retries from half-open are the same outage
  and are not counted again;
- `requests_total`: the requests sent and counted in the provider's quota;
- the last failure and its time, secrets removed (`redact`), cut to 240 characters;
- for an Open-Meteo collector that asks a self-hosted instance: the requests to it, the held answers served and the requests sent
  to the public API instead (ADR 0039).

**They are written by hour in the database** (`app/services/provider_history.py`): every 5 minutes, and one second before the end
of each UTC hour, what each collector counted since its previous write is added to its row of the current hour (`provider_hours`:
one row per source and hour, in the same SQLite database as the rest). The last failure of the hour goes with it. The counters stay
in memory, the database holds only the deltas: a restart loses at most the last 5 minutes. A failed write keeps its counts for the
next one. A collector made anew (same id, new object) counts from zero again and is written from zero.

**Two routes read them**:

- `GET /v1/providers/{provider_id}/history?hours=48`: the hours of one source, the current one included (1 to 744 hours), oldest
  first; 404 for a source this instance does not have and never wrote in that time;
- `GET /v1/providers/month?month=YYYY-MM`: every source over a UTC month (the current one by default, up to the end of the current
  hour): reads, failures, their share, outages, hours read, hours with a failure, hours in which every read failed, requests, budget
  refusals, the self-hosted counts, and the last error of the month. `hours_observed` counts the hours with a row for any source:
  a gap there is a time the instance did not run (a restart, a deployment), not an outage of a source.

**`GET /v1/health`** gains, in `providers_summary`, `circuits_open` (the sources whose circuit breaker is open now) and
`france_circuits_open` (those of them that serve France: the ids that start with `meteofrance` and the list `FRENCH_SOURCES` of
`app/main.py`), for a probe outside the API; and `provider_history`: when the counts were last written, how many rows then, how
long they are kept and the last write error. That part reads nothing from the database.

**Kept 400 days** by default (thirteen months: a month can be read next to the same month of the year before);
`VIGIE_PROVIDER_HISTORY_KEEP_DAYS` changes it, `0` keeps everything. Older hours are deleted once a day.

## What these numbers are, and are not

- They are Vigie's own count of its own requests: nothing comes from a provider. A failure share is the share of this instance's
  reads that failed, its own network and timeouts included; it is not the provider's availability.
- A source read only when a client asks has no row in an hour nobody asked: an hour without a row is neither an outage nor a
  success.
- **Size, measured on a temporary database**: the 48 collectors of `get_all_collectors()`, each with a row every hour for 30 days
  (34,560 rows, one in twenty with an error text), took 3.5 MB, about 100 bytes a row. 400 days would then take about 46 MB at most.
  It is a bound: a source not read in an hour writes no row. The size on a running instance is not measured.

## Consequences

- An outage of a source can be dated and its length read to the hour, and a month of every source read in one request.
- The routes only read: the admin token (`app/security.py`) does not apply to them.
- A new collector is counted with nothing to add, as long as it reads through `BaseCollector`.
- A probe outside the API can watch `providers_summary.france_circuits_open`; its configuration is not in this repository.
