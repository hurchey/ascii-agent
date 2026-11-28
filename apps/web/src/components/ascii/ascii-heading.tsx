import figlet from "figlet";
import small from "figlet/importable-fonts/Small.js";
import { GLYPH_WIDTH } from "./glyphs";

figlet.parseFont("Small", small);

const WIDE_COLS = 88;
const NARROW_COLS = 40;

type AsciiHeadingProps = {
  text: string;
  level: 1 | 2;
  className?: string;
};

function Art({ text, maxCols, className }: { text: string; maxCols: number; className: string }) {
  // Keeping the font's empty descender row gives every heading the same height.
  const art = figlet
    .textSync(text, { font: "Small", width: maxCols, whitespaceBreak: true })
    .replace(/\n+$/, "");
  const cols = Math.max(...art.split("\n").map((line) => line.length));
  return (
    <pre
      aria-hidden
      className={className}
      style={{ fontSize: `min(1rem, calc(100cqw / ${cols * GLYPH_WIDTH}))` }}
    >
      {art}
    </pre>
  );
}

export function AsciiHeading({ text, level, className = "" }: AsciiHeadingProps) {
  const Heading = level === 1 ? "h1" : "h2";
  return (
    <div className={`@container ${className}`}>
      <Heading className="sr-only">{text}</Heading>
      {/* Narrow containers get art wrapped at fewer columns so it stays readable. */}
      <Art text={text} maxCols={WIDE_COLS} className="hidden @2xl:block" />
      <Art text={text} maxCols={NARROW_COLS} className="@2xl:hidden" />
    </div>
  );
}
