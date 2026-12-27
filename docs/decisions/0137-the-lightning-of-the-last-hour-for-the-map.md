# 0137. The lightning of the last hour, for the map

- Status: proposed (off by default; turning it on is the owner's choice)
- Date: 2026-12-27
- Relates to: [ADR 0001](0001-two-repos-no-fabricated-data-frame-format.md), [ADR 0064](0064-lightning-seen-by-meteosat-read-in-shadow.md)

## Context

The flashes Meteosat sees over France and around have been read from the DWD every five minutes since 2026-12-23, and served by no route (ADR 0064). Three ways to
draw them on the map of the site were prepared: points that fade with their age, areas of storm, or both. The one to build is not chosen. All three need the same
thing: where, how long ago, and how sure we are to know.

What the 810 reads stored between 2026-12-23 and 26 say of the source: at any moment, the newest image read was 3.8 minutes old half of the time, less than 7.6 minutes
95 % of the time, less than 11.8 minutes 99 % of the time, and 19.1 minutes at worst. These days were quiet (13 flashes in all): **a day of big storms has not been seen yet**.

## Decision

1. `GET /v1/lightning/recent` gives the flashes of the last 60 minutes in the whole area that is read: longitude, latitude, age, and radius in whole km, rounded
   up (no part of the flash is farther). The same answer for everyone: no position is asked.
2. **It asks nothing of the source.** The reader of ADR 0064 keeps in memory what it has just read; the requests to the DWD are the same, on or off.
3. **What is not known is never told as a quiet sky.** `flashes` is a list only when an image was read and is 20 minutes old at most; an empty list then says that it
   shows none. Otherwise `flashes` is null, `status` is `unknown`, and `reason` says why: nothing read yet, a long answer still being read, a source that does not
   answer, or one that answers with an old image.
4. Above 10 minutes the answer is `late`: the flashes are given, with the delay. 10 and 20 minutes are ours: about the 99th centile and the worst of the reads above.
5. **Each flash is moved 8.9 km to the south and 3.1 km to the west**, and the answer says so (`shift_km`). The satellite sees the top of the cloud from the south, so a
   storm appears north of its rain. The shift is the one that brings the flashes closest to the European radar composite on 2025-08-27 and on 2026-08-24, the same on
   both days. It was measured on the images of EUMETView, where the flashes of the DWD fall too (ADR 0064). It is a mean: a cloud lower or higher needs less or more.
   What is stored is not moved.
6. One flash at most, the newest, for each square of about 3 km and each quarter of an hour: the source gives the same flash at several times, and a flash is about
   6 km in radius, so no storm is lost, but a wider flash of the same square can be left out for a newer one.
7. **Two switches**: `VIGIE_LIGHTNING=1` serves what `VIGIE_LIGHTNING_SHADOW=1` reads. The first alone does nothing and says so in the log. Off, the route does not exist:
   its address answers 404, and the OpenAPI document and the lists of the sources do not change by a byte. On, the source is in the public lists.
8. The credit is in the answer: the source note of the DWD and the attribution of EUMETSAT, both CC BY 4.0.

## Consequences

- Measured on a PC, on the last hour of the evening of 2026-06-28 (to 18:00 UTC): 8,925 flashes read, 4,016 given, 90 KB, **31 KB compressed**, 10 to 14 ms to make (44 at most), in a thread, once every
  30 seconds at most however many ask. On 2026-08-24, the busiest hour found: 5,991 given, 45 KB compressed, 15 to 22 ms. A quiet sky: 0.4 KB. **These two hours were made again
  from the images of EUMETView**, over an area a little smaller, the DWD keeping 72 hours only: the number and the places are close to the real ones, not the same.
  Not measured on the server.
- **One case of point 3 is not seen by the API.** The source answers "nothing", without an error, to a filter whose latitude and longitude are the other way round. If it
  changed that order one day, the answers would be empty and the image recent: a quiet sky that is not one. The weekly check of the sources
  (`tools/check_live_feeds.py`) looks for it: it asks for a small box around the newest flash of the layer, which has to be found.
- After a start, the last hour is read again: the answer is `unknown` for the few seconds or tens of seconds of the first read.
- A client adds to the ages the time since it got the answer, and stops showing "no lightning" when it can no longer read this route.
- The satellite misses some flashes, by day above all: a page should say "no lightning seen", not "no storm".
- A distance from a place should stay rough ("very near", "about 20 km"): the size of a flash and the error on its place are of several km.

## Not chosen

- **Areas of storm worked out here**: they can be drawn from these points; to be decided with the drawing.
- **A box or a place in the request**: one answer for each view, for a saving that the compressed size does not call for.
- **The flashes as map tiles**: hundreds of requests for one small list.
