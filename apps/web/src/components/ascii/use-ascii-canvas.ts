"use client";

import { useEffect, useRef } from "react";
import { GLYPH_WIDTH, type Ink, LINE_HEIGHT } from "./glyphs";

export type Grid = { cols: number; rows: number; fontSize: number; width: number; height: number };
export type Pointer = { col: number; row: number };

// Cells are about twice as tall as they are wide, so halve the column distance.
export function pointerDistance(col: number, row: number, pointer: Pointer) {
  return Math.hypot((col - pointer.col) * 0.5, row - pointer.row);
}

export type Renderer = {
  inks: Ink[];
  fontSize: (width: number) => number;
  layout?: (grid: Grid) => void;
  // Returns one character grid per ink, drawn in order.
  draw: (grid: Grid, now: number, pointer: Pointer) => string[][][];
};

export function sizeCanvas(
  canvas: HTMLCanvasElement,
  context: CanvasRenderingContext2D,
  width: number,
  height: number,
  fontSize: number,
): Grid {
  const ratio = window.devicePixelRatio;
  canvas.width = width * ratio;
  canvas.height = height * ratio;
  context.setTransform(ratio, 0, 0, ratio, 0, 0);
  context.font = `${fontSize}px ${getComputedStyle(document.body).fontFamily}`;
  context.textBaseline = "top";
  return {
    width,
    height,
    fontSize,
    cols: Math.ceil(width / (fontSize * GLYPH_WIDTH)),
    rows: Math.ceil(height / (fontSize * LINE_HEIGHT)),
  };
}

export function paintLayers(
  context: CanvasRenderingContext2D,
  grid: Grid,
  inks: Ink[],
  layers: string[][][],
) {
  const styles = getComputedStyle(document.documentElement);
  context.clearRect(0, 0, grid.width, grid.height);
  layers.forEach((lines, index) => {
    context.fillStyle = styles.getPropertyValue(inks[index].color);
    context.globalAlpha = inks[index].alpha;
    lines.forEach((line, row) => {
      context.fillText(line.join(""), 0, row * grid.fontSize * LINE_HEIGHT);
    });
  });
  context.globalAlpha = 1;
}

type Options = { viewport?: boolean; frameMs?: number };

export function useAsciiCanvas(
  createRenderer: () => Renderer,
  { viewport = false, frameMs = 50 }: Options = {},
) {
  const ref = useRef<HTMLCanvasElement>(null);

  useEffect(() => {
    const canvas = ref.current;
    const context = canvas?.getContext("2d");
    if (!canvas || !context) return;

    const renderer = createRenderer();
    const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const pointer: Pointer = { col: -100, row: -100 };
    let grid: Grid = { cols: 0, rows: 0, fontSize: 0, width: 0, height: 0 };
    let frame = 0;
    let lastDraw = 0;
    let visible = true;
    let stopped = false;

    const layout = () => {
      const width = viewport ? window.innerWidth : canvas.clientWidth;
      const height = viewport ? window.innerHeight : canvas.clientHeight;
      grid = sizeCanvas(canvas, context, width, height, renderer.fontSize(width));
      renderer.layout?.(grid);
    };

    const paint = (now: number) => {
      paintLayers(context, grid, renderer.inks, renderer.draw(grid, now, pointer));
    };

    const loop = (now: number) => {
      if (now - lastDraw >= frameMs) {
        lastDraw = now;
        paint(now);
      }
      frame = visible ? requestAnimationFrame(loop) : 0;
    };

    const start = () => {
      if (frame === 0 && !reducedMotion) frame = requestAnimationFrame(loop);
    };

    const observer = new IntersectionObserver(([entry]) => {
      visible = entry.isIntersecting;
      if (visible) start();
    });

    const onPointerMove = (event: PointerEvent) => {
      const rect = canvas.getBoundingClientRect();
      pointer.col = (event.clientX - rect.left) / (grid.fontSize * GLYPH_WIDTH);
      pointer.row = (event.clientY - rect.top) / (grid.fontSize * LINE_HEIGHT);
    };

    const onResize = () => {
      layout();
      paint(performance.now());
    };

    document.fonts.ready.then(() => {
      if (stopped) return;
      layout();
      paint(performance.now());
      observer.observe(canvas);
      start();
    });

    window.addEventListener("resize", onResize);
    if (!reducedMotion) window.addEventListener("pointermove", onPointerMove);
    return () => {
      stopped = true;
      observer.disconnect();
      cancelAnimationFrame(frame);
      window.removeEventListener("resize", onResize);
      window.removeEventListener("pointermove", onPointerMove);
    };
  }, [createRenderer, viewport, frameMs]);

  return ref;
}
