import { ButtonLink } from "@/components/ascii/button";
import { Hero } from "@/components/ascii/hero";
import { Panel } from "@/components/ascii/panel";

const REPO_URL = "https://github.com/hurchey/ascii-agent";

const FEATURES = [
  { name: "main agent", detail: "plans each task and picks a worker" },
  { name: "workers", detail: "a coder opens pull requests, a researcher writes reports" },
  { name: "reviewer", detail: "a different model checks every result" },
  { name: "discord", detail: "approvals and commands from my phone" },
  { name: "personal model", detail: "learns how I write and decide" },
];

const FLOW = `  me ──> console or discord
              │
              v
         main agent ──> plan
              │
      ┌───────┴───────┐
      v               v
    coder         researcher
      │               │
      └──> reviewer <─┘
              │
              v
   needs a human? ──> discord
              │
              v
   result + grade ──> profile`;

type PhaseStatus = "done" | "active" | "todo";

const PHASES: { status: PhaseStatus; name: string }[] = [
  { status: "done", name: "plan the stack and agent design" },
  { status: "active", name: "first version: console, agent, discord" },
  { status: "todo", name: "goals and the autonomous loop" },
  { status: "todo", name: "agents that create agents, evals, router" },
  { status: "todo", name: "fine-tune the personal model" },
  { status: "todo", name: "imessage" },
];

const PHASE_MARKS: Record<PhaseStatus, { mark: string; className: string }> = {
  done: { mark: "[x]", className: "text-success" },
  active: { mark: "[~]", className: "text-warning" },
  todo: { mark: "[ ]", className: "text-dim" },
};

const STACK = [
  { part: "web", tech: "next.js on vercel" },
  { part: "agents", tech: "python, openai agents sdk" },
  { part: "durable", tech: "temporal cloud" },
  { part: "models", tech: "vercel ai gateway" },
  { part: "sandbox", tech: "vercel sandbox" },
  { part: "database", tech: "neon postgres" },
];

export default function Home() {
  return (
    <main className="mx-auto flex max-w-[96ch] flex-col gap-row px-[2ch] pb-row">
      <header className="flex min-h-dvh flex-col justify-center">
        <h1 className="sr-only">ascii-agent</h1>
        <Panel title="hello">
          <Hero />
          <p className="mt-row">A personal multi-agent system with a website built entirely from ASCII.</p>
          <p className="mt-row text-dim">
            A main agent runs a team of agents that research and write code. It keeps working while
            I&apos;m away and asks me on Discord when a decision needs a human.
          </p>
          <div className="mt-row flex flex-wrap gap-x-[2ch]">
            <ButtonLink href="/console">console</ButtonLink>
            <ButtonLink href={REPO_URL}>view on github</ButtonLink>
            <ButtonLink href="/design">design system</ButtonLink>
          </div>
        </Panel>
      </header>

      <div className="grid gap-row md:grid-cols-2">
        <Panel title="what it does">
          <ul>
            {FEATURES.map(({ name, detail }) => (
              <li key={name}>
                <span className="text-accent">&gt; {name}</span>
                <p className="pl-[2ch] text-dim">{detail}</p>
              </li>
            ))}
          </ul>
        </Panel>

        <Panel title="how it works">
          <pre className="overflow-x-auto">{FLOW}</pre>
        </Panel>

        <Panel title="roadmap">
          <ol>
            {PHASES.map(({ status, name }, index) => (
              <li key={name} className="flex gap-col">
                <span className={`shrink-0 ${PHASE_MARKS[status].className}`}>
                  {PHASE_MARKS[status].mark}
                </span>
                <span className="shrink-0 text-dim">{index}</span>
                <span>{name}</span>
              </li>
            ))}
          </ol>
        </Panel>

        <Panel title="stack">
          <dl>
            {STACK.map(({ part, tech }) => (
              <div key={part} className="flex gap-col">
                <dt className="w-[10ch] text-dim">{part}</dt>
                <dd>{tech}</dd>
              </div>
            ))}
          </dl>
        </Panel>
      </div>

      <footer className="text-center text-dim">
        built in public · MIT ·{" "}
        <a href={REPO_URL} className="text-accent underline hover:bg-accent hover:text-bg">
          source
        </a>
      </footer>
    </main>
  );
}
