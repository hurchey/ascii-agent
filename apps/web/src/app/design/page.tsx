import type { Metadata } from "next";
import { Button } from "@/components/ascii/button";
import { Page, Section } from "@/components/ascii/page";
import { PromptInput } from "@/components/ascii/prompt-input";
import { TextLink } from "@/components/ascii/text-link";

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
    <Page scene="DESIGN">
      <Section level={1} title="Design system">
        <p>Every element sits on a character grid: 1 column is 1ch, 1 row is 1rlh.</p>
        <p className="text-dim">
          Move the mouse to see the cursor and the background react.{" "}
          <TextLink href="/">back home</TextLink>
        </p>
      </Section>

      <div className="grid gap-row md:grid-cols-2">
        <Section title="Colors">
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
        </Section>

        <Section title="Type">
          <p>regular text for most content</p>
          <p className="font-bold">bold for headings and labels</p>
          <p className="text-dim">dim for secondary details</p>
          <p className="text-accent">accent for actions and highlights</p>
          <p className="text-error">error: something went wrong</p>
        </Section>

        <Section title="Buttons">
          <div className="flex flex-wrap gap-x-[2ch]">
            <Button type="button">run task</Button>
            <Button type="button">approve</Button>
            <Button type="button" disabled>
              disabled
            </Button>
          </div>
          <p className="mt-row text-dim">Hover inverts the colors. Tab shows a dashed outline.</p>
        </Section>

        <Section title="Prompt">
          <PromptInput aria-label="Task" placeholder="describe a task..." />
          <p className="mt-row text-dim">The caret and prompt turn accent on focus.</p>
        </Section>
      </div>
    </Page>
  );
}
