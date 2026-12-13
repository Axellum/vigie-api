- **Home Assistant card, Mountain page**: a station no longer needs its altitudes typed. Left empty, they are those of its ski
  area (`GET /v1/ski/areas`): the one chosen in the editor, else the one of its name (a slip of typing allowed: "coterets" is
  Cauterets), else the one it stands in; the highest end of its lifts is the top, the lowest the base. An altitude typed still
  wins. The editor lists the areas within 30 km of the position and says what an empty box takes; the page names the area and
  credits its sources. New command `vigie/card/ski_areas`; `top_m` of `vigie/card/mountain` is now optional.
