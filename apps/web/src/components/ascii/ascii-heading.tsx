import figlet from "figlet";
import ansiShadow from "figlet/importable-fonts/ANSI Shadow.js";
import { GLYPH_WIDTH } from "./glyphs";
import { HeadingArt } from "./heading-art";

figlet.parseFont("ANSI Shadow", ansiShadow);

const WIDE_COLS = 88;
const NARROW_COLS = 44;

function art(text: string, maxCols: number) {
  const lines = figlet
    .textSync(text, { font: "ANSI Shadow", width: maxCols, whitespaceBreak: true })
    .split("\n")
    .filter((line) => line.trim());
  const cols = Math.max(...lines.map((line) => line.length));
  // Shrinks the art on narrow screens so its widest line always fits the container.
  return { lines, style: { fontSize: `min(1rem, calc(100cqw / ${cols * GLYPH_WIDTH}))` } };
}

type AsciiHeadingProps = {
  text: string;
  level: 1 | 2;
  className?: string;
};

export function AsciiHeading({ text, level, className = "" }: AsciiHeadingProps) {
  const Heading = level === 1 ? "h1" : "h2";
  const wide = art(text, WIDE_COLS);
  const narrow = art(text, NARROW_COLS);
  return (
    <div className={`@container ${className}`}>
      <Heading className="sr-only">{text}</Heading>
      {/* Narrow containers get art wrapped at fewer columns so it stays readable. */}
      <HeadingArt lines={wide.lines} style={wide.style} className="hidden @2xl:block" />
      <HeadingArt lines={narrow.lines} style={narrow.style} className="@2xl:hidden" />
    </div>
  );
}
