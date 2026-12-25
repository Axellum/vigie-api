# 0119. In France the chance of rain is that of ECMWF's ensemble, asked by its name

- Status: proposed. Changes the source of `rain_probability_pct` and `precipitation_probability_pct` in part of France.
- Date: 2026-12-25

## Context

The models of Météo-France that give the weather of France (ADR 0028) have no chance of rain. It is read from Open-Meteo
(`precipitation_probability`, model `best_match`): the share of the members of one ensemble with at least 0.1 mm in the hour.

`best_match` picks the ensemble by place. On our own instance, at 92 stations of Météo-France, it was ECMWF's (51 members) at 79 and NOAA's
GEFS (31 members) at 13, all in the west and the south: Loudervielle, Saint-Nazaire, Noirmoutier, Taurinya, Saint-Goazec, Vannes, Istres,
Biarritz, Cassis, Carcassonne, Luchon, Nozay and Montaut. Two neighbouring towns could so be given the chances of two different ensembles,
and where GEFS was used the chance stopped after about ten days, where ECMWF's covers the fourteen.

### What was measured

Both ensembles against the rain gauges of those stations, by steps of 3 hours, rain being 0.2 mm or more: 30 runs of 00 UTC, one every 13 days
from 2025-12-02 to 2026-12-14. The chance is worked out from the members as Open-Meteo does (compared with the published series first). At the
13 stations where GEFS was served:

| | Brier skill, day 0 | Brier skill, days 1 to 5 | False alarms, days 1 to 5 (as much rain found) |
|---|---|---|---|
| GEFS, as served | 9.3 | 16.3 | 47 % |
| ECMWF, the same formula | 23.9 | 21.9 | 40 % |

ECMWF minus GEFS: +14.6 points on day 0 (95 % interval 4.3 to 27.7) and +5.6 on days 1 to 5 (1.1 to 10.0), the runs being drawn again.

**What this does not show.** The comparison at those 13 stations was added after the first results were seen, so it explores more than it
proves; 30 runs and 13 stations are few; no other year was tried. Over the 92 stations, each ensemble being set right by the same method,
ECMWF's was the better one too, by an amount that is clear at some of the ranges only.

## Decision

**Inside the box where the Météo-France models give the weather, the chance of rain of the days and of the hours is asked of
`models=ecmwf_ifs025`**, for the fourteen days (`app/collectors/rain_chance.py`).

- It is one request per cell for both (one model, one variable), sent together with the parts of `best_match` and kept in an entry of its
  own, an hour. It is set on the days and on the hours each time they are read, joined by time: the day and its hours always say the same
  ensemble. Nothing else of the parts changes.
- **The weather waits for it one second at most** (`RAIN_CHANCE_WAIT_S`), every queue included; the read goes on alone and serves the next
  caller. The instance is slow in the minutes after it rewrites a large model, ECMWF's among them. So that the reads left behind do not take
  the places of the weather, two at most are made at once, of the six the instance has for everything; one is given up after two seconds, and
  no other is made for a minute, in any cell. Simulated with a chance that never comes, twelve cells asked eight at a time: a place asked right
  after them waited 4.8 s without these limits, and 0.03 s with them.
- **Only our own instance is asked, never the public API.** An install without one keeps `best_match`'s chance.
- When a read fails, the last chance read stands for six hours (ECMWF runs every six), then `best_match`'s comes back, as for a time ECMWF
  has no value for. An answer that cannot be used is asked again after five minutes. It counts neither for the breaker of the source nor for setting the instance
  aside; a warning says it in the log, once an hour at most.
- No altitude is asked: the chance is the same at every altitude of a place.
- The box is a rectangle: the places of the neighbouring countries inside it get ECMWF's chance too.
- Elsewhere (the overseas territories included) nothing changes: nothing was measured there.

The chance stays the ensemble's own figure. It is not corrected here: the same measures say that it is close for a whole day (rain of 0.5 mm or
more) and too high for a single hour, but a corrected figure would be worked out by Vigie, no longer a source's, and is a decision of its own.

## Consequences

- One more small request an hour to our own instance per cell of France that is asked, the main towns read ahead included, and about 2 kB of
  memory per cell (2,048 cells at most).
- After a restart, or when the instance has been silent for more than six hours, a place of the west can get GEFS's chance for a while, and
  its last days unknown, as before this change.
- Checked on 2026-12-25 against the instance of the server, read only: the chance changed at Brest, Nantes, Biarritz, Marseille, Istres and
  Carcassonne, and was the same as before at Paris, Lille, Lyon, Strasbourg, Bordeaux and Ajaccio; every other value read was identical.
  On that day at Brest, the chance of the 28th went from 19 to 29 % and the four last days, unknown before, had one.
- Near the west coast the chance of a place changes at once when this is put online, up or down.
- The clients have nothing to change: same fields, same meaning.
