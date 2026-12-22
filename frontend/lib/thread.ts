/** The thread that runs through the app: tangled at 1, a calm line at 0. */
type Shape = {
  width: number;
  height: number;
  tangle: number;
  /** Which thread; each takes its own way through the knot. */
  strand?: number;
  time?: number;
  /** Loudness from 0 to 1. */
  voice?: number;
  points?: number;
};

const smooth = (x: number) => {
  const t = Math.min(1, Math.max(0, x));
  return t * t * (3 - 2 * t);
};

export function thread({ width, height, tangle, strand = 0, time = 0, voice = 0, points = 220 }: Shape) {
  const path: [number, number][] = [];
  const side = strand ? 1 : -1;
  const radius = Math.min(height * 0.44, width * 0.3);
  for (let i = 0; i <= points; i++) {
    const u = i / points;
    const middle = smooth(u / 0.3) * smooth((1 - u) / 0.3);
    const lineX = u * width;
    const lineY =
      height / 2 + side * height * 0.07 * (1 - tangle) + Math.sin(u * 7 + time * 0.5 + strand * 2.2) * height * 0.05;
    const a = u * Math.PI * 9 + strand * 1.9;
    const drift = time * 0.12;
    const knotX = width / 2 + radius * (0.66 * Math.sin(a + drift) + 0.42 * Math.sin(a * 0.43 + 1.3 + strand));
    const knotY = height / 2 + radius * (0.6 * Math.cos(a * 0.77 + strand) + 0.38 * Math.sin(a * 1.31 - drift));
    const pull = middle * tangle;
    // Sideways first on the way out of the knot, so a loose thread has no sharp turns.
    const pullX = middle * tangle ** 1.7;
    const shake = voice * middle * height * 0.13 * Math.sin(u * 46 - time * 13) * (0.6 + 0.4 * Math.sin(u * 17 + time * 5));
    path.push([lineX + (knotX - lineX) * pullX, lineY + (knotY - lineY) * pull + shake]);
  }
  return path;
}

export function svgPath(shape: Shape) {
  return thread({ points: 90, ...shape })
    .map(([x, y], i) => `${i ? "L" : "M"}${x.toFixed(1)} ${y.toFixed(1)}`)
    .join("");
}
