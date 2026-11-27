import type { ReactNode } from "react";

const HORIZONTAL = "─".repeat(400);
const VERTICAL = "│\n".repeat(200);

type PanelProps = {
  title?: string;
  className?: string;
  children: ReactNode;
};

export function Panel({ title, className = "", children }: PanelProps) {
  return (
    <section className={`relative snap-cols bg-bg px-[2ch] py-row ${className}`}>
      <div aria-hidden className="pointer-events-none absolute inset-0 select-none text-dim">
        <span className="absolute top-0 left-0">┌</span>
        <span className="absolute top-0 right-0">┐</span>
        <span className="absolute bottom-0 left-0">└</span>
        <span className="absolute right-0 bottom-0">┘</span>
        <span className="absolute top-0 right-col left-col h-row overflow-hidden whitespace-nowrap">
          {HORIZONTAL}
        </span>
        <span className="absolute right-col bottom-0 left-col h-row overflow-hidden whitespace-nowrap">
          {HORIZONTAL}
        </span>
        <span className="absolute top-row bottom-row left-0 w-col overflow-hidden whitespace-pre">
          {VERTICAL}
        </span>
        <span className="absolute top-row right-0 bottom-row w-col overflow-hidden whitespace-pre">
          {VERTICAL}
        </span>
      </div>
      {title && (
        <h2 className="absolute top-0 left-[2ch] bg-bg px-col font-bold text-accent">{title}</h2>
      )}
      {children}
    </section>
  );
}
