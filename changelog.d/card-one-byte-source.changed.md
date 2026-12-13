- **Home Assistant card**: `vigie-card.js` is written in Latin-1 only, every other character as its `\uXXXX` escape, the
  same on screen: a browser then keeps its source on one byte a character, 0.68 MB in place of 1.36 MB in each tab that
  shows the card (memory dump of Chromium).
