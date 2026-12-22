"""The bounds of ``WS /v1/stream`` (``app/stream_limits.py``): connections open at once, messages a client sends, their length."""

from __future__ import annotations

import re
from typing import Any

import pytest
from starlette.testclient import WebSocketDenialResponse
from starlette.websockets import WebSocketDisconnect

from app.main import ws_hub
from app.metrics import WS_REFUSED_TOTAL
from app.stream_limits import (
    CLOSE_POLICY,
    CLOSE_TOO_BIG,
    CLOSE_TRY_LATER,
    DEFAULT_STREAM_MAX_CONNECTIONS,
    REFUSED_CONNECTIONS,
    REFUSED_MESSAGES,
    REFUSED_SIZE,
    STREAM_MESSAGE_BURST,
    STREAM_MESSAGE_MAX_CHARS,
    STREAM_RETRY_AFTER_S,
    MessageAllowance,
    stream_max_connections,
)
from tests.conftest import World
from tests.helpers import SimClock
from tests.test_no_access_log import image_command


def refused(reason: str) -> float:
    return WS_REFUSED_TOTAL.labels(reason=reason)._value.get()


def started(socket: Any) -> None:
    assert socket.receive_json()["event"] == "initial_snapshot"


def test_a_connection_past_the_bound_is_refused_and_the_others_stay(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ws_hub, "max_connections", 2)
    before = refused(REFUSED_CONNECTIONS)
    with world.client.websocket_connect("/v1/stream") as one, world.client.websocket_connect("/v1/stream") as two:
        started(one)
        started(two)
        with pytest.raises(WebSocketDenialResponse) as denied, world.client.websocket_connect("/v1/stream"):
            pass
        assert denied.value.status_code == 503
        assert denied.value.headers["retry-after"] == str(STREAM_RETRY_AFTER_S)
        assert len(ws_hub.active_connections) == 2
        for socket in (one, two):
            socket.send_text("ping")
            assert socket.receive_json()["event"] == "pong"
    assert refused(REFUSED_CONNECTIONS) == before + 1


def test_a_place_is_free_again_once_a_connection_closed(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ws_hub, "max_connections", 1)
    for _ in range(3):
        with world.client.websocket_connect("/v1/stream") as socket:
            started(socket)
    assert ws_hub.active_connections == [] and ws_hub._opening == 0


async def test_the_connections_being_opened_hold_their_place(monkeypatch: pytest.MonkeyPatch) -> None:
    """Two handshakes at once: the second is refused although the first is not yet among the open ones."""
    from app.main import WebSocketHub

    hub = WebSocketHub(max_connections=1)

    class Socket:
        scope: dict[str, Any] = {"extensions": {}}
        closed: int | None = None
        met: bool | None = None

        async def accept(self) -> None:
            self.met = await hub.connect(other)  # type: ignore[arg-type]

        async def close(self, code: int) -> None:
            self.closed = code

    first, other = Socket(), Socket()
    assert await hub.connect(first) is True  # type: ignore[arg-type]
    assert first.met is False and other.closed == CLOSE_TRY_LATER
    assert hub.active_connections == [first]


async def test_a_handshake_that_fails_gives_its_place_back() -> None:
    from app.main import WebSocketHub

    hub = WebSocketHub(max_connections=1)

    class Gone:
        async def accept(self) -> None:
            raise RuntimeError("the client left")

    with pytest.raises(RuntimeError):
        await hub.connect(Gone())  # type: ignore[arg-type]
    assert hub._opening == 0 and hub.active_connections == []


def test_a_client_that_sends_too_many_messages_is_closed(sim_clock: SimClock, world: World) -> None:
    """The clock stands still: on a slow machine a second would pass, and give a message back."""
    before = refused(REFUSED_MESSAGES)
    with world.client.websocket_connect("/v1/stream") as socket:
        started(socket)
        for _ in range(STREAM_MESSAGE_BURST + 1):
            socket.send_text("ping")
        for _ in range(STREAM_MESSAGE_BURST):
            assert socket.receive_json()["event"] == "pong"
        with pytest.raises(WebSocketDisconnect) as closed:
            socket.receive_json()
        assert closed.value.code == CLOSE_POLICY
    assert refused(REFUSED_MESSAGES) == before + 1
    assert ws_hub.active_connections == []


def test_a_message_too_long_closes_and_its_places_are_forgotten(world: World) -> None:
    before = refused(REFUSED_SIZE)
    with world.client.websocket_connect("/v1/stream") as socket:
        started(socket)
        socket.send_text("x" * STREAM_MESSAGE_MAX_CHARS)  # the longest allowed: ignored, as any other text
        socket.send_text("ping")
        assert socket.receive_json()["event"] == "pong"
        socket.send_text("x" * (STREAM_MESSAGE_MAX_CHARS + 1))
        with pytest.raises(WebSocketDisconnect) as closed:
            socket.receive_json()
        assert closed.value.code == CLOSE_TOO_BIG
    assert refused(REFUSED_SIZE) == before + 1
    assert ws_hub.active_connections == [] and ws_hub.following == {}


def test_a_message_the_server_refused_by_itself_is_counted(world: World) -> None:
    """With the command of the image, uvicorn closes the connection (1009) before the application reads the message."""
    before = refused(REFUSED_SIZE)
    with world.client.websocket_connect("/v1/stream") as socket:
        started(socket)
        socket.close(code=CLOSE_TOO_BIG)
    assert refused(REFUSED_SIZE) == before + 1
    with world.client.websocket_connect("/v1/stream") as socket:
        started(socket)
    assert refused(REFUSED_SIZE) == before + 1  # an ordinary end counts nothing


def test_the_allowance_comes_back_one_message_a_second(sim_clock: SimClock) -> None:
    allowance = MessageAllowance(burst=3, per_s=1.0)
    assert [allowance.take() for _ in range(4)] == [True, True, True, False]
    sim_clock.advance(1.0)
    assert [allowance.take() for _ in range(2)] == [True, False]
    sim_clock.advance(3600.0)  # never more than the burst
    assert [allowance.take() for _ in range(4)] == [True, True, True, False]


@pytest.mark.parametrize(("raw", "expected"), [("", None), ("40", 40), (" 7 ", 7), ("0", None), ("-3", None), ("many", None)])
def test_the_bound_is_a_setting(raw: str, expected: int | None) -> None:
    assert stream_max_connections({"VIGIE_STREAM_MAX_CONNECTIONS": raw}) == (expected or DEFAULT_STREAM_MAX_CONNECTIONS)
    assert stream_max_connections({}) == DEFAULT_STREAM_MAX_CONNECTIONS


def test_the_image_bounds_a_message_and_its_stop() -> None:
    command = image_command()
    assert command[command.index("--ws-max-size") + 1] == str(STREAM_MESSAGE_MAX_CHARS)
    grace = int(command[command.index("--timeout-graceful-shutdown") + 1])
    assert 0 < grace < 10  # podman and docker kill the process 10 s after they asked it to stop
    assert re.fullmatch(r"\d+", command[command.index("--port") + 1])
