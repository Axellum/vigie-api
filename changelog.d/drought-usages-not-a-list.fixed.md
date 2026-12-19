- **Drought restrictions, the first answer kept when the second is malformed**: a zone whose `usages` is given but is not a list
  is now a malformed VigiEau answer (`ValueError`), so the request asked again with the commune keeps the first answer instead
  of failing with a `TypeError` and leaving the point without a drought block.
