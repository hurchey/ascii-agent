"use client";

import figlet from "figlet";
import ansiShadow from "figlet/importable-fonts/ANSI Shadow.js";
import { useCallback } from "react";
import {
  dither,
  emptyLayers,
  fbm,
  GLYPH_WIDTH,
  hash,
  type Ink,
  NOISE,
  noise,
  pick,
  rampChar,
} from "./glyphs";
import { type Grid, type Renderer, useAsciiCanvas } from "./use-ascii-canvas";

figlet.parseFont("ANSI Shadow", ansiShadow);

// Text from the agent's first real pull request, which the wave's water is made of.
const CODE =
  "def multiply(a: float, b: float) -> float: return a * b  " +
  "self.assertEqual(multiply(2, 3), 6)  self.assertEqual(multiply(-2, -3), 6)  " +
  "plan: add multiply and a matching unit test  git checkout -b agent/b2101b95  " +
  "python3 -m unittest  OK  review 2: 5/5 passed  pull request #1 opened  ";
const TONES = [0.1, 0.2, 0.34, 0.5, 0.7, 0.92];
const INKS: Ink[] = [
  ...TONES.map((alpha): Ink => ({ color: "--fg", alpha })),
  { color: "--accent", alpha: 1 },
  { color: "--accent", alpha: 0.45 },
];
const ACCENT = TONES.length;
const ACCENT_DIM = TONES.length + 1;
const MIN_FONT = 5;
const MAX_COLS = 180;
const SETTLE_MS = 1400;
const RIPPLE_RADIUS = 9;

const CURL_X = 0.64;
const CURL_Y = 0.48;
const SPIRAL_START = 0.03;
const SPIRAL_GROWTH = 0.085;
const TAU = Math.PI * 2;
const SPIRAL_END = TAU * 1.1;
const OUTER_ANGLE = Math.PI * 0.62;

type Water = { value: number; calm: boolean };

function wave(nx: number, ny: number, t: number, aspect: number): Water {
  const x = (nx - CURL_X) * aspect;
  const y = ny - CURL_Y;
  const radius = Math.hypot(x, y);
  // Unwind the angle so phi runs from the curl's inner tip (0) to where it meets the swell.
  const base = (((OUTER_ANGLE - Math.atan2(y, x)) % TAU) + TAU) % TAU;
  const outerPhi = SPIRAL_END - base;
  const thicknessAt = (phi: number) => 0.03 + 0.13 * (phi / SPIRAL_END) ** 1.1;
  const outerEdge = SPIRAL_START + SPIRAL_GROWTH * outerPhi + thicknessAt(outerPhi);
  // The mass of the wave fills everything inside its outermost winding.
  let curl =
    outerPhi >= 0 && radius < outerEdge
      ? 0.16 + 0.34 * fbm(outerPhi * 3 - t * 0.9, radius * 14)
      : 0;
  for (let phi = outerPhi; phi >= 0; phi -= TAU) {
    const across = (radius - (SPIRAL_START + SPIRAL_GROWTH * phi)) / thicknessAt(phi);
    if (Math.abs(across) > 1) continue;
    const streaks = fbm(phi * 5 - t * 1.4, across * 3 + phi * 2);
    const lip = Math.exp(-((across - 0.7) ** 2) * 8);
    curl = Math.max(curl, (0.3 + 0.7 * streaks) * (1 - across * across * 0.5) + lip * 0.5);
  }

  const ripples = fbm(nx * 9 - t * 0.25, ny * 22);
  const swellTop =
    0.86 - 0.34 * Math.exp(-(((nx - CURL_X) / 0.3) ** 2)) + 0.025 * (ripples - 0.5);
  const depth = ny - swellTop;
  if (depth < 0) {
    const spray = hash(Math.round(nx * 400), Math.round(ny * 200 + t * 3)) > 0.99 ? 0.7 : 0;
    const twinkle = hash(Math.round(nx * 300), Math.round(ny * 90)) > 0.994;
    const sky = twinkle ? 0.25 + 0.3 * noise(nx * 50, t * 2) : 0;
    const horizon = Math.max(0, (ny - 0.5) / 0.36);
    const distant = horizon * (0.1 + 0.42 * fbm(nx * 14 - t * 0.12, ny * 40));
    const value = Math.max(curl + spray * Math.exp(-radius * 2.5), sky + distant);
    return { value: Math.min(1, value), calm: false };
  }
  const foam = Math.exp(-((depth * 28) ** 2)) * (0.25 + 0.5 * fbm(nx * 40 - t * 2, ny * 8));
  const swell = (0.2 + 0.6 * ripples) * Math.exp(-depth * 2.2) + foam;
  return {
    value: Math.min(1, Math.max(curl, swell)),
    calm: curl === 0 && foam < 0.15 && ripples > 0.5,
  };
}

type TitleCell = { filled: boolean; settleAt: number };

function sceneRenderer(title: string, titleHeight: number): Renderer {
  const lines = figlet
    .textSync(title, { font: "ANSI Shadow" })
    .split("\n")
    .filter((line) => line.trim());
  const titleCols = Math.max(...lines.map((line) => line.length));
  const start = performance.now();
  let titleCells = new Map<number, TitleCell>();

  return {
    inks: INKS,
    fontSize: (width) => Math.max(MIN_FONT, width / (MAX_COLS * GLYPH_WIDTH)),
    layout: ({ cols, rows }: Grid) => {
      const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
      const scale = Math.min((cols * 0.82) / titleCols, (rows * titleHeight) / lines.length);
      const left = Math.floor((cols - titleCols * scale) / 2);
      const top = Math.floor(rows * 0.12);
      titleCells = new Map();
      for (let row = 0; row < Math.ceil(lines.length * scale); row++) {
        for (let col = 0; col < Math.ceil(titleCols * scale); col++) {
          const glyph = lines[Math.floor(row / scale)]?.[Math.floor(col / scale)] ?? " ";
          if (glyph === " ") continue;
          titleCells.set((top + row) * cols + left + col, {
            filled: glyph === "█",
            settleAt: reducedMotion ? 0 : start + Math.random() * SETTLE_MS,
          });
        }
      }
    },
    draw: ({ cols, rows, width, height }, now, pointer) => {
      const t = now / 1000;
      const layers = emptyLayers(INKS.length, rows, cols);
      for (let row = 0; row < rows; row++) {
        for (let col = 0; col < cols; col++) {
          const shade = dither(col, row);
          // Cells are about twice as tall as they are wide, so halve the column distance.
          const distance = Math.hypot((col - pointer.col) * 0.5, row - pointer.row);
          const ripple = Math.max(0, 1 - distance / RIPPLE_RADIUS);
          const titleCell = titleCells.get(row * cols + col);

          if (titleCell) {
            const settled = now >= titleCell.settleAt && ripple < 0.4;
            const value = 0.55 + 0.45 * noise(col * 0.4, row * 0.6 + t * 0.6) + shade * 0.3;
            layers[titleCell.filled ? ACCENT : ACCENT_DIM][row][col] = settled
              ? rampChar(value)
              : pick(NOISE);
            continue;
          }

          const water = wave(col / cols, row / rows, t, width / height);
          const value = Math.min(1, water.value + ripple * 0.35);
          const tone = Math.floor((value + shade * 0.16) * TONES.length);
          if (tone <= 0) continue;
          const code = CODE[(col + row * 53 + Math.floor(t * 6)) % CODE.length];
          layers[Math.min(TONES.length - 1, tone)][row][col] =
            ripple > 0.5 ? pick(NOISE) : water.calm && code !== " " ? code : rampChar(value);
        }
      }
      return layers;
    },
  };
}

type AsciiSceneProps = {
  title: string;
  // Share of the scene's height the carved title may fill.
  titleHeight?: number;
  className?: string;
};

export function AsciiScene({ title, titleHeight = 0.3, className = "" }: AsciiSceneProps) {
  const createRenderer = useCallback(() => sceneRenderer(title, titleHeight), [title, titleHeight]);
  const ref = useAsciiCanvas(createRenderer);
  return <canvas ref={ref} aria-hidden className={`block w-full ${className}`} />;
}
