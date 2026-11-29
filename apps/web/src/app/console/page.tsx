import type { Metadata } from "next";
import Link from "next/link";
import { Suspense } from "react";
import { AsciiHeading } from "@/components/ascii/ascii-heading";
import { Loading, Page, Section } from "@/components/ascii/page";
import { PromptInput } from "@/components/ascii/prompt-input";
import { SignOutButton } from "@/components/console/auth-buttons";
import { Status } from "@/components/console/status";
import { getProfile, listTasks } from "@/lib/agent-api";
import type { ProfileSource } from "@/lib/api/generated";
import { requireOwner } from "@/lib/session";
import { createTaskAction } from "./actions";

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

export default function ConsolePage() {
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
      <Section title="Tasks">
        <Suspense fallback={<Loading />}>
          <TaskList />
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

async function TaskList() {
  await requireOwner();
  const tasks = await listTasks();
  if (tasks.length === 0) return <p className="text-dim">no tasks yet</p>;
  return (
    <ul>
      {tasks.map((task) => (
        <li key={task.id}>
          <Link
            href={`/console/tasks/${task.id}`}
            className="flex gap-col hover:bg-fg hover:text-bg"
          >
            <span className="w-[20ch] shrink-0">
              <Status status={task.status} />
            </span>
            <span className="truncate">{task.prompt}</span>
          </Link>
        </li>
      ))}
    </ul>
  );
}
