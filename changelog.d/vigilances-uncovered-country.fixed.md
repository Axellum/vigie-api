- **Vigilances**: `?country=` for a country with no source (Turkey, Morocco, Japan...) answers like a position in it, with the
  reason in `uncovered` (its `reason_code`) and `note`, instead of a 404; a code that is no country is still a 404. A service of
  the WMO registry that cannot be read says its own failure in `coverage` (a bot-detection challenge, a server that takes no
  connection) instead of the last error of another service.
