- **Home Assistant integration, the rain of now every 5 minutes**: where the rain is given by 5 minutes (metropolitan France,
  Martinique, Guadeloupe), the entry reads `/v1/rain/soon` at 3 min 30 s past each 5-minute boundary, just after each image of
  Météo-France's radar is out, and its rain sensor, its "it is raining" (`wet_now`) and the condition of its weather entity
  follow it; `/v1/point` is still read every 10 minutes. Read every 10 minutes at any minute, a shower of 5 or 10 minutes was
  shown after it had passed. The weather code is set from the radar as the API sets it (`custom_components/vigie/rain_now.py`,
  checked against the API's rule by its own tests). One more small request every 5 minutes per entry.
