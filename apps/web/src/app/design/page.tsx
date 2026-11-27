import type { Metadata } from "next";
import Link from "next/link";
import { Button } from "@/components/ascii/button";
import { Panel } from "@/components/ascii/panel";
import { PromptInput } from "@/components/ascii/prompt-input";

export const metadata: Metadata = {
  title: "design system | ascii-agent",
};

const COLORS = [
  { token: "--fg", className: "text-fg" },
  { token: "--dim", className: "text-dim" },
  { token: "--accent", className: "text-accent" },
  { token: "--success", className: "text-success" },
  { token: "--warning", className: "text-warning" },
  { token: "--error", className: "text-error" },
  { token: "--info", className: "text-info" },
];

export default function DesignPage() {
  return (
    <main className="mx-auto flex max-w-[96ch] flex-col gap-row px-[2ch] py-row">
      <Panel title="design system">
        <p>Every element sits on a character grid: 1 column is 1ch, 1 row is 1rlh.</p>
        <p className="text-dim">
          Move the mouse to see the cursor and the background react.{" "}
          <Link href="/" className="text-accent underline hover:bg-accent hover:text-bg">
            back home
          </Link>
        </p>
      </Panel>

      <div className="grid gap-row md:grid-cols-2">
        <Panel title="colors">
          <ul>
            {COLORS.map(({ token, className }) => (
              <li key={token}>
                <span aria-hidden className={className}>
                  ######{" "}
                </span>
                {token}
              </li>
            ))}
          </ul>
        </Panel>

        <Panel title="type">
          <p>regular text for most content</p>
          <p className="font-bold">bold for headings and labels</p>
          <p className="text-dim">dim for secondary details</p>
          <p className="text-accent">accent for actions and highlights</p>
          <p className="text-error">error: something went wrong</p>
        </Panel>

        <Panel title="buttons">
          <div className="flex flex-wrap gap-x-[2ch]">
            <Button type="button">run task</Button>
            <Button type="button">approve</Button>
            <Button type="button" disabled>
              disabled
            </Button>
          </div>
          <p className="mt-row text-dim">Hover inverts the colors. Tab shows a dashed outline.</p>
        </Panel>

        <Panel title="prompt">
          <PromptInput aria-label="Task" placeholder="describe a task..." />
          <p className="mt-row text-dim">The caret and prompt turn accent on focus.</p>
        </Panel>
      </div>
    </main>
  );
}
