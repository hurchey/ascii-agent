"use client";

import { useEffect, useRef, useState, useSyncExternalStore } from "react";

type CursorMode = "arrow" | "pointer" | "text";

const GLYPHS: Record<CursorMode, string> = {
  arrow: "|\\\n|_\\",
  pointer: "[>]",
  text: "I",
};

const OFFSETS: Record<CursorMode, string> = {
  arrow: "",
  pointer: "-translate-x-1/2 -translate-y-1/2",
  text: "-translate-x-1/2 -translate-y-1/2",
};

const FINE_POINTER = "(pointer: fine)";

function subscribeToPointer(onChange: () => void) {
  const query = window.matchMedia(FINE_POINTER);
  query.addEventListener("change", onChange);
  return () => query.removeEventListener("change", onChange);
}

function modeFor(target: EventTarget | null): CursorMode {
  if (!(target instanceof Element)) return "arrow";
  if (target.closest("input, textarea, [contenteditable='true']")) return "text";
  if (target.closest("a[href], button:enabled, select:enabled, summary, label")) return "pointer";
  return "arrow";
}

export function AsciiCursor() {
  const ref = useRef<HTMLDivElement>(null);
  const [mode, setMode] = useState<CursorMode>("arrow");
  const finePointer = useSyncExternalStore(
    subscribeToPointer,
    () => window.matchMedia(FINE_POINTER).matches,
    () => false,
  );

  useEffect(() => {
    const cursor = ref.current;
    if (!finePointer || !cursor) return;

    const root = document.documentElement;
    root.classList.add("ascii-cursor");

    const onPointerMove = (event: PointerEvent) => {
      cursor.style.transform = `translate(${event.clientX}px, ${event.clientY}px)`;
      cursor.style.opacity = "1";
      setMode(modeFor(event.target));
    };

    const onPointerLeave = () => {
      cursor.style.opacity = "0";
    };

    window.addEventListener("pointermove", onPointerMove);
    root.addEventListener("pointerleave", onPointerLeave);
    return () => {
      root.classList.remove("ascii-cursor");
      window.removeEventListener("pointermove", onPointerMove);
      root.removeEventListener("pointerleave", onPointerLeave);
    };
  }, [finePointer]);

  if (!finePointer) return null;

  return (
    <div
      ref={ref}
      aria-hidden
      className="pointer-events-none fixed top-0 left-0 z-[100] opacity-0 select-none"
    >
      <span className={`block whitespace-pre leading-none text-accent ${OFFSETS[mode]}`}>
        {GLYPHS[mode]}
      </span>
    </div>
  );
}
