"use client";

import { useEffect, useRef } from "react";
import { LINE_HEIGHT } from "./glyphs";

const RAMP = " .:-=+*#%";
const FONT_SIZE = 16;
const CELL_HEIGHT = FONT_SIZE * LINE_HEIGHT;
const FRAME_MS = 50;
const GLOW_RADIUS = 6;
const READING_HALF_COLS = 50;
const EDGE_FADE_COLS = 14;

function wave(col: number, row: number, t: number) {
  const value =
    (Math.sin(col * 0.09 + t * 0.6) +
      Math.sin(row * 0.17 - t * 0.4) +
      Math.sin(col * 0.04 + row * 0.08 + t * 0.25)) /
    3;
  return Math.max(0, (value + 1) / 2 - 0.55) / 0.45;
}

function cellChar(
  col: number,
  row: number,
  t: number,
  busy: number,
  pointerCol: number,
  pointerRow: number,
) {
  // Cells are about twice as tall as they are wide, so halve the column distance for a round glow.
  const distance = Math.hypot((col - pointerCol) * 0.5, row - pointerRow);
  const glow = Math.max(0, 1 - distance / GLOW_RADIUS);
  const value = Math.min(1, wave(col, row, t) * Math.max(busy, glow) + glow * 0.5);
  const index = Math.round(value * (RAMP.length - 1));
  if (index > 0) return RAMP[index];
  return col % 4 === 0 && row % 2 === 0 ? "." : " ";
}

export function AsciiBackground() {
  const ref = useRef<HTMLCanvasElement>(null);

  useEffect(() => {
    const canvas = ref.current;
    const context = canvas?.getContext("2d");
    if (!canvas || !context) return;

    const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const pointer = { col: -100, row: -100 };
    let cellWidth = 0;
    let cols = 0;
    let rows = 0;
    let frame = 0;
    let lastDraw = 0;
    let stopped = false;

    const resize = () => {
      const ratio = window.devicePixelRatio;
      canvas.width = window.innerWidth * ratio;
      canvas.height = window.innerHeight * ratio;
      context.setTransform(ratio, 0, 0, ratio, 0, 0);
      context.font = `${FONT_SIZE}px ${getComputedStyle(document.body).fontFamily}`;
      context.textBaseline = "top";
      cellWidth = context.measureText("M").width;
      cols = Math.ceil(window.innerWidth / cellWidth);
      rows = Math.ceil(window.innerHeight / CELL_HEIGHT);
    };

    const draw = (time: number) => {
      const t = time / 1000;
      const hero = Math.max(0, 1 - window.scrollY / window.innerHeight) * 0.8;
      context.clearRect(0, 0, window.innerWidth, window.innerHeight);
      context.fillStyle = getComputedStyle(document.documentElement).getPropertyValue("--dim");
      for (let row = 0; row < rows; row++) {
        let line = "";
        for (let col = 0; col < cols; col++) {
          const fromCenter = Math.abs(col - cols / 2) - READING_HALF_COLS;
          const edge = Math.min(1, Math.max(0, fromCenter / EDGE_FADE_COLS));
          line += cellChar(col, row, t, Math.max(edge, hero), pointer.col, pointer.row);
        }
        context.fillText(line, 0, row * CELL_HEIGHT);
      }
    };

    const loop = (time: number) => {
      if (time - lastDraw >= FRAME_MS) {
        lastDraw = time;
        draw(time);
      }
      frame = requestAnimationFrame(loop);
    };

    const onPointerMove = (event: PointerEvent) => {
      pointer.col = event.clientX / cellWidth;
      pointer.row = event.clientY / CELL_HEIGHT;
    };

    const onResize = () => {
      resize();
      draw(performance.now());
    };

    document.fonts.ready.then(() => {
      if (stopped) return;
      resize();
      if (reducedMotion) {
        draw(0);
        return;
      }
      frame = requestAnimationFrame(loop);
    });

    window.addEventListener("resize", onResize);
    if (!reducedMotion) window.addEventListener("pointermove", onPointerMove);
    return () => {
      stopped = true;
      cancelAnimationFrame(frame);
      window.removeEventListener("resize", onResize);
      window.removeEventListener("pointermove", onPointerMove);
    };
  }, []);

  return (
    <canvas
      ref={ref}
      aria-hidden
      className="pointer-events-none fixed inset-0 -z-10 h-full w-full opacity-40"
    />
  );
}
