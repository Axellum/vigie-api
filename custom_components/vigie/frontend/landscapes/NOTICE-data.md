# The mountains drawn on the pages of twelve ski areas

One file per mountain, gzip-compressed: a 32-bit length, a header in JSON, then the mountain itself, one value per column or cell of the drawing. `relief.ts` reads them. Each holds what is seen from one point of view: the lines of its ridges, and for each cell of its faces a slope, an altitude, a distance and whether it is wooded. Nothing in them gives back the maps they come from.

| What                                                | Source                                                 | Licence                          |
| --------------------------------------------------- | ------------------------------------------------------ | -------------------------------- |
| Ridges, faces, altitudes                            | IGN, RGE ALTI®, read in December 2026                  | Licence Ouverte 2.0 (Etalab)     |
| Forest                                              | IGN, CoSIA                                             | Licence Ouverte 2.0 (Etalab)     |
| Waterfall of Gavarnie                               | IGN, BD TOPO®                                          | Licence Ouverte 2.0 (Etalab)     |
| Ski runs (`runs` of the header, in `la-clusaz.bin`) | © OpenStreetMap contributors, extract of December 2026 | Open Database License (ODbL) 1.0 |

The runs are the ways `piste:type=downhill` of OpenStreetMap, without those OpenStreetMap calls `freeride` or `extreme`, projected on the drawing with their altitude, hidden where the mountain hides them and thinned to a third of a point. This derived database is offered under the ODbL 1.0 too: <https://opendatacommons.org/licenses/odbl/1-0/>.

The other mountains have no runs: from the point of view of four of the first six none can be seen, at Le Mont-Dore, whose massif Vigie has no snow depth for, no snow would show them, and they were not read for the six added after.

The village, its church, the firs, the fence, the tree and the lakes of the foreground, the observatory of the Pic du Midi and the cable cars are drawn by the code and come from no map. The points of view of the last six are a height computed to face the summit.
