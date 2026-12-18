- `GET /v1/towns/weather` lists 1,200 more places of the site's base map (ADR 0090, amendment): 3,832 rows, 3,600 nodes, 36 requests of 100
  places a read, 72 requests an hour at two reads an hour (48 before), under the same ceiling of 135. Every row of the list before is kept,
  unchanged. Replayed over the site's views, the share of pills whose cell is in the answer goes from 81 to 96 % in France, 94 to 99.8 % in
  Europe and 87 to 96 % in the world.
