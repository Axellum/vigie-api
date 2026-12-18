- **The regions of a grid cell**: a client that sends the node of its grid cell instead of its position says so with `cell`, the
  width of the cell in degrees, on `/v1/avalanches`, `/v1/drought` and `/v1/point` (ADR 0092). Avalanches then list in `cell_regions`
  the answer of every BRA massif and Euregio micro-region the cell touches, so that the client keeps the bulletin of its own region
  (Briançon is in the Queyras, the node of its cell in the Thabor). A node outside VigiEau's territories whose cell reaches into one is
  read on the covered part of the cell, at most three nodes, and the answer says where in `cell_part` (Halluin's node is in Belgium for
  the bundled borders, so its drought was missing). An answer without a zone is never taken as "nothing in force".
