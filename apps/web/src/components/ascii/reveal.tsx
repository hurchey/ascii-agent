"use client";

import type { ReactNode } from "react";
import { useReveal } from "./use-reveal";

export function Reveal({ className = "", children }: { className?: string; children: ReactNode }) {
  const { ref, className: revealClass } = useReveal<HTMLDivElement>();
  return (
    <div ref={ref} className={`${revealClass} ${className}`}>
      {children}
    </div>
  );
}
