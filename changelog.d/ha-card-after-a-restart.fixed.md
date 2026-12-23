- **Home Assistant card, after a restart**: a dashboard left open while Home Assistant restarts fills by itself a few seconds after it
  is back (it could stay without data for 5 minutes, and leave out the Map page or its layers until the page was loaded again): what
  is refused while the integration is not there yet is asked again after 5 seconds, then less and less often. The forecast of a
  weather entity is followed again too, and a card taken away while it asks for it no longer leaves that subscription behind.
