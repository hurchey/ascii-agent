import type { ComponentProps } from "react";

export function PromptInput({ className = "", ...props }: ComponentProps<"input">) {
  return (
    <label className={`group flex h-row items-center gap-col ${className}`}>
      <span aria-hidden className="text-dim group-focus-within:text-accent">
        &gt;
      </span>
      <input
        className="min-w-0 flex-1 bg-transparent caret-accent outline-none placeholder:text-dim"
        {...props}
      />
    </label>
  );
}
