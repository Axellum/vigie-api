# 0062. One time axis for the forecast maps: wind, rain, clouds and the rain every 15 minutes

- Status: accepted. Amends ADR 0038 (forecast wind of the map as images) and ADR 0041 (forecast rain overlays): the hour they gave
  becomes the steps of one axis. Extends ADR 0055 (the lightning forecast shares the pacing).
- Date: 2026-11-29

## Context

The site's map had a slider on the radar of the first hour (PIAF, every 5 minutes) and, apart from it, a forecast wind and a forecast
rain that showed **one hour** (the wind) or **six lead times** (the rain: +1, +2, +3, +6, +12 and +24 h). The choice of 2026-11-29 is
one slider that all the layers follow: 5 minutes for the first hour (the radar, which exists), then every 15 minutes up to +6 h, then
every hour up to +48 h; the rain, the animated wind and a **new** cloud overlay (low, medium and high, each switchable) must have an
image at each step.

This is the API's half. The site (vigie-web) is done later by someone else; what it must read is at the end.

## Decision

### The routes

| Route | What | Steps |
| --- | --- | --- |
| `GET /v1/wind/field` | AROME France (0.025 degree, served every 2nd node), ARPEGE Europe (0.1) and world (0.25), as before | every hour from now to +48 h over France; every 3 hours (00, 03, 06 ... UTC) over Europe and the world |
| `GET /v1/rain/field` | the 1-hour total precipitation, three grids, as before | every hour from +1 h to +48 h over France; every 3 hours elsewhere |
| `GET /v1/rain/field` `nowcast` | **new**: the total of each quarter of an hour of the next 6 hours, AROME-PI (France and Corsica), as mm/h | every 15 minutes up to +6 h |
| `GET /v1/cloud/field` | **new**: low, medium and high cloud cover of AROME over France | every hour from now to +48 h |

Each image has its own immutable address (`.../{level}/{stamp}.png`): the stamp holds the step and the run (`2026112214-2026112209`:
valid 14 UTC, run 09 UTC; ten digits for an hour, **twelve for a quarter of an hour**: `202611292215-2026112921`), so an address never
serves two images and the answer of the route says which are there.

**Europe and the world every 3 hours, not every hour.** France is the product (AROME, hourly to +51 h). ARPEGE's world grid is a
2 MB file for each step of each parameter (measured: 1.56 MB for one component of the wind, 2.08 MB for the rain), and 48 hourly steps of
the world would cost more than all of France. A 3-hour step of ARPEGE, on UTC multiples so that the steps do not move from one hour to the
next, is 17 steps of the wind and 15 of the rain. The site interpolates in time or shows the nearest step; the hour slider is
the same. If the world is wanted every hour, it is a change of one number (`step_s` of the level) and a cost (below).

**Clouds: AROME over France only, for now.** ARPEGE has the same three parameters on the portal and could be added as the rain and the wind
have it, but each step would be three more requests of a 1.5 to 2 MB file for a grid that the site does not yet draw; the answer's `levels` has one entry, `france`, and the code keeps a list of levels, so a grid is an
addition, not a change of shape.

**The data, not a drawing.** The cloud image holds the numbers: red the low cloud cover, green the medium, blue the high one
(`percent = byte / 255 * 100`, values a hair outside 0-100 are clamped), alpha 255 where the model has a value and 0 outside its
domain, rows linearly spaced in Web Mercator Y over `bounds`, like the rain overlays. The site chooses the colours, the texture and the
opacity of each layer and may switch each one.

**Licence and credit.** As for the rain and the wind: Licence Ouverte 2.0 (Etalab), with the source named and the date of the run in the
answer (`run_utc`, `run_at` of each level), the data resampled but not altered (the credit says every 2nd node, the average on blocks
of 4 by 4 for AROME-PI, the 15-minute total expressed as an hourly rate). A forecast, not an observation; not for safety.

### The shape of the answers (compatibility)

- **Wind**: every field of before is kept. `image`, `valid_at` of a level are the step **nearest to the hour of the answer** (the
  earlier one when two are as near), as before; **`frames`** is new: for each level, every step of the axis, each with `valid_utc`,
  `valid_at`, `lead_hours`, `image`, `scale_ms`, `size_bytes`. The site, the Android app and the Home Assistant card read `image`
  and keep working; `valid_utc` at the top of the answer is still the hour nearest to now.
- **Rain**: `levels[].frames[]` keeps its fields (`stamp`, `valid_utc`, `valid_at`, `lead_hours`, `url`, `size_bytes`); there are more of
  them and not only the six lead times. `nowcast` is new (`null` when AROME-PI is off or could not be read): `bounds`, `width`, `height`,
  `min_zoom`, `run_utc`, `run_at`, `frames[]` (`stamp`, `valid_utc`, `valid_at`, `url`, `size_bytes`), `note`; its `legend` is the one of the
  rain (`legend` of the answer), in mm/h.
- **Clouds**: a new answer, shaped as the rain's: `status`, `base_utc`, `base_at`, `stale`, `projection`, `layers` (what each channel holds),
  `levels[]` (`id`, `model`, `bounds`, `width`, `height`, `min_zoom`, `run_utc`, `run_at`, `frames[]`), `licence`, `attribution`, `note`.

Example (cut):

```json
{
  "status": "ok", "base_at": "2026-11-29T16:00:00Z", "stale": false, "projection": "mercator",
  "layers": {"red": "low", "green": "medium", "blue": "high", "alpha": "model_domain", "scale": "value_percent = byte / 255 * 100"},
  "levels": [{
    "id": "france", "model": "AROME", "bounds": [-5.5, 47.5, -3.0, 49.0], "min_zoom": 5.0, "run_at": "2026-11-29T12:00:00Z",
    "frames": [{"stamp": "2026112916-2026112912", "valid_at": "2026-11-29T16:00:00Z", "lead_hours": 0,
                "url": "/v1/cloud/field/france/2026112916-2026112912.png", "size_bytes": 253585}]
  }]
}
```

### How the images are made: in the background, a run at a time

Until now an answer was made **at the visitor's request** for the hour nearest to now (a few requests, 1.4 to 6 s of work). 48 hours
of three grids is about 340 requests: no visitor can wait for them. `app/collectors/map_frames.py` is the engine the four collectors share:

- A **frame** is one step of one level of one run. The collector holds frames keyed `(level, run, valid)` and serves, for each level,
  **one run**: the newest that has every step its length allows, else the run that has the most (so a run still being published
  does not hide the one before it, and a half-finished one is not shown mixed with it).
- The first read of a level that has nothing makes **one** frame in the request (the one of the hour), so a cold start answers after one
  file of each level (10 to 15 s measured from a desktop computer, the portal taking 0.2 to 10 s a file), and the rest is made by a **fill in the background**, nearest step first, the levels in turn. The answer
  grows as the fill goes; right after a new run a level may have fewer steps for a few minutes, which the answer shows by listing only what exists.
- A run is **published step by step** by the portal: a step that the portal answers 404 for is asked again after 10 minutes (and a run
  that lacks its first step is left for 15 minutes), a step that cannot be read is left and the others go on, a level that fails (the
  portal's 5xx, the network) waits 10 minutes while the others go on. The circuit breaker and the budget stop everything as before.
- The frames of **the two newest runs** are kept (memory and `VIGIE_MAP_IMAGES_DIR`, as in ADR 0038) with the steps of the last 4 hours;
  a restart reads them back and asks the portal only for a newer run.
- The scheduler's half-past loop (`_maps_loop`) starts the fill of the coming hour before the half past, as it did for one image, and
  only for a map asked within the last day.

### The portal: requests, spacing and the budget

The portal's plan is **50 requests a minute for each API** (AROME, ARPEGE, AROME-PI), for the application's key, whoever asks.
One request is one step of one parameter; a range of time is refused (InvalidSubsetting, measured 2026-11-29), so there is nothing to
batch.

**Spacing.** `Pacer`s (`map_frames.py`) give each reader of an API its slot: **30 a minute to AROME** (the wind, the rain, the
clouds and the lightning of ADR 0055 share it), **12 a minute to ARPEGE**, **12 a minute to AROME-PI**. The collectors' requests are
sequential, so a run is read at the pace of its API, not in a burst. The call budget (`budget.py`, 45 of the 50 a minute) is the second
wall, **one budget for the AROME and ARPEGE collectors together** (stricter than the portal, which counts each API: the pacers add up to
42), and a separate one for AROME-PI, whose API the vigie-meteo gateway also reads (96 + 24 requests a run at 20 a minute, as noted in
`budget.py`, **not measured here**): 12 + 20 stays under 50.

**Before and after** (computed from the steps of the code, the sizes measured on 2026-11-29 evening):

| | Before | After |
| --- | --- | --- |
| Wind, a new AROME run | 2 requests an hour | 98 (49 hours, 2 components) |
| Wind, a new ARPEGE run | 4 an hour | 68 (17 steps, 2 grids, 2 components) |
| Rain, a new AROME run | up to 6 an hour | 48 |
| Rain, a new ARPEGE run | up to 12 an hour | 30 (15 steps, 2 grids) |
| Clouds, a new AROME run | none | 147 (49 hours, 3 layers) |
| Rain every 15 minutes, a new run | none | about 22 (the quarters to come) an hour |
| Lightning (ADR 0055) | about 400 a day | unchanged, but paced with the others |
| **Average** | about 40 an hour, about 1,000 a day | **about 150 an hour, about 3,700 a day** (AROME 2,744, ARPEGE 392, AROME-PI 528) |
| **Peak a minute** | bursts of 4 (rain) to 6 (wind) requests at once | **30 to AROME, 12 to ARPEGE and 12 to AROME-PI at most**, 42 for AROME and ARPEGE together; 45 is the wall |
| Time to read a new run | a few seconds | AROME about 20 minutes (340 requests at the 16 a minute measured, 30 at most), ARPEGE about 9 minutes (98 at 11 a minute measured, 12 at most), AROME-PI about 2 minutes |

**Bytes read from the portal** (one file each, measured 2026-11-29, the portal's answers): the wind 1.10 MB a component over France, 0.58
over Europe and 1.56 over the world; the rain 1.43, 0.77 and 2.08 MB; the clouds 0.77 MB a layer; AROME-PI 3.47 MB a quarter. A new AROME
run reads about 290 MB (without the lightning), a new ARPEGE run about 115 MB, an AROME-PI run about 76 MB: **about 4.6 GB a day** (it was
about 0.8). **Kept** (memory and disk, two runs of each level, the PNGs measured on the real fill below: wind 189 KB a frame over France, 111 KB over Europe, 271 KB over the
world; rain 6, 10 and 21 KB; clouds 205 KB; AROME-PI 3 KB when nearly dry): about 25 MB a set of runs, **about 50 MB in all**.

**What was reduced to stay in budget.** Nothing in the horizon: 48 hours stays 48 hours over France (the cost is real but spaced: at
most 30 a minute, under the portal's 50 and the budget's 45). What costs the most is held back instead: the world and Europe every
3 hours, not every hour (a third of the requests of the world); the clouds over France only; AROME-PI only while a visitor asked for
the map, and only the quarters still to come. Should the portal's quota or the server's disk prove too tight, the next levers are the
horizon of the world (`HOURS_AHEAD`), the 3-hour step after +24 h over France, and the number of runs kept.

**Measured: one real fill** (2026-11-29, 22:2x to 22:34 UTC, from a desktop computer, the four collectors together).

- 244 requests in 538 s (AROME 142, ARPEGE 98, AROME-PI 4): 240 answered 200 and 4 answered 404; 262 MB read; **no budget refusal**.
  Most requests in any minute: 31 to AROME, 13 to ARPEGE, 43 to both together, 4 to AROME-PI (the pacers' 30, 12 and 42, give or take one
  for the timing of the sleeps). The effective AROME rate was about 16 a minute, since the collectors run one after the other and the portal
  answers in 0.2 to 6 s a file.
- Both ARPEGE levels came out complete (wind 17 + 17 steps, rain 15 + 15). **The AROME run of 18 UTC was still being published**: a probe at
  22:47 got 200 for +16 h to +28 h and 404 for +40 h. The fill kept 24 steps of the wind, 19 of the rain and 22 of the clouds over France and
  waits for the rest (the gap rule above); the 22 UTC run of AROME-PI had 2 steps out of about 22. The answer lists what exists. How long the
  portal takes to publish a whole run is therefore **not measured**.
- 270 files, 16.6 MB on disk for what was made.

### AROME-PI: the API reads the portal, the gateway is not asked

The gateway (`Axellum/vigie-meteo`, read on 2026-11-29) already downloads AROME-PI for its point forecast (`GET /v1/shortterm`), but its
routes give points (`/v1/shortterm`, `/v1/rain-nowcast` for a point), the PIAF radar as tiles (`/v1/rain-nowcast/tiles`, `/v1/radar/...`)
and no grid of AROME-PI. So the API reads the WCS itself (one step a request, `time(<seconds after the run>)`, the box of France and
Corsica `long(-6,10.5)`, `lat(41,51.5)`, 3.47 MB a frame). **Change to ask of the gateway** (not made here): a route that gives the
reduced grid it already holds for each step of the run, e.g. `GET /v1/shortterm/grid?step=` with the 0.04-degree blocks. It would save this
API's 22 requests and 76 MB an hour, and the two readers would no longer ask the portal for the same run.

**Done on 2026-11-30** (vigie-meteo `GET /v1/shortterm/grid?run=<unix seconds>&step=<1..24>`): the gateway gives the 15-minute total of
a step of a run it holds, on its blocks of 0.04 degree (the mean of 4 x 4 points, the very blocks this API used to average), as 16-bit
floats compressed; with `VIGIE_METEO_GATEWAY_URL` set, the collector reads that and asks the portal nothing. The gateway keeps a run
only once it is whole, a few minutes after the portal starts publishing it: until then it answers 404 with the runs it holds in
`X-Aromepi-Runs`, and the step waits as a step not yet published does (`MISSING_RETRY_S`, the older run serving meanwhile), so a new
run reaches the map some minutes later than when it was read step by step from the portal. Any other failure of the gateway (no
answer, an error, an answer that is not the grid, a 404 without that header, as from a gateway without the route) sends the step to the
portal as before. The 22 requests an hour of the table above become none while the gateway answers.

## What the site must read

1. **Wind**: `levels[].frames[]` (image per step, `lead_hours`, `valid_at`); `image` stays the step nearest to now. A level's steps are
   not the same for every level (hourly over France, every 3 hours elsewhere): choose, for the slider's time, the frame of each level
   nearest to it (the earlier one when two are as near, as the API does), and the finest level that has a frame.
2. **Rain**: `levels[].frames[]` (hourly for France, every 3 hours elsewhere, `lead_hours` from the base hour) and **`nowcast.frames[]`**
   for the 15-minute steps (its `url` has a twelve-digit stamp: the site's `RAIN_FIELD_STAMP` and the proxy route
   `/data/rain-field/...` accept ten digits today and must accept twelve).
3. **Clouds**: `GET /v1/cloud/field`, `levels[0].frames[]`, decode the PNG to the three percentages and draw the layers as it likes.
4. The slider: 5 minutes the first hour (PIAF), `nowcast` to +6 h, then the hourly frames; the answers say `run_at` for the credit.
5. The three answers change as the fill goes: read them again (they are cached 5 minutes, `max-age=300`) while a level lacks steps
   (`frames` shorter than what the run allows, in the first minutes after a run), and keep the old address of an image: it stays valid
   for as long as the image is kept (two runs).

## What is not done, and what is not verified

- **Not deployed.** Nothing has run on the server; the figures above are computed from the code's steps and measured on single files
  (and on one real fill from a desktop computer, in the section above), not on a day of the live server.
- **The gateway**: gives its grid since 2026-11-30 (above).
- **Not verified**: how the cloud layers compare with satellite images, and how AROME defines low, medium and high (the credit says "of the
  model" and no more); how often a run is published step by step and how long it takes at the portal (the fill expects and handles it);
  the memory of the process with 50 MB of images kept on the real server; the site, which was not touched.
- Cloud and 15-minute rain for Europe and the world, the world rain every hour: not done (cost above).

## Consequences

- The API sends about three and a half times more requests to the portal than before, at a steady, paced rate; the budget's dashboard
  (`GET /v1/providers`) shows them as one group for AROME and ARPEGE and one for AROME-PI.
- A new map layer is a collector with five small hooks (`targets`, `candidate_runs`, `can_hold`, `make_frame`, the stored form) over the
  engine of `map_frames.py`, not a new copy of the fetching.
- The 12 requests a minute to ARPEGE make a new run take about 8 minutes: the old run serves meanwhile.
