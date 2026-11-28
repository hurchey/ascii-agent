"use client";

import { dither, emptyLayers, type Ink, rampChar } from "./glyphs";
import { type Renderer, useAsciiCanvas } from "./use-ascii-canvas";

const TONES = [0.07, 0.12, 0.18, 0.26];
const INKS: Ink[] = TONES.map((alpha) => ({ color: "--fg", alpha }));
const FONT_SIZE = 10;
const GLOW_RADIUS = 10;
const READING_HALF_COLS = 80;
const EDGE_FADE_COLS = 22;

function wave(col: number, row: number, t: number) {
  const value =
    (Math.sin(col * 0.055 + t * 0.6) +
      Math.sin(row * 0.11 - t * 0.4) +
      Math.sin(col * 0.025 + row * 0.05 + t * 0.25)) /
    3;
  return Math.max(0, (value + 1) / 2 - 0.45) / 0.55;
}

function backgroundRenderer(): Renderer {
  return {
    inks: INKS,
    fontSize: () => FONT_SIZE,
    draw: ({ cols, rows }, now, pointer) => {
      const t = now / 1000;
      const hero = Math.max(0, 1 - window.scrollY / window.innerHeight) * 0.8;
      const layers = emptyLayers(INKS.length, rows, cols);
      for (let row = 0; row < rows; row++) {
        for (let col = 0; col < cols; col++) {
          const fromCenter = Math.abs(col - cols / 2) - READING_HALF_COLS;
          const edge = Math.min(1, Math.max(0, fromCenter / EDGE_FADE_COLS));
          // Cells are about twice as tall as they are wide, so halve the column distance.
          const distance = Math.hypot((col - pointer.col) * 0.5, row - pointer.row);
          const glow = Math.max(0, 1 - distance / GLOW_RADIUS);
          const value = Math.min(1, wave(col, row, t) * Math.max(edge, hero, glow) + glow * 0.4);
          const tone = Math.floor((value + dither(col, row) * 0.2) * TONES.length);
          if (tone > 0) {
            layers[Math.min(TONES.length - 1, tone)][row][col] = rampChar(value);
          } else if (col % 6 === 0 && row % 3 === 0) {
            layers[0][row][col] = ".";
          }
        }
      }
      return layers;
    },
  };
}

export function AsciiBackground() {
  const ref = useAsciiCanvas(backgroundRenderer, { viewport: true });
  return (
    <canvas
      ref={ref}
      aria-hidden
      className="pointer-events-none fixed inset-0 -z-10 h-full w-full"
    />
  );
}
