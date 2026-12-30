// The mountains of the card's Mountain page, drawn by the engine of the website (vigie-web `src/lib/scene/`): what the card asks of
// it, in the words of the card's own data. Built by `tools/build_card_landscapes.mjs`.
import { mountainFall, type EndHour, type MountainEnds } from '#lib/mountainEnds';
import { canShow } from '#scene/canShow';
import { weatherOf, withFall } from '#scene/light';
import { mountainKindOf, snowOnKind, type MountainOfKind } from '#scene/mountainKinds';
import { playMountain, type MountainAsk } from '#scene/mountainStage';
import { sceneOf as drawnOf, type SceneOf } from '#scene/scenes';
import { watchPace } from './pace';

interface Area {
  /** The ski area, by its id in the API's catalogue; null when the station has none. */
  id: string | null;
  country: string | null;
  lat: number;
  lon: number;
  footM: number | null;
  topM: number | null;
}
interface End extends EndHour {
  windKmh: number | null;
}
interface Hour {
  /** The instant drawn (epoch seconds) and the offset of the place from UTC (s). */
  t: number;
  offsetS: number;
  top: End | null;
  foot: End | null;
  isoM: number | null;
  /** The lowest altitude of the area the snow model gives some snow at (m); null when there is none, or when it is not known. */
  snowFromM: number | null;
}

/** The drawing of a ski area: its own, else a made-up one (`made`) in France; null elsewhere, where the snow is not known. */
export function sceneOf(area: Area) {
  const own = area.id ? drawnOf(area.id) : undefined;
  const scene: SceneOf | MountainOfKind | undefined = own ?? mountainKindOf(area);
  return scene ? { scene, area, made: !own, runs: !!own?.runs, credits: own ? ['IGN'] : [] } : null;
}

type Drawing = NonNullable<ReturnType<typeof sceneOf>>;
function askOf({ scene, area }: Drawing, h: Hour): MountainAsk {
  const made = 'kind' in scene,
    { footM, topM } = area,
    // The village is at the foot: its sky is the one read there.
    here = h.foot ?? h.top!;
  let weather = weatherOf({ code: here.weatherCode, mm: here.precipMm, windKmh: here.windKmh });
  if (!made && h.top && h.foot && footM != null && topM != null && topM > footM) {
    const ends: MountainEnds = {
      footM,
      topM,
      readFootM: footM,
      readTopM: topM,
      hours: [{ t: h.t, top: h.top, foot: h.foot, isoM: h.isoM }]
    };
    const fall = mountainFall('en', ends, h.t, here.weatherCode, scene.village.altitudeM);
    if (fall) weather = withFall(weather, fall);
  }
  const snowFromM = h.snowFromM == null ? null : made ? snowOnKind(scene.kind, area, h.snowFromM) : h.snowFromM;
  return { t: h.t, offsetS: h.offsetS, weather, snowFromM };
}

/** Opens a drawing on a canvas; `still`: nothing moves. `slow`: the screen does not keep up with it. */
export async function open(
  canvas: HTMLCanvasElement,
  drawing: Drawing,
  still: boolean,
  on: { painted: () => void; failed: (error: unknown) => void; slow: () => void }
) {
  if (!canShow()) throw new Error('This browser cannot draw a landscape');
  const player = await playMountain(canvas, drawing.scene, still, on);
  const rest = still ? () => {} : watchPace(on.slow);
  return { show: (hour: Hour) => player.show(askOf(drawing, hour)), close: () => (rest(), player.close()) };
}
