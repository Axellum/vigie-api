"""The map of the tides of the card (ADR 0104 and its amendment of 2026-12-22; the website's `tideField.ts`, `tideDraw.ts`,
`tidePorts.ts`, `moonSun.ts`): the wave worked out of the grid and its colours, the ports and their labels, the sentences and the
panel under the map, the picture cut along the shores, and the time that runs.

The ports are a real answer of `/data/tide-ports.json` (`tideports_2026-12-22.json`); the grids are small ones made for the test.
Everything runs in Node, outside a browser: the map is a fake whose pixels are degrees, a canvas a fake that notes what is drawn."""

from __future__ import annotations

import re
import shutil
import struct
from typing import Any

import pytest

from .conftest import recorded
from .test_card_map import render
from .test_card_season import text
from .test_card_wind import run

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed here (it is in CI)")

PORTS = recorded("tideports_2026-12-22.json")
NOW = 1_797_944_700  # 2026-12-22 at 13:05 UTC, a few minutes after the gauges of the answer
T0, H = 1_800_000_000, 3600
NBSP = "\u00a0"


def tide(port: str, first: float, extent: float) -> dict[str, Any]:
    """High and low waters every 6.2 hours, the first high one at ``first``."""
    return {"id": port, "extremes": [{"t": round(first + i * 6.2 * H), "kind": "low" if i % 2 else "high", "h": extent / (-2 if i % 2 else 2)} for i in range(12)]}


def luminance(colour: str) -> float:
    rgb = [int(colour[k : k + 2], 16) / 255 for k in (1, 3, 5)]
    lin = [v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in rgb]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def contrast(a: str, b: str) -> float:
    """The WCAG contrast of two ``#rrggbb`` colours."""
    hi, lo = sorted((luminance(a), luminance(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


# ------------------------------------------------------------------------------------------------------ the wave of the tide
# A grid of a wave that goes from the west to the east, its two first rows land; one constituent twice a day.
WAVE = r"""
  const grid = (w, h, mask, re, im, names = ['M2']) => ({ version: 'x', constituents: names.length, width: w, height: h, west: 0, east: w - 1, south: 40, north: 40 + h - 1, unitM: 0.005,
    mask: Uint8Array.from({ length: w * h }, (_, k) => mask(Math.floor(k / w), k % w)),
    constants: Int16Array.from({ length: names.length * 2 * w * h }, (_, k) => { const c = k % (w * h), part = Math.floor(k / (w * h)); return Math.round((part % 2 ? im : re)(Math.floor(c / w), c % w) / 0.005); }) });
  const meta = { version: 'x', constituents: ['M2'], omegaRadS: [0.0001405189], phaseRad: [0], factor: [1], referenceUtc: 1000000, validWindowDays: 7 };
"""


def test_the_wave_of_the_tide_and_the_land_beside_it() -> None:
    out = run(
        WAVE
        + """
        const g = grid(17, 9, (r) => (r < 2 ? 0 : 1), (r, c) => 2.5 * Math.cos(c / 3), (r, c) => 2.5 * Math.sin(c / 3));
        const sea = tideSea(meta, g), at = (r, c) => r * 17 + c, wave = tideWave(meta, sea, meta.referenceUtc), cell = at(4, 10);
        const wait = untilHighWater(wave.sr[cell], wave.si[cell]) * TIDE_PERIOD_H * 3600, then = tideWave(meta, sea, meta.referenceUtc + wait);
        const block = tideWave(meta, sea, meta.referenceUtc + 5000, { col: 4, row: 2, w: 5, h: 4 }), whole = tideWave(meta, sea, meta.referenceUtc + 5000);
        const turning = grid(21, 21, () => 1, (r, c) => (c - 10.5) * 0.2, (r, c) => (r - 7.5) * 0.2), around = tideSea(meta, turning);
        return { high: [wave.sr[at(3, 0)], wave.si[at(3, 0)]], untouched: g.constants[0], carried: sea.constants[0], shore: [0, 1, 2].map((c) => sea.constants[at(2, c)]),
          reach: Math.hypot(wave.sr[cell], wave.si[cell]), then: then.sr[cell], sides: [untilHighWater(1, 0), untilHighWater(-1, 0)],
          same: [0, 1, 2, 3].every((r) => [0, 1, 2, 3, 4].every((c) => block.sr[r * 5 + c] === whole.sr[at(r + 2, c + 4)])),
          daily: [twiceADay(2, 0.2), twiceADay(0.3, 0.6), twiceADay(0, 0)], pivots: tidePivots(around, tideWave(meta, around, meta.referenceUtc)),
          travels: tidePivots(sea, wave) };
        """,
        {},
    )
    assert out["high"] == pytest.approx([2.5, 0], abs=0.01)
    assert out["then"] == pytest.approx(out["reach"], abs=0.01)  # once that time has passed, the sea is at its highest there
    assert out["sides"] == pytest.approx([0, 0.5])
    assert out["same"] is True  # a block of the grid worked out as the whole
    # the sea goes on under the land, near what it is on the shore; the grid itself stays as it came
    assert out["untouched"] == 500 and min(out["shore"]) < out["carried"] <= max(out["shore"])
    assert out["daily"] == [1, 0, 0]  # no hour of high water where the tide comes once a day
    assert out["travels"] == [] and out["pivots"] == [{"lon": 10.5, "lat": 52.5}]  # the point a tide turns around


def test_the_line_of_high_water_and_the_way_it_goes() -> None:
    out = run(
        WAVE
        + """
        const frame = { west: 4, east: 14, south: 42, north: 52, w: 400, h: 560 }, sea = tideSea(meta, grid(21, 21, () => 1, () => 1, () => 0));
        const s = new FrameSampler(frame, sea, 4), lon = new Float32Array(s.block.w * s.block.h), lat = new Float32Array(s.block.w * s.block.h);
        for (let k = 0; k < lon.length; k++) { lon[k] = s.block.col + (k % s.block.w); lat[k] = 60 - s.block.row - Math.floor(k / s.block.w); }
        const k = 70 * s.w + 50, x = s.read(lon)[k], y = s.read(lat)[k];
        // a wave high at pixel 200, a turn every 800 pixels to the right
        const w = 100, h = 60, sr = new Float32Array(w * h), si = new Float32Array(w * h), none = new Float32Array(w * h);
        for (let i = 0; i < w * h; i++) { const a = (-2 * Math.PI * ((i % w) * 4 - 200)) / 800; sr[i] = 3 * Math.cos(a); si[i] = 3 * Math.sin(a); }
        const wave = { sr, si, dr: none, di: none }, lines = crestLines(wave, w, h, 4);
        return { corner: [frameX(frame, 9), frameY(frame, 52), frameY(frame, 42), frameY(frame, 47)], inside: s.block.col > 0 && s.block.col + s.block.w < 21,
          x, y: frameY(frame, y), lines: lines.map((l) => [Math.min(...l.map((p) => p[0])), Math.max(...l.map((p) => p[0]))]), way: waveWay(wave, w, h, 4, lines[0][5]),
          small: crestLines({ ...wave, sr: sr.map((v) => v / 30), si: si.map((v) => v / 30) }, w, h, 4), once: crestLines({ ...wave, dr: none.map(() => 4) }, w, h, 4) };
        """,
        {},
    )
    x, top, bottom, middle = out["corner"]
    assert (x, top, bottom) == pytest.approx((200, 0, 560), abs=1e-6) and middle > 280  # the projection of the tiles: degrees taller to the north
    assert out["inside"] is True and out["x"] == pytest.approx(9, abs=0.001) and out["y"] == pytest.approx(280, abs=0.5)
    assert out["lines"] == [pytest.approx([200, 200], abs=0.5)] and out["way"] == pytest.approx([1, 0], abs=0.01)
    assert out["small"] == out["once"] == []  # no line where the tide is small, or comes once a day


def test_the_colours_of_each_view() -> None:
    out = run(
        """
        const w = 4, wave = (k) => ({ sr: Float32Array.from([3 * k, 0, -3 * k, 0]), si: Float32Array.from([0, 3 * k, 0, -3 * k]), dr: new Float32Array(4), di: new Float32Array(4) });
        const hex = (px) => '#' + [...px].map((v) => v.toString(16).padStart(2, '0')).join(''), say = (field, view) => { const a = new Uint8ClampedArray(16); paintTide(field, w, 1, view, 'dark', a); return [0, 2].map((i) => hex(a.slice(i * 4, i * 4 + 3))); };
        return { now: say(wave(1), 'now'), when: say(wave(1), 'when'), range: say(wave(1.1), 'range'), flat: say(wave(0.004), 'when'), colours: TIDE_COLOURS,
          steps: [0, 0.99, 1, 5, 11.9, 12, 16].map(tideRangeStep), at: [tideNowAt(3, 0, 0, 0), tideNowAt(-3, 0, 0, 0), tideNowAt(0, 3, 0, 0), tideNowAt(0.2, 0, 0, 0)], range10: tideRangeAt(3, 4, 0, 0),
          ramps: Object.fromEntries(['light', 'dark'].map((t) => [t, ['now', 'when'].map((v) => { const r = tideRampOf(t, v); return Array.from({ length: 256 }, (_, i) => hex(r.slice(i * 3, i * 3 + 3))); })])),
          keys: ['light', 'dark'].map((t) => tideKeyBar(t, 'now')), casing: TIDE_CASING, grounds: { light: MAP_COLOURS.light.surface, dark: MAP_COLOURS.dark.surface } };
        """,
        {},
    )
    dark = out["colours"]["dark"]
    assert out["now"] == [dark["now"][-1][1], dark["now"][0][1]] and out["when"][0] == dark["when"][0][1]  # high on the left, low half a wave on
    assert out["range"][0] == dark["range"][4] and out["flat"][0] == dark["still"]  # 6.6 m: the step from 6 to 8; hardly any tide: no hour
    assert out["steps"] == [0, 0, 1, 3, 6, 7, 7] and out["range10"] == 10
    assert out["at"][:3] == [1, 0, 0.5] and 0.5 < out["at"][3] < 0.7  # vivid for a great tide, dull for a small one
    for theme, (now, when) in out["ramps"].items():
        colours, ground = out["colours"][theme], out["grounds"][theme]
        # a line holds 3:1 on its casing over every colour of the sea, a word 4.5:1 on its own
        for sea in {*now, *when, colours["still"]}:
            under = "#" + "".join(f"{round(int(colours['casing'][k:k + 2], 16) * out['casing'] + int(sea[k:k + 2], 16) * (1 - out['casing'])):02x}" for k in (1, 3, 5))
            assert min(contrast(colours[line], under) for line in ("crest", "hour")) >= 3, (theme, sea)
        assert contrast(colours["word"], colours["casing"]) >= 4.5 and contrast(colours["pivot"], colours["casing"]) >= 3
        # low and high water stand off the middle of the tide; the scales of one hue go one way, from the ground to the strongest
        stops = dict(map(tuple, colours["now"]))
        assert contrast(stops[0], stops[0.5]) >= 2 and contrast(stops[1], stops[0.5]) >= 3
        away = [contrast(hex_, ground) for _, hex_ in colours["when"]]
        assert away == sorted(away, reverse=True)
        steps = [contrast(hex_, ground) for hex_ in colours["range"]]
        assert steps == sorted(steps) and len(steps) == 8 and steps[-1] >= 7
    assert all(hex_ in key for theme, key in zip(("light", "dark"), out["keys"], strict=True) for _, hex_ in out["colours"][theme]["now"])


# ------------------------------------------------------------------------------------------------------ the ports and the Moon
def test_a_port_between_two_waters_and_the_journey_of_one_high_water() -> None:
    out = run(
        """
        const list = i.brest.extremes, pick = (n) => n && { rising: n.rising, slack: n.slack, range: n.range, full: n.full, nextHigh: n.nextHigh?.t };
        const data = { ports: [i.brest, i.havre, i.dunkirk] };
        return { low: pick(portNow(list, i.t0 + 6.2 * 3600 - 60)), half: pick(portNow(list, i.t0 + 3.1 * 3600)),
          outside: [portNow(list, i.t0 - 1), portNow(list, list[11].t), portNow([list[0], list[2]], i.t0 + 3600), portNow([], i.t0)],
          trip: tideJourney(data, i.t0 + 3600).map((s) => [s.id, (s.t - i.t0) / 3600]), none: tideJourney({ ports: [] }, i.t0),
          coefficient: [11, 80].map((h) => coefficientAt(i.coefficients, i.t0 + h * 3600)), force: [120, 95, 94, 70, 69, 50, 49].map(tideForce),
          view: [[-10, 42, 10, 52], [-80, 30, -60, 45], null].map((v) => tidePortsIn(v).length), ports: TIDE_PORTS };
        """,
        {"t0": T0, "brest": tide("brest", T0, 6), "havre": tide("le-havre", T0 + 5 * H, 7), "dunkirk": tide("dunkerque", T0 + 7 * H, 5),
         "coefficients": [{"t": T0, "value": 80}, {"t": T0 + 12.4 * H, "value": 84}, {"t": T0 + 24.8 * H, "value": 88}]},
    )
    assert out["low"]["slack"] == "low" and out["low"]["rising"] is False and out["low"]["range"] == 6
    assert out["half"]["full"] == pytest.approx(0.5) and out["half"]["slack"] is None and out["half"]["nextHigh"] == round(T0 + 12.4 * H)
    assert out["outside"] == [None] * 4  # nothing made up before, after, or between two high waters of a list with a hole
    assert out["trip"] == [["brest", 0], ["le-havre", 5], ["dunkerque", 7]] and out["none"] == []
    assert out["coefficient"] == [84, None] and out["force"] == ["great", "great", "strong", "strong", "modest", "modest", "small"]
    assert out["view"] == [10, 0, 0]
    # the points the website asks the tide on, the ten of its answer, one rank each
    assert sorted(p["id"] for p in out["ports"]) == sorted(p["id"] for p in PORTS["ports"])
    assert len({p["rank"] for p in out["ports"]}) == 10 and all(abs(p[k] * 20 - round(p[k] * 20)) < 1e-9 for p in out["ports"] for k in ("lat", "lon"))


def test_the_moon_and_the_sun() -> None:
    """The examples of Meeus's "Astronomical Algorithms" (new moon of February 1977, chapter 49; distance of 12 April 1992, chapter
    47) and two eclipses at their greatest (12 August and 3 March 2026)."""
    out = run(
        """
        const at = (iso) => moonSun(Date.parse(iso) / 1000);
        return { news: ['1977-02-18T03:36:54Z', '2026-08-12T17:46:00Z'].map((x) => at(x).elongation), full: at('2026-03-03T11:34:00Z').elongation, km: at('1992-04-11T23:59:01Z').moonKm,
          names: [0, 356, 45, 90, 135, 180, 225, 270, 315].map(moonName), line: [0, 180, 90].map(moonInLine) };
        """,
        {},
    )
    assert min(out["news"][0], 360 - out["news"][0]) < 0.1 and min(out["news"][1], 360 - out["news"][1]) < 0.6 and abs(out["full"] - 180) < 0.6
    assert abs(out["km"] - 368_409.7) < 40
    assert out["names"] == ["new", "new", "waxing_crescent", "first", "waxing_gibbous", "full", "waning_gibbous", "last", "waning_crescent"]
    assert out["line"] == pytest.approx([1, 1, 0], abs=1e-6)


def test_the_labels_of_the_ports() -> None:
    out = run(
        """
        const c = (lang) => makeContext(lang, true, 480, { point: { utc_offset_s: 3600 } }, { type: 'custom:vigie-card' }), fr = c('fr'), en = c('en');
        const now = (over) => ({ next: { t: i.t0, kind: 'high', h: 3 }, rising: true, full: 0.4, range: 6.26, nextHigh: { t: i.t0 }, slack: null, ...over }), say = (x) => x && plainText(x);
        const port = (id) => TIDE_PORTS.find((p) => p.id === id), place = (pins, w = 400, covers = []) => placeTidePins(pins.map(([id, x, y, wide]) => ({ port: port(id), x, y, w: wide })), w, 400, covers).map((p) => [p.port.id, p.side]);
        return { hour: say(fr.hm(i.t0)),
          fr: [say(tidePinText(fr, 'now', now())), say(tidePinText(fr, 'now', now({ rising: false }))), say(tidePinText(fr, 'now', now({ slack: 'high' }))), say(tidePinText(fr, 'when', now())), say(tidePinText(fr, 'range', now()))],
          en: [tidePinText(en, 'now', now({ range: 0.2 })), tidePinText(en, 'when', now({ range: 0.2 })), tidePinText(en, 'when', now({ nextHigh: null })), tidePinText(en, 'now', null)], words: say(tidePortWords(fr, now())),
          sides: place([['le-havre', 100, 100, 120], ['brest', 250, 100, 120], ['biarritz', 385, 300, 120]]), near: place([['brest', 200, 104, 120], ['le-havre', 190, 100, 120]]),
          away: place([['brest', -5, 100, 120]]), corner: place([['brest', 60, 200, 130]]), covered: place([['la-rochelle', 200, 200, 120]], 400, [[210, 190, 300, 210]]),
          over: placeTidePins([{ port: port('brest'), x: 60, y: 200, w: 130 }], 400, 400)[0] };
        """,
        {"t0": T0},
    )
    hour = out["hour"]
    assert out["fr"] == [f"\u2191 haute à {hour}", f"\u2193 basse à {hour}", "haute, étale", f"haute à {hour}", f"6,3{NBSP}m"]
    assert out["en"] == ["hardly any tide", "hardly any tide", None, None]  # no hour where there is hardly any tide, nothing outside the list
    assert out["words"] == f"marée montante, haute à {hour}"
    # the first ranks first, on the side with room; the others keep their point; none over another's point, nor out of the map
    assert out["sides"] == [["brest", "l"], ["biarritz", "l"], ["le-havre", None]]
    assert out["near"] == [["brest", None], ["le-havre", None]] and out["away"] == []
    assert out["covered"] == [["la-rochelle", "l"]]  # not under a part of the card
    # near the left edge, Brest has its label above, moved in from the edge
    assert out["corner"] == [["brest", "7"]] and out["over"]["around"][0] + 60 >= 4


SENTENCES = """
  const c = (lang) => makeContext(lang, true, 480, { point: { utc_offset_s: 3600 } }, { type: 'custom:vigie-card' });
  return i.asked.map(([lang, view, t, ports]) => plainText(tideSentence(c(lang), view, t, ports)));
"""


def test_the_sentences() -> None:
    brest, havre, dunkirk, marseille = tide("brest", T0, 6), tide("le-havre", T0 + 5.9 * H, 7), tide("dunkerque", T0 + 6 * H, 5), tide("marseille", T0, 0.2)
    for port in (havre, dunkirk):  # a low water before their first high one
        port["extremes"].insert(0, {"t": port["extremes"][0]["t"] - 6.2 * H, "kind": "low", "h": -port["extremes"][0]["h"]})
    ports = [brest, havre, dunkirk, marseille]
    said = run(SENTENCES, {"asked": [
        ["fr", "now", T0 + 60, ports], ["en", "now", T0 + 60, [brest]], ["fr", "now", T0 + 3.1 * H, [brest]], ["fr", "now", T0 + 60, [marseille]],
        ["fr", "when", T0, ports], ["fr", "range", T0 + 60, ports], ["en", "when", T0, []], ["en", "range", T0, []],
    ]})
    assert said[0] == "La mer est *haute* à Brest, et au même moment *basse* à Dunkerque et au Havre."
    assert said[1] == "The sea is *high* at Brest." and said[2] == "La mer *descend* à Brest."
    assert "dans le bleu" in said[3]  # Marseille has hardly any tide: neither high nor low
    assert f"6{NBSP}h{NBSP}00 pour aller de Brest à Dunkerque" in said[4]
    assert said[5] == f"L\u2019eau monte de *7,0{NBSP}m* au Havre, et de *0,2{NBSP}m* à Marseille, sous la même Lune."
    assert "each line shows" in said[6] and "more than ten metres" in said[7]


def test_why_the_tides_are_great_or_small() -> None:
    full = 1_798_075_800  # 2026-12-24 at 01:30 UTC
    said = run("const c = makeContext('fr', true, 480, {}, { type: 'custom:vigie-card' }); return i.at.map(([t, delayed]) => plainText(tideWhy(c, t, delayed)));",
               {"at": [[full, True], [full + 2.6 * 86400, True], [full + 2.6 * 86400, False]]})
    assert "dans le même axe" in said[0]
    assert "il y a deux jours" in said[1] and "il y a deux jours" not in said[2]  # the delay of the coasts of France only


# ------------------------------------------------------------------------------------------------------ the page
TIDE_ON = {"towns": True, "flow": False, "wind": False, "tide": True, "radar": False}


def info(view: str = "now", **more: Any) -> dict[str, Any]:
    """What the element gives the page for the tides (``_tideInfo``), with the ports of the recorded answer in view."""
    hour = NOW // H * H
    data = {k: PORTS[k] for k in ("ports", "gaps", "coefficients", "attributions")}
    return {"status": "ok", "view": view, "t": NOW, "isNow": True, "base": hour, "last": hour + 6 * 86400, "steps": 48, "value": 0, "playing": False,
            "near": [p["id"] for p in PORTS["ports"]], "data": data, "portsFailed": False, "coefficient": 78, "lon": -1.5, "held": True, "others": False,
            "model": "FES2022b", "gridError": None, **more}


def page(tide_info: dict[str, Any], *, lang: str = "fr", **extra: Any) -> str:
    drawn = {"tide": True} if tide_info.get("held") else TIDE_ON
    return str(render(lang=lang, now_ms=NOW * 1000, point={"utc_offset_s": 3600}, extra={"mapLayers": TIDE_ON, "mapDrawn": drawn, "tide": tide_info, **extra})["page"])


def test_the_menu_and_the_three_questions() -> None:
    menu = render(extra={"mapMenu": True})["page"]
    assert ("false", "tide") in re.findall(r'aria-checked="(true|false)" data-layer="([a-z]+)"', menu) and "Marées (océan)" in text(menu)
    assert "tide" not in re.findall(r'data-layer="([a-z]+)"', render(extra={"mapMenu": True, "tideOff": True})["page"])
    shown = page(info("when"))
    assert re.findall(r'data-tide-view="(\w+)" aria-pressed="(\w+)">([^<]+)<', shown) == [("now", "false", "Maintenant"), ("when", "true", "Quand\u00a0?"), ("range", "false", "Combien\u00a0?")]
    assert re.findall(r'data-tide-view="\w+" aria-pressed="\w+">([^<]+)<', page(info(), lang="en")) == ["Now", "When?", "How much?"]
    # the time: now, or the moment chosen with a way back
    assert 'data-tide-now hidden' in shown and "Maintenant · 14 h 05" in text(shown)
    later = page(info(t=NOW // H * H + 3 * H, isNow=False, value=3))
    assert "mar. 22 déc. · 17 h" in text(later) and "data-tide-now hidden" not in later and 'value="3" data-tide-hour' in later
    # held back, the other layers have neither a bar nor a legend; the menu says it, and the panel offers them back
    assert "vt-moments" not in shown and "Les remettre" in text(shown)
    assert "en retrait pendant les marées" in text(page(info(), mapMenu=True))
    back = page(info(held=False, others=True))
    assert "vt-moments" in back and "Les mettre en retrait" in text(back)


def test_what_the_page_says_while_there_is_no_tide() -> None:
    for status, words in (("loading", "Chargement de la marée"), ("failed", "La marée n’a pas pu être chargée."), ("off", "n’est pas disponible sur cette instance")):
        shown = page(info(status=status, held=False, data=None))
        assert words in text(shown) and "data-tide-view" not in shown and 'class="marees' not in shown
    assert "La marée de cette zone n’est pas disponible." in text(page(info(gridError="missing")))
    assert "The tide of this area could not be loaded." in text(page(info(gridError="failed"), lang="en"))
    assert "disponible" not in text(page(info())).split("Données")[0]


def test_the_figures_of_each_view() -> None:
    now, when, reach = page(info()), page(info("when")), page(info("range"))
    assert "La mer est <b>haute</b> à Brest, à La Rochelle et à Biarritz, et au même moment <b>basse</b> à Cherbourg." in now
    # what the weather adds: the five gauges the furthest from the computed tide, the greatest first
    words = text(now)
    assert "Ce que la météo ajoute ou retire (14 h 03)" in words and "Saint-Malo +19 cm Calais +18 cm Saint-Jean-de-Luz Socoa +15 cm Cherbourg +13 cm La Rochelle-La Pallice +7 cm" in words
    assert "Brest +1" not in words
    assert "Ce que la météo" not in page(info(isNow=False, t=NOW + 5 * H))  # of another moment, nothing is measured
    old = {**info()["data"], "gaps": [{**g, "measured": NOW - 7 * H} for g in PORTS["gaps"]]}
    assert "Ce que la météo" not in page(info(data=old))
    trip = "Biarritz 15 h 04 Brest 15 h 25 Saint-Malo 17 h 40 Cherbourg 19 h 26 Le Havre 21 h 46 Boulogne 22 h 41 Dunkerque 23 h 31"
    assert trip in text(when) and "8 h 06 pour aller de Brest à Dunkerque" in text(when)
    assert "Port par port, à cette marée Saint-Malo 8,2 m Boulogne 6,5 m Le Havre 5,6 m" in text(reach) and "Marseille 0,1 m" in text(reach)
    # the strength, its reason and the two weeks
    assert "78 coefficient estimé marées moyennes à fortes" in words and "La Lune et le Soleil tirent" in words
    days = re.findall(r'data-tide-day="(\d+)"([^>]*)aria-label="([^"]+)"', now)
    assert len(days) == 14 and days[0][2] == "mardi 22 décembre\u00a0: coefficient 78, lune gibbeuse croissante" and 'aria-current="date"' in days[0][1]
    assert [n for n, more, _ in days if "aria-disabled" in more] == [str(n) for n in range(7, 14)]  # past what the map can draw
    assert text(now).count("Marée calculée (FES2022b), par rapport au niveau moyen de la mer. Pas pour la navigation.") == 1


def test_away_from_france_nothing_is_said_that_is_not_known() -> None:
    shown = page(info(near=[], data=None, coefficient=None, lon=139.7))
    words = text(shown)
    assert "haute dans le bleu" in words and "Centre de la carte" in words and "coefficient" not in words and "data-tide-day" not in shown and "France" not in words.split("Données")[0]
    # the ports asked and not had: said; an integration without the command: the tides without them
    assert "Les heures des ports n’ont pas pu être chargées." in text(page(info(data=None, coefficient=None, portsFailed=True)))
    assert "n’ont pas pu" not in text(page(info(data=None, coefficient=None)))


def test_the_sheet_of_a_port() -> None:
    shown = page(info(), mapSelected={"port": "saint-malo"})
    words = text(shown)
    assert 'role="dialog" aria-label="Saint-Malo"' in shown and "marée montante, haute à 17 h 40" in words
    assert "Pleine mer 17 h 40 +4,3 m" in words and "Basse mer 0 h 23 \u22124,3 m mer. 23" in words and "pas au zéro des cartes marines" in words
    assert 'data-tide-view="now"' in shown and "data-tide-hour" not in shown  # the questions stay, the sheet takes the place of the time


def test_the_curve_of_a_port_stops_where_a_water_is_missing() -> None:
    """Two high waters in a row in the list: the low one between them is missing, and nothing is drawn there."""
    whole = next(p for p in PORTS["ports"] if p["id"] == "brest")["extremes"]
    lost = next(e for e in whole if e["kind"] == "low" and e["t"] > NOW)
    data = {**info()["data"], "ports": [{"id": "brest", "extremes": [e for e in whole if e is not lost]}]}

    def runs(shown: str) -> list[list[float]]:
        """The instants each stretch of the curve goes through: it is drawn from three hours before to 25 hours after."""
        width, path = re.search(r'<svg width="(\d+)"[^>]*aria-label="Courbe de la marée[^>]*>.*?<path d="([^"]+)" fill="none"', shown).groups()  # type: ignore[union-attr]
        return [[NOW - 3 * H + float(x) / int(width) * 28 * H for x in re.findall(r"(?:^|L)([\d.]+) ", run)] for run in path.split("M")[1:]]

    assert len(runs(page(info(), mapSelected={"port": "brest"}))) == 1
    before, after = runs(page(info(data=data), mapSelected={"port": "brest"}))
    first, second = (e["t"] for e in whole if e["kind"] == "high" and abs(e["t"] - lost["t"]) < 7 * H)
    assert before[-1] <= first + 60 and after[0] >= second - 60
    # after the last water of the list, nothing either
    assert "Courbe de la marée" not in page(info(t=whole[-1]["t"] + 9 * H, isNow=False), mapSelected={"port": "brest"})


def test_hours_past_the_end_of_the_lists_are_not_told_for_this_tide() -> None:
    """The integration keeps the last answer while the website is out of reach: days later, no old hour passes for today's."""
    late = max(e["t"] for p in PORTS["ports"] for e in p["extremes"]) + 8 * H
    shown = page(info("when", t=late, isNow=False))
    assert "Le trajet de cette pleine mer" not in shown and "chaque trait montre où elle sera" in text(shown)
    assert "Port par port" not in page(info("range", t=late, isNow=False))


def test_the_hours_after_a_change_of_the_clocks() -> None:
    """France goes to summer time on 2027-03-28 at 01:00 UTC: seen from the day before, the hours and the days after it are told on
    the clock the place will have then."""
    noon = 1_806_148_800  # 2027-03-27 at 12:00 UTC, 13:00 in France
    data = {"ports": [tide("brest", noon + 24 * H - 4 * 6.2 * H, 4)], "gaps": [], "attributions": [],
            "coefficients": [{"t": noon, "value": 60}, {"t": noon + 58 * H + H // 2, "value": 77}]}  # the second on the 30th at 00:30
    tides = info(data=data, near=["brest"], t=noon, base=noon, last=noon + 6 * 86400, zone="Europe/Paris")

    def shown(**extra: Any) -> str:
        return str(render(lang="fr", now_ms=noon * 1000, point={"utc_offset_s": 3600}, extra={"mapLayers": TIDE_ON, "mapDrawn": {"tide": True}, "tide": tides, **extra})["page"])

    assert "Pleine mer 14 h +2,0 m dim. 28" in text(shown(mapSelected={"port": "brest"}))
    days = re.findall(r'data-tide-day="\d+"[^>]*aria-label="([^"]+)"', shown())
    assert [d.split(NBSP)[0] for d in days[:4]] == ["samedi 27 mars", "dimanche 28 mars", "lundi 29 mars", "mardi 30 mars"]
    assert [i for i, d in enumerate(days) if "coefficient" in d] == [0, 3] and "coefficient 77" in days[3]
    out = run(
        """
        const c = makeContext('fr', true, 480, { point: { utc_offset_s: 3600 } }, {}), at = (zone) => { const k = tideClock({ ...c, tide: { zone } }); return [k.offsetAt(i.after), k.hm(i.after), tideClock(k) === k]; };
        return { home: at('Europe/Paris'), unknown: zoneOffset('Nowhere/None', i.after), tokyo: zoneOffset('Asia/Tokyo', i.after), half: zoneOffset('Asia/Kolkata', i.after + 0.4) };
        """,
        {"now_ms": noon * 1000, "after": noon + 24 * H},
    )
    assert out == {"home": [7200, "14&nbsp;h", True], "unknown": None, "tokyo": 32400, "half": 19800}


def test_the_model_of_the_answer_is_named_and_credited() -> None:
    assert "Marée calculée (TPXO10), par rapport" in text(page(info(model="TPXO10"))) and "Marée calculée, par rapport" in text(page(info(model=None)))
    # a model the list of the providers does not know is credited as the answer writes it
    assert re.search(r"Données : [^<]*TPXO10", text(page(info(model="TPXO10"), tideModel="TPXO10")).replace(NBSP, " "))


def test_the_fourteen_days_across_a_change_of_month_and_the_instant_they_go_to() -> None:
    out = run(
        """
        const c = makeContext('fr', true, 480, { point: { utc_offset_s: 3600 } }, { type: 'custom:vigie-card' });
        c.tide = i.tide;
        return tideDays(c).map((d) => ({ from: d.from, at: d.at, value: d.value, on: d.on }));
        """,
        {"now_ms": NOW * 1000, "tide": info()},
    )
    midnight = (NOW + H) // 86400 * 86400 - H
    assert [d["from"] for d in out] == [midnight + n * 86400 for n in range(14)]
    assert all(d["from"] <= d["at"] < d["from"] + 86400 for d in out if d["at"] is not None) and [d["on"] for d in out].count(True) == 1
    assert max(d["value"] for d in out if d["value"] is not None) == max(x["value"] for x in PORTS["coefficients"] if midnight <= x["t"] < midnight + 14 * 86400)


# ------------------------------------------------------------------------------------------------------ on the map
# A map whose pixels are degrees, over a background whose borders come after its first name, as in OpenFreeMap's dark style, and a
# canvas that notes what is drawn on it. The clocks are the test's own.
MAP = r"""
  const drawn = { stencils: 0, asked: 0 }, timers = new Map(); let ids = 0;
  globalThis.Path2D = class { moveTo() {} lineTo() {} closePath() {} };
  const context2d = (canvas) => new Proxy({ canvas, measureText: (w) => ({ width: w.length * 7 }), createImageData: (w, h) => ({ data: new Uint8ClampedArray(w * h * 4) }),
    getImageData: (x, y, w, h) => ({ data: new Uint8ClampedArray(w * h * 4).fill(255) }), fill: (p) => { if (p instanceof Path2D) drawn.stencils++; } }, { get: (o, k) => (k in o ? o[k] : () => {}), set: (o, k, v) => { o[k] = v; return true; } });
  document.createElement = () => { const canvas = { width: 0, height: 0 }; canvas.getContext = () => (canvas.ctx ??= context2d(canvas)); return canvas; };
  document.hidden = false;
  globalThis.setTimeout = (f, ms) => { timers.set(++ids, [f, ms]); return ids; }; globalThis.clearTimeout = (id) => timers.delete(id);
  globalThis.setInterval = (f) => { timers.set(++ids, [f, 'every']); return ids; }; globalThis.clearInterval = globalThis.clearTimeout;
  const elapse = (ms) => { for (const [id, [f, wait]] of [...timers]) if (wait === 'every' || wait <= ms) { if (wait !== 'every') timers.delete(id); f(); } };
  let frames = []; globalThis.requestAnimationFrame = (f) => { frames.push(f); return frames.length; }; globalThis.cancelAnimationFrame = () => { frames = []; };
  let clock = 0; globalThis.performance = { now: () => clock };
  const frame = (ms) => { clock += ms; const now = frames; frames = []; now.forEach((f) => f(clock)); };
  const layers = [{ id: 'background', type: 'background' }, { id: 'water', type: 'fill', source: 'omt', 'source-layer': 'water' }, { id: 'water_name', type: 'symbol', source: 'omt', 'source-layer': 'water_name' },
    { id: 'boundary', type: 'line', source: 'omt', 'source-layer': 'boundary' }, { id: 'place_other', type: 'symbol', source: 'omt', 'source-layer': 'place' }];
  const sources = new Map([['omt', {}]]), listeners = { render: new Set() }, shown = {}; let ready = false, view = [-9.5, 40.5, 6.5, 51.5];
  const map = { getStyle: () => ({ layers }), getLayer: (id) => layers.find((l) => l.id === id), getSource: (id) => sources.get(id), isSourceLoaded: () => ready, isStyleLoaded: () => ready,
    addSource: (id, s) => sources.set(id, { ...s, setCoordinates(x) { this.coordinates = x; }, play() { drawn.plays = (drawn.plays || 0) + 1; }, pause() {} }), addLayer: (l, before) => { const k = layers.findIndex((x) => x.id === before); layers.splice(k < 0 ? layers.length : k, 0, l); },
    setLayoutProperty: (id, k, v) => { shown[id] = v; }, on: (k, f) => (listeners[k] ??= new Set()).add(f), off: (k, f) => listeners[k]?.delete(f), triggerRepaint: () => {},
    querySourceFeatures: () => { drawn.asked++; return [{ geometry: { type: 'Polygon', coordinates: [[[-9, 41], [-2, 41], [-2, 49], [-9, 49], [-9, 41]]] } }]; },
    getBounds: () => ({ getWest: () => view[0], getSouth: () => view[1], getEast: () => view[2], getNorth: () => view[3] }), getCenter: () => ({ lng: (view[0] + view[2]) / 2, lat: (view[1] + view[3]) / 2 }),
    getZoom: () => 4, project: ([lon, lat]) => ({ x: (lon - view[0]) * 10, y: (view[3] - lat) * 10 }) };
  const render = () => [...listeners.render].forEach((f) => f());
"""


def test_the_picture_of_the_sea_on_the_map() -> None:
    out = run(
        WAVE
        + MAP
        + """
        const g = { ...grid(41, 17, () => 1, () => 1, () => 0), west: -20, east: 20, south: 38, north: 54 };
        const scene = { meta, grid: g, view: 'now', t: meta.referenceUtc, theme: 'dark', running: false, font: 'sans-serif', words: { crest: 'high', hour: () => '1 h', pivot: 'turns' }, taken: () => [] };
        const painter = new TideFieldPainter(), order = () => layers.map((l) => l.id), corner = () => sources.get('tide-field')?.coordinates[0], out = {};
        painter.attach(map, () => tideBefore(map));
        painter.draw(scene); render(); out.waiting = order();                     // the tiles of the coast are not there yet
        ready = true; render(); out.first = { order: order(), stencils: drawn.stencils, shown: shown['tide-field'], corner: corner() };
        painter.draw({ ...scene, view: 'when' }); out.view = { asked: drawn.asked, plays: drawn.plays }; // another question: the same stencil
        view = [-12, 42, 4, 53]; ready = false; painter.renew(); out.moving = { shown: shown['tide-field'], corner: corner() };
        ready = true; render(); out.moved = { asked: drawn.asked, corner: corner(), listening: listeners.render.size };
        ready = false; painter.renew(); elapse(4000); out.late = { asked: drawn.asked, plays: drawn.plays, timers: timers.size, listening: listeners.render.size }; // a coast slow to come: the grid's own
        ready = true; render(); out.come = { asked: drawn.asked, timers: timers.size, listening: listeners.render.size };  // then the base map's, once it is there
        ready = false;        painter.renew(); painter.rest(); const plays = drawn.plays; elapse(9000); painter.renew(); out.rest = { timers: timers.size, listening: listeners.render.size, drawn: drawn.plays - plays };
        painter.wake(); out.awake = timers.size > 0; ready = true; render(); out.back = drawn.plays - plays; ready = false; painter.rest(); painter.wake(); out.idle = timers.size;
        painter.renew(); painter.clear(); out.cleared = { shown: shown['tide-field'], timers: timers.size, listening: listeners.render.size };
        return out;
        """,
        {},
    )
    assert "tide-field" not in out["waiting"]
    # over the borders, which would pass for lines of the tide on the sea, and under the names
    assert out["first"]["order"] == ["background", "water", "water_name", "boundary", "tide-field", "place_other"]
    assert out["first"]["stencils"] == 1 and out["first"]["shown"] == "visible"
    west, north = out["first"]["corner"]
    assert west < -9.5 and north > 51.5  # the view and a margin: a short drag uncovers nothing
    assert out["view"]["asked"] == 1 and out["view"]["plays"] == 1
    assert out["moving"] == {"shown": "visible", "corner": out["first"]["corner"]}  # the last picture stays until the coast is there
    assert out["moved"]["asked"] == 2 and out["moved"]["corner"][0] < west and out["moved"]["listening"] == 0
    assert out["late"]["asked"] == 2 and out["late"]["plays"] == out["view"]["plays"] + 2 and out["late"]["listening"] == 1
    assert out["come"] == {"asked": 3, "timers": 0, "listening": 0}
    # another page, a hidden tab: nothing is waited for nor drawn; the picture that was due is made on the way back, once
    assert out["rest"] == {"timers": 0, "listening": 0, "drawn": 0}
    assert out["awake"] is True and out["back"] > 0 and out["idle"] == 0
    assert out["cleared"] == {"shown": "none", "timers": 0, "listening": 0}


CARD = (
    WAVE
    + MAP
    + r"""
  const labels = { innerHTML: '', children: [], clientWidth: 412, clientHeight: 480 }, asks = [], fetched = [], draws = []; let renders = 0, grids = { ok: false, status: 404 };
  const card = Object.create(VigieCard.prototype), info = { ...i.meta, reference_utc: Math.floor(__now / 1000) };
  let ports = async () => ({ ...i.ports, status: 'ok' });
  const real = TideFieldPainter.prototype.draw; TideFieldPainter.prototype.draw = function (s) { draws.push([s.view, s.t, s.running]); return real.call(this, s); };
  const reply = i.grid;
  Object.assign(card, { _gl: map, _glReady: true, _page: 'map', isConnected: true, _dark: true, _tideView: 'now', _mapBox: { querySelector: () => labels }, _mapRoom() {}, _mapOn: { towns: true, flow: false, wind: false, tide: true, radar: false },
    _config: { type: 'custom:vigie-card', entry_id: 'e1' }, _mapC: makeContext('fr', true, 480, { point: { utc_offset_s: 3600 } }, { type: 'custom:vigie-card' }), _render() { renders++; }, _renderSoon() { renders++; },
    _hass: { callWS: async (m) => { asks.push(m.type); return m.type === 'vigie/card/tide_ports' ? ports() : { ...info, status: 'ok', grid_url: '/g?v=' + info.version }; },
      fetchWithAuth: async (url) => { fetched.push(url); const a = grids; return { ok: a.ok, status: a.status, arrayBuffer: async () => new Uint8Array(reply).buffer }; } } });
  Object.defineProperty(card, 'shadowRoot', { value: { querySelector: () => null, querySelectorAll: () => [] } });
  const settle = async () => { for (let k = 0; k < 20; k++) await null; }, count = (t) => asks.filter((x) => x === 'vigie/card/' + t).length, now = () => Math.floor(__now / 1000);
"""
)


def vtid() -> list[int]:
    """A small sea of one constituent, as the instance gives it (``vtid-1``)."""
    cells = 9
    header = struct.pack("<4sHHHHfffff", b"VTID", 1, 1, 3, 3, -10.0, 40.0, 10.0, 60.0, 0.005)
    return list(header + bytes([1] * cells) + b"\x00" + struct.pack(f"<{2 * cells}h", *([400] * cells + [0] * cells)))


META = {"version": "a1b2c3d4e5f6", "format": "vtid-1", "constituents": ["M2"], "omega_rad_s": [1.405189e-4], "phase_rad": [0.0], "factor": [1.0],
        "valid_window_days": 7, "model": "FES2022b", "lat_bounds": [-66, 66]}


def element(script: str) -> Any:
    return run(CARD + script, {"now_ms": NOW * 1000, "meta": META, "grid": vtid(), "ports": {k: PORTS[k] for k in ("ports", "gaps", "coefficients", "attributions")}})


def test_the_element_asks_draws_and_follows_the_clock() -> None:
    out = element(
        """
        card._tideSync(); await settle();
        const t = card._tideState, first = { error: t.gridError?.kind, fetched: fetched.length, held: card._tidesFirst(), ports: count('tide_ports') };
        card._tideSync(); await settle(); const again = fetched.length;             // a failure is remembered: not asked again at once
        __now += 61000; grids = { ok: false, status: 502 }; card._tideSync(); await settle(); const failed = { error: t.gridError?.kind, fetched: fetched.length };
        __now += 61000; grids = { ok: true, status: 200 }; card._tideSync(); await settle();
        const had = { error: t.gridError, held: card._tidesFirst(), draws: draws.length, at: draws[0]?.[1], nowS: t.nowS };
        for (let k = 0; k < 3; k++) card._tideSync();                              // the check every 5 s of `_idle`: nothing new, nothing drawn
        const idle = draws.length; card._tideView = 'when'; card._tideDraw(); const asked = draws[draws.length - 1][0]; card._tideDraw(true); const forced = draws.length;
        __now += 360000; card._tideSync(); const followed = { nowS: t.nowS, now: now(), at: draws[draws.length - 1][1] };
        card._tideT = now() + 3600; card._tideDraw(); __now += 4000000; card._tideSync(); const past = { t: card._tideT, at: draws[draws.length - 1][1], now: now() };
        __now += 8 * 86400000; card._tideSync(); const old = { meta: t.meta, status: t.status };
        return { first, again, failed, had, idle, asked, forced, followed, past, old, field: count('tide_field') };
        """
    )
    # a slice the integration does not have: said, the other layers given back, asked again a minute later only
    assert out["first"] == {"error": "missing", "fetched": 1, "held": False, "ports": 1} and out["again"] == 1
    assert out["failed"] == {"error": "failed", "fetched": 2}
    assert out["had"]["error"] is None and out["had"]["held"] is True and out["had"]["draws"] == 1 and out["had"]["at"] == out["had"]["nowS"]
    assert out["idle"] == 1 and out["asked"] == "when" and out["forced"] == 3
    assert out["followed"]["nowS"] == out["followed"]["now"] == out["followed"]["at"]
    assert out["past"]["t"] is None and out["past"]["at"] == out["past"]["now"]  # a moment chosen that is past is left for the clock's
    assert out["old"] == {"meta": None, "status": "failed"}  # constants past their week draw nothing


def test_the_ports_are_asked_where_there_are_some() -> None:
    out = element(
        """
        grids = { ok: true, status: 200 };
        view = [-80, 30, -60, 45]; card._tideSync(); await settle(); const away = count('tide_ports');
        view = [-9.5, 40.5, 6.5, 51.5]; card._tideMoved(); await settle(); const near = { asked: count('tide_ports'), ports: card._tidePorts.data.ports.length, near: card._tidePortsNear.split(',').length };
        __now += 11 * 60000; ports = async () => ({ status: 'unavailable' }); card._tideSync(); await settle(); const kept = { asked: count('tide_ports'), ports: card._tidePorts.data.ports.length, failed: card._tidePorts.failed };
        card._tidePorts = null; ports = async () => { throw { code: 'unknown_command' }; }; card._tideSync(); await settle(); __now += 3500000; card._tideSync(); await settle(); const hour = count('tide_ports');
        const old = { asked: hour, off: card._tidePorts.off, failed: card._tidePorts.failed, status: card._tideState.status };
        __now += 200000; ports = async () => ({ ...i.ports, status: 'ok' }); card._tideSync(); await settle();
        return { away, near, kept, old, updated: { off: card._tidePorts.off, ports: card._tidePorts.data?.ports.length } };
        """
    )
    assert out["away"] == 0 and out["near"] == {"asked": 1, "ports": 10, "near": 10}
    assert out["kept"] == {"asked": 2, "ports": 10, "failed": True}  # the hours already read hold
    assert out["old"] == {"asked": 3, "off": True, "failed": False, "status": "ok"}  # an integration without the command
    assert out["updated"] == {"off": False, "ports": 10}  # updated since, or still starting then: seen within the hour


def test_the_time_runs_hour_after_hour_and_stops() -> None:
    out = element(
        """
        grids = { ok: true, status: 200 }; card._tideSync(); await settle();
        const hour = Math.floor(now() / 3600) * 3600, t = card._tideState, at = () => (card._tideT - hour) / 3600;
        card._tideChooseHour(3); const run = []; for (let k = 0; k < 8; k++) { frame(100); run.push(draws[draws.length - 1]); }
        const chosen = { at: at(), from: draws[1]?.[1], last: draws[draws.length - 1], steady: run.slice(1).every((d, k) => d[1] >= run[k][1]) };
        card._tideChooseHour(0); frame(800); const back = card._tideT;
        card._tidePlay(true); const hours = []; for (let k = 0; k < 5; k++) { hours.push(at()); frame(800); } const playing = t.playing; card._tideStop();
        card._tideChooseHour(48); frame(800); card._tidePlay(true); const again = card._tideT; card._tideStop();
        card._mapC.tide = card._tideInfo(card._mapC); card._tideChooseDay(4); const day = { from: card._tideFrom, t: card._tideT, time: card._tideTime() };
        card._tideChooseDay(10); const beyond = card._tideT === day.t; card._tideChooseDay(0); const today = [card._tideT, card._tideFrom];
        ready = false; view = [-12, 42, 4, 53]; card._tideMoved(); const waited = timers.size; document.hidden = true; card._tideSync(); const hidden = [waited > 0, timers.size, listeners.render.size]; document.hidden = false; card._tideSync(); const seen = timers.size > 0;
        card._mapOn.tide = false; card._tideSync();
        return { chosen, back, hours, playing, stopped: t.playing, again, day, hour, beyond, today, hidden, seen, left: timers.size, off: [card._tideState, card._tideT, shown['tide-field'] ?? null] };
        """
    )
    assert out["chosen"]["at"] == 3 and out["chosen"]["last"] == ["now", out["hour"] + 3 * H, False] and out["chosen"]["steady"] is True
    assert out["back"] is None and out["hours"] == [1, 2, 3, 4, 5] and out["playing"] is True and out["stopped"] is False
    assert out["again"] is None  # from the end of the slider, it starts again from now
    # a day further than the slider: its own two days, from its midnight; the days past the constants are not gone to
    midnight = (NOW + H) // 86400 * 86400 - H + 4 * 86400
    assert out["day"]["from"] == midnight and midnight <= out["day"]["t"] < midnight + 86400 and out["day"]["time"]["base"] == midnight
    assert out["beyond"] is True and out["today"] == [None, None]
    assert out["hidden"] == [True, 0, 0] and out["seen"] is True and out["left"] == 0  # a hidden tab waits for nothing
    assert out["off"][:2] == [None, None]
