"""Vigie's own base map on the card's Map page (vigie-web ``docs/basemap.md``): the website's style read through the integration
(``vigie/card/basemap``, ``basemap.py``), the folder of its tiles made a full address, kept an hour; the card's protocol
``vigie-base`` that reads Vigie's tile when the copy holds it and OpenFreeMap's otherwise; OpenFreeMap's style when there is
none.

The style is the website's dark one as the public server gave it on 2026-11-29 (its layers left out: the integration does not
read them). The card runs in Node outside a browser, with a fake ``fetch``; the real map is tried in a real Home Assistant by the
``card`` job.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from collections.abc import Callable
from typing import Any

import pytest
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker
from pytest_homeassistant_custom_component.typing import WebSocketGenerator

from custom_components.vigie import basemap
from custom_components.vigie.basemap import card_style
from custom_components.vigie.card import CARD_FILE

from .conftest import setup_entry
from .payloads import URL
from .test_map import ask, calls

OFM = "https://tiles.openfreemap.org/backup_planet/20261122_124456_pt/{z}/{x}/{y}.pbf"
SITE_STYLE = {
    "version": 8,
    "name": "Dark",
    "sources": {
        "ne2_shaded": {"maxzoom": 6, "tileSize": 256, "tiles": ["https://tiles.openfreemap.org/natural_earth/ne2sr/{z}/{x}/{y}.png"], "type": "raster"},
        "openmaptiles": {"type": "vector", "tiles": [f"vigie-base://tile/{{z}}/{{x}}/{{y}}?local=/data/basemap/20261122/dark&then={OFM}"], "maxzoom": 14},
    },
    "sprite": "https://vigie.auxfilsdesidees.fr/data/basemap/20261122/sprites/ofm_f384/ofm",
    "glyphs": "https://vigie.auxfilsdesidees.fr/data/basemap/20261122/fonts/{fontstack}/{range}.pbf",
    "layers": [],
}
STYLE_PATH = "/data/basemap/dark.json"


# ------------------------------------------------------------------------------------------------------------ the integration
def test_the_folder_of_the_tiles_becomes_a_full_address_of_the_instance() -> None:
    style = card_style(SITE_STYLE, URL)
    assert style is not None
    assert style["sources"]["openmaptiles"]["tiles"] == [f"vigie-base://tile/{{z}}/{{x}}/{{y}}?local={URL}/data/basemap/20261122/dark&then={OFM}"]
    assert style["sources"]["openmaptiles"]["maxzoom"] == 14 and style["sources"]["ne2_shaded"] == SITE_STYLE["sources"]["ne2_shaded"]
    assert style["sprite"] == SITE_STYLE["sprite"] and style["glyphs"] == SITE_STYLE["glyphs"]  # full addresses already
    # A sprite or glyphs given as paths of the website get its address too.
    relative = {**SITE_STYLE, "sprite": "/data/basemap/20261122/sprites/ofm_f384/ofm", "glyphs": "/data/basemap/20261122/fonts/{fontstack}/{range}.pbf"}
    made = card_style(relative, URL)
    assert made is not None and made["sprite"] == f"{URL}/data/basemap/20261122/sprites/ofm_f384/ofm"
    assert made["glyphs"] == f"{URL}/data/basemap/20261122/fonts/{{fontstack}}/{{range}}.pbf"


def test_a_style_without_vigies_tiles_gives_none() -> None:
    plain = {**SITE_STYLE, "sources": {**SITE_STYLE["sources"], "openmaptiles": {"type": "vector", "url": "https://tiles.openfreemap.org/planet"}}}
    assert card_style(plain, URL) is None  # the website without its copy: OpenFreeMap's style, drawn by the card as before
    assert card_style({"detail": "Not Found"}, URL) is None and card_style([], URL) is None and card_style(None, URL) is None
    two = {**SITE_STYLE, "sources": {"openmaptiles": {"tiles": ["vigie-base://a", "vigie-base://b"]}}}
    assert card_style(two, URL) is None


@pytest.fixture
async def biarritz(hass: HomeAssistant, mock_instance: Callable[..., None], biarritz_entry: MockConfigEntry, no_stream: None) -> MockConfigEntry:
    mock_instance()
    await setup_entry(hass, biarritz_entry)
    return biarritz_entry


async def test_the_card_gets_the_style_kept_an_hour(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    aioclient_mock: AiohttpClientMocker,
    biarritz: MockConfigEntry,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    clock = [1000.0]
    monkeypatch.setattr(basemap.time, "monotonic", lambda: clock[0])
    aioclient_mock.get(f"{URL}{STYLE_PATH}", json=SITE_STYLE)
    answer = await ask(hass_ws_client, hass, {"type": "vigie/card/basemap", "theme": "dark"})
    assert answer["success"], answer
    assert answer["result"]["style"]["sources"]["openmaptiles"]["tiles"][0].startswith(f"vigie-base://tile/{{z}}/{{x}}/{{y}}?local={URL}/data/basemap/")
    # Another screen within the hour: nothing read again; after it, read again.
    await ask(hass_ws_client, hass, {"type": "vigie/card/basemap", "theme": "dark"})
    assert len(calls(aioclient_mock, STYLE_PATH)) == 1
    clock[0] += basemap.FRESH_S + 1
    await ask(hass_ws_client, hass, {"type": "vigie/card/basemap", "theme": "dark"})
    assert len(calls(aioclient_mock, STYLE_PATH)) == 2


async def test_an_instance_without_the_website_gives_no_style_and_a_failure_keeps_the_last_one(
    hass: HomeAssistant, hass_ws_client: WebSocketGenerator, aioclient_mock: AiohttpClientMocker, biarritz: MockConfigEntry,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    clock = [1000.0]
    monkeypatch.setattr(basemap.time, "monotonic", lambda: clock[0])
    aioclient_mock.get(f"{URL}{STYLE_PATH}", json={"detail": "Not Found"}, status=404)
    assert (await ask(hass_ws_client, hass, {"type": "vigie/card/basemap", "theme": "dark"}))["result"] == {"style": None}
    # Asked again after RETRY_S, not before.
    await ask(hass_ws_client, hass, {"type": "vigie/card/basemap", "theme": "dark"})
    assert len(calls(aioclient_mock, STYLE_PATH)) == 1
    clock[0] += basemap.RETRY_S + 1
    aioclient_mock.clear_requests()
    aioclient_mock.get(f"{URL}{STYLE_PATH}", json=SITE_STYLE)
    good = (await ask(hass_ws_client, hass, {"type": "vigie/card/basemap", "theme": "dark"}))["result"]["style"]
    assert good is not None
    # The website down an hour later: the last good style is served, and asked again after RETRY_S.
    clock[0] += basemap.FRESH_S + 1
    aioclient_mock.clear_requests()
    aioclient_mock.get(f"{URL}{STYLE_PATH}", status=502)
    assert (await ask(hass_ws_client, hass, {"type": "vigie/card/basemap", "theme": "dark"}))["result"]["style"] == good
    await ask(hass_ws_client, hass, {"type": "vigie/card/basemap", "theme": "dark"})
    assert len(calls(aioclient_mock, STYLE_PATH)) == 1


async def test_a_theme_that_is_not_one_is_refused(hass: HomeAssistant, hass_ws_client: WebSocketGenerator, biarritz: MockConfigEntry) -> None:
    answer = await ask(hass_ws_client, hass, {"type": "vigie/card/basemap", "theme": "../etc"})
    assert not answer["success"] and answer["error"]["code"] == "invalid_format"


# ------------------------------------------------------------------------------------------------------------------ the card
def run(script: str) -> Any:
    """Run ``script`` (an async function body) in the card's context, with ``URL`` and a fake ``fetch`` (``__fetched``)."""
    runner = r"""
const fs = require('fs'), vm = require('vm');
const fetched = [];
const context = { console, setTimeout, URL, HTMLElement: class {}, customElements: { get: () => undefined, define: () => {} },
  document: { hidden: false }, Float32Array, Uint8ClampedArray, __fetched: fetched,
  fetch: async (url) => { fetched.push(url); const status = url.includes('/missing/') ? 404 : url.includes('/broken/') ? 503 : 200;
    return { ok: status === 200, status, headers: { get: () => null }, arrayBuffer: async () => new ArrayBuffer(url.length) }; } };
context.window = context;
vm.createContext(context);
vm.runInContext(fs.readFileSync(process.argv[1], 'utf8'), context, { filename: 'vigie-card.js' });
Promise.resolve(vm.runInContext(`(async () => {` + process.argv[2] + `})()`, context)).then((out) => process.stdout.write(JSON.stringify(out)));
"""
    result = subprocess.run(["node", "-e", runner, str(CARD_FILE), script], capture_output=True, text=True, encoding="utf-8", check=False)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


node = pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed here (it is in CI)")


@node
def test_the_tiles_the_copy_holds() -> None:
    out = run(r"""return [
      basemapHeld(0, 0, 0), basemapHeld(5, 31, 10),   // the world up to zoom 5
      basemapHeld(6, 32, 22), basemapHeld(8, 131, 91), // Paris at 6, Lyon at 8
      basemapHeld(8, 84, 117),                         // Martinique at 8
      basemapHeld(6, 0, 0), basemapHeld(8, 200, 100),  // the sea north of Canada, Central Asia
      basemapHeld(9, 263, 183), basemapHeld(-1, 0, 0), basemapHeld(2.5, 0, 0),
    ];""")
    assert out == [True, True, True, True, True, False, False, False, False, False]


@node
def test_a_tile_is_vigies_when_the_copy_holds_it_and_openfreemaps_otherwise() -> None:
    local = "https://vigie.example/data/basemap/20261122/dark"
    then = "https://tiles.openfreemap.org/backup_planet/20261122_124456_pt"
    out = run(rf"""
      const tile = (z, x, y, folder = '{local}') => `vigie-base://tile/${{z}}/${{x}}/${{y}}?local=${{folder}}&then={then}/${{z}}/${{x}}/${{y}}.pbf`;
      const sizes = [];
      for (const url of [tile(8, 131, 91), tile(9, 263, 183), tile(8, 131, 91, 'https://vigie.example/missing/x'), tile(8, 131, 91, 'https://vigie.example/broken/x')])
        sizes.push((await basemapTileFetch({{ url }}, {{ signal: {{}} }})).data.byteLength);
      let refused = null;
      try {{ await basemapTileFetch({{ url: 'https://a.b/1/2/3' }}, {{ signal: {{}} }}); }} catch (err) {{ refused = err.message; }}
      return {{ fetched: __fetched, sizes: sizes.length, refused }};
    """)
    assert out["fetched"] == [
        f"{local}/8/131/91.pbf",  # Lyon at 8: Vigie's
        f"{then}/9/263/183.pbf",  # at 9: OpenFreeMap's, the copy not asked
        "https://vigie.example/missing/x/8/131/91.pbf", f"{then}/8/131/91.pbf",  # a copy that answers 404: OpenFreeMap's
        "https://vigie.example/broken/x/8/131/91.pbf", f"{then}/8/131/91.pbf",  # one that fails: OpenFreeMap's
    ]
    assert out["sizes"] == 4 and out["refused"].startswith("Vigie card: not a tile of the base map")


@node
def test_the_card_draws_the_integrations_style_or_openfreemaps() -> None:
    out = run(r"""
      const card = (reply) => Object.assign(Object.create(customElementsClass()), { _hass: { callWS: reply }, _config: { type: 'custom:vigie-card' } });
      function customElementsClass() { return VigieCard.prototype; }
      const asked = [];
      const style = { version: 8, sources: {} };
      const got = await card(async (msg) => { asked.push(msg); return { style }; })._mapStyle('dark');
      const again = await card(async (msg) => { asked.push(msg); return { style: null }; })._mapStyle('dark'); // kept for the page
      const none = await card(async () => ({ style: null }))._mapStyle('light');
      const failed = await card(async () => { throw { code: 'unknown_command' }; })._mapStyle('light');
      let later = 0;
      const after = await card(async () => { later += 1; return { style }; })._mapStyle('light'); // a failure was not kept
      const noHass = await Object.assign(Object.create(VigieCard.prototype), { _hass: null })._mapStyle('dark');
      return { asked, got: got === style, again: again === style, none, failed, after: after === style, later, noHass };
    """)
    assert out["asked"] == [{"type": "vigie/card/basemap", "theme": "dark"}]
    assert out["got"] and out["again"] and out["after"] and out["later"] == 1
    assert out["none"] == out["failed"] == "https://tiles.openfreemap.org/styles/positron"
    assert out["noHass"] == "https://tiles.openfreemap.org/styles/dark"
