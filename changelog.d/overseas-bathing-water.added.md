- **The bathing water of the overseas departments** (`GET /v1/sea/places?type=bathing`): the monitored coastal bathing sites of
  Guadeloupe, Martinique, Guyane, La Réunion and Mayotte, with the class of their water over the four years 2021 to 2024, from the
  same file as metropolitan France ("Qualité des sites de baignade", TACCT, Licence Ouverte 2.0): 194 sites (87 in Guadeloupe,
  59 in Martinique, 8 in Guyane, 19 in La Réunion, 21 in Mayotte; 118 excellent, 41 good, 21 sufficient, 12 poor, 2 not classified),
  so the catalogue holds 4,265 places. They are the only places of the catalogue overseas. `tools/build_places.py --bathing-only`
  reads the bathing sites again and keeps every other place as it is.
