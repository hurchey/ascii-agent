import Link from "next/link";
import type { ComponentProps, ReactNode } from "react";

type Variant = "default" | "primary";

const BASE =
  "inline-block h-row whitespace-nowrap outline-accent focus-visible:outline-1 focus-visible:outline-dashed active:bg-dim disabled:bg-transparent disabled:text-dim pointer-coarse:min-h-11";

const VARIANTS: Record<Variant, string> = {
  default: "text-fg hover:bg-fg hover:text-bg",
  primary: "bg-fg text-bg hover:bg-accent",
};

function Brackets({ children }: { children: ReactNode }) {
  return (
    <>
      <span aria-hidden>[ </span>
      {children}
      <span aria-hidden> ]</span>
    </>
  );
}

type VariantProps = { variant?: Variant };

export function Button({
  variant = "default",
  className = "",
  children,
  ...props
}: ComponentProps<"button"> & VariantProps) {
  return (
    <button className={`${BASE} ${VARIANTS[variant]} ${className}`} {...props}>
      <Brackets>{children}</Brackets>
    </button>
  );
}

export function ButtonLink({
  variant = "default",
  className = "",
  children,
  ...props
}: ComponentProps<typeof Link> & VariantProps) {
  return (
    <Link className={`${BASE} ${VARIANTS[variant]} ${className}`} {...props}>
      <Brackets>{children}</Brackets>
    </Link>
  );
}
