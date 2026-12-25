# The learned rain: one real moment, and what the learning's own code says of it

`reference.npz`: 2024-01-02 at 06:30 UTC, 265 rain gauges of south-west France.

- `radar`: the 52 inputs the gateway works out from the radar images (`station`, `lat`, `lon`, `alt_m`: the gauges);
- `ground_*`: what the stations had measured (five 6-minute rains, newest first; temperature, humidity and wind of the hour);
- `expected_inputs`, `expected_chances`: the 16 other inputs worked out by SciPy, and the four probabilities given by scikit-learn, the
  two libraries the trees were learned with. `expected_without_air`: the same probabilities when no station gives the air.

Measures of Météo-France (Licence Ouverte 2.0), read on 2026-12-23 on data.gouv.fr. The radar inputs come from MLCast's copy of
Météo-France's mosaic (`FR-MF-prate` v0.1.0, CC-BY-4.0, https://github.com/mlcast-community).

`reference-aloft.npz`: the same moment for the second calculation (ADR 0114). `gfs`: the fourteen fields of NOAA's GFS around these gauges, from `corner` (row and
column of the grid of `rain_aloft.py`); `expected_inputs`: the 34 inputs as the learning had them; `expected_chances`: the probabilities given by scikit-learn.

`reference-forecasts.npz`: 400 cases drawn from the learning of the calculation told of two rain forecasts (ADR 0115). `inputs`: the 37 inputs of `rain_forecasts.py`, without
the place nor the hour; `expected_chances`: the probabilities given by scikit-learn.

`reference-together.npz`, for the calculation told of everything at once (ADR 0117). `moment_change`: the 12 numbers of the gateway at the moment above, worked out by SciPy; `moment_chances`: the four
probabilities of the first step there. Then 400 cases drawn from the learning of the second step, without the place nor the hour. `inputs`: the 114 inputs of the first step (68, 34 and 12); `age_s`, `french`, `german`: the age
of the forecasts and what they say around the place; `expected_first`, `expected`: the probabilities of the two steps. All of them given by scikit-learn.

`reference-six-hours.npz`, for the chances from 90 minutes to 6 hours (ADR 0118): for each of the five windows, 60 cases drawn from the learning, fifteen of them among the wettest. `inputs_<window>`: the inputs of
`rain_six_hours.py`, without the name nor the position of the gauge; `expected_<window>`: the probabilities given by scikit-learn.
