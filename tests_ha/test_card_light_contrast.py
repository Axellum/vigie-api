"""The light theme of the card reads outside its home page: every text written in a colour of its own reads at 4.5:1 at least on
what it is written on, on Home Assistant's light card (`#FFFFFF`) and on its light page (`#FAFAFA`), and so do the inks the card's
style sheet writes its words in (`--vc-texte`, `--vc-t2`...).

A review of 2026-12-20 measured 128 texts out of 1,300 under 4.5:1 in the light theme outside the home page (the sun hours at
2.0:1, the snow at 2.6:1, the accent of "Today" and of the chosen tab at 3.9:1 on the light page): nine inks of the light
palette, the sun hours and the snow written in the colour of their icon. The sun hours and the snow are now written in the text's
colour, their colour on the dot beside them; the inks are darker. The dark theme is held by its own tests and by
`tools/card_contrast.py`, which measures every text and every line at the pixel in a browser (this test reads the inks the pages
are drawn with; what lies under a text that is not its card nor a box of its own is the browser's to measure).

The pages are those of the online demo (`demo/data/*.json`, real answers of the public instance), drawn by Node outside a browser
in the light theme: Details, every tab of the Place page, every beach and tab of the Sea page, the Map page (its sheet and its
menus) and every tab of the Mountain page.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

import pytest

from custom_components.vigie.card import CARD_FILE

from .conftest import recorded

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed here (it is in CI)")

DEMO = Path(__file__).resolve().parent.parent / "demo" / "data"
# Home Assistant's light card and its light page: a card is drawn on either.
GROUNDS = ("#ffffff", "#fafafa")
TEXT_MIN = 4.5
# The inks of the style sheet (`--vc-*` of `_render`) its words are written in; `filet`, `creux` and `sur` are no ink of a word.
SHEET_INKS = ("texte", "t2", "t3", "t4", "accent", "pluie", "vent")
# The tints a page writes a word or a figure in (a level, a verdict, a rain, a step of the altitude ramp), whether or not the
# demo's answers draw one: each reads at 4.5:1 on both light cards too.
TEXT_TINTS = ("vert", "jaune", "orange", "rouge", "violet", "pluieFaible", "pluieForte", "inconnu")
# Boxes whose words are written over a drawing of their own, laid under them (the landscape at the head of the Sea and Mountain
# pages of a phone): what lies under those words is measured in a browser (`tools/card_contrast.py`).
OVER_A_DRAWING = ("lsc",)

RUNNER = r"""
const fs = require('fs'), vm = require('vm');
const input = JSON.parse(fs.readFileSync(0, 'utf8'));
const context = { console, HTMLElement: class {}, customElements: { get: () => undefined, define: () => {} } };
context.window = context;
vm.createContext(context);
vm.runInContext(`Date.now = () => ${Number(input.now_ms)};`, context);
vm.runInContext(fs.readFileSync(process.argv[1], 'utf8'), context, { filename: 'vigie-card.js' });
context.__input = input;
process.stdout.write(vm.runInContext(`(() => {
  const i = __input, out = { palette: PALETTES.light, pages: {} };
  const config = { type: 'custom:vigie-card', _pages: PAGE_IDS, entry_id: 'demo', name: i.name, spot: i.spot, beaches: i.beaches, stations: i.stations };
  const make = (more) => {
    const cfg = { ...marineConfig(config), _pages: PAGE_IDS, _station: more.station || 0, _beach: more.beachIdx || 0, _at: null };
    const c = makeContext('fr', false, i.width, i.data, cfg);
    c.homeData = i.data; c.homeName = i.name; c.saved = []; c.savedReady = true; c.keptReady = true;
    c.place = i.place; c.placeAvailable = true; c.placeView = more.view || null;
    c.beach = i.beachAnswers[more.beachIdx || 0] || null; c.seaTab = more.seaTab || 'plage'; c.seaParts = !!more.seaParts;
    c.mountain = i.mountains[more.station || 0] || null; c.mtnTab = more.mtnTab || 'domain'; c.knots = true; c.mapAvailable = true;
    c.map = i.map; c.places = null; c.mapSelected = null; c.mapLayers = { towns: true, tide: true }; c.mapMenu = !!more.menu; c.townsAvailable = true;
    c.flow = { status: 'loading' }; c.wind = { status: 'loading', count: 0 }; c.radar = {}; c.tide = { ...i.tide, view: more.tide || 'now' };
    c.mapSelected = more.port ? { port: more.port } : null;
    return c;
  };
  const draw = (name, page, more) => {
    const c = make(more);
    if (!availablePages(c, PAGE_IDS).includes(page)) return null;
    out.pages[name] = PAGE_RENDER[page](c) || '';
    return c;
  };
  draw('details', 'details', {});
  const first = draw('place', 'place', {});
  for (const view of (first && first.placeViews) || []) draw('place:' + view, 'place', { view });
  (i.beaches || []).forEach((b, k) => {
    for (const [seaTab, seaParts] of [['plage', false], ['plage', true], ['surf', false], ['wind', false]]) draw('sea:' + k + ':' + seaTab + (seaParts ? '+parts' : ''), 'sea', { beachIdx: k, seaTab, seaParts });
  });
  (i.stations || []).forEach((s, k) => {
    for (const mtnTab of ['domain', 'avalanche', 'altitude']) draw('mountain:' + k + ':' + mtnTab, 'mountain', { station: k, mtnTab });
  });
  draw('map', 'map', {});
  draw('map:menu', 'map', { menu: true });
  draw('map:when', 'map', { tide: 'when' });
  draw('map:range', 'map', { tide: 'range' });
  draw('map:port', 'map', { port: 'saint-malo' });
  return JSON.stringify(out);
})()`, context));
"""


def tides(now: int) -> dict[str, Any]:
    """The map of the tides with the ports of the recorded answer (``tideports_2026-12-22.json``), moved to the hour of the demo."""
    answer = recorded("tideports_2026-12-22.json")
    late = now - answer["gaps"][0]["measured"] - 300
    data = {
        "ports": [{**p, "extremes": [{**e, "t": e["t"] + late} for e in p["extremes"]]} for p in answer["ports"]],
        "gaps": [{**g, "measured": g["measured"] + late} for g in answer["gaps"]],
        "coefficients": [{**x, "t": x["t"] + late} for x in answer["coefficients"]],
        "attributions": answer["attributions"],
    }
    return {"status": "ok", "t": now, "isNow": True, "base": now // 3600 * 3600, "last": now + 5 * 86400, "steps": 48, "value": 0, "playing": False,
            "near": [p["id"] for p in answer["ports"]], "data": data, "coefficient": 78, "lon": 2.0, "held": True, "others": False, "model": "FES2022b", "gridError": None}


def demo(place: str) -> dict[str, Any]:
    """What the demo gives the card of a recorded place (as `demo/demo.js` answers its commands), at the hour of the record."""
    record = json.loads((DEMO / f"{place}.json").read_text(encoding="utf-8"))
    answer = record["answer"]
    if answer.get("warnings"):
        answer["warnings"]["vigilances"] = (record.get("vigilances") or {}).get(
            "fr", answer["warnings"].get("vigilances")
        )
    page = record.get("place_page") or {}
    return {
        "name": record["place"]["name"],
        "spot": record["place"].get("spot"),
        "beaches": record["place"].get("beaches") or [],
        "stations": record["place"].get("stations") or [],
        "data": answer,
        "place": {"language": "fr", "risks": page.get("risks"), "water": page.get("water")} if page else None,
        "beachAnswers": [{"language": "fr", **b} for b in record.get("beaches") or []],
        "mountains": [{"language": "fr", **m} for m in record.get("mountain") or []],
        "map": json.loads((DEMO / "map.json").read_text(encoding="utf-8"))["map"],
        "now_ms": (record["recorded_utc"] + 5) * 1000,
        "tide": tides(record["recorded_utc"] + 5),
    }


def render(place: str, width: int) -> dict[str, Any]:
    payload = {**demo(place), "width": width}
    run = subprocess.run(
        ["node", "-e", RUNNER, str(CARD_FILE)],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    assert run.returncode == 0, run.stderr
    return json.loads(run.stdout)


# --------------------------------------------------------------------------------------------------------- colours
def rgb(colour: str) -> tuple[float, float, float, float] | None:
    """An sRGB colour with its opacity, from `#rgb`, `#rrggbb` or `rgb(a)(...)`; None for anything else."""
    colour = colour.strip().lower()
    if m := re.fullmatch(r"#([0-9a-f]{3})", colour):
        return (*(int(ch * 2, 16) for ch in m.group(1)), 1.0)  # type: ignore[return-value]
    if m := re.fullmatch(r"#([0-9a-f]{6})", colour):
        h = m.group(1)
        return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), 1.0)
    if m := re.fullmatch(r"rgba?\(\s*([\d.]+)[ ,]+([\d.]+)[ ,]+([\d.]+)(?:[ ,/]+([\d.]+%?))?\s*\)", colour):
        a = m.group(4)
        alpha = 1.0 if a is None else float(a[:-1]) / 100 if a.endswith("%") else float(a)
        return (float(m.group(1)), float(m.group(2)), float(m.group(3)), alpha)
    return None


def luminance(c: tuple[float, ...]) -> float:
    def channel(v: float) -> float:
        v /= 255
        return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4

    return 0.2126 * channel(c[0]) + 0.7152 * channel(c[1]) + 0.0722 * channel(c[2])


def contrast(a: tuple[float, ...], b: tuple[float, ...]) -> float:
    la, lb = luminance(a), luminance(b)
    return (max(la, lb) + 0.05) / (min(la, lb) + 0.05)


def over(top: tuple[float, ...], under: tuple[float, ...], alpha: float) -> tuple[float, float, float]:
    return tuple(t * alpha + u * (1 - alpha) for t, u in zip(top[:3], under[:3], strict=True))  # type: ignore[return-value]


class Inks(HTMLParser):
    """Each text of a page, the ink it is written in and the ground of its own box, when the page writes them itself."""

    VOID = {
        "br",
        "img",
        "input",
        "hr",
        "meta",
        "link",
        "path",
        "line",
        "circle",
        "rect",
        "polyline",
        "polygon",
        "ellipse",
        "stop",
        "use",
    }

    def __init__(self, sheet: dict[str, str]) -> None:
        super().__init__(convert_charrefs=True)
        self.sheet = sheet
        paper = rgb(sheet.get("sur", "#ffffff"))
        self.paper = paper[:3] if paper else (255, 255, 255)
        self.stack: list[dict[str, Any]] = []
        self.found: list[dict[str, Any]] = []

    def colour(self, value: str | None) -> tuple[float, ...] | None:
        if not value:
            return None
        value = value.strip()
        if m := re.fullmatch(r"var\(--vc-([a-z0-9]+)\)", value):
            value = self.sheet.get(m.group(1), "")
        return rgb(value)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = dict(attrs)
        style = {
            k.strip().lower(): v.strip()
            for k, _, v in (d.partition(":") for d in (a.get("style") or "").split(";"))
            if k.strip()
        }
        frame: dict[str, Any] = {"tag": tag}
        ink = self.colour(style.get("color")) or (self.colour(a.get("fill")) if tag in ("text", "tspan") else None)
        if ink:
            frame["ink"] = ink
        alpha = 1.0
        for k in ("opacity", "fill-opacity"):
            for v in (style.get(k), a.get(k) if tag in ("text", "tspan") or k == "opacity" else None):
                if v and re.fullmatch(r"[\d.]+", v):
                    alpha *= float(v)
        frame["alpha"] = alpha
        paint = style.get("background-color") or style.get("background")
        ground = self.colour(paint)
        if ground and ground[3] > 0:
            frame["ground"] = ground
        elif paint and paint.lower() not in ("none", "transparent") or style.get("background-image", "none") != "none":
            frame["ground"] = None  # a gradient or a picture (the scene of the Sea page): measured in a browser
        if tag in ("text", "tspan") and a.get("paint-order") == "stroke" and (halo := self.colour(a.get("stroke"))):
            frame["halo"] = halo
        if set((a.get("class") or "").split()) & set(OVER_A_DRAWING):
            frame["ground"] = None
        if tag in self.VOID or (a.get("aria-hidden") == "true" and tag == "svg"):
            frame["void"] = True
        self.stack.append(frame)
        if tag in self.VOID:
            self.stack.pop()

    def handle_endtag(self, tag: str) -> None:
        for i in range(len(self.stack) - 1, -1, -1):
            if self.stack[i]["tag"] == tag:
                del self.stack[i:]
                return

    def handle_data(self, data: str) -> None:
        words = " ".join(data.split())
        if not words or any(f["tag"] in ("style", "script", "title", "desc") for f in self.stack):
            return
        ink = next((f for f in reversed(self.stack) if "ink" in f), None)
        if ink is None:
            return  # written in an ink of the style sheet (checked below)
        alpha = 1.0
        for f in self.stack[self.stack.index(ink) :]:
            alpha *= f["alpha"]
        own = next((f for f in reversed(self.stack) if "ground" in f or "halo" in f), None)
        if own is not None and "halo" not in own and own["ground"] is None:
            return
        drawn = any(
            f["tag"] == "svg" for f in self.stack[self.stack.index(own) + 1 if own else 0 : self.stack.index(ink) + 1]
        )
        if drawn and own is not None and "halo" not in own:
            return  # a drawing inside a box: what lies under its words is the drawing's (measured in a browser)
        if drawn and own is None and ink["ink"][:3] == self.paper:
            return  # a word in the card's own white inside a drawing: written on a shape of it (measured in a browser)
        self.found.append(
            {"words": words[:40], "ink": ink["ink"], "alpha": alpha, "own": own and (own.get("halo") or own["ground"])}
        )


def low_texts(html: str, sheet: dict[str, str]) -> list[str]:
    """The texts of a page under 4.5:1 on what they are written on, as `words ink on ground: ratio`."""
    parser = Inks(sheet)
    parser.feed(html)
    out = []
    for t in parser.found:
        for name in GROUNDS:
            card = rgb(name)
            assert card is not None
            ground = over(t["own"], card, t["own"][3]) if t["own"] else card[:3]
            ink = over(t["ink"], ground, t["ink"][3] * t["alpha"])
            r = contrast(ink, ground)
            if r < TEXT_MIN:
                hx = "#" + "".join(f"{round(v):02x}" for v in t["ink"][:3])
                gx = "#" + "".join(f"{round(v):02x}" for v in ground)
                out.append(f"{t['words']!r} {hx} on {gx}: {r:.2f}")
                break
    return out


@pytest.mark.parametrize("width", [480, 1280])
@pytest.mark.parametrize("place", ["biarritz", "chamonix", "tokyo"])
def test_each_text_of_the_light_theme_reads_at_4_5_to_1_outside_the_home_page(place: str, width: int) -> None:
    out = render(place, width)
    sheet = {k: v for k, v in out["palette"].items() if isinstance(v, str)}
    assert out["pages"], "no page drawn"
    low = {name: found for name, html in out["pages"].items() if (found := low_texts(html, sheet))}
    assert not low, json.dumps(low, ensure_ascii=False, indent=1)


def test_the_inks_of_the_light_style_sheet_and_its_tints_read_at_4_5_to_1() -> None:
    palette = render("chamonix", 480)["palette"]
    inks = {name: palette[name] for name in SHEET_INKS + TEXT_TINTS}
    inks.update({f"ramp[{i}]": v for i, v in enumerate(palette["ramp"])})
    for name, value in inks.items():
        ink = rgb(value)
        assert ink is not None
        for ground in GROUNDS:
            g = rgb(ground)
            assert g is not None
            assert contrast(ink, g) >= TEXT_MIN, (name, value, ground)


def test_the_snow_of_the_light_theme_has_an_edge_that_reads_at_3_to_1() -> None:
    # The snow keeps its pale blue in the light theme, apart from the solid blue of the rain: its marks are drawn with an edge
    # of their own, which must read as a mark (3:1) on both light cards.
    palette = render("chamonix", 480)["palette"]
    edge = rgb(palette["neigeTrait"])
    assert edge is not None
    for ground in GROUNDS:
        g = rgb(ground)
        assert g is not None
        assert contrast(edge, g) >= 3.0, (palette["neigeTrait"], ground)


def test_the_test_sees_a_pale_text_and_a_pale_chip() -> None:
    # A golden figure on the card, a white word on a pale chip, a word on its halo and one inside a drawing of a box.
    sheet = {"texte": "#12171c", "carte": "#ffffff"}
    html = (
        '<span style="color:#F2A900">8 h</span><span class="sn" style="background:#7FA6CC;color:#FFFFFF">3 cm</span>'
        '<b style="color:var(--vc-texte)">lu</b><svg><text fill="#12171c" stroke="#7FA6CC" paint-order="stroke">x</text></svg>'
        '<div style="background:#123456"><svg><text fill="#12171c">dessin</text></svg></div>'
    )
    found = low_texts(html, sheet)
    assert [f.split(" ", 1)[0] for f in found] == ["'8", "'3"], found
