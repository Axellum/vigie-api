- **Home Assistant, what the card keeps on disk**: each part has its own file in `.storage/`, written only when that part was read
  again, and without indentation; the weather of every 10 minutes no longer writes the spots, their verdicts and the Map page's
  overviews again (about 140 MB written a day before on a real Home Assistant, about 11 MB after, 13 MB more at most while a
  screen keeps showing the Map page). A copy written by the version before is read, and its parts written apart.
