# 0101. The intensity of the rain of now measured by the radar

- Status: accepted. Amends ADR 0082 ("it rains now" measured by the radar); builds on ADR 0100.
- Date: 2026-12-20

## Context

ADR 0082 reads "it rains now" on the latest radar image and sets `current.weather_code` of `GET /v1/point` from it, but only in two
ways: rain measured turns a code without precipitation into rain, at the rate measured; nothing measured within 1 km turns a code
of rain into an overcast sky. A code of precipitation of the model is kept as it is: "the model knows rain from snow or a
thunderstorm". It also kept the model's intensity, which ADR 0082 did not discuss.

On 2026-12-20 at 16:45 (Paris time), at a test place in France, the radar measured the class of 16 to 32 mm/h on the place, the
forecast's step of now gave 0 to 2 mm/h, and the model said slight rain (61). The weather code of now stayed 61: the card of Home
Assistant wrote "light rain" under a heavy thundery shower, and the weather entity said `rainy`, not `pouring`. The model's
intensity is the hour's of a grid of kilometres; the radar measures the 5 minutes just over on the place.

## Decision

**Where the radar measures rain on the place** (ADR 0082: at least 0.1 mm/h in the pixel of the place, or 0.5 mm/h within 1 km),
the intensity of the model's rain is the radar's; the kind stays the model's:

- rain (61, 63, 65) and showers (80, 81, 82) keep their family and take the intensity of the rate measured: slight below 2 mm/h,
  moderate below 8, heavy from 8 (see the bounds below). The rate is the strongest class measured within 1 km, the pixel of the
  place included, whether that pixel is wet or dry, for the reason ADR 0082 reads the disc of 1 km: the drops measured some
  hundreds of metres up drift with the wind before they reach the ground, and a place lies anywhere in its 500 m cell. A code
  without precipitation turned into rain takes the same rate.
  (This was decided at the review of this change, by the session that led it, not quoted from the owner: a first version read the
  pixel of the place first, and lowered a heavy rain of the model to a slight one under 0.1 mm/h in that pixel with 16 mm/h within
  1 km.) The bound of rain measured does not move: the lightest class alone within 1 km is not rain measured. A rate below the
  model's lowers it too: 0.5 mm/h measured within 1 km where the model says heavy rain is a slight rain.
- drizzle (51, 53, 55) is kept under a slight rate and becomes rain (63, 65) at a moderate or heavy one. The radar cannot tell a
  drizzle from a slight rain (both are its first classes, and ADR 0082 leaves drizzle to the model for that reason), but a rate of
  2 mm/h or more is not a drizzle: it is the case of 2026-12-20 with another code of the model.
- thunderstorms (95, 96, 99), snow (71 to 77, 85, 86), freezing drizzle and freezing rain (56, 57, 66, 67) stay the model's: the
  radar's classes do not say hail, snow or ice, and a code of thunderstorm already tells the worst.
- the model's rain under freezing temperatures keeps its family: the model knows rain from snow (ADR 0082); only a code without
  precipitation turns into snow under 0.5 °C.

**Where rain now is the forecast's step of now with a shower within 5 km alone** (ADR 0100: nothing measured on the place nor within
1 km), the model's code is kept as it is: the classes of the radar a few kilometres away are not the place's, and the forecast's
step is a forecast.

**The bounds: moderate from 2 mm/h, heavy from 8** (`MODERATE_FROM_MM_H`, `HEAVY_FROM_MM_H` of `app/services/rain_now.py` and of
`custom_components/vigie/rain_now.py`), for a code without precipitation turned into rain as well: they replace the bounds of
2.5 and 7.6 mm/h of ADR 0082. The radar gives classes (0.1, 0.5, 1, 2, 4, 8, 16, 32, 64 mm/h, the lowest rate of each): the
bounds of the WMO, 2.5 and 7.6, fall inside the classes of 2 to 4 and of 4 to 8 mm/h. Set on the edges of the classes, each class
goes where most of it lies: up to the class of 1 mm/h slight, the classes of 2 and 4 moderate, from the class of 8 heavy. The
owner chose these bounds on 2026-12-20 at 17:21 (Paris time), answering the question of the bounds of the intensity:
« C : 2 et 8 mm/h (Recommandé) ». The
words of the app and of the card for the rain of the hour (moderate from 1 mm/h, heavy from 3) are to be set on the same bounds
in a change of their own.

**Where it goes.**

- `current.weather_code` of `GET /v1/point` (compact or not); `current.model_weather_code` keeps the model's code when it changes.
- The frame: field 13 of the `GPS` zone is that code (`docs/embedded-frame.md`, unchanged).
- The Home Assistant integration sets the code of now the same way between two reads of `/v1/point`
  (`custom_components/vigie/rain_now.py`, checked against the API's by `tests/test_home_assistant_contract.py`). Its weather entity
  follows the code: `pouring` for heavy rain or violent showers (65, 82), `rainy` for slight or moderate ones; the table of the
  conditions is unchanged.
- The site (vigie-web) words the weather of now from `current.weather_code` (`skyLabel` of `src/lib/weather.ts`): it follows with
  no change of its own.

## Consequences

- No new request and no new field: the classes are already read for "it rains now".
- **A class, not a rate.** The rate is the lowest of its class (ADR 0082): the class of 2 to 4 mm/h is read as 2, moderate; the
  class of 4 to 8 as 4, moderate; the class of 8 to 16 as 8, heavy.
- **The bar of now of the card and of the app** reads the class of the pixel of the place first, and the disc of 1 km only when
  that pixel is dry (`vigie-card.js`, `Models.kt` of vigie-web): with a trace in the pixel and a heavy shower within 1 km, the code
  of now says heavy rain and that bar a slight one, until they read the strongest class as well.
- **Until the app and the card take the same bounds**, two classes are worded differently on the same screen: the class of 1 to 2
  mm/h is a slight rain for the code of now and a moderate one for the words of the hour, the class of 4 to 8 a moderate rain for
  the code and a heavy one for the words of the hour.
- **Showers.** A heavy shower measured turns the model's 80 or 81 into 82, which the WMO table calls violent showers.
- **The steps of the hour are unchanged**: `rain_nowcast` keeps the forecast's rates; the card and the app word the rain of the hour
  from them and from the radar's rate of now, with their own bounds.

## Alternatives not taken

- **The model's code kept, the intensity said elsewhere** (a field of its own): the clients that word the weather from the code
  (the site, the card and the weather entity of Home Assistant) would all have to read it.
- **The intensity of the forecast's step of now** where rain now is the forecast's alone: it is a forecast made a quarter of an hour
  before (ADR 0100), not a measure; the model's code stays.
- **Every code of precipitation set from the radar** (snow and thunderstorms included): the radar's classes say how much falls, not
  what falls.
- **The bounds of the WMO read on the lowest rate of a class** (2.5 and 7.6 mm/h, those of ADR 0082): the class of 2 to 4 mm/h,
  mostly above 2.5, would be a slight rain, and three classes would be worded differently by the code of now and by the words of
  the hour of the app and of the card.
- **The bounds of the app and of the card** (moderate from 1 mm/h, heavy from 3): one set of bounds everywhere at once, but a
  heavy rain, and violent showers (82), from the class of 4 to 8 mm/h.
