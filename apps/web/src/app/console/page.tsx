import type { Metadata } from "next";
import Link from "next/link";
import { Suspense } from "react";
import { Panel } from "@/components/ascii/panel";
import { PromptInput } from "@/components/ascii/prompt-input";
import { SignOutButton } from "@/components/console/auth-buttons";
import { Status } from "@/components/console/status";
import { listTasks } from "@/lib/agent-api";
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
      <Suspense fallback={<TasksFallback />}>
        <TaskList />
      </Suspense>
    </main>
  );
}

function TasksFallback() {
  return (
    <Panel title="tasks">
      <p className="text-dim">loading...</p>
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
