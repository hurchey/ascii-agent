"use client";

import type { ReactNode } from "react";
import { useReveal } from "./use-reveal";

export function Reveal({ className = "", children }: { className?: string; children: ReactNode }) {
  const { ref, visible } = useReveal<HTMLDivElement>();
  return (
    <div
      ref={ref}
      className={`transition-[opacity,translate] duration-700 ease-out ${
        visible ? "translate-y-0 opacity-100" : "translate-y-row opacity-0"
      } ${className}`}
    >
      {children}
    </div>
  );
}
