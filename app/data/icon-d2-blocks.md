# `icon-d2-blocks.npz`: which cells of ICON-D2 make each block over France

Notice of the table read by `blocks_of_icon` in `app/services/rain_forecasts.py` (ADR 0115). The model's own grid is made of triangles of about 2 km; the
calculation works on blocks of 0.04 degree, 263 rows from 41.015 N northward, 413 columns from 5.985 W eastward.

- `steps` (int32, 3 x 108,619): for each block, the numbers of the three cells nearest to its centre, in the order of the DWD's files. They are written as the
  difference from one block to the next, which takes less room: add them up along the row to have the numbers. `-1`: the model does not cover the block.

**Source.** The latitude and the longitude of the 542,040 cells (`CLAT`, `CLON`) and their empty edge, read on 2026-12-24 on `opendata.dwd.de`, ICON-D2-RUC, grid
`c6b12daa-91ad-6404-5b26-c1b6452a2a20`. Deutscher Wetterdienst, CC BY 4.0 (https://www.dwd.de/EN/service/legal_notice/legal_notice.html); the choice of the cells is
Vigie's. A file on another grid is refused by `app/collectors/dwd_rain_forecast.py`: this table would have to be made again.

54 % of the blocks are covered. Outside: the sea beyond the Channel coast, Brittany, most of the Atlantic coast, the foot of the Pyrenees, the Mediterranean shore in part,
Corsica, and the countries around; about one public rain gauge in five.
