"""The national services read before MeteoAlarm in Norway, Finland, Ireland and Croatia (ADR 0066).

Each country is answered by its own issuer, read through the WMO registry route; MeteoAlarm's copy of the same warnings is not asked,
and stands in only when every national service of the country fails. The feeds and documents are the ones recorded on 2026-11-30
(``tests/fixtures/swic/README.md``). Nothing reaches the network.
"""

from __future__ import annotations

from app.collectors.swic_registry import REGISTRY_URL, bundled_registry
from app.collectors.swic_terms import OWN_FEEDS, credit_of, with_own_feed
from tests import swic_samples as samples
from tests.helpers import SimClock
from tests.swic_samples import FixtureServer

RECORDED_ON_30_NOVEMBER = 1_796_031_600  # 2026-11-30T09:40:00Z
WMO_LINE = "WMO Severe Weather Information Centre"


def server_with(*names: str) -> FixtureServer:
    server = FixtureServer(*names)
    server.answers[REGISTRY_URL] = samples.registry_json()
    return server


def service_of(vigilance) -> str:  # type: ignore[no-untyped-def]
    """The registry service a warning came from (its id is ``swic:<service>:<identifier>:<n>``)."""
    return str(vigilance.id.split(":")[1])


def no_copy_was_asked(server: FixtureServer) -> None:
    """Neither MeteoAlarm's feed nor the WMO's copy of a national feed was asked: one issuer, one copy of each warning."""
    asked = [str(request.url) for request in server.requests if str(request.url) != REGISTRY_URL]
    assert not [url for url in asked if "feeds.meteoalarm.org" in url or "/v2/cap-alerts/" in url], asked


def test_a_service_whose_record_names_meteoalarms_copy_is_read_from_its_own_feed() -> None:
    registry = {source.source_id: source for source in bundled_registry()}
    for source_id, feeds in OWN_FEEDS.items():
        record = registry[source_id]
        assert record.meteoalarm and all("feeds.meteoalarm.org" in feed for feed in record.feeds)  # what the registry says
        read = with_own_feed(record)
        assert read.feeds == feeds and not read.meteoalarm
        assert WMO_LINE not in credit_of(read)  # the registry did not give the feed: its line is not on the warnings
    norway = registry["no-met-en"]
    assert with_own_feed(norway) is norway and WMO_LINE in credit_of(norway)  # Norway's record names its own feed already


async def test_finland_is_answered_by_the_fmi_with_its_polygons_and_three_languages(sim_clock: SimClock) -> None:
    sim_clock.advance(samples.at(RECORDED_ON_30_NOVEMBER))
    server = server_with("index_fi_fmi.xml")
    service = samples.service_serving_everything("verified", server)
    answer = await service.for_country("FI")
    assert [(c.source, c.source_id, c.status) for c in answer.coverage] == [("swic", "fi-fmi-xx", "ok")]
    assert answer.vigilances and all(service_of(v) == "fi-fmi-xx" for v in answer.vigilances)
    first = answer.vigilances[0]
    assert first.area.has_polygon
    assert {text.language for text in first.texts} == {"fi-FI", "sv-FI", "en-GB"}
    assert first.attribution.startswith("Source: Finnish Meteorological Institute (FMI)") and WMO_LINE not in first.attribution
    no_copy_was_asked(server)


async def test_croatia_reads_its_three_documents(sim_clock: SimClock) -> None:
    """Today's and tomorrow's warnings; the day after tomorrow's document holds only "green" infos with the certainty ``Unlikely``
    (no warning, as the issuer says), and its identifier is the one of tomorrow's document."""
    sim_clock.advance(samples.at(RECORDED_ON_30_NOVEMBER))
    server = server_with("index_hr_dhmz_today.xml", "index_hr_dhmz_tomorrow.xml", "index_hr_dhmz_day_after_tomorrow.xml")
    service = samples.service_serving_everything("verified", server)
    answer = await service.for_country("HR")
    assert [(c.source, c.source_id, c.status) for c in answer.coverage] == [("swic", "hr-meteo-hr", "ok")]
    ids = [v.id for v in answer.vigilances]
    assert len(ids) == len(set(ids))
    assert {v.identifier for v in answer.vigilances} == {"2.49.0.0.191.0.HR.261129123924.LDZM", "2.49.0.0.191.0.HR.261129124128.LDZM"}
    assert not [v for v in answer.vigilances if (v.event or "").startswith("Green")]
    croatian_and_english = [v for v in answer.vigilances if {t.language for t in v.texts} == {"hr", "en"}]
    assert croatian_and_english  # the two languages of one warning are one warning
    assert all(v.attribution.startswith("Source: DHMZ") and WMO_LINE not in v.attribution for v in answer.vigilances)
    assert all(not v.area.has_polygon for v in answer.vigilances)  # EMMA_ID and NUTS3 codes, no polygon
    no_copy_was_asked(server)


async def test_a_document_published_as_a_feed_is_asked_again_only_conditionally(sim_clock: SimClock) -> None:
    sim_clock.advance(samples.at(RECORDED_ON_30_NOVEMBER))
    server = server_with("index_hr_dhmz_today.xml", "index_hr_dhmz_tomorrow.xml", "index_hr_dhmz_day_after_tomorrow.xml")
    service = samples.service_serving_everything("verified", server)
    first = await service.for_country("HR")
    sim_clock.advance(301)
    again = await service.for_country("HR")
    assert len(server.not_modified) == 3  # the three addresses answered 304: nothing downloaded twice
    assert [v.id for v in again.vigilances] == [v.id for v in first.vigilances]


async def test_ireland_is_answered_by_met_eireann_with_its_five_statements(sim_clock: SimClock) -> None:
    sim_clock.advance(samples.at(RECORDED_ON_30_NOVEMBER))
    server = server_with("index_ie_met.xml")
    service = samples.service_serving_everything("verified", server)
    answer = await service.for_country("IE")
    assert [(c.source, c.source_id, c.status) for c in answer.coverage] == [("swic", "ie-met-en", "ok")]
    assert answer.vigilances
    for warning in answer.vigilances:
        assert warning.area.geocodes and not warning.area.has_polygon  # FIPS codes
        for statement in ("Copyright Met Éireann", "Source: met.ie", "Met Éireann does not accept any liability whatsoever"):
            assert statement in warning.attribution
    no_copy_was_asked(server)


async def test_norway_is_answered_by_met_norway_and_by_nve(sim_clock: SimClock) -> None:
    sim_clock.advance(samples.at(RECORDED_ON_30_NOVEMBER))
    server = server_with("index_no_met.xml", "index_no_nve.xml")
    service = samples.service_serving_everything("verified", server)
    answer = await service.for_country("NO")
    assert [(c.source_id, c.status) for c in answer.coverage] == [("no-met-en", "stale"), ("no-nve-xx", "ok")]
    # The recording has one of the two feeds of MET Norway: an answer that is not whole never says that nothing is in force.
    assert answer.coverage[0].fetched_age_s is None and "1 of the 2 feeds" in (answer.coverage[0].note or "")
    flood = [v for v in answer.vigilances if service_of(v) == "no-nve-xx"]
    assert flood and flood[0].area.has_polygon and flood[0].attribution.startswith("Source: NVE")
    assert "feeds.meteoalarm.org" not in {request.url.host for request in server.requests}


async def test_meteoalarm_stands_in_only_when_every_national_service_of_the_country_fails(sim_clock: SimClock) -> None:
    sim_clock.advance(samples.at(RECORDED_ON_30_NOVEMBER))
    server = server_with("index_no_met.xml", "index_no_nve.xml")
    server.answers[samples.index_url("index_no_nve.xml")] = 503
    service = samples.service_serving_everything("verified", server)
    answer = await service.for_country("NO")  # MET Norway answers, NVE does not: no MeteoAlarm
    assert [c.source for c in answer.coverage] == ["swic", "swic"]
    assert "feeds.meteoalarm.org" not in {request.url.host for request in server.requests}

    finland = server_with()
    finland.answers[samples.index_url("index_fi_fmi.xml")] = 503
    service = samples.service_serving_everything("verified", finland)
    answer = await service.for_country("FI")
    assert [(c.source, c.status) for c in answer.coverage][0] == ("swic", "unavailable")
    [fallback] = [c for c in answer.coverage if c.source == "meteoalarm"]
    assert "Used because the national service gave no answer" in (fallback.note or "")


def test_two_documents_at_fixed_addresses_that_share_an_identifier_are_both_kept() -> None:
    """Synthetic CAP documents (written here): the DHMZ's "tomorrow" and "day after tomorrow" share one identifier and hold two days;
    both are kept, each warning with an id of its own. The same document read twice from two feeds is still one."""
    from app.collectors.swic import SwicCollector
    from app.collectors.swic_cap import parse_alert

    def day(onset: str, expires: str) -> bytes:
        return samples.cap("same-id", sender="https://meteo.hr", infos=[samples.info(onset=onset, expires=expires)])

    tomorrow = parse_alert(day("2026-12-01T00:00:00+01:00", "2026-12-01T23:59:00+01:00"), "https://meteo.hr/upozorenja/cap_hr_tomorrow.xml")
    after = parse_alert(day("2026-12-02T00:00:00+01:00", "2026-12-02T23:59:00+01:00"), "https://meteo.hr/upozorenja/cap_hr_day_after_tomorrow.xml")
    source = with_own_feed({s.source_id: s for s in bundled_registry()}["hr-meteo-hr"])
    now = float(RECORDED_ON_30_NOVEMBER)
    fixed = frozenset({str(tomorrow.link), str(after.link)})
    warnings, _ = SwicCollector._warnings(source, [tomorrow, after], now, fixed)  # noqa: SLF001
    assert len(warnings) == 2 and len({w.id for w in warnings}) == 2
    assert {w.onset_utc for w in warnings} == {tomorrow.infos[0].onset_utc, after.infos[0].onset_utc}
    copies, _ = SwicCollector._warnings(source, [tomorrow, tomorrow], now)  # noqa: SLF001  (not at fixed addresses: one document)
    assert len(copies) == 1
