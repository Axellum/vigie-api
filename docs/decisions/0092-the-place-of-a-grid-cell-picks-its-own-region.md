# 0092. A client that sends the node of its grid cell gets the regions of the cell, and picks its own

- Status: accepted.
- Date: 2026-12-18

## Context

The site never sends the visitor's position to the API: it sends the node of the 0.05 degree weather grid nearest to it (about 5 km;
`docs/architecture.md` of vigie-web), and keeps the position in the browser. The weather is the cell's by design. Two blocks of the place
were read at the node too, and there the node is not the place:

- **The avalanche bulletin.** The region of a bulletin (a Météo-France BRA massif, an Euregio micro-region) is matched offline on the
  position received. Briançon (44.898, 6.644) is in the massif Queyras (`FR-BRA-17`); the node of its cell (44.90, 6.65) is in the
  Thabor (`FR-BRA-13`). Read in production on 2026-12-18 at 21:20 UTC: Queyras at the town, Thabor at the node, both at level 3 that
  evening, each with its own texts and problems. The site showed the Thabor's.
- **The drought.** VigiEau is asked only for a position inside its territories (`FR`, `GP`, `MQ`, `GF`, `RE`, `YT`, with a margin of
  0.02 degree on the bundled borders). Halluin (50.783, 3.125, Nord) has the zone of the Marque and the Deûle (vigilance); the node of
  its cell (50.80, 3.10) is in Belgium for those borders, so no request was sent and the drought was gone, without a word.

Counted offline with the bundled outlines on the same day, among the 3,832 towns of `app/data/towns.json.gz`: 14 change BRA massif
between the town and the node, 2 Euregio micro-region, 3 lose VigiEau (Halluin, Divonne-les-Bains, Cottica); among the 63,088 places of
the site's search in France and its neighbours, 87 change massif, 204 micro-region, 25 lose VigiEau.

Sending the region found in the browser, or the commune, would tell the API on which side of a line inside the cell the visitor is: more
than the node. This decision keeps the node as the only thing sent.

## Decision

1. **A client says that its position is the node of a cell**: `cell`, the width of the cell in degrees (at most 0.1), on
   `GET /v1/avalanches`, `GET /v1/drought` (with `lat`/`lon` only) and `GET /v1/point`. Without it nothing changes.
2. **Avalanches: the answer of every region the cell touches.** With `cell`, the answer at the node is unchanged and `cell_regions`
   lists, for every BRA massif and every Euregio micro-region within the matching tolerance (0.005 degree) of the square of side `cell`
   around the node, its own answer: status, level, bulletins, credit. A massif's bulletin is one cached request (30 minutes), as for a
   point inside it; the Euregio is one feed. A region whose bulletin cannot be read is `unavailable` in the list, and the rest stands.
   The client finds its own region on the same outlines, with the API's rule (the smallest region that holds the point, else the
   nearest within the tolerance), and keeps that answer. SLF (whose regions come with its bulletins) and NVE are left as they were.
3. **Drought: the covered part of the cell.** With `cell`, a node outside VigiEau's territories whose cell reaches into one is read at
   the nodes of VigiEau's own grid (0.02 degree) inside the cell and inside a territory, the nearest first, at most three, each asked
   alone (never again with a commune) and kept an hour. The first that VigiEau places in a zone is the answer, with `cell_part` (where
   it was read). An answer without a zone is never taken: VigiEau gives the same for a point outside France and for a point of France
   it cannot place, so taking it would turn "not known" into "no restriction". With no node in a zone, the drought stays unknown.
4. **What the client shows.** The site shows the bulletin of the region of the place, and the drought of the covered part only for a
   place within 2 km of a covered territory, saying that it was read on the French part of the cell: the zone of that node may not be the
   place's.

## Consequences

- The API still receives the node only, and learns nothing finer: the choice is made in the browser. The site carries the outlines of the
  35 massifs and of the 108 micro-regions of the Euregio (the API's files are 6 KB and 16 KB compressed), loaded only for a place in
  their countries.
- A cell across the edge of two massifs costs a request for each, once per 30 minutes; a cell along the French border up to three
  VigiEau requests an hour (Halluin's cell needs the third: VigiEau places the first two nodes in no zone).
- The outlines of the site are a copy of the API's: a change of `meteofrance-bra-massifs.geojson.gz` or of the Euregio's regions is
  copied to the site in the same week (its build script names the files it reads).
- Left as before: SLF and NVE; a cell whose node is in a covered territory while the place is across a border (the node's answer, as
  today); and the towns whose node is in another department than the town (36 of the 3,832, counted with outlines simplified to about
  2 km): VigiEau answers for the node, so the zone is the cell's.

## Amendment (2026-12-20): with `cell`, a node only

Point 1 says that a client with `cell` sends the node of its cell. Nothing checked it: a raw position sent with `cell` was read as it
was, and `GET /v1/point?lat=45.9243&lon=6.8694&cell=0.01` answered 200 with those coordinates (adversarial review of vigie-api#367,
2026-12-20; so since `cell` came, vigie-api#337 of 2026-12-18). On the three routes, `lat` and `lon` must now be a node of the grid
of `cell`, a multiple of it within 1e-9 degree (`is_grid_node`), as with `forecast_grid`
([ADR 0098](0098-fine-forecast-nodes-in-france-for-watched-places.md)): otherwise 422, before anything reads the position, with an
error that does not repeat it. Refused rather than snapped: a client that sends a raw position with `cell` has a defect, and a 422
shows it at once; snapping would not keep the position from the server either, since it is in the request.

The clients, read in their code that day, send nodes: the site (`snapToGrid`: four decimals, a half to even, as the API) and the app
of vigie-web#374 (`%.2f` of its `0.01` degree node, `-0.00` included; tested here). The others send no `cell` (the app before it,
the Home Assistant integration and card, Méridien, the Windows app). Without `cell` nothing changes: a position is taken as before.

## Amendment (2026-12-20, evening): `cell` is a grid the API serves, and a 422 repeats nothing

The amendment above checks that `lat`, `lon` is a node of the grid of `cell`, but `cell` itself could be any width in `(0, 0.1]`. With
`cell=0.0001` any position with four decimals is a node of its grid: `GET /v1/avalanches?lat=45.9243&lon=6.8694&cell=0.0001` answered
200 on the public API (review of 2026-12-20), so a client with a defect was not stopped. `cell` is now `0.01` or `0.05`, the
grids the API serves (`NODE_CELLS_DEG` of `app/collectors/grid.py`, the same as `forecast_grid`), on the three routes; any other width
is refused with 422 before anything reads the position. A width within a rounding error of a served one (relative `1e-9`:
`0.05000000000000001`, worked out as `0.1 / 2`) is that width, and the route passes on the API's own (`served_node_cell`).

The clients are those of the amendment above, read again that evening: the site sends `cell=0.05` with the node of the weather grid
and `cell=0.01` with the node of a kept place for its rain; the app sends `cell=0.01`; the Home Assistant integration and Méridien send
no `cell`, and a position without `cell` is still taken as before (their positions are a change of their own).
`tests/test_cell_served_only.py` plays their requests.

A 422 no longer repeats the value it refuses, which may be a position: the place of `at=` that is not a position is named by its rank
(`Place 2 (at=)`), and the 422 of FastAPI keeps the parameter (`loc`), the type and the message, without `input`.

## Amendment (2026-12-26): the node of a cell of the coast is in the water

Point 3 read the covered part of a cell only when its node is outside VigiEau's territories. The node of the cell of a seaside town is
often in the water, yet within the margin of the bundled borders: VigiEau has no zone there and, asked again with a commune, says
`confirmed_none`. The site then said "no restriction" at Dinard, in crisis that day. Of 25 towns read on 2026-12-26 at the town hall and
at the node (24 of them on the coast), 8 had a zone that the node hid: Dinard and Cancale (crisis), Perros-Guirec (alert), Roscoff,
Douarnenez, Quiberon, Lorient and Boulogne-sur-Mer (vigilance).

With `cell`, when VigiEau places the node in no zone and a node of its grid in the cell, or the position itself, is in the water (in no
country's bundled borders, nor in the gap these simplified borders leave between two countries), the answer is read in the part of the cell on the ground, as in point 3: three nodes at most, those on the
ground first, the first in a zone is the answer, with `cell_part`. With none in a zone, the node's answer stands. The 25 towns then all
read the level of the town hall. Inland nothing changes: the node is on the ground, and a neighbour's zone is not borrowed.

The other side of the choice: in a cell of the coast, a node on the ground in no zone also gives way to the first zone of the cell, so a
place free of any restriction may read its neighbour's. The bundled borders are too coarse to do better (the nodes of Cancale,
Perros-Guirec, Douarnenez and Boulogne-sur-Mer are "on the ground" there), and `cell_part` says where the answer was read.

A cell of the coast with no zone costs up to three requests more an hour: that no zone was found is remembered as long as the
answer of the node it was read with, while the nodes without a zone are otherwise kept five minutes. It is remembered only when that
node was asked in the same minute and says `confirmed_none`, so that an empty answer of a bad moment of VigiEau does not hide a zone for
an hour. When another client had the same node read earlier, nothing is remembered until that answer ends, and the nodes without a
zone are read every five minutes meanwhile. When the part of the cell cannot be read, or only an old answer without a zone stands in for it, a node on the ground keeps its answer, and a node in the water has none: it never says "no
restriction". (Replaced by the last amendment: no node keeps its answer then.)

Left as it is: a client that sends a cell of 0.01 degree, which mostly holds no other node of VigiEau's grid (the Android app; see the
next amendment), and a position sent without `cell`.

## Amendment (2026-12-27): the small cell of the Android app, on the coast

The app sends a cell of 0.01 degree, as the site does for a kept place. VigiEau's grid here is 0.02 degree: the position is read at the
nearest of its nodes, which may be in the water while the place is on the ground, and the small cell holds no other node to read
instead. On the coast, such a cell is therefore read at the nodes one step (0.02 degree, about 2 km) around the node already asked, by
the rule of the amendment above: three nodes at most, those on the ground first, the first in a zone is the answer, with `cell_part`,
which may lie outside the small cell. A cell on the ground of a country VigiEau does not cover (Monaco, as far as its
simplified border goes) borrows nothing. The avalanches
keep the cell as sent, and so does a node outside VigiEau's territories.

Around a node without any zone, what was found is remembered per node of VigiEau's grid, not per cell: two neighbours read every five
minutes cost five requests an hour together (36 when it was remembered per cell). As above, nothing is remembered when another client,
without `cell` or with one of 0.05, had the node read more than a minute before (37 requests that hour).

Read against VigiEau on 2026-12-27, at the town hall and at the point the site's search gives, for the 25 towns of the amendment
above: 41 of the 49 points were right before, 49 after. At the point of the search, the one the app keeps, four towns were wrong:
Perros-Guirec (alert), Roscoff, Douarnenez and Lorient (vigilance, which the app does not show: it speaks from an alert on). For 85
other towns, nearly all on the coast: 156 of 170 before, 167 after. The three left: Agde (two points), wrong before and after, and one
point of Port-Vendres, right before, wrong after. A place free of any restriction may read its neighbour's zone, as above.

## Amendment (2026-12-27): the ground of the coast leaves the budget to the others

VigiEau allows 300 requests in 15 minutes and this API sends 270 at most. On 2026-12-27, two minutes after a restart, a check of many
places used the 270 at once: with nothing in memory, the drought was gone for every place for 14 minutes. A place costs one request
when it is in a zone, two when it is in none, and up to five on the coast by the amendments above.

- **The requests around a node of the coast** are sent only while less than half of the budget is used. Past it the last zone held is
  given with its age; otherwise the drought is not known. When VigiEau does not answer at all, or the budget is
  used up, the last answer of a cell read whole is given with its age, "no restriction" included (24 hours at most for that one).
- **Ground that cannot be read is never "no restriction"**, whatever the reason and wherever the node is. Until now a node on the
  ground kept its answer, but the simplified borders put on the ground some nodes that are in the water (Cancale, Perros-Guirec).
- **One caller has 40 % of the budget** (108 requests in 15 minutes, 65 % before).

New places read one after the other before the drought is missing, with VigiEau simulated (`cell` of 0.05 and, on the coast, of 0.01):

| Places | Before | After |
|---|---:|---:|
| inland, in a zone | 270 | 270 |
| inland, in no zone | 135 | 135 |
| coast, a zone on the ground | 108 | 55, and the places inland still answer |
| coast, no zone | 56 | 28, and the places inland still answer |

Not taken: one confirmation of "no restriction" shared by the points of a department for a minute (about 200 places inland instead of
135). When VigiEau cannot read its own certifications it answers a point in a zone like a point in none; the shared confirmation would
then say "no restriction" there for an hour.

Left as it is: a restart still empties the memory, since the places asked are not written to disk (ADR 0099). A request without a
caller (a program on the same host) has no share, so it can still use up the budget.

## Amendment (2026-12-28): a node on the ground of a neighbour is read in its cell too

Point 3 takes the covered part of the cell for a node "outside VigiEau's territories", but the territories have a margin of 2 km. A node
in Belgium within that margin was asked to VigiEau as a place of France: it is in no zone, and asked again with a commune of the
department VigiEau can say "no restriction", which was then said of the French commune whose node it is. Counted offline with VigiEau simulated by the IGN's departments, among the 47 communes of France whose 0.05
degree node is abroad (every point of France in a zone, and "no restriction" for a point abroad asked with a commune, the worst case):

| | A zone | "No restriction", false | Not known |
|---|---:|---:|---:|
| before | 12 | 29 | 6 |
| with this amendment | 43 | 0 | 4 |

- **With a `cell` of 0.05, a node on the ground of a neighbour of metropolitan France is read in the covered part of its cell**, as one outside
  the margin, when the node VigiEau would be asked at is in no department of the IGN's. The bundled borders alone are not enough: they put
  abroad the nodes of 64 communes that are in France (Menton, Ferney-Voltaire), whose "no restriction" is right. Without a zone there the drought is not known. A cell of 0.01 holds no
  other node of VigiEau's grid and keeps its own answer, and so does a position sent without `cell`.
- **The nodes on French ground are asked first**, the nearest first, then those on the ground of a neighbour, the nearest to France first (the
  borders may be off), then those in the water. The cell of Halluin now needs one request; its two nearest nodes are in Belgium.

Left as it is: 49 communes can still be told "no restriction" wrongly with a `cell` of 0.05 (their node is in the water, or beside a border the
borders do not show), against 91 before; so can the six beaches of Cap-d'Ail and Èze whose node, off Monaco, had no answer until now. A `cell` of
0.01 is not changed inland. The four communes left (Saulnes, Biriatou, Latour-de-Carol, Biederthal) have no node of VigiEau's grid in the French part of their cell.
