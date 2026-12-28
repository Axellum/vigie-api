"""The page of a day (sketch 1A chosen by the owner on 2026-12-22): a touch on an hour, a day or the title of a strip opens it.

Its rules are the ones of the Android app's page (`DayScreen` of vigie-web): today is the 24 hours from now, the other days go from
midnight to midnight at the place; one sentence worked out on the hours drawn, none claimed of a day read in part; the wind, said
for the day where its hours have none, never spread over them. The page and the card run in Node; the look, the finger and the mouse
are checked in a browser.
"""

from __future__ import annotations

import copy
import json
import re
import shutil
import subprocess
from typing import Any

import pytest

from custom_components.vigie.card import CARD_FILE

from .conftest import FIXTURES
from .test_card_season import text

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed here (it is in CI)")

DAY = 86400
MIDNIGHT = 1_797_894_000  # Tuesday 2026-12-22 0:00 in Paris (UTC+1)
NOW = MIDNIGHT + 15 * 3600 + 1200  # 15:20
HOURS = 14 * 24

RUNNER = r"""
const fs = require('fs'), vm = require('vm');
const input = JSON.parse(fs.readFileSync(0, 'utf8'));
class El { constructor() { this.style = {}; this.innerHTML = ''; } }
const context = { console, HTMLElement: El, customElements: { get: () => undefined, define: () => {} }, clearInterval() {}, setInterval() {} };
context.window = context;
vm.createContext(context);
vm.runInContext(`Date.now = () => ${Number(input.now_ms)};`, context);
vm.runInContext(fs.readFileSync(process.argv[1], 'utf8'), context, { filename: 'vigie-card.js' });
context.__input = input;
process.stdout.write(vm.runInContext(`(() => {
  const i = __input, c = makeContext(i.lang, true, i.width, i.data, { type: 'custom:vigie-card', _pages: ['home', 'details'], ...i.config });
  Object.assign(c, i.ctx);
  const page = pageDetails(c), v = c.dayView, at = (k) => ({ ...v.view(k), t: v.rows[k].t });
  const card = new VigieCard(), did = [], home = pageHome(c);
  card._render = () => { did.push(card._page); card._dayView = v; };
  card._config = {}; card._visible = ['home']; card._page = 'home'; card._defil = { d: 40 };
  const say = () => ({ page: card._page, day: card._day && { date: card._day.date, time: card._day.time }, defil: card._defil });
  card._openDay('2026-12-24', '.x'); const opened = say();
  card._dayView = { ...v, index: 9 }; card._dayGo(v.days[3]); const other = say();
  const back = [card._dayBack(), say(), card._focusNext, card._dayBack()];
  card._openDay(String(v.rows[2].t)); const hour = say(); card._go('home'); const gone = say();
  card._openDay(null); card._config = { idle: 'return' }; card._touched = 1; card._clockSync = () => {}; card._idle(); const idle = say();
  card._openDay('2026-12-24'); card._config = { idle: 'cycle' }; card._touched = 1; card._cycled = 0; card._idle(); const cycle = say();
  return JSON.stringify({ page, home, days: v.days, day: v.day, index: v.index, first: v.rows[0].t, hours: i.at.map(at), opened, other, back, hour, gone, idle, cycle });
})()`, context));
"""


def answer(**changes: Any) -> dict[str, Any]:
    """Made up: 14 days, a dry one at 5 to 10 °C each; 72 hours with everything, then the series of 14 days."""
    temps = [5 + 5 * (1 - abs((h % 24) - 14) / 14) for h in range(HOURS)]
    first = 15  # the API serves no hour gone by
    point: dict[str, Any] = {
        "coordinates": {"lat": 43.48, "lon": -1.56}, "utc_offset_s": 3600, "weather_provider": "Météo-France AROME",
        "weather_attribution": "Météo-France", "current": {"temp_c": 9.0, "weather_code": 3},
        "hourly": [{"time_utc": MIDNIGHT + h * 3600, "temp_c": temps[h], "feels_like_c": 4.0, "precipitation_mm": 0.0,
                    "precipitation_probability_pct": 10, "wind_kmh": 12.0, "wind_gust_kmh": 30.0, "wind_deg": 225, "weather_code": 3,
                    "is_day": True} for h in range(first, first + 72)],
        "daily": [{"date": f"2026-12-{22 + d}" if d < 10 else f"2027-01-0{d - 9}", "tmin": 1.0, "tmax": 20.0, "code": 3, "rain_mm": 0.0,
                   "wind_max": 28.0, "gust_max": 59.0, "uv_max": 1.0, "sunshine_h": 4.0, "rain_probability_pct": 20} for d in range(14)],
        "temp_hourly": {"start_utc": MIDNIGHT + first * 3600, "interval_minutes": 60, "temp_c": temps[first:]},
        "rain_hourly": {"start_utc": MIDNIGHT + first * 3600, "interval_minutes": 60, "mm_per_step": [0.0] * (HOURS - first)},
        "code_hourly": {"start_utc": MIDNIGHT + first * 3600, "interval_minutes": 60, "code": [3] * (HOURS - first)},
    }  # fmt: skip
    point.update(changes)
    return point


def rain(point: dict[str, Any], day: int, hours: dict[int, float], *, code: int = 61, gust: dict[int, float] | None = None) -> dict[str, Any]:
    """The point with some rain (mm) at some hours of a day, in the 72 hours and in the series."""
    out = copy.deepcopy(point)
    for h, mm in hours.items():
        out["rain_hourly"]["mm_per_step"][day * 24 + h - 15] = mm
        out["code_hourly"]["code"][day * 24 + h - 15] = code
    for x in out["hourly"]:
        d, h = divmod((x["time_utc"] - MIDNIGHT) // 3600, 24)
        if d == day and h in hours:
            x.update(precipitation_mm=hours[h], weather_code=code)
        if d == day and gust and h in gust:
            x["wind_gust_kmh"] = gust[h]
    return out


def day(point: dict[str, Any] | None = None, asked: str | None = None, *, time: int | None = None, lang: str = "fr", width: int = 412,
        warnings: list[dict[str, Any]] | None = None, at: tuple[int, ...] = (), config: dict[str, Any] | None = None,
        now: int = NOW, back: str | None = None, quakes: dict[str, Any] | None = None) -> dict[str, Any]:
    data = {"point": point or answer(), "warnings": {"max_level": "none", "vigilances": warnings or []}, "forest_fire": None, "earthquakes": quakes,
            "tides": None, "normals": None}
    run = subprocess.run(
        ["node", "-e", RUNNER, str(CARD_FILE)], capture_output=True, text=True, encoding="utf-8", check=False,
        input=json.dumps({"lang": lang, "width": width, "now_ms": now * 1000, "data": data, "at": list(at), "config": config or {},
                          "ctx": {"dayAsked": asked, "dayTime": time, "dayBack": back}}),
    )  # fmt: skip
    assert run.returncode == 0, run.stderr
    return json.loads(run.stdout)


def nowcast(rates: dict[int, float] | None = None) -> dict[str, Any]:
    """The radar's hour by 5 minutes from now, dry but for the steps given."""
    return {"start_utc": NOW - NOW % 300, "interval_minutes": 5, "rate_5m_mm_h": [(rates or {}).get(i, 0.0) for i in range(12)], "attribution": "Météo-France PIAF"}


def sentence(out: dict[str, Any]) -> str:
    found = re.search(r'jr-ph">(?:<b>(.*?)</b>)?', out["page"])
    return text(found.group(1) or "") if found else ""


def test_today_is_the_24_hours_from_now_and_another_day_goes_from_midnight_to_midnight() -> None:
    today, thursday = day(), day(asked="2026-12-24")
    assert today["first"] == MIDNIGHT + 15 * 3600 and today["index"] == 0
    assert thursday["first"] == MIDNIGHT + 2 * DAY and thursday["index"] == 12  # it opens on noon
    assert len(today["days"]) == 14 and today["days"][0] == "2026-12-22" and today["days"][-1] == "2027-01-04"
    assert "Jeudi 24 décembre" in text(thursday["page"]) and "Mardi 22 décembre" in text(today["page"])


def test_a_day_gone_by_opens_today_and_the_days_stop_at_the_first_one_missing() -> None:
    assert day(asked="2026-12-20")["day"] == "2026-12-22"
    point = answer()
    for key, name in (("temp_hourly", "temp_c"), ("rain_hourly", "mm_per_step"), ("code_hourly", "code")):
        point[key][name] = point[key][name][:40]
    point["hourly"], point["daily"] = point["hourly"][:40], point["daily"][:3] + point["daily"][5:]
    out = day(point, asked="2026-12-30")
    assert out["days"] == ["2026-12-22", "2026-12-23", "2026-12-24"] and out["day"] == "2026-12-24"


def test_the_sentence_of_today_is_the_next_twelve_hours() -> None:
    assert sentence(day()) == "Sec ces 12 prochaines heures."
    assert sentence(day(rain(answer(), 0, {18: 0.4}))) == "Sec jusqu’à 18 h."
    assert sentence(day(rain(answer(), 0, {15: 1.2}))) == "Il pleut."
    assert sentence(day(rain(answer(), 0, {15: 0.2}))) == "Quelques gouttes."
    assert sentence(day(rain(answer(), 0, {15: 0.6}, code=73))) == "Il neige."
    assert sentence(day(rain(answer(), 0, {}, gust={21: 62.0}))) == "Sec ces 12 prochaines heures, rafales fortes vers 21 h."
    assert sentence(day(rain(answer(), 0, {}, gust={15: 62.0, 17: 55.0}), lang="en")).startswith("Dry for the next 12 hours, strong gusts until ")


# made up, not recorded: the cases of the sentence of the next twelve hours and of the wind of a day, shared by the website, the app and the card
SHARED = json.loads((FIXTURES.parent / "rain-sentence.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("case", SHARED["cases"], ids=lambda case: case["name"])
def test_the_sentence_of_the_next_twelve_hours_is_the_one_of_the_website(case: dict[str, Any]) -> None:
    """The cases shared with the website and the app (their `about` says how to read them)."""
    first, wet, unknown = SHARED["firstHour"], case["wetHours"], case.get("unknownHours", [])
    hourly = []
    for i in range(SHARED["hours"]):
        mm, code = wet.get(str(10 + i), [0.0, 3])
        hourly.append({"time_utc": first + i * 3600, "temp_c": 8.0, "precipitation_mm": None if 10 + i in unknown else mm, "weather_code": code,
                       "precipitation_probability_pct": case.get("chances", {}).get(str(10 + i))})  # fmt: skip
    point: dict[str, Any] = {"coordinates": {"lat": 43.48, "lon": -1.56}, "utc_offset_s": SHARED["utcOffsetS"], "hourly": hourly, "daily": [],
                             "current": {"temp_c": 8.0, "weather_code": case.get("currentCode", 3)}}
    if "quarters" in case:
        point["short_term"] = {"interval_minutes": 15, "steps": [
            {"time_utc": q["end"], "precipitation": q["kind"], "rain_mm": q["mm"]} for q in case["quarters"]]}
    if "radar" in case:
        point["rain_nowcast"] = {"start_utc": case["now"], "interval_minutes": 5, "rate_5m_mm_h": case["radar"], "attribution": "Météo-France PIAF"}
    assert sentence(day(point, now=case["now"])) == (case["fr"] or "")


@pytest.mark.parametrize("case", SHARED["windOfTheDay"], ids=lambda case: case["name"])
def test_the_gust_of_a_day_is_said_only_when_its_figure_is_another(case: dict[str, Any]) -> None:
    point = answer()
    for h in point["hourly"]:
        h["wind_kmh"], h["wind_gust_kmh"] = 10.0, 15.0
    point["hourly"][20]["wind_kmh"] = None  # an hour of the 23rd without its wind: the day says its own
    point["daily"][1].update(wind_max=case["windMax"], gust_max=case["gustMax"])
    page = text(day(point, asked="2026-12-23")["page"])
    assert case["fr"] in page


def quarters(wet: dict[int, float] | None = None, kind: str = "rain") -> dict[str, Any]:
    """AROME-PI by quarter hours from 15:15, dry but for the steps given."""
    first = NOW - NOW % 900 + 900
    return {"interval_minutes": 15, "steps": [{"time_utc": first + 900 * i, "precipitation": kind if (wet or {}).get(i) else "none",
                                               "rain_mm": (wet or {}).get(i, 0.0)} for i in range(24)]}  # fmt: skip


@pytest.mark.parametrize(
    ("radar", "quarter", "hours", "code", "tile", "words"),
    [
        ({0: 2.0}, {}, {}, 3, "Il pleut", "Il pleut."),
        ({0: 10.0}, {}, {15: 0.2}, 61, "Il pleut", "Il pleut."),  # the radar, never "a few drops" of the hour
        ({3: 2.0}, {}, {}, 3, "Pluie dans environ 15 min", "Pluie dans environ 15 min."),
        ({3: 2.0}, {}, {}, 73, "Neige dans environ 15 min", "Neige dans environ 15 min."),
        ({1: 0.3, 3: 2.0}, {}, {}, 3, "Pluie dans environ 15 min", "Pluie dans environ 15 min."),  # the rain, not the drops before it
        ({1: 0.3}, {}, {}, 3, "Quelques gouttes possibles dans l’heure", "Quelques gouttes possibles dans l’heure."),
        ({0: 2.0}, {}, {15: 1.0}, 73, "Il neige", "Il neige."),
        ({}, {6: 0.4}, {}, 3, "Pluie à 16 h 45", "Sec jusqu’à 16 h 45."),
        ({}, {6: 0.4}, {15: 1.2}, 61, "Pluie à 16 h 45", "Sec jusqu’à 16 h 45."),
        ({}, None, {16: 1.0}, 61, "Prochaine pluie vers 16 h 20", "Sec jusqu’à 16 h 20."),  # the end of the radar's dry hour
        ({}, {}, {17: 1.0, 18: 1.0}, 61, "Pas de pluie dans l’heure", "Sec ces 12 prochaines heures."),  # the quarter hours, the finer
        ({}, {}, {22: 1.0}, 61, "Prochaine pluie vers 22 h", "Sec jusqu’à 22 h."),
    ],
)
def test_the_sentence_of_today_agrees_with_the_tile_that_opens_it(
    radar: dict[int, float], quarter: dict[int, float] | None, hours: dict[int, float], code: int, tile: str, words: str
) -> None:
    point = rain(answer(rain_nowcast=nowcast(radar)), 0, hours or {15: 0.0}, code=code)
    if quarter is not None:
        point["short_term"] = quarters(quarter)
    out = day(point)
    assert sentence(out) == words and tile in text(out["home"])


def test_without_a_radar_the_rain_of_the_hour_is_never_called_dry() -> None:
    """Quarter hours written dry, a rain in the hour and in the weather of now, no nowcast to say otherwise."""
    quarters = {"interval_minutes": 15, "steps": [{"time_utc": NOW // 900 * 900 + 900 * i, "precipitation": "none", "rain_mm": 0.0} for i in range(1, 49)]}
    point = rain(answer(short_term=quarters, current={"temp_c": 9.0, "weather_code": 61}), 0, {15: 0.4})
    assert sentence(day(point)) == "Pluie faible."
    point["server_utc"] = NOW - 2 * 3600  # an old answer has no weather of now: the dry quarter hours are finer than the hour
    assert sentence(day(point)) == "Sec ces 12 prochaines heures."


def test_an_hour_in_progress_the_api_does_not_serve_is_no_hole() -> None:
    """India, half of the time: the periods of the rain went away with the sentence."""
    point = answer()
    del point["hourly"][0]
    assert sentence(day(rain(point, 0, {18: 2.0}))) == "Sec jusqu’à 18 h."


def test_nothing_on_the_page_says_dry_over_an_hour_not_known() -> None:
    """The sentence was silent while the rain tile said dry until the next day over the same missing hour."""
    point = answer(rain_nowcast=nowcast())
    point["hourly"][4]["precipitation_mm"] = None  # 19 h
    out = day(point)
    assert not sentence(out).startswith("Sec")
    assert "Sec jusqu’à 19 h" in text(out["home"])


def test_the_weather_of_now_said_in_place_of_dry_is_of_now_and_never_over_the_radar() -> None:
    def said(age_s: int, **more: Any) -> str:
        return sentence(day(answer(current={"temp_c": 9.0, "weather_code": 51}, server_utc=NOW - age_s, **more)))

    assert said(60) == "Bruine faible."
    assert said(2 * 3600) == "Sec ces 12 prochaines heures."  # the drizzle of when the answer was read
    assert said(60, rain_nowcast=nowcast({0: 10.0})) == "Il pleut."  # a heavy rain on the radar, never a drizzle


def test_the_kind_of_the_quarter_hours_wins_over_the_code_of_the_hour() -> None:
    for kind, code, words in (("snow", 61, "Il neige"), ("rain", 73, "Il pleut")):
        out = day(rain(answer(rain_nowcast=nowcast({0: 2.0}), short_term=quarters({0: 0.4}, kind)), 0, {15: 1.0}, code=code))
        assert sentence(out) == f"{words}." and words in text(out["home"])


def test_a_storm_of_the_tile_is_never_said_dry() -> None:
    bolts = {"hours": [{"to_utc": MIDNIGHT + 19 * 3600, "lightning_per_100km2": 2.0, "level": "likely"}]}
    out = day(answer(storms=bolts, rain_nowcast=nowcast()))
    assert sentence(out) == "Orage probable de 18 h à 19 h." and "Orage probable de 18 h à 19 h" in text(out["home"])
    assert sentence(day(answer(storms=bolts))) == "Orage probable de 18 h à 19 h."  # without the radar too


@pytest.mark.parametrize(
    ("wet", "code", "words"),
    [
        ({}, 61, "Sec toute la journée, de 5° à 10°."),
        ({14: 1.0, 15: 1.0, 16: 1.0, 17: 1.0}, 61, "Pluie de 14 h à 18 h, 4 mm, de 5° à 10°."),
        ({9: 1.0, 17: 1.0}, 80, "Averses entre 9 h et 18 h, 2 mm, de 5° à 10°."),
        ({22: 1.0, 23: 1.0}, 61, "Pluie de 22 h à minuit, 2 mm, de 5° à 10°."),
        ({9: 0.1}, 51, "Quelques gouttes de 9 h à 10 h, de 5° à 10°."),
        ({9: 2.0, 10: 2.0}, 73, "Neige de 9 h à 11 h, de 5° à 10°."),
        (dict.fromkeys(range(24), 0.5), 61, "Pluie toute la journée, 12 mm, de 5° à 10°."),
        ({0: 1.0, 23: 1.0}, 80, "Averses par moments, 2 mm, de 5° à 10°."),
    ],
)
def test_the_sentence_of_another_day_is_worked_out_on_its_24_hours(wet: dict[int, float], code: int, words: str) -> None:
    assert sentence(day(rain(answer(), 1, wet, code=code), asked="2026-12-23")) == words


def test_the_strong_gusts_end_the_sentence_only_when_the_gust_of_every_hour_is_known() -> None:
    point = rain(answer(), 1, {}, gust={17: 68.0})
    assert sentence(day(point, asked="2026-12-23")) == "Sec toute la journée, de 5° à 10°, rafales à 68 km/h vers 17 h."
    point["hourly"] = [h for h in point["hourly"] if h["time_utc"] < MIDNIGHT + DAY + 20 * 3600]
    out = day(point, asked="2026-12-23")
    assert sentence(out) == "Sec toute la journée, de 5° à 10°." and "Vent du jour : 28 km/h, rafales 68." in text(out["page"])  # the one known among its hours


def test_the_wind_of_a_day_is_never_under_the_one_of_its_hours() -> None:
    point = rain(answer(), 1, {}, gust={9: 80.0})
    point["hourly"] = [h for h in point["hourly"] if h["time_utc"] < MIDNIGHT + DAY + 12 * 3600]
    next(h for h in point["hourly"] if h["time_utc"] == MIDNIGHT + DAY + 9 * 3600)["wind_kmh"] = 45.0
    assert "Vent du jour : 45 km/h, rafales 80." in text(day(point, asked="2026-12-23")["page"])
    point["daily"][1].update(wind_max=None, gust_max=None)  # the strongest hour known is not the wind of the day
    assert "Vent du jour" not in text(day(point, asked="2026-12-23")["page"])


def test_nothing_is_claimed_of_a_day_read_in_part() -> None:
    """One hour without its rain: the sentence is what `daily` says of the day, never "dry"."""
    point = answer()
    point["rain_hourly"]["mm_per_step"][5 * 24 + 12 - 15] = None
    assert sentence(day(point, asked="2026-12-27")) == "Couvert, de 1° à 20°."
    today = answer()
    today["hourly"][4]["precipitation_mm"] = None
    assert sentence(day(today)) == "Couvert, de 1° à 20°."


def test_a_far_day_says_its_wind_once_and_draws_none_hour_by_hour() -> None:
    out = day(asked="2026-12-30", at=(12,))
    page, hour = text(out["page"]), text(out["hours"][0]["read"])
    assert "Vent du jour : 28 km/h, rafales 59." in page and "Pas d’heure par heure si loin." in page
    assert "km/h" not in hour and "chance" not in hour and "ressenti" not in hour and "sec" in hour and "9°" in hour
    near = day(asked="2026-12-23", at=(12,))
    assert "Vent du jour" not in text(near["page"]) and "12 km/h" in text(near["hours"][0]["read"]) and "SO · raf. 30" in text(near["hours"][0]["read"])


@pytest.mark.parametrize("width", [300, 412, 720])
@pytest.mark.parametrize("gust_at", [0, 12, 23])
def test_the_strongest_gust_is_never_written_across_the_frame_of_the_hour_chosen(width: int, gust_at: int) -> None:
    out = day(rain(answer(), 1, {}, gust={gust_at: 88.0}), asked="2026-12-23", width=width, at=tuple(range(24)))
    for hour, view in enumerate(out["hours"]):
        ribbon = view["ribbon"]
        x = float(re.search(r'<text x="([\d.]+)" y="212"[^>]*>raf\. 88 km/h</text>', ribbon).group(1))
        left, wide = map(float, re.search(r'<rect x="([\d.]+)" y="\d+" width="([\d.]+)" height="\d+" rx="5" [^>]*stroke-width="2"', ribbon).groups())
        # "raf. 88 km/h" is 60 px wide in Roboto 11 px (measured in a browser), and the frame has a line of 2 px.
        assert x + 30 <= left - 1 or x - 30 >= left + wide + 1, (hour, x, left)
        assert x - 30 >= 46 and x + 30 <= width - 8 and abs(x - (left + wide / 2)) < width, (hour, x)


def test_the_band_says_the_lowest_and_the_highest_of_the_hours_drawn() -> None:
    """`daily` (1 to 20 °C, made up apart from the hours) only where the 24 hours are not all served: today, already begun."""
    page = day(asked="2026-12-23")["page"]
    band = {d: text(b) for d, b in re.findall(r'data-day="([^"]+)"[^>]*>(.*?)</button>', page)}
    assert band["2026-12-22"] == "Auj. 20° 1°" and band["2026-12-23"].startswith("Mer 23") and band["2026-12-23"].endswith("10° 5°")
    assert re.search(r'data-day="2026-12-23" aria-pressed="true" aria-label="Mercredi 23 décembre, couvert, de 5° à 10°"', page)
    assert page.count('aria-pressed="true"') == 1


def test_the_band_says_the_low_of_the_night_and_the_high_of_the_daylight_as_the_days_of_the_home_page() -> None:
    """`night_low` and `day_high` (ADR 0142 of the API) once whole, whatever the 24 hours say; what is left of a night under way is not."""
    point = answer()
    for d, whole in ((0, False), (1, True), (2, True)):
        at = MIDNIGHT + d * 86400
        point["daily"][d] |= {"night_low": {"temp_c": 7.0, "time_utc": at + 6 * 3600, "whole": whole},
                              "day_high": {"temp_c": 9.0, "time_utc": at + 14 * 3600, "whole": whole}}  # fmt: skip
    out = day(point, "2026-12-23")
    band = {d: text(b) for d, b in re.findall(r'data-day="([^"]+)"[^>]*>(.*?)</button>', out["page"])}
    assert band["2026-12-22"] == "Auj. 20° 1°"
    assert band["2026-12-23"].endswith("9° 7°") and band["2026-12-24"].endswith("9° 7°") and band["2026-12-25"].endswith("10° 5°")
    # The sentence is that of the 24 hours drawn.
    assert "de 5° à 10°" in sentence(out)


def test_the_warnings_of_the_hour_keep_the_height_of_what_is_read() -> None:
    """The ribbon must not move away from the finger that slides on it."""
    iso = lambda h: f"2026-12-23T{h:02d}:00:00+01:00"  # noqa: E731
    out = day(asked="2026-12-23", at=(3, 12), warnings=[{"level": "orange", "phenomenon": "wind", "onset": iso(10), "expires": iso(16)}])
    before, during = out["hours"]
    assert "aucune vigilance à cette heure" in text(before["read"])
    assert "Orange Vent" in text(during["read"]) and "jusqu’à 16 h" in text(during["read"])
    assert before["read"].count('class="jr-v"') == during["read"].count('class="jr-v"') == 1
    assert "jr-v" not in day(asked="2026-12-25", at=(3,))["hours"][0]["read"]


def test_an_hour_without_a_forecast_says_so_and_a_missing_value_leaves_no_dash() -> None:
    point = answer()
    for key, name in (("temp_hourly", "temp_c"), ("rain_hourly", "mm_per_step"), ("code_hourly", "code")):
        point[key][name] = point[key][name][:100]
    out = day(point, asked="2026-12-26", at=(12, 22))
    assert "Pas de prévision à cette heure" in text(out["hours"][1]["read"])
    assert not re.search(r"undefined|NaN|null", out["page"] + "".join(h["read"] + h["ribbon"] for h in out["hours"]))
    assert "—" not in out["page"] and "–" not in out["page"]
    # No hour at all: the day keeps its band, its sentence and its figures, no empty ribbon.
    bare = answer(hourly=[], temp_hourly=None, rain_hourly=None, code_hourly=None)
    page = day(bare, asked="2026-12-24")["page"]
    assert "data-day-range" not in page and "Couvert, de 1° à 20°." in text(page) and "UV max 1" in text(page)


def test_the_finest_rain_is_under_today_only() -> None:
    point = answer(rain_nowcast=nowcast())
    assert "La pluie d’ici demain midi" in text(day(point)["page"]) and "Dans l’heure" in text(day(point)["page"])
    assert "Dans l’heure" not in text(day(point, asked="2026-12-24")["page"])


def test_every_hour_and_every_day_of_the_strips_says_what_it_opens() -> None:
    """In the three styles; the drawn sky begins its days tomorrow and its first hour is twice as wide."""
    for style in ("clouds", "classic", "sky"):
        home = day(answer(rain_nowcast=nowcast()), config={"forecast_style": style})["home"]
        hours, days = (re.search(rf'data-cols="([^"]*)" data-cw="([\d.]+)" data-w1="([\d.]+)" data-defil="{k}"', home) for k in "hd")
        assert hours and days, style
        cols = hours[1].split(",")
        assert [int(t) for t in cols[:3]] == [MIDNIGHT + h * 3600 for h in (15, 16, 17)] and len(cols) == 72
        assert days[1].split(",")[0] == ("2026-12-23" if style == "sky" else "2026-12-22")
        assert (float(hours[3]) > 1.9 * float(hours[2])) == (style == "sky")
        assert home.count("data-day-open") == 3  # the tile of the rain, and the titles of the two strips
        assert "data-go=\"details\"" not in home


def test_the_card_opens_a_day_and_comes_back_to_the_same_place() -> None:
    out = day()
    assert out["opened"] == {"page": "details", "day": {"date": "2026-12-24", "time": None}, "defil": {}}
    # Another day keeps the hour of the day: the tenth hour from now is 0:00.
    assert out["other"]["day"] == {"date": "2026-12-25", "time": MIDNIGHT + 3 * DAY}
    went, state, focus, again = out["back"]
    assert went is True and state == {"page": "home", "day": None, "defil": {"d": 40}} and focus == ".x" and again is False
    assert out["hour"]["day"] == {"date": None, "time": MIDNIGHT + 17 * 3600}
    assert out["gone"]["page"] == "home" and out["gone"]["day"] is None
    assert out["idle"]["page"] == "home" and out["idle"]["day"] is None  # a screen left alone comes back
    assert out["cycle"]["page"] == "home" and out["cycle"]["day"] is None  # and one that goes round its pages, even with a single one


def test_the_way_back_is_drawn_only_when_the_day_was_opened_from_a_page() -> None:
    assert "data-day-back" not in day()["page"] and "‹ Accueil" in text(day(back="home")["page"])


@pytest.mark.parametrize(
    ("code", "chance", "words"),
    [(71, 30, "Neige faible, de "), (95, 30, "Orage, de "), (66, None, "Pluie verglaçante"), (51, 30, "Sec toute la journée, de "), (71, 60, "Chance de pluie 60 %, de ")],
)
def test_a_day_drawn_with_snow_ice_or_a_storm_is_not_said_dry(code: int, chance: int | None, words: str) -> None:
    """However little falls (0.2 mm), its icon has it; a drizzle is no longer drawn on a dry day."""
    point = rain(answer(), 1, {})
    point["daily"][1].update(code=code, rain_mm=0.2, rain_probability_pct=chance, snowfall_cm=None)
    out = day(point, asked="2026-12-23")
    assert sentence(out).startswith(words)
    assert (">sec</text>" in out["page"]) == words.startswith("Sec")  # the ribbon under it says the same
