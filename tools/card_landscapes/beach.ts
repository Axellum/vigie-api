// The beaches of the card's Sea page, drawn by the engine of the website (vigie-web `src/lib/scene/`): what the card asks of it, in
// the words of the card's own data. Built by `tools/build_card_landscapes.mjs`.
import { beachKindOf, type BeachOfKind } from '#scene/beachKinds';
import { BEACHES, type BeachOf } from '#scene/beaches';
import { playBeach, type BeachAsk } from '#scene/beachStage';
import { canShow } from '#scene/canShow';
import { weatherOf } from '#scene/light';
import { watchPace } from './pace';

interface Site {
  /** The bathing site of the beach, by its id in the API's catalogue; null when it has none. */
  bathing: string | null;
  name: string | null;
  lat: number;
  lon: number;
}
interface Hour {
  /** The instant drawn (epoch seconds) and the offset of the place from UTC (s). */
  t: number;
  offsetS: number;
  code: number;
  mm: number | null;
  windKmh: number | null;
  /** The waves of the hour; null when they are not known: the sea is then drawn calm. */
  waveM: number | null;
  periodS: number | null;
}

/**
 * The drawing of a beach: its own, or that of the same sand beside it; else a made-up one (`made`), by its latitude and its name. The
 * website also gives a beach in a town a made-up town: the card does not know the towns, and draws the plain sand there.
 */
export function sceneOf(site: Site) {
  const own = BEACHES.find(
    (b) => site.bathing != null && (b.places.includes(site.bathing) || b.beside?.same?.includes(site.bathing))
  );
  const scene: BeachOf | BeachOfKind = own ?? { kind: beachKindOf(site, []), lat: site.lat, lon: site.lon };
  // Whose the land is: a beach put together by hand has only its shore from a map.
  const credits = !own ? [] : own.composed ? ['IGN'] : ['IGN', 'NASA SRTM'];
  return { scene, made: !own, runs: false, credits };
}
const askOf = (h: Hour): BeachAsk => ({
  t: h.t,
  offsetS: h.offsetS,
  weather: weatherOf(h),
  waveM: h.waveM,
  periodS: h.periodS
});

/** Opens a drawing on a canvas; `still`: nothing moves. `slow`: the screen does not keep up with it. */
export async function open(
  canvas: HTMLCanvasElement,
  { scene }: ReturnType<typeof sceneOf>,
  still: boolean,
  on: { painted: () => void; failed: (error: unknown) => void; slow: () => void }
) {
  if (!canShow()) throw new Error('This browser cannot draw a landscape');
  const player = await playBeach(canvas, scene, still, on);
  const rest = still ? () => {} : watchPace(on.slow);
  return { show: (hour: Hour) => player.show(askOf(hour)), close: () => (rest(), player.close()) };
}
