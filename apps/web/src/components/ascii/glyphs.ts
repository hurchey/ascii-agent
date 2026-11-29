// JetBrains Mono glyphs advance 0.6em, and rows are 1.32em tall.
export const GLYPH_WIDTH = 0.6;
export const LINE_HEIGHT = 1.32;

export const NOISE = "!<>-_\\/[]{}=+*^?#%";
export const RAMP = " .'`,:;-~=+*ixzXZ#%&@";

// 4x4 Bayer matrix, centered on zero, for ordered dithering between tones.
const BAYER = [0, 8, 2, 10, 12, 4, 14, 6, 3, 11, 1, 9, 15, 7, 13, 5].map((v) => v / 16 - 0.5);

export type Ink = { color: "--fg" | "--dim" | "--accent"; alpha: number };

export function pick(chars: string) {
  return chars[Math.floor(Math.random() * chars.length)];
}

export function rampChar(value: number) {
  const index = Math.round(value * (RAMP.length - 1));
  return RAMP[Math.min(RAMP.length - 1, Math.max(0, index))];
}

export function dither(col: number, row: number) {
  return BAYER[(row % 4) * 4 + (col % 4)];
}

export function hash(x: number, y: number) {
  const s = Math.sin(x * 127.1 + y * 311.7) * 43758.5453;
  return s - Math.floor(s);
}

export function smoothstep(from: number, to: number, value: number) {
  const t = Math.min(1, Math.max(0, (value - from) / (to - from)));
  return t * t * (3 - 2 * t);
}

export function noise(x: number, y: number) {
  const xi = Math.floor(x);
  const yi = Math.floor(y);
  const xf = x - xi;
  const yf = y - yi;
  const u = xf * xf * (3 - 2 * xf);
  const v = yf * yf * (3 - 2 * yf);
  const a = hash(xi, yi);
  const b = hash(xi + 1, yi);
  const c = hash(xi, yi + 1);
  const d = hash(xi + 1, yi + 1);
  return a + (b - a) * u + (c - a) * v + (a - b - c + d) * u * v;
}

export function fbm(x: number, y: number) {
  let total = 0;
  for (let octave = 0, amplitude = 0.5, frequency = 1; octave < 4; octave++) {
    total += amplitude * noise(x * frequency, y * frequency);
    amplitude /= 2;
    frequency *= 2;
  }
  return total;
}

export type BlockInk = "fill" | "shadow";

const SHADOW_ARMS: Record<string, string> = {
  "═": "lr",
  "║": "ud",
  "╔": "rd",
  "╗": "ld",
  "╚": "ru",
  "╝": "lu",
};

// Ink at point (x, y) inside an ANSI Shadow glyph cell, with both axes running 0 to 1.
// Shadow glyphs become thin strokes so the letters keep their outline when drawn densely.
export function blockInk(glyph: string, x: number, y: number): BlockInk | null {
  if (glyph === "█") return "fill";
  if (glyph === "▀") return y < 0.5 ? "fill" : null;
  if (glyph === "▄") return y >= 0.5 ? "fill" : null;
  const arms = SHADOW_ARMS[glyph];
  if (!arms) return null;
  const across = Math.abs(y - 0.5) < 0.15;
  const down = Math.abs(x - 0.5) < 0.25;
  const reaches =
    (across && (x < 0.5 ? arms.includes("l") : arms.includes("r"))) ||
    (down && (y < 0.5 ? arms.includes("u") : arms.includes("d"))) ||
    (across && down);
  return reaches ? "shadow" : null;
}

export function emptyLayers(count: number, rows: number, cols: number) {
  return Array.from({ length: count }, () =>
    Array.from({ length: rows }, () => new Array<string>(cols).fill(" ")),
  );
}
