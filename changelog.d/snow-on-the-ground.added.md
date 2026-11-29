- **The snow on the ground from the base to the top** (ADR 0053): `GET /v1/snow/depth` gives, for a position in the 35 French massifs of
  the avalanche bulletins, the depth of Météo-France's snow model at the top, every 300 m between and at the base (flat ground, the day
  before), and the newest measure of the nearest snow station of Météo-France's network. Two open files of data.gouv.fr (Licence Ouverte
  2.0), read conditionally. The Mountain page of the Home Assistant card draws it as one bar per altitude on a fixed scale of 2 m (the
  next whole metre when deeper), the measure in blue at its own altitude.
