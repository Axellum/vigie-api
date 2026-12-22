# 0104. Spatial tide wave and height layers on the map (EOT20)

> **Amended by [ADR 0105](0105-tides-fes2022b-and-refmar-harmonics.md)**: the map reads `app/data/tides-fes2022b-ocean.npz`
> (`app/services/tide_field.py`), not the EOT20 file named below.

- Status: accepted (Lot 0 implemented; client layers follow in separate pull requests)
- Date: 2026-12-21
- Relates to: [ADR 0015](0015-tides-from-a-global-model.md)

## Context

`GET /v1/tides` and `GET /v1/tides/coast` already compute tides locally from the bundled EOT20
harmonic model (`app/data/tides-eot20.npz`, CC BY 4.0, 17 constituents on a 1/8 degree grid, kept
only within `BAND_CELLS = 3` of land). That serves coastal points and a near-shore band, but it
cannot show how the tidal wave propagates across an open basin (such as the English Channel or the
Bay of Biscay).

Adding a new external provider or a nearshore bathymetry dataset would add licensing, size and
maintenance cost. The same EOT20 archive already held for ADR 0015 covers the global ocean between
66 S and 66 N.

## Decision

1. **Reuse EOT20 only** (no new external source). Extend `tools/build_tides.py` with `--ocean-only`
   to export a second, coarse open-ocean harmonic dataset (`app/data/tides-eot20-ocean.npz`):
   0.25 degree step between 66 S and 66 N (`529 x 1440` grid, `549,979` ocean cells of which
   `32,403` are marked coastal), 8 dominant constituents (`m2, s2, n2, k2, k1, o1, p1, q1`),
   quantized to 5 mm (`int16`) and delta-encoded along longitude. Cells where S1 or T2 exceeds
   20 cm are excluded, matching ADR 0015.
2. **Client-side time evaluation.** The API serves:
   - `GET /v1/tides/field`: version hash, grid bounds, format name (`vtid-1`), scale, disclaimer,
     EOT20 credit, and astronomical arguments (`phase_rad`, `omega_rad_s`, `factor`) at the current
     UTC hour.
   - `GET /v1/tides/field/grid?bbox=&v=`: a little-endian binary `vtid-1` slice (32-byte header,
     `u8` mask with `0` land/artefact, `1` open ocean, `2` coastal, optional 1-byte pad for even
     `i16` alignment, and `(constituents, 2, height, width)` `i16` real/imag constants,
     north-to-south rows, west-to-east columns). Large boxes automatically step down to 0.5 or
     1.0 degree to stay at or below `65,000` cells. When `v` matches the grid content hash, the
     response carries `public, max-age=86400, immutable`.
   Clients sum the 8 cosines locally when animating or scrubbing time, producing zero per-frame API
   calls.
3. **Three selectable map styles** in subsequent client PRs:
   - Shaded height field + high-water front (`dh/dt = 0`, `h > 0`) and upcoming isochrones (default).
   - Cotidal isolines (`PM`, `BM`, isochrones) and a rising/falling coastal ribbon.
   - Extruded coastal prisms (`fill-extrusion`) along the coastal band.
   *Amended on 2026-12-22, see below: these styles are replaced by three questions.*
4. **Scientific limits and attribution.** Heights stay relative to the model's mean sea level
   (MSL), never chart datum. The layer does not depict run-up on individual beaches or weather
   surge. Every response and UI mode keeps the EOT20 CC BY 4.0 credit and the "not for navigation"
   note.

## Measured figures (2026-12-21)

Built from EOT20 with `tools/build_tides.py --ocean-only`:

- `app/data/tides-eot20-ocean.npz`: **1,785,814 bytes** (shape `529 x 1440`, `549,979` ocean cells,
  `32,403` coastal cells).
- Comparison of the 8-constituent 0.25 degree ocean grid against the 17+17 coastal model over
  3 days from 2026-10-01 (10-minute step):
  - Brest (`48.25, -4.75` vs `48.375, -4.500`): RMS **11.2 cm**, max **25.9 cm**
  - Saint-Malo (`48.75, -2.00` vs `48.750, -2.000`): RMS **32.2 cm**, max **74.1 cm** (shallow-water
    constituents such as M4 are omitted from the visualization grid)
  - Le Havre (`49.50, 0.00` vs `49.500, 0.000`): RMS **24.9 cm**, max **51.2 cm**
  - Dunkerque (`51.25, 2.25` vs `51.125, 2.375`): RMS **11.8 cm**, max **26.5 cm**
  - New York (`40.50, -74.00` vs `40.625, -73.875`): RMS **5.0 cm**, max **9.7 cm**
  - Sydney (`-33.75, 151.50` vs `-33.875, 151.375`): RMS **3.8 cm**, max **7.5 cm**

## Consequences

- `vigie_api`: adds `app/data/tides-eot20-ocean.npz`, `app/services/tide_field.py`,
  `TideFieldResponse`, and the two routes above, with offline unit tests.
- No change to `GET /v1/tides`, `GET /v1/tides/coast`, or the embedded frame contract.
- Web, Android and Home Assistant card layers consume these endpoints in separate follow-up PRs.

## Amendment (2026-12-22): one question per view

The three styles of decision 3 showed the same height three ways, and none said what to look at. The website, the Android
application and the Home Assistant card replace them with three views, each with one question, one colour scale and one sentence:

- **Now**: high (blue) or low (sand) water, as the share of the tide reached; the vividness is the size of the tide; the crest of
  the high water is a thick line, with arrows where it goes.
- **When?**: the time until the next high water, with a line per hour.
- **How much?**: the range of the tide under way, in steps.

The clients work out the views from the same constants (`GET /v1/tides/field`, unchanged): the semi-diurnal part gives the phase and
the range, the diurnal part is added to the height. The prisms are gone, and with them the list of the coastal cells mostly covered
by land. Around France, the hours of ten ports, the gaps measured at the tide gauges and the estimated coefficients come from the
file the website makes (`/data/tide-ports.json`); the integration reads it every 10 minutes for all the cards, a minute
after a failure or an incomplete list (`vigie/card/tide_ports`). An instance without the website has the views without the ports.
