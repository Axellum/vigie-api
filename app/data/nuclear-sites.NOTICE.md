# Notice: `nuclear-sites.json`

The 29 French nuclear sites the ASNR's notices of incidents are matched to (`GET /v1/nuclear/notices`, ADR 0079): an identifier, a name, one position, the names the ASNR writes in its texts (`aliases`) and the source of the position (`position_source`). Built once, by hand, by `tools/build_nuclear_sites.py` on the date in `built`; nothing is read from the Internet at run time.

| | |
| --- | --- |
| **Licences** | **Licence Ouverte / Open Licence 2.0 (Etalab)** for EDF's data: <https://www.etalab.gouv.fr/licence-ouverte-open-licence/>; **CC0 1.0** for Wikidata's: <https://creativecommons.org/publicdomain/zero/1.0/> |
| **Sources** | EDF, "Centrales de production nucléaire d'EDF SA", <https://opendata.edf.fr/datasets/centrales-de-production-nucleaire-edf> (the dataset is also on data.gouv.fr, licence `lov2`; field `Point gps (wsg84)`, the first row of each plant; consolidated at 2025-12-31 as the dataset says): 18 sites. Wikidata, property `P625` (coordinate location) of the items named in `position_source`: 11 sites |
| **What was taken** | The position of each plant (EDF) and of each other site (Wikidata), rounded to 4 decimals (about 10 m) |
| **What was added** | The identifier, the name as the ASNR writes it, and the aliases (ours, from the ASNR's texts read on 2026-12-01) |
| **What it is not** | One point per site, not its fence; how far it is from the centre of a large site was not measured. A notice that names a site by the name of the list is placed at that point, whatever the installation of the site it concerns. Wikidata is edited by volunteers and is **not** an official source: the item of each position is kept to be checked there. Sites the table does not hold (a Framatome or Orano factory, a medical or industrial radiography company, Ionisos...) are not placed |
| **Endorsement** | None. EDF, Wikimedia and the ASNR did not build, verify or endorse this file |
