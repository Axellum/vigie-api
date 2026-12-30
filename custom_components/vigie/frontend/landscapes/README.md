# The landscapes of the card's Sea and Mountain pages

The beaches and the mountains the [Vigie website](https://github.com/Axellum/vigie-web) draws, at the hour chosen, under the sky, the waves
and the snow of the forecast (ADR 0144). The website's `src/lib/scene/` is their only source: nothing is drawn here. The integration serves
these files beside the card, so no dashboard asks another site for them, and the card asks only what the page shown needs: the script of a
beach or of a mountain, its worker, and the land of that one place.

- `beach.mjs`, `mountain.mjs` and their `-worker.mjs`: the engine, built from the website's code by `tools/build_card_landscapes.mjs`.
- `<place>.bin`: the land of a place (gzip), copied as it is. `sand`, `cliff`, `cove`, `town`, `tropical`, `high`, `forest` and `gentle`
  are made up, for the places nobody drew: the card calls them an illustration.
- `source.json`: the commit of the website they come from, and the SHA-256 of each file.
- `NOTICE-coasts.md`, `NOTICE-data.md`, `NOTICE-kinds.md`: whose the land is, copied from the website.

## Licences

This folder does not have the licence of the rest of the integration (MIT):

| What | Licence |
| --- | --- |
| The scripts and the drawings | GNU AGPL 3.0 (`LICENSE.txt`), as the website; their source is the commit in `source.json` |
| The land read from IGN's maps | Licence Ouverte 2.0 (Etalab), © IGN; far relief: NASA SRTM, <https://doi.org/10.5067/MEASURES/SRTM/SRTMGL3.003> |
| The ski runs in `la-clusaz.bin` | Open Database License 1.0, © OpenStreetMap contributors, <https://www.openstreetmap.org/copyright> |

## To update

```
node tools/build_card_landscapes.mjs --web ../vigie-web          # after npm ci there, on a commit of its main branch
node tools/build_card_landscapes.mjs --web ../vigie-web --check  # says what differs, writes nothing
```

It writes the folder and the address the card asks it at (`LANDSCAPES_VERSION`). `tests/test_card_landscapes.py` holds the files to
`source.json`; the workflow "Card landscapes" builds them again from the commit noted, and says each week whether the website draws them
otherwise since.
