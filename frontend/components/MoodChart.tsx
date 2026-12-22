"use client";

import { useEffect, useRef, useState } from "react";
import { day, shortDay } from "@/lib/dates";
import { MOODS } from "@/lib/moods";

const DAYS = 30;
const HEIGHT = 210;
const LEFT = 54;
const RIGHT = 16;
const TOP = 14;
const BOTTOM = 30;
const MS_A_DAY = 86_400_000;

/** Check-ins from the last 30 days. Days without one leave a gap. */
export function MoodChart({ today, days }: { today: string; days: { date: string; mood: number }[] }) {
  const box = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(640);
  const [active, setActive] = useState<number | null>(null);

  useEffect(() => {
    if (!box.current) return;
    const watch = new ResizeObserver(([entry]) => setWidth(entry.contentRect.width));
    watch.observe(box.current);
    return () => watch.disconnect();
  }, []);

  const last = day(today).getTime();
  const slot = (width - LEFT - RIGHT) / (DAYS - 1);
  const points = days.map((d) => {
    const back = Math.round((last - day(d.date).getTime()) / MS_A_DAY);
    return { ...d, back, x: width - RIGHT - back * slot, y: TOP + ((5 - d.mood) / 4) * (HEIGHT - TOP - BOTTOM) };
  });
  // Only neighbouring days are joined, so the line never invents a check-in.
  const line = points
    .map((p, i) => `${i > 0 && points[i - 1].back - p.back === 1 ? "L" : "M"}${p.x.toFixed(1)} ${p.y.toFixed(1)}`)
    .join("");
  const ticks = (width < 460 ? [29, 15, 0] : [29, 22, 15, 8, 0]).map((back) => ({ back, x: width - RIGHT - back * slot }));
  const shown = active === null ? null : points[active];

  function nearest(event: React.PointerEvent) {
    const x = event.clientX - event.currentTarget.getBoundingClientRect().left;
    setActive(points.reduce((best, p, i) => (Math.abs(p.x - x) < Math.abs(points[best].x - x) ? i : best), 0));
  }

  return (
    <div className="chart" ref={box}>
      <svg width={width} height={HEIGHT} role="group" aria-label="Mood over the last 30 days"
        onPointerMove={nearest} onPointerLeave={() => setActive(null)}>
        {MOODS.map((name, i) => {
          const y = TOP + ((4 - i) / 4) * (HEIGHT - TOP - BOTTOM);
          return (
            <g key={name}>
              <line className="grid" x1={LEFT} x2={width - RIGHT} y1={y} y2={y} />
              <text x={0} y={y + 5}>{name}</text>
            </g>
          );
        })}
        {ticks.map(({ back, x }) => (
          <text key={back} x={x} y={HEIGHT - 6} textAnchor={back === 0 ? "end" : back === 29 ? "start" : "middle"}>
            {back === 0 ? "Today" : shortDay(new Date(last - back * MS_A_DAY))}
          </text>
        ))}
        {shown && <line className="cross" x1={shown.x} x2={shown.x} y1={TOP} y2={HEIGHT - BOTTOM} />}
        <path className="series" d={line} />
        {points.map((p, i) => (
          <circle key={p.date} className="dot" cx={p.x} cy={p.y} r={active === i ? 7 : 5} tabIndex={0} role="img"
            aria-label={`${shortDay(day(p.date))}: ${MOODS[p.mood - 1]}`}
            onFocus={() => setActive(i)} onBlur={() => setActive(null)} />
        ))}
      </svg>
      {shown && (
        <p className="tip" style={{ left: Math.min(Math.max(shown.x, 50), width - 50), top: shown.y }}>
          <strong>{MOODS[shown.mood - 1]}</strong> {shortDay(day(shown.date))}
        </p>
      )}
    </div>
  );
}
