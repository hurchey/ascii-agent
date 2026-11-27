"use client";

import { useEffect, useRef } from "react";

const RAMP = " .:-=+*#%";
const FONT_SIZE = 16;
const CELL_HEIGHT = FONT_SIZE * 1.32;
const FRAME_MS = 50;
const GLOW_RADIUS = 6;

function fieldValue(col: number, row: number, t: number, pointerCol: number, pointerRow: number) {
  const wave =
    (Math.sin(col * 0.09 + t * 0.6) +
      Math.sin(row * 0.17 - t * 0.4) +
      Math.sin(col * 0.04 + row * 0.08 + t * 0.25)) /
    3;
  const base = Math.max(0, (wave + 1) / 2 - 0.55) / 0.45;
  // Cells are about twice as tall as they are wide, so halve the column distance for a round glow.
  const distance = Math.hypot((col - pointerCol) * 0.5, row - pointerRow);
  const glow = Math.max(0, 1 - distance / GLOW_RADIUS);
  return Math.min(1, base + glow * 0.8);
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
      context.clearRect(0, 0, window.innerWidth, window.innerHeight);
      context.fillStyle = getComputedStyle(document.documentElement).getPropertyValue("--dim");
      for (let row = 0; row < rows; row++) {
        let line = "";
        for (let col = 0; col < cols; col++) {
          const value = fieldValue(col, row, t, pointer.col, pointer.row);
          line += RAMP[Math.round(value * (RAMP.length - 1))];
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
