"""The images the integration relays to the card (the forecast wind of the Map page, the tiles of its rain radar), read whole.

Over a network an image comes in pieces. ``StreamReader.read(n)`` gives only the pieces already there, not ``n`` bytes: on a
real Home Assistant the client kept 3,818 bytes of an image of 188 kB, which the browser could not decode. Here the body of
the answer is aiohttp's own ``StreamReader``, fed in pieces of 4 kB with a turn of the loop between them, as a network does
(no socket: the tests of Home Assistant refuse them)."""

from __future__ import annotations

import asyncio
from typing import Any
from unittest.mock import Mock

import aiohttp
import pytest

from custom_components.vigie import api
from custom_components.vigie.api import PNG_SIGNATURE, VigieClient, VigieResponseError

IMAGE = PNG_SIGNATURE + bytes(range(256)) * 800  # about 200 kB, the size of an image of the forecast wind
PIECE = 4096


class Answer:
    status = 200
    headers = {"Content-Type": "image/png"}

    def __init__(self, content: aiohttp.StreamReader) -> None:
        self.content = content

    def raise_for_status(self) -> None:
        return None

    async def __aenter__(self) -> Answer:
        return self

    async def __aexit__(self, *exc: object) -> None:
        return None


class Network:
    """A session whose answers arrive in pieces."""

    def __init__(self) -> None:
        self.asked: list[str] = []
        self.sending: list[asyncio.Task[None]] = []

    def get(self, url: str, **_: Any) -> Answer:
        self.asked.append(url)
        body = aiohttp.StreamReader(Mock(_reading_paused=False), 2**16, loop=asyncio.get_running_loop())

        async def send() -> None:
            for start in range(0, len(IMAGE), PIECE):
                body.feed_data(IMAGE[start : start + PIECE])
                await asyncio.sleep(0)
            body.feed_eof()

        self.sending.append(asyncio.ensure_future(send()))
        return Answer(body)


async def read(ask: str) -> bytes:
    network = Network()
    client = VigieClient(network, "https://vigie.example")  # type: ignore[arg-type]
    try:
        if ask == "wind":
            return await client.wind_field_image("france", "2026112818-2026112812")
        return await client.radar_tile("france", 1795884600, 6, 31, 21)
    finally:
        await asyncio.gather(*network.sending)


@pytest.mark.parametrize("ask", ["wind", "radar"])
async def test_an_image_sent_in_pieces_is_read_whole(ask: str) -> None:
    assert await read(ask) == IMAGE


async def test_an_image_too_large_is_still_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(api, "IMAGE_MAX_BYTES", 50_000)
    with pytest.raises(VigieResponseError, match="not a PNG image"):
        await read("wind")
