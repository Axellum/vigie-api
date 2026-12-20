"""The times of ``GET /v1/cap/alerts`` are written as CAP 1.2 asks: UTC as ``-00:00``, whole seconds.

OASIS CAP 1.2 (§3.2.1 for ``sent``, §3.2.2 for ``effective``, ``onset`` and ``expires``, §3.3.2): "Alphabetic timezone designators such
as "Z" MUST NOT be used. The timezone for UTC MUST be represented as "-00:00"." The feed wrote ``+00:00``, which the pattern of the
schema accepts and the text does not. Only the sign changes: the same instant, the same seconds. ``generated_at`` is the time of the
JSON envelope of this API, not a CAP element: it is written as before.
"""

from __future__ import annotations

import re
from datetime import datetime
from unittest.mock import AsyncMock

import pytest

from app.main import aggregator
from tests import samples
from tests.conftest import World
from tests.test_stale_hazards_on_every_route import VOLCANO_AGE_S, volcano_stale_and_kp_stale

CAP_UTC = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d-00:00")  # §3.3.2: YYYY-MM-DDThh:mm:ss, UTC as -00:00, no fraction


def test_sent_and_effective_are_utc_as_minus_zero(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(aggregator.usgs, "fetch", AsyncMock(return_value=[samples.earthquake(timestamp=1792334500)]))
    body = world.client.get("/v1/cap/alerts").json()
    (alert,) = body["alerts"]
    sent, effective = alert["sent"], alert["info"][0]["effective"]
    assert CAP_UTC.fullmatch(sent) and CAP_UTC.fullmatch(effective)
    assert effective == "2026-10-18T14:41:40-00:00"  # the time of the earthquake, 1792334500
    # The same instant as before, only the sign of the zone changed; the envelope keeps its own form.
    assert body["generated_at"].endswith("+00:00") and sent == body["generated_at"].replace("+00:00", "-00:00")
    assert datetime.fromisoformat(sent) == datetime.fromisoformat(body["generated_at"])


def test_the_message_of_a_stale_source_is_dated_the_same_way(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    volcano_stale_and_kp_stale(monkeypatch)
    body = world.client.get("/v1/cap/alerts").json()
    (alert,) = [a for a in body["alerts"] if a["identifier"] == "usgs_volcano_311120"]
    assert CAP_UTC.fullmatch(alert["sent"]) and CAP_UTC.fullmatch(alert["info"][0]["effective"])
    age = datetime.fromisoformat(body["generated_at"]).timestamp() - datetime.fromisoformat(alert["sent"]).timestamp()
    assert abs(age - VOLCANO_AGE_S) <= 2
    assert f"read at {alert['sent']}" in alert["note"]
