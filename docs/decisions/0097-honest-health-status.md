# 0097. Honest `/v1/health` status, bounded circuit-open stale state, and full collector registration

- Status: proposed (draft pull request; implementation and monitoring alignment require owner sign-off).
- Date: 2026-12-19
- Number: reserved with `scripts/prochain_adr.py` on 2026-12-19 (`0097`).

## Context

`GET /v1/health`, `GET /v1/providers`, and `GET /internal/metrics` report the live state of Vigie's external collectors. An audit conducted on 2026-12-19 revealed three gaps where the health report misrepresents actual upstream availability:

1. **Circuit-open collectors with any RAM cache entry stay `healthy: true` indefinitely.**
   In `app/collectors/base.py`, `BaseCollector.get_health()` computes:
   `healthy = self.circuit_state != CircuitState.OPEN or newest_age_s is not None`.
   Because `BaseCollector._cache` only evicts entries above `CACHE_MAX_ENTRIES` (4,096 keys) and never expires stale entries on a timer, a collector that succeeded once since process startup keeps `newest_age_s is not None` forever. Even if its circuit breaker stays `OPEN` for days, `ProviderHealth.healthy` remains `true`, `providers_summary.healthy` still counts it as healthy, and the website's `/sources` page displays it as "Answering".
2. **Global `/v1/health` `status` stays `"ok"` as long as 1 collector out of 90 is `healthy`.**
   In `app/main.py`, `get_health()` sets `"status": "ok" if healthy_count > 0 else "degraded"`.
   There is no `"down"` state, and an outage of 89 out of 90 sources (leaving, for instance, a single static/unpolled collector such as `wmo_swic_registry` with `healthy: true`) still returns `"status": "ok"`. Consequently, an external health probe checking `[BODY].status == ok` stays green during a near-total upstream outage.
3. **Two active `BaseCollector` instances are omitted from `AggregatorService.get_all_collectors()`.**
   - `SkiSnowfallCollector` (`provider_id = "ski_snowfall"`, `app/services/ski_snowfall.py`) is instantiated lazily through the module singleton `ski_snowfall.shared(...)` in `app/main.py` (`/v1/ski/snowfall`, `/v1/ski/snow-summary`) rather than on `AggregatorService`.
   - `EcmwfOpenDataCollector` (`provider_id = "ecmwf_opendata"`, `app/prealert/shadow.py`) is instantiated in `app/main.py` (`_make_prealert_pilot()`) when `VIGIE_PREALERT_TR` is enabled, outside `AggregatorService`.
   Because both are absent from `AggregatorService.get_all_collectors()`, they do not appear in `/v1/health`, `/v1/providers`, `ProviderHistory` (`/v1/providers/month`), `/internal/metrics`, or `AggregatorService.aclose()`.

## Proposal

### 1. Explicit three-state per-provider health (`healthy`, `serving_stale`, `unhealthy`) and bounded stale age

Extend `ProviderHealth` (`app/models/schemas.py`) and `BaseCollector.get_health()` (`app/collectors/base.py`) without removing any existing field:

- Define a per-collector stale-health age ceiling:
  `stale_health_max_age_s = max(self.ttl_seconds * 4, 3600)`
  (1 hour minimum for short-TTL collectors such as 120 s hazard feeds; 4× TTL for slower collectors such as 6 h or 24 h feeds).
- Add two explicit fields to `ProviderHealth`:
  - `status: Literal["healthy", "serving_stale", "unhealthy"]`
  - `serving_stale: bool = False`
- Compute the state in `BaseCollector.get_health()` as:
  - `"healthy"` (`serving_stale = False`): `self.circuit_state != CircuitState.OPEN` (upstream is operational or actively probing in `HALF_OPEN`).
  - `"serving_stale"` (`serving_stale = True`): `self.circuit_state == CircuitState.OPEN` **and** `newest_age_s is not None` **and** `newest_age_s <= stale_health_max_age_s`. The provider is failing, but callers are still receiving recent in-memory fallback data.
  - `"unhealthy"` (`serving_stale = False`): `self.circuit_state == CircuitState.OPEN` **and** (`newest_age_s is None` or `newest_age_s > stale_health_max_age_s`). Either no cache exists or the cached fallback has aged past the honest grace window.
- Set `ProviderHealth.healthy = (status == "healthy")`:
  - A collector with an open circuit breaker is no longer reported as `healthy: true`, even while it serves a stale fallback.
- Update `providers_summary` in `GET /v1/health` (keeping all existing keys):
  - `healthy`: count of providers with `status == "healthy"`
  - `serving_stale`: count of providers with `status == "serving_stale"` (new)
  - `unhealthy`: count of providers with `status == "unhealthy"` (new)
  - Invariant: `healthy + serving_stale + unhealthy == total`.
- **Known limitation (follow-up)**: `nasa_firms` (`failure_threshold = NO_BREAKER`) and `wmo_swic` (per-service backoff) keep their global `circuit_state == CLOSED` by design. They are monitored via upstream error rates in `vmalert` (`VigieNoBreakerProviderFailing`) rather than global `circuit_state`; extending per-provider `status` to reflect partial source backoffs is left as a separate refinement.

### 2. Clear global `status` rule (`"ok"` / `"degraded"` / `"down"`)

Replace `"ok" if healthy_count > 0 else "degraded"` in `app/main.py` (`get_health()`) with a deterministic, zero-network family-and-threshold rule evaluated over the active (non-disabled) providers returned by `get_providers_health()`:

Define the core operational groups (checked only for providers present on the instance):

- **Point-weather group**: `open_meteo_hd` (primary global), `met_norway_fallback` (global fallback), and `meteofrance_weather` (when gateway weather is enabled).
- **Seismic primaries**: `usgs_eq`, `emsc_seismic`.
- **Official warnings core**: `meteoalarm_atom` (European aggregator and fallback for national European collectors), plus active major national feeds (`meteofrance_vigilance`, `vigicrues_flow`, `dwd_cap`, `eccc_alerts`, `noaa_nws`, `tsunami_warning_centers`).

Evaluate global `status` in order:

1. **`"down"`** if any of the following holds:
   - `total == 0` or `healthy_count == 0` (no active provider is `"healthy"`);
   - **all** active providers in the point-weather group are `"unhealthy"` (neither `"healthy"` nor `"serving_stale"`);
   - `meteoalarm_atom` **and** both seismic primaries (`usgs_eq`, `emsc_seismic`) are simultaneously `"unhealthy"`.
2. **`"degraded"`** if not `"down"` and any of the following holds:
   - `open_meteo_hd` is not `"healthy"` (i.e. primary point weather is open-circuit);
   - **both** `usgs_eq` and `emsc_seismic` are not `"healthy"`;
   - `meteoalarm_atom` is not `"healthy"`;
   - `unhealthy_count >= 2` among the core official-warning/hazard providers (`gdacs_global`, `nhc_storms`, `jtwc_storms`, `tsunami_warning_centers`, `noaa_nws`, `dwd_cap`, `eccc_alerts`, `meteofrance_vigilance`, `vigicrues_flow`);
   - `healthy_count / total < 0.80` (more than 20% of active collectors are non-healthy).
3. **`"ok"`** otherwise.

Design intent: a single transient failure of a secondary or isolated provider (such as an optional network or a single national feed already backed up by `meteoalarm_atom` or `met_norway_fallback`) keeps global `status == "ok"` and is surfaced via `providers_summary.circuits_open`, `france_circuits_open`, and `vmalert`, whereas loss of a core capability or a broad outage flips `status` to `"degraded"` or `"down"`.

### 3. Register `ski_snowfall` and `ecmwf_opendata` in `AggregatorService.get_all_collectors()`

- **`ski_snowfall` (`SkiSnowfallCollector`)**:
  - Store `self.ski_snowfall` on `AggregatorService` (passed in for tests or initialized via `ski_snowfall.shared(self.open_meteo.grid_deg)`), and use `aggregator.ski_snowfall` in `app/main.py` (`/v1/ski/snowfall`, `/v1/ski/snow-summary`) instead of calling `ski_snowfall.shared(...)` ad hoc.
  - Append `self.ski_snowfall.collector` in `AggregatorService.get_all_collectors()` whenever `self.ski_snowfall.collector is not None` (when `VIGIE_METEO_GATEWAY_URL` weather or `VIGIE_OPEN_METEO_FORECAST_URL` is configured). When unconfigured, report `"ski_snowfall"` in `disabled_sources()`.
- **`ecmwf_opendata` (`EcmwfOpenDataCollector`)**:
  - Accept an optional `ecmwf_opendata` collector on `AggregatorService` (or attach `prealert_pilot.collector` before `lifespan` initializes Prometheus metrics and `ProviderHistory`).
  - Include it in `AggregatorService.get_all_collectors()` when `VIGIE_PREALERT_TR` is enabled (`prealert_pilot is not None`); keep it unimported when `VIGIE_PREALERT_TR` is off (preserving ADR 0011's lazy import guarantee) and optionally list it in `disabled_sources()`.
- Both `ski_snowfall` and `ecmwf_opendata` already have rows in `SOURCES.md` and quotas/entries documented in `app/attribution.py` and `app/collectors/budget.py`, so `ProviderHistory`, Prometheus metrics (`_sync_collectors`), `share_budgets`, and `AggregatorService.aclose()` will cover them automatically.

## Impact analysis on all consumers

An exhaustive search across `vigie-api`, `vigie-web` (site + `android/` + `deploy/`), `vigie-display`, `meridien` (`ecran_autonome`), `vigie-windows`, and the production monitoring stack (`surveillance/`) identified every consumer of `/v1/health`, `/v1/providers`, and `/internal/metrics`:

| Consumer | File & line | Fields read & current behavior | Impact & deployment precaution |
|---|---|---|---|
| **Gatus (`Vigie public / API`)** | `deploy/vps/oracle/surveillance/config/config.yaml:27-37` (and disabled `Vigie (Deck)` at `109-119`) | Polls `GET /v1/health` every 2m; asserts `[STATUS] == 200`, `[BODY].status == ok`, cert > 240h. | **Breaking if left unchanged depending on alerting policy**: under the new rule, `status` becomes `"degraded"` when `open_meteo_hd`, `meteoalarm_atom`, both seismic feeds, or >20% of providers fail. Decide before deploy: either keep `[BODY].status == ok` so Gatus pages on core degradation, or relax to `[BODY].status == pat(ok\|degraded)` (or `!= down`) if `vmalert` handles provider-level alerts. |
| **Gatus (`API · sources de France`)** | `deploy/vps/oracle/surveillance/config/config.yaml:41-51` | Polls `GET /v1/health` every 5m; asserts `len([BODY].providers_summary.france_circuits_open) == 0`. | **Compatible**: `france_circuits_open` semantics are unchanged. |
| **`vmalert` (`vigie_providers_health`)** | `deploy/vps/oracle/surveillance/vmalert/alerts.yml:147-204` | Reads `vigie_api_provider_circuit_state`, `vigie_api_provider_errors_total`, `vigie_api_provider_calls_total`, `vigie_api_provider_budget_refusals_total`, `vigie_api_provider_cache_requests_total`. | **Compatible + expanded coverage**: registering `ski_snowfall` and `ecmwf_opendata` exposes their `circuit_state` and error metrics, bringing both under `VigieNonFranceProviderCircuitOpen` (30m warning). Follow-up: expose `vigie_api_provider_serving_stale` / `vigie_api_provider_health_status` gauges if `vmalert` should alert directly on `unhealthy` age expiration. |
| **Site (`vigie-web` `/sources`)** | `vigie-web/src/lib/server/vigie.ts:291,484-489`, `src/lib/types.ts:150-154`, `src/routes/sources/+page.server.ts:4-14`, `src/routes/sources/+page.svelte:20-38` | Calls `GET /v1/providers` (60s cache); maps `name` and `healthy: boolean \| null`. Green dot ("Answering") for `true`, red ("Not answering") for `false`. | **Backward-compatible, behavior improved**: `healthy` stays boolean, so no schema breakage. Once `healthy` becomes `false` on `OPEN` circuits, `/sources` stops showing "Answering" for broken sources serving stale RAM. Optional follow-up in `vigie-web`: read `status` / `serving_stale` to display a third amber "Cached fallback" badge. |
| **Site e2e & fixtures (`vigie-web`)** | `playwright.config.ts:70`, `scripts/record-fixtures.mjs:14-15`, `e2e/fixtures/health.json`, `e2e/fixtures/providers.json`, `e2e/site.spec.ts:278-282` | `playwright.config.ts` waits on HTTP 200 from `/v1/health`; `e2e/site.spec.ts` checks provider `name`s on `/sources`. | **Compatible**: no assertion on `status` or `healthy` values; fixtures can be re-recorded after API rollout. |
| **Container healthcheck & Caddy** | `vigie-web/deploy/deck/api-healthcheck.py:8-12` (mounted by `deploy/vps/vigie-api.container:23-24`), `deploy/vps/Caddyfile:80-81`, `vigie-api/Dockerfile:47-48` | Container check tries `/v1/health/live` first, falls back to `/v1/health` checking HTTP 2xx only. Caddy sets `no-store` on `/v1/health` and `/v1/providers`. | **Unaffected**: HTTP status remains `200` even when `status` is `"degraded"` or `"down"` (only `/v1/health` JSON changes). |
| **Home Assistant integration (`custom_components/vigie`)** | `custom_components/vigie/api.py:27,163-168`, `config_flow.py:141-149`, `stream.py:64-70`, `tools/fake_instance.py:131-139`, `tests_ha/payloads.py:11-12` | `VigieClient.health()` requires only `isinstance(status, str)` and `isinstance(version, str)`; `VigieStream._offers_push()` reads `version` and `scheduler.running`. | **Compatible**: does not compare `status == "ok"`. Keep `fake_instance.py` and `tests_ha/payloads.py` valid. |
| **Android app (`vigie-web/android/`)** | — | No calls to `/v1/health` or `/v1/providers` (uses per-route `stale`, `status`, `coverage`). | **Unaffected**. |
| **`vigie-display` (ESP32-P4)** | — | No calls to `/v1/health` or `/v1/providers` (uses `/v1/embedded/frame`, `/v1/snapshot`). | **Unaffected**. |
| **Méridien (`ecran_autonome/`)** | — | No calls to `/v1/health` or `/v1/providers` (uses `/v1/point`). | **Unaffected**. |
| **`vigie-windows` (.NET 10)** | — | No calls to `/v1/health` or `/v1/providers`. | **Unaffected**. |
| **API supervision dashboard** | `app/routers/dashboard.py:300,318-325,349-357` | Fetches `/v1/health`; renders `storage_journal_mode`, `scheduler`, `simulation_*`, and `providers[]` (`circuit_state`, `latency_ms`, `cache_age_s`). Does not read `status` or `p.healthy`. | **Compatible**: works unchanged; can optionally surface `health.status` badge and `serving_stale` indicator in the same PR or a follow-up. |
| **Docker smoke & CI** | `scripts/docker_smoke.sh:27-31`, `.github/workflows/ci.yml:65` | Asserts HTTP 200 and `grep -q '"status"'` on `/v1/health`. | **Compatible**. |
| **API test suite** | `tests/test_api.py:104-153`, `tests/test_attribution.py:340-372`, `tests/test_live_feeds_tool.py:414-422`, `tests/test_sources_page.py:23-25`, `tests/test_provider_history.py:270-277`, `tests/test_metrics.py:293-318`, `tests/test_home_assistant_contract.py:283` | `test_api.py` and `test_attribution.py` assert exact collector counts (`54 + networks`, `56 + networks`); `test_live_feeds_tool.py` checks `set(tool.CHECKS)` equality against `get_all_collectors()`. | **Requires coordinated test updates**: update collector-count assertions if `ski_snowfall` / `ecmwf_opendata` are configured in default test fixtures, and add a `check_ski_snowfall` (or explicit handling) in `tools/check_live_feeds.py` / `test_live_feeds_tool.py`. Add unit tests for `serving_stale`, `stale_health_max_age_s`, and `ok`/`degraded`/`down` transitions. |

### Rollout precautions

1. Deploy `vigie-api` first with the updated `ProviderHealth` fields and `get_all_collectors()` registration.
2. Verify `/v1/health` and `/internal/metrics` immediately after restart (`providers_summary.serving_stale == 0`, `providers_summary.unhealthy == 0`, `ski_snowfall` and `ecmwf_opendata` present when configured).
3. Apply the chosen Gatus condition for `Vigie public / API` (`config.yaml`) and reload Gatus / `vmalert` if needed so planned degradations match the desired paging policy.
4. Optionally update `vigie-web` (`/sources`) and `app/routers/dashboard.py` to render the intermediate `"serving_stale"` state.

## Consequences

- `GET /v1/health` and `GET /v1/providers` stop reporting open-circuit collectors as `healthy: true` indefinitely, and give operators and frontends a clear distinction between live (`healthy`), degraded-cached (`serving_stale`), and failed (`unhealthy`) sources.
- `GET /v1/health` `status` (`ok` / `degraded` / `down`) reflects core capability health rather than staying `"ok"` until every last collector fails.
- `ski_snowfall` and `ecmwf_opendata` gain Prometheus metrics, hourly SQLite provider history, `/v1/health` visibility, and clean HTTP client shutdown via `AggregatorService`.
- Existing clients (`vigie-web`, Home Assistant integration, Android, embedded displays, Windows app, container healthchecks) remain backward-compatible because all changes to `ProviderHealth` and `providers_summary` are additive and `healthy` keeps its boolean type.

## Alternatives considered

- **Keep `healthy: true` while `serving_stale` within `stale_health_max_age_s`:** Preserves the historical meaning of `healthy` ("can still answer from cache"), flipping to `false` only after the cap expires. Rejected because `/sources` on `vigie-web` translates `healthy: true` as "Answering" and `providers_summary.healthy` is naturally read as "upstream healthy"; separating `healthy` (`circuit != OPEN`) from `serving_stale` (`circuit == OPEN` and fresh-enough RAM cache) is unambiguous while keeping `serving_stale` explicitly observable.
- **Keep global `status` binary (`ok` / `degraded`) and add a separate `overall_state` field:** Avoids touching `[BODY].status == ok` in Gatus, but leaves the standard `status` field permanently misleading to any caller reading `/v1/health`. Updating `status` directly and coordinating the single Gatus rule is cleaner.
- **Return HTTP 503 on `/v1/health` when `"down"`:** Rejected because container healthchecks (`/healthcheck.py` fallback when `/v1/health/live` is absent) and Caddy would treat 503 as a dead process and restart `vigie-api`, which would destroy all in-memory `stale` caches during an upstream outage.
