- **Home Assistant card, the browser's storage no longer fills up**: the card kept the last answer of each request in the
  browser's storage for good, so each point picked on the Map page added some 62,000 characters and the storage was full at the
  80th point, for Home Assistant and the other cards too. It now keeps its 12 latest answers and 1,000,000 characters at most,
  removes those too old to be drawn when it loads, and touches no other key.
