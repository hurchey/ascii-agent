"use client";

import { useState } from "react";
import { Panel } from "@/components/ascii/panel";

type UseCase = {
  name: string;
  summary: string;
  task: string;
  scores: number[];
  outcome: string;
  cost: string;
};

const USE_CASES: UseCase[] = [
  {
    name: "research",
    summary: "Questions that need sources checked, answered as a cited report.",
    task: "what does Railway plus Temporal Cloud cost a month?",
    scores: [2, 3, 3, 4, 4, 4],
    outcome: "about $9 a month, every price checked at the source",
    cost: "$0.25",
  },
  {
    name: "code",
    summary: "Small changes in your repos, delivered as reviewed pull requests.",
    task: "add multiply(a, b) to calc.py with a test",
    scores: [3, 5],
    outcome: "pull request #1, passed on the second review",
    cost: "$0.19",
  },
  {
    name: "recurring chores",
    summary: "Weekly jobs like dependency updates, on a schedule. Coming in phase 2.",
    task: "every monday: update dependencies and open pull requests",
    scores: [],
    outcome: "planned",
    cost: "-",
  },
];

function scoreBar(score: number) {
  return `[${"#".repeat(score)}${"-".repeat(5 - score)}] ${score}/5`;
}

export function UseCases() {
  const [selected, setSelected] = useState(0);
  const current = USE_CASES[selected];

  return (
    <div className="grid gap-row md:grid-cols-[1fr_1.4fr] md:gap-x-[4ch]">
      <ul>
        {USE_CASES.map((useCase, index) => (
          <li key={useCase.name} className="mb-row">
            <button
              type="button"
              aria-pressed={index === selected}
              onClick={() => setSelected(index)}
              className={`text-left ${index === selected ? "text-fg" : "text-dim hover:text-fg"}`}
            >
              <span className={index === selected ? "text-accent" : ""}>
                {index === selected ? "> " : "  "}
                {useCase.name}
              </span>
              <span className="block pl-[2ch]">{useCase.summary}</span>
            </button>
          </li>
        ))}
      </ul>
      <Panel title={`live: ${current.name}`}>
        <p className="text-dim">task</p>
        <p>{current.task}</p>
        <p className="mt-row text-dim">reviews</p>
        {current.scores.length === 0 ? (
          <p>-</p>
        ) : (
          <ol>
            {current.scores.map((score, attempt) => (
              <li key={attempt} className={score >= 4 ? "text-success" : "text-warning"}>
                #{attempt + 1} {scoreBar(score)}
              </li>
            ))}
          </ol>
        )}
        <p className="mt-row text-dim">outcome</p>
        <p>{current.outcome}</p>
        <p className="mt-row text-dim">model cost</p>
        <p>{current.cost}</p>
      </Panel>
    </div>
  );
}
