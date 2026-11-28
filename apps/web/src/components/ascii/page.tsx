import type { ReactNode } from "react";
import { AsciiScene } from "./ascii-scene";
import { Panel } from "./panel";

export function Page({ scene, children }: { scene: string; children: ReactNode }) {
  return (
    <main className="mx-auto flex max-w-[96ch] flex-col gap-row px-[2ch] py-row">
      <AsciiScene title={scene} titleHeight={0.55} className="aspect-[3/1] md:aspect-[4/1]" />
      {children}
    </main>
  );
}

export function LoadingPanel({ title }: { title: string }) {
  return (
    <Panel title={title}>
      <p className="text-dim">loading...</p>
    </Panel>
  );
}
