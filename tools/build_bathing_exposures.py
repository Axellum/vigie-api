"""Whether each bathing site of the coast faces the open sea: ``app/data/bathing-exposures.json`` (``GET /v1/sea/places``, ADR 0131).

A bathing site is not a beach of ``GET /v1/beaches``: more than one in four has none within 300 m. The answer is that of the beach
beside the site when it has one, else that of the same rule (``tools/beach_exposure.py``) asked at the site itself. In doubt there is
no answer: where the two contradict each other, and where the photograph shows calm water (``CALM_ON_THE_PHOTOGRAPH``).

    python tools/build_bathing_exposures.py --cache-dir DIR            # the coast (IGN) and the reefs (OpenStreetMap), kept in DIR
    python tools/build_bathing_exposures.py --cache-dir DIR --offline  # from DIR alone: that of build_beaches_ski_areas.py will do

To run again after ``build_places.py`` or ``build_beaches_ski_areas.py``. An ``open`` that comes from the rule alone and that the file
did not have yet is printed and left out: look at the site on an aerial photograph, then run with ``--looked-at``.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Optional

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.models.sea_communes import CommuneBathing, NearBeach
from app.services import beaches, sea_communes
from tools.beach_exposure import SHORE_KM, exposures, reef_lines, reefs_query
from tools.build_beaches_ski_areas import CALM_ON_THE_PHOTOGRAPH as CALM_BEACHES
from tools.build_beaches_ski_areas import OSM_TIMEOUT_S, WFS_COAST, lines_of, wfs

OUTPUT = Path(__file__).resolve().parents[1] / "app" / "data" / "bathing-exposures.json"

# The sites the shape of the coast says nothing sure of, and that two readers, apart, both saw facing the open sea on the aerial
# photographs (2026-12-27). By the reference of the source.
OPEN_ON_THE_PHOTOGRAPH = {
    "56186/2281",  # Grande Plage, Quiberon
    "66182/2524",  # Plage du 4Eme Epi, Sainte-Marie-la-Mer
    "66182/2526",  # Plage du 1Er Epi, Sainte-Marie-la-Mer
}

# The sites the shape of the coast calls `open` and where the aerial photograph of the IGN shows, or may show, calm water: behind a
# reef or a breakwater, in a basin, a harbour or the mouth of a river; or the beach beside says it and the site was doubted. By the
# reference of the source. Every site the rule alone calls
# `open` was looked at (December 2026).
CALM_ON_THE_PHOTOGRAPH = {
    "06029/131",  # Bijou, Cannes
    "06029/133",  # Moure Rouge
    "06079/150",  # Chateau, Mandelieu-la-Napoule
    "06079/152",  # Fuon Marina, Mandelieu-La Napoule
    "13021/405",  # Plage Fernandel, Carry-le-Rouet
    "13039/423",  # Cavaou
    "13055/442",  # Le Fortin (Site de Corbieres), Marseille
    "13056/454",  # Les Laurons, Martigues
    "13056/455",  # Carro, Martigues
    "13096/473",  # Brise de Mer
    "17094/563",  # Plage des Boucholeurs, Châtelaillon-Plage
    "17190/577",  # La Plage, L'Houmeau
    "17225/582",  # Plage de la Palmyre, Les Mathes
    "17225/583",  # Plage des Pins du Cordouan, Les Mathes
    "17333/613",  # Plage de la Conche Sud
    "17452/638",  # Plage de l'Embellie, La Tremblade
    "22054/704",  # Les Montiers, Erquy
    "22055/711",  # Piscine du Quai, Binic
    "22162/734",  # Cruckin, Paimpol
    "22198/766",  # Landrellec, Pleumeur-Bodou
    "22201/767",  # Chateau Serein, Plévenon
    "22210/771",  # Pors Don, Ploubazlanec
    "22210/773",  # Le Ouern, Ploubazlanec
    "22218/777",  # Gouermel, Plougrescant
    "22218/780",  # Pors Scaff, Plougrescant
    "22325/805",  # La Piscine, Saint-Quay-Portrieux
    "29021/934",  # Garo
    "29058/999",  # Glenan-Bananec, Fouesnant
    "29101/1038",  # Brouennou, Landéda
    "29109/1046",  # Penfoul, Landunvez
    "29165/1080",  # Les 4 Vents, Plobannalec-Lesconil
    "29192/1111",  # Toul An Ouch, Plougoulm
    "29195/1114",  # Creac'H An Avel, Plouguerneau
    "2A041/1211",  # Piantarella, Bonifacio
    "2A215/1265",  # Plage Canicciola, Pianottoli-Caldarello
    "2A362/1312",  # Pinarello, Zonza
    "2A362/1318",  # La Pinede, Zonza
    "33529/1572",  # La Salie Nord
    "34003/1584",  # Le Lagon, Agde
    "34003/1587",  # Les Battus
    "34003/1588",  # Petite Roche
    "34192/1640",  # Rive Droite - l'Albatros
    "44012/1899",  # Face Av. Louis Gautier
    "44012/1902",  # Plan d'Eau Maurice Giros, La Bernerie-en-Retz
    "44154/1958",  # Plage des Poilus, Saint-Brevin-les-Pins
    "44154/1959",  # Plage des Pins, Saint-Brevin-les-Pins
    "50433/2141",  # Anse de Jonville, Réville
    "50496/2149",  # Face au Cd 241
    "56069/2221",  # Locmaria
    "56234/2306",  # Penthievre Baie
    "56240/2309",  # Banastere, Sarzeau
    "83009/2766",  # Anse de Renecros, Bandol
    "83009/2767",  # Plage Centrale, Bandol
    "83061/2794",  # La Galiote, Fréjus
    "83123/2911",  # Plage Centre Ville, Sanary-sur-Mer
    "83129/2929",  # Plage de la Coudouliere, Six-Fours-les-Plages
    "85113/2996",  # Ker Chalon Droite
    "85194/3018",  # Plan d'Eau Dombret, Les Sables-d'Olonne
    "85294/3047",  # Flandres Dunkerque
    "97102/3121",  # Petite Chapelle, Anse-Bertrand
    "97107/3127",  # Roseau, Capesterre-Belle-Eau
    "97108/3129",  # Bernard, Capesterre-de-Marie-Galante
    "97108/3130",  # Feuillere, Capesterre-de-Marie-Galante
    "97108/3131",  # Les Galets, Capesterre-de-Marie-Galante
    "97108/3132",  # Petite Anse M-Galante, Capesterre-de-Marie-Galante
    "97110/3137",  # Baie Mahault, La Désirade
    "97110/3138",  # Souffleur, La Désirade
    "97112/3149",  # Les Basses, Grand-Bourg
    "97112/3150",  # Murat, Grand-Bourg
    "97112/3152",  # 3Eme Pont, Grand-Bourg
    "97113/3153",  # Anse Dumont, Le Gosier
    "97113/3155",  # Bas du Fort, Le Gosier
    "97113/3159",  # La Vielle Tour, Le Gosier
    "97116/3163",  # Babin, Morne-à-l'Eau
    "97116/3164",  # Bassin de Vieux-Bourg, Morne-à-l'Eau
    "97117/3166",  # Bassin du Parc Archeologique, Le Moule
    "97117/3167",  # Les Dauphins, Le Moule
    "97117/3168",  # L'Autre Bord, Le Moule
    "97117/3169",  # La Baie du Moule, Le Moule
    "97122/3180",  # Pointe d'Antigues, Port-Louis
    "97122/3181",  # Le Souffleur, Port-Louis
    "97125/3188",  # Raisins Clairs, Saint-François
    "97128/3203",  # Pierre et Vacances, Sainte-Anne
    "97131/3214",  # Bois Joli, Terre-de-Haut
    "97131/3216",  # Anse A Gilot, Terre-de-Haut
    "97206/3231",  # La Chery:Plage Ti Coco Novotel, Le Diamant
    "97209/3232",  # La Francaise : Milieu de Plage, Fort-de-France
    "97217/3235",  # Cap Macre : Face au Bar, Le Marin
    "97222/3244",  # Ilet Madame, Le Robert
    "97226/3252",  # Cap Chevalier : Milieu de Plage, Sainte-Anne
    "97228/3260",  # Anse Azerot, Sainte-Marie
    "97230/3269",  # L'Autre Bord : Face Borne Fontaine, La Trinité
    "97230/3270",  # Anse Cosmy : Milieu Plage, La Trinité
    "97231/3274",  # Bakoua : Milieu de Plage, Les Trois-Îlets
    "97231/3275",  # Anse-Mitan : Face Location de Planches, Les Trois-Îlets
    "97231/3277",  # Anse A l'Ane - Hotel Frantour, Les Trois-Îlets
    "97231/3278",  # Meridien : Plage Pres Bakoua, Les Trois-Îlets
    "97232/3279",  # Grand Macabou, Le Vauclin
    "97232/3280",  # Pointe Faula : Face Restaurant, Le Vauclin
    "97232/3281",  # Petit Macabou, Le Vauclin
    "97412/3300",  # Plage de Manapany, Saint-Joseph
    "97416/3316",  # Plage de Grands Bois, Saint-Pierre
    "97417/3318",  # Bassin du Baril, Saint-Philippe
}


def site_exposure(ref: str, own: Optional[str], beach: Optional[NearBeach], calm_beaches: set[str]) -> Optional[str]:
    """The answer for a site, from the rule at the site (``own``) and the beach beside it (``calm_beaches``: ids); None in doubt."""
    if ref in CALM_ON_THE_PHOTOGRAPH or (beach and beach.id in calm_beaches):
        return None
    if own is None and ref in OPEN_ON_THE_PHOTOGRAPH:
        own = "open"
    beside = beach.exposure if beach else None
    if own and beside and own != beside:
        return None
    return beside or own


def not_seen_yet(sites: list[CommuneBathing], found: dict[str, str], known: dict[str, str]) -> list[CommuneBathing]:
    """The sites the rule alone calls ``open``, and that the file did not have as such."""
    return [
        s
        for s in sites
        if found.get(s.place.id) == "open"
        and not (s.beach and s.beach.exposure == "open")
        and known.get(s.place.id) != "open"
        and s.place.ref not in OPEN_ON_THE_PHOTOGRAPH
    ]


def every_site() -> list[CommuneBathing]:
    return [site for commune in sea_communes.search().communes for site in sea_communes.find(commune.id).bathing]


def main(argv: Optional[list[str]] = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--cache-dir", type=Path, required=True)
    parser.add_argument("--offline", action="store_true", help="download nothing")
    parser.add_argument(
        "--looked-at", action="store_true", help="keep the new `open` sites: they were seen on a photograph"
    )
    args = parser.parse_args(argv)
    from tools.build_beaches_ski_areas_abroad import cache_name, overpass_gently

    coast = wfs(WFS_COAST, args.cache_dir, "ign-coast", args.offline)
    query = reefs_query(OSM_TIMEOUT_S)
    if args.offline and not (args.cache_dir / cache_name(query)).exists():
        parser.error("--offline: no Overpass answer in the cache for the reefs")
    reefs = overpass_gently(query, args.cache_dir, timeout_s=OSM_TIMEOUT_S + 60)

    sites = every_site()
    calm = {e.beach.id for e in beaches.beach_entries() if f"{e.beach.source}:{e.beach.ref}" in CALM_BEACHES}
    own = exposures(
        [(s.place.lat, s.place.lon, SHORE_KM) for s in sites],
        [[(lon, lat) for lat, lon in line] for line in lines_of(coast["features"])],
        reef_lines(reefs["elements"]),
    )
    found = {
        s.place.id: exposure
        for s, o in zip(sites, own, strict=True)
        if (exposure := site_exposure(s.place.ref, o, s.beach, calm))
    }
    known = json.loads(OUTPUT.read_text(encoding="utf-8"))["exposure"] if OUTPUT.exists() else {}
    for site in [] if args.looked_at else not_seen_yet(sites, found, known):
        print(f"left out, to look at: {site.place.ref} {site.place.name} ({site.place.lat}, {site.place.lon})")
        del found[site.place.id]
    data = {
        "ign_read_utc": coast["timeStamp"],
        "osm_data_utc": reefs["osm3s"]["timestamp_osm_base"],
        "exposure": dict(sorted(found.items())),
    }
    OUTPUT.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    count = {e: sum(1 for v in found.values() if v == e) for e in ("open", "sheltered")}
    print(f"{len(sites)} sites: {count}, {len(sites) - len(found)} without an answer")


if __name__ == "__main__":
    main()
