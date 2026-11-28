// JetBrains Mono glyphs advance 0.6em, and rows are 1.32em tall.
export const GLYPH_WIDTH = 0.6;
export const LINE_HEIGHT = 1.32;

export const NOISE = "!<>-_\\/[]{}=+*^?#%";

export function pick(chars: string) {
  return chars[Math.floor(Math.random() * chars.length)];
}
