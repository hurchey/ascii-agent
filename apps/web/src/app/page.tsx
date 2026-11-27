import Link from "next/link";
import { buttonClassName } from "@/components/ascii/button";
import { Panel } from "@/components/ascii/panel";

const BANNER = String.raw`   ___   _____ _____ _____ _____
  / _ \ /  ___/  __ \_   _|_   _|
 / /_\ \\ ${"`"}--.| /  \/ | |   | |
 |  _  | ${"`"}--. \ |     | |   | |
 | | | |/\__/ / \__/\_| |_ _| |_
 \_| |_/\____/ \____/\___/ \___/`;

export default function Home() {
  return (
    <main className="mx-auto flex min-h-dvh max-w-[64ch] flex-col justify-center px-[2ch] py-row">
      <Panel title="ascii-agent">
        <pre className="text-accent">{BANNER}</pre>
        <p className="mt-row">A personal multi-agent system built from ASCII.</p>
        <p className="text-dim">status: building phase 1</p>
        <Link href="/design" className={`${buttonClassName} mt-row`}>
          <span aria-hidden>[ </span>
          design system
          <span aria-hidden> ]</span>
        </Link>
      </Panel>
    </main>
  );
}
