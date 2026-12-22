import { svgPath } from "@/lib/thread";

/** A small knot. Mood 1 is a tight tangle, 5 is a clear line. */
export function Knot({ mood, width = 76, height = 48 }: { mood: number; width?: number; height?: number }) {
  const tangle = [1, 0.62, 0.36, 0.16, 0][mood - 1];
  return (
    <svg className="knot" width={width} height={height} viewBox={`0 0 ${width} ${height}`} aria-hidden="true">
      <path d={svgPath({ width, height, tangle, strand: 0, points: 110 })} />
    </svg>
  );
}
