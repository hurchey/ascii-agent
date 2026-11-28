import type { ReactNode } from "react";
import { AsciiHeading } from "./ascii-heading";
import { AsciiScene } from "./ascii-scene";
import { Panel } from "./panel";
import { Reveal } from "./reveal";

export function Page({ scene, children }: { scene: string; children: ReactNode }) {
  return (
    <main className="mx-auto flex max-w-[96ch] flex-col gap-row px-[2ch] py-row">
      <AsciiScene title={scene} titleHeight={0.55} className="aspect-[3/1] md:aspect-[4/1]" />
      {children}
    </main>
  );
}

type SectionProps = {
  title: string;
  level?: 1 | 2;
  className?: string;
  children: ReactNode;
};

export function Section({ title, level = 2, className, children }: SectionProps) {
  return (
    <section className="flex flex-col gap-row">
      <AsciiHeading level={level} text={title} />
      <Reveal>
        <Panel className={className}>{children}</Panel>
      </Reveal>
    </section>
  );
}

export function Loading() {
  return <p className="text-dim">loading...</p>;
}
