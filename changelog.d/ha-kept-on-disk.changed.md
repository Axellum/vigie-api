- **Home Assistant, after a restart**: the weather of the place, the tide, the normals, the spots and their verdicts, the Map
  page's overviews, the places of the coast and the towns' weather are kept on disk with the time each was read, and served at
  once after a restart of Home Assistant, then read again in the background; the entry no longer waits for the weather when
  the copy is less than an hour old. The places of the coast are served from the copy while they are read again each day.
