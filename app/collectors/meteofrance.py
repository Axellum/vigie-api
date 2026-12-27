"""Météo-France official weather warnings: ``DPVigilance/v1`` on ``portail-api.meteofrance.fr``.

Reads the current vigilance map (``/cartevigilance/encours``) and the accompanying bulletins
(``/textesvigilance/encours``), published under **Licence Ouverte 2.0 (Etalab)**
(https://www.data.gouv.fr/datasets/675bf4442d16a89b0a767b24).

Why two endpoints and what they hold:

- ``/cartevigilance/encours`` gives the vigilance colour (``1`` green, ``2`` yellow, ``3`` orange, ``4`` red) per department
  (``01`` to ``95``, ``2A``, ``2B``) and per coastal strip (``<dep>10``, e.g. ``6410`` for ``Pyrénées-Atlantiques``, where
  phenomenon ``9`` ``Vagues-submersion`` is published), for today (``J``) and tomorrow (``J1``), with the sub-daily time slots
  (``timelaps_items``) of each phenomenon. A phenomenon gives one warning per stretch of hours in one colour
  (``_stretches``).
- ``/textesvigilance/encours`` gives the follow-up bulletins written by Météo-France's forecasters (``text_bloc_items``), untouched.
  If the text endpoint fails while the map answers, the warnings are still served with their time slots.

Every metropolitan department is given its ``NUTS3`` geocode (from ``app/data/geocodes-nuts.geojson.gz``) alongside its
``INSEE_DEP`` code, so that ``PointLocator`` matches any GPS position in France offline and ``VigilanceService`` deduplicates
department-wide river-flood warnings (phenomenon ``4``, ``Crues``) when a finer Vigicrues river section covers the department
at the same or a higher level.

Requires ``VIGIE_METEOFRANCE_API_KEY`` (sent in the ``apikey`` header, never in a URL, and redacted in every error and log line).
Without it there is no collector and ``VigilanceService`` uses ``MeteoAlarm`` for France as before.
"""

from __future__ import annotations

import os
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, NamedTuple, Optional

import httpx

from app import clock
from app.attribution import credit_text
from app.collectors.base import METEO_FRANCE_PORTAL_CONNECTION, BaseCollector
from app.models.schemas import SeverityLevel
from app.models.vigilance import (
    Vigilance,
    VigilanceArea,
    VigilanceGeocode,
    VigilanceParameter,
    VigilancePhenomenon,
    VigilanceStatus,
    VigilanceText,
)

MAP_URL = "https://public-api.meteofrance.fr/public/DPVigilance/v1/cartevigilance/encours"
TEXTS_URL = "https://public-api.meteofrance.fr/public/DPVigilance/v1/textesvigilance/encours"
WEB_URL = "https://vigilance.meteofrance.fr/fr"
KEY_ENV = "VIGIE_METEOFRANCE_API_KEY"
TTL_SECONDS = 180
ISSUER = "Météo-France"
_KEY_SHAPE = re.compile(r"^[A-Za-z0-9._\-+/=]{16,}$")

# Météo-France colour id -> (French label as published, derived SeverityLevel). Colour 1 is green (no warning).
COLORS: dict[int, tuple[str, SeverityLevel]] = {
    2: ("Jaune", SeverityLevel.YELLOW),
    3: ("Orange", SeverityLevel.ORANGE),
    4: ("Rouge", SeverityLevel.RED),
}

# Météo-France phenomenon id -> (French label as published, derived VigilancePhenomenon).
PHENOMENA: dict[str, tuple[str, VigilancePhenomenon]] = {
    "1": ("Vent", VigilancePhenomenon.WIND),
    "2": ("Pluie-inondation", VigilancePhenomenon.RAIN),
    "3": ("Orages", VigilancePhenomenon.THUNDERSTORM),
    "4": ("Crues", VigilancePhenomenon.FLOOD),
    "5": ("Neige-verglas", VigilancePhenomenon.SNOW_ICE),
    "6": ("Canicule", VigilancePhenomenon.HEAT),
    "7": ("Grand-froid", VigilancePhenomenon.COLD),
    "8": ("Avalanches", VigilancePhenomenon.AVALANCHE),
    "9": ("Vagues-submersion", VigilancePhenomenon.COASTAL),
}

# INSEE department code -> (NUTS3 code in app/data/geocodes-nuts.geojson.gz, department name).
DEPARTMENTS: dict[str, tuple[str, str]] = {
    "01": ("FR711", "Ain"),
    "02": ("FR221", "Aisne"),
    "03": ("FR721", "Allier"),
    "04": ("FR821", "Alpes-de-Haute-Provence"),
    "05": ("FR822", "Hautes-Alpes"),
    "06": ("FR823", "Alpes-Maritimes"),
    "07": ("FR712", "Ardèche"),
    "08": ("FR211", "Ardennes"),
    "09": ("FR621", "Ariège"),
    "10": ("FR212", "Aube"),
    "11": ("FR811", "Aude"),
    "12": ("FR622", "Aveyron"),
    "13": ("FR824", "Bouches-du-Rhône"),
    "14": ("FR251", "Calvados"),
    "15": ("FR722", "Cantal"),
    "16": ("FR531", "Charente"),
    "17": ("FR532", "Charente-Maritime"),
    "18": ("FR241", "Cher"),
    "19": ("FR631", "Corrèze"),
    "21": ("FR261", "Côte-d'Or"),
    "22": ("FR521", "Côtes-d'Armor"),
    "23": ("FR632", "Creuse"),
    "24": ("FR611", "Dordogne"),
    "25": ("FR431", "Doubs"),
    "26": ("FR713", "Drôme"),
    "27": ("FR231", "Eure"),
    "28": ("FR242", "Eure-et-Loir"),
    "29": ("FR522", "Finistère"),
    "2A": ("FR831", "Corse-du-Sud"),
    "2B": ("FR832", "Haute-Corse"),
    "30": ("FR812", "Gard"),
    "31": ("FR623", "Haute-Garonne"),
    "32": ("FR624", "Gers"),
    "33": ("FR612", "Gironde"),
    "34": ("FR813", "Hérault"),
    "35": ("FR523", "Ille-et-Vilaine"),
    "36": ("FR243", "Indre"),
    "37": ("FR244", "Indre-et-Loire"),
    "38": ("FR714", "Isère"),
    "39": ("FR432", "Jura"),
    "40": ("FR613", "Landes"),
    "41": ("FR245", "Loir-et-Cher"),
    "42": ("FR715", "Loire"),
    "43": ("FR723", "Haute-Loire"),
    "44": ("FR511", "Loire-Atlantique"),
    "45": ("FR246", "Loiret"),
    "46": ("FR625", "Lot"),
    "47": ("FR614", "Lot-et-Garonne"),
    "48": ("FR814", "Lozère"),
    "49": ("FR512", "Maine-et-Loire"),
    "50": ("FR252", "Manche"),
    "51": ("FR213", "Marne"),
    "52": ("FR214", "Haute-Marne"),
    "53": ("FR513", "Mayenne"),
    "54": ("FR411", "Meurthe-et-Moselle"),
    "55": ("FR412", "Meuse"),
    "56": ("FR524", "Morbihan"),
    "57": ("FR413", "Moselle"),
    "58": ("FR262", "Nièvre"),
    "59": ("FR301", "Nord"),
    "60": ("FR222", "Oise"),
    "61": ("FR253", "Orne"),
    "62": ("FR302", "Pas-de-Calais"),
    "63": ("FR724", "Puy-de-Dôme"),
    "64": ("FR615", "Pyrénées-Atlantiques"),
    "65": ("FR626", "Hautes-Pyrénées"),
    "66": ("FR815", "Pyrénées-Orientales"),
    "67": ("FR421", "Bas-Rhin"),
    "68": ("FR422", "Haut-Rhin"),
    "69": ("FR716", "Rhône"),
    "70": ("FR433", "Haute-Saône"),
    "71": ("FR263", "Saône-et-Loire"),
    "72": ("FR514", "Sarthe"),
    "73": ("FR717", "Savoie"),
    "74": ("FR718", "Haute-Savoie"),
    "75": ("FR101", "Paris"),
    "76": ("FR232", "Seine-Maritime"),
    "77": ("FR102", "Seine-et-Marne"),
    "78": ("FR103", "Yvelines"),
    "79": ("FR533", "Deux-Sèvres"),
    "80": ("FR223", "Somme"),
    "81": ("FR627", "Tarn"),
    "82": ("FR628", "Tarn-et-Garonne"),
    "83": ("FR825", "Var"),
    "84": ("FR826", "Vaucluse"),
    "85": ("FR515", "Vendée"),
    "86": ("FR534", "Vienne"),
    "87": ("FR633", "Haute-Vienne"),
    "88": ("FR414", "Vosges"),
    "89": ("FR264", "Yonne"),
    "90": ("FR434", "Territoire de Belfort"),
    "91": ("FR104", "Essonne"),
    "92": ("FR105", "Hauts-de-Seine"),
    "93": ("FR106", "Seine-Saint-Denis"),
    "94": ("FR107", "Val-de-Marne"),
    "95": ("FR108", "Val-d'Oise"),
}


# The departments that also have a coastal strip of their own in the map (``<dep>10``), as read on 2026-12-27.
COASTAL_DEPARTMENTS = frozenset(
    ("06", "11", "13", "14", "17", "22", "29", "2A", "2B", "30", "33", "34", "35", "40", "44", "50", "56", "59", "62", "64", "66", "76", "80", "83", "85")
)


@dataclass(frozen=True)
class MeteoFranceVigilanceStatus:
    """The current warnings of Météo-France, and the publication timestamp of the bulletin."""

    updated_utc: Optional[int]
    vigilances: tuple[Vigilance, ...]
    # The areas the answer does not tell the colour of (absent, or a colour that cannot be read): never green. The NUTS3 codes of the
    # departments (metropolitan map), the ISO codes of the territories (overseas feeds).
    unread: tuple[str, ...] = ()
    # Overseas: when the map of each territory was published, by ISO code (the archive holds one map per territory).
    updates: dict[str, int] = field(default_factory=dict)


def meteofrance_key_from_env(env: Optional[Mapping[str, str]] = None) -> tuple[Optional[str], Optional[str]]:
    """``(key, problem)`` read from ``VIGIE_METEOFRANCE_API_KEY``. A key with whitespace or fewer than 16 characters is
    refused without being quoted."""
    raw = ((env if env is not None else os.environ).get(KEY_ENV) or "").strip()
    if not raw:
        return None, None
    if not _KEY_SHAPE.match(raw):
        return None, f"{KEY_ENV} is set but is not shaped as a Météo-France API key: it is not used"
    return raw, None


def _iso_to_utc(value: Any) -> Optional[int]:
    if not isinstance(value, str) or not value.strip():
        return None
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return int(dt.timestamp())


def _resolve_department(domain_id: str) -> Optional[str]:
    """Map a ``domain_id`` of ``cartevigilance`` to an INSEE department code (``64`` or coastal ``6410`` -> ``64``)."""
    code = domain_id.strip().upper()
    if code in DEPARTMENTS:
        return code
    if len(code) == 4 and code.endswith("10") and code[:2] in DEPARTMENTS:
        return code[:2]
    return None


def _extract_department_texts(payload: Any) -> dict[str, tuple[Optional[str], str]]:
    """Return ``{domain_id: (bloc_title, description)}`` from ``/textesvigilance/encours``, keeping the issuer's wording intact."""
    if not isinstance(payload, Mapping):
        return {}
    product = payload.get("product")
    if not isinstance(product, Mapping):
        return {}
    items = product.get("text_bloc_items")
    if not isinstance(items, list):
        return {}
    out: dict[str, tuple[Optional[str], str]] = {}
    for entry in items:
        if not isinstance(entry, Mapping):
            continue
        domain_id = str(entry.get("domain_id") or "").strip().upper()
        bloc_items = entry.get("bloc_items")
        if not domain_id or not isinstance(bloc_items, list) or not bloc_items:
            continue
        title = str(entry.get("bloc_title") or "").strip() or None
        paragraphs: list[str] = []
        for bloc in bloc_items:
            if not isinstance(bloc, Mapping):
                continue
            for text_item in bloc.get("text_items") or []:
                if not isinstance(text_item, Mapping):
                    continue
                for term in text_item.get("term_items") or []:
                    if not isinstance(term, Mapping):
                        continue
                    for sub in term.get("subdivision_text") or []:
                        if not isinstance(sub, Mapping):
                            continue
                        header = " ".join(
                            part.strip()
                            for part in (str(sub.get("underline_text") or ""), str(sub.get("bold_text") or ""))
                            if part.strip()
                        )
                        lines = [str(line).strip() for line in (sub.get("text") or []) if str(line).strip()]
                        body = "\n".join(lines)
                        if header and body:
                            paragraphs.append(f"{header}\n{body}")
                        elif header:
                            paragraphs.append(header)
                        elif body:
                            paragraphs.append(body)
        if paragraphs:
            out[domain_id] = (title, "\n\n".join(paragraphs))
    return out


def _color_id(value: Any) -> Optional[int]:
    """A colour id of the map (1 to 4); ``None`` for anything else: a colour that cannot be read is not green."""
    if isinstance(value, bool):
        return None
    try:
        color = int(value)
    except (TypeError, ValueError):
        return None
    return color if color == 1 or color in COLORS else None


def _told_domains(domain_ids: list[Any]) -> set[str]:
    """The domains of a period whose every phenomenon has a colour that can be read (green included)."""
    told: set[str] = set()
    for domain in domain_ids:
        items = domain.get("phenomenon_items") if isinstance(domain, Mapping) else None
        if (
            isinstance(items, list)
            and items
            and all(isinstance(item, Mapping) and _color_id(item.get("phenomenon_max_color_id")) is not None for item in items)
        ):
            told.add(str(domain.get("domain_id") or "").strip().upper())
    return told


def _unread_departments(told_by_period: list[set[str]]) -> tuple[str, ...]:
    """The NUTS3 codes of the departments that a period leaves out, on land or on their coast."""
    return tuple(
        nuts3
        for department, (nuts3, _) in DEPARTMENTS.items()
        if any(
            department not in told or (department in COASTAL_DEPARTMENTS and f"{department}10" not in told) for told in told_by_period
        )
    )


class _Slot(NamedTuple):
    colour: int
    begin_utc: Optional[int]
    end_utc: Optional[int]
    text: Optional[str]


class _Stretch(NamedTuple):
    colour: int
    onset_utc: Optional[int]
    expires_utc: Optional[int]
    slots: tuple[str, ...]
    """Every slot of the phenomenon, whatever the stretch: who reads them (the Home Assistant integration) reads the whole day in one warning."""
    suffix: str
    """What its id has after the one of the phenomenon: nothing for the first stretch of the strongest colour."""


def _stretches(slots: list[_Slot]) -> list[_Stretch]:
    """The hours of each colour of a phenomenon: an orange of tomorrow does not start with the yellow of today, and a green night between
    two yellow days is not yellow. A yellow that an orange interrupts is one stretch: the stronger one is in force meanwhile. A colour
    that is no level (the phase of a cyclone, overseas) is not known to be the stronger one: it interrupts."""
    found: list[_Stretch] = []
    ordered = sorted(slots, key=lambda slot: (slot.begin_utc or 0, slot.end_utc or 0))
    strongest = max((slot.colour for slot in slots), default=0)
    texts = tuple(dict.fromkeys(slot.text for slot in slots if slot.text is not None))
    for colour in sorted({slot.colour for slot in slots}, reverse=True):
        runs: list[list[_Slot]] = []
        until = 0.0
        for slot in ordered:
            if slot.colour < colour or (slot.colour > colour and slot.colour not in COLORS):
                continue
            if not runs or (slot.begin_utc or 0) > until:
                runs.append([])
            runs[-1].append(slot)
            until = max(until, float("inf") if slot.end_utc is None else slot.end_utc)
        own = [[slot for slot in run if slot.colour == colour] for run in runs]
        for rank, run in enumerate((run for run in own if run), start=1):
            begins = [slot.begin_utc for slot in run if slot.begin_utc is not None]
            ends = [slot.end_utc for slot in run if slot.end_utc is not None]
            name = COLORS[colour][1].value.lower() if colour in COLORS else f"colour-{colour}"
            name += f"-{rank}" if rank > 1 else ""
            found.append(
                _Stretch(
                    colour,
                    min(begins, default=None),
                    max(ends, default=None),
                    texts,
                    "" if colour == strongest and rank == 1 else f":{name}",
                )
            )
    return found


def parse_vigilance(map_payload: Any, texts_payload: Any = None, now_utc: Optional[float] = None) -> MeteoFranceVigilanceStatus:
    """Parse ``/cartevigilance/encours`` (and optional ``/textesvigilance/encours``) into ``MeteoFranceVigilanceStatus``.

    Green is a colour of the map, never the absence of one: the departments it does not tell are in ``unread``, and a map that tells none
    is an error (the caller falls back). A period over at ``now_utc`` tells nothing of now.
    """
    if not isinstance(map_payload, Mapping) or not isinstance(map_payload.get("product"), Mapping):
        raise ValueError("Météo-France DPVigilance answer has no `product` object")
    product: Mapping[str, Any] = map_payload["product"]
    periods = product.get("periods")
    if not isinstance(periods, list) or not periods:
        raise ValueError("Météo-France DPVigilance answer has no `periods` list")

    update_raw = str(product.get("update_time") or "").strip() or None
    updated_utc = _iso_to_utc(update_raw)
    base_credit = credit_text("meteofrance_vigilance")
    attribution = f"{base_credit}. Last update: {update_raw}" if update_raw else base_credit
    texts_by_domain = _extract_department_texts(texts_payload)

    slots_of: dict[tuple[str, str], list[_Slot]] = {}  # across periods (J and J1), by (dep_code, phenomenon_id)
    told_by_period: list[set[str]] = []
    for period in periods:
        if not isinstance(period, Mapping):
            continue
        p_begin = _iso_to_utc(period.get("begin_validity_time"))
        p_end = _iso_to_utc(period.get("end_validity_time"))
        timelaps = period.get("timelaps")
        domain_ids = timelaps.get("domain_ids") if isinstance(timelaps, Mapping) else None
        if now_utc is None or p_end is None or p_end > now_utc:
            told_by_period.append(_told_domains(domain_ids) if isinstance(domain_ids, list) else set())
        if not isinstance(domain_ids, list):
            continue
        for domain in domain_ids:
            if not isinstance(domain, Mapping):
                continue
            dep_code = _resolve_department(str(domain.get("domain_id") or ""))
            if dep_code is None:
                continue
            for item in domain.get("phenomenon_items") or []:
                if not isinstance(item, Mapping):
                    continue
                phen_id = str(item.get("phenomenon_id") or "").strip()
                color_id = _color_id(item.get("phenomenon_max_color_id"))
                if color_id not in COLORS:
                    continue
                slots: list[_Slot] = []
                for slot in item.get("timelaps_items") or []:
                    if not isinstance(slot, Mapping):
                        continue
                    slot_color = _color_id(slot.get("color_id"))
                    if slot_color not in COLORS:
                        continue
                    b_raw = str(slot.get("begin_time") or "").strip()
                    e_raw = str(slot.get("end_time") or "").strip()
                    b_utc = _iso_to_utc(b_raw)
                    e_utc = _iso_to_utc(e_raw)
                    slots.append(
                        _Slot(
                            slot_color,
                            p_begin if b_utc is None else b_utc,
                            p_end if e_utc is None else e_utc,
                            f"{b_raw}/{e_raw}:{COLORS[slot_color][0]}" if b_raw and e_raw else None,
                        )
                    )
                if color_id > max((slot.colour for slot in slots), default=0):
                    slots.append(_Slot(color_id, p_begin, p_end, None))  # no slot tells when: the whole period
                slots_of.setdefault((dep_code, phen_id), []).extend(slots)
    stretches = [
        (dep_code, phen_id, stretch) for (dep_code, phen_id), slots in slots_of.items() for stretch in _stretches(slots)
    ]

    unread = _unread_departments(told_by_period) if told_by_period else tuple(nuts3 for nuts3, _ in DEPARTMENTS.values())
    if len(unread) == len(DEPARTMENTS) and not stretches:
        raise ValueError("Météo-France DPVigilance map tells the colour of no department for a period still to come")

    vigilances: list[Vigilance] = []
    for dep_code, phen_id, stretch in sorted(
        stretches, key=lambda entry: (-entry[2].colour, entry[0], entry[1], entry[2].onset_utc or 0)
    ):
        nuts3, dep_name = DEPARTMENTS[dep_code]
        color_label, level = COLORS[stretch.colour]
        phen_label, phenomenon = PHENOMENA.get(phen_id, (f"Phénomène {phen_id}", VigilancePhenomenon.OTHER))
        event_text = f"Vigilance {color_label.lower()} {phen_label.lower()}"
        parameters: list[VigilanceParameter] = [
            VigilanceParameter(name="phenomenon_id", value=phen_id),
            VigilanceParameter(name="color_id", value=str(stretch.colour)),
        ]
        if stretch.slots:
            parameters.append(VigilanceParameter(name="timelaps", value=", ".join(stretch.slots)))
        dept_text = texts_by_domain.get(dep_code)
        headline = dept_text[0] if dept_text and dept_text[0] else f"{dep_name} ({dep_code}) : {event_text}"
        description = dept_text[1] if dept_text else None
        text_entry = VigilanceText(
            language="fr-FR",
            sender_name=ISSUER,
            event=event_text,
            headline=headline,
            description=description,
            web=WEB_URL,
            parameters=parameters,
        )
        stamp = update_raw or str(updated_utc or "current")
        stamp += stretch.suffix
        vigilances.append(
            Vigilance(
                id=f"meteofrance:{dep_code}:{phen_id}:{stamp}",
                source="meteofrance",
                country="FR",
                attribution=attribution,
                identifier=f"MF-VIGILANCE-{dep_code}-{phen_id}-{stamp}",
                sent_utc=updated_utc,
                effective_utc=updated_utc,
                onset_utc=stretch.onset_utc,
                expires_utc=stretch.expires_utc,
                message_type="Alert",
                status=VigilanceStatus.NEW,
                level=level,
                level_original=color_label,
                phenomenon=phenomenon,
                phenomenon_original=phen_label,
                event=event_text,
                issuer=ISSUER,
                texts=[text_entry],
                area=VigilanceArea(
                    description=dep_name,
                    geocodes=[
                        VigilanceGeocode(scheme="NUTS3", value=nuts3),
                        VigilanceGeocode(scheme="INSEE_DEP", value=dep_code),
                    ],
                ),
                web=WEB_URL,
            )
        )
    return MeteoFranceVigilanceStatus(updated_utc=updated_utc, vigilances=tuple(vigilances), unread=unread)


class MeteoFranceVigilanceCollector(BaseCollector[MeteoFranceVigilanceStatus]):
    """Official Météo-France departmental and coastal warnings from ``DPVigilance/v1``."""

    def __init__(self, api_key: str, http_client: Optional[httpx.AsyncClient] = None) -> None:
        super().__init__(
            provider_id="meteofrance_vigilance",
            name="Météo-France Vigilance (DPVigilance v1)",
            domain="vigilance",
            ttl_seconds=TTL_SECONDS,
            timeout_seconds=15.0,
            http_client=http_client,
            connection=METEO_FRANCE_PORTAL_CONNECTION,
        )
        self._key = api_key
        self.secrets = (api_key,)

    async def fetch_status(self):  # type: ignore[no-untyped-def]
        """Fetch the current vigilance map and bulletins (cached ``TTL_SECONDS``)."""
        return await self.fetch_ex(cache_key="status")

    async def _collect(self, client: httpx.AsyncClient, **kwargs: Any) -> MeteoFranceVigilanceStatus:
        headers = {"apikey": self._key, "Accept": "application/json"}
        map_resp = await self._get(client, MAP_URL, headers=headers)
        map_resp.raise_for_status()
        map_payload = map_resp.json()
        texts_payload: Any = None
        try:
            texts_resp = await self._get(client, TEXTS_URL, headers=headers)
            if texts_resp.status_code == 200:
                texts_payload = texts_resp.json()
        except Exception:  # noqa: BLE001 - the map alone is enough to serve the warnings if the text endpoint fails
            texts_payload = None
        return parse_vigilance(map_payload, texts_payload, now_utc=clock.wall())
