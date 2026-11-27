import type { Metadata } from "next";
import Link from "next/link";
import { Suspense } from "react";
import { Panel } from "@/components/ascii/panel";
import { PromptInput } from "@/components/ascii/prompt-input";
import { SignOutButton } from "@/components/console/auth-buttons";
import { Status } from "@/components/console/status";
import { getProfile, listTasks } from "@/lib/agent-api";
import { requireOwner } from "@/lib/session";
import { createTaskAction } from "./actions";

export const metadata: Metadata = {
  title: "console | ascii-agent",
};

export default function ConsolePage() {
  return (
    <main className="mx-auto flex max-w-[96ch] flex-col gap-row px-[2ch] py-row">
      <header className="flex items-center justify-between">
        <h1 className="font-bold text-accent">ascii-agent / console</h1>
        <SignOutButton />
      </header>
      <Panel title="new task">
        <form action={createTaskAction}>
          <PromptInput
            name="prompt"
            aria-label="Task"
            placeholder="describe a task and press enter..."
            required
          />
        </form>
      </Panel>
      <Suspense fallback={<Loading title="tasks" />}>
        <TaskList />
      </Suspense>
      <Suspense fallback={<Loading title="profile" />}>
        <Profile />
      </Suspense>
    </main>
  );
}

function Loading({ title }: { title: string }) {
  return (
    <Panel title={title}>
      <p className="text-dim">loading...</p>
    </Panel>
  );
}

async function Profile() {
  await requireOwner();
  const entries = await getProfile();
  return (
    <Panel title="what I've learned about you">
      {entries.length === 0 ? (
        <p className="text-dim">nothing yet. rate finished tasks to teach me.</p>
      ) : (
        <ul>
          {entries.map((entry) => (
            <li key={entry.id} className="flex gap-col">
              <span className="w-[9ch] shrink-0 text-dim">{entry.source}</span>
              <span>{entry.content}</span>
            </li>
          ))}
        </ul>
      )}
    </Panel>
  );
}

async function TaskList() {
  await requireOwner();
  const tasks = await listTasks();
  return (
    <Panel title="tasks">
      {tasks.length === 0 ? (
        <p className="text-dim">no tasks yet</p>
      ) : (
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
      )}
    </Panel>
  );
}
