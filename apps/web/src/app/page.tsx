import Link from "next/link";
import { Children, type ReactNode, Suspense } from "react";
import { AsciiScene } from "@/components/ascii/ascii-scene";
import { AsciiHeading } from "@/components/ascii/ascii-heading";
import { ButtonLink } from "@/components/ascii/button";
import { NoiseToSignal } from "@/components/ascii/noise-to-signal";
import { Panel } from "@/components/ascii/panel";
import { Reveal } from "@/components/ascii/reveal";
import { TextLink } from "@/components/ascii/text-link";
import { SystemStatus } from "@/components/landing/system-status";
import { UseCases } from "@/components/landing/use-cases";

const REPO_URL = "https://github.com/hurchey/ascii-agent";

const NAV = [
  { href: "#how", label: "how it works" },
  { href: "#use-cases", label: "use cases" },
  { href: "#plans", label: "plans" },
  { href: REPO_URL, label: "github ↗" },
];

const REQUEST = "add multiply(a, b) to calc.py with a test";

const AGENT_LOG = [
  "plan: add multiply and a matching unit test",
  "sandbox: cloned hurchey/ascii-agent-playground",
  "tests: python3 -m unittest, 3 passed",
  "review 1: 3/5, build files were committed",
  "fixed, tests passed, pushed again",
  "review 2: 5/5, passed",
  "pull request #1 opened",
  "waiting for your approval on discord",
];

const CHATBOT_REPLY = `Sure! Here's a multiply function
you can add to calc.py:

def multiply(a, b):
    return a * b

Let me know if you'd like tests too.`;

const STEPS = [
  {
    name: "plan",
    detail: "The main agent reads your request and your profile, then writes a plan.",
  },
  {
    name: "work",
    detail: "A coder works in a sandbox and opens a pull request, or a researcher writes a report.",
  },
  {
    name: "review",
    detail: "A different model grades the work. Below 4 out of 5, the worker tries again.",
  },
  {
    name: "learn",
    detail: "Your approvals and ratings become preferences every agent follows.",
  },
];

const PLANS = [
  {
    name: "individual",
    price: "free during the beta",
    features: [
      "bring your own AI Gateway key",
      "your own daily spend cap",
      "approvals on discord",
      "console and personal profile",
    ],
    cta: { href: "/waitlist", label: "join the waitlist" },
  },
  {
    name: "self-host",
    price: "MIT licensed",
    features: [
      "web app on vercel",
      "agent service anywhere python runs",
      "your own temporal and postgres",
      "every line of the source",
    ],
    cta: { href: REPO_URL, label: "view the source ↗" },
  },
];

function LandingSection({
  id,
  title,
  children,
}: {
  id?: string;
  title: string;
  children: ReactNode;
}) {
  return (
    <section id={id} className="flex scroll-mt-[4rlh] flex-col gap-row">
      <AsciiHeading level={2} text={title} />
      {Children.map(children, (child) => (
        <Reveal>{child}</Reveal>
      ))}
    </section>
  );
}

export default function Home() {
  return (
    <>
      <Link
        href="/waitlist"
        className="block bg-bg py-row text-center text-dim hover:text-accent"
      >
        invite-only beta · join the waitlist ↗
      </Link>

      <nav className="sticky top-0 z-20 bg-bg">
        <div className="mx-auto flex max-w-[96ch] items-center justify-between px-[2ch] py-row">
          <Link href="/" className="font-bold text-accent">
            ascii-agent
          </Link>
          <div className="flex items-center gap-x-[3ch]">
            {NAV.map(({ href, label }) => (
              <a key={href} href={href} className="hidden text-dim hover:text-fg md:inline">
                {label}
              </a>
            ))}
            <ButtonLink href="/console">console</ButtonLink>
          </div>
        </div>
      </nav>

      <main className="mx-auto flex max-w-[96ch] flex-col gap-[4rlh] px-[2ch] pb-[2rlh]">
        <header className="flex min-h-[80dvh] flex-col justify-center bg-bg py-[2rlh]">
          <AsciiScene
            title="ASCII AGENT"
            titleTop={0.3}
            className="aspect-[4/3] md:aspect-[16/11]"
          />
          <AsciiHeading
            level={1}
            text="Agents that keep working while you're away."
            className="mt-[2rlh]"
          />
          <p className="mt-row max-w-[64ch] text-dim">
            ascii-agent plans, codes, and researches until the job is done, and asks you on
            Discord when a decision needs a human.
          </p>
          <div className="mt-[2rlh] flex flex-wrap gap-x-[3ch]">
            <ButtonLink href="/waitlist" variant="primary">
              join the waitlist
            </ButtonLink>
            <ButtonLink href={REPO_URL}>view on github ↗</ButtonLink>
          </div>
        </header>

        <LandingSection title="Same request, different answer">
          <p className="text-dim">
            <span className="text-accent">&gt;</span> {REQUEST}
          </p>
          <div className="grid gap-row md:grid-cols-2">
            <Panel title="ascii-agent">
              <ol>
                {AGENT_LOG.map((line) => (
                  <li key={line}>
                    <span className="text-accent">&gt;</span> {line}
                  </li>
                ))}
              </ol>
            </Panel>
            <Panel title="a plain chatbot" className="text-dim">
              <pre className="whitespace-pre-wrap">{CHATBOT_REPLY}</pre>
            </Panel>
          </div>
        </LandingSection>

        <LandingSection id="how" title="From noise to a pull request">
          <NoiseToSignal />
          <ol className="grid gap-row md:grid-cols-4 md:gap-x-[2ch]">
            {STEPS.map(({ name, detail }, index) => (
              <li key={name} className="flex flex-col gap-row bg-bg">
                <p className="text-dim">0{index + 1}</p>
                <AsciiHeading level={3} text={name} />
                <p className="text-dim">{detail}</p>
              </li>
            ))}
          </ol>
        </LandingSection>

        <LandingSection id="use-cases" title="What it's for">
          <UseCases />
        </LandingSection>

        <LandingSection id="plans" title="Plans">
          <div className="grid gap-row md:grid-cols-2">
            {PLANS.map(({ name, price, features, cta }) => (
              <Panel key={name}>
                <AsciiHeading level={3} text={name} className="mt-row" />
                <p className="mt-row text-accent">{price}</p>
                <ul className="mt-row">
                  {features.map((feature) => (
                    <li key={feature}>
                      <span className="text-dim">+</span> {feature}
                    </li>
                  ))}
                </ul>
                <div className="mt-row">
                  <ButtonLink href={cta.href}>{cta.label}</ButtonLink>
                </div>
              </Panel>
            ))}
          </div>
        </LandingSection>

        <footer className="flex flex-wrap justify-between gap-x-[2ch] bg-bg text-dim">
          <Suspense fallback={<span>checking status...</span>}>
            <SystemStatus />
          </Suspense>
          <span>
            built in public · MIT · <TextLink href={REPO_URL}>source</TextLink>
          </span>
        </footer>
      </main>
    </>
  );
}
