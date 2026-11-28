import type { ReactNode } from "react";
import { Panel } from "./panel";

export function Page({ children }: { children: ReactNode }) {
  return (
    <main className="mx-auto flex max-w-[96ch] flex-col gap-row px-[2ch] py-row">{children}</main>
  );
}

export function LoadingPanel({ title }: { title: string }) {
  return (
    <Panel title={title}>
      <p className="text-dim">loading...</p>
    </Panel>
  );
}
