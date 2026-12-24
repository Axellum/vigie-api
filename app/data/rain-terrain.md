# `rain-terrain.npz`: the height of the ground and the sea, over France and around

Notice of the grid read by `app/services/rain_aloft.py` (ADR 0114). 40 to 53 N, 8 W to 12 E, one cell for 0.02 degree, first row in the south, the middle
of a cell half a step from its corner.

- `height_m` (int16): mean height of the cell, in metres;
- `sea` (uint8): part of the cell in the sea, in 250ths (lakes and rivers are not the sea).

**Source.** Copernicus DEM GLO-90, its heights and its water mask (value 1, ocean), read on 2026-12-23 in the public copy
`copernicus-dem-90m.s3.amazonaws.com`, averaged by Vigie. A tile that does not exist there (45 of 260) is open sea. It is a surface model: trees and buildings are in it.

**Notice asked for by the licence.** This grid was produced using Copernicus WorldDEM-90 © DLR e.V. 2010-2014 and © Airbus Defence and Space GmbH 2014-2018 provided under COPERNICUS by the European Union and ESA; all rights reserved. The organisations in charge of the Copernicus programme by law or by delegation do not incur any liability for any use of the Copernicus WorldDEM-90.

It feeds a calculation. It is not served, and not fit for reading the height of a place.
