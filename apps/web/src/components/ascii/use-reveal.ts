"use client";

import { useEffect, useRef, useState } from "react";

type Placement = "above" | "visible" | "below";

const PLACEMENT_CLASS: Record<Placement, string> = {
  above: "-translate-y-row opacity-0",
  visible: "translate-y-0 opacity-100",
  below: "translate-y-row opacity-0",
};

// Starts visible so server HTML and no-JS visitors see everything. After mount, elements fade up
// into view as they enter and fade out as they leave, in either scroll direction.
export function useReveal<T extends HTMLElement>() {
  const ref = useRef<T>(null);
  const [placement, setPlacement] = useState<Placement>("visible");
  const [revealedAt, setRevealedAt] = useState<number | null>(null);

  useEffect(() => {
    const element = ref.current;
    if (!element || window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    const observer = new IntersectionObserver(
      ([entry]) => {
        if (entry.isIntersecting) {
          setPlacement("visible");
          setRevealedAt(performance.now());
          return;
        }
        const above = entry.boundingClientRect.bottom < window.innerHeight / 2;
        setPlacement(above ? "above" : "below");
      },
      // Only the top edge is inset: a bottom inset would keep a short last element hidden forever,
      // since the page cannot scroll it any higher.
      { rootMargin: "-8% 0px 0px 0px" },
    );
    observer.observe(element);
    return () => observer.disconnect();
  }, []);

  const className = `transition-[opacity,translate] duration-700 ease-out ${PLACEMENT_CLASS[placement]}`;
  return { ref, className, revealedAt };
}
