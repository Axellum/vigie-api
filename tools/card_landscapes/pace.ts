// Whether the screen keeps up with a landscape that moves: a wall tablet of a few years may not, and the whole dashboard would then
// drag. The frames of the page are counted for a moment, now and then; the card is told once when two counts in a row are too low.
const COUNT_MS = 2000;
const EVERY_MS = 15_000;
/** The drawing asks for 30 frames a second: under this it is seen to jerk, and the page has no time left for a touch. */
const LEAST_FPS = 20;
/** Two frames farther apart than this: the page was hidden. That count says nothing (a screen that slow still gives a frame or two). */
const GAP_MS = 3000;

export function watchPace(slow: () => void): () => void {
  let frame = 0,
    timer: ReturnType<typeof setTimeout> | undefined,
    low = 0;
  const count = () => {
    let start = 0,
      last = 0,
      frames = 0;
    const step = (now: number) => {
      if (!start) start = now;
      else if (now - last > GAP_MS) return again(EVERY_MS);
      else frames++;
      last = now;
      if (now - start < COUNT_MS) {
        frame = requestAnimationFrame(step);
        return;
      }
      low = (frames * 1000) / (now - start) < LEAST_FPS ? low + 1 : 0;
      if (low >= 2) slow();
      else again(low ? 0 : EVERY_MS);
    };
    frame = requestAnimationFrame(step);
  };
  const again = (ms: number) => void (timer = setTimeout(count, ms));
  // The first moments are those of the loading.
  again(1500);
  return () => {
    cancelAnimationFrame(frame);
    clearTimeout(timer);
  };
}
