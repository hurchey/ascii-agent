import type { Metadata } from "next";
import Link from "next/link";
import { Suspense } from "react";
import { AsciiHeading } from "@/components/ascii/ascii-heading";
import { Button } from "@/components/ascii/button";
import { Loading, Page, Section } from "@/components/ascii/page";
import { PromptInput } from "@/components/ascii/prompt-input";
import { TextLink } from "@/components/ascii/text-link";
import { SignOutButton } from "@/components/console/auth-buttons";
import { GoalStatusLabel } from "@/components/console/status";
import { TaskList } from "@/components/console/task-list";
import {
  getProfile,
  listAgents,
  listAgreement,
  listGoals,
  listQuestions,
  listReviews,
  listTasks,
} from "@/lib/agent-api";
import type { AgentStatus, ProfileSource, QuestionOut } from "@/lib/api/generated";
import { requireOwner } from "@/lib/session";
import { answerAction, createGoalAction, createTaskAction } from "./actions";
import { GoalButtons } from "./goal-buttons";

export const metadata: Metadata = {
  title: "console | ascii-agent",
};

const SOURCE_LABEL: Record<ProfileSource, string> = {
  console: "rating",
  discord: "discord",
  approval: "decision",
  github: "github",
  review: "reviewer",
};

const AGENT_STATUS_CLASS: Record<AgentStatus, string> = {
  proposed: "text-warning",
  active: "text-success",
  retired: "text-dim",
};

export default function ConsolePage({ searchParams }: PageProps<"/console">) {
  return (
    <Page scene="CONSOLE">
      <header className="flex items-end justify-between gap-col">
        <AsciiHeading level={1} text="Console" className="flex-1" />
        <SignOutButton />
      </header>
      <Section title="New task">
        <form action={createTaskAction}>
          <PromptInput
            name="prompt"
            aria-label="Task"
            placeholder="describe a task and press enter..."
            required
          />
        </form>
      </Section>
      <Section title="Questions from agents">
        <Suspense fallback={<Loading />}>
          <Questions />
        </Suspense>
      </Section>
      <Section title="Tasks">
        <Suspense fallback={<Loading />}>
          <Tasks />
        </Suspense>
      </Section>
      <Section title="Reviewer agreement">
        <Suspense fallback={<Loading />}>
          <Agreement />
        </Suspense>
      </Section>
      <Section title="Reviews">
        <Suspense fallback={<Loading />}>
          <Reviews />
        </Suspense>
      </Section>
      <Section title="Goals">
        <Suspense fallback={<Loading />}>
          <Goals searchParams={searchParams} />
        </Suspense>
      </Section>
      <Section title="Agents">
        <Suspense fallback={<Loading />}>
          <AgentList />
        </Suspense>
      </Section>
      <Section title="What I've learned">
        <Suspense fallback={<Loading />}>
          <Profile />
        </Suspense>
      </Section>
    </Page>
  );
}

type AnswerProps = { question: QuestionOut; label: string; className: string };

function Answer({ question, label, className }: AnswerProps) {
  return (
    <div className="flex gap-col">
      <span className={`w-[5ch] shrink-0 ${className}`}>[{label}]</span>
      <span>
        {question.question}
        {question.note && <span className="block text-dim">{question.note}</span>}
      </span>
    </div>
  );
}

function QuestionItem({ question }: { question: QuestionOut }) {
  switch (question.status) {
    case "pending":
      return (
        <form action={answerAction} className="flex gap-col">
          <input type="hidden" name="approvalId" value={question.id} />
          <span className="w-[5ch] shrink-0 text-warning">[?]</span>
          <div className="flex min-w-0 flex-1 flex-col">
            <p>{question.question}</p>
            <PromptInput name="note" aria-label="Note" placeholder="add a note (optional)..." />
            <div className="flex gap-x-[2ch]">
              <Button type="submit" name="decision" value="approve">
                yes
              </Button>
              <Button type="submit" name="decision" value="reject">
                no
              </Button>
            </div>
          </div>
        </form>
      );
    case "approved":
      return <Answer question={question} label="yes" className="text-success" />;
    case "rejected":
      return <Answer question={question} label="no" className="text-error" />;
    default: {
      const unhandled: never = question.status;
      throw new Error(`Unhandled question status ${unhandled}`);
    }
  }
}

async function Questions() {
  await requireOwner();
  const questions = await listQuestions();
  if (questions.length === 0) return <p className="text-dim">no questions from other agents yet</p>;
  const pending = questions.filter((question) => question.status === "pending");
  const answered = questions.filter((question) => question.status !== "pending");
  return (
    <ul className="flex flex-col gap-row">
      {[...pending, ...answered].map((question) => (
        <li key={question.id}>
          <QuestionItem question={question} />
        </li>
      ))}
    </ul>
  );
}

function scoreGap(gap: number): string {
  if (gap === 0) return "It scores the same as you on average.";
  return `It scores ${Math.abs(gap).toFixed(1)} ${gap > 0 ? "higher" : "lower"} than you on average.`;
}

async function Agreement() {
  await requireOwner();
  const attempts = await listAgreement();
  if (attempts.length === 0) return <p className="text-dim">rate finished tasks to measure this</p>;
  const agreed = attempts.filter((attempt) => attempt.agreed).length;
  const gap =
    attempts.reduce((sum, attempt) => sum + attempt.reviewer_score - attempt.eric_score, 0) /
    attempts.length;
  return (
    <>
      <p>
        The reviewer agrees with your pass or fail on {agreed} of {attempts.length} rated tasks.{" "}
        {scoreGap(gap)}
      </p>
      <p className="flex gap-col">
        <span className="text-dim">oldest</span>
        {attempts.map((attempt) => (
          <Link
            key={attempt.task_id}
            href={`/console/tasks/${attempt.task_id}`}
            title={`${attempt.task_prompt} (reviewer ${attempt.reviewer_score}/5, you ${attempt.eric_score}/5)`}
            className={`hover:bg-fg hover:text-bg ${attempt.agreed ? "text-success" : "text-error"}`}
          >
            {attempt.agreed ? "+" : "x"}
          </Link>
        ))}
        <span className="text-dim">newest</span>
      </p>
    </>
  );
}

async function Reviews() {
  await requireOwner();
  const reviews = await listReviews();
  if (reviews.length === 0) return <p className="text-dim">no reviews yet</p>;
  const byTask = Map.groupBy(reviews, (review) => review.task_id);
  return (
    <ul className="flex flex-col gap-row">
      {[...byTask.entries()].map(([taskId, taskReviews]) => (
        <li key={taskId}>
          <TextLink href={`/console/tasks/${taskId}`} className="block truncate">
            {taskReviews[0].task_prompt}
          </TextLink>
          <ul>
            {taskReviews.map(({ grade }) => (
              <li key={grade.id} className="flex gap-col">
                <span className={`w-[9ch] shrink-0 ${grade.passed ? "text-success" : "text-error"}`}>
                  {grade.grader === "human" ? "you" : `#${grade.attempt}`} {grade.score}/5
                </span>
                <span>{grade.feedback}</span>
              </li>
            ))}
          </ul>
        </li>
      ))}
    </ul>
  );
}

async function Profile() {
  await requireOwner();
  const entries = await getProfile();
  if (entries.length === 0) {
    return <p className="text-dim">nothing yet. rate finished tasks to teach me.</p>;
  }
  return (
    <ul>
      {entries.map((entry) => (
        <li key={entry.id} className="flex gap-col">
          <span className="w-[9ch] shrink-0 text-dim">{SOURCE_LABEL[entry.source]}</span>
          <span>{entry.content}</span>
        </li>
      ))}
    </ul>
  );
}

async function AgentList() {
  await requireOwner();
  const agents = await listAgents();
  if (agents.length === 0) {
    return <p className="text-dim">only the built-in coder and researcher so far</p>;
  }
  return (
    <ul>
      {agents.map((agent) => (
        <li key={agent.id} className="flex gap-col">
          <span className={`w-[11ch] shrink-0 ${AGENT_STATUS_CLASS[agent.status]}`}>
            [{agent.status}]
          </span>
          <span className="w-[20ch] shrink-0 truncate">
            {agent.task_id ? (
              <TextLink href={`/console/tasks/${agent.task_id}`}>{agent.name}</TextLink>
            ) : (
              agent.name
            )}
          </span>
          <span className="truncate text-dim">
            {agent.kind} · {agent.model} · {agent.purpose}
          </span>
        </li>
      ))}
    </ul>
  );
}

async function Tasks() {
  await requireOwner();
  return <TaskList tasks={await listTasks()} />;
}

async function Goals({ searchParams }: Pick<PageProps<"/console">, "searchParams">) {
  await requireOwner();
  const [{ invalid }, goals] = await Promise.all([searchParams, listGoals()]);
  return (
    <>
      <form action={createGoalAction} className="flex flex-col">
        <PromptInput
          name="prompt"
          aria-label="Goal"
          placeholder="describe work to repeat..."
          required
        />
        <PromptInput
          name="schedule"
          aria-label="Schedule"
          placeholder="cron schedule, e.g. CRON_TZ=America/Los_Angeles 0 9 * * 1"
          required
        />
        <div className="mt-row">
          <Button type="submit" variant="primary">
            add goal
          </Button>
        </div>
      </form>
      {invalid === "schedule" && (
        <p role="alert" className="mt-row text-error">
          Temporal didn&apos;t accept that schedule. Use a cron string such as 0 9 * * 1.
        </p>
      )}
      <ul className="mt-row">
        {goals.map((goal) => (
          <li key={goal.id} className="flex gap-col">
            <Link
              href={`/console/goals/${goal.id}`}
              className="flex min-w-0 flex-1 gap-col hover:bg-fg hover:text-bg"
            >
              <span className="w-[10ch] shrink-0">
                <GoalStatusLabel status={goal.status} />
              </span>
              <span className="truncate">{goal.prompt}</span>
            </Link>
            <GoalButtons goalId={goal.id} status={goal.status} />
          </li>
        ))}
      </ul>
    </>
  );
}
