"use client";

import { type CSSProperties, useEffect, useState } from "react";
import { hash, NOISE, pick } from "./glyphs";
import { useReveal } from "./use-reveal";

const FILL = "xzXZ#%&@";
const SHADOW = ".:-=+";
const DECODE_MS = 900;

type Kind = "fill" | "shadow" | "noise" | "space";
const KIND_CLASS: Record<Kind, string> = {
  fill: "text-accent",
  shadow: "text-accent/45",
  noise: "text-dim",
  space: "",
};

function texture(glyph: string, row: number, col: number): [string, Kind] {
  if (glyph === " ") return [" ", "space"];
  const set = glyph === "█" ? FILL : SHADOW;
  return [set[Math.floor(hash(col, row) * set.length)], glyph === "█" ? "fill" : "shadow"];
}

function renderLine(line: string, row: number, decoded: (col: number) => boolean) {
  const runs: { kind: Kind; text: string }[] = [];
  [...line].forEach((glyph, col) => {
    const [char, kind] =
      glyph !== " " && !decoded(col) ? [pick(NOISE), "noise" as const] : texture(glyph, row, col);
    const last = runs.at(-1);
    if (last?.kind === kind) last.text += char;
    else runs.push({ kind, text: char });
  });
  return runs.map((run, index) => (
    <span key={index} className={KIND_CLASS[run.kind]}>
      {run.text}
    </span>
  ));
}

type HeadingArtProps = { lines: string[]; className: string; style: CSSProperties };

export function HeadingArt({ lines, className, style }: HeadingArtProps) {
  const { ref, visible, revealedAt } = useReveal<HTMLPreElement>();
  const [now, setNow] = useState<number | null>(null);
  const [delays] = useState(() => lines.map((line) => [...line].map(() => Math.random())));

  useEffect(() => {
    if (revealedAt === null) return;
    let frame = 0;
    const tick = (time: number) => {
      setNow(time);
      if (time - revealedAt < DECODE_MS) frame = requestAnimationFrame(tick);
    };
    frame = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(frame);
  }, [revealedAt]);

  const decodedAt = (row: number) => (col: number) =>
    revealedAt === null || now === null || now - revealedAt >= delays[row][col] * DECODE_MS;

  return (
    <pre
      ref={ref}
      aria-hidden
      className={`transition-opacity duration-500 ${visible ? "opacity-100" : "opacity-0"} ${className}`}
      style={style}
    >
      {lines.map((line, row) => (
        <div key={row}>{renderLine(line, row, decodedAt(row))}</div>
      ))}
    </pre>
  );
}
