"""Build ``app/data/nuclear-sites.json``: where the French nuclear sites are, to place the ASNR's notices of incidents (ADR 0079).

Nothing is read from the Internet by the API for this. Run it once, by hand (it asks the two sources below, a few requests, spaced out)::

    python -I tools/build_nuclear_sites.py

Two open sources, each site says which one gave its position (``position_source``):

- **EDF's open data**, "Centrales de production nucléaire d'EDF SA" (Licence Ouverte 2.0, https://opendata.edf.fr/datasets/centrales-de-production-nucleaire-edf,
  also listed on data.gouv.fr): the position (``Point gps (wsg84)``) of each of the 18 sites of the reactors in operation. A notice that
  names a site is placed at that point, whatever the installation of the site it concerns.
- **Wikidata** (CC0, ``P625``, the coordinate location of the item): the sites the EDF dataset does not hold (a power plant being
  dismantled, the sites of the CEA, of Orano, of the Andra and the Institut Laue-Langevin). Wikidata is edited by volunteers, it is not an
  official source: the identifier of each item is kept, to be checked there.

A position is the one point of a site, not its fence (how far it is from the centre of a large site was not measured). ``aliases`` are the names the ASNR writes in
its texts (read on the feed of 2026-12-01), the way ``app/services/nuclear_sites.py`` finds a site in a text.
"""

from __future__ import annotations

import csv
import io
import json
import time
import urllib.request
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "app" / "data" / "nuclear-sites.json"
EDF_CSV = "https://opendata.edf.fr/data-fair/api/v1/datasets/centrales-de-production-nucleaire-edf/convert"
WIKIDATA = "https://www.wikidata.org/wiki/Special:EntityData/{}.json"
USER_AGENT = "vigie-api (personal project)"

# (id, name, aliases, EDF "Centrale" or Wikidata item)
SITES: list[tuple[str, str, list[str], str]] = [
    ("belleville", "Belleville-sur-Loire", ["Belleville-sur-Loire"], "edf:BELLEVILLE"),
    ("blayais", "Blayais", ["Blayais"], "edf:BLAYAIS (LE)"),
    ("bugey", "Bugey", ["Bugey"], "edf:BUGEY (LE)"),
    ("cattenom", "Cattenom", ["Cattenom"], "edf:CATTENOM"),
    ("chinon", "Chinon", ["Chinon"], "edf:CHINON B"),
    ("chooz", "Chooz", ["Chooz"], "edf:CHOOZ B"),
    ("civaux", "Civaux", ["Civaux"], "edf:CIVAUX"),
    ("cruas", "Cruas-Meysse", ["Cruas-Meysse", "Cruas"], "edf:CRUAS"),
    ("dampierre", "Dampierre-en-Burly", ["Dampierre-en-Burly"], "edf:DAMPIERRE-EN-BURLY"),
    ("flamanville", "Flamanville", ["Flamanville"], "edf:FLAMANVILLE"),
    ("golfech", "Golfech", ["Golfech"], "edf:GOLFECH"),
    ("gravelines", "Gravelines", ["Gravelines"], "edf:GRAVELINES"),
    ("nogent", "Nogent-sur-Seine", ["Nogent-sur-Seine"], "edf:NOGENT-SUR-SEINE"),
    ("paluel", "Paluel", ["Paluel"], "edf:PALUEL"),
    ("penly", "Penly", ["Penly"], "edf:PENLY"),
    ("saint-alban", "Saint-Alban", ["Saint-Alban-Saint-Maurice", "Saint-Alban"], "edf:ST-ALBAN-ST-MAURICE"),
    ("saint-laurent", "Saint-Laurent-des-Eaux", ["Saint-Laurent-des-Eaux"], "edf:ST-LAURENT-DES-EAUX B"),
    ("tricastin", "Tricastin", ["Tricastin"], "edf:TRICASTIN (LE)"),
    ("fessenheim", "Fessenheim", ["Fessenheim"], "wikidata:Q676411"),
    ("brennilis", "Brennilis", ["Brennilis"], "wikidata:Q1489205"),
    ("creys-malville", "Creys-Malville", ["Creys-Malville", "Superphénix"], "wikidata:Q1739389"),
    ("la-hague", "La Hague", ["La Hague", "Beaumont-Hague"], "wikidata:Q1411438"),
    ("marcoule", "Marcoule", ["Marcoule"], "wikidata:Q580142"),
    ("cadarache", "Cadarache", ["Cadarache"], "wikidata:Q855102"),
    ("saclay", "Saclay", ["Saclay"], "wikidata:Q30299470"),
    ("fontenay-aux-roses", "Fontenay-aux-Roses", ["Fontenay-aux-Roses"], "wikidata:Q17066599"),
    ("ill", "Institut Laue-Langevin", ["Laue-Langevin"], "wikidata:Q1536754"),
    ("csa", "Centre de stockage de l'Aube", ["centre de stockage de l'Aube"], "wikidata:Q1054187"),
    ("csm", "Centre de stockage de la Manche", ["centre de stockage de la Manche"], "wikidata:Q1054179"),
]


def fetch(url: str) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=60) as response:  # noqa: S310 - the two https addresses above
        return response.read()


def edf_positions() -> dict[str, tuple[float, float]]:
    rows = csv.DictReader(io.StringIO(fetch(EDF_CSV).decode("utf-8")))
    found: dict[str, tuple[float, float]] = {}
    for row in rows:
        lat, lon = (float(part) for part in row["Point gps (wsg84)"].split(","))
        found.setdefault(row["Centrale"], (lat, lon))
    return found


def wikidata_position(item: str) -> tuple[float, float]:
    time.sleep(3)  # Wikidata answers 429 to a burst
    entity = json.loads(fetch(WIKIDATA.format(item)))["entities"][item]
    value = entity["claims"]["P625"][0]["mainsnak"]["datavalue"]["value"]
    return float(value["latitude"]), float(value["longitude"])


def main() -> None:
    edf = edf_positions()
    sites = []
    for site_id, name, aliases, source in SITES:
        kind, _, key = source.partition(":")
        lat, lon = edf[key] if kind == "edf" else wikidata_position(key)
        sites.append(
            {
                "id": site_id,
                "name": name,
                "lat": round(lat, 4),
                "lon": round(lon, 4),
                "aliases": aliases,
                "position_source": "EDF open data, Licence Ouverte 2.0" if kind == "edf" else f"Wikidata {key}, CC0",
            }
        )
    document = {
        "built": time.strftime("%Y-%m-%d", time.gmtime()),
        "sources": {
            "edf": "https://opendata.edf.fr/datasets/centrales-de-production-nucleaire-edf",
            "wikidata": "https://www.wikidata.org/",
        },
        "sites": sites,
    }
    OUT.write_text(json.dumps(document, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(f"{len(sites)} sites written to {OUT}")


if __name__ == "__main__":
    main()
