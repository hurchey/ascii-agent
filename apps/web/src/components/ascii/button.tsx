import Link from "next/link";
import type { ComponentProps, ReactNode } from "react";

const buttonClassName =
  "inline-block h-row whitespace-nowrap text-fg outline-accent hover:bg-fg hover:text-bg active:bg-dim focus-visible:outline-1 focus-visible:outline-dashed disabled:bg-transparent disabled:text-dim pointer-coarse:min-h-11";

function Brackets({ children }: { children: ReactNode }) {
  return (
    <>
      <span aria-hidden>[ </span>
      {children}
      <span aria-hidden> ]</span>
    </>
  );
}

export function Button({ className = "", children, ...props }: ComponentProps<"button">) {
  return (
    <button className={`${buttonClassName} ${className}`} {...props}>
      <Brackets>{children}</Brackets>
    </button>
  );
}

export function ButtonLink({ className = "", children, ...props }: ComponentProps<typeof Link>) {
  return (
    <Link className={`${buttonClassName} ${className}`} {...props}>
      <Brackets>{children}</Brackets>
    </Link>
  );
}
