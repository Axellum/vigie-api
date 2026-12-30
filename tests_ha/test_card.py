"""The dashboard card shipped with the integration: served by Home Assistant, loaded by its frontend (a dashboard resource where
it can, ADR 0044), and in step with the commands that give it its data. Its look is checked in a real Home Assistant by the
`card` job of the workflow."""

from __future__ import annotations

import gzip
import hashlib
import json
import re
import shutil
import struct
import subprocess
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from aiohttp import web
from homeassistant.components.lovelace.const import LOVELACE_DATA
from homeassistant.core import HomeAssistant
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.vigie import async_remove_entry
from custom_components.vigie.card import (
    CARD_FILE,
    CARD_URL,
    LANDSCAPES_FOLDER,
    LANDSCAPES_URL,
    LANG_FOLDER,
    LANG_URL,
    LOCAL_URL,
    MAPLIBRE_FOLDER,
    MAPLIBRE_NAMES,
    MAPLIBRE_URL,
    _without_comments,
    async_card_back,
    async_register_card,
    async_remove_card,
)
from custom_components.vigie.const import DOMAIN

from .conftest import NORMALS, POINT, TIDES, recorded

COMPONENT = Path(__file__).resolve().parents[1] / "custom_components" / "vigie"
SOURCE = CARD_FILE.read_text(encoding="utf-8")


async def test_nothing_is_served_without_the_frontend(hass: HomeAssistant) -> None:
    assert "frontend" not in hass.config.components
    assert await async_register_card(hass) is False


async def test_the_card_is_served_and_loaded_with_the_version(hass: HomeAssistant) -> None:
    """Without dashboards keeping their resources in storage: loaded from the integration's own path, as before."""
    hass.config.components.add("frontend")
    hass.http = MagicMock(async_register_static_paths=AsyncMock())
    with patch("homeassistant.components.frontend.add_extra_js_url") as add:
        assert await async_register_card(hass) is True
    config, maplibre, languages, landscapes = hass.http.async_register_static_paths.call_args.args[0]
    assert config.url_path == CARD_URL and Path(config.path) == CARD_FILE and CARD_FILE.is_file()
    assert config.cache_headers is False  # the version in the URL is what makes a browser read a new card
    # MapLibre beside it, for its Map page: its address carries its version, so it may be kept (ADR 0048).
    assert maplibre.url_path == MAPLIBRE_URL == "/vigie/maplibre" and Path(maplibre.path) == MAPLIBRE_FOLDER
    assert languages.url_path == LANG_URL == "/vigie/lang" and Path(languages.path) == LANG_FOLDER and languages.cache_headers is True
    assert landscapes.url_path == LANDSCAPES_URL == "/vigie/landscapes" and Path(landscapes.path) == LANDSCAPES_FOLDER and landscapes.cache_headers is True
    assert maplibre.cache_headers is True and all((MAPLIBRE_FOLDER / name).is_file() for name in MAPLIBRE_NAMES)
    version = (await hass.async_add_executor_job((COMPONENT / "manifest.json").read_text)).split('"version": "')[1].split('"')[0]
    add.assert_called_once_with(hass, f"{CARD_URL}?v={version}")


def test_the_card_asks_only_commands_that_exist() -> None:
    asked = set(re.findall(r"type: '(vigie/[a-z/_]+)'", SOURCE))
    registered = set(re.findall(r'vol\.Required\("type"\): "(vigie/[a-z/_]+)"', (COMPONENT / "websocket.py").read_text(encoding="utf-8")))
    assert asked == {
        "vigie/card/data", "vigie/card/entries", "vigie/card/spots", "vigie/card/mountain", "vigie/card/beach",
        "vigie/card/map", "vigie/card/places", "vigie/card/favorites", "vigie/card/favorites/set", "vigie/card/favorites/subscribe",
        "vigie/card/towns", "vigie/card/towns_now", "vigie/card/town_places", "vigie/card/wind_field", "vigie/card/tide_field", "vigie/card/tide_ports", "vigie/card/wind", "vigie/card/radar", "vigie/card/basemap",
        "vigie/card/place", "vigie/card/ski_areas", "vigie/card/saved_places", "vigie/card/saved_places/set", "vigie/card/saved_places/subscribe", "vigie/card/data_at",
        "vigie/card/stations/set", "vigie/card/stations/subscribe",
    } and asked <= registered


def test_the_card_defines_its_elements_once() -> None:
    for tag in ("vigie-card", "vigie-card-editor"):
        assert f"const {'EDITOR_TAG' if tag.endswith('editor') else 'TAG'} = '{tag}';" in SOURCE
    assert "if (!customElements.get(TAG)) customElements.define(TAG, VigieCard);" in SOURCE  # also added as a resource by hand: no error
    assert "window.customCards" in SOURCE  # listed in the card picker


def test_the_card_has_both_languages_for_every_word() -> None:
    def keys(block: str) -> set[str]:
        # a key starts a line or follows the end of the previous value (a quote or a bracket, then ", ")
        return set(re.findall(r"(?:^\s+|['\]], )([a-z_0-9]+): ", block, re.MULTILINE))

    fr = SOURCE.split("  fr: {", 1)[1].split("\n  en: {", 1)[0]
    en = SOURCE.split("\n  en: {", 1)[1].split("\n};", 1)[0]
    assert keys(fr) == keys(en)


def test_the_card_is_latin_1_so_a_browser_keeps_it_on_one_byte_a_character() -> None:
    """One character past Latin-1 anywhere in the file (a typographic apostrophe, a dash, an arrow, even in a comment) and the
    browser keeps the whole of its source on two bytes a character: 1.36 MB in place of 0.68 MB in every tab that shows the card
    (memory dump of Chromium, 2026-12-13). Such a character is written as its escape, `\\u2019` in a string, the same on screen."""
    wide = sorted({ch for ch in SOURCE if ord(ch) > 0xFF})
    assert not wide, "write these as \\uXXXX escapes: " + ", ".join(f"{ch} \\u{ord(ch):04X}" for ch in wide)


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed here (it is in CI)")
def test_the_card_is_valid_javascript(tmp_path: Path) -> None:
    """Checked as the module Home Assistant loads: two functions of one name are an error there, not in a plain script, and Node
    reads a `.js` file without an import as a plain script."""

    def checked(name: str, source: bytes) -> subprocess.CompletedProcess[str]:
        (tmp_path / name).write_bytes(source)
        return subprocess.run(["node", "--check", str(tmp_path / name)], capture_output=True, text=True, check=False)

    result = checked("card.mjs", CARD_FILE.read_bytes())
    assert result.returncode == 0, result.stderr
    # The check sees the case it is there for.
    twice = b"function a() {}\nfunction a() {}\n"
    assert checked("twice.mjs", twice).returncode != 0 and checked("twice.js", twice).returncode == 0


def test_the_copy_leaves_out_the_lines_of_comments_only() -> None:
    source, copy = CARD_FILE.read_bytes(), _without_comments(CARD_FILE.read_bytes())
    lines, kept = source.split(b"\n"), copy.split(b"\n")
    assert len(kept) == len(lines)  # an error keeps its line number
    assert kept[0] == lines[0] and lines[0].startswith(b"// The Vigie card")
    gone = [line for line, now in zip(lines, kept, strict=True) if line != now]
    assert gone and all(line.lstrip().startswith(b"//") for line in gone)
    assert not any(b"*/" in line for line in gone)  # the end of a block comment would take the code after it with it
    assert len(gzip.compress(copy, 9)) < 0.85 * len(gzip.compress(source, 9))
    assert _without_comments(b"// top\n// of it\nlet a = 1; // kept\n  // gone\r\nlet u = 'http://a';\n") == (
        b"// top\n// of it\nlet a = 1; // kept\n\nlet u = 'http://a';\n"
    )
    assert _without_comments(b"// all\n// comments") == b"// all\n// comments"


def broken_where_not_a_comment(source: bytes) -> bytes:
    """Each line of comment with a backtick and two names after it: nothing more in a comment, the end of the literal and a
    syntax error in a template literal."""
    return b"\n".join(b"//` x x" if line.lstrip().startswith(b"//") else line for line in source.split(b"\n"))


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed here (it is in CI)")
def test_no_line_left_out_is_inside_a_template_literal(tmp_path: Path) -> None:
    """`_without_comments` reads lines, not JavaScript: a line of a template literal starting with `//` would be lost."""

    def checked(name: str, source: bytes) -> int:
        (tmp_path / name).write_bytes(source)
        return subprocess.run(["node", "--check", str(tmp_path / name)], capture_output=True, check=False).returncode

    assert checked("copy.js", _without_comments(CARD_FILE.read_bytes())) == 0
    assert checked("card.js", broken_where_not_a_comment(CARD_FILE.read_bytes())) == 0
    # The check sees the case it is there for.
    assert checked("bad.js", broken_where_not_a_comment(b"const a = `one\n// two\n`;\n")) != 0


@pytest.mark.parametrize(("name", "size"), [("icon.png", 256), ("icon@2x.png", 512)])
def test_the_brand_images(name: str, size: int) -> None:
    """The images Home Assistant shows for a custom integration (its `brands` integration reads `brand/`)."""
    data = (COMPONENT / "brand" / name).read_bytes()
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    assert struct.unpack(">II", data[16:24]) == (size, size)


# --------------------------------------------------------------------------------------------- a dashboard resource (ADR 0044)
COPY = _without_comments(CARD_FILE.read_bytes())
DIGEST = hashlib.sha256(COPY).hexdigest()[:12]


@pytest.fixture
def www(hass: HomeAssistant, tmp_path: Path) -> Path:
    """The www folder of a configuration of the test's own."""
    hass.config.config_dir = str(tmp_path)
    (tmp_path / "www").mkdir()
    return tmp_path / "www"


async def dashboards(hass: HomeAssistant, www: Path, config: dict[str, Any] | None = None, served: bool = True) -> None:
    """The dashboards set up, then a frontend serving the www folder as /local (or not); its HTTP server is a mock, set after
    the dashboards since their setup starts the real one."""
    assert await async_setup_component(hass, "lovelace", config or {})
    hass.config.components.add("frontend")
    hass.http = MagicMock(async_register_static_paths=AsyncMock())
    hass.http.app.router.resources.return_value = [web.StaticResource("/local", str(www))] if served else []


async def ours(hass: HomeAssistant) -> list[tuple[str, str]]:
    """The card's resources: (url, type)."""
    resources = hass.data[LOVELACE_DATA].resources
    await resources.async_get_info()
    return [(item["url"], item["type"]) for item in resources.async_items() if item["url"].startswith("/local/vigie/")]


async def test_listed_as_a_resource_where_local_is_served(hass: HomeAssistant, www: Path) -> None:
    await dashboards(hass, www)
    with patch("homeassistant.components.frontend.add_extra_js_url") as add:
        assert await async_register_card(hass) is True
    add.assert_not_called()  # loaded once, by the resource
    assert (www / "vigie" / "vigie-card.js").read_bytes() == COPY
    assert gzip.decompress((www / "vigie" / "vigie-card.js.gz").read_bytes()) == COPY  # served to browsers that accept gzip
    assert await ours(hass) == [(f"{LOCAL_URL}?v={DIGEST}", "module")]
    config, *_ = hass.http.async_register_static_paths.call_args.args[0]
    assert config.url_path == CARD_URL  # still served at the integration's path, for a resource added there by hand
    # MapLibre beside the copy, each file with its compressed copy, and its licence (ADR 0048).
    for name in MAPLIBRE_NAMES:
        source = (MAPLIBRE_FOLDER / name).read_bytes()
        assert (www / "vigie" / "maplibre" / name).read_bytes() == source
        assert gzip.decompress((www / "vigie" / "maplibre" / f"{name}.gz").read_bytes()) == source
    assert (www / "vigie" / "maplibre" / "LICENSE.txt").read_bytes() == (MAPLIBRE_FOLDER / "LICENSE.txt").read_bytes()
    # Unchanged at the next start: not compressed nor written again.
    # the other languages are read by the card beside it, each with its compressed copy
    languages = sorted(path.name for path in LANG_FOLDER.glob("*.js"))
    assert languages and sorted(path.name for path in (www / "vigie" / "lang").iterdir()) == sorted([*languages, *(f"{name}.gz" for name in languages)])
    for name in languages:
        assert gzip.decompress((www / "vigie" / "lang" / f"{name}.gz").read_bytes()) == (LANG_FOLDER / name).read_bytes()
    # The landscapes, with their licence and their credits; the scripts have a compressed copy, the lands are compressed already.
    drawn = www / "vigie" / "landscapes"
    kept = {path.name for path in LANDSCAPES_FOLDER.iterdir() if path.name != "source.json"}
    assert {"beach.mjs", "mountain.mjs", "la-clusaz.bin", "sand.bin", "LICENSE.txt", "README.md", "NOTICE-data.md"} <= kept
    assert {path.name for path in drawn.iterdir()} == kept | {f"{name}.gz" for name in kept if name.endswith(".mjs")}
    assert all((drawn / name).read_bytes() == (LANDSCAPES_FOLDER / name).read_bytes() for name in kept)
    assert gzip.decompress((drawn / "beach.mjs.gz").read_bytes()) == (LANDSCAPES_FOLDER / "beach.mjs").read_bytes()
    (drawn / "a-place-no-more.bin").write_bytes(b"old")
    packed = www / "vigie" / "maplibre" / "maplibre-gl.mjs.gz"
    before = packed.stat().st_mtime_ns
    with patch("homeassistant.components.frontend.add_extra_js_url"):
        assert await async_register_card(hass) is True
    assert packed.stat().st_mtime_ns == before
    assert not (drawn / "a-place-no-more.bin").exists()  # one an older version had
    # A compressed copy gone (or a file changed by hand) is written again.
    packed.unlink()
    (www / "vigie" / "maplibre" / "maplibre-gl.css").write_text("changed", encoding="utf-8")
    with patch("homeassistant.components.frontend.add_extra_js_url"):
        assert await async_register_card(hass) is True
    assert packed.is_file() and (www / "vigie" / "maplibre" / "maplibre-gl.css").read_bytes() == (MAPLIBRE_FOLDER / "maplibre-gl.css").read_bytes()


async def test_a_new_card_replaces_the_old_url_and_a_double_goes(hass: HomeAssistant, www: Path) -> None:
    await dashboards(hass, www)
    resources = hass.data[LOVELACE_DATA].resources
    await resources.async_get_info()
    await resources.async_create_item({"res_type": "module", "url": f"{LOCAL_URL}?v=old"})
    await resources.async_create_item({"res_type": "js", "url": LOCAL_URL})
    await resources.async_create_item({"res_type": "module", "url": "/local/community/other-card.js"})
    (www / "vigie").mkdir()
    (www / "vigie" / "vigie-card.js").write_text("an old card", encoding="utf-8")
    with patch("homeassistant.components.frontend.add_extra_js_url"):
        assert await async_register_card(hass) is True
    assert await ours(hass) == [(f"{LOCAL_URL}?v={DIGEST}", "module")]
    assert "/local/community/other-card.js" in [item["url"] for item in resources.async_items()]  # someone else's: kept
    copy = www / "vigie" / "vigie-card.js"
    assert copy.read_bytes() == COPY
    before = copy.stat().st_mtime_ns
    with patch("homeassistant.components.frontend.add_extra_js_url"):
        assert await async_register_card(hass) is True
    assert copy.stat().st_mtime_ns == before and len(await ours(hass)) == 1  # an unchanged card is not written again


async def test_resources_in_yaml_keep_the_old_way(hass: HomeAssistant, www: Path) -> None:
    await dashboards(hass, www, {"lovelace": {"resource_mode": "yaml"}})
    with patch("homeassistant.components.frontend.add_extra_js_url") as add:
        assert await async_register_card(hass) is True
    add.assert_called_once()
    assert not (www / "vigie").exists()


async def test_no_local_folder_keeps_the_old_way(hass: HomeAssistant, www: Path) -> None:
    """A www folder made after the frontend started is served only from the next start: a resource there would answer 404."""
    await dashboards(hass, www, served=False)
    with patch("homeassistant.components.frontend.add_extra_js_url") as add:
        assert await async_register_card(hass) is True
    add.assert_called_once()
    assert not (www / "vigie").exists() and await ours(hass) == []


async def test_a_copy_that_fails_keeps_the_old_way(hass: HomeAssistant, www: Path) -> None:
    (www / "vigie").write_text("a file where the folder goes", encoding="utf-8")
    await dashboards(hass, www)
    with patch("homeassistant.components.frontend.add_extra_js_url") as add:
        assert await async_register_card(hass) is True
    add.assert_called_once()
    assert await ours(hass) == []


async def test_the_last_entry_removed_takes_the_card_and_an_entry_added_again_brings_it_back(hass: HomeAssistant, www: Path) -> None:
    await dashboards(hass, www)
    with patch("homeassistant.components.frontend.add_extra_js_url"):
        await async_register_card(hass)
    first, second = MockConfigEntry(domain=DOMAIN, entry_id="first"), MockConfigEntry(domain=DOMAIN, entry_id="second")
    first.add_to_hass(hass)
    second.add_to_hass(hass)
    await async_remove_entry(hass, first)  # another entry is left: the card stays
    assert len(await ours(hass)) == 1 and (www / "vigie" / "vigie-card.js").is_file()
    await hass.config_entries.async_remove(first.entry_id)
    await async_remove_entry(hass, second)
    assert await ours(hass) == [] and not (www / "vigie").exists()
    await async_card_back(hass)  # what the setup of an entry added again does
    assert len(await ours(hass)) == 1 and (www / "vigie" / "vigie-card.js").is_file()
    (www / "vigie" / "notes.txt").write_text("someone else's", encoding="utf-8")
    await async_remove_card(hass)
    assert (www / "vigie" / "notes.txt").is_file() and not (www / "vigie" / "vigie-card.js").exists()


# ------------------------------------------------------------------------------------------------- the last answer, in the card
@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed here (it is in CI)")
def test_the_card_draws_its_last_answer_at_once(tmp_path: Path) -> None:
    """The card keeps the last answer of its request, draws it at once while it asks again, never past half an hour, and a
    request that fails shows its error (cases in `card_harness.mjs`)."""
    answer: dict[str, Any] = {
        "entry_id": "e1", "title": "Vigie Biarritz", "language": "fr", "read_utc": "2026-11-22T13:10:00Z",
        "point": recorded(POINT), "tides": recorded(TIDES), "normals": recorded(NORMALS), "station_wind": None,
        "warnings": {"max_level": "green", "server_utc": "2026-11-22T13:10:00Z", "note": None, "attribution": "Vigie", "vigilances": []},
        "earthquakes": None, "spot": None, "activities": None,
    }  # fmt: skip
    (tmp_path / "answer.json").write_text(json.dumps(answer), encoding="utf-8")
    harness = Path(__file__).with_name("card_harness.mjs")
    run = subprocess.run(["node", str(harness), str(CARD_FILE), str(tmp_path / "answer.json")], capture_output=True, text=True, check=False)
    assert run.returncode == 0, run.stderr
    out = json.loads(run.stdout.strip().splitlines()[-1])

    def loading(html: str) -> bool:
        return "Chargement" in html or "Loading" in html

    assert loading(out["first_before"]) and out["asked"] == 1
    assert len(out["first_after"]) > 1000 and not loading(out["first_after"])
    assert len(out["second_before"]) > 1000 and not loading(out["second_before"])  # drawn before it has Home Assistant
    assert 0 <= out["stored_age_ms"] < 60_000
    assert loading(out["other_spot_before"])
    assert "est décochée" in out["failed_after"]
    assert "réessaie tout seul" in out["reasons"]["entry_waiting"] and "a été supprimé" in out["reasons"]["entry_gone"]
    assert "désactivée ou en erreur" in out["reasons"]["entry_off"]
    assert loading(out["old_before"])
    # The answers that come back together (the data, its Place page): drawn once, at the next frame; before it, the card shows
    # the one drawing it made when it got Home Assistant, which says it is loading.
    assert out["together_draws_before_frame"] == 1 and loading(out["together_before_frame"])
    assert out["together_draws"] == 2 and len(out["together_after_frame"]) > 1000 and not loading(out["together_after_frame"])
    # The spots and the places of the Map page asked ahead from the home page: no drawing for them, but one when the integration
    # turns out to have no map.
    assert out["ahead_page"] == "home" and out["ahead_draws"] == 0 and out["ahead_draws_no_map"] == 1


def test_maplibre_ships_a_compressed_copy_of_each_file() -> None:
    """Beside each file, for the integration's own path (`/vigie/maplibre`), where aiohttp sends the `.gz` to a browser that accepts it."""
    for name in MAPLIBRE_NAMES:
        packed = MAPLIBRE_FOLDER / f"{name}.gz"
        assert packed.is_file(), f"{packed.name}: write it with gzip level 9, mtime 0 (frontend/maplibre/README.md)"
        assert gzip.decompress(packed.read_bytes()) == (MAPLIBRE_FOLDER / name).read_bytes()
        assert packed.stat().st_size < (MAPLIBRE_FOLDER / name).stat().st_size / 3


@pytest.mark.usefixtures("socket_enabled")  # a real local server: the one thing here that opens a socket
async def test_maplibre_is_sent_compressed_and_kept_by_the_browser(aiohttp_client: Any) -> None:
    """Home Assistant's own static handler (what `async_register_static_paths` with `cache_headers=True` uses) on the folder."""
    from homeassistant.components.http.static import CachingStaticResource  # noqa: PLC0415

    app = web.Application()
    app.router.register_resource(CachingStaticResource(MAPLIBRE_URL, str(MAPLIBRE_FOLDER)))
    client = await aiohttp_client(app)
    for name in MAPLIBRE_NAMES:
        source = (MAPLIBRE_FOLDER / name).read_bytes()
        reply = await client.get(f"{MAPLIBRE_URL}/{name}", headers={"Accept-Encoding": "gzip"}, auto_decompress=False)
        body = await reply.read()
        assert reply.status == 200 and reply.headers["Content-Encoding"] == "gzip", name
        assert body == (MAPLIBRE_FOLDER / f"{name}.gz").read_bytes() and gzip.decompress(body) == source
        assert reply.headers["Cache-Control"] == "public, max-age=2678400"  # 31 days, as before
        plain = await client.get(f"{MAPLIBRE_URL}/{name}", headers={"Accept-Encoding": "identity"}, auto_decompress=False)
        assert plain.status == 200 and "Content-Encoding" not in plain.headers and await plain.read() == source
