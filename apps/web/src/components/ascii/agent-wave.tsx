"use client";

import figlet from "figlet";
import ansiShadow from "figlet/importable-fonts/ANSI Shadow.js";
import { useEffect, useRef } from "react";
import { GLYPH_WIDTH, LINE_HEIGHT, NOISE, pick } from "./glyphs";

figlet.parseFont("ANSI Shadow", ansiShadow);

const TITLE = figlet
  .textSync("ASCII AGENT", { font: "ANSI Shadow" })
  .split("\n")
  .filter((line) => line.trim());
const TITLE_COLS = Math.max(...TITLE.map((line) => line.length));

// Text from the agent's first real pull request, which the wave's water is made of.
const CODE =
  "def multiply(a: float, b: float) -> float: return a * b  " +
  "self.assertEqual(multiply(2, 3), 6)  self.assertEqual(multiply(-2, -3), 6)  " +
  "plan: add multiply and a matching unit test  git checkout -b agent/b2101b95  " +
  "python3 -m unittest  OK  review 2: 5/5 passed  pull request #1 opened  ";
const RAMP = " .'`,:;-~=+*ixzXZ#%&@";
// 4x4 Bayer matrix, centered on zero, for ordered dithering between tones.
const BAYER = [0, 8, 2, 10, 12, 4, 14, 6, 3, 11, 1, 9, 15, 7, 13, 5].map((v) => v / 16 - 0.5);
const TONES = [0.1, 0.2, 0.34, 0.5, 0.7, 0.92];
const ACCENT = TONES.length;
const ACCENT_DIM = TONES.length + 1;
const MIN_FONT = 5;
const MAX_COLS = 180;
const FRAME_MS = 50;
const SETTLE_MS = 1400;
const RIPPLE_RADIUS = 9;

function hash(x: number, y: number) {
  const s = Math.sin(x * 127.1 + y * 311.7) * 43758.5453;
  return s - Math.floor(s);
}

function noise(x: number, y: number) {
  const xi = Math.floor(x);
  const yi = Math.floor(y);
  const u = (x - xi) * (x - xi) * (3 - 2 * (x - xi));
  const v = (y - yi) * (y - yi) * (3 - 2 * (y - yi));
  const a = hash(xi, yi);
  const b = hash(xi + 1, yi);
  const c = hash(xi, yi + 1);
  const d = hash(xi + 1, yi + 1);
  return a + (b - a) * u + (c - a) * v + (a - b - c + d) * u * v;
}

function fbm(x: number, y: number) {
  let total = 0;
  for (let octave = 0, amplitude = 0.5, frequency = 1; octave < 4; octave++) {
    total += amplitude * noise(x * frequency, y * frequency);
    amplitude /= 2;
    frequency *= 2;
  }
  return total;
}

const CURL_X = 0.64;
const CURL_Y = 0.48;
const SPIRAL_START = 0.03;
const SPIRAL_GROWTH = 0.085;
const SPIRAL_TURNS = 1.1;
const SPIRAL_END = Math.PI * 2 * SPIRAL_TURNS;
const OUTER_ANGLE = Math.PI * 0.62;

type Water = { value: number; calm: boolean };

function wave(nx: number, ny: number, t: number, aspect: number): Water {
  const x = (nx - CURL_X) * aspect;
  const y = ny - CURL_Y;
  const radius = Math.hypot(x, y);
  // Unwind the angle so phi runs from the curl's inner tip (0) to where it meets the swell.
  const base = (((OUTER_ANGLE - Math.atan2(y, x)) % (Math.PI * 2)) + Math.PI * 2) % (Math.PI * 2);
  const outerPhi = SPIRAL_END - base;
  const thicknessAt = (phi: number) => 0.03 + 0.13 * (phi / SPIRAL_END) ** 1.1;
  const outerEdge = SPIRAL_START + SPIRAL_GROWTH * outerPhi + thicknessAt(outerPhi);
  // The mass of the wave fills everything inside its outermost winding.
  let curl =
    outerPhi >= 0 && radius < outerEdge
      ? 0.16 + 0.34 * fbm(outerPhi * 3 - t * 0.9, radius * 14)
      : 0;
  for (let phi = outerPhi; phi >= 0; phi -= Math.PI * 2) {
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

export function AgentWave() {
  const ref = useRef<HTMLCanvasElement>(null);

  useEffect(() => {
    const canvas = ref.current;
    const context = canvas?.getContext("2d");
    if (!canvas || !context) return;

    const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const pointer = { col: -100, row: -100 };
    const start = performance.now();
    let titleCells = new Map<number, TitleCell>();
    let fontSize = 0;
    let cols = 0;
    let rows = 0;
    let frame = 0;
    let lastDraw = 0;
    let stopped = false;

    const layout = () => {
      const ratio = window.devicePixelRatio;
      fontSize = Math.max(MIN_FONT, canvas.clientWidth / (MAX_COLS * GLYPH_WIDTH));
      cols = Math.floor(canvas.clientWidth / (fontSize * GLYPH_WIDTH));
      rows = Math.floor(canvas.clientHeight / (fontSize * LINE_HEIGHT));
      canvas.width = canvas.clientWidth * ratio;
      canvas.height = canvas.clientHeight * ratio;
      context.setTransform(ratio, 0, 0, ratio, 0, 0);
      context.font = `${fontSize}px ${getComputedStyle(document.body).fontFamily}`;
      context.textBaseline = "top";

      const scale = Math.min((cols * 0.82) / TITLE_COLS, (rows * 0.3) / TITLE.length);
      const left = Math.floor((cols - TITLE_COLS * scale) / 2);
      const top = Math.floor(rows * 0.12);
      titleCells = new Map();
      for (let row = 0; row < Math.ceil(TITLE.length * scale); row++) {
        for (let col = 0; col < Math.ceil(TITLE_COLS * scale); col++) {
          const glyph = TITLE[Math.floor(row / scale)]?.[Math.floor(col / scale)] ?? " ";
          if (glyph === " ") continue;
          titleCells.set((top + row) * cols + left + col, {
            filled: glyph === "█",
            settleAt: reducedMotion ? 0 : start + Math.random() * SETTLE_MS,
          });
        }
      }
    };

    const draw = (now: number) => {
      const t = now / 1000;
      const aspect = canvas.clientWidth / canvas.clientHeight;
      const styles = getComputedStyle(document.documentElement);
      const fg = styles.getPropertyValue("--fg");
      const accent = styles.getPropertyValue("--accent");
      const buckets = Array.from({ length: TONES.length + 2 }, () =>
        Array.from({ length: rows }, () => new Array<string>(cols).fill(" ")),
      );

      for (let row = 0; row < rows; row++) {
        for (let col = 0; col < cols; col++) {
          const dither = BAYER[(row % 4) * 4 + (col % 4)];
          // Cells are about twice as tall as they are wide, so halve the column distance.
          const distance = Math.hypot((col - pointer.col) * 0.5, row - pointer.row);
          const ripple = Math.max(0, 1 - distance / RIPPLE_RADIUS);
          const title = titleCells.get(row * cols + col);

          if (title) {
            const settled = now >= title.settleAt && ripple < 0.4;
            const shade = 0.55 + 0.45 * noise(col * 0.4, row * 0.6 + t * 0.6) + dither * 0.3;
            const index = Math.min(RAMP.length - 1, Math.round(shade * (RAMP.length - 1)));
            const char = settled ? RAMP[index] : pick(NOISE);
            buckets[title.filled ? ACCENT : ACCENT_DIM][row][col] = char;
            continue;
          }

          const water = wave(col / cols, row / rows, t, aspect);
          const value = Math.min(1, water.value + ripple * 0.35);
          const tone = Math.floor((value + dither * 0.16) * TONES.length);
          if (tone <= 0) continue;
          const code = CODE[(col + row * 53 + Math.floor(t * 6)) % CODE.length];
          const char =
            ripple > 0.5
              ? pick(NOISE)
              : water.calm && code !== " "
                ? code
                : RAMP[Math.round(value * (RAMP.length - 1))];
          buckets[Math.min(TONES.length - 1, tone)][row][col] = char;
        }
      }

      context.clearRect(0, 0, canvas.clientWidth, canvas.clientHeight);
      buckets.forEach((lines, bucket) => {
        context.fillStyle = bucket >= ACCENT ? accent : fg;
        context.globalAlpha = bucket === ACCENT ? 1 : bucket === ACCENT_DIM ? 0.45 : TONES[bucket];
        lines.forEach((line, row) => {
          context.fillText(line.join(""), 0, row * fontSize * LINE_HEIGHT);
        });
      });
      context.globalAlpha = 1;
    };

    const loop = (now: number) => {
      if (now - lastDraw >= FRAME_MS) {
        lastDraw = now;
        draw(now);
      }
      frame = requestAnimationFrame(loop);
    };

    const onPointerMove = (event: PointerEvent) => {
      const rect = canvas.getBoundingClientRect();
      pointer.col = (event.clientX - rect.left) / (fontSize * GLYPH_WIDTH);
      pointer.row = (event.clientY - rect.top) / (fontSize * LINE_HEIGHT);
    };

    const onResize = () => {
      layout();
      draw(performance.now());
    };

    document.fonts.ready.then(() => {
      if (stopped) return;
      layout();
      if (reducedMotion) {
        draw(performance.now());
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

  return <canvas ref={ref} aria-hidden className="block aspect-[4/3] w-full md:aspect-[16/9]" />;
}
