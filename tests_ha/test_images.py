"""The images the integration relays to the card (the forecast wind of the Map page, the tiles of its rain radar), read whole.

Over a network an image comes in pieces. ``StreamReader.read(n)`` gives only the pieces already there, not ``n`` bytes: on a
real Home Assistant the client kept 3,818 bytes of an image of 188 kB, which the browser could not decode. A small server sends
here an image in pieces of 4 kB, a pause between them, as a network does."""

from __future__ import annotations

import asyncio

import aiohttp
import pytest
from aiohttp import web
from aiohttp.test_utils import TestServer

from custom_components.vigie import api
from custom_components.vigie.api import PNG_SIGNATURE, VigieClient, VigieResponseError

IMAGE = PNG_SIGNATURE + bytes(range(256)) * 800  # about 200 kB, the size of an image of the forecast wind
PIECE = 4096


async def send_in_pieces(request: web.Request) -> web.StreamResponse:
    response = web.StreamResponse(headers={"Content-Type": "image/png"})
    response.content_length = len(IMAGE)
    await response.prepare(request)
    for start in range(0, len(IMAGE), PIECE):
        await response.write(IMAGE[start : start + PIECE])
        await asyncio.sleep(0.002)
    await response.write_eof()
    return response


async def read(ask: str) -> bytes:
    app = web.Application()
    app.router.add_get("/v1/wind/field/{level}/{stamp}.png", send_in_pieces)
    app.router.add_get("/v1/radar/{area}/tiles/{epoch}/{z}/{x}/{y}.png", send_in_pieces)
    async with TestServer(app, host="127.0.0.1") as server, aiohttp.ClientSession() as session:
        client = VigieClient(session, str(server.make_url("")))
        if ask == "wind":
            return await client.wind_field_image("france", "2026112818-2026112812")
        return await client.radar_tile("france", 1795884600, 6, 31, 21)


@pytest.mark.parametrize("ask", ["wind", "radar"])
async def test_an_image_sent_in_pieces_is_read_whole(ask: str) -> None:
    assert await read(ask) == IMAGE


async def test_an_image_too_large_is_still_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(api, "IMAGE_MAX_BYTES", 50_000)
    with pytest.raises(VigieResponseError, match="not a PNG image"):
        await read("wind")
