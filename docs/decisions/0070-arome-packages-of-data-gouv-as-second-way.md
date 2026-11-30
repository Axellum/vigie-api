# 0070. The AROME packages of data.gouv.fr, a second way for the maps when the portal fails

- Status: accepted. Builds on ADR 0038 (the forecast wind of the map), 0041 (the forecast rain), 0062 (one time axis, the clouds).
- Date: 2026-11-30

## Context

The wind, rain and cloud maps read Météo-France's AROME (France, 0.025 degree) and ARPEGE (Europe, the world) from the WCS of the API
portal (`public-api.meteofrance.fr`), with the key of the application, one request per field and per hour. When the portal does not
answer, answers an error (401, 403, 429, 5xx) or the budget of the key is used up, the maps keep the frames already made and stop
there: a long failure leaves the map empty hour after hour.

Météo-France also publishes AROME on data.gouv.fr ("Paquets Arome - Résolution 0,025°", Licence Ouverte 2.0, read on 2026-11-30): GRIB2
files on a public object store, without a key,
`https://meteofrance-pnt.s3.rbx.io.cloud.ovh.net/pnt/<run>/arome/0025/<package>/arome__0025__<package>__<steps>__<run>.grib2`, one
file per package and group of steps (`00H06H`, `07H12H` ... `43H48H`, `49H51H`). Read on 2026-11-30:

- the grid is the WCS's (12 W-16 E, 37.5-55.4 N, 1121 x 717 points, a bitmap outside the model's area), packed with CCSDS;
- `SP1` holds the wind at 10 m (`10u`, `10v`, instants) and the total precipitation (`tp`, accumulated from the start of the run,
  product template 4.8); `SP2` the low, medium and high cloud cover (`lcc`, `mcc`, `hcc`, instants from +1 h);
- no lightning density in `SP1` to `SP3`; AROME-PI (the rain every 15 minutes) is not in these packages;
- a file is 20 to 57 MB (`SP1` 97 messages for its first group); the store answers ranges of bytes and lists its keys;
- the runs of 00 and 03 UTC were whole 2 h 51 to 2 h 54 after their time, the run of 18 UTC on the 29th 5 h 06 after, the run of
  06 UTC still going at 4 h 47 (the WCS lists a run about 2 h after its time).

## Decision

**When a request to the portal for the AROME grid fails, that frame is made from the packages, and so are the frames of the next 10
minutes; the portal is then asked again.** A failure is what `httpx` raises (no connection, a timeout, an error answer) or the budget
of the key used up. A run the portal lacks (400 or 404) is not a failure: the packages, published later, do not have it either. When
the packages fail too, the portal's error is raised and the map engine does what it did before (the level waits). A run the packages
lack yet is a missing run: an older one is asked, as with the portal.

**A file is never read whole.** Its messages are found by walking it from its start, one request of 512 bytes per message (the length
of a message is in its first 16 bytes, its field and steps in its section 4); the walk stops at the message asked and is kept, so a
file is walked once whatever map asks. The message is read whole by a range of bytes and decoded by the code that decodes the portal's
answers, so a frame from the packages is the same image as one from the portal. The rain of the hour ending at step n is
`tp(0-n) - tp(0-(n-1))` (`tp(0-1)` for the first hour), what the packing makes below zero being zero. One reader serves the three
maps; the last 6 messages are kept (the rain of an hour reads the total of the hour before, read for the frame before).

The requests to the store have their own pace (600 a minute at most; in practice the time of an answer, about 0.1 s) and are not
counted in the budget of the portal's key. `second_source` in the health of each map (`GET /v1/health`) gives the frames made from
the packages, the requests and bytes sent to them, the failures of the portal that sent the map there and the last one. A failure
of the portal the packages made up for (or could not, lacking the run) is a failed read in the hourly history of the source (ADR
0069) but does not count towards the circuit breaker, since the map is served; a budget used up is not counted, as in ADR 0069.
When the packages fail too, the map engine counts the portal's failure as before, circuit breaker included.
`VIGIE_AROME_OPEN_DATA=0` turns the second way off.

The credits of the three maps name data.gouv.fr beside the portal: the source (Météo-France), the licence (Licence Ouverte 2.0) and
the date of the run stay the same.

**Not covered**: the ARPEGE grids (Europe, the world), the rain every 15 minutes (AROME-PI) and the lightning forecast. The vigie-meteo
gateway reads ARPEGE elsewhere; a second way for these is a later lot if the failures of the portal (ADR 0069, the history of the
failures) say it is worth it.

## Measured (2026-11-30, run of 03 UTC, real files, four steps from +9 h to +51 h)

| map | frames from the packages against the frames Oracle served from the portal | requests and bytes for one hour |
|---|---|---|
| clouds | identical, byte for byte | 24 to 45 requests (the walk of `SP2`), 0.83 to 0.95 MB |
| wind | identical, byte for byte | 20 to 38 requests (the walk of `SP1`), 1.3 to 1.5 MB |
| rain | identical but 0.01 to 0.04 % of the pixels, at the edge of the 0.1 mm/h class (a difference of two totals against the WCS's own hour) | 2 requests (the walk of `SP1` done for the wind), 1.0 to 1.2 MB |

An hour of the three maps took 3 to 5 s, the walk being most of it. A whole run of 48 hours is about 1,400 requests of 512 bytes
(the walks) and about 130 MB of messages, and only while the portal fails.

## Consequences

- A failure of the portal no longer empties the France grid of the three maps, for as long as data.gouv.fr publishes; the frames come
  later (the packages are 1 to 3 hours behind the portal), never mixed within a run (one run per level, ADR 0062).
- A long failure costs about 130 MB and 1,400 small requests to data.gouv.fr per run of AROME (every 3 hours).
- The portal is asked again every 10 minutes during a failure: one request, not the whole run.

## Not verified

- How often the portal fails (ADR 0069 will say).
- Whether the names of the files and the groups of steps stay as read on 2026-11-30 (a change makes the second way find nothing: the
  map then does what it did before).
- The rain of the packages against the WCS's `_PT1H` over a whole month (four steps measured).
