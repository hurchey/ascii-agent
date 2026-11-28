"use client";

import { emptyLayers, GLYPH_WIDTH, type Ink, LINE_HEIGHT, NOISE, pick } from "./glyphs";
import { type Renderer, useAsciiCanvas } from "./use-ascii-canvas";

const COLS = 96;
const ROWS = 15;
const INKS: Ink[] = [
  { color: "--dim", alpha: 1 },
  { color: "--fg", alpha: 1 },
  { color: "--accent", alpha: 1 },
];

function smoothstep(edge0: number, edge1: number, x: number) {
  const t = Math.min(1, Math.max(0, (x - edge0) / (edge1 - edge0)));
  return t * t * (3 - 2 * t);
}

function noiseToSignalRenderer(): Renderer {
  const noiseRows = Array.from({ length: COLS }, () => [
    Math.random() * ROWS,
    Math.random() * ROWS,
  ]);
  return {
    inks: INKS,
    fontSize: (width) => width / (COLS * GLYPH_WIDTH),
    draw: (_grid, now) => {
      const phase = now / 900;
      const middle = (ROWS - 1) / 2;
      const layers = emptyLayers(INKS.length, ROWS, COLS);
      for (let col = 0; col < COLS; col++) {
        const order = smoothstep(0.15, 0.85, col / (COLS - 1));
        const strand = Math.sin(col * 0.2 - phase) * middle * 0.85;
        [middle + strand, middle - strand].forEach((signalRow, strandIndex) => {
          const noise = noiseRows[col];
          if (Math.random() < 0.08) noise[strandIndex] = Math.random() * ROWS;
          const position = noise[strandIndex] + (signalRow - noise[strandIndex]) * order;
          const row = Math.min(ROWS - 1, Math.round(position));
          const char = order < 0.4 ? pick(NOISE) : order < 0.75 ? pick(".:+") : "o";
          layers[order < 0.5 ? 0 : order < 0.9 ? 1 : 2][row][col] = char;
        });
        if (Math.random() < (1 - order) * 0.35) {
          layers[0][Math.floor(Math.random() * ROWS)][col] = pick(NOISE);
        }
      }
      return layers;
    },
  };
}

export function NoiseToSignal() {
  const ref = useAsciiCanvas(noiseToSignalRenderer, { frameMs: 60 });
  return (
    <canvas
      ref={ref}
      aria-hidden
      className="block w-full"
      style={{ aspectRatio: `${COLS * GLYPH_WIDTH} / ${ROWS * LINE_HEIGHT}` }}
    />
  );
}
