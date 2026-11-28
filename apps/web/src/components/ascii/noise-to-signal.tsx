"use client";

import { useEffect, useRef } from "react";
import { GLYPH_WIDTH, LINE_HEIGHT, NOISE, pick } from "./glyphs";

const COLS = 96;
const ROWS = 15;
const FRAME_MS = 60;

function smoothstep(edge0: number, edge1: number, x: number) {
  const t = Math.min(1, Math.max(0, (x - edge0) / (edge1 - edge0)));
  return t * t * (3 - 2 * t);
}

export function NoiseToSignal() {
  const ref = useRef<HTMLCanvasElement>(null);

  useEffect(() => {
    const canvas = ref.current;
    const context = canvas?.getContext("2d");
    if (!canvas || !context) return;

    const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const noiseRows = Array.from({ length: COLS }, () => [
      Math.random() * ROWS,
      Math.random() * ROWS,
    ]);
    let cellWidth = 0;
    let cellHeight = 0;
    let frame = 0;
    let lastDraw = 0;
    let visible = false;
    let stopped = false;

    const layout = () => {
      const ratio = window.devicePixelRatio;
      const fontSize = canvas.clientWidth / (COLS * GLYPH_WIDTH);
      cellWidth = fontSize * GLYPH_WIDTH;
      cellHeight = fontSize * LINE_HEIGHT;
      canvas.width = canvas.clientWidth * ratio;
      canvas.height = canvas.clientHeight * ratio;
      context.setTransform(ratio, 0, 0, ratio, 0, 0);
      context.font = `${fontSize}px ${getComputedStyle(document.body).fontFamily}`;
      context.textBaseline = "top";
    };

    const draw = (time: number) => {
      const styles = getComputedStyle(document.documentElement);
      const colors = ["--dim", "--fg", "--accent"].map((name) => styles.getPropertyValue(name));
      const phase = time / 900;
      const middle = (ROWS - 1) / 2;
      context.clearRect(0, 0, canvas.clientWidth, canvas.clientHeight);

      for (let col = 0; col < COLS; col++) {
        const order = smoothstep(0.15, 0.85, col / (COLS - 1));
        const amplitude = middle * 0.85;
        const strand = Math.sin(col * 0.2 - phase) * amplitude;
        [middle + strand, middle - strand].forEach((signalRow, strandIndex) => {
          const noise = noiseRows[col];
          if (Math.random() < 0.08) noise[strandIndex] = Math.random() * ROWS;
          const row = noise[strandIndex] + (signalRow - noise[strandIndex]) * order;
          const char = order < 0.4 ? pick(NOISE) : order < 0.75 ? pick(".:+") : "o";
          context.fillStyle = colors[order < 0.5 ? 0 : order < 0.9 ? 1 : 2];
          context.fillText(char, col * cellWidth, Math.round(row) * cellHeight);
        });
        if (Math.random() < (1 - order) * 0.35) {
          context.fillStyle = colors[0];
          context.fillText(pick(NOISE), col * cellWidth, Math.floor(Math.random() * ROWS) * cellHeight);
        }
      }
    };

    const loop = (time: number) => {
      if (time - lastDraw >= FRAME_MS) {
        lastDraw = time;
        draw(time);
      }
      frame = visible ? requestAnimationFrame(loop) : 0;
    };

    const observer = new IntersectionObserver(([entry]) => {
      visible = entry.isIntersecting;
      if (visible && frame === 0 && !reducedMotion) frame = requestAnimationFrame(loop);
    });

    const onResize = () => {
      layout();
      draw(performance.now());
    };

    document.fonts.ready.then(() => {
      if (stopped) return;
      layout();
      draw(0);
      observer.observe(canvas);
    });
    window.addEventListener("resize", onResize);
    return () => {
      stopped = true;
      observer.disconnect();
      cancelAnimationFrame(frame);
      window.removeEventListener("resize", onResize);
    };
  }, []);

  return (
    <canvas
      ref={ref}
      aria-hidden
      className="block w-full"
      style={{ aspectRatio: `${COLS * GLYPH_WIDTH} / ${ROWS * LINE_HEIGHT}` }}
    />
  );
}
