"use client";

import { useEffect, useRef } from "react";
import { BANNER_LINES } from "./banner";

const NOISE = "!<>-_\\/[]{}=+*^?#%";
const COLS = Math.max(...BANNER_LINES.map((line) => line.length));
const ROWS = BANNER_LINES.length;
// JetBrains Mono glyphs advance 0.6em, and rows are 1.32em tall.
const GLYPH_WIDTH = 0.6;
const LINE_HEIGHT = 1.32;
const SETTLE_MS = 1200;
const RESCRAMBLE_MS = 400;
const HOVER_RADIUS = 4;

type Cell = {
  char: string;
  col: number;
  row: number;
  settleAt: number;
};

function noiseChar() {
  return NOISE[Math.floor(Math.random() * NOISE.length)];
}

export function Hero() {
  const ref = useRef<HTMLCanvasElement>(null);

  useEffect(() => {
    const canvas = ref.current;
    const context = canvas?.getContext("2d");
    if (!canvas || !context) return;

    const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const start = performance.now();
    const cells: Cell[] = BANNER_LINES.flatMap((line, row) =>
      [...line].flatMap((char, col) =>
        char === " "
          ? []
          : [{ char, col, row, settleAt: reducedMotion ? 0 : start + Math.random() * SETTLE_MS }],
      ),
    );
    let cellWidth = 0;
    let cellHeight = 0;
    let frame = 0;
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

    const draw = (now: number) => {
      const styles = getComputedStyle(document.documentElement);
      const accent = styles.getPropertyValue("--accent");
      const dim = styles.getPropertyValue("--dim");
      let scrambling = false;
      context.clearRect(0, 0, canvas.clientWidth, canvas.clientHeight);
      for (const cell of cells) {
        const settled = now >= cell.settleAt;
        if (!settled) scrambling = true;
        context.fillStyle = settled ? accent : dim;
        context.fillText(settled ? cell.char : noiseChar(), cell.col * cellWidth, cell.row * cellHeight);
      }
      return scrambling;
    };

    const tick = (now: number) => {
      frame = draw(now) ? requestAnimationFrame(tick) : 0;
    };

    const animate = () => {
      if (frame === 0) frame = requestAnimationFrame(tick);
    };

    const onPointerMove = (event: PointerEvent) => {
      const rect = canvas.getBoundingClientRect();
      const col = (event.clientX - rect.left) / cellWidth;
      const row = (event.clientY - rect.top) / cellHeight;
      const now = performance.now();
      let hit = false;
      for (const cell of cells) {
        // Cells are about twice as tall as they are wide, so halve the column distance.
        const near = Math.hypot((cell.col - col) * 0.5, cell.row - row) < HOVER_RADIUS;
        if (near && now >= cell.settleAt) {
          cell.settleAt = now + Math.random() * RESCRAMBLE_MS;
          hit = true;
        }
      }
      if (hit) animate();
    };

    const onResize = () => {
      layout();
      draw(performance.now());
    };

    document.fonts.ready.then(() => {
      if (stopped) return;
      layout();
      animate();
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
      className="block w-full"
      style={{ aspectRatio: `${COLS * GLYPH_WIDTH} / ${ROWS * LINE_HEIGHT}` }}
    />
  );
}
