import figlet from "figlet";
import ansiShadow from "figlet/importable-fonts/ANSI Shadow.js";
import { GLYPH_WIDTH, LINE_HEIGHT } from "./glyphs";
import { HeadingArt } from "./heading-art";

figlet.parseFont("ANSI Shadow", ansiShadow);

const WIDE_COLS = 88;
const NARROW_COLS = 44;

type Level = 1 | 2 | 3;

const HEADING = { 1: "h1", 2: "h2", 3: "h3" } as const;
// Largest block cell per level, in rem. Cells shrink on narrow screens so the art always fits.
// Level 3 headings are short labels, so they shrink instead of wrapping.
const MAX_CELL_REM: Record<Level, number> = { 1: 1, 2: 1, 3: 0.5 };

function render(text: string, width: number) {
  return figlet
    .textSync(text, { font: "ANSI Shadow", width, whitespaceBreak: true })
    .split("\n")
    .filter((line) => line.trim());
}

function widest(lines: string[]) {
  return Math.max(...lines.map((line) => line.length));
}

function art(text: string, maxCols: number, cellRem: number) {
  // figlet splits any word at least as wide as the wrap width, so wrap wider than the widest word.
  const wordCols = Math.max(...text.split(" ").map((word) => widest(render(word, Infinity))));
  const lines = render(text, Math.max(maxCols, wordCols + 1));
  const cols = widest(lines);
  const style = {
    width: `min(100%, ${cols * GLYPH_WIDTH * cellRem}rem)`,
    aspectRatio: `${cols * GLYPH_WIDTH} / ${lines.length * LINE_HEIGHT}`,
  };
  return { lines, style };
}

type AsciiHeadingProps = {
  text: string;
  level: Level;
  className?: string;
};

export function AsciiHeading({ text, level, className = "" }: AsciiHeadingProps) {
  const Heading = HEADING[level];
  const wide = art(text, WIDE_COLS, MAX_CELL_REM[level]);
  if (level === 3) {
    return (
      <div className={className}>
        <Heading className="sr-only">{text}</Heading>
        <HeadingArt lines={wide.lines} style={wide.style} className="block" />
      </div>
    );
  }
  const narrow = art(text, NARROW_COLS, MAX_CELL_REM[level]);
  return (
    <div className={`@container ${className}`}>
      <Heading className="sr-only">{text}</Heading>
      {/* Narrow containers get art wrapped at fewer columns so it stays readable. */}
      <HeadingArt lines={wide.lines} style={wide.style} className="hidden @2xl:block" />
      <HeadingArt lines={narrow.lines} style={narrow.style} className="block @2xl:hidden" />
    </div>
  );
}
