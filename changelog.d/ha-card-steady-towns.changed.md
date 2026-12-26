- **Home Assistant card**: on the Map page, the towns stay where they are when the map moves. Moving it no longer takes away towns
  that are still in view, coming closer only adds some, and going away takes each away once, without blinking. The name of a town is
  shown at once and its weather after, in the same pill. The card asks the integration for the summary of the towns whole
  (`vigie/card/towns_now`), once for every card of the page, so that a town the map comes to has its weather at once at "now"; nothing
  more is asked of the API. With an integration without this command, the card asks for the towns of each view, as before.
  A beach or a ski area comes in only when the towns leave it its room for half a zoom at least. The label of a surf spot stops at the left edge
  of the map instead of jumping to the right over the towns.
