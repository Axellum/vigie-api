"""``GET /v1/surf/spots/{id}/seabed``: the bundled profiles of a spot (ADR 0084), read from the real files, with no network."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.main import app
from app.services import seabed, surf

client = TestClient(app)


def _surveyed_id() -> str:
    ids = [s["id"] for s in surf.spot_file()["spots"] if s["id"] in seabed.seabed_file()["spots"]]
    assert ids, "no spot of the surf file has a profile"
    return ids[0]


def _unsurveyed_id() -> str:
    ids = [s["id"] for s in surf.spot_file()["spots"] if s["id"] not in seabed.seabed_file()["spots"]]
    assert ids, "every spot has a profile"
    return ids[0]


def test_a_surveyed_spot_gives_its_five_profiles_and_its_credit() -> None:
    spot_id = _surveyed_id()
    answer = client.get(f"/v1/surf/spots/{spot_id}/seabed")
    assert answer.status_code == 200
    body = answer.json()
    assert body["status"] == "ok" and body["spot_id"] == spot_id
    assert len(body["profiles"]) == 5 and all(len(p) == 121 for p in body["profiles"])
    assert body["profile"]["from_m"] == -100 and body["profile"]["to_m"] == 500 and body["profile"]["step_m"] == 5
    assert body["not_for_navigation"] is True
    assert "IGN69" in body["vertical_reference"] and "2020" in body["survey"]
    assert "Shom" in body["attribution"] and body["licence"].startswith("Licence Ouverte")
    assert "max-age" in answer.headers["cache-control"]


def test_what_the_survey_has_not_is_null_and_never_filled_in() -> None:
    body = client.get(f"/v1/surf/spots/{_surveyed_id()}/seabed").json()
    values = [v for profile in body["profiles"] for v in profile]
    assert all(v is None or isinstance(v, int) for v in values)
    assert body["derived"]["missing_values"] == sum(v is None for v in values)


def test_a_spot_outside_the_survey_says_so_and_carries_nothing() -> None:
    body = client.get(f"/v1/surf/spots/{_unsurveyed_id()}/seabed").json()
    assert body["status"] == "not_surveyed"
    assert body["profiles"] is None and body["derived"] is None and body["profile"] is None
    assert body["attribution"] is None and body["survey"] is None


def test_an_unknown_spot_is_a_404() -> None:
    assert client.get("/v1/surf/spots/nowhere-at-all/seabed").status_code == 404


def test_every_spot_of_the_file_is_a_spot_of_the_list() -> None:
    ids = {s["id"] for s in surf.spot_file()["spots"]}
    assert set(seabed.seabed_file()["spots"]) <= ids
