"use client";

import { useEffect, useRef } from "react";
import { thread } from "@/lib/thread";

type Props = {
  /** 1 is a knot, 0 is two calm lines. Changes are eased. */
  tangle: number;
  /** Where to ease from on first draw. */
  from?: number;
  level?: (who: "you" | "agent") => number;
  thinking?: boolean;
  className?: string;
};

const silent = () => 0;

/** Two threads, one for each side of the conversation. The one who is speaking trembles with their voice. */
export function Threads({ tangle, from = tangle, level = silent, thinking = false, className = "" }: Props) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const now = useRef({ tangle: from, you: 0, agent: 0 });
  const target = useRef({ tangle, level, thinking });

  useEffect(() => {
    target.current = { tangle, level, thinking };
  }, [tangle, level, thinking]);

  useEffect(() => {
    const element = canvas.current;
    const pen = element?.getContext("2d");
    if (!element || !pen) return;
    const still = matchMedia("(prefers-reduced-motion: reduce)");
    let width = 0;
    let height = 0;
    let frame = 0;

    const draw = (ms: number) => {
      const goal = target.current;
      const state = now.current;
      const time = still.matches ? 0 : ms / 1000;
      state.tangle = still.matches ? goal.tangle : state.tangle + (goal.tangle - state.tangle) * 0.018;
      for (const who of ["you", "agent"] as const) {
        const next = still.matches ? 0 : goal.level(who);
        state[who] += (next - state[who]) * (next > state[who] ? 0.4 : 0.1);
      }
      const style = getComputedStyle(element);
      pen.clearRect(0, 0, width, height);
      pen.lineCap = pen.lineJoin = "round";
      (["you", "agent"] as const).forEach((who, strand) => {
        const voice = state[who] + (goal.thinking && who === "agent" ? 0.08 : 0);
        const points = thread({ width, height, strand, time, voice, tangle: state.tangle });
        pen.beginPath();
        pen.moveTo(...points[0]);
        for (let i = 1; i < points.length - 1; i++) {
          const [x, y] = points[i];
          const [nx, ny] = points[i + 1];
          pen.quadraticCurveTo(x, y, (x + nx) / 2, (y + ny) / 2);
        }
        pen.lineTo(...points[points.length - 1]);
        pen.lineWidth = 3.5 + state[who] * 2.5;
        pen.strokeStyle = style.getPropertyValue(`--${who}`);
        pen.stroke();
      });
      if (!still.matches) frame = requestAnimationFrame(draw);
    };

    const fit = new ResizeObserver(() => {
      const scale = devicePixelRatio;
      width = element.clientWidth;
      height = element.clientHeight;
      element.width = width * scale;
      element.height = height * scale;
      pen.setTransform(scale, 0, 0, scale, 0, 0);
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(draw);
    });
    fit.observe(element);
    return () => {
      fit.disconnect();
      cancelAnimationFrame(frame);
    };
  }, []);

  return <canvas ref={canvas} className={`threads ${className}`} aria-hidden="true" />;
}
