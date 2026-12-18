- **Drought**: an answer of VigiEau read in part no longer reads "no restriction". With no zone, a point is `confirmed_none`
  (`restrictions_in_force: false`) only when VigiEau says `confirmed_none` for each of the three water types; an answer that leaves a
  type out, or says `available` for a type with no zone of it, is now `unavailable`, and a type left out is listed `unavailable` in
  `availability`, so that a client that tells the types one by one never says "none" for it. A point whose grid node is in another
  department (Ivry-sur-Seine, in the 94, has its node in Paris) is no longer asked again with a commune of the node's department, and
  keeps its own cache entry, so a confirmation read for one department is never served to a point of another.
