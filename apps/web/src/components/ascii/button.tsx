import type { ComponentProps } from "react";

export const buttonClassName =
  "inline-block h-row whitespace-nowrap text-fg outline-accent hover:bg-fg hover:text-bg active:bg-dim focus-visible:outline-1 focus-visible:outline-dashed disabled:bg-transparent disabled:text-dim pointer-coarse:min-h-11";

export function Button({ className = "", children, ...props }: ComponentProps<"button">) {
  return (
    <button className={`${buttonClassName} ${className}`} {...props}>
      <span aria-hidden>[ </span>
      {children}
      <span aria-hidden> ]</span>
    </button>
  );
}
