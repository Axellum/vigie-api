- **Météo-France sources**: a new connection to the Météo-France portal (`public-api.meteofrance.fr`) that is turned away, or not open
  after 3 s, is now tried twice more before the read fails. The portal turned away up to a third of the new connections from the server
  of this API at times (measured on 2026-12-10), which failed vigilance, overseas vigilance, lightning and observation reads one by one
  and opened their circuits. Applies to every collector that calls the portal directly; the gateway collectors keep their own policy.
