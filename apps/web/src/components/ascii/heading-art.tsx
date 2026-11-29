"use client";

import { type CSSProperties, useEffect } from "react";
import {
  blockInk,
  type BlockInk,
  emptyLayers,
  GLYPH_WIDTH,
  hash,
  type Ink,
  NOISE,
  pick,
} from "./glyphs";
import { type Grid, paintLayers, sizeCanvas } from "./use-ascii-canvas";
import { useReveal } from "./use-reveal";

// Tiny characters leave most of each cell empty, so a faint solid block sits behind the fill
// to keep the letters as bright as the accent green in body text.
const INKS: Ink[] = [
  { color: "--accent", alpha: 0.35 },
  { color: "--accent", alpha: 1 },
  { color: "--accent", alpha: 0.7 },
  { color: "--dim", alpha: 1 },
];
const LAYER: Record<BlockInk | "backing" | "noise", number> = {
  backing: 0,
  fill: 1,
  shadow: 2,
  noise: 3,
};
const TEXTURE: Record<BlockInk, string> = { fill: "XZ#%&@", shadow: "=+*#" };
const DECODE_MS = 900;
// Each block cell holds up to 5x5 characters, but never characters smaller than 3px.
const MAX_DENSITY = 5;
const MIN_CHAR_PX = 3;

// Must be deterministic: Next.js rejects random values read during prerender.
function decodeDelay(row: number, col: number) {
  return hash(col * 1.7 + 11, row * 3.1 + 5) * DECODE_MS;
}

function headingLayers(lines: string[], cols: number, density: number, elapsed: number) {
  const layers = emptyLayers(INKS.length, lines.length * density, cols * density);
  lines.forEach((line, row) => {
    [...line].forEach((glyph, col) => {
      const decoded = elapsed >= decodeDelay(row, col);
      for (let sub = 0; sub < density; sub++) {
        for (let step = 0; step < density; step++) {
          const ink = blockInk(glyph, (step + 0.5) / density, (sub + 0.5) / density);
          if (!ink) continue;
          const y = row * density + sub;
          const x = col * density + step;
          if (!decoded) {
            layers[LAYER.noise][y][x] = pick(NOISE);
            continue;
          }
          const texture = TEXTURE[ink];
          layers[LAYER[ink]][y][x] = texture[Math.floor(hash(x, y) * texture.length)];
          if (ink === "fill") layers[LAYER.backing][y][x] = "█";
        }
      }
    });
  });
  return layers;
}

type HeadingArtProps = { lines: string[]; className: string; style: CSSProperties };

export function HeadingArt({ lines, className, style }: HeadingArtProps) {
  const { ref, className: revealClass, revealedAt } = useReveal<HTMLCanvasElement>();

  useEffect(() => {
    const canvas = ref.current;
    const context = canvas?.getContext("2d");
    if (!canvas || !context) return;
    const cols = Math.max(...lines.map((line) => line.length));
    let grid: Grid | null = null;
    let density = 1;
    let frame = 0;
    let stopped = false;

    const paint = (now: number) => {
      if (!grid) return;
      const elapsed = revealedAt === null ? DECODE_MS : now - revealedAt;
      paintLayers(context, grid, INKS, headingLayers(lines, cols, density, elapsed));
      if (elapsed < DECODE_MS) frame = requestAnimationFrame(paint);
    };

    const observer = new ResizeObserver(() => {
      const width = canvas.clientWidth;
      // The variant for the other breakpoint is display: none.
      if (width === 0) return;
      const cellFont = width / (cols * GLYPH_WIDTH);
      density = Math.min(MAX_DENSITY, Math.max(1, Math.floor(cellFont / MIN_CHAR_PX)));
      grid = sizeCanvas(canvas, context, width, canvas.clientHeight, cellFont / density);
      cancelAnimationFrame(frame);
      paint(performance.now());
    });
    document.fonts.ready.then(() => {
      if (!stopped) observer.observe(canvas);
    });
    return () => {
      stopped = true;
      observer.disconnect();
      cancelAnimationFrame(frame);
    };
  }, [ref, lines, revealedAt]);

  return (
    <canvas
      ref={ref}
      aria-hidden
      className={`${revealClass} ${className}`}
      style={style}
    />
  );
}
