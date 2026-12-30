# The coasts drawn on the pages of a few beaches

One file per beach, gzip-compressed JSON: what is seen from one point of its sand, a little above the eyes of who stands there. `coast.ts` reads them. Each holds the outlines of the land by direction, near to far, with what covers them (sand, rock, wood, houses), the line of the shore, the lighthouses and the mean colour of the sand. Nothing in them gives back the maps they come from.

| What                      | Source                                                                 | Licence                      |
| ------------------------- | ---------------------------------------------------------------------- | ---------------------------- |
| Land, roofs and trees     | IGN, RGE ALTI®, LiDAR HD and correlation models, read in December 2026 | Licence Ouverte 2.0 (Etalab) |
| Sand, rock, wood, houses  | IGN, CoSIA                                                             | Licence Ouverte 2.0 (Etalab) |
| Lighthouses               | IGN, BD TOPO®                                                          | Licence Ouverte 2.0 (Etalab) |
| Mean colour of the sand   | IGN, BD ORTHO®                                                         | Licence Ouverte 2.0 (Etalab) |
| Relief farther than 16 km | SRTM3 (NASA and NGA), as served by the IGN                             | See below                    |

The far relief is the work of NASA and the NGA: NASA JPL (2013), NASA Shuttle Radar Topography Mission Global 3 arc second, <https://doi.org/10.5067/MEASURES/SRTM/SRTMGL3.003>. NASA sets no access constraint on it and asks to be cited. It was read in December 2026 from the IGN's Géoplateforme (layer `ELEVATION.ELEVATIONGRIDCOVERAGE.SRTM3`), which gives neither the version of its copy nor a licence for that layer.

What is not as on the map: the heights are stretched so that they show, from 1.25 to 2.5 times close to and up to six times far away; the pier of Capbreton is twice as high as that and the needle of Étretat stands 3° aside. The waves follow the height the model gives and are not to scale. The level of the sea is a high water chosen for each beach; it does not follow the tide.

The pier, the palace, the castles, the oratory, the ramparts, the fort, the lighthouse of Les Baleines, the obelisk and chalk face of Cap Blanc-Nez, Cap Canaille, the harbours and hills of Cassis and Collioure, the bell tower of Collioure, the Negresco, the houses, the boats, the tents, the parasols, the boardwalk, the breakwaters, the fences, the trees, the chairs and the walkers are drawn by the code and come from no map and no photograph.

Cassis is composed by hand: its file holds the line of the shore and no outline of the land, so no relief is credited on its page. Its harbour is drawn to the east-south-east, under the cape, where it makes the picture; the catalogue of the API places it to the west of the beach (azimuth 264°).
