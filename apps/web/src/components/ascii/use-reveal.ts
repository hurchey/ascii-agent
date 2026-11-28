"use client";

import { useEffect, useRef, useState } from "react";

// Starts visible so server HTML and no-JS visitors see everything. Elements below the fold are
// hidden after mount and revealed once they scroll into view.
export function useReveal<T extends HTMLElement>() {
  const ref = useRef<T>(null);
  const [visible, setVisible] = useState(true);
  const [revealedAt, setRevealedAt] = useState<number | null>(null);

  useEffect(() => {
    const element = ref.current;
    if (!element || window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    const observer = new IntersectionObserver(
      ([entry]) => {
        setVisible(entry.isIntersecting);
        if (!entry.isIntersecting) return;
        setRevealedAt(performance.now());
        observer.disconnect();
      },
      { rootMargin: "0px 0px -10% 0px" },
    );
    observer.observe(element);
    return () => observer.disconnect();
  }, []);

  return { ref, visible, revealedAt };
}
