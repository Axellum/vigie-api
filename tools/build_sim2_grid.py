"""Build `app/data/meteofrance-sim2-grid.json.gz`: the cells of Météo-France's SIM2 chain (the SAFRAN grid, 8 km, Lambert II extended).

    python tools/build_sim2_grid.py

The daily file of the soil moisture (``QUOT_SIM2_latest.csv.gz``, ADR 0058) gives each cell by its Lambert II extended coordinates in
hectometres (``LAMBX``, ``LAMBY``) only; Météo-France publishes their latitude and longitude beside it, in
``coordonnees_grille_safran_lambert-2-etendu.csv`` (dataset "Données changement climatique - SIM quotidienne" on data.gouv.fr, Licence
Ouverte 2.0; 9,892 cells, read on 2026-11-29). This tool copies that table as it is (the decimal comma read as a point), so that the
nearest cell of a position is found without a request.
"""

from __future__ import annotations

import gzip
import json
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "app" / "data" / "meteofrance-sim2-grid.json.gz"
URL = "https://meteofrance.s3.sbg.io.cloud.ovh.net/data/REF_CC/SIM/coordonnees_grille_safran_lambert-2-etendu.csv"
DATASET = "https://www.data.gouv.fr/datasets/donnees-changement-climatique-sim-quotidienne"


def parse_grid(text: str) -> list[list[float]]:
    """``[[lambx_hm, lamby_hm, lat, lon], ...]`` from Météo-France's table (``;`` separated, decimal comma)."""
    lines = [line for line in text.splitlines() if line.strip()]
    header = [name.strip() for name in lines[0].split(";")]
    if header[:4] != ["LAMBX (hm)", "LAMBY (hm)", "LAT_DG", "LON_DG"]:
        raise ValueError(f"unexpected header: {header}")
    cells = []
    for line in lines[1:]:
        x, y, lat, lon = (value.strip().replace(",", ".") for value in line.split(";")[:4])
        cells.append([int(x), int(y), round(float(lat), 5), round(float(lon), 5)])
    if len({(c[0], c[1]) for c in cells}) != len(cells):
        raise ValueError("two cells have the same coordinates")
    return cells


def main() -> int:
    request = urllib.request.Request(URL, headers={"User-Agent": "Vigie (tools/build_sim2_grid.py)"})
    with urllib.request.urlopen(request, timeout=60) as response:
        text = response.read().decode("utf-8-sig")
    cells = parse_grid(text)
    data = {
        "source": URL,
        "dataset": DATASET,
        "licence": "Licence Ouverte 2.0 (Etalab)",
        "columns": ["lambx_hm", "lamby_hm", "lat", "lon"],
        "cells": cells,
    }
    # mtime=0: the same table gives the same bytes, so a rebuild that changed nothing changes no file.
    with OUT.open("wb") as raw, gzip.GzipFile(fileobj=raw, mode="wb", compresslevel=9, mtime=0) as fh:
        fh.write(json.dumps(data, separators=(",", ":")).encode("utf-8"))
    print(f"{OUT.relative_to(ROOT)}: {len(cells)} cells")
    return 0


if __name__ == "__main__":
    sys.exit(main())
