- **Home Assistant card**: fitting the home page to the card no longer parses the whole page again. A head cut by a long
  name or a narrow card is drawn again alone, without the page under it; a page whose last drawing at this width had to be
  fitted again is measured with its drawings empty (an `<svg>` takes the same room whatever it holds), then laid down whole
  once. The same pixels.
