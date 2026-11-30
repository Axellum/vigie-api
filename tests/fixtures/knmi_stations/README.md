# KNMI Open Data API recorded answers

Read on 2026-11-30 at 11:17 UTC with a registered key (the key is in none of these files):

- `listing.json`: `https://api.dataplatform.knmi.nl/open-data/v1/datasets/10-minute-in-situ-meteorological-observations/versions/1.0/files?maxKeys=1&orderBy=created&sorting=desc`, as sent
  but for its `nextPageToken` (the opaque token of the next page, never read), replaced by `page-token-removed`: the secret scan takes it for a key;
- `url.json`: `.../files/KMDS__OPER_P___10M_OBS_L2_202611301110.nc/url`, as sent but for its `temporaryDownloadUrl`, whose query (the signature, a token and the
  user of the key) is replaced by `signature-removed`;
- `KMDS__OPER_P___10M_OBS_L2_202611301110.nc`: the file itself (NetCDF-4, 156,247 bytes, unchanged): 58 stations at 11:10 UTC, 57 with a 10-minute mean wind.

KNMI, CC BY 4.0 (https://dataplatform.knmi.nl/dataset/10-minute-in-situ-meteorological-observations-1-0).

What the tests rely on:

- `Saba Airport` (78871, the Caribbean Netherlands): 33.3 km/h mean, gust 40.4 km/h, from 103 degrees, 31 m;
- `A12-CPP` (06205, a North Sea platform): a wind and no direction;
- one station of the file has no mean wind (`NaN`): left out.
